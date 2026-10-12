---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-vocational_field_orig
canonical_label: "Field of training"
variable_name: vocational_field_orig
module_id: MOD-TRN
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: string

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
    - "field"
    - "training"
  typical_section_names:
    - "Training"
---

## Definition

`vocational_field_orig` preserves the source survey's original field-of-training code.

## Conceptual intent

This variable retains source detail for training fields without imposing a new field classification.

## Construction notes

Copy the original field code to a string and preserve meaningful leading zeros. Use the field associated with the vocational training covered by `vocational`. Keep source labels in the mapping documentation when they are available.

Populate this variable only when `vocational = 1`. Do not replace the original code with a harmonized field, occupation code, education code, or program name inferred from another variable.

Template implementation:

```stata
gen str vocational_field_orig = ""
label var vocational_field_orig "Original field of training information"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Training follow-up information applies only to people with vocational training.
- Each populated value must reproduce one source field code apart from its string storage type.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- Several training episodes have different fields and the source does not identify the episode represented by the follow-up block.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Dropping leading zeros or replacing the original field code with a new classification.
- Inferring the field from occupation, qualification, or a broad program name.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added original-code preservation and episode rules | GLADA knowledge audit |
