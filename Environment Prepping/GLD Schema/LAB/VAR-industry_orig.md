---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-industry_orig
canonical_label: "Original industry code, primary job (7-day ref period)"
variable_name: industry_orig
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
  - VAR-industrycat_isic
  - VAR-industrycat10

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "original"
    - "industry"
    - "code"
    - "primary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`industry_orig` is the GLD variable for original industry code, primary
job (7-day ref period).

## Conceptual intent

This variable standardizes original industry code, primary
job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve the original source industry classification without recoding it into a GLD or ISIC category. Record the source classification, coding scheme, and labels in the harmonization documentation.

Use `industry_orig` to assess the construction hierarchy: first determine whether it supports a defensible mapping to at least a two-digit ISIC code or an ISIC section letter and therefore to `industrycat_isic`; when it does not, determine whether it can instead identify all ten GLD categories in `industrycat10`. Do not force an ISIC mapping from a classification that lacks sufficient detail.

Template implementation:

```stata
gen industry_orig = ""
label var industry_orig "Original survey industry code, main job 7 day recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- The original codes and labels must be sufficient to document the mapping route used for `industrycat_isic` or `industrycat10`.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original classification lacks sufficient detail for both the required ISIC mapping and a defensible mapping to all ten GLD industry categories.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Replacing original industry codes with harmonized or ISIC codes in `industry_orig`.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
