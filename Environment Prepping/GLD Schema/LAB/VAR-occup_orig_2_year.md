---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-occup_orig_2_year
canonical_label: "Original occupational classification, secondary job (12-mon ref period)"
variable_name: occup_orig_2_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.1"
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
derives_to:
  - VAR-occup_isco_2_year
  - VAR-occup_2_year

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus_year
    condition: "Populate this job variable only in the employed universe defined by lstatus_year = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "original"
    - "occupational"
    - "classification"
    - "secondary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`occup_orig_2_year` is the GLD variable for original occupational classification, secondary job (12-mon ref period).

## Conceptual intent

This variable standardizes original occupational classification, secondary job (12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve the original source occupation classification without recoding it into a GLD category. Record the source classification, coding scheme, and labels in the harmonization documentation.

Use `occup_orig_2_year` to assess the construction hierarchy: first determine whether it supports a defensible mapping to at least two-digit ISCO and therefore to `occup_isco_2_year`; when it does not, determine whether it can instead be mapped defensibly to the ten GLD categories in `occup_2_year`. Do not force an ISCO mapping from a classification that lacks sufficient detail.

Template implementation:

```stata
gen occup_orig_2_year = ""
label var occup_orig_2_year "Original occupation record secondary job 12 month recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- The original codes and labels must be sufficient to document the mapping route used for `occup_isco_2_year` or `occup_2_year`.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original classification lacks sufficient detail for both a two-digit ISCO mapping and a defensible mapping to the ten GLD occupational categories.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Replacing original occupation codes with harmonized codes in `occup_orig_2_year`.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
