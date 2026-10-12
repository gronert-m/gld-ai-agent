---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_from_country
canonical_label: "Code of migration country"
variable_name: migrated_from_country
module_id: MOD-MIG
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
  - variable_id: VAR-migrated_binary
    condition: "Migration follow-up information applies only to migrants."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "code"
    - "migration"
    - "country"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_from_country` is the GLD variable for code of migration country.

## Conceptual intent

This variable standardizes code of migration country for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map an explicit country of previous usual residence to its ISO three-letter code. Use a documented country crosswalk when the source stores national codes or names. Populate this variable only for migrants whose origin country is known. A known foreign origin with no country detail supports `migrated_from_cat = 5` but leaves `migrated_from_country` blank.

Template implementation:

```stata
gen migrated_from_country = ""
replace migrated_from_country = "" if migrated_binary != 1
label var migrated_from_country "Code of migration country (ISO 3 Letter Code)"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Migration follow-up information applies only to migrants.
- Each populated value must be a valid ISO three-letter country code.
- A populated value must agree with `migrated_from_cat = 5`.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- A source country code or name has no documented ISO correspondence.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Copying an undocumented national country code into the ISO field.
- Filling a country for internal migrants or inferring a specific country from a generic foreign-origin response.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added ISO mapping and foreign-origin consistency rules | GLADA knowledge audit |
