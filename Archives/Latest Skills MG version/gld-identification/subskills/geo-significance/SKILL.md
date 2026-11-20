---
name: geo-significance
description: >-
  GLD identification subskill for determining the geographic significance or
  representativeness level of a survey, for later coding of subnatidsurvey.
  Uses survey documentation, methodology notes, and published tabular results;
  does not infer significance from raw microdata labels alone and does not write
  harmonization code.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Geographic Significance

Identify the lowest documented representative domain, separately recording
sample stratification, published reporting domains, and merely available
geographic variables.
This is an identification step for `subnatidsurvey`; the later geography
harmonization step translates the raw variables into GLD code.

## Scope

Determine only two things:

1. The geographic significance level.
2. The raw survey variable(s) that code it.

Do not treat availability, stratification, allocation, publication, and
representativeness as synonyms. Require explicit evidence for representative
domains; otherwise mark the status as `insufficient_evidence`.

Do not write Stata harmonization code. Do not decide the final string formatting
for `subnatid1`, `subnatid2`, or `subnatidsurvey` beyond naming the raw variables
needed downstream.

## Sources

Use the documentation stored by the standard GLD folder structure, especially:

- `Doc/Reports/`
- `Doc/Technical/`
- `Doc/Questionnaires/`, only when it helps identify geography variables
- metadata-comparison outputs, especially the `*_source_data_schema.json`, for raw
  variable names, labels, and value labels

Official references:

- GLD Geography manual: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Geography.md
- GLD folder template: https://github.com/worldbank/gld/blob/main/Support/C%20-%20Templates/Create%20GLD%20Folders.R

## Evidence Hierarchy

The decision cannot be based on microdata labels alone. A variable called
`district` does not prove the survey is district-representative.

Use this hierarchy to decide the significance level:

1. Published report tables or report text that present official results by a
   geographic breakdown.
2. Methodology or sampling documentation that states the representativeness level.
3. Other documentation that clearly describes the survey domains.

If report tables and methodology contradict each other, report tables and report
introductions trump methodology sections. Note the contradiction briefly in the
report.

After the significance level is identified, use raw metadata and the
metadata-comparison outputs only to identify which source variable(s) code that
level in the microdata.

## Decision Rules

- If the survey is nationally representative only, set the significance level to
  the three-letter ISO country code used by GLD for the country. The raw variable
  list can be `none`.
- If significance is by an administrative level, name that level, for example
  `subnatid1`, `subnatid2`, or `subnatid1 + urban/rural`.
- If urban/rural is part of the significance level, include the raw urban/rural
  variable among the selected raw variables.
- If the evidence supports only a broad region or survey-specific domain that
  does not map cleanly to `subnatid#`, state the domain as described and name the
  raw variable(s).
- If no defensible decision can be made from documentation, mark the significance
  level as `manual review` and list the unresolved issue.

## Corpus Learning (Advisory, When In Doubt)

If this decision would otherwise be `confidence: low` or raise a review item, you
MAY consult the GLD corpus read-only for the range of past codings:
`py gld-identification/scripts/query_corpus_by_tag.py --tag subnatidsurvey --country CCC --survey SURV`.
Never copy a prior decision; set `corpus_consulted: true`, record `corpus_evidence`,
and raise a review item. See `../../references/corpus_learning.md`.

## Output

Write:

```text
<...>_GLD/Work/2 - Identification/geo-significance/
  [CCC]_[YYYY]_[SurveyName]_geo_significance_report.md
  [CCC]_[YYYY]_[SurveyName]_geo_significance_decision.json
```

Use `references/report_contract.md` for the exact compact report shape.
