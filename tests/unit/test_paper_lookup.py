from __future__ import annotations

import importlib.util
import io
import json
import urllib.error
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "paper-research" / "scripts" / "paper_lookup.py"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"

PIWOWAR_TITLE = "Sharing Detailed Research Data Is Associated with Increased Citation Rate"
FLASH_TITLE = "FlashAttention: Fast and Memory-Efficient Exact Attention with IO-Awareness"


@pytest.fixture(scope="module")
def pl():
    spec = importlib.util.spec_from_file_location("paper_lookup", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fixture_json(name: str):
    return json.loads(fixture_bytes(name))


def fake_network(pl, monkeypatch, routes):
    """Route http_get by URL substring. A route value may be bytes or an exception."""
    calls: list[str] = []

    def fake(url, accept=None, timeout=30.0, retries=2):
        calls.append(url)
        for needle, value in routes:
            if needle in url:
                if isinstance(value, Exception):
                    raise value
                return value
        raise pl.NotFound(url)

    monkeypatch.setattr(pl, "http_get", fake)
    return calls


def run(pl, capsys, *argv):
    code = pl.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


# --------------------------------------------------------------------------- #
# normalization and comparison


def test_normalize_doi_strips_resolver_prefixes(pl):
    assert pl.normalize_doi(" https://doi.org/10.1/abc ") == "10.1/abc"
    assert pl.normalize_doi("doi:10.1/abc") == "10.1/abc"


@pytest.mark.parametrize(
    "value, expected",
    [
        ("2205.14135", ("2205.14135", "")),
        ("arXiv:2205.14135v2", ("2205.14135", "v2")),
        ("https://arxiv.org/abs/2205.14135v2", ("2205.14135", "v2")),
        ("https://arxiv.org/pdf/2205.14135.pdf", ("2205.14135", "")),
        ("hep-th/9901001", ("hep-th/9901001", "")),
        ("10.1371/journal.pone.0000308", None),
        ("not an id", None),
    ],
)
def test_parse_arxiv_id(pl, value, expected):
    assert pl.parse_arxiv_id(value) == expected


def test_title_comparison_ignores_case_punctuation_markup_and_accents(pl):
    assert pl.compare_title("Attention Is All You Need", "attention is all you need!") == "exact"
    assert pl.compare_title("A <i>Novel</i> Method", "A Novel Method") == "exact"
    assert pl.compare_title("Réseaux de neurones", "Reseaux de neurones") == "exact"
    assert pl.compare_title("FlashAttention: Fast", "FlashAttention – Fast") == "exact"


def test_title_comparison_separates_subtitles_and_different_papers(pl):
    assert pl.compare_title("Deep Learning", "Deep Learning: A Survey") == "subtitle"
    assert pl.compare_title("Deep Learning", "Shallow Learning") == "different"
    assert pl.compare_title("", "Deep Learning") == "unknown"


def test_author_comparison_uses_the_surname_of_the_first_author(pl):
    authors = ["Heather A. Piwowar", "Roger S. Day"]
    assert pl.compare_author("Piwowar", authors) == "exact"
    assert pl.compare_author("Heather Piwowar", authors) == "exact"
    assert pl.compare_author("Piwowar, H.", authors) == "exact"
    assert pl.compare_author("Day", authors) == "different"
    assert pl.compare_author("Piwowar", []) == "unknown"
    assert pl.compare_author("Berg", ["Anna van der Berg"]) == "exact"


def test_year_comparison_flags_off_by_one(pl):
    assert pl.compare_year(2022, 2022) == "exact"
    assert pl.compare_year(2022, 2023) == "adjacent"
    assert pl.compare_year(2022, 2010) == "different"
    assert pl.compare_year(None, 2022) == "unknown"


# --------------------------------------------------------------------------- #
# record parsing


def test_arxiv_entry_becomes_a_candidate(pl):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(fixture_bytes("lookup_arxiv_2205.14135.xml"))
    cand = pl.parse_arxiv_entry(root.find(pl.ATOM + "entry"))
    assert cand["title"] == cand["article_title"] == FLASH_TITLE
    assert cand["arxiv_id"].startswith("2205.14135v")
    assert cand["doi"] == "10.48550/arXiv.2205.14135"
    assert cand["pdf_url"] == f"https://arxiv.org/pdf/{cand['arxiv_id']}"
    assert cand["metadata"]["authors"][0] == "Tri Dao"
    assert cand["metadata"]["year"] == 2022
    assert cand["source"] == "arxiv"


def test_openalex_work_becomes_a_candidate_with_abstract(pl):
    work = fixture_json("lookup_openalex_work_flash.json")["results"][0]
    cand = pl.parse_openalex_work(work)
    assert cand["title"] == FLASH_TITLE
    assert cand["doi"] == "10.52202/068431-1189"
    assert cand["arxiv_id"] == "2205.14135"
    assert cand["metadata"]["authors"][0] == "Tri Dao"
    assert cand["metadata"]["venue"] == "neural information processing systems"
    assert cand["metadata"]["abstract"].startswith("Transformers are slow")
    assert cand["open_access"]["is_oa"] is True
    assert cand["cited_by_count"] > 1000


def test_abstract_is_rebuilt_in_word_order(pl):
    assert pl.abstract_from_index({"b": [1], "a": [0], "c": [2, 3]}) == "a b c c"
    assert pl.abstract_from_index(None) is None


def test_crossref_work_becomes_a_candidate(pl):
    cand = pl.parse_crossref_work(fixture_json("lookup_crossref_piwowar.json")["message"])
    assert cand["title"] == PIWOWAR_TITLE
    assert cand["doi"] == "10.1371/journal.pone.0000308"
    assert cand["metadata"]["authors"][0] == "Heather A. Piwowar"
    assert cand["metadata"]["year"] == 2007
    assert cand["metadata"]["venue"] == "PLoS ONE"


def test_csl_record_becomes_a_candidate(pl):
    cand = pl.parse_csl(fixture_json("lookup_csl_arxiv_2205.14135.json"))
    assert cand["title"] == FLASH_TITLE
    assert cand["metadata"]["year"] == 2022
    assert cand["source"] == "doi.org"


def test_arxiv_query_building(pl):
    assert pl.arxiv_query("flash attention", None) == "all:flash AND all:attention"
    assert pl.arxiv_query('"flash attention" kernels', None) == 'all:"flash attention" AND all:kernels'
    assert pl.arxiv_query("ti:flash AND au:Dao", None) == "ti:flash AND au:Dao"
    assert pl.arxiv_query("transformers", "cs.LG") == "(all:transformers) AND cat:cs.LG"


# --------------------------------------------------------------------------- #
# HTTP behaviour


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(code: int, url: str = "https://api.example/x", headers=None):
    return urllib.error.HTTPError(url, code, "err", headers or {}, io.BytesIO(b"body"))


def test_http_get_retries_a_rate_limit_then_succeeds(pl, monkeypatch):
    attempts = iter([http_error(429, headers={"Retry-After": "0"}), FakeResponse(b"ok")])

    def fake_urlopen(req, timeout=None):
        item = next(attempts)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(pl.time, "sleep", lambda s: None)
    assert pl.http_get("https://api.example/x") == b"ok"


def test_http_get_maps_404_to_not_found_and_hides_the_api_key(pl, monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise http_error(404, req.full_url)

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(pl.NotFound) as exc:
        pl.http_get("https://api.openalex.org/works?api_key=SECRET123&x=1")
    assert "SECRET123" not in str(exc.value)


def test_http_get_error_hints_at_the_openalex_budget(pl, monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise http_error(429, req.full_url)

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(pl.time, "sleep", lambda s: None)
    with pytest.raises(pl.ApiError) as exc:
        pl.http_get("https://api.openalex.org/works?api_key=SECRET123", retries=0)
    assert "OPENALEX_API_KEY" in str(exc.value)
    assert "SECRET123" not in str(exc.value)


def test_openalex_requests_carry_the_key_and_mailto_from_the_environment(pl, monkeypatch, capsys):
    monkeypatch.setenv("OPENALEX_API_KEY", "KEY-FOR-TEST")
    monkeypatch.setenv("OPENALEX_MAILTO", "me@example.org")
    payload = json.dumps({"meta": {"count": 0}, "results": []}).encode()
    calls = fake_network(pl, monkeypatch, [("api.openalex.org/works", payload)])
    code, out, _ = run(pl, capsys, "openalex", "search", "anything")
    assert code == 3  # no results
    assert "api_key=KEY-FOR-TEST" in calls[0] and "mailto=me%40example.org" in calls[0]
    assert "KEY-FOR-TEST" not in out


# --------------------------------------------------------------------------- #
# commands


def test_openalex_get_by_arxiv_id_notes_the_merged_published_version(pl, monkeypatch, capsys):
    fake_network(pl, monkeypatch, [("api.openalex.org/works", fixture_bytes("lookup_openalex_work_flash.json"))])
    code, out, _ = run(pl, capsys, "openalex", "get", "arXiv:2205.14135")
    data = json.loads(out)
    assert code == 0
    assert data["doi"] == "10.52202/068431-1189"
    assert "published version" in data["note"]
    assert len(data["related_works"]) > 0


def test_search_with_no_results_exits_3(pl, monkeypatch, capsys):
    empty = b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"><opensearch:totalResults>0</opensearch:totalResults></feed>'
    fake_network(pl, monkeypatch, [("export.arxiv.org", empty)])
    code, out, _ = run(pl, capsys, "arxiv", "search", "zzzz")
    assert code == 3
    assert json.loads(out)["count"] == 0


def test_an_unknown_arxiv_id_exits_3(pl, monkeypatch, capsys):
    error_feed = (
        b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">'
        b"<opensearch:totalResults>1</opensearch:totalResults><entry><id>http://arxiv.org/api/errors#x</id>"
        b"<title>Error</title><summary>incorrect id format</summary></entry></feed>"
    )
    fake_network(pl, monkeypatch, [("export.arxiv.org", error_feed)])
    code, out, _ = run(pl, capsys, "arxiv", "get", "9999.99999")
    assert code == 3
    assert json.loads(out)["found"] is False


def test_network_failure_exits_1_with_a_message_on_stderr(pl, monkeypatch, capsys):
    fake_network(pl, monkeypatch, [("api.crossref.org", pl.ApiError("network error"))])
    code, out, err = run(pl, capsys, "crossref", "doi", "10.1371/x")
    assert code == 1 and out == "" and "network error" in err


# --------------------------------------------------------------------------- #
# verify by DOI

def piwowar_network(pl, monkeypatch, openalex_title=PIWOWAR_TITLE, down=()):
    csl = {
        "title": PIWOWAR_TITLE,
        "DOI": "10.1371/journal.pone.0000308",
        "author": [{"given": "Heather A.", "family": "Piwowar"}],
        "issued": {"date-parts": [[2007, 3, 21]]},
    }
    openalex = {
        "meta": {"count": 1},
        "results": [
            {
                "id": "https://openalex.org/W1",
                "doi": "https://doi.org/10.1371/journal.pone.0000308",
                "title": openalex_title,
                "publication_year": 2007,
                "authorships": [{"author": {"display_name": "Heather A. Piwowar"}}],
            }
        ],
    }
    routes = {
        "crossref": ("api.crossref.org/works/10.1371", fixture_bytes("lookup_crossref_piwowar.json")),
        "doi.org": ("doi.org/10.1371", json.dumps(csl).encode()),
        "openalex": ("api.openalex.org/works", json.dumps(openalex).encode()),
    }
    outage = pl.ApiError("network error for example.org: boom")
    return fake_network(pl, monkeypatch, [(needle, outage if name in down else body) for name, (needle, body) in routes.items()])


def verify(pl, capsys, *argv):
    code, out, err = run(pl, capsys, "verify", *argv)
    return code, json.loads(out), err


def test_verify_accepts_a_claim_that_every_source_confirms(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch)
    code, data, _ = verify(pl, capsys, "--doi", "https://doi.org/10.1371/journal.pone.0000308",
                           "--title", PIWOWAR_TITLE.upper(), "--author", "Piwowar", "--year", "2007")
    assert code == 0 and data["verdict"] == "verified"
    assert set(data["sources"]) == {"doi.org", "crossref", "openalex"}
    assert data["canonical"]["source"] == "crossref"
    assert len(data["canonical"]["evidence"]) == 3


def test_verify_without_a_claim_only_resolves(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch)
    code, data, _ = verify(pl, capsys, "--doi", "10.1371/journal.pone.0000308")
    assert code == 0 and data["verdict"] == "resolved"


def test_verify_reports_a_mismatch(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch)
    code, data, _ = verify(pl, capsys, "--doi", "10.1371/journal.pone.0000308", "--author", "Smith", "--year", "2015")
    assert code == 4 and data["verdict"] == "mismatch"
    assert data["checks"]["first_author"] == "mismatch" and data["checks"]["year"] == "mismatch"


def test_verify_flags_an_off_by_one_year_for_a_human(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch)
    code, data, _ = verify(pl, capsys, "--doi", "10.1371/journal.pone.0000308", "--year", "2008")
    assert code == 4 and data["verdict"] == "needs-human-check"
    assert any("differs by one" in r for r in data["reasons"])


def test_verify_flags_sources_that_disagree_on_the_title(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch, openalex_title="A completely different title")
    code, data, _ = verify(pl, capsys, "--doi", "10.1371/journal.pone.0000308")
    assert code == 4 and data["verdict"] == "needs-human-check"
    assert any("disagree" in r for r in data["reasons"])


def test_verify_an_unknown_doi_is_unresolved(pl, monkeypatch, capsys):
    fake_network(pl, monkeypatch, [])  # every source answers 404
    code, data, _ = verify(pl, capsys, "--doi", "10.9999/nope")
    assert code == 3 and data["verdict"] == "unresolved"


def test_verify_never_calls_unresolved_when_a_source_was_down(pl, monkeypatch, capsys):
    fake_network(pl, monkeypatch, [("doi.org", pl.ApiError("boom")), ("api.crossref.org", pl.ApiError("boom")),
                                   ("api.openalex.org", pl.ApiError("boom"))])
    code, out, err = run(pl, capsys, "verify", "--doi", "10.9999/nope")
    assert code == 1 and "no source answered" in err


def test_verify_an_arxiv_doi_uses_arxiv_and_explains_the_merged_openalex_record(pl, monkeypatch, capsys):
    calls = fake_network(
        pl,
        monkeypatch,
        [
            ("doi.org/10.48550", fixture_bytes("lookup_csl_arxiv_2205.14135.json")),
            ("export.arxiv.org", fixture_bytes("lookup_arxiv_2205.14135.xml")),
            ("api.openalex.org/works", fixture_bytes("lookup_openalex_work_flash.json")),
        ],
    )
    code, data, _ = verify(pl, capsys, "--doi", "10.48550/arXiv.2205.14135", "--title", FLASH_TITLE,
                           "--author", "Dao", "--year", "2022")
    assert code == 0 and data["verdict"] == "verified"
    assert "crossref" not in data["sources"] and "arxiv" in data["sources"]
    assert not any("api.crossref.org" in url for url in calls), "arXiv DOIs are DataCite DOIs, so Crossref is never asked"
    assert any("preprint and published version merged" in r for r in data["reasons"])


def test_a_retracted_work_is_never_plainly_verified(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch)
    original = pl.parse_openalex_work

    def retracted(work):
        cand = original(work)
        cand["is_retracted"] = True
        return cand

    monkeypatch.setattr(pl, "parse_openalex_work", retracted)
    code, data, _ = verify(pl, capsys, "--doi", "10.1371/journal.pone.0000308", "--author", "Piwowar")
    assert code == 4 and data["verdict"] == "needs-human-check"
    assert any("retracted" in r for r in data["reasons"])


# --------------------------------------------------------------------------- #
# verify by title


EMPTY_ARXIV = (b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">'
               b"<opensearch:totalResults>0</opensearch:totalResults></feed>")


def title_network(pl, monkeypatch, crossref_items, openalex_results=(), arxiv=EMPTY_ARXIV):
    crossref = {"message": {"items": crossref_items}}
    openalex = {"meta": {"count": len(openalex_results)}, "results": list(openalex_results)}
    return fake_network(pl, monkeypatch, [("api.crossref.org/works", json.dumps(crossref).encode()),
                                          ("api.openalex.org/works", json.dumps(openalex).encode()),
                                          ("export.arxiv.org", arxiv)])


def crossref_item(doi, title=PIWOWAR_TITLE, year=2007, family="Piwowar"):
    return {"DOI": doi, "title": [title], "author": [{"given": "H.", "family": family}], "issued": {"date-parts": [[year]]}}


def test_title_verification_needs_author_and_year(pl, monkeypatch, capsys):
    title_network(pl, monkeypatch, [crossref_item("10.1/a")])
    code, data, _ = verify(pl, capsys, "--title", PIWOWAR_TITLE)
    assert code == 4 and data["verdict"] == "needs-human-check"
    assert any("title-only" in r for r in data["reasons"])


def test_title_verification_accepts_one_exact_match(pl, monkeypatch, capsys):
    title_network(pl, monkeypatch, [crossref_item("10.1/a"), crossref_item("10.1/b", title="Something else")])
    code, data, _ = verify(pl, capsys, "--title", PIWOWAR_TITLE, "--author", "Piwowar", "--year", "2007")
    assert code == 0 and data["verdict"] == "verified"
    assert data["canonical"]["doi"] == "10.1/a"


def test_title_verification_refuses_to_choose_between_versions(pl, monkeypatch, capsys):
    title_network(pl, monkeypatch, [crossref_item("10.1038/npre.1"), crossref_item("10.1371/pone.1")])
    code, data, _ = verify(pl, capsys, "--title", PIWOWAR_TITLE, "--author", "Piwowar", "--year", "2007")
    assert code == 4 and data["verdict"] == "needs-human-check"
    assert "canonical" not in data
    assert any("several DOIs" in r for r in data["reasons"])


def test_title_verification_notices_a_different_author(pl, monkeypatch, capsys):
    title_network(pl, monkeypatch, [crossref_item("10.1/a", family="Someone")])
    code, data, _ = verify(pl, capsys, "--title", PIWOWAR_TITLE, "--author", "Piwowar", "--year", "2007")
    assert code == 4 and "first author or year" in data["reasons"][0]


def test_a_title_nobody_has_is_unresolved(pl, monkeypatch, capsys):
    title_network(pl, monkeypatch, [crossref_item("10.1/a", title="Unrelated")])
    code, data, _ = verify(pl, capsys, "--title", "Quantum banana kinesins", "--author", "X", "--year", "2024")
    assert code == 3 and data["verdict"] == "unresolved"


def test_verify_requires_a_doi_or_a_title(pl, capsys):
    code, _, err = run(pl, capsys, "verify")
    assert code == 1 and "--doi or --title" in err


# --------------------------------------------------------------------------- #
# regressions found in review


def test_verify_is_not_called_verified_when_only_one_source_answered(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch, down=("doi.org", "crossref"))
    code, data, _ = verify(pl, capsys, "--doi", "10.1371/journal.pone.0000308", "--title", PIWOWAR_TITLE,
                           "--author", "Piwowar", "--year", "2007")
    assert code == 4 and data["verdict"] == "needs-human-check"
    assert list(data["sources"]) == ["openalex"]
    assert any("only openalex answered" in r for r in data["reasons"])
    assert not any("retracted" in r for r in data["reasons"]), "error text must not be read as a retraction flag"


def test_verify_stays_verified_when_one_of_three_sources_is_down(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch, down=("openalex",))
    code, data, _ = verify(pl, capsys, "--doi", "10.1371/journal.pone.0000308", "--title", PIWOWAR_TITLE,
                           "--author", "Piwowar", "--year", "2007")
    assert code == 0 and data["verdict"] == "verified"
    assert any("openalex could not be consulted" in r for r in data["reasons"])


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("10.1371/journal.pone.0000308.", "10.1371/journal.pone.0000308"),
        (" https://doi.org/10.1371/journal.pone.0000308?utm_source=x#top ", "10.1371/journal.pone.0000308"),
        ("doi:10.1371/journal.pone.0000308,", "10.1371/journal.pone.0000308"),
        ("10.1016/S0006-3495(78)85330-0)", "10.1016/S0006-3495(78)85330-0"),
        ("10.1002/(SICI)1097-4571(199806)49:8<693::AID-ASI4>3.0.CO;2-O", "10.1002/(SICI)1097-4571(199806)49:8<693::AID-ASI4>3.0.CO;2-O"),
    ],
)
def test_clean_doi_accepts_pasted_forms(pl, raw, expected):
    assert pl.clean_doi(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "doi:", "https://doi.org/", "10.1/x", "hello", "W1234"])
