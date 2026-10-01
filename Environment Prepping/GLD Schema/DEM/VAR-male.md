---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-male
canonical_label: "Sex of household member"
variable_name: male
module_id: MOD-DEM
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
  - value: 1
    label: "Male"
  - value: 0
    label: "Female"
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
    - "sex"
    - "gender"
    - "male"
    - "female"
  typical_section_names:
    - "Household roster"
    - "Household composition"
    - "Demographics"
    - "Individual characteristics"
---

## Definition

`male` is a binary individual-level variable recording sex as reported in the
source survey. It takes the value 1 for male and 0 for female.

## Conceptual intent

`male` provides a common sex indicator for disaggregation throughout the GLD.
It maps the source survey's sex variable without inference from names,
relationships, occupations, or other individual characteristics.

## Construction notes

Map the source survey's male category to 1 and female category to 0. Exclude
nonresponse, unknown, refused, not-applicable, and placeholder codes from the
two valid values. Do not infer or impute `male` from another variable.

If the source contains categories that cannot be represented by the GLD binary
classification, leave those observations missing and document their raw codes,
labels, and frequencies in the harmonization program.

```stata
gen male = .
replace male = 1 if <source sex variable identifies male>
replace male = 0 if <source sex variable identifies female>
label define lblmale 1 "Male" 0 "Female"
label values male lblmale
```

## Consistency checks

- Every populated value must be either 0 or 1.
- Placeholder and nonresponse codes must not survive as valid values.
- The variable must not be constructed from household relationship or another proxy.

## Escalation triggers

- The questionnaire does not establish which raw codes represent male and female.
- A populated source category cannot be represented by the binary GLD codes.
- Source files use contradictory sex classifications that cannot be reconciled from the survey documentation.
- The sex distribution is extreme or contains only one sex in a survey or file whose documented universe should cover the general population. For scoped samples, compare the distribution with the documented sample universe before escalating.

## Common mistakes

- Retaining codes such as 9, 98, or 99 as valid values.
- Reversing the 1/0 mapping.
- Inferring sex from a name, household relationship, or another proxy.
- Assigning an unrepresented source category to male or female without a documented basis.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Confirmed the binary mapping and normalized the schema structure | GLADA knowledge audit |
