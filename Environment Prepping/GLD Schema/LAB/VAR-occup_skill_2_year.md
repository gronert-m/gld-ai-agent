---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-occup_skill_2_year
canonical_label: "Skill level based on ISCO standard"
variable_name: occup_skill_2_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: derived_preferred
data_type: categorical_ordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Low skill"
  - value: 2
    label: "Medium skill"
  - value: 3
    label: "High skill"
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-occup_2_year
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
    - "skill"
    - "level"
    - "based"
    - "isco"
    - "standard"
  typical_section_names:
    - "Labour"
---

## Definition

`occup_skill_2_year` is the GLD variable for skill level based on isco standard.

https://ilostat.ilo.org/resources/concepts-and-definitions/classification-occupation/

## Conceptual intent

This variable standardizes skill level based on isco standard for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

`occup_skill_2_year` is a closed template derivation. Construct it only from `occup_2_year` after the occupation hierarchy is complete. Map `occup_2_year` codes 1 through 3 to code 3, High skill; codes 4 through 8 to code 2, Medium skill; and code 9 to code 1, Low skill.

Leave `occup_skill_2_year` missing when `occup_2_year` is 10, Armed forces; 99, Other or unspecified; missing; or outside the supported codes. Do not derive skill level directly from `occup_orig_2_year`, `occup_isco_2_year`, or a raw source variable.

Template implementation:

```stata
gen occup_skill_2_year = .
replace occup_skill_2_year = 3 if inrange(occup_2_year, 1, 3)
replace occup_skill_2_year = 2 if inrange(occup_2_year, 4, 8)
replace occup_skill_2_year = 1 if occup_2_year == 9
la de lblskilly2 1 "Low skill" 2 "Medium skill" 3 "High skill"
label values occup_skill_2_year lblskilly2
label var occup_skill_2_year "Skill based on ISCO standard secondary job 12 month recall"
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3.
- `occup_skill_2_year` must equal 3 for `occup_2_year` codes 1 through 3, 2 for codes 4 through 8, and 1 for code 9.
- `occup_skill_2_year` must be missing when `occup_2_year` is 10, 99, missing, or unsupported.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- A populated `occup_skill_2_year` value does not agree with its `occup_2_year` parent.
- `occup_skill_2_year` is populated for `occup_2_year` code 10, code 99, a missing value, or an unsupported value.

## Common mistakes

- Deriving `occup_skill_2_year` directly from a raw or detailed occupation variable.
- Assigning a skill level to armed forces or other or unspecified occupations.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added categorical codes and restricted construction to the closed occup derivation | GLADA knowledge audit |