def test_clean_doi_rejects_non_dois(pl, raw):
    with pytest.raises(ValueError):
        pl.clean_doi(raw)


@pytest.mark.parametrize(
    "argv",
    [
        ("crossref", "doi", ""),
        ("openalex", "get", ""),
        ("openalex", "cites", "   "),
        ("openalex", "search", ""),
        ("openalex", "entity", "authors", " "),
        ("arxiv", "search", "  "),
        ("crossref", "search", "--title", ""),
        ("verify", "--doi", " "),
        ("verify", "--title", ""),
        ("verify",),
    ],
)
def test_empty_input_is_an_error_and_asks_no_source(pl, monkeypatch, capsys, argv):
    calls = fake_network(pl, monkeypatch, [])
    code, out, err = run(pl, capsys, *argv)
    assert code == 1 and out == "" and err.startswith("error:")
    assert calls == []


@pytest.mark.parametrize(
    "want, actual",
    [
        ("Piwowar", "Heather A. Piwowar"),
        ("Piwowar HA", "Heather A. Piwowar"),
        ("Piwowar H A", "Heather A. Piwowar"),
        ("Piwowar, H. A.", "Heather A. Piwowar"),
        ("H. A. Piwowar", "Heather A. Piwowar"),
        ("Heather Piwowar", "Heather A. Piwowar"),
        ("Smith", "John Smith Jr."),
        ("Smith", "John Smith III"),
        ("山本", "山本 太郎"),
        ("Kim", "Kim Min-jun"),
        ("LI", "Wei Li"),
        ("van der Berg", "Anna van der Berg"),
    ],
)
def test_author_forms_that_name_the_same_person_match(pl, want, actual):
    assert pl.compare_author(want, [actual]) == "exact"


