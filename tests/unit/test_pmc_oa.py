from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "paper-research" / "scripts" / "pmc_oa.py"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture(scope="module")
def pmc_oa():
    spec = importlib.util.spec_from_file_location("pmc_oa", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def listing(*prefixes: str) -> bytes:
    body = "".join(f"<CommonPrefixes><Prefix>{p}</Prefix></CommonPrefixes>" for p in prefixes)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
        f"{body}</ListBucketResult>"
    ).encode()


def test_normalize_doi_strips_resolver_prefixes(pmc_oa):
    assert pmc_oa.normalize_doi(" https://doi.org/10.1/abc ") == "10.1/abc"
    assert pmc_oa.normalize_doi("doi:10.1/abc") == "10.1/abc"


def test_normalize_pmcid_accepts_bare_number_and_rejects_garbage(pmc_oa):
    assert pmc_oa.normalize_pmcid("1817752") == "PMC1817752"
    assert pmc_oa.normalize_pmcid("pmc1817752") == "PMC1817752"
    with pytest.raises(ValueError):
        pmc_oa.normalize_pmcid("nonsense")


def test_idconv_error_record_means_not_in_pmc(pmc_oa):
    payload = {"records": [{"requested-id": "10.1126/x", "status": "error", "errmsg": "Identifier not found in PMC"}]}
    with pytest.raises(pmc_oa.NotInPmc, match="not found"):
        pmc_oa.pmcid_from_idconv(payload)


def test_latest_version_picks_highest_and_ignores_longer_ids(pmc_oa):
    xml = listing("PMC181775.1/", "PMC181775.3/", "PMC181775.2/", "PMC1817752.9/")
    assert pmc_oa.latest_version(xml, "PMC181775") == 3


def test_latest_version_without_match_means_not_in_pmc(pmc_oa):
    with pytest.raises(pmc_oa.NotInPmc):
        pmc_oa.latest_version(listing("PMC1817752.1/"), "PMC181775")


def test_s3_urls_become_public_https_without_query(pmc_oa):
    url = "s3://pmc-oa-opendata/PMC1.1/PMC1.1.pdf?md5=abc"
    assert pmc_oa.s3_to_https(url) == "https://pmc-oa-opendata.s3.amazonaws.com/PMC1.1/PMC1.1.pdf"
    assert pmc_oa.s3_to_https(None) is None


def test_main_reports_pdf_for_open_access_article(pmc_oa, monkeypatch, capsys):
    metadata = json.loads((FIXTURES / "pmc_article_metadata.json").read_text())
    responses = {
        "idconv": json.dumps({"records": [{"pmcid": "PMC1817752"}]}).encode(),
        "list": listing("PMC1817752.1/"),
        "json": json.dumps(metadata).encode(),
    }

    def fake_get(url, timeout):
        if url.startswith(pmc_oa.IDCONV_URL):
            return responses["idconv"]
        if "list-type=2" in url:
            assert "prefix=PMC1817752." in url
            return responses["list"]
        assert url.endswith("/PMC1817752.1/PMC1817752.1.json")
        return responses["json"]

    monkeypatch.setattr(pmc_oa, "http_get", fake_get)
    assert pmc_oa.main(["--doi", "10.1371/journal.pone.0000308"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["in_pmc"] is True
    assert out["license"] == "CC BY"
    assert out["is_retracted"] is False
    assert out["pdf_url"] == "https://pmc-oa-opendata.s3.amazonaws.com/PMC1817752.1/PMC1817752.1.pdf"
    assert out["article_url"] == "https://pmc.ncbi.nlm.nih.gov/articles/PMC1817752/"


def test_main_returns_3_when_doi_has_no_pmcid(pmc_oa, monkeypatch, capsys):
    monkeypatch.setattr(
        pmc_oa,
        "http_get",
        lambda url, timeout: json.dumps({"records": [{"errmsg": "Identifier not found in PMC"}]}).encode(),
    )
    assert pmc_oa.main(["--doi", "10.1126/science.1132195"]) == 3
    assert json.loads(capsys.readouterr().out)["in_pmc"] is False
