from __future__ import annotations

import json

from tests.helpers import run_save_to_zotero_cli


def test_save_items_sends_expected_payload(save_to_zotero, monkeypatch):
    captured = {}

    def fake_post_json(url, payload, timeout=30.0):
        captured["url"] = url
        captured["payload"] = payload
        captured["timeout"] = timeout
        return 201, "{}"

    def fake_download_pdf(url, timeout=60.0):
        return b"%PDF-1.4"

    def fake_post_binary(url, body, metadata, timeout=60.0):
        return 201, "{}"

    def fake_get_json(url, timeout=20.0):
        return [
            {
                "key": "parent123",
                "data": {
                    "itemType": "journalArticle",
                    "title": "Paper Title",
                    "DOI": "10.1234/example",
                },
                "links": {
                    "attachment": {
                        "href": "http://127.0.0.1:23119/items/att123/file",
                    }
                },
            },
        ]

    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    monkeypatch.setattr(save_to_zotero, "post_binary", fake_post_binary)
    monkeypatch.setattr(save_to_zotero, "get_json", fake_get_json)
    exit_code, stdout, _ = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--doi",
            "10.1234/example",
            "--connector-base",
            "http://127.0.0.1:23119",
            "--verify-retries",
            "0",
            "--quiet",
        ],
    )

    payload = captured["payload"]
    assert exit_code == 0
    assert captured["url"].endswith("/connector/saveItems")
    assert captured["timeout"] == 30.0
    assert len(payload["items"]) == 1
    assert payload["items"][0]["itemType"] == "journalArticle"
    assert payload["items"][0]["title"] == "Paper Title"
    assert payload["items"][0]["DOI"] == "10.1234/example"
    assert payload["uri"] == "https://example.com/paper"
    assert payload["sessionID"] != ""
    out = json.loads(stdout)
    assert out["status"] == "success"


def test_save_attachment_posts_expected_metadata(save_to_zotero, monkeypatch):
    captured = {}

    def fake_post_json(url, payload, timeout=30.0):
        return 201, "{}"

    def fake_download_pdf(url, timeout=60.0):
        return b"%PDF-1.4"

    def fake_post_binary(url, body, metadata, timeout=60.0):
        captured["url"] = url
        captured["metadata"] = metadata
        captured["body_len"] = len(body)
        return 201, "{}"

    def fake_get_json(url, timeout=20.0):
        return [
            {
                "key": "parent123",
                "data": {"itemType": "journalArticle", "title": "Paper Title"},
                "links": {"attachment": {"href": "http://127.0.0.1:23119/items/att123/file"}},
            }
        ]

    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    monkeypatch.setattr(save_to_zotero, "post_binary", fake_post_binary)
    monkeypatch.setattr(save_to_zotero, "get_json", fake_get_json)
    exit_code, _, _ = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--verify-retries",
            "0",
            "--quiet",
        ],
    )

    assert exit_code == 0
    assert captured["url"].endswith("/connector/saveAttachment")
    assert captured["metadata"]["url"] == "https://example.com/paper"
    assert captured["metadata"]["title"] == "paper.pdf"
    assert captured["metadata"]["parentItemID"].startswith("item-")
    assert captured["body_len"] > 0


def test_save_items_retries_until_success_for_5xx(save_to_zotero, monkeypatch):
    attempts = []

    def fake_post_json(url, payload, timeout=30.0):
        attempts.append({"url": url, "timeout": timeout})
        if len(attempts) < 3:
            return 500, "{}"
        return 201, "{}"

    def fake_download_pdf(url, timeout=60.0):
        return b"%PDF-1.4"

    def fake_post_binary(url, body, metadata, timeout=60.0):
        return 201, "{}"

    def fake_get_json(url, timeout=20.0):
        return [
            {
                "key": "parent123",
                "data": {"itemType": "journalArticle", "title": "Paper Title"},
                "links": {"attachment": {"href": "http://127.0.0.1:23119/items/att123/file"}},
            }
        ]

    monkeypatch.setattr(save_to_zotero.time, "sleep", lambda *_: None)
    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    monkeypatch.setattr(save_to_zotero, "post_binary", fake_post_binary)
    monkeypatch.setattr(save_to_zotero, "get_json", fake_get_json)
    exit_code, _, _ = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--saveitems-retries",
            "2",
            "--verify-retries",
            "0",
            "--quiet",
        ],
    )

    assert exit_code == 0
    assert len(attempts) == 3


def test_save_items_retries_exhausted_returns_failure(save_to_zotero, monkeypatch):
    attempts = []

    def fake_post_json(url, payload, timeout=30.0):
        attempts.append({"url": url, "timeout": timeout})
        return 500, "{}"

    def fake_download_pdf(url, timeout=60.0):
        return b"%PDF-1.4"

    monkeypatch.setattr(save_to_zotero.time, "sleep", lambda *_: None)
    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    exit_code, _, stderr = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--saveitems-retries",
            "1",
            "--quiet",
        ],
    )

    assert exit_code == 1
    assert len(attempts) == 2
    assert "saveItems failed" in stderr


