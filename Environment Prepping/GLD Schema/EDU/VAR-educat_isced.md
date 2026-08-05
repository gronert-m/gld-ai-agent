---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-educat_isced
canonical_label: "International Standard Classification of Education (ISCED A)"
variable_name: educat_isced
module_id: MOD-EDU
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_continuous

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
  - variable_id: VAR-ed_mod_age
    condition: "Apply the education-module age universe before constructing this variable."
  - variable_id: VAR-isced_version
    condition: "Populated ISCED codes require a declared ISCED version and must use three digits."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "international"
    - "standard"
    - "classification"
    - "education"
    - "isced"
  typical_section_names:
    - "Education"
---

## Definition

`educat_isced` is the GLD variable for international standard classification of education (isced a).

Codes are for example: 2 Lower secondary education 24 Lower secondary general 242 Sufficient partial level completion, without direct access to upper secondary education Should be coded as 200, 240, and 242 respectively.

## Conceptual intent

This variable standardizes international standard classification of education (isced a) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map the corresponding source-survey information to the GLD definition. Preserve the documented universe and do not infer values from unrelated variables.

Template implementation:

```stata
gen educat_isced = .
label var educat_isced "ISCED standardised level of education"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Apply the education-module age universe before constructing this variable.
- Populated ISCED codes require a declared ISCED version and must use three digits.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- Populated ISCED codes require a declared ISCED version and must use three digits. Escalate when the discrepancy cannot be explained by documented survey design.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
