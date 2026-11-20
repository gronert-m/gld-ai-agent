# Step 6 output contract

## Location and prefix

Write to the current GLD root at `Work/6 - Multi Year Validation` using the stable prefix `CCC_YYYY_Survey_Multi_Year_Validation`.

## Tables

- `Wave_Manifest`: every exact series wave, selected numeric version, harmonized file, and load state.
- `Checks`: one row per registered check with `passed`, `flagged`, `not_applicable`, `not_accessible`, or `failed`.
- `Comparisons`: all wave-, category-, and adjacent-pair results, including passes.
- `Findings`: only analytical findings, with evidence, likely cause, recommended action, and blank `human_response`.
- `External_Access`: every CPI access attempt and its outcome.

CSV and workbook tables must have stable column order. JSON and Markdown must contain no timestamps or run-dependent identifiers.

## Advancement

Analytical findings do not block later orchestration. Any `failed` check, input contract failure, or missing required output sets `advance_to_next_step` to `false`. The runner must still finalize all artifacts it can safely write.