@pytest.mark.parametrize(
    "want, actual",
    [
        ("Day", "Heather A. Piwowar"),
        ("Heather", "Heather A. Piwowar"),
        ("Heather Smith", "Heather A. Piwowar"),
        ("Piwowar", "Roger S. Day"),
        ("Smith", "John Smithson"),
    ],
)
def test_different_people_do_not_match(pl, want, actual):
    assert pl.compare_author(want, [actual]) == "different"


def test_a_common_citation_form_no_longer_counts_as_a_mismatch(pl, monkeypatch, capsys):
    piwowar_network(pl, monkeypatch)
    code, data, _ = verify(pl, capsys, "--doi", "10.1371/journal.pone.0000308", "--author", "Piwowar HA")
    assert code == 0 and data["verdict"] == "verified"


def test_arxiv_query_keeps_boolean_operators(pl):
    assert pl.arxiv_query("kinesin AND microtubule", None) == "all:kinesin AND all:microtubule"
    assert pl.arxiv_query("kinesin OR dynein", None) == "all:kinesin OR all:dynein"
    assert pl.arxiv_query("kinesin NOT dynein", None) == "all:kinesin ANDNOT all:dynein"
    assert pl.arxiv_query("AND kinesin", None) == "all:AND AND all:kinesin"  # a leading operator is just a word


