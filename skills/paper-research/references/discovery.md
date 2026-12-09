# Discovery

Start with the most structured source for the field, widen only when it is not
enough, and treat every result as a candidate until it is verified.

## Source order

| Field or need | First | Then |
|---|---|---|
| CS, physics, math, statistics, preprints | `paper_lookup.py arxiv` | `paper_lookup.py openalex` for citations and the published version |
| General academic discovery, ranking, expanding from a seed paper | `paper_lookup.py openalex` | `paper_lookup.py arxiv` for preprints |
| Biomedical and life sciences | `paper_lookup.py openalex` | `scripts/pmc_oa.py` for PMC full text |
| Unclear topic, lab or publisher pages, very recent work | the agent's web search | Structured sources to confirm what it finds |

## arXiv

```bash
python3 <skill-root>/scripts/paper_lookup.py arxiv search "flash attention" --max-results 10
python3 <skill-root>/scripts/paper_lookup.py arxiv search 'ti:FlashAttention AND au:Dao' --sort date
python3 <skill-root>/scripts/paper_lookup.py arxiv get 2205.14135        # also accepts an abs or pdf URL
```

- Plain words are AND-ed, and `AND`, `OR`, `NOT` (upper case) work between them. Quote a
  phrase (`'"flash attention"'`) or use arXiv field prefixes (`ti:`, `au:`, `abs:`,
  `cat:`); once a prefix appears, the query is sent as typed, so write the operators
  yourself. `--category cs.LG` narrows the field. arXiv's title search matches words, not
  hyphenation: `ti:"flash attention"` misses "FlashAttention".
- Record the arXiv ID with its version (`2205.14135v2`). `pdf_url` is
  `https://arxiv.org/pdf/<id>`.
- A preprint may have a later journal or conference version with its own DOI.
  When arXiv lists one, it is in `published_doi`. Otherwise look for it with
  `crossref search`, and cite the published version when one exists, saying so.
- arXiv asks for at most one request every three seconds. Do not loop.

## OpenAlex

```bash
S=<skill-root>/scripts/paper_lookup.py
python3 $S openalex search '"flash attention"' --in title-abstract --from-year 2022 --oa-only --sort cited
python3 $S openalex get 10.1371/journal.pone.0000308        # DOI, W-id or arXiv id: citations, OA, related_works
python3 $S openalex cites 10.1371/journal.pone.0000308       # works that cite it, most cited first
python3 $S openalex related 10.1371/journal.pone.0000308     # OpenAlex's related works
python3 $S openalex entity authors "Tri Dao"                 # authors | institutions | sources | topics
python3 $S openalex search "kinesin" --filter 'authorships.author.id:A5091734792'
```

- Use it for citation counts, related works, author networks, institutions, and
  open-access status. `--filter` takes any OpenAlex filter.
- The search looks at titles and abstracts by default. Quote the phrase you mean;
  without quotes the words are matched loosely. `--in fulltext` searches the full
  text, which is noisy; `--in title` is the narrowest.
- Citation counts differ between OpenAlex, Crossref and Google Scholar. Name the
  source when you quote a number.
- OpenAlex merges a preprint and its published version into one record, so the
  DOI it returns can differ from the one asked for (`openalex get` adds a `note`).
  Say which version is cited.
- **Set `OPENALEX_API_KEY`.** Without a key, every anonymous caller behind one IP
  address shares one small daily budget ($0.10; a search cost $0.001 when tested on
  2026-12-09, so roughly 100 a day), and requests fail once it is used up. A free key (https://openalex.org/settings/api) gives a
  budget of its own. The script reads the key from the environment and never
  prints it. `OPENALEX_MAILTO` or `--email` adds a contact address.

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

There is no script for it. If a Semantic Scholar CLI or skill is installed
separately, it may be used for citation counts and h-index as a complement,
never as the only verification source. OpenAlex covers the same roles.

## Known gaps

- arXiv DOIs (`10.48550/arXiv.*`) are not in Unpaywall. Use the arXiv PDF link.
- Unpaywall can return `is_oa: true` with `pdf_url: null`. Branch on the URL,
  not on the flag.
- A title search can return a different paper with the same title. Never pass a
  title-only hit to saving; verify it first.
