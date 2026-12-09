#!/usr/bin/env python3
"""
Look up papers in arXiv, OpenAlex and Crossref, and cross-check a DOI.

This script replaces the arxiv-mcp, openalex-mcp, crossref-mcp and doi-mcp MCP
servers. It uses only the Python standard library and public web APIs, so it
needs no registration in any agent and runs the same way everywhere.

Usage:
  paper_lookup.py arxiv search "flash attention" [--max-results 10] [--sort relevance|date] [--category cs.LG]
  paper_lookup.py arxiv get 2205.14135
  paper_lookup.py openalex search "flash attention" [--from-year 2022] [--to-year 2025] [--oa-only]
                                  [--in default|title|title-abstract] [--sort relevance|cited|date]
                                  [--filter 'authorships.author.id:A123'] [--max-results 10]
  paper_lookup.py openalex get 10.48550/arXiv.2205.14135        (DOI, W-id or arXiv id)
  paper_lookup.py openalex cites W7133227460 [--max-results 10]   (works that cite it)
  paper_lookup.py openalex related 10.1371/journal.pone.0000308
  paper_lookup.py openalex entity authors "Tri Dao"               (authors | institutions | sources | topics)
  paper_lookup.py crossref doi 10.1371/journal.pone.0000308
  paper_lookup.py crossref search --title "Sharing detailed research data" [--author Piwowar] [--year 2007]
  paper_lookup.py verify --doi 10.1371/journal.pone.0000308 [--title ... --author ... --year ...]
  paper_lookup.py verify --title "..." --author Piwowar --year 2007        (no DOI: title search)

Output: JSON on stdout. A paper is a candidate object with the same fields as
references/verification.md (article_title, title, doi, url, pdf_url, source,
metadata, ...). `verify` returns a verdict and the evidence behind it.

Exit codes: 0 = found / verified, 3 = not found or unresolved,
            4 = found but needs a human check or does not match (verify only),
            1 = network, API or input error (reported on stderr).

Environment (all optional):
  OPENALEX_API_KEY   free key from https://openalex.org/settings/api. Without it
                     all anonymous callers behind one IP share a small daily budget.
  OPENALEX_MAILTO / CROSSREF_MAILTO / PAPER_RESEARCH_EMAIL
                     contact address for the polite pools; `--email` overrides.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "paper-research/1.1 (https://github.com/yama662607/paper-research)"
ARXIV_API = "https://export.arxiv.org/api/query"
OPENALEX_API = "https://api.openalex.org"
CROSSREF_API = "https://api.crossref.org"
DOI_RESOLVER = "https://doi.org/"
CSL_JSON = "application/vnd.citationstyles.csl+json"

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"
OPENSEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"

OPENALEX_WORK_FIELDS = (
    "id,doi,title,publication_year,publication_date,cited_by_count,open_access,authorships,"
    "primary_location,best_oa_location,type,is_retracted,abstract_inverted_index,ids"
)
CROSSREF_SEARCH_FIELDS = (
    "DOI,title,author,issued,container-title,type,publisher,URL,is-referenced-by-count,score"
)
OPENALEX_ENTITY_FIELDS = {
    "authors": "id,display_name,works_count,cited_by_count,last_known_institutions,orcid",
    "institutions": "id,display_name,works_count,cited_by_count,country_code,ror",
    "sources": "id,display_name,works_count,cited_by_count,type,issn_l,host_organization_name",
    "topics": "id,display_name,works_count,cited_by_count,subfield,field,domain",
}


class NotFound(Exception):
    """The record does not exist in the source."""


class ApiError(Exception):
    """The source could not be reached or answered with an error."""


# --------------------------------------------------------------------------- #
# HTTP


DEADLINE: float | None = None  # monotonic time by which every request must have finished


def redact(text: str) -> str:
    return re.sub(r"((?:api_key|mailto)=)[^&\s]+", r"\1<redacted>", text)


def short_url(url: str) -> str:
    """Host and path only: the query string can hold an API key or a contact address."""
    parts = urllib.parse.urlsplit(url)
    return f"{parts.netloc}{parts.path}"


def http_get(url: str, accept: str | None = None, timeout: float = 30.0, retries: int = 2) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if accept:
        headers["Accept"] = accept
    for attempt in range(retries + 1):
        remaining = None if DEADLINE is None else DEADLINE - time.monotonic()
        if remaining is not None and remaining <= 0:
            raise ApiError(f"time limit reached before asking {urllib.parse.urlsplit(url).netloc}")
        req = urllib.request.Request(url, headers=headers)
        try:
            budget = timeout if remaining is None else max(1.0, min(timeout, remaining))
            with urllib.request.urlopen(req, timeout=budget) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise NotFound(short_url(url)) from None
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(_retry_delay(exc, attempt))
                continue
            body = exc.read()[:300].decode("utf-8", "replace")
            hint = ""
            if exc.code in (402, 403, 429) and "openalex.org" in url:
                hint = " (OpenAlex daily budget? set OPENALEX_API_KEY; free key: https://openalex.org/settings/api)"
            raise ApiError(f"HTTP {exc.code} from {short_url(url)}: {redact(body)}{hint}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt < retries:
                time.sleep(2**attempt)
                continue
            raise ApiError(f"network error for {short_url(url)}: {exc}") from None
    raise ApiError(f"gave up on {short_url(url)}")  # pragma: no cover


def _retry_delay(exc: urllib.error.HTTPError, attempt: int) -> float:
    try:
        return min(float(exc.headers.get("Retry-After", "")), 10.0)
    except (TypeError, ValueError):
        return float(2**attempt)


def get_json(url: str, accept: str = "application/json", timeout: float = 30.0):
    return json.loads(http_get(url, accept=accept, timeout=timeout))


def query_string(params: dict) -> str:
    return urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")}, safe=":,|<>=*")


# --------------------------------------------------------------------------- #
# Normalization


def normalize_doi(doi: str) -> str:
    doi = (doi or "").strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        if doi.lower().startswith(prefix):
            doi = doi[len(prefix):]
            break
    return doi.strip()


DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")


def clean_doi(value: str) -> str:
    """Normalize a pasted DOI (URL, prefix, trailing punctuation) or raise ValueError."""
    raw = (value or "").strip()
    from_url = bool(re.match(r"^(https?://(dx\.)?doi\.org/|doi:)", raw, re.I))
    doi = normalize_doi(raw)
    if from_url:
        doi = re.split(r"[?#]", doi, maxsplit=1)[0]
    doi = doi.rstrip(".,;")
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1]
    if not DOI_RE.match(doi):
        raise ValueError(f"not a DOI: {value!r}")
    return doi


def require_text(value: str | None, label: str) -> str:
    text = " ".join((value or "").split())
    if not text:
        raise ValueError(f"{label} must not be empty")
    return text


MAX_RESULTS = 25


def results_arg(value: str) -> int:
    n = int(value)
    if not 1 <= n <= MAX_RESULTS:
        raise argparse.ArgumentTypeError(f"must be between 1 and {MAX_RESULTS}; narrow the query or search again")
    return n


ARXIV_ID_RE = re.compile(r"^(?:arxiv:)?(?P<id>(?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7}))(?P<v>v\d+)?$", re.I)


def parse_arxiv_id(value: str) -> tuple[str, str] | None:
    """Return (id, version) for an arXiv id or abs/pdf URL, else None. Version may be ''."""
    value = (value or "").strip().rstrip("/")
    m = re.match(r"^https?://arxiv\.org/(?:abs|pdf)/(.+?)(?:\.pdf)?$", value)
    if m:
        value = m.group(1)
    m = re.match(r"^(?:doi:|https?://(?:dx\.)?doi\.org/)?10\.48550/arxiv\.(.+)$", value, re.I)
    if m:
        value = m.group(1)
    m = ARXIV_ID_RE.match(value)
    return (m.group("id"), m.group("v") or "") if m else None


def arxiv_doi(arxiv_id: str) -> str:
    return f"10.48550/arXiv.{arxiv_id}"


def norm_text(value: str | None) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", value or ""))
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not "̀" <= ch <= "ͯ")
    text = re.sub(r"[\W_]+", " ", text.casefold())
    return " ".join(text.split())


def compare_title(expected: str | None, actual: str | None) -> str:
    """exact | subtitle | different | unknown"""
    if not expected or not actual:
        return "unknown"
    a, b = norm_text(expected), norm_text(actual)
    if a == b:
        return "exact"
    if a.startswith(b + " ") or b.startswith(a + " "):
        return "subtitle"
    return "different"


def surname(name: str) -> str:
    name = (name or "").strip()
    if "," in name:
        name = name.split(",", 1)[0]
    return norm_text(name.split()[-1] if name.split() else "")


NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}


def name_words(name: str) -> tuple[list[str], bool]:
    """Comparable words of a personal name, plus whether it contains initials.

    Initials ("A.", "H", "HA") and suffixes (Jr, III) are dropped, unless the name is
    nothing but initials. Hyphenated parts are split ("Min-jun" -> min, jun).
    """
    tokens = []
    for tok in re.split(r"[\s,]+", (name or "").strip()):
        core = tok.strip(".")
        if not core:
            continue
        initial = tok.endswith(".") or len(core) == 1 or (len(core) <= 3 and core.isascii() and core.isalpha() and core.isupper())
        tokens.append((core, initial))
    if tokens and all(initial for _, initial in tokens):
        tokens = [(core, False) for core, _ in tokens]
    words: list[str] = []
    for core, initial in tokens:
        if initial:
            continue
        for part in norm_text(core).split():
            if part not in NAME_SUFFIXES:
                words.append(part)
    return words, any(initial for _, initial in tokens)


def compare_author(expected: str | None, actual_authors: list[str]) -> str:
    """Does the expected name (surname, "Surname HA", "Given Surname", ...) match the first author?"""
    if not expected or not actual_authors:
        return "unknown"
    want, _ = name_words(expected)
    have, has_initial = name_words(actual_authors[0])
    if not want or not have:
        return "unknown"
    if len(want) == 1:
        # Western order puts the surname last; with no initials the name may be surname-first (CJK, Korean).
        ok = want[0] == have[-1] or (not has_initial and want[0] == have[0])
    else:
        ok = all(w in have for w in want)
    return "exact" if ok else "different"


def compare_year(expected: int | None, actual: int | None) -> str:
    if expected is None or actual is None:
        return "unknown"
    if expected == actual:
        return "exact"
    return "adjacent" if abs(expected - actual) == 1 else "different"


# --------------------------------------------------------------------------- #
# Candidate builders (one per source)


def candidate(**fields) -> dict:
    meta = fields.pop("metadata")
    out = {
        "article_title": fields["title"],
        "title": fields["title"],
        "doi": fields.pop("doi", None),
        "url": fields.pop("url", None),
        "pdf_url": fields.pop("pdf_url", None),
        "source": fields.pop("source"),
        "metadata": meta,
    }
    out.update({k: v for k, v in fields.items() if k != "title"})
    return out


def parse_arxiv_entry(entry: ET.Element) -> dict:
    def text(tag: str, ns: str = ATOM) -> str:
        el = entry.find(ns + tag)
        return " ".join((el.text or "").split()) if el is not None else ""

    abs_url = text("id")
    m = re.search(r"arxiv\.org/abs/(.+)$", abs_url)
    versioned = m.group(1) if m else abs_url
    base = re.sub(r"v\d+$", "", versioned)
    pdf_url = next(
        (l.get("href") for l in entry.findall(ATOM + "link") if l.get("title") == "pdf"),
        f"https://arxiv.org/pdf/{versioned}",
    )
    authors = [" ".join((a.findtext(ATOM + "name") or "").split()) for a in entry.findall(ATOM + "author")]
    published = text("published")
    published_doi = text("doi", ARXIV_NS)
    primary = entry.find(ARXIV_NS + "primary_category")
    return candidate(
        title=text("title"),
        doi=published_doi or arxiv_doi(base),
        url=f"https://arxiv.org/abs/{versioned}",
        pdf_url=pdf_url,
        source="arxiv",
        arxiv_id=versioned,
        arxiv_doi=arxiv_doi(base),
        published_doi=published_doi or None,
        metadata={
            "authors": authors,
            "year": int(published[:4]) if published[:4].isdigit() else None,
            "venue": text("journal_ref", ARXIV_NS) or f"arXiv ({primary.get('term') if primary is not None else 'preprint'})",
            "abstract": text("summary"),
            "published": published,
            "updated": text("updated"),
            "categories": [c.get("term") for c in entry.findall(ATOM + "category")],
            "comment": text("comment", ARXIV_NS) or None,
        },
    )


def abstract_from_index(index: dict | None) -> str | None:
    if not index:
        return None
    slots: dict[int, str] = {}
    for word, positions in index.items():
        for pos in positions:
            slots[pos] = word
    return " ".join(slots[i] for i in sorted(slots)) or None


def parse_openalex_work(w: dict) -> dict:
    loc = w.get("primary_location") or {}
    best = w.get("best_oa_location") or {}
    oa = w.get("open_access") or {}
    ids = w.get("ids") or {}
    doi = normalize_doi(w.get("doi") or "") or None
    pdf = best.get("pdf_url") or loc.get("pdf_url")
    return candidate(
        title=w.get("title") or w.get("display_name") or "",
        doi=doi,
        url=(f"https://doi.org/{doi}" if doi else w.get("id")),
        pdf_url=pdf,
        source="openalex",
        openalex_id=w.get("id"),
        arxiv_id=(ids.get("arxiv") or "").replace("https://arxiv.org/abs/", "") or None,
        pmid=(ids.get("pmid") or "").replace("https://pubmed.ncbi.nlm.nih.gov/", "").strip("/") or None,
        pmcid=(ids.get("pmcid") or "").replace("https://www.ncbi.nlm.nih.gov/pmc/articles/", "").strip("/") or None,
        cited_by_count=w.get("cited_by_count"),
        is_retracted=w.get("is_retracted"),
        open_access={"is_oa": oa.get("is_oa"), "status": oa.get("oa_status"), "oa_url": oa.get("oa_url")},
        type=w.get("type"),
        metadata={
            "authors": [(a.get("author") or {}).get("display_name") or "" for a in w.get("authorships") or []],
            "year": w.get("publication_year"),
            "venue": ((loc.get("source") or {}).get("display_name")) or None,
            "abstract": abstract_from_index(w.get("abstract_inverted_index")),
        },
    )


def crossref_year(m: dict) -> int | None:
    for key in ("issued", "published", "published-online", "published-print", "created"):
        parts = ((m.get(key) or {}).get("date-parts") or [[None]])[0]
        if parts and parts[0]:
            return int(parts[0])
    return None


def parse_crossref_work(m: dict) -> dict:
    doi = m.get("DOI")
    authors = [
        " ".join(p for p in (a.get("given"), a.get("family")) if p) or a.get("name", "")
        for a in m.get("author") or []
    ]
    return candidate(
        title=" ".join((m.get("title") or [""])[0].split()),
        doi=doi,
        url=m.get("URL") or (f"https://doi.org/{doi}" if doi else None),
        pdf_url=None,
        source="crossref",
        cited_by_count=m.get("is-referenced-by-count"),
        type=m.get("type"),
        score=m.get("score"),
        metadata={
            "authors": authors,
            "year": crossref_year(m),
            "venue": (m.get("container-title") or [None])[0],
            "publisher": m.get("publisher"),
            "abstract": re.sub(r"<[^>]+>", "", m["abstract"]).strip() if m.get("abstract") else None,
        },
    )


def parse_csl(c: dict) -> dict:
    authors = [
        " ".join(p for p in (a.get("given"), a.get("family")) if p) or a.get("literal", "")
        for a in c.get("author") or []
    ]
    parts = ((c.get("issued") or {}).get("date-parts") or [[None]])[0]
    doi = c.get("DOI")
    return candidate(
        title=" ".join((c.get("title") or "").split()),
        doi=doi,
        url=c.get("URL") or (f"https://doi.org/{doi}" if doi else None),
        pdf_url=None,
        source="doi.org",
        type=c.get("type"),
        metadata={
            "authors": authors,
            "year": int(parts[0]) if parts and parts[0] else None,
            "venue": c.get("container-title") or None,
            "publisher": c.get("publisher"),
            "abstract": re.sub(r"<[^>]+>", "", c["abstract"]).strip() if c.get("abstract") else None,
        },
    )


def brief(c: dict) -> dict:
    """The list view: enough to screen a paper without spending the agent's context on a full record."""
    meta = c["metadata"]
    authors = meta.get("authors") or []
    out = {
        "title": c["title"],
        "year": meta.get("year"),
        "authors": authors[:3] + (["et al."] if len(authors) > 3 else []),
        "venue": meta.get("venue"),
        "doi": c.get("doi"),
        "source": c["source"],
    }
    for key in ("arxiv_id", "openalex_id", "cited_by_count", "is_retracted", "pdf_url"):
        if c.get(key) not in (None, ""):
            out[key] = c[key]
    if not c.get("doi"):
        out["url"] = c.get("url")
    oa = c.get("open_access") or {}
    if oa.get("is_oa") is not None:
        out["oa"] = oa.get("status") or oa.get("is_oa")
    abstract = meta.get("abstract")
    if abstract:
        out["abstract"] = abstract if len(abstract) <= 300 else abstract[:300].rstrip() + "…"
    return out


