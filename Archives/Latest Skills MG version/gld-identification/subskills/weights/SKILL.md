---
name: gld-identification-weights
description: >-
  Decision helper for identifying GLD survey weights: annual (`weight`), quarterly
  (`weight_q`), and monthly (`weight_m`). Uses metadata and survey documentation
  to choose direct or constructed weight variables, then compares expanded
  population totals to WDI population benchmarks. Part of the gld-harmonization
  skill.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Weights

This subskill identifies only the GLD weight variables:

- `weight`: annual/cross-section weight
- `weight_q`: quarterly weight
- `weight_m`: monthly weight

It does not decide `hhid`, `pid`, PSU, strata, wave, panel, or visit variables.

## Manual Reference

Use the GLD Survey & ID module from the `worldbank/gld` GitHub repository as the
canonical source:

<https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Survey%20%26%20ID%20module.md>

## Evidence To Inspect

Use metadata and documentation from the accepted upstream steps:

- raw microdata variable names and labels
- DDI/codebook variable descriptions
- survey reports and methodology notes
- file structure when data are split by month, quarter, wave, or module
- Stage 1 metadata comparison artifacts when available

Weights are often not questionnaire variables, so reports, codebooks, technical
notes, and data labels are usually more important than questionnaire text.

## Decision Hierarchy

Use this hierarchy:

1. **direct**: a variable is directly named or labelled as a weight in the survey
   language.
2. **documentation**: identify or construct the weight from logic explicitly stated
   in the documentation.
3. **deduced**: infer a plausible weight from data structure, such as a numeric
   variable whose sum is close to the covered population and whose values behave
   like expansion factors.

Do not force a weight when evidence is weak. Report uncertainty.

## Time Span Rule

Code only from shorter time spans to larger ones.

- If the source has annual weights, use them for `weight`.
- If the source has quarterly weights, use them for `weight_q`. Do not assume
  that dividing by the number of stacked quarters creates a valid annual
  `weight`; require documentation that the periods are independently
  representative and that annualization is intended.
- If the source has monthly weights, use them for `weight_m`; derive larger time
  spans only when the file structure and periods present are clear.

## Data Handoff

This subskill assumes the survey data have already been loaded and, when needed,
assembled by the upstream process. The weight check script does not decide how to
open Stata/SAV/CSV files, append quarters, or merge modules.

Before running the population check, write a small CSV extract from the loaded
survey data with only the candidate weight variables needed for the check. Store
it with the other weight outputs, preferably:

```text
<...>_GLD/Work/2 - Identification/weights/intermediate/
  weights_check_input.csv
```

This extract is only a deterministic handoff file. It makes the test
reproducible and keeps the script independent of the original survey file
format. See `references/data_flow.md` for the steps.

## Population Check

Use `scripts/weight_population_check.py` to compare weight sums to WDI:

- `SP.POP.TOTL`: total population
- `SP.POP.0014.TO.ZS`: share of population age 0-14

The script computes the WDI 15+ comparator as:

`SP.POP.TOTL * (1 - SP.POP.0014.TO.ZS / 100)`

First identify the weight purpose: cross-sectional, person, household, panel,
gross-flow, longitudinal, or unclear. When a period column exists, calculate and
report sums separately by period. Apply the documented age and population
universe before comparison.

Report both comparators only when a general-population comparison is applicable. Documentation is the primary evidence for the
survey universe, but the population check should not depend only on what the
report emphasizes. Compare the expanded population to both WDI total population
and WDI 15+ population, then note which benchmark it is closer to. Use this as a
conservative diagnostic: it can support the documented universe, reveal that a
weight is closer to a reduced-population universe, or flag cases where official
survey weights undercount absolute population. Note any jurisdiction, age, or
coverage restriction in the report. For panel, gross-flow, longitudinal, or
otherwise non-comparable weights, record WDI comparison as `not_applicable`
rather than treating a mismatch as evidence against the released weight.

The helper supports `--period-column`, `--universe-column`, `--universe-min`,
`--universe-max`, and `--weight-purpose`. Never reshape, scale, or annualize a
weight solely to improve proximity to WDI.

## Corpus Learning (Advisory, When In Doubt)

If this decision would otherwise be `confidence: low` or raise a review item, you
MAY consult the GLD corpus read-only for the range of past codings:
`py gld-identification/scripts/query_corpus_by_tag.py --tag weight --country CCC --survey SURV`.
Never copy a prior decision; set `corpus_consulted: true`, record `corpus_evidence`,
and raise a review item. See `../../references/corpus_learning.md`.

## Outputs

Write both files to the survey Work area, preferably:

```text
<...>_GLD/Work/2 - Identification/weights/
  [CCC]_[YYYY]_[SurveyName]_weights_report.md
  [CCC]_[YYYY]_[SurveyName]_weights_decision.json
```

See `references/report_contract.md` for the short report structure and compact
JSON sidecar fields.

## Common Pitfalls

- Do not assume the largest numeric variable is a weight without metadata or
  population-sum support.
- Do not compare a panel/gross-flow/longitudinal weight to WDI as if it were a
  cross-sectional population weight.
- Do not derive monthly weights from quarterly or annual weights.
- Do not ignore the number of periods present in stacked monthly/quarterly data.
- Do not infer weights for a different time span if the survey has it already (no making weight out of quarterly weights if there is an annual weights variable).

