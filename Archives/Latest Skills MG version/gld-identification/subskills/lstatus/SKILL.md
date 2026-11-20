---
name: gld-identification-lstatus
description: >-
  Decision helper for identifying GLD `lstatus`. Use to identify the ICLS employment
  definition encoded by a survey, especially ICLS-13 versus ICLS-19 treatment of
  own-use production/subsistence agriculture, and to document the raw variables
  and conditions that map to GLD `lstatus` for 7-day and, when supported,
  12-month reference periods. Produces a report and JSON handoff for downstream
  harmonization; it does not write the harmonization do-file.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# lstatus

This subskill identifies two things for downstream Labour harmonization:

1. The ICLS version/concept encoded in the survey labour-status questions.
2. The raw variables and conditions that define GLD `lstatus`.

It focuses on `lstatus` for the 7-day reference period. Also review the 12-month
reference period when the survey has a clear annual labour-status concept, but do
not force it when the questionnaire only supports partial retrospective work
information.

## Manual Reference

Use the GLD Labor module from the `worldbank/gld` GitHub repository as the
canonical source:

<https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Labor.md>

Also use these examples as references for decision-tree style coding and ICLS
interpretation:

- <https://github.com/worldbank/gld/blob/main/GLD/TZA/TZA_2020_ILFS/TZA_2020_ILFS_V01_M_V04_A_GLD/Programs/TZA_2020_ILFS_V01_M_V04_A_GLD_ALL.do>
- <https://github.com/worldbank/gld/blob/main/GLD/ZMB/ZMB_2022_LFS/ZMB_2022_LFS_V01_M_V01_A_GLD/Programs/ZMB_2022_LFS_V01_M_V01_A_GLD_ALL.do>
- <https://github.com/worldbank/gld/blob/PAK-24/Support/B%20-%20Country%20Survey%20Details/TZA/ILFS/Converting%20between%20ICLS%20Definitions.md>


## Evidence To Inspect

Use metadata and documentation from the accepted upstream steps:

- raw microdata variable names, value labels, and variable labels
- DDI/codebook descriptions
- questionnaire wording and skip patterns
- survey reports and methodology notes
- Stage 1 metadata comparison artifacts when available
- existing survey-specific derived labour-status variables, if present

Source-derived variables such as an official employment-status variable may be
the operational mapping source when their values are validated and their logic
is corroborated by questionnaire or technical documentation. Identify them as
derived and preserve the underlying raw decision variables in the report.

## ICLS Decision

Determine whether the survey employment concept includes or excludes own-use
production.

- `ICLS-13`: employment may include own-account production for own final use,
  often important for subsistence agriculture.
- `ICLS-19`: employment is work for pay or profit/market exchange; own-use
  production is not automatically employment unless the survey establishes sale,
  barter, pay, or profit orientation.

Use the questionnaire wording, agriculture/own-use follow-up questions, skip
patterns, and methodology notes. If the evidence is mixed, report the uncertainty
rather than forcing a version.

Key signs of `ICLS-19` are questions that separate production mainly for sale,
barter, pay, or profit from production mainly for own final use. Key signs of
`ICLS-13` are broader work questions that count own-account subsistence
production as employment without a market-orientation filter.

## lstatus Decision Tree

GLD `lstatus` has three codes:

- `1`: employed
- `2`: unemployed
- `3`: not in the labour force

Build the decision in branch order:

1. Identify all conditions that make a person employed.
2. Among people not already employed, identify unemployment from job search and
   availability, including future-starter logic when present.
3. Assign the remaining in-scope population to not in the labour force.
4. Respect `minlaborage`; downstream harmonization should leave `lstatus` missing
   below the labour-module age universe.

Record each source variable separately when possible. The same raw variable may
appear in more than one row if different values map to different statuses.

For employment, inspect work, household business, agriculture/livestock, unpaid
family work, temporary absence, return-to-job, duration of absence, continued pay,
and job-attachment questions. Follow questionnaire routing when temporary absence
is split by reason or expected return.

For unemployment, use the survey's search and availability questions. Future
starters can be unemployed when the survey identifies a job/business start and
availability before the start. Code unemployment only after employment conditions
have been exhausted.

## Reference Periods

Default to the 7-day/current reference period because it is the standard GLD
anchor and the most common survey structure.

Also inspect 12-month labour-status questions. Report a 12-month table only when
the survey has enough information to map annual employed, unemployed, and not in
labour force concepts. If the survey only asks whether a person worked at any
point in the year, report that annual unemployment/non-labour-force cannot be
reliably derived without user-provided instructions.

## Corpus Learning (Advisory, When In Doubt)

If this decision would otherwise be `confidence: low` or raise a review item, you
MAY consult the GLD corpus read-only for the range of past codings:
`py gld-identification/scripts/query_corpus_by_tag.py --tag lstatus --country CCC --survey SURV`.
Never copy a prior decision; set `corpus_consulted: true`, record `corpus_evidence`,
and raise a review item. See `../../references/corpus_learning.md`.

## Outputs

Write both files to the survey Work area, preferably:

```text
<...>_GLD/Work/2 - Identification/lstatus/
  [CCC]_[YYYY]_[SurveyName]_lstatus_report.md
  [CCC]_[YYYY]_[SurveyName]_lstatus_decision.json
```

See `references/report_contract.md` for the short report structure and compact
JSON sidecar fields. Use `scripts/lstatus_decision_check.py` to validate
that the JSON handoff has the expected shape.

## Common Pitfalls

- Do not treat all agricultural or household production as employed without
  checking the ICLS concept and market-orientation questions.
- Do not infer unemployment from job search alone if availability is observed.
- Do not ignore temporary absence and job-attachment questions.
- Do not force a 12-month `lstatus_year` decision from partial annual work data.
- Do not collapse the decision into prose only; downstream harmonization needs
  the tabular conditions.







