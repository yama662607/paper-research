from __future__ import annotations

import contextlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import threading

from tests.helpers import run_save_to_zotero_cli


class MockConnectorState:
    def __init__(
        self,
        save_items_statuses,
        attachment_status=201,
        poll_failures=0,
        verify_items=None,
    ):
        self.save_items_statuses = list(save_items_statuses)
        self.attachment_status = attachment_status
        self.poll_failures = poll_failures
        self.verify_items = verify_items or []
        self.poll_count = 0
        self.save_items_calls = 0
        self.save_attachment_calls = 0
        self.received_save_items_urls = []
        self.received_save_attachment_urls = []
        self.received_metadata = []
        self.received_save_items_payloads = []
        self.received_attachment_sizes = []
        self.received_attachment_content_types = []
        self.received_save_items_content_types = []


@contextlib.contextmanager
def start_mock_connector(state: MockConnectorState):
    def handler_factory():
        class MockConnectorHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _read_json(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0:
                    return {}
                body = self.rfile.read(length).decode("utf-8")
                if not body:
                    return {}
                return json.loads(body)

            def _write_json(self, status, payload):
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                path = urlsplit(self.path).path
                if path == "/connector/saveItems":
                    state.save_items_calls += 1
                    state.received_save_items_urls.append(self.path)
                    state.received_save_items_payloads.append(self._read_json())
                    state.received_save_items_content_types.append(self.headers.get("Content-Type"))
                    status = state.save_items_statuses.pop(0) if state.save_items_statuses else 201
                    self._write_json(status, {"status": "ok"})
                    return

                if path == "/connector/saveAttachment":
                    state.save_attachment_calls += 1
                    state.received_save_attachment_urls.append(self.path)
                    metadata_raw = self.headers.get("X-Metadata")
                    state.received_metadata.append(metadata_raw)
                    state.received_attachment_sizes.append(self.headers.get("Content-Length"))
                    state.received_attachment_content_types.append(self.headers.get("Content-Type"))
                    if self.headers.get("Content-Type") != "application/pdf":
                        self._write_json(400, {"error": "invalid content type"})
                        return
                    if not metadata_raw:
                        self._write_json(400, {"error": "missing metadata"})
                        return
                    self._write_json(state.attachment_status, {"status": "ok"})
                    return

                self._write_json(404, {"error": "not found"})

            def do_GET(self):
                path = urlsplit(self.path).path
                if path == "/api/users/0/items":
                    state.poll_count += 1
                    if state.poll_count <= state.poll_failures:
                        self._write_json(200, [])
                        return
                    self._write_json(200, state.verify_items)
                    return
                self._write_json(404, {"error": "not found"})

            def log_message(self, fmt, *args):
                return

        return MockConnectorHandler

    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_factory())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_address[1]}"
        yield base_url, state
    finally:
        server.shutdown()
        thread.join(timeout=1.0)
        server.server_close()


def make_fixtures():
    return [
        {
            "key": "parent123",
            "data": {
                "itemType": "journalArticle",
                "title": "Integration Paper",
                "DOI": "10.5555/integration",
            },
            "links": {
                "attachment": {
                    "href": "http://127.0.0.1:23119/items/attach123/file",
                }
            },
        }
    ]


def test_full_flow_via_mock_connector(save_to_zotero, monkeypatch):
    state = MockConnectorState(
        save_items_statuses=[201],
        attachment_status=201,
        poll_failures=1,
        verify_items=make_fixtures(),
    )
    monkeypatch.setattr(save_to_zotero.time, "sleep", lambda *_: None)
    monkeypatch.setattr(save_to_zotero, "download_pdf", lambda url, timeout=60.0: b"%PDF-1.4")
    with start_mock_connector(state) as (base_url, _state):
        exit_code, stdout, _ = run_save_to_zotero_cli(
            save_to_zotero,
            monkeypatch,
            [
                "--article-url",
                "https://example.org/integration-paper",
                "--article-title",
                "Integration Paper",
                "--pdf-url",
                "https://example.org/integration-paper.pdf",
                "--doi",
                "10.5555/integration",
                "--connector-base",
                base_url,
                "--verify-retries",
                "2",
                "--poll-interval",
                "0.01",
                "--quiet",
            ],
        )
        parsed = json.loads(stdout)

    assert exit_code == 0
    assert parsed["status"] == "success"
    assert parsed["parent_key"] == "parent123"
    assert parsed["attachment_key"] == "attach123"
    assert state.received_save_items_urls[0].startswith("/connector/saveItems")
    assert state.received_save_attachment_urls[0].startswith("/connector/saveAttachment")
    assert state.save_items_calls == 1
    assert state.save_attachment_calls == 1
    assert state.received_metadata
    assert "sessionID" in state.received_metadata[0]
    assert state.received_save_items_content_types[0] == "application/json"
    assert state.received_attachment_content_types[0] == "application/pdf"


def test_saveitems_429_retry_and_recover(save_to_zotero, monkeypatch):
    state = MockConnectorState(
        save_items_statuses=[429, 201],
        attachment_status=200,
        poll_failures=0,
        verify_items=make_fixtures(),
    )
    monkeypatch.setattr(save_to_zotero.time, "sleep", lambda *_: None)
    monkeypatch.setattr(save_to_zotero, "download_pdf", lambda url, timeout=60.0: b"%PDF-1.4")
    with start_mock_connector(state) as (base_url, _):
        exit_code, stdout, _ = run_save_to_zotero_cli(
            save_to_zotero,
            monkeypatch,
            [
                "--article-url",
                "https://example.org/integration-paper",
                "--article-title",
                "Integration Paper",
                "--pdf-url",
                "https://example.org/integration-paper.pdf",
                "--connector-base",
                base_url,
                "--saveitems-retries",
                "1",
                "--saveitems-retry-delay",
                "0",
                "--verify-retries",
                "0",
                "--quiet",
            ],
        )
        parsed = json.loads(stdout)

    assert exit_code == 0
    assert state.save_items_calls == 2
    assert parsed["status"] == "success"


def test_saveitems_429_exhausted(save_to_zotero, monkeypatch):
    state = MockConnectorState(
        save_items_statuses=[429, 429, 429],
        attachment_status=201,
        poll_failures=0,
        verify_items=make_fixtures(),
    )
    monkeypatch.setattr(save_to_zotero.time, "sleep", lambda *_: None)
    monkeypatch.setattr(save_to_zotero, "download_pdf", lambda url, timeout=60.0: b"%PDF-1.4")
    with start_mock_connector(state) as (base_url, _):
        exit_code, _, stderr = run_save_to_zotero_cli(
            save_to_zotero,
            monkeypatch,
            [
                "--article-url",
                "https://example.org/integration-paper",
                "--article-title",
                "Integration Paper",
                "--pdf-url",
                "https://example.org/integration-paper.pdf",
                "--connector-base",
                base_url,
                "--saveitems-retries",
                "1",
                "--saveitems-retry-delay",
                "0",
                "--quiet",
            ],
        )

    assert exit_code == 1
    assert state.save_items_calls == 2
    assert "saveItems failed" in stderr
