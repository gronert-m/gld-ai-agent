---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-ssu
canonical_label: "Secondary Sampling unit"
variable_name: ssu
module_id: MOD-SUR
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
prerequisites: []

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "secondary"
    - "sampling"
    - "unit"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`ssu` is the GLD variable for secondary sampling unit.

## Conceptual intent

This variable standardizes secondary sampling unit for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Populate `ssu` only from a variable delivered in the survey files and documented as the secondary sampling unit. Preserve the delivered codes as strings, including meaningful leading zeros.

Secondary sampling units are normally frame or design information rather than questionnaire responses. The absence of a questionnaire item is therefore not evidence that the variable is unavailable. If the sampling documentation says that the design uses secondary sampling units but the delivered files contain no SSU variable, leave `ssu` missing and record the omission. Do not synthesize an SSU from geographic names, administrative codes, or other location fields.

Template implementation:

```stata
gen ssu = ""
label var ssu "Secondary sampling units"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Every populated value must trace to the delivered, documented secondary-sampling-unit variable.
- When the documented design uses secondary sampling units but the files omit the variable, `ssu` must remain missing and the omission must be recorded.
- Missingness must match the delivered SSU variable and the sample coverage documented for that design field.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Several delivered fields could be the secondary sampling unit and the design documentation does not identify the correct source.
- A candidate field is described only as geography and is not documented as the secondary sampling unit.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Treating questionnaire silence as evidence that no SSU variable exists.
- Constructing `ssu` from region, district, or another geographic field that is not the delivered SSU variable.
- Inventing an SSU code when the documented design variable is absent from the files.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added delivered-design-source and missing-variable safeguards | GLADA knowledge audit |
