---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-weight_m
canonical_label: "Survey weights for each month"
variable_name: weight_m
module_id: MOD-SUR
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
prerequisites: []

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "survey"
    - "weights"
    - "each"
    - "month"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`weight_m` is the sampling weight used to produce estimates for each survey month.

`weight_m` is not an active output of the current harmonization workflow. A monthly source weight uses the active period-weight variable `weight_q` and its arithmetic operation; record that the period is a month.

## Conceptual intent

This variable preserves a delivered monthly weight and its monthly estimation basis. It does not represent an annual weight unless the source documentation says so.

## Construction notes

Populate `weight_m` only when the source documentation or weight behavior establishes that the weight expands one survey month. Record whether it is a person or household weight and which population universe it covers.

Preserve the monthly estimation basis. A documented scale conversion, such as multiplying a source expressed in thousands of people by 1000, is permitted. Record the factor, input units and evidence. Keep missing weights missing. Do not divide or multiply a monthly weight to make an annual total here. If an annual weight is also needed, construct `weight` separately and document the evidence for that construction.

Template implementation:

```stata
gen weight_m = .
label var weight_m "Survey sampling weight to obtain national estimates for each month"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- The month identified by `wave` or `int_month` must agree with the source weight's time basis.
- Missingness must match the documented universe in every monthly file or stacked month.
- Monthly weighted totals should be compared across months and with a matched monthly or population benchmark when available.

## Escalation triggers

- The source weight cannot be distinguished from an annual or quarterly weight.
- Monthly files use different weight definitions or universes.

## Common mistakes

- Copying an annual or quarterly weight into `weight_m` because monthly records are present.
- Changing a monthly weight into an annual weight, or applying an undocumented scale factor.
- Filling people outside the documented monthly weight universe.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added monthly scale, universe, and preservation rules | GLADA knowledge audit |
| 2026-10-14 | 0.3 | Clarified that the active workflow uses weight_q for monthly weights and permits documented scale conversions | Owner (Angelo) |
