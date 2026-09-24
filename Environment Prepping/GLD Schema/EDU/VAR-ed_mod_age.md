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

`ed_mod_age` records the minimum age at which the survey asks the education module. Use 0 when the module applies to people of all ages.

## Conceptual intent

This variable records the questionnaire universe that controls `school`, `literacy`, `educy`, and the education classifications.

## Construction notes

Use the age condition in the questionnaire routing. Store it as one survey-level value. Do not infer the rule from the youngest observed person with education data alone.

If separate education questions use different age universes, document each route. Use one value only when it describes the common education-module threshold. Keep narrower question-specific restrictions in the construction notes for the affected variables.

Template implementation:

```stata
gen byte ed_mod_age = .
label var ed_mod_age "Education module application age"
```

Replace the missing initialization with the documented nonnegative integer in
the survey-specific program.

## Consistency checks

- The value must be a nonnegative integer and must be constant within the survey.
- Education variables must be missing when `age < ed_mod_age` and age is known.
- The youngest age with education responses should agree with the questionnaire routing, subject to item nonresponse.

## Escalation triggers

- The questionnaire does not state an education-module age universe.
- Education questions use different thresholds that one value cannot represent.
- Observed education responses appear below the documented threshold.

## Common mistakes

- Using the minimum observed age as the rule without checking questionnaire routing.
- Using the school-entry age or labor-module age as the education-module age.
- Applying the threshold to some education variables but not others.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added questionnaire-universe construction and age checks | GLADA knowledge audit |
