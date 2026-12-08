# Discovery

Start with the most structured source for the field, widen only when it is not
enough, and treat every result as a candidate until it is verified.

## Source order

| Field or need | First | Then |
|---|---|---|
| CS, physics, math, statistics, preprints | `arxiv-mcp` | `openalex-mcp` for citations and the published version |
| General academic discovery, ranking, expanding from a seed paper | `openalex-mcp` | `arxiv-mcp` for preprints |
| Biomedical and life sciences | `openalex-mcp` | `scripts/pmc_oa.py` for PMC full text |
| Unclear topic, lab or publisher pages, very recent work | the agent's web search | Structured sources to confirm what it finds |

## arxiv-mcp

- Use `search_papers` for screening and `get_abstract` for a single paper.
- Record the arXiv ID with its version (`2205.14135v2`). The PDF is
  `https://arxiv.org/pdf/<id>`.
- A preprint may have a later journal or conference version with its own DOI.
  Look it up in `crossref-mcp` before citing; cite the published version when
  one exists and say so.

## openalex-mcp

- Use it for citation counts, related works, author networks, institutions, and
  open-access status.
- The server works without credentials. `OPENALEX_MAILTO` (a contact email)
  puts requests in OpenAlex's polite pool; `OPENALEX_API_KEY` (a free OpenAlex
  account key) raises the rate limits. Both are optional.

## PMC (biomedical)

`scripts/pmc_oa.py` finds a paper in the PMC Article Datasets on AWS. PMC
retired its OA Web Service (`oa.fcgi`) in August 2026, so do not call it.

```bash
python3 <skill-root>/scripts/pmc_oa.py --doi 10.1371/journal.pone.0000308
python3 <skill-root>/scripts/pmc_oa.py --pmid 17375194
python3 <skill-root>/scripts/pmc_oa.py --pmcid PMC1817752
```

- Exit `0`: the paper is in PMC and `pdf_url` is a public HTTPS link.
- Exit `3`: no PMC record, or no PDF. Continue with Unpaywall or the publisher.
- Exit `1`: network or input error. Report it; do not treat it as "not in PMC".
- `is_retracted: true` must be reported to the user and blocks saving unless
  the user asks for the retracted paper explicitly.
- `license` (for example `CC BY`) tells whether the full text may be reused.
- Pass `--email` or set `NCBI_EMAIL` so that NCBI can contact the caller.

## Semantic Scholar

The published `semantic-scholar-mcp` server cannot be used: it prints a banner to
stdout, which is the MCP transport itself, so no client completes the handshake
(checked 2026-08-11). `openalex-mcp` covers the same roles. If a Semantic
Scholar CLI or skill is installed separately, it may be used for citation counts
and h-index as a complement, never as the only verification source.

## Known gaps

- arXiv DOIs (`10.48550/arXiv.*`) are not in Unpaywall. Use the arXiv PDF link.
- Unpaywall can return `is_oa: true` with `pdf_url: null`. Branch on the URL,
  not on the flag.
- A title search can return a different paper with the same title. Never pass a
  title-only hit to saving; verify it first.
