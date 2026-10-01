---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-vocational_length_l
canonical_label: "Length of training in months, lower limit"
variable_name: vocational_length_l
module_id: MOD-TRN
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
  - variable_id: VAR-vocational
    condition: "Training follow-up information applies only to people with vocational training."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "length"
    - "training"
    - "months"
    - "lower"
    - "limit"
  typical_section_names:
    - "Training"
---

## Definition

`vocational_length_l` records the lower bound of vocational-training duration in months.

## Conceptual intent

This variable preserves the lower endpoint of an exact or bracketed training duration.

## Construction notes

For an exact duration in months, set the lower and upper bounds to the same value. For a duration bracket, store its documented lower endpoint here. Convert another unit to months only when the source or project rule states the conversion.

Populate this variable only when `vocational = 1`. Do not infer duration from a course or program name.

Template implementation:

```stata
gen vocational_length_l = .
label var vocational_length_l "Length of training in months, lower limit"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Training follow-up information applies only to people with vocational training.
- Values must be nonnegative months.
- When `vocational_length_u` is populated, the lower bound must not exceed the upper bound.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The duration unit or bracket endpoint is not documented.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Treating days, weeks, or years as months without a documented conversion.
- Inferring duration from a training program name.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added exact, bracketed, and unit-conversion rules | GLADA knowledge audit |