def present(result: dict, full: bool) -> str:
    """JSON text. Lists of papers use the brief view unless `full`; one paper per line."""
    items = result.get("results")
    if isinstance(items, list):
        if not full:
            items = [brief(r) if isinstance(r, dict) and "metadata" in r else r for r in items]
        head = json.dumps({k: v for k, v in result.items() if k != "results"}, ensure_ascii=False)[:-1]
        body = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in items)
        return f'{head}, "results": [\n{body}\n]}}' if items else f'{head}, "results": []}}'
    return json.dumps(result, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# arXiv


def arxiv_feed(params: dict, timeout: float) -> tuple[list[dict], int]:
    root = ET.fromstring(http_get(f"{ARXIV_API}?{query_string(params)}", timeout=timeout))
    total = int(root.findtext(OPENSEARCH + "totalResults") or 0)
    entries = [parse_arxiv_entry(e) for e in root.findall(ATOM + "entry")]
    # An unknown id returns one error entry instead of an HTTP error.
    entries = [e for e in entries if e["title"] and "/api/errors" not in (e["url"] or "")]
    return entries, total


FIELD_PREFIX_RE = re.compile(r"\b(all|ti|abs|au|cat|co|jr|rn):")


ARXIV_OPERATORS = {"AND": "AND", "OR": "OR", "NOT": "ANDNOT", "ANDNOT": "ANDNOT"}


def arxiv_query(text: str, category: str | None) -> str:
    """Plain words become AND-ed `all:` terms; AND / OR / NOT are kept; field prefixes are kept as typed."""
    if FIELD_PREFIX_RE.search(text):
        query = text
    else:
        parts: list[str] = []
        for tok in re.findall(r'"[^"]+"|\S+', text):
            if tok in ARXIV_OPERATORS and parts and not parts[-1] in ARXIV_OPERATORS.values():
                parts.append(ARXIV_OPERATORS[tok])
                continue
            if parts and parts[-1] not in ARXIV_OPERATORS.values():
                parts.append("AND")
            parts.append(f"all:{tok}")
        query = " ".join(parts)
    return f"({query}) AND cat:{category}" if category else query


def arxiv_search(args) -> dict:
    query = require_text(args.query, "query")
    params = {
        "search_query": arxiv_query(query, args.category),
        "max_results": args.max_results,
        "sortBy": "submittedDate" if args.sort == "date" else "relevance",
        "sortOrder": "descending",
    }
    results, total = arxiv_feed(params, args.timeout)
    return {"query": query, "total": total, "count": len(results), "results": results}


def arxiv_get(args) -> dict:
    parsed = parse_arxiv_id(args.id)
    if not parsed:
        raise ValueError(f"not an arXiv id or URL: {args.id}")
    arxiv_id = parsed[0] + parsed[1]
    results, _ = arxiv_feed({"id_list": arxiv_id, "max_results": 1}, args.timeout)
    if not results:
        raise NotFound(f"arXiv:{arxiv_id}")
    return {"requested": args.id, **results[0]}


# --------------------------------------------------------------------------- #
# OpenAlex


def openalex_params(args, extra: dict) -> dict:
    params = dict(extra)
    key = os.environ.get("OPENALEX_API_KEY")
    if key:
        params["api_key"] = key
    mailto = args.email or os.environ.get("OPENALEX_MAILTO")
    if mailto:
        params["mailto"] = mailto
    return params


def openalex_get(args, path: str, params: dict) -> dict:
    return get_json(f"{OPENALEX_API}/{path}?{query_string(openalex_params(args, params))}", timeout=args.timeout)


def doi_filter_value(doi: str) -> str:
    return "https://doi.org/" + normalize_doi(doi).lower()


def openalex_work_by_ref(args, ref: str, fields: str) -> dict:
    """Fetch one work by W-id, DOI or arXiv id."""
    ref = ref.strip()
    m = re.match(r"^(?:https?://openalex\.org/)?(W\d+)$", ref, re.I)
    if m:
        try:
            return openalex_get(args, f"works/{m.group(1).upper()}", {"select": fields})
        except NotFound:
            raise NotFound(f"OpenAlex {ref}") from None
    arxiv = parse_arxiv_id(ref)
    doi = arxiv_doi(arxiv[0]) if arxiv else clean_doi(ref)
    data = openalex_get(args, "works", {"filter": f"doi:{doi_filter_value(doi)}", "select": fields, "per-page": 1})
    if not data.get("results"):
        raise NotFound(f"OpenAlex has no work for {ref}")
    return data["results"][0]


def openalex_search(args) -> dict:
    filters = []
    q = require_text(args.query, "query")
    params: dict = {"per-page": args.max_results, "select": OPENALEX_WORK_FIELDS}
    field = {"title": "title.search", "title-abstract": "title_and_abstract.search"}.get(args.scope)  # "fulltext" uses search=
    if field:
        filters.append(f"{field}:{q.replace(',', ' ')}")
    else:
        params["search"] = q
    if args.from_year:
        filters.append(f"from_publication_date:{args.from_year}-01-01")
    if args.to_year:
        filters.append(f"to_publication_date:{args.to_year}-12-31")
    if args.oa_only:
        filters.append("is_oa:true")
    if args.filter:
        filters.append(args.filter)
    if filters:
        params["filter"] = ",".join(filters)
    if args.sort == "cited":
        params["sort"] = "cited_by_count:desc"
    elif args.sort == "date":
        params["sort"] = "publication_date:desc"
    data = openalex_get(args, "works", params)
    results = [parse_openalex_work(w) for w in data.get("results", [])]
    return {"query": q, "total": (data.get("meta") or {}).get("count"), "count": len(results), "results": results}


def openalex_get_work(args) -> dict:
    fields = OPENALEX_WORK_FIELDS + ",related_works,referenced_works_count"
    w = openalex_work_by_ref(args, args.ref, fields)
    out = parse_openalex_work(w)
    out["related_works"] = w.get("related_works") or []
    out["referenced_works_count"] = w.get("referenced_works_count")
    arxiv = parse_arxiv_id(args.ref)
    requested = (arxiv_doi(arxiv[0]) if arxiv else clean_doi(args.ref)).lower()
    if out["doi"] and requested.startswith("10.") and out["doi"].lower() != requested:
        out["note"] = (
            f"OpenAlex maps {requested} to a record whose primary DOI is {out['doi']} "
            "(a preprint and its published version are merged). Say which version is cited."
        )
    return {"requested": args.ref, **out}


def openalex_cites(args) -> dict:
    work = openalex_work_by_ref(args, args.ref, "id")
    wid = work["id"].rsplit("/", 1)[-1]
    data = openalex_get(
        args, "works",
        {"filter": f"cites:{wid}", "per-page": args.max_results, "sort": "cited_by_count:desc", "select": OPENALEX_WORK_FIELDS},
    )
    results = [parse_openalex_work(w) for w in data.get("results", [])]
    return {"cited": work["id"], "total": (data.get("meta") or {}).get("count"), "count": len(results), "results": results}


def openalex_related(args) -> dict:
    work = openalex_work_by_ref(args, args.ref, "id,related_works")
    ids = [i.rsplit("/", 1)[-1] for i in (work.get("related_works") or [])][: args.max_results]
    results: list[dict] = []
    if ids:
        data = openalex_get(args, "works", {"filter": "openalex_id:" + "|".join(ids), "per-page": len(ids), "select": OPENALEX_WORK_FIELDS})
        results = [parse_openalex_work(w) for w in data.get("results", [])]
    return {"seed": work["id"], "count": len(results), "results": results}


def openalex_entity(args) -> dict:
    query = require_text(args.query, "query")
    data = openalex_get(args, args.kind, {"search": query, "per-page": args.max_results, "select": OPENALEX_ENTITY_FIELDS[args.kind]})
    results = data.get("results", [])
    return {"kind": args.kind, "query": query, "total": (data.get("meta") or {}).get("count"), "count": len(results), "results": results}


# --------------------------------------------------------------------------- #
# Crossref and the DOI resolver


def crossref_params(args, extra: dict) -> dict:
    params = dict(extra)
    mailto = args.email or os.environ.get("CROSSREF_MAILTO")
    if mailto:
        params["mailto"] = mailto
    return params


def crossref_doi_record(args, doi: str) -> dict:
    path = urllib.parse.quote(normalize_doi(doi), safe="/:;()")
    url = f"{CROSSREF_API}/works/{path}?{query_string(crossref_params(args, {}))}".rstrip("?")
    message = get_json(url, timeout=args.timeout)["message"]
    message.pop("reference", None)
    return message


def crossref_search_items(args, title: str, author: str | None, year: int | None, rows: int) -> list[dict]:
    params = {"query.bibliographic": title, "rows": rows, "select": CROSSREF_SEARCH_FIELDS}
    if author:
        params["query.author"] = author
    if year:
        params["filter"] = f"from-pub-date:{year},until-pub-date:{year}"
    data = get_json(f"{CROSSREF_API}/works?{query_string(crossref_params(args, params))}", timeout=args.timeout)
    return (data.get("message") or {}).get("items", [])


def crossref_doi(args) -> dict:
    doi = clean_doi(args.doi)
    return {"requested": args.doi, **parse_crossref_work(crossref_doi_record(args, doi))}


def crossref_search(args) -> dict:
    title = require_text(args.title, "--title")
    items = crossref_search_items(args, title, args.author, args.year, args.max_results)
    results = [parse_crossref_work(i) for i in items]
    return {"query": title, "count": len(results), "results": results}


def resolver_record(args, doi: str) -> dict:
    path = urllib.parse.quote(normalize_doi(doi), safe="/:;()")
    return get_json(DOI_RESOLVER + path, accept=CSL_JSON, timeout=args.timeout)


# --------------------------------------------------------------------------- #
# verify


def check_candidate(cand: dict, want_title, want_author, want_year) -> dict:
    meta = cand["metadata"]
    return {
        "title": compare_title(want_title, cand["title"]) if want_title else "unchecked",
        "first_author": compare_author(want_author, meta.get("authors") or []) if want_author else "unchecked",
        "year": compare_year(want_year, meta.get("year")) if want_year else "unchecked",
    }


def fetch_doi_sources(args, doi: str) -> tuple[dict, dict, list[str]]:
    """Ask the DOI resolver, Crossref, OpenAlex (and arXiv for arXiv DOIs). Return (found, errors, asked)."""
    found: dict[str, dict] = {}
    errors: dict[str, str] = {}
    arxiv = re.match(r"^10\.48550/arxiv\.(.+)$", doi, re.I)
    fetchers = {
        "doi.org": lambda: parse_csl(resolver_record(args, doi)),
        "crossref": lambda: parse_crossref_work(crossref_doi_record(args, doi)),
        "openalex": lambda: parse_openalex_work(openalex_work_by_ref(args, doi, OPENALEX_WORK_FIELDS)),
    }
    if arxiv:
        # arXiv DOIs are registered with DataCite, never Crossref.
        fetchers.pop("crossref")
        fetchers["arxiv"] = lambda: arxiv_get(argparse.Namespace(id=arxiv.group(1), timeout=args.timeout))
    for name, fetch in fetchers.items():
        try:
            found[name] = fetch()
        except NotFound:
            pass
        except (ApiError, ET.ParseError, ValueError, KeyError) as exc:
            errors[name] = str(exc)
    return found, errors, list(fetchers)


def aggregate(checks: dict[str, dict]) -> dict:
    """Per field: pass (all sources exact), mismatch (all different), partial, unchecked, unknown."""
    summary = {}
    for field in ("title", "first_author", "year"):
        values = [c[field] for c in checks.values() if c[field] != "unknown"]
        if all(c[field] == "unchecked" for c in checks.values()):
            summary[field] = "unchecked"
        elif not values:
            summary[field] = "unknown"
        elif all(v == "exact" for v in values):
            summary[field] = "pass"
        elif all(v == "different" for v in values):
            summary[field] = "mismatch"
        else:
            summary[field] = "partial"
    return summary


def verify_by_doi(args) -> tuple[dict, int]:
    doi = clean_doi(args.doi)
    found, errors, asked = fetch_doi_sources(args, doi)
    if not found:
        if errors:
            raise ApiError("no source answered: " + "; ".join(f"{k}: {v}" for k, v in errors.items()))
        return {
            "verdict": "unresolved", "doi": doi, "searched": asked, "sources": {},
            "reasons": [f"none of {', '.join(asked)} knows this DOI; that does not prove it is fake (a new DOI, or another registry)"],
        }, 3

    checks = {name: check_candidate(c, args.title, args.author, args.year) for name, c in found.items()}
    reasons: list[str] = []

    titles = [c["title"] for c in found.values() if c["title"]]
    disagree = any(compare_title(a, b) in ("different", "subtitle") for i, a in enumerate(titles) for b in titles[i + 1:])
    if disagree:
        reasons.append("the sources disagree on the title")
    if "openalex" in found and found["openalex"]["doi"] and found["openalex"]["doi"].lower() != doi.lower():
        reasons.append(f"OpenAlex maps this DOI to {found['openalex']['doi']} (preprint and published version merged); say which version is cited")
    retracted = [n for n, c in found.items() if c.get("is_retracted")]
    if retracted:
        reasons.append(f"{', '.join(retracted)} flags this work as retracted")
    for name, msg in errors.items():
        reasons.append(f"{name} could not be consulted: {msg}")

    summary = aggregate(checks)
    expected = [f for f in summary if summary[f] != "unchecked"]
    if any(summary[f] == "mismatch" for f in expected):
        verdict = "mismatch"
        reasons.extend(f"{f} does not match the expected value" for f in expected if summary[f] == "mismatch")
    elif not expected:
        verdict = "needs-human-check" if disagree else "resolved"
    elif all(summary[f] == "pass" for f in expected) and not disagree:
        verdict = "verified"
    else:
        verdict = "needs-human-check"
        for f in expected:
            if summary[f] not in ("partial", "unknown"):
                continue
            if f == "year" and any(c["year"] == "adjacent" for c in checks.values()):
                reasons.append("the year differs by one from the expected value (preprint versus published version?)")
            else:
                reasons.append(f"{f} agrees only partly or no source had it")
    if verdict in ("verified", "resolved"):
        if retracted:
            verdict = "needs-human-check"
        elif errors and len(found) < 2:
            verdict = "needs-human-check"
            reasons.append(f"only {', '.join(found)} answered, so this is not called {'verified' if expected else 'resolved'}")

    best = next(found[n] for n in ("crossref", "doi.org", "arxiv", "openalex") if n in found)
    pdf_url = best.get("pdf_url") or next((c["pdf_url"] for c in found.values() if c.get("pdf_url")), None)
    evidence = [{"source": n, "claim": f"{doi} resolves to “{c['title']}” ({c['metadata'].get('year')})"} for n, c in found.items()]
    result = {
        "verdict": verdict,
        "doi": doi,
        "reasons": reasons,
        "checks": summary,
        "canonical": {**best, "pdf_url": pdf_url, "evidence": evidence},
        "searched": asked,
        "sources": {n: {"title": c["title"], "first_author": (c["metadata"].get("authors") or [None])[0], "year": c["metadata"].get("year"), "doi": c.get("doi"), "checks": checks[n]} for n, c in found.items()},
    }
    return result, 0 if verdict in ("verified", "resolved") else 4


def verify_by_title(args) -> tuple[dict, int]:
    title = require_text(args.title, "--title")
    asked = ["crossref", "openalex", "arxiv"]
    candidates: dict[str, dict] = {}
    errors: dict[str, str] = {}

    def add(cand: dict) -> None:
        if cand["doi"]:
            candidates.setdefault(cand["doi"].lower(), cand)

    try:
        for item in crossref_search_items(args, title, args.author, args.year, 5):
            add(parse_crossref_work(item))
    except NotFound:
        pass
    except (ApiError, KeyError) as exc:
        errors["crossref"] = str(exc)
    try:
        data = openalex_get(args, "works", {"filter": "title.search:" + title.replace(",", " "), "per-page": 5, "select": OPENALEX_WORK_FIELDS})
        for w in data.get("results", []):
            add(parse_openalex_work(w))
    except NotFound:
        pass
    except (ApiError, KeyError) as exc:
        errors["openalex"] = str(exc)
    try:
        entries, _ = arxiv_feed({"search_query": 'ti:"' + title.replace('"', " ") + '"', "max_results": 5}, args.timeout)
        for entry in entries:
            add(entry)
    except NotFound:
        pass
    except (ApiError, ET.ParseError) as exc:
        errors["arxiv"] = str(exc)
    if not candidates and len(errors) == len(asked):
        raise ApiError("no source answered: " + "; ".join(f"{k}: {v}" for k, v in errors.items()))

    rows = []
    for c in candidates.values():
        rows.append({**brief(c), "checks": check_candidate(c, title, args.author, args.year)})
    by_doi = {c["doi"].lower(): c for c in candidates.values()}
    exact_title = [r for r in rows if r["checks"]["title"] == "exact"]

    def fits(r: dict) -> bool:  # every field the caller supplied agrees
        return all(r["checks"][f] in ("exact", "unchecked") for f in ("first_author", "year"))

    passing = [r for r in exact_title if fits(r)]
    siblings = [r for r in rows if r["checks"]["title"] == "subtitle" and fits(r)]
    reasons = [f"{n} could not be consulted: {m}" for n, m in errors.items()]

    if not exact_title:
        verdict, code = "unresolved", 3
        reasons.append(f"none of {', '.join(asked)} has a record with this title; that does not prove the paper is fake (a new preprint, or another registry)")
    elif not passing:
        verdict, code = "needs-human-check", 4
        reasons.append("the title matches but the first author or year does not")
    elif len(passing) > 1:
        verdict, code = "needs-human-check", 4
        listed = ", ".join(r["doi"] for r in passing)
        reasons.append(f"the same title maps to several DOIs ({listed}), for example a preprint and its published version; choose one and say which")
    elif not (args.author and args.year):
        verdict, code = "needs-human-check", 4
        reasons.append("title-only matches are not accepted: give --author and --year, and check again")
    elif errors:
        verdict, code = "needs-human-check", 4
        reasons.append("a match exists, but a source was unavailable, so it cannot be called verified")
    elif siblings:
        verdict, code = "needs-human-check", 4
        reasons.append("another record has this title plus a subtitle (a numbered series?); check which one is meant")
    else:
        verdict, code = "verified", 0

    result = {"verdict": verdict, "reasons": reasons, "searched": asked, "candidates": rows}
    if verdict == "verified":
        top = by_doi[passing[0]["doi"].lower()]
        result["canonical"] = {**top, "evidence": [{"source": top["source"], "claim": "title, first author and year all match the request"}]}
    return result, code


def verify(args) -> tuple[dict, int]:
    if args.doi:
        return verify_by_doi(args)
    if not args.title:
        raise ValueError("verify needs --doi or --title")
    return verify_by_title(args)


# --------------------------------------------------------------------------- #
# CLI


def build_parser() -> argparse.ArgumentParser:
    # Shared options may be given before or after the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--email", default=argparse.SUPPRESS, help="contact address for the polite pools (default: $PAPER_RESEARCH_EMAIL)")
    common.add_argument("--timeout", type=float, default=argparse.SUPPRESS, help="seconds per request (default 30)")
    common.add_argument("--deadline", type=float, default=argparse.SUPPRESS, help="seconds for the whole command (default 90)")
    common.add_argument("--full", action="store_true", default=argparse.SUPPRESS,
                        help="print complete records; lists of papers are brief by default")

    # No set_defaults() here: the shared option objects belong to every sub-parser too, so a default set on this
    # parser would overwrite a value given before the subcommand. parse_args() fills the defaults afterwards.
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, parents=[common])
    sub = p.add_subparsers(dest="source", required=True, metavar="{arxiv,openalex,crossref,verify}")

    def leaf(group, name, help_text):
        return group.add_parser(name, help=help_text, description=help_text, parents=[common])

    ax = sub.add_parser("arxiv", help="search or fetch arXiv preprints").add_subparsers(dest="action", required=True)
    s = leaf(ax, "search", "search arXiv; plain words are AND-ed, AND/OR/NOT and field prefixes (ti: au: abs: cat:) work")
    s.add_argument("query")
    s.add_argument("--max-results", type=results_arg, default=10)
    s.add_argument("--sort", choices=["relevance", "date"], default="relevance")
    s.add_argument("--category", help="for example cs.LG")
    s.set_defaults(func=arxiv_search)
    g = leaf(ax, "get", "fetch one arXiv record by id (2205.14135, with or without version), abs/pdf URL or arXiv DOI")
    g.add_argument("id")
    g.set_defaults(func=arxiv_get)

    oa = sub.add_parser("openalex", help="search OpenAlex; citations, related works, authors, institutions").add_subparsers(dest="action", required=True)
    s = leaf(oa, "search", "search works; quote a phrase to match it exactly")
    s.add_argument("query")
    s.add_argument("--max-results", type=results_arg, default=10)
    s.add_argument("--from-year", type=int)
    s.add_argument("--to-year", type=int)
    s.add_argument("--oa-only", action="store_true", help="open-access works only")
    s.add_argument("--in", dest="scope", choices=["title-abstract", "title", "fulltext"], default="title-abstract",
                   help="where to look for the words (default title-abstract; fulltext is noisy)")
    s.add_argument("--sort", choices=["relevance", "cited", "date"], default="relevance")
    s.add_argument("--filter", help="extra OpenAlex filter, e.g. authorships.author.id:A5091734792")
    s.set_defaults(func=openalex_search)
    for name, fn, text in (
        ("get", openalex_get_work, "one work by DOI, OpenAlex W-id or arXiv id, with citations, OA status and related works"),
        ("cites", openalex_cites, "works that cite the given work, most cited first"),
        ("related", openalex_related, "OpenAlex's related works for the given work"),
    ):
        x = leaf(oa, name, text)
        x.add_argument("ref", help="DOI, OpenAlex W-id or arXiv id")
        if name != "get":
            x.add_argument("--max-results", type=results_arg, default=10)
        x.set_defaults(func=fn)
    e = leaf(oa, "entity", "search authors, institutions, sources or topics")
    e.add_argument("kind", choices=sorted(OPENALEX_ENTITY_FIELDS))
    e.add_argument("query")
    e.add_argument("--max-results", type=results_arg, default=5)
    e.set_defaults(func=openalex_entity)

    cr = sub.add_parser("crossref", help="Crossref records by DOI or bibliographic search").add_subparsers(dest="action", required=True)
    d = leaf(cr, "doi", "the Crossref record of one DOI")
    d.add_argument("doi")
    d.set_defaults(func=crossref_doi)
    s = leaf(cr, "search", "search by title, optionally narrowed by first author and year")
    s.add_argument("--title", required=True)
    s.add_argument("--author")
    s.add_argument("--year", type=int)
    s.add_argument("--max-results", type=results_arg, default=5)
    s.set_defaults(func=crossref_search)

    v = sub.add_parser("verify", help="cross-check a DOI, or a title + author + year, against several databases",
                       description="Cross-check a DOI (or a title) against the DOI resolver, Crossref, OpenAlex and arXiv. "
                                   "Only the fields you pass are compared.", parents=[common])
    v.add_argument("--doi")
    v.add_argument("--title")
    v.add_argument("--author", help="first author: a surname, 'Surname HA', or a full name")
    v.add_argument("--year", type=int)
    v.set_defaults(func=verify)
    return p


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    args = build_parser().parse_args(argv)
    defaults = {"email": os.environ.get("PAPER_RESEARCH_EMAIL", ""), "timeout": 30.0, "deadline": 90.0, "full": False}
    for key, value in defaults.items():
        if not hasattr(args, key):
            setattr(args, key, value)
    return args


def main(argv: list[str] | None = None) -> int:
    global DEADLINE
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args(argv)
    DEADLINE = time.monotonic() + args.deadline
    try:
        result = args.func(args)
    except NotFound as exc:
        print(json.dumps({"found": False, "note": f"not found: {exc}"}, ensure_ascii=False))
        return 3
    except (ApiError, ValueError, ET.ParseError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        DEADLINE = None
    code = 0
    if isinstance(result, tuple):
        result, code = result
    elif result.get("count") == 0:
        code = 3
    print(present(result, args.full))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
