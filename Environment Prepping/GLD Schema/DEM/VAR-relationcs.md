---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.3
# ================================================================

# --- Identity ---
variable_id: VAR-relationcs
canonical_label: "Relationship to head of household country/region specific"
variable_name: relationcs
module_id: MOD-DEM
gld_version: "1.0"
schema_version: "0.3"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered
storage_kind: numeric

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

Copy the chosen raw relationship-to-head variable literally into `relationcs`. Preserve every substantive source code and its original value label without renumbering, collapsing, recoding, or relabeling the categories. Only the documented treatment of placeholder, unknown, refused, and other nonresponse codes may differ from the raw source.

Construct `relationharm` separately from the copied `relationcs` categories. Do not put the six harmonized relationship codes into `relationcs`, and do not assume a universal direct numeric recode from the country-specific codes.

Template implementation:

```stata
gen relationcs = .
label var relationcs "Relationship to the head of household - Country original"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Every substantive `relationcs` code and value label must match the chosen raw relationship variable.
- Category frequencies must match the raw source after accounting only for documented placeholder and nonresponse treatment.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Discarding the source value labels needed to construct `relationharm`.
- Renumbering or collapsing the country-specific categories in `relationcs`.
- Storing the six harmonized `relationharm` codes in `relationcs`.
- Assuming that country-specific numeric codes have the same meaning across surveys.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Clarified categorical source role for relationharm | GLD Team |
| 2026-09-24 | 0.2     | Added literal-copy and source-label preservation rules | GLADA knowledge audit |
| 2026-09-24 | 0.3     | Declared numeric storage for the binding variable contract | GLD Team decision |
