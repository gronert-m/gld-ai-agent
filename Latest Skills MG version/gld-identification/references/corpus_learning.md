# Corpus Learning (Advisory, Read-Only) — Step 2 Only

This contract lets a `gld-identification` concept subskill consult the published
GLD corpus to understand the **range** of how a variable has been coded, when its
own decision would otherwise be weak. It is advisory learning, never authority,
and is used only in Step 2. `gld-harmonization` (Step 3) never reads the corpus.

## Guardrails

1. **Advisory, never authority.** The corpus sits below the survey's own
   documentation. It may inform understanding; it never overrides survey evidence
   and never selects a mapping.
2. **Doubt-gated.** Consult it only when the concept decision would otherwise be
   `confidence: low` or raise a `user_review_items` entry. If the survey evidence
   is clear, do not read the corpus.
3. **Range, not answer.** Read it to see the span of past approaches, not to copy
   one. Do not paste prior code or prior decisions.
4. **Reviewable + flagged.** Anything learned goes into `corpus_evidence` and the
   advisory report block, `corpus_consulted` is set `true`, and a
   `user_review_items` entry is raised so a human validates it. Because these
   decisions are corpus-influenced, they are expected to be less deterministic and
   are excluded from the two-run decision-stability check.

## Corpus Source And Canonical Version

- **Source of truth:** the `main` branch of
  <https://github.com/worldbank/gld/tree/main/GLD>. What is published there is
  canonical; no commit pin is required.
- **Local snapshot:** queries use the existing workspace top-level `GLD/`
  directory by default. Do not refresh it merely because a query is being run.
  `scripts/sync_corpus.py` remains available for an explicitly authorized
  refresh into its managed `corpus_cache/`, but that is not required while the
  existing snapshot is accepted.
- Structure: `GLD/<CCC>/<CCC_YYYY_SURV>/<CCC_YYYY_SURV_V##_M_V##_A_GLD>/Programs/*.do`.
- **Latest only.** For each `CCC_YYYY_SURV`, use only the canonical latest
  version: highest `vermast` (`V##_M`) first, then highest `veralt` (`V##_A`).
  Comparison is **case-insensitive** (corpus casing is inconsistent, e.g.
  `..._v01_M_v01_A_GLD`). Only `_A_GLD` harmonizations count; `_A_I2D2` and bare
  `_M` master folders are ignored. Variables are tagged (`*<_var_>`), so lookups
  are exact.

## Retrieval (deterministic)

Query the accepted local snapshot:

```powershell
py gld-identification/scripts/query_corpus_by_tag.py `
    --gld-root GLD `
    --tag lstatus --country CCC --survey SURV --max-examples 5 `
    --out "<...>_GLD/Work/2 - Identification/<concept>/intermediate/corpus_lstatus.json"
```

- `--tag` is the current template tag (`lstatus`, `educat7`, `marital`, ...).
- `--country`/`--survey` prioritise examples: same country + survey first, then
  same country, then the rest — each by year descending, with stable tie-breaks.
- Output is JSON: `examples[]` with `countrycode`, `year`, `survey`, `version`,
  `path`, and the tagged `code` block. Same corpus + same arguments → same result.

## What The Subskill Writes

Add to the concept report a short advisory block:

```markdown
## Corpus Learning (advisory — consulted due to low confidence)

Tag: `lstatus` · examples: 5 (ZMB 2022, TZA 2020, ...)
Range observed: <1-2 sentences on the span of approaches seen>
How it informed this decision: <or "did not change the survey-based decision">
```

Add to the concept JSON sidecar two optional fields (omit them entirely when the
corpus was not consulted):

```json
"corpus_consulted": true,
"corpus_evidence": [
  {"tag": "lstatus", "countrycode": "ZMB", "year": "2022",
   "survey": "LFS", "version": "V01_M_V01_A_GLD",
   "pattern": "employment from market-exchange farming + direct-employment items"}
]
```

Because these fields live in the concept `*_decision.json`, they flow through
`assemble_identification_report.py` into the assembled decisions packet
automatically, and the raised review item surfaces in `user_review_items`.
