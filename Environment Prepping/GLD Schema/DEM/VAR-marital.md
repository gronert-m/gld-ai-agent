---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-marital
canonical_label: "Marital status"
variable_name: marital
module_id: MOD-DEM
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
    label: "married"
  - value: 2
    label: "never married"
  - value: 3
    label: "living together"
  - value: 4
    label: "divorced/separated"
  - value: 5
    label: "widowed"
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
    - "marital"
    - "status"
  typical_section_names:
    - "Demography"
---

## Definition

`marital` is the GLD variable for marital status.

## Conceptual intent

This variable standardizes marital status for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map categories by their documented marital or union meaning: married to 1, never married to 2, living together or consensual union to 3, divorced or separated to 4, and widowed to 5. Read the questionnaire wording and value labels; do not assume that the raw numeric order matches the GLD order.

When the survey distinguishes legal marriage from consensual union, preserve that distinction between codes 1 and 3. When a source category combines two GLD categories, do not split it from household relationship or another proxy. Use a single mapping only when the documentation supports that interpretation, and record the combined alternative for review. Keep nonresponse, unknown, refused, and not-applicable categories missing.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte marital = .
label var marital "Marital status"
la de lblmarital 1 "Married" 2 "Never Married" 3 "Living together" 4 "Divorced/Separated" 5 "Widowed"
label values marital lblmarital
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
- Every raw category used in the mapping must have a documented label or questionnaire meaning.
- Divorced and separated categories must map to the shared code 4.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- A source category combines legal marriage and consensual union, or another pair of GLD categories, and the available documentation does not support one mapping.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Assuming the source code order matches the GLD code order.
- Inferring marital status from relationship to household head or household composition.
- Treating consensual union as legal marriage when the source distinguishes them.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added category mapping and combined-union safeguards | GLADA knowledge audit |
