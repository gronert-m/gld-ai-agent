---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-industry_orig_2_year
canonical_label: "Original industry code, secondary job (12-mon ref period)"
variable_name: industry_orig_2_year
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
derives_to: []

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
    - "secondary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`industry_orig_2_year` is the GLD variable for original industry code,
secondary job
(12-mon ref period).

## Conceptual intent

This variable standardizes original industry code,
secondary job
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map the corresponding source-survey information to the GLD definition. Preserve the documented universe and do not infer values from unrelated variables.

Template implementation:

```stata
gen industry_orig_2_year = ""
label var industry_orig_2_year "Original survey industry code, secondary job 12 month recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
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