@pytest.mark.parametrize(
    "value, expected",
    [
        ("10.48550/arXiv.2205.14135", ("2205.14135", "")),
        ("https://doi.org/10.48550/arxiv.2205.14135v2", ("2205.14135", "v2")),
        ("https://arxiv.org/abs/2205.14135/", ("2205.14135", "")),
    ],
)
def test_arxiv_ids_in_more_forms(pl, value, expected):
    assert pl.parse_arxiv_id(value) == expected


def test_title_verification_also_searches_arxiv(pl, monkeypatch, capsys):
    calls = title_network(pl, monkeypatch, [], arxiv=fixture_bytes("lookup_arxiv_2205.14135.xml"))
    code, data, _ = verify(pl, capsys, "--title", FLASH_TITLE, "--author", "Dao", "--year", "2022")
    assert code == 0 and data["verdict"] == "verified"
    assert data["canonical"]["source"] == "arxiv" and data["canonical"]["doi"] == "10.48550/arXiv.2205.14135"
    assert data["searched"] == ["crossref", "openalex", "arxiv"]
    assert any("export.arxiv.org" in url for url in calls)


def test_unresolved_says_what_was_searched_and_that_it_proves_nothing(pl, monkeypatch, capsys):
    title_network(pl, monkeypatch, [])
    code, data, _ = verify(pl, capsys, "--title", "Quantum banana kinesins", "--author", "X", "--year", "2024")
    assert code == 3 and data["verdict"] == "unresolved"
    assert "does not prove" in data["reasons"][0] and data["searched"] == ["crossref", "openalex", "arxiv"]
    fake_network(pl, monkeypatch, [])  # every source answers 404
    code, data, _ = verify(pl, capsys, "--doi", "10.9999/nope")
    assert data["searched"] == ["doi.org", "crossref", "openalex"] and "does not prove" in data["reasons"][0]


