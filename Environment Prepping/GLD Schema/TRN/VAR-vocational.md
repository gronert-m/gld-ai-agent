---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-vocational
canonical_label: "Ever received vocational training"
variable_name: vocational
module_id: MOD-TRN
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: binary

# --- Allowed output values ---
value_codes:
  - value: 0
    label: "No"
  - value: 1
    label: "Yes"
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
    - "ever"
    - "received"
    - "vocational"
    - "training"
  typical_section_names:
    - "Training"
---

## Definition

`vocational` indicates whether the person has ever received vocational training under the source survey's training concept.

## Conceptual intent

This variable records training participation. It establishes the universe for the training follow-up variables.

## Construction notes

Use a retained survey question that explicitly identifies vocational or job-related training participation and matches the documented training concept. Code 1 for an explicit positive response and 0 for an explicit negative response within the question universe.

Do not infer training from occupation, industry, education level, a qualification title, or a broad program name alone. Keep unknown, unasked, and out-of-universe cases missing. Document whether the source asks about lifetime participation or a finite period.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen vocational = .
label var vocational "Ever received vocational training"
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Code 0 requires an explicit negative response in the applicable universe.
- All populated training follow-ups require `vocational = 1`.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The source mentions a program or qualification but does not establish training participation.
- The source reference period cannot be established.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Coding training from a program name, occupation, or education credential alone.
- Coding 0 for people who were not asked the training question.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added participation evidence and follow-up universe rules | GLADA knowledge audit |
