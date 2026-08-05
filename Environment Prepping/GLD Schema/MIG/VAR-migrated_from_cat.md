---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_from_cat
canonical_label: "Category of migration area"
variable_name: migrated_from_cat
module_id: MOD-MIG
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "From same admin3 area"
  - value: 2
    label: "From same admin2 area"
  - value: 3
    label: "From same admin1 area"
  - value: 4
    label: "From different admin1 area"
  - value: 5
    label: "From other country"
  - value: 6
    label: "Within country, admin unknown"
  - value: 7
    label: "Wholly unknown"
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
    - "category"
    - "migration"
    - "area"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_from_cat` is the GLD variable for category of migration area.

## Conceptual intent

This variable standardizes category of migration area for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map the corresponding source-survey information to the GLD definition. Preserve the documented universe and do not infer values from unrelated variables.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen migrated_from_cat = .
replace migrated_from_cat = . if migrated_binary != 1
label values migrated_from_cat lblmigrated_from_cat
label var migrated_from_cat "Category of migration area"
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5, 6, 7.
- Migration follow-up information applies only to migrants.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
