---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-urban
canonical_label: "Binary - Individual in urban area"
variable_name: urban
module_id: MOD-GEO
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
  - value: 0
    label: "Rural"
  - value: 1
    label: "Urban"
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
    - "binary"
    - "individual"
    - "urban"
    - "area"
  typical_section_names:
    - "Geography"
---

## Definition

`urban` identifies whether the person's current residence is rural or urban.

## Conceptual intent

This variable preserves the survey's own rural and urban classification for the person's current residence.

## Construction notes

Use the source residence classification and its value labels. Map a documented rural category to 0 and a documented urban category to 1. Keep nonresponse, unknown, refused, not-applicable, and placeholder codes missing.

Do not infer `urban` from population size, administrative level, industry, occupation, or a place name alone. When the source uses more than two settlement types, map them only when the questionnaire, codebook, or official survey classification identifies which categories are rural and urban. Document every grouped category.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte urban = .
label var urban "Location is urban"
la de lblurban 1 "Urban" 0 "Rural"
label values urban lblurban
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Each source category must map by its documented rural or urban meaning, not by raw numeric order.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The source has mixed, peri-urban, nomadic, or other settlement categories that cannot be assigned to rural or urban from the available documentation.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Assuming that raw code 1 means urban without reading its label.
- Inferring rural or urban status from geography names or administrative level alone.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Corrected the binary codes and added source-classification rules | GLADA knowledge audit |
