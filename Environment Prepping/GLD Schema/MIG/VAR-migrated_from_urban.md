---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_from_urban
canonical_label: "Migrated from area"
variable_name: migrated_from_urban
module_id: MOD-MIG
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: binary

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
    - "migrated"
    - "from"
    - "area"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_from_urban` is the GLD variable for migrated from area.

No means migrated from rural area

## Conceptual intent

This variable standardizes migrated from area for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map an explicit urban or rural classification for the person's previous usual residence. Use the source labels to identify urban and rural. Do not use the urban status of the current residence, birthplace, workplace, or a former household member's destination.

Populate the variable only for people with `migrated_binary = 1`. Leave other settlement types missing unless the documentation gives a defensible urban or rural mapping.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen migrated_from_urban = .
replace migrated_from_urban = . if migrated_binary != 1
label values migrated_from_urban lblmigrated_from_urban
label var migrated_from_urban "Migrated from area"
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Migration follow-up information applies only to migrants.
- Populated values must come from previous-residence information, not current `urban`.
- When the source asks both current and previous urban or rural status, compare the harmonized value with the previous-residence field.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The source settlement categories do not support a binary urban or rural mapping.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Copying the current `urban` value into `migrated_from_urban`.
- Using birthplace or workplace settlement type instead of previous usual residence.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added previous-residence evidence and urban-source checks | GLADA knowledge audit |
