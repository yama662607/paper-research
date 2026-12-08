# Tests for paper-research

## Unit + integration
- Unit tests are in `tests/unit`.
- Mock connector integration tests are in `tests/integration`.
- E2E placeholders are in `tests/e2e`.

Run:

```bash
# from the repository root
uv run --no-project --with pytest python -m pytest -q tests/unit tests/integration
```

## E2E runbook (manual or automation)
- Set `RUN_ZOTERO_E2E=1`.
- Ensure:
  - Zotero desktop is running.
  - Zotero Connector is accessible at `http://127.0.0.1:23119`.
  - Playwright MCP browser session is connected and logged into Kyoto-U if required.
  - A clean collection state is prepared for assertions.
- Then execute real-world checks and record result JSON outputs from:
  - `session_id`
  - `connector_item_id`
  - `parent_key`
  - `attachment_key`
