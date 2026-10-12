---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-occup_orig_2_year
canonical_label: "Original occupational classification, secondary job (12-mon ref period)"
variable_name: occup_orig_2_year
module_id: MOD-LAB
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

Inspect the most detailed annual secondary-job occupation variable before any broad, major-group, or derived variable. Produce a digit census after excluding missing and nonresponse codes. Record the source storage type, declared width, observed string lengths, distinct codes, labels, and case counts. If a numeric source has lost leading zeros, restore only the width supported by the codebook or questionnaire before storing the original code as a string.

Use broad occupation variables and the other job or reference-period code shapes only as checks. Do not assume that this variable uses the same classification or formatting as the main job or seven-day variables. Document whether the systems match.

Use `occup_orig_2_year` to assess the construction hierarchy: first determine whether it supports a defensible mapping to at least two-digit ISCO and therefore to `occup_isco_2_year`; when it does not, determine whether it can instead be mapped defensibly to the ten GLD categories in `occup_2_year`. Do not force an ISCO mapping from a classification that lacks sufficient detail.

Template implementation:

```stata
gen occup_orig_2_year = ""
label var occup_orig_2_year "Original occupation record secondary job 12 month recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- The digit census must cover the full observed nonmissing code set in the annual secondary-job universe.
- The classification system and code format must be checked separately from the main-job and seven-day variables.
- The original codes and labels must be sufficient to document the mapping route used for `occup_isco_2_year` or `occup_2_year`.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The declared code width and the observed numeric storage imply different leading-zero or trailing-zero treatments.
- The annual secondary-job system or format cannot be distinguished from the other job variables.
- The original classification lacks sufficient detail for both a two-digit ISCO mapping and a defensible mapping to the ten GLD occupational categories.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Selecting a broad or derived occupation variable before inspecting the most detailed annual secondary-job source.
- Assuming that another job or reference period supplies the same format without checking the source.
- Replacing original occupation codes with harmonized codes in `occup_orig_2_year`.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added detailed-source, digit-census, and job-period comparison rules | GLADA knowledge audit |
