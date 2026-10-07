---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-ed_mod_age
canonical_label: "Education module minimum age"
variable_name: ed_mod_age
module_id: MOD-EDU
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_integer

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites: []

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "education"
    - "module"
    - "minimum"
  typical_section_names:
    - "Education"
---

## Definition

ed_mod_age is the minimum age at which the questionnaire asks the school attendance question. Do not use the educational attainment question. Use 0 when the question applies to people of all ages.

## Conceptual intent

This variable records the questionnaire universe that controls `school`, `literacy`, `educy`, and the education classifications.

## Construction notes

Read the printed filter ("asked if") of the school attendance question. Store its minimum age as one survey-level value. Look once: use the shortlist of the find and at most one search. When the questionnaire states no minimum age, the proposal is unresolved with the reason "the questionnaire states no minimum age", and it names the column of the attendance question. Code then sets ed_mod_age on every row to the youngest approved age with an answer in that column (the data minimum). The card says "from the data", and the person approves it. The proposal never holds that value. When a document states the minimum age, that age wins, and the card shows the data minimum as a cross-check.

Template implementation:

```stata
gen byte ed_mod_age = .
label var ed_mod_age "Education module application age"
```

Replace the missing initialization with the documented nonnegative integer in
the survey-specific program. When no document states the minimum age, use the
data minimum.

## Consistency checks

- The value must be a nonnegative integer and must be constant within the survey.
- Education variables must be missing when `age < ed_mod_age` and age is known.
- The youngest age with education responses should agree with the questionnaire routing, subject to item nonresponse.

## Escalation triggers

- No column of the school attendance question has an answer, so code cannot take the data minimum.
- Observed education responses appear below the documented threshold.

## Common mistakes

- Writing the youngest observed age into the proposal. Code sets the data minimum, and only when no document states the minimum age.
- Using the school-entry age or labor-module age as the education-module age.
- Applying the threshold to some education variables but not others.
- Using the educational attainment question.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added questionnaire-universe construction and age checks | GLADA knowledge audit |
| 2026-10-01 | 0.3 | The minimum age of the school attendance question; with no attendance question, of the attainment question | Owner (Angelo), B4b |
| 2026-10-04 | 0.4 | The school attendance question only; look once; the data minimum on the card | Owner (Angelo), routes build |
| 2026-10-07 | 0.5 | The data minimum is the value when no document states the minimum age | Owner (Angelo), later list |
