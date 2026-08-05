---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-wmonths
canonical_label: "Months worked in the last 12 months, primary job (7-day ref period)"
variable_name: wmonths
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_continuous

# --- Allowed output values ---
value_codes: null
allowed_range:
  min: 0
  max: 12

# --- Derivation graph ---
derived_from: []
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "months"
    - "worked"
    - "last"
    - "months"
    - "primary"
  typical_section_names:
    - "Labour"
---

## Definition

`wmonths` is the GLD variable for months worked in the last 12 months, primary job (7-day ref period).

This definition may appear confusing since it is months out of the past 12 months of work for the 7 day recall and there is a wmonths_year variable for the 12 month recall. It is not clearly defined in the guidelines, yet I would read it as the number of months in the main job for the 7 day recall job, which would be fewer than the wmonths_year number if the person switched jobs say 2 months ago, had the previous one since over a year.

## Conceptual intent

This variable standardizes months worked in the last 12 months, primary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Record the number of months worked during the preceding 12 months in the primary job identified for the seven-day reference period. Count only work in that job; do not combine months worked in earlier or different jobs.

Values may range from 0 through 12. `wmonths` is continuous so fractional months, such as 0.5 or 2.5, may be retained when the source information supports that precision. Do not round a reported fraction to a whole month without a documented reason.

Template implementation:

```stata
gen wmonths = .
replace wmonths = . if lstatus != 1
label var wmonths "Months of work in past 12 months primary job 7 day recall"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Populated values must fall between 0 and 12, inclusive; fractional months are valid.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Combining time worked in different jobs rather than counting only the primary job identified for the seven-day reference period.
- Rounding fractional months to whole months when the source supports greater precision.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
