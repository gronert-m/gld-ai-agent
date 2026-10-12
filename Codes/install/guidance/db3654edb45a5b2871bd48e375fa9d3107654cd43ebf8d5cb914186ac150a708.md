---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-unempldur_u
canonical_label: "Unemployment duration (months) upper bracket (7-day ref period)"
variable_name: unempldur_u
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
  - variable_id: VAR-lstatus
    condition: "Populate unemployment-duration bounds only when lstatus = 2."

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

`unempldur_u` is the GLD variable for unemployment duration (months)
upper bracket (7-day ref period).

## Conceptual intent

This variable standardizes unemployment duration (months)
upper bracket (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Populate `unempldur_u` only for people with `lstatus = 2`. Use the upper bound of the reported unemployment-duration interval and store the bound in months. Construct `unempldur_l` and `unempldur_u` from the same source response and the same unit conversion.

If the source reports an exact duration in months, use that value for both bounds. If the source reports a closed bracket, use the documented lower and upper limits. If the highest bracket is open ended, leave `unempldur_u` missing and retain its documented lower limit in `unempldur_l`. Do not invent an upper limit.

Construct unemployment duration after `lstatus`. Do not use either duration bound to assign or revise `lstatus`.

Template implementation:

```stata
gen byte unempldur_u = .
replace unempldur_u = . if lstatus != 2
label var unempldur_u "Unemployment duration (months) upper bracket"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Apply the labour-module age universe before constructing this variable.
- Every populated value must have `lstatus = 2`.
- When both bounds are populated, `unempldur_u` must be greater than or equal to `unempldur_l`.
- Both bounds must use months and must come from the same source category.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The source bracket limits or source time unit cannot be established.
- The constructed upper bound is less than the lower bound.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Populating unemployment duration outside `lstatus = 2`.
- Combining a lower bound and an upper bound from different source questions or units.
- Inventing an upper limit for an open-ended bracket.
- Filling observations outside the applicable questionnaire universe.
- Mixing seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added the unemployment universe and paired-bracket construction rules | GLADA knowledge audit |
