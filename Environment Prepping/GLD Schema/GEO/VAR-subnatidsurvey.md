---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-subnatidsurvey
canonical_label: "Lowest level of Subnational ID"
variable_name: subnatidsurvey
module_id: MOD-GEO
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: string

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites: []

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "lowest"
    - "level"
    - "subnational"
  typical_section_names:
    - "Geography"
---

## Definition

`subnatidsurvey` records each person's area at the lowest subnational level for which the survey design supports representative estimates.

## Conceptual intent

This variable separates statistical representativeness from the finer geography that the data happen to identify. It can use an administrative area, an urban or rural domain, or another documented reporting domain.

## Construction notes

Establish the lowest representative level from an official survey report, sampling document, explicit design statement, or official estimate table. An official results or annex table that publishes survey estimates for named reporting domains is strong evidence for those domains. It can govern when broad methodology prose conflicts with the survey's explicit reporting practice. A sample-allocation table or counts of sampled units do not prove representativeness by themselves. The presence of `subnatid1`, `subnatid2`, `subnatid3`, or strata also does not prove it.

When the survey is representative at the first administrative level, copy each record's `subnatid1` value. Use the same pattern for another supported subnational level. Do not store the literal text `"subnatid1"` or `"subnatid2"`. When representativeness uses urban or rural domains or a separate regional grouping, construct the documented domain as a string and retain its labels. If the survey is representative only nationally, leave `subnatidsurvey` blank and document that fact.

Use the most conservative level that the design and official-results evidence support. Do not infer a finer level from sample size, sample-allocation tables, record counts, or available geography alone.

Template implementation:

```stata
gen str subnatidsurvey = ""
label var subnatidsurvey "Administrative level at which survey is representative"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Every populated value must correspond to the record's area or domain at the documented representative level.
- If `subnatidsurvey` copies a `subnatid*` variable, the two values must match record by record.
- The claimed level must agree with the survey design and with any published representativeness statement.
- Official estimate tables used as evidence must publish estimates for the claimed reporting domains, not only sample counts.
- When `hhid` is available, the value should be invariant within each household-wave.

## Escalation triggers

- No survey-design evidence states a subnational representative level.
- Official sources disagree about the lowest representative level.
- The documented reporting domain cannot be reproduced from available variables.

## Common mistakes

- Treating available or identifiable geography as proof of representativeness.
- Treating a sample-allocation or observation-count table as an official estimate table.
- Copying the finest available `subnatid*` variable without checking the survey design.
- Storing a variable name as literal text instead of its record-level value.
- Claiming representativeness from sample counts or large cells alone.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added design-evidence and record-level construction rules | GLADA knowledge audit |
