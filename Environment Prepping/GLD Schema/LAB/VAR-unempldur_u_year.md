---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-unempldur_u_year
canonical_label: "Unemployment duration (months) upper bracket (12-mon ref period)"
variable_name: unempldur_u_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_continuous

# --- Allowed output values ---
value_codes: null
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
    condition: "Populate annual unemployment-duration bounds only when lstatus_year = 2."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "unemployment"
    - "duration"
    - "months"
    - "upper"
    - "bracket"
  typical_section_names:
    - "Labour"
---

## Definition

`unempldur_u_year` is the GLD variable for unemployment duration (months)
upper bracket (12-mon ref period).

## Conceptual intent

This variable standardizes unemployment duration (months)
upper bracket (12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Populate `unempldur_u_year` only when the questionnaire asks an explicit duration question for people classified as `lstatus_year = 2`. Do not copy the seven-day unemployment duration into this variable.

Use the upper bound of the annual unemployment-duration interval and store the bound in months. Construct `unempldur_l_year` and `unempldur_u_year` from the same annual source response and the same unit conversion. For an exact duration in months, use the same value for both bounds. For a closed bracket, use the documented limits. For an open-ended highest bracket, leave `unempldur_u_year` missing and retain its documented lower limit in `unempldur_l_year`.

Construct the duration bounds after `lstatus_year`. Do not use either bound to assign or revise annual labour status.

Template implementation:

```stata
gen byte unempldur_u_year = .
replace unempldur_u_year = . if lstatus_year != 2
label var unempldur_u_year "Unemployment duration (months) upper bracket"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Apply the labour-module age universe before constructing this variable.
- Every populated value must have `lstatus_year = 2` and explicit annual duration evidence.
- When both bounds are populated, `unempldur_u_year` must be greater than or equal to `unempldur_l_year`.
- Both annual bounds must use months and must come from the same source category.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire has no explicit annual unemployment-duration question.
- The source bracket limits or source time unit cannot be established.
- The constructed upper bound is less than the lower bound.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Carrying the seven-day unemployment duration into the annual variable.
- Populating annual duration outside `lstatus_year = 2`.
- Inventing an upper limit for an open-ended bracket.
- Filling observations outside the applicable questionnaire universe.
- Mixing seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added explicit annual evidence, unemployment universe, and paired-bracket rules | GLADA knowledge audit |
