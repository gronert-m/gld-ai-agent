---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_mod_age
canonical_label: "Migration module application age"
variable_name: migrated_mod_age
module_id: MOD-MIG
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_integer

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
    - "migration"
    - "module"
    - "application"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_mod_age` is the GLD variable for migration module application age.

## Conceptual intent

This variable standardizes migration module application age for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map the corresponding source-survey information to the GLD definition. Preserve the documented universe and do not infer values from unrelated variables.

Template implementation:

```stata
gen migrated_mod_age = .
label var migrated_mod_age "Migration module application age"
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
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
