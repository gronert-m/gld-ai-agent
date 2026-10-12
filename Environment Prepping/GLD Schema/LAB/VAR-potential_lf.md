---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-potential_lf
canonical_label: "Potential labour force (7-day ref period)"
variable_name: potential_lf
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
  - variable_id: VAR-lstatus
    condition: "Construct potential_lf after lstatus and populate it only when lstatus = 3."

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

`potential_lf` is the GLD variable for potential labour force
(7-day ref period).

A binary indicator taking a value only if the person is not in the labour force (missing if in LF or unemployed). Codes 1 if i) available but not searching or ii) searching but not immediately available to work. Codes 0 otherwise.

## Conceptual intent

This variable standardizes potential labour force
(7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `potential_lf` after `lstatus`. Populate it only for people with `lstatus = 3` and within the labour-module age universe.

Use separate source evidence for job search and current availability. Code 1 when exactly one of these conditions is true: the person searched for work but was not available, or the person was available but did not search. This is an exclusive-or rule. Code 0 only when both components are observed and neither condition is true. Leave the value missing when either component cannot be established.

Use a direct availability question when the questionnaire asks both willingness to work and availability to start. A willingness question does not by itself prove current availability. A documented skip path may establish that a person was unavailable. Record that inference in the harmonization note.

Do not use `potential_lf` to assign or revise `lstatus`. Its universe depends on `lstatus`, so using it as an input to `lstatus` creates a circular derivation.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte potential_lf = .
replace potential_lf = . if age < minlaborage & !missing(age)
replace potential_lf = . if lstatus != 3
label var potential_lf "Potential labour force status"
la de lblpotential_lf 0 "No" 1 "Yes"
label values potential_lf lblpotential_lf
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Apply the labour-module age universe before constructing this variable.
- Every populated value must have `lstatus = 3`.
- Code 1 only when exactly one of job search and availability is true.
- Code 0 only when both job-search and availability components are observed.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire does not identify job search and availability as separate concepts.
- The skip pattern gives conflicting evidence about current availability.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Coding all people who searched or were available as 1 without checking that the other condition is false.
- Treating willingness to work as current availability without support from the questionnaire.
- Using `potential_lf` to construct `lstatus`.
- Filling observations outside the applicable questionnaire universe.
- Mixing seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added the exclusive-or rule, source priority, universe, and non-circular construction | GLADA knowledge audit |
