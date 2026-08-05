---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_reason
canonical_label: "Reason for migrating"
variable_name: migrated_reason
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
    label: "For family reasons"
  - value: 2
    label: "For educational reasons"
  - value: 3
    label: "For work"
  - value: 4
    label: "Forced (political reasons, natural disaster, …)"
  - value: 5
    label: "For other reasons"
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
    - "reason"
    - "migrating"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_reason` is the GLD variable for reason for migrating.

## Conceptual intent

This variable standardizes reason for migrating for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map the corresponding source-survey information to the GLD definition. Preserve the documented universe and do not infer values from unrelated variables.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen migrated_reason = .
replace migrated_reason = . if migrated_binary != 1
label values migrated_reason lblmigrated_reason
label var migrated_reason "Reason for migrating"
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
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
