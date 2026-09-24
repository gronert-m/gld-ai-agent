---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-school
canonical_label: "Currently in school"
variable_name: school
module_id: MOD-EDU
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: binary

# --- Allowed output values ---
value_codes:
  - value: 0
    label: "No"
  - value: 1
    label: "Yes"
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

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "currently"
    - "school"
  typical_section_names:
    - "Education"
---

## Definition

`school` indicates whether the person currently attends school or another formal education program covered by the source question.

## Conceptual intent

This variable records current attendance. It is separate from highest attainment, past attendance, enrollment without attendance, and vocational training.

## Construction notes

Use a current-attendance question and its documented reference period. Code 1 for an explicit attending response and 0 for an explicit eligible response that the person is not attending. Keep unknown, unasked, and out-of-universe cases missing.

Do not derive `school` from an attainment level or from a question that asks only whether the person ever attended school. When enrollment and attendance are separate concepts in the survey, use the source that matches current attendance and document the choice.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte school = .
label var school "Attending school"
la de lblschool 0 "No" 1 "Yes"
label values school  lblschool
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Apply the education-module age universe before constructing this variable.
- Code 0 requires an explicit nonattendance response in the applicable universe.
- Current attendance should agree with the source routing to current-grade questions when those questions exist.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The source identifies enrollment or past attendance but does not identify current attendance.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Inferring current attendance from highest attainment or age.
- Coding 0 for people who were not asked the attendance question.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Distinguished current attendance from attainment and past attendance | GLADA knowledge audit |
