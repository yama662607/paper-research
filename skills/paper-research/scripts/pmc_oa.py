#!/usr/bin/env python3
"""
Check whether a paper is in the PMC Article Datasets and where its PDF lives.

PMC retired its OA Web Service (oa.fcgi) in August 2026. Article files are now
served from the PMC Cloud Service on AWS, which needs no login:

  1) DOI / PMID -> PMCID   via the PMC ID Converter API
  2) PMCID -> latest version  by listing s3://pmc-oa-opendata/<PMCID>.<n>/
  3) read <PMCID>.<n>.json    for license, retraction flag and file locations

Usage:
  pmc_oa.py --doi 10.1371/journal.pone.0000308
  pmc_oa.py --pmid 17375194
  pmc_oa.py --pmcid PMC1817752

Output (JSON on stdout):
  {"pmcid": "PMC1817752", "version": 1, "doi": "...", "pmid": 17375194,
   "title": "...", "license": "CC BY", "is_pmc_openaccess": true,
   "is_retracted": false, "pdf_url": "https://...pdf", "xml_url": "...",
   "text_url": "...", "article_url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC1817752/"}
Exit codes: 0 = PDF available, 3 = not in PMC datasets or no PDF, 1 = error.

NCBI asks callers to identify themselves: pass --email or set NCBI_EMAIL.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

IDCONV_URL = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
BUCKET_URL = "https://pmc-oa-opendata.s3.amazonaws.com"
TOOL_NAME = "paper-research"
USER_AGENT = "paper-research/1.0"

S3_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"


class NotInPmc(Exception):
    """The identifier has no PMC record or no files in the PMC datasets."""


def http_get(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def normalize_doi(doi: str) -> str:
    doi = doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        if doi.lower().startswith(prefix):
            doi = doi[len(prefix):]
    return doi.strip()


def normalize_pmcid(pmcid: str) -> str:
    value = pmcid.strip().upper()
    if not value.startswith("PMC"):
        value = "PMC" + value
    if not re.fullmatch(r"PMC\d+", value):
        raise ValueError(f"not a PMCID: {pmcid!r}")
    return value


def idconv_url(identifier: str, email: str) -> str:
    params = {"ids": identifier, "format": "json", "tool": TOOL_NAME}
    if email:
        params["email"] = email
    return f"{IDCONV_URL}?{urllib.parse.urlencode(params)}"


def pmcid_from_idconv(payload: dict) -> str:
    records = payload.get("records") or []
    if not records:
        raise NotInPmc("ID converter returned no record")
    record = records[0]
    pmcid = record.get("pmcid")
    if not pmcid:
        raise NotInPmc(record.get("errmsg") or "no PMCID for this identifier")
    return normalize_pmcid(pmcid)


def latest_version(listing_xml: bytes, pmcid: str) -> int:
    """Pick the highest <pmcid>.<n>/ prefix from an S3 ListObjectsV2 response."""
    root = ET.fromstring(listing_xml)
    pattern = re.compile(rf"^{re.escape(pmcid)}\.(\d+)/$")
    versions = []
    for prefix in root.iter(f"{S3_NS}Prefix"):
        match = pattern.match(prefix.text or "")
        if match:
            versions.append(int(match.group(1)))
    if not versions:
        raise NotInPmc(f"{pmcid} is not in the PMC Article Datasets")
    return max(versions)


def s3_to_https(url: str | None) -> str | None:
    """s3://pmc-oa-opendata/KEY?md5=... -> https://pmc-oa-opendata.s3.amazonaws.com/KEY"""
    if not url:
        return None
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "s3":
        return url
    return f"https://{parsed.netloc}.s3.amazonaws.com{parsed.path}"


def summarize(metadata: dict) -> dict:
    pmcid = metadata.get("pmcid")
    return {
        "pmcid": pmcid,
        "version": metadata.get("version"),
        "doi": metadata.get("doi"),
        "pmid": metadata.get("pmid"),
        "title": metadata.get("title"),
        "license": metadata.get("license_code"),
        "is_pmc_openaccess": bool(metadata.get("is_pmc_openaccess")),
        "is_manuscript": bool(metadata.get("is_manuscript")),
        "is_retracted": bool(metadata.get("is_retracted")),
        "pdf_url": s3_to_https(metadata.get("pdf_url")),
        "xml_url": s3_to_https(metadata.get("xml_url")),
        "text_url": s3_to_https(metadata.get("text_url")),
        "article_url": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/" if pmcid else None,
    }


def resolve_pmcid(args: argparse.Namespace) -> str:
    if args.pmcid:
        return normalize_pmcid(args.pmcid)
    identifier = normalize_doi(args.doi) if args.doi else args.pmid.strip()
    payload = json.loads(http_get(idconv_url(identifier, args.email), args.timeout))
    return pmcid_from_idconv(payload)


def lookup(args: argparse.Namespace) -> dict:
    pmcid = resolve_pmcid(args)
    query = urllib.parse.urlencode({"list-type": "2", "prefix": f"{pmcid}.", "delimiter": "/"})
    version = latest_version(http_get(f"{BUCKET_URL}/?{query}", args.timeout), pmcid)
    key = f"{pmcid}.{version}/{pmcid}.{version}.json"
    return summarize(json.loads(http_get(f"{BUCKET_URL}/{key}", args.timeout)))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Locate a paper in the PMC Article Datasets.")
    ids = p.add_mutually_exclusive_group(required=True)
    ids.add_argument("--doi")
    ids.add_argument("--pmid")
    ids.add_argument("--pmcid")
    p.add_argument("--email", default=os.environ.get("NCBI_EMAIL", ""))
    p.add_argument("--timeout", type=float, default=20.0)
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    requested = args.doi or args.pmid or args.pmcid
    try:
        result = lookup(args)
    except NotInPmc as exc:
        print(json.dumps({"requested": requested, "in_pmc": False, "pdf_url": None, "note": str(exc)}))
        return 3
    except (urllib.error.URLError, ValueError, ET.ParseError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"requested": requested, "in_pmc": True, **result}, ensure_ascii=False))
    return 0 if result["pdf_url"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
