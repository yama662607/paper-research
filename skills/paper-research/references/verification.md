# Verification

Verification is what keeps a hallucinated or mismatched citation out of the
answer and out of Zotero. Do it before citing and before saving.

## Matching policy

- **Prefer DOI matches over title matches.** Resolve the DOI with
  `crossref-mcp` (`getWorkByDOI`) and compare title, first author, and year.
- Use `doi-mcp` (`verifyCitation`) for a cross-database check when the citation
  will be given to the user or saved.
- Accept a title-only match only when the normalized title, first author, and
  year all agree. Normalize case, punctuation, whitespace, Unicode variants, and
  subtitle punctuation.
- Do not merge papers with different DOIs unless there is clear evidence that
  they are the same work (for example, a preprint and its published version;
  say which one is cited).
- Flag ambiguous cases: the same or a similar title mapping to different DOIs,
  venues, versions, or years.
- A paper that cannot be confirmed is marked `[未確認]` and is not saved.

## Access level

Tag every paper with what was actually read, and do not overclaim:

| Tag | Meaning | May support |
|---|---|---|
| 本文取得 | The full text was read | Quantitative claims, method details |
| 要旨のみ | Only the abstract was read | The paper's stated aims and headline findings |
| 書誌のみ | Only the bibliographic record was seen | That the paper exists |

Claims such as "this paper uses method X" need a source that was at the
本文取得 or 要旨のみ level, cited next to the claim.

## Candidate object

Hand one object per selected paper to the saving stage:

```json
{
  "article_title": "...",
  "title": "...",
  "doi": "...",
  "url": "...",
  "pdf_url": "...",
  "source": "arxiv|openalex|crossref|doi|pmc|web",
  "metadata": {
    "authors": ["..."],
    "year": 2026,
    "venue": "...",
    "abstract": "..."
  },
  "evidence": [
    { "source": "crossref-mcp", "claim": "DOI resolves to this title, first author and year" }
  ],
  "access_level": "本文取得|要旨のみ|書誌のみ",
  "save_readiness": "ready|metadata-only|needs-human-check"
}
```

Include both `article_title` and `title`; the saving scripts and some tools
expect one or the other.

- `ready`: the DOI is verified and a PDF URL is confirmed (or the paper is
  reachable through EZproxy).
- `metadata-only`: the DOI is verified but no PDF is confirmed.
- `needs-human-check`: an ambiguity listed above remains.
