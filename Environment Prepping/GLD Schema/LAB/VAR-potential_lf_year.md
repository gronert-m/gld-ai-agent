---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-potential_lf_year
canonical_label: "Potential labour force (12-mon ref period)"
variable_name: potential_lf_year
module_id: MOD-LAB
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
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus_year
    condition: "Construct potential_lf_year after lstatus_year and populate it only when lstatus_year = 3."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "potential"
    - "labour"
    - "force"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`potential_lf_year` is the GLD variable for potential labour force
(12-mon ref period).

A binary indicator taking a value only if the person is not in the labour force (missing if in LF or unemployed). Codes 1 if i) available but not searching or ii) searching but not immediately available to work. Codes 0 otherwise.

## Conceptual intent

This variable standardizes potential labour force
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `potential_lf_year` only when the questionnaire has explicit annual job-search and availability questions that match the annual labour-status concept. Do not copy the seven-day search or availability values into this variable.

Populate `potential_lf_year` only for people with `lstatus_year = 3` and within the labour-module age universe. Code 1 when exactly one of the annual conditions is true: the person searched for work but was not available, or the person was available but did not search. Code 0 only when both annual components are observed and neither condition is true. Leave the value missing when either component cannot be established.

Use a direct annual availability question when the questionnaire also asks willingness to work. A willingness question does not by itself prove availability. A documented annual skip path may establish that a person was unavailable. Record that inference in the harmonization note.

Do not use `potential_lf_year` to assign or revise `lstatus_year`. Its universe depends on `lstatus_year`, so using it as an input creates a circular derivation.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte potential_lf_year = .
replace potential_lf_year = . if age < minlaborage & !missing(age)
replace potential_lf_year = . if lstatus_year != 3
label var potential_lf_year "Potential labour force status"
la de lblpotential_lf_year 0 "No" 1 "Yes"
label values potential_lf_year lblpotential_lf_year
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Apply the labour-module age universe before constructing this variable.
- Every populated value must have `lstatus_year = 3`.
- Code 1 only when exactly one of annual job search and annual availability is true.
- Code 0 only when both annual components are observed.
- Leave the variable missing when the source has no explicit annual search-and-availability concept.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire has no explicit annual job-search and availability questions.
- The annual skip pattern gives conflicting evidence about availability.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Carrying the seven-day `potential_lf` value into the annual variable.
- Coding all people who searched or were available as 1 without checking that the other condition is false.
- Using `potential_lf_year` to construct `lstatus_year`.
- Filling observations outside the applicable questionnaire universe.
- Mixing seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added the annual evidence, exclusive-or, universe, and non-circular construction rules | GLADA knowledge audit |
