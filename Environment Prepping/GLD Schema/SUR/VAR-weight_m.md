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

## Conceptual intent

This variable preserves a delivered monthly weight and its monthly estimation basis. It does not represent an annual weight unless the source documentation says so.

## Construction notes

Populate `weight_m` only when the source documentation or weight behavior establishes that the weight expands one survey month. Record whether it is a person or household weight and which population universe it covers.

Keep the delivered monthly scale. Do not divide or multiply `weight_m` to make an annual total. If an annual weight is also needed, construct `weight` separately and document the evidence for that construction.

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
- Rescaling the delivered monthly weight inside `weight_m`.
- Filling people outside the documented monthly weight universe.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added monthly scale, universe, and preservation rules | GLADA knowledge audit |
