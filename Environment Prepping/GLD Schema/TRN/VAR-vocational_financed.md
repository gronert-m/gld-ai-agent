---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-vocational_financed
canonical_label: "How training was financed"
variable_name: vocational_financed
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
    label: "Employer"
  - value: 2
    label: "Government"
  - value: 3
    label: "Mixed Employer-Government"
  - value: 4
    label: "Own funds"
  - value: 5
    label: "Other"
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
    - "training"
    - "financed"
  typical_section_names:
    - "Training"
---

## Definition

`vocational_financed` is the GLD variable for how training was financed.

If several sources financed the training, use the source-designated main source.

## Conceptual intent

This variable groups the documented source of training finance for people with vocational training.

## Construction notes

Map employer finance to 1, government finance to 2, combined employer and government finance to 3, own funds to 4, and other stated finance to 5. Use response labels, not raw numeric order.

When several sources are recorded, use an explicit main source if the survey identifies one. Code 3 when the source explicitly records combined employer and government finance. Do not invent a priority among other multiple responses. Populate this variable only when `vocational = 1`.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen vocational_financed = .
label var vocational_financed "How training was financed"
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
- Training follow-up information applies only to people with vocational training.
- Each source category must map by its financing meaning, not by numeric order.
- Code 3 requires evidence of both employer and government finance.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- Several financing sources are selected and the source does not identify a main source or the employer-government combination.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Assuming the raw code order matches the GLD code order.
- Inferring finance from training type, provider, or program name.
- Treating nonresponse as code 5, "Other."
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added financing mappings and multiple-source rules | GLADA knowledge audit |
