---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-unitwage_2_year
canonical_label: "Time unit of last wages payment, secondary job (12-mon ref period)"
variable_name: unitwage_2_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Daily"
  - value: 2
    label: "Weekly"
  - value: 3
    label: "Every two weeks"
  - value: 4
    label: "Twice monthly"
  - value: 5
    label: "Monthly"
  - value: 6
    label: "Quarterly"
  - value: 7
    label: "Every six months"
  - value: 8
    label: "Annually"
  - value: 9
    label: "Hourly"
  - value: 10
    label: "Other"
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus_year
    condition: "Populate this job variable only in the employed universe defined by lstatus_year = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "how much were you paid"
    - "wage reference period"
    - "earnings reference period"
    - "pay for last week"
    - "pay for last month"
  typical_section_names:
    - "Labour"
---

## Definition

`unitwage_2_year` is the GLD variable for time unit of last wages payment,
secondary job
(12-mon ref period).

## Conceptual intent

This variable standardizes time unit of last wages payment,
secondary job
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

`unitwage_2_year` records the time period that the reported secondary-job wage amount covers. It does not record the worker's general pay frequency or the regularity with which payment is made.

For example, if one question asks, "How much money were you paid last month?" and another asks, "With what regularity are you paid?", code `unitwage_2_year` as monthly from the first question. Do not use the second question's answer, which describes payment regularity rather than the reference period of the reported wage amount.

Map the source question that establishes the reported wage amount's reference period to the GLD codes. Preserve the documented universe and do not infer values from unrelated variables.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte unitwage_2_year = .
label var unitwage_2_year "Last wages' time unit secondary job 12 month recall"
label values unitwage_2_year lblunitwage_year
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Using a general pay-frequency question instead of the reference period of the reported wage amount.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
