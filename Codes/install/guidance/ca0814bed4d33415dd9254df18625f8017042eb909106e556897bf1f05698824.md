---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-hsize
canonical_label: "Household size"
variable_name: hsize
module_id: MOD-DEM
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: derived_preferred
data_type: numeric_continuous

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-hhid
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-hhid
    condition: "Household size must equal the number of person records in each household."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "household"
    - "size"
  typical_section_names:
    - "Demography"
---

## Definition

`hsize` is the GLD variable for household size.

## Conceptual intent

This variable standardizes household size for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct this variable from the preferred GLD source variable(s) listed in `derived_from` whenever those sources can be harmonized reliably.

Template implementation:

```stata
gen hsize = .
label var hsize "Household size"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Household size must equal the number of person records in each household.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- Household size must equal the number of person records in each household. Escalate when the discrepancy cannot be explained by documented survey design.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