def test_a_series_title_with_a_subtitled_sibling_needs_a_human(pl, monkeypatch, capsys):
    title_network(pl, monkeypatch, [crossref_item("10.1/a", title="Scientific Utopia"),
                                    crossref_item("10.1/b", title="Scientific Utopia: I. Opening Scientific Communication")])
    code, data, _ = verify(pl, capsys, "--title", "Scientific Utopia", "--author", "Piwowar", "--year", "2007")
    assert code == 4 and data["verdict"] == "needs-human-check"
    assert any("subtitle" in r for r in data["reasons"])


def test_error_messages_never_carry_the_query_string(pl, monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise http_error(500, req.full_url)

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(pl.time, "sleep", lambda s: None)
    url = "https://api.crossref.org/works/10.1/x?mailto=me%40example.org&select=DOI"
    with pytest.raises(pl.ApiError) as exc:
        pl.http_get(url, retries=0)
    assert "example.org" not in str(exc.value) and "mailto" not in str(exc.value)
    assert "api.crossref.org/works/10.1/x" in str(exc.value)

    def not_found(req, timeout=None):
        raise http_error(404, req.full_url)

    monkeypatch.setattr(pl.urllib.request, "urlopen", not_found)
    with pytest.raises(pl.NotFound) as nf:
        pl.http_get(url)
    assert "example.org" not in str(nf.value)


def test_the_whole_command_has_a_time_limit(pl, monkeypatch):
    monkeypatch.setattr(pl, "DEADLINE", pl.time.monotonic() - 1)
    with pytest.raises(pl.ApiError, match="time limit"):
        pl.http_get("https://api.crossref.org/works/10.1/x")


def test_lists_are_brief_by_default_and_complete_with_full(pl, monkeypatch, capsys):
    long_abstract = "word " * 400
    openalex = {
        "meta": {"count": 1},
        "results": [{
            "id": "https://openalex.org/W1", "doi": "https://doi.org/10.1/abc", "title": "A paper", "publication_year": 2024,
            "cited_by_count": 7, "authorships": [{"author": {"display_name": n}} for n in "ABCDE"],
            "abstract_inverted_index": {w: [i] for i, w in enumerate(long_abstract.split()[:1])} | {"x": list(range(1, 400))},
        }],
    }
    fake_network(pl, monkeypatch, [("api.openalex.org/works", json.dumps(openalex).encode())])
    code, brief_out, _ = run(pl, capsys, "openalex", "search", "paper")
    row = json.loads(brief_out)["results"][0]
    assert code == 0
    assert row["authors"] == ["A", "B", "C", "et al."] and len(row["abstract"]) <= 301 and "article_title" not in row
    code, full_out, _ = run(pl, capsys, "openalex", "search", "paper", "--full")
    full = json.loads(full_out)["results"][0]
    assert len(full["metadata"]["authors"]) == 5 and len(full["metadata"]["abstract"]) > 301
    assert len(brief_out) < len(full_out)


def test_a_list_prints_one_paper_per_line(pl, monkeypatch, capsys):
    fake_network(pl, monkeypatch, [("api.openalex.org/works", json.dumps({"meta": {"count": 2}, "results": [
        {"id": "https://openalex.org/W1", "title": "One", "authorships": []},
        {"id": "https://openalex.org/W2", "title": "Two", "authorships": []}]}).encode())])
    _, out, _ = run(pl, capsys, "openalex", "search", "x")
    lines = out.strip().splitlines()
    assert len(lines) == 4 and json.loads(lines[1].rstrip(",").strip())["title"] == "One"


def test_result_counts_are_capped(pl, capsys):
    with pytest.raises(SystemExit) as exc:
        pl.main(["arxiv", "search", "x", "--max-results", "26"])
    assert exc.value.code == 2
    assert "between 1 and 25" in capsys.readouterr().err


def test_shared_options_work_before_or_after_the_subcommand(pl):
    after = pl.parse_args(["openalex", "get", "W1", "--email", "a@example.org", "--timeout", "5", "--full"])
    before = pl.parse_args(["--email", "a@example.org", "--timeout", "5", "--full", "openalex", "get", "W1"])
    for ns in (after, before):
        assert (ns.email, ns.timeout, ns.full) == ("a@example.org", 5.0, True)
    default = pl.parse_args(["openalex", "get", "W1"])
    assert (default.email, default.timeout, default.deadline, default.full) == ("", 30.0, 90.0, False)


def test_the_email_environment_variable_is_the_default(pl, monkeypatch):
    monkeypatch.setenv("PAPER_RESEARCH_EMAIL", "env@example.org")
    assert pl.parse_args(["arxiv", "get", "2205.14135"]).email == "env@example.org"
    assert pl.parse_args(["arxiv", "get", "2205.14135", "--email", "cli@example.org"]).email == "cli@example.org"


def test_openalex_search_defaults_to_title_and_abstract(pl, monkeypatch, capsys):
    payload = json.dumps({"meta": {"count": 1}, "results": [{"id": "https://openalex.org/W1", "title": "t", "authorships": []}]}).encode()
    calls = fake_network(pl, monkeypatch, [("api.openalex.org/works", payload)])
    run(pl, capsys, "openalex", "search", "kinesin")
    assert "title_and_abstract.search" in calls[0] and "search=kinesin" not in calls[0]
    run(pl, capsys, "openalex", "search", "kinesin", "--in", "fulltext")
    assert "search=kinesin" in calls[1]


def test_verify_fills_the_pdf_link_from_another_source(pl, monkeypatch, capsys):
    fake_network(pl, monkeypatch, [("doi.org/10.48550", fixture_bytes("lookup_csl_arxiv_2205.14135.json")),
                                   ("export.arxiv.org", fixture_bytes("lookup_arxiv_2205.14135.xml")),
                                   ("api.openalex.org/works", fixture_bytes("lookup_openalex_work_flash.json"))])
    _, data, _ = verify(pl, capsys, "--doi", "10.48550/arXiv.2205.14135")
    assert data["canonical"]["pdf_url"].startswith("https://arxiv.org/pdf/2205.14135")
