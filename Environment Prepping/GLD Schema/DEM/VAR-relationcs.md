---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-relationcs
canonical_label: "Relationship to head of household country/region specific"
variable_name: relationcs
module_id: MOD-DEM
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to:
  - VAR-relationharm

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
    - "relationship"
    - "head"
    - "household"
    - "country"
    - "region"
  typical_section_names:
    - "Demography"
---

## Definition

`relationcs` is the GLD variable for relationship to head of household country/region specific.

country or regionally specific categories

## Conceptual intent

This variable standardizes relationship to head of household country/region specific for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve the source survey's country- or region-specific relationship categories as integer codes, with their original value labels documented. Exclude source placeholder and nonresponse codes.

Use `relationcs` as the source for constructing `relationharm`, but do not assume a universal direct numeric recode. The harmonized mapping must be decided from the source labels and the logical household relationships.

Template implementation:

```stata
gen relationcs = .
label var relationcs "Relationship to the head of household - Country original"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Discarding the source value labels needed to construct `relationharm`.
- Assuming that country-specific numeric codes have the same meaning across surveys.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Clarified categorical source role for relationharm | GLD Team |
