---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_from_code
canonical_label: "Code of migration area"
variable_name: migrated_from_code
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
    - "area"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_from_code` is the GLD variable for code of migration area.

## Conceptual intent

This variable standardizes code of migration area for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Store the source code for the person's previous usual residence at the level represented by `migrated_from_cat`. When names are available, a readable value such as `"01 - Area name"` is preferred. A documented name-only or code-only string is also valid. Preserve meaningful leading zeros and include parent codes when local codes repeat across higher-level areas.

Do not fabricate names or crosswalk an unclear code system. If the source origin level does not match the category in `migrated_from_cat`, leave this variable missing and document the raw source.

Template implementation:

```stata
gen migrated_from_code = ""
replace migrated_from_code = "" if migrated_binary != 1
label var migrated_from_code "Code of migration area as subnatid level of migrated_from_cat"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Migration follow-up information applies only to migrants.
- The stored geography level must agree with `migrated_from_cat`.
- Each code or name must identify one origin area within the survey.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The code system, geographic level, or parent area cannot be established.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Dropping leading zeros or concatenating local codes without parent context when they repeat.
- Inventing place names or using the code for current residence.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added origin-level, code-format, and uniqueness rules | GLADA knowledge audit |
