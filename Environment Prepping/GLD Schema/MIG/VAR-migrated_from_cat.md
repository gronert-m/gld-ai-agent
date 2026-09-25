---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_from_cat
canonical_label: "Category of migration area"
variable_name: migrated_from_cat
module_id: MOD-MIG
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

Use the person's previous usual residence and compare it with current residence only at the same administrative level. Use code 1 or 2 only when both source fields identify admin3 or admin2, respectively. If the best common level is admin1, use code 3 for the same admin1 area and code 4 for a different admin1 area.

Use code 5 when the source identifies a previous usual residence in another country. Use code 6 when the source establishes an internal move but does not identify a comparable administrative level. Use code 7 only for a confirmed migrant when the source substantively establishes that no origin geography or category is known. Item nonresponse, refusal, an unasked follow-up, and placeholder unknown codes remain missing. Birthplace does not replace previous residence unless the questionnaire defines the migration concept as a lifetime move from birthplace.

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
- Codes 1 through 4 require origin and current geography at the same administrative level.
- Code 5 must agree with available foreign-origin or country information.
- Codes 6 and 7 must not replace a more specific category that the source supports.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- Previous and current residence are available only at different administrative levels.
- The source does not distinguish previous usual residence from birthplace or temporary residence.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Comparing a previous district with a current province, or any other unequal administrative levels.
- Comparing birthplace with current residence when the question asks about the latest move.
- Leaving clear foreign-origin cases in code 6 or 7.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added same-level comparison, foreign-origin, and wholly-unknown rules | GLADA knowledge audit |
