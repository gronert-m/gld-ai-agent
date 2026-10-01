---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-weight_q
canonical_label: "Survey weights for each quarter"
variable_name: weight_q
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
    - "quarter"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`weight_q` is the sampling weight used to produce estimates for each survey quarter.

## Conceptual intent

This variable preserves a delivered quarterly weight and its quarterly estimation basis. It does not represent an annual weight unless the source documentation says so.

## Construction notes

Populate `weight_q` only when the source documentation or weight behavior establishes that the weight expands one survey quarter. Record whether it is a person or household weight and which population universe it covers.

Keep the delivered quarterly scale. Do not divide or multiply `weight_q` to make an annual total. If an annual weight is also needed, construct `weight` separately and document the evidence for that construction.

Template implementation:

```stata
gen weight_q = .
label var weight_q "Survey sampling weight to obtain national estimates for each quarter"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- The quarter identified by `wave` must agree with the source weight's time basis.
- Missingness must match the documented universe in every quarterly file or stacked quarter.
- Quarterly weighted totals should be compared across quarters and with a matched population benchmark when available.

## Escalation triggers

- The source weight cannot be distinguished from an annual or monthly weight.
- Quarterly files use different weight definitions or universes.

## Common mistakes

- Copying an annual or monthly weight into `weight_q` because quarterly records are present.
- Rescaling the delivered quarterly weight inside `weight_q`.
- Filling people outside the documented quarterly weight universe.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added quarterly scale, universe, and preservation rules | GLADA knowledge audit |
