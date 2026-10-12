---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-industry_orig_year
canonical_label: "Original industry code, primary job (12-mon ref period)"
variable_name: industry_orig_year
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
  - VAR-industrycat_isic_year
  - VAR-industrycat10_year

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
    - "industry"
    - "code"
    - "primary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`industry_orig_year` is the GLD variable for original industry code,
primary job
(12-mon ref period).

## Conceptual intent

This variable standardizes original industry code,
primary job
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve the original annual primary-job industry classification without recoding it into a GLD or ISIC category. Record the source classification, coding scheme, and labels in the harmonization documentation.

Inspect the most detailed annual industry variable before any broad or derived variable. Produce a digit census after excluding missing and nonresponse codes. Record the source storage type, declared width, observed string lengths, distinct codes, labels, and case counts. If a numeric source has lost leading zeros, restore only the width supported by the codebook or questionnaire before storing the original code as a string.

Use broad annual industry variables and seven-day code shape only as checks. Do not assume that annual and seven-day variables use the same classification or formatting. Document whether the systems match.

Template implementation:

```stata
gen industry_orig_year = ""
label var industry_orig_year "Original industry record main job 12 month recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- The digit census must cover the full observed nonmissing code set in the annual primary-job universe.
- The classification system and code format must be checked separately from the seven-day variables.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The declared code width and the observed numeric storage imply different leading-zero treatments.
- The annual system or format cannot be distinguished from the seven-day system.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Selecting a broad or derived industry variable before inspecting the most detailed annual source.
- Assuming that seven-day formatting also applies to the annual variable without checking the source.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added detailed-source, digit-census, and annual-source comparison rules | GLADA knowledge audit |
