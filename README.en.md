# paper-research

[日本語](README.md)

An agent skill that lets a coding agent (Claude Code, Codex, Antigravity, Grok) run the whole literature workflow: **discover → verify → select → save**. Every DOI is cross-checked against the DOI resolver, Crossref and OpenAlex before it is cited or saved, so hallucinated or mismatched references are dropped. Confirmed papers are stored in Zotero with their PDFs; paywalled PDFs are fetched through a browser logged in to Kyoto University's EZproxy.

## Install

```bash
# skills CLI (installs into several agents at once)
npx skills add yama662607/paper-research -g -a claude-code -a codex -a antigravity
```

```
# Claude Code plugin
/plugin marketplace add yama662607/paper-research
/plugin install paper-research@paper-research
```

```bash
# Codex plugin
codex plugin marketplace add https://github.com/yama662607/paper-research
codex plugin add paper-research@paper-research

# Antigravity plugin
agy plugin install https://github.com/yama662607/paper-research

# Grok plugin (--trust confirms that you trust this plugin)
grok plugin install https://github.com/yama662607/paper-research --trust

# agent-config-manager (acm)
acm skill install https://github.com/yama662607/paper-research/tree/main/skills/paper-research
```

Discovery and verification run through a script bundled with the skill, so no MCP server has to be registered. A free OpenAlex API key is recommended, and a few manual steps are needed:

1. Hand [docs/SETUP_FOR_AGENT.md](docs/SETUP_FOR_AGENT.md) to your agent and ask it to follow the document. It runs a short smoke test of the bundled script at the end.
2. Do the manual steps in [docs/MANUAL_STEPS.md](docs/MANUAL_STEPS.md) (browser extensions, Zotero, EZproxy login; 10–15 minutes).

Both documents are written in Japanese for the primary audience; agents follow them without trouble.

## Tools

| Stage | Tool | Role |
|---|---|---|
| Discover | `scripts/paper_lookup.py arxiv` | arXiv-first fields, versions, direct PDF links |
| Discover | `scripts/paper_lookup.py openalex` | General discovery, citation context, authors and institutions, OA status |
| Discover | `scripts/pmc_oa.py` | Biomedical papers: PMC record, license, retraction flag, PDF |
| Verify | `scripts/paper_lookup.py crossref` / `verify` | Canonical bibliographic data for a DOI, and a cross-database check of DOI, title, author and year |
| Save | `scripts/resolve_oa_pdf.py` | Open-access PDF via Unpaywall |
| Save | `playwright-extension` MCP | Paywalled PDF through the logged-in EZproxy browser |
| Save | `scripts/save_to_zotero.py` | Register the item and attach the PDF via the Zotero Connector |

MCP definitions are in [mcp/](mcp/). The Semantic Scholar MCP server is not used because no client can connect to it ([verification notes](docs/verification.md), in Japanese).

## Quality rules

- **DOI matches come first.** A paper that cannot be confirmed is marked `[未確認]` (unverified) and is not saved.
- **Say what was read.** Every paper is tagged full text / abstract only / bibliographic record only, and only the first two may support claims about results or methods.
- **Retracted papers** (PMC `is_retracted`) are always reported and are not saved unless explicitly requested.

## Notes

- The EZproxy host is fixed to Kyoto University (`kyoto-u.idm.oclc.org`).
- Saving needs Zotero Desktop running, the browser extensions, and an EZproxy login.
- PMC retired its OA Web Service (`oa.fcgi`) in August 2026; this skill uses the PMC Article Datasets on AWS instead.

## Development

```bash
uv run --no-project --with pytest python -m pytest -q tests/unit tests/integration
claude plugin validate .
```

See [CHANGELOG.md](CHANGELOG.md) for changes. Licensed under MIT. When using PMC data, follow NLM's [terms and conditions](https://pmc-oa-opendata.s3.amazonaws.com/README.txt).
