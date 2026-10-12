---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-occup_orig
canonical_label: "Original occupational classification, primary job (7-day ref period)"
variable_name: occup_orig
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
  - VAR-occup_isco
  - VAR-occup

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
    - "occupational"
    - "classification"
    - "primary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`occup_orig` is the GLD variable for original occupational classification,
primary job (7-day ref period).

## Conceptual intent

This variable standardizes original occupational classification,
primary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve the original source occupation classification without recoding it into a GLD category. Record the source classification, coding scheme, and labels in the harmonization documentation.

Inspect the most detailed source occupation variable before any broad, major-group, or derived occupation variable. Produce a digit census after excluding missing and nonresponse codes. Record the source storage type, declared width, observed string lengths, distinct codes, labels, and case counts. If a numeric source has lost leading zeros, restore only the width supported by the codebook or questionnaire before storing the original code as a string.

Use broad occupation variables only to check the detailed source. Do not replace the detailed source because a broad variable is cleaner or easier to map. If the broad and detailed sources disagree, compare both with the documentation and record the affected codes and cases.

Use `occup_orig` to assess the construction hierarchy: first determine whether it supports a defensible mapping to at least two-digit ISCO and therefore to `occup_isco`; when it does not, determine whether it can instead be mapped defensibly to the ten GLD categories in `occup`. Do not force an ISCO mapping from a classification that lacks sufficient detail.

Template implementation:

```stata
gen occup_orig = ""
label var occup_orig "Original occupation record primary job 7 day recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- The digit census must cover the full observed nonmissing code set in the primary-job, seven-day universe.
- The original codes and labels must be sufficient to document the mapping route used for `occup_isco` or `occup`.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The declared code width and the observed numeric storage imply different leading-zero or trailing-zero treatments.
- Detailed and broad occupation sources disagree and the documentation does not resolve the source choice.
- The original classification lacks sufficient detail for both a two-digit ISCO mapping and a defensible mapping to the ten GLD occupational categories.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Selecting a broad or derived occupation variable before inspecting the most detailed source variable.
- Padding source codes to an assumed ISCO depth without evidence about the original code width and granularity.
- Replacing original occupation codes with harmonized codes in `occup_orig`.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added detailed-source, digit-census, and source-triangulation rules | GLADA knowledge audit |
