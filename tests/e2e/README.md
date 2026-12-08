# E2E execution notes

## Purpose
Run a real browser + Zotero Connector path without synthetic mocks.

## Required conditions
- Zotero desktop and Zotero Connector running
- Playwright MCP session attached to an authenticated browser
- Kyoto-U credentials session (if required by target journals)
- Dedicated Zotero collection prepared for validation

## Expected output checks
- Command output from `save_to_zotero.py` includes:
  - `status`
  - `session_id`
  - `connector_item_id`
  - `parent_key`
  - `attachment_key`
- Re-run at least two different paper URLs with three consecutive loops for each target.
- Keep one successful run and one failure-run log for regression.
