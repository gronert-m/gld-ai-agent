---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-psu
canonical_label: "Primary Sampling unit"
variable_name: psu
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
    - "primary"
    - "sampling"
    - "unit"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`psu` is the GLD variable for primary sampling unit.

## Conceptual intent

This variable standardizes primary sampling unit for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Populate `psu` only from a variable delivered in the survey files and documented as the primary sampling unit. Preserve the delivered codes as strings, including meaningful leading zeros.

Primary sampling units are normally frame or design information rather than questionnaire responses. The absence of a questionnaire item is therefore not evidence that the variable is unavailable. If the sampling documentation says that the design uses primary sampling units but the delivered files contain no PSU variable, leave `psu` missing and record the omission. Do not synthesize a PSU from geographic names, administrative codes, or other location fields.

Template implementation:

```stata
gen psu = ""
label var psu "Primary sampling units"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Every populated value must trace to the delivered, documented primary-sampling-unit variable.
- When the documented design uses primary sampling units but the files omit the variable, `psu` must remain missing and the omission must be recorded.
- Missingness must match the delivered PSU variable and the sample coverage documented for that design field.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Several delivered fields could be the primary sampling unit and the design documentation does not identify the correct source.
- A candidate field is described only as geography and is not documented as the primary sampling unit.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Treating questionnaire silence as evidence that no PSU variable exists.
- Constructing `psu` from region, district, or another geographic field that is not the delivered PSU variable.
- Inventing a PSU code when the documented design variable is absent from the files.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added delivered-design-source and missing-variable safeguards | GLADA knowledge audit |
