<!--
Template for the "# Industry and occupation classifications" report section.
Copy this skeleton into the report and fill it. Do not invent a different table
format. Keep exactly the listed columns. The ONLY permitted extra column is an
English-translation column placed immediately after the original raw-label,
raw-description, or source-text column when that text is not in English.

Each table cell shows: [generic description of what belongs there]. Where a
country EXAMPLE is given it is illustrative only — replace it, never copy it.
All counts unweighted unless the user asks otherwise.
-->

# Industry and occupation classifications

## Industry

[Short paragraph: the raw industry variable(s), what the documented
classification evidence says, and the observed code shape.]

<!-- Step 0: documented classification evidence -->
| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Industry | [data labels / questionnaire / codebook / technical note / none found] | [what the source states — EXAMPLE: "NACE Rev. 2 four-digit level"] | [EXAMPLE: documented as NACE Rev. 2, so a crosswalk to ISIC is needed] |

<!-- Step 1: raw code shape -->
| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|
| `[RAW_VAR]` | [label / meaning] | [N] | [N] | [EXAMPLE: 3 digits only / mixed 1-4 digits] | [EXAMPLE: numeric storage hides leading zeros] |

<!-- Step 2/3: candidate decision table. Required. Include at least the first
     four candidate rows shown below. Add other tested candidates when the raw
     code shape, labels, documentation, or broad-variable triangulation makes
     them plausible. Match evidence = helper-file result, distinct-code match
     rate, or documented crosswalk evidence. Triangulation evidence = labels,
     documentation, broad variable check, section/major-group agreement, or
     main/secondary consistency. -->
| Candidate configuration | Example | Version tested | Match evidence | Triangulation evidence | Assessment |
|---|---|---|---|---|---|
| Raw as stored | [example] | [version / none] | [match result] | [labels, documentation, broad variable check] | [chosen / reject, reason] |
| Leading-zero padding | [example] | [version / none] | [match result] | [evidence] | [chosen / reject, reason] |
| First two digits plus `00` | [example] | [version / none] | [match result] | [evidence] | [chosen / reject, reason] |
| Other tested candidate | [example] | [version / none] | [match result] | [evidence] | [chosen / reject, reason] |

<!-- Step 4: unmatched or invalid codes under the best configuration. Required
     when any code is recoded to missing after all defensible transformations
     and fallbacks. Share denominator = nonmissing detailed source observations
     in the relevant universe before invalid values are recoded to missing. For
     industry and occupation, flag human review if any one code exceeds 1
     percent or if all unmatched/invalid codes together exceed 1 percent. -->
| Unmatched or invalid raw code | Candidate formatted code | Label / raw description | Cases | Share of nonmissing source | Action | Reason |
|---|---|---|---:|---:|---|---|
| [code] | [formatted] | [label] | [N] | [XX.X%] | [recoded to missing / retained at broader level] | [reason] |

Human review flag: [Yes / No]. [If yes, state which code or combined unmatched group crossed the threshold.]

[Conclusion paragraph: is the classification documented or only inferred? ISIC
directly, national/regional, or empirical? Best version, defensible level, and
whether GLD should keep detailed codes, collapse to two digits plus `00`, or
leave unresolved codes missing. For industry, state whether `industrycat10` is
derived from the chosen `industrycat_isic` source after `isic_version` is
determined.]

## Occupation

[Short paragraph: the raw occupation variable(s), documented classification
evidence, and observed code shape.]

| Classification area | Evidence source | What it says | Interpretation |
|---|---|---|---|
| Occupation | [data labels / questionnaire / codebook / technical note / none found] | [EXAMPLE: "ISCO-08" / "international standard classification"] | [EXAMPLE: version documented / version not documented and must be inferred] |

| Raw variable | Label / meaning | Nonmissing cases | Distinct codes | Observed code lengths | Notes |
|---|---|---:|---:|---|---|
| `[RAW_VAR]` | [label / meaning] | [N] | [N] | [observed lengths] | [notes] |

| Candidate configuration | Example | Version tested | Match evidence | Triangulation evidence | Assessment |
|---|---|---|---|---|---|
| Raw as stored | [example] | [version / none] | [match result] | [labels, documentation, broad variable check] | [chosen / reject, reason] |
| Leading-zero padding | [example] | [version / none] | [match result] | [evidence] | [chosen / reject, reason] |
| First two digits plus `00` | [example] | [version / none] | [match result] | [evidence] | [chosen / reject, reason] |
| Other tested candidate | [example] | [version / none] | [match result] | [evidence] | [chosen / reject, reason] |

| Unmatched or invalid raw code | Candidate formatted code | Label / raw description | Cases | Share of nonmissing source | Action | Reason |
|---|---|---|---:|---:|---|---|
| [code] | [formatted] | [label] | [N] | [XX.X%] | [recoded to missing / retained at broader level] | [reason] |

Human review flag: [Yes / No]. [If yes, state which code or combined unmatched group crossed the threshold.]

[Conclusion paragraph for occupation.]
