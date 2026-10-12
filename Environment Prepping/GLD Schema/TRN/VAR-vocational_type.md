---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-vocational_type
canonical_label: "Type of vocational training"
variable_name: vocational_type
module_id: MOD-TRN
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Inside Enterprise"
  - value: 2
    label: "External"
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
    - "type"
    - "vocational"
    - "training"
  typical_section_names:
    - "Training"
---

## Definition

`vocational_type` records whether the vocational training took place inside an enterprise or externally.

## Conceptual intent

This variable preserves the two training-type categories defined by the GLD template for people with vocational training.

## Construction notes

Use the questionnaire wording and response labels to decide whether training was inside an enterprise or external. Do not infer the type from the employer's identity, the funding source, the field of study, or a broad program name.

Populate this variable only when `vocational = 1`. If the source permits mixed delivery and does not identify a main type, leave the value missing and document the limitation.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen vocational_type = .
label values vocational_type lblvocational_type
label var vocational_type "Type of vocational training"
```

## Consistency checks

- Every populated value must be one of: 1, 2.
- Training follow-up information applies only to people with vocational training.
- Each source category must map by its documented delivery setting.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- A mixed or unclear delivery setting cannot be assigned to one of the two codes.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Inferring training type from who financed the training.
- Forcing a mixed or undocumented program into inside-enterprise or external training.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added delivery-setting evidence and mixed-type rules | GLADA knowledge audit |