def test_save_attachment_rejects_4xx_status(save_to_zotero, monkeypatch):
    def fake_post_json(url, payload, timeout=30.0):
        return 201, "{}"

    def fake_download_pdf(url, timeout=60.0):
        return b"%PDF-1.4"

    def fake_post_binary(url, body, metadata, timeout=60.0):
        return 403, "{}"

    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    monkeypatch.setattr(save_to_zotero, "post_binary", fake_post_binary)
    exit_code, _, stderr = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--quiet",
        ],
    )

    assert exit_code == 1
    assert "saveAttachment failed: status 403" in stderr


def test_verify_fails_when_recent_items_are_empty(save_to_zotero, monkeypatch):
    def fake_post_json(url, payload, timeout=30.0):
        return 201, "{}"

    def fake_download_pdf(url, timeout=60.0):
        return b"%PDF-1.4"

    def fake_post_binary(url, body, metadata, timeout=60.0):
        return 201, "{}"

    def fake_get_json(url, timeout=20.0):
        return []

    monkeypatch.setattr(save_to_zotero.time, "sleep", lambda *_: None)
    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    monkeypatch.setattr(save_to_zotero, "post_binary", fake_post_binary)
    monkeypatch.setattr(save_to_zotero, "get_json", fake_get_json)
    exit_code, _, stderr = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--verify-retries",
            "1",
            "--quiet",
        ],
    )

    assert exit_code == 1
    assert "Verification warning" in stderr


def test_verify_fails_when_title_and_doi_do_not_match(save_to_zotero, monkeypatch):
    def fake_post_json(url, payload, timeout=30.0):
        return 201, "{}"

    def fake_download_pdf(url, timeout=60.0):
        return b"%PDF-1.4"

    def fake_post_binary(url, body, metadata, timeout=60.0):
        return 201, "{}"

    def fake_get_json(url, timeout=20.0):
        return [
            {
                "key": "parent123",
                "data": {
                    "itemType": "journalArticle",
                    "title": "Paper Title",
                    "DOI": "10.0000/different",
                },
            }
        ]

    monkeypatch.setattr(save_to_zotero.time, "sleep", lambda *_: None)
    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    monkeypatch.setattr(save_to_zotero, "post_binary", fake_post_binary)
    monkeypatch.setattr(save_to_zotero, "get_json", fake_get_json)
    exit_code, _, _ = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--doi",
            "10.1234/example",
            "--verify-retries",
            "1",
            "--quiet",
        ],
    )

    assert exit_code == 1


def test_find_parent_item_prefers_doi_match(save_to_zotero):
    items = [
        {
            "data": {"itemType": "journalArticle", "title": "Paper Title", "DOI": "10.1111/wrong"},
            "key": "wrong",
        },
        {
            "data": {"itemType": "journalArticle", "title": "Paper Title", "DOI": "10.2222/right"},
            "key": "right",
        },
    ]

    found = save_to_zotero.find_parent_item(items, "Paper Title", "10.2222/right")
    assert found is not None
    assert found["key"] == "right"


def test_pdf_download_failure_is_reported(save_to_zotero, monkeypatch):
    def fake_post_json(url, payload, timeout=30.0):
        return 201, "{}"

    def fake_download_pdf(url, timeout=60.0):
        raise RuntimeError("download failed")

    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    exit_code, _, stderr = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--quiet",
        ],
    )

    # 2 tells the caller to retry through the authenticated browser (--pdf-file).
    assert exit_code == 2
    assert "PDF acquisition failed" in stderr


def test_get_json_invalid_json_is_treated_as_verify_miss(save_to_zotero, monkeypatch):
    def fake_post_json(url, payload, timeout=30.0):
        return 201, "{}"

    def fake_download_pdf(url, timeout=60.0):
        return b"%PDF-1.4"

    def fake_post_binary(url, body, metadata, timeout=60.0):
        return 201, "{}"

    def fake_get_json(url, timeout=20.0):
        raise json.JSONDecodeError("invalid json", "{}", 1)

    monkeypatch.setattr(save_to_zotero.time, "sleep", lambda *_: None)
    monkeypatch.setattr(save_to_zotero, "post_json", fake_post_json)
    monkeypatch.setattr(save_to_zotero, "download_pdf", fake_download_pdf)
    monkeypatch.setattr(save_to_zotero, "post_binary", fake_post_binary)
    monkeypatch.setattr(save_to_zotero, "get_json", fake_get_json)
    exit_code, _, _ = run_save_to_zotero_cli(
        save_to_zotero,
        monkeypatch,
        [
            "--article-url",
            "https://example.com/paper",
            "--article-title",
            "Paper Title",
            "--pdf-url",
            "https://example.com/paper.pdf",
            "--verify-retries",
            "1",
            "--quiet",
        ],
    )

    assert exit_code == 1
