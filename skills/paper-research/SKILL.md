---
name: paper-research
description: Find, verify, screen, and save academic papers. Discovers candidates with arXiv, OpenAlex, and PMC, verifies DOI and bibliographic metadata against Crossref, the DOI resolver and OpenAlex so that no hallucinated citation survives, ranks the candidates, and saves a confirmed paper with its PDF to Zotero, going through Kyoto University's EZproxy when the paper is paywalled. Use when the user asks to search for papers, run a literature review, check whether a citation or DOI is real, find an open-access or PMC PDF, or save, download, or import a paper into Zotero (論文検索, 文献調査, 先行研究, DOI 確認, Zotero に保存).
license: MIT
compatibility: "Needs Python 3 and network access. Discovery and verification run through the bundled scripts/paper_lookup.py (arXiv, OpenAlex and Crossref public APIs): no MCP server and no registration. A free OpenAlex API key is recommended (see references/discovery.md). Saving needs Zotero Desktop, the playwright-extension MCP with a logged-in browser, and a Kyoto University EZproxy account."
---

# Paper Research

Separate four stages and never merge them: **discover → verify → select → save**.
A paper reaches Zotero only after its DOI and metadata are confirmed and one
candidate has been chosen. Never invent or "fill in" metadata; a field no source
confirmed stays empty and the paper is marked `[未確認]`.

`<skill-root>` below means the directory that holds this file.

## Tools

| Stage | Tool | Use it for |
|---|---|---|
| Discover | `scripts/paper_lookup.py arxiv` | arXiv-first fields (CS, physics, math, statistics), versions, direct PDF links |
| Discover | `scripts/paper_lookup.py openalex` | General discovery, citation context (`cites`, `related`), authors and institutions, OA status |
| Discover | `scripts/pmc_oa.py` | Biomedical papers: PMCID, license, retraction flag, PMC PDF |
| Discover | the agent's own web search | Broad or ambiguous topics, publisher and lab pages |
| Verify | `scripts/paper_lookup.py crossref` | Canonical DOI, title, authors, venue, year |
| Verify | `scripts/paper_lookup.py verify` | Cross-check a DOI (or title + author + year) against the DOI resolver, Crossref, OpenAlex and arXiv, and get a verdict |
| Save | `scripts/resolve_oa_pdf.py` | Open-access PDF via Unpaywall (try this first) |
| Save | `playwright-extension` MCP | Paywalled PDF through the logged-in Kyoto-U EZproxy browser |
| Save | `scripts/save_to_zotero.py` | Register the item and attach the PDF via the Zotero Connector |

`python3 <skill-root>/scripts/paper_lookup.py --help` lists the commands. Every
command prints JSON; exit `0` is success, `3` is "not found", `4` is "found but
needs a human check" (`verify` only), `1` is a failure (a source was down, or the
input was empty or not a DOI), `2` is a malformed command line.
Lists of papers are brief by default (title, year, three authors, DOI, citations,
the first 300 characters of the abstract); `--full` prints complete records.
`--max-results` is capped at 25: narrow the query instead of asking for more.
`--email`, `--timeout`, `--deadline` and `--full` may go before or after the
subcommand.

If a tool is not available, say which one and continue with the rest. Do not
substitute guesses for the missing source.

## Workflow

1. **Clarify intent.** Topic, field, date range, paper type, and whether the user
   wants breadth, key papers, recent work, or downloadable PDFs.
2. **Discover candidates.** Start with the most structured source for the field.
   Read [references/discovery.md](references/discovery.md) for the source order
   and known gaps (for example, arXiv DOIs are not in Unpaywall).
3. **Verify metadata.** Confirm DOI, title, authors, year, and venue. Read
   [references/verification.md](references/verification.md) for the matching
   policy, the access-level tags, and the candidate object handed to saving.
4. **Screen and rank.** Rank by relevance to the question, quality, recency,
   citation context, method fit, and availability. Say why each paper is in or out.
5. **Check PDF availability.** Distinguish a landing page from an actual PDF. If
   no PDF is confirmed, mark the candidate `metadata-only`.
6. **Save only confirmed selections.** Save one paper at a time, and only when
   `save_readiness` is `ready` or the user accepts a `metadata-only` save. Follow
   [references/save-to-zotero.md](references/save-to-zotero.md). After saving,
   check that the saved title and DOI match the selected candidate.

A request that is only "save this DOI to Zotero" still passes through step 3:
confirm the DOI resolves to the expected paper, then go to step 6.

## Outputs

- **Search:** a short ranked table with title, year, source, DOI / arXiv ID /
  PMCID, PDF status, access level, and a reason to read.
- **Literature review:** group papers into "must read", "supporting", and
  "background", then state which are save-ready.
- **Save preparation:** candidate objects (see verification.md) with the ones
  ready for saving clearly marked.
- **Save:** the Zotero item key, or `[保留] DOI + title + reason` when the PDF
  could not be obtained.
