# Verification

Verification is what keeps a hallucinated or mismatched citation out of the
answer and out of Zotero. Do it before citing and before saving.

## Matching policy

- **Prefer DOI matches over title matches.** Resolve the DOI with
  `paper_lookup.py crossref doi <doi>` and compare title, first author, and year.
- Use `paper_lookup.py verify` for a cross-database check when the citation will
  be given to the user or saved (see below).
- Accept a title-only match only when the normalized title, first author, and
  year all agree. Normalize case, punctuation, whitespace, Unicode variants, and
  subtitle punctuation.
- Do not merge papers with different DOIs unless there is clear evidence that
  they are the same work (for example, a preprint and its published version;
  say which one is cited).
- Flag ambiguous cases: the same or a similar title mapping to different DOIs,
  venues, versions, or years.
- A paper that cannot be confirmed is marked `[未確認]` and is not saved.

## The verify command

```bash
S=<skill-root>/scripts/paper_lookup.py
python3 $S verify --doi 10.1371/journal.pone.0000308 --title "..." --author Piwowar --year 2007
python3 $S verify --title "..." --author Piwowar --year 2007      # no DOI: searches Crossref and OpenAlex
```

It asks the DOI resolver (any registrar, including arXiv's DataCite DOIs),
Crossref, OpenAlex and, for arXiv DOIs, arXiv itself. It compares only the fields
you pass, using the normalization above. Its `canonical` object is a candidate
with `evidence` filled in.

| Verdict | Exit | Meaning | What to do |
|---|---|---|---|
| `verified` | 0 | Every field you passed agrees in every source that has it | May go on to saving |
| `resolved` | 0 | You passed no claim; the DOI exists and the sources agree | Use `canonical` as the record |
| `needs-human-check` | 4 | Partial agreement: a year off by one (preprint vs published), a subtitle variant, sources that disagree, several DOIs for one title, a retraction flag, or a source that was down | Read `reasons`, decide, and say what you chose |
| `mismatch` | 4 | A field you passed disagrees everywhere | The citation is wrong; do not save |
| `unresolved` | 3 | The searched sources (listed in `searched`) do not know the DOI, or none has a record with the title | Mark `[未確認]`; do not save. This does not prove the paper is fake: a brand-new paper, a book chapter or a DOI from another registry may be missing. Check the publisher's page or ask the user |

- A title-only request is never `verified` without `--author` and `--year`, and is
  not `verified` when several DOIs share the title (a preprint and its published
  version both count; `reasons` lists them) or when another record has the same
  title plus a subtitle (numbered series such as "... I", "... II").
- `verified` and `resolved` need at least two sources to have answered. If a source
  was down, `reasons` says which; with only one answer left the verdict is
  `needs-human-check`. Retraction is read from the `is_retracted` value, not from text.
- `--doi` takes a bare DOI, `doi:...` or a `https://doi.org/...` URL; a trailing
  `.` or `,` and a URL query string are removed. An empty or non-DOI value exits `1`.
- `--author` accepts a surname (`Piwowar`), citation form (`Piwowar HA`, `Piwowar, H. A.`)
  or a full name; `Jr`/`III` and initials are ignored, and a surname-first name
  (`山本`, `Kim`) matches either order. It compares the first author only.
- To check which published version a preprint became: run `verify` on the arXiv DOI,
  then `crossref search --title ... --author ... --year ...`, and cite the version
  you read, saying so.
- If every source fails (network or rate limit), the command exits `1` instead of
  claiming `unresolved`. Report it as an outage, not as a missing paper.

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
    { "source": "crossref", "claim": "DOI resolves to this title, first author and year" }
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
