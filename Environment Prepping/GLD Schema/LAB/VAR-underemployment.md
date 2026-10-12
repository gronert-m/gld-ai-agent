---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-underemployment
canonical_label: "Underemployment (7-day ref period)"
variable_name: underemployment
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
    condition: "Construct underemployment after lstatus and populate it only when lstatus = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "underemployment"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`underemployment` is the GLD variable for underemployment
(7-day ref period).

A binary indicator that has a value only if the person is employed (`lstatus = 1`). It is missing for the unemployed and for people outside the labour force. Codes 1 if the employed person wants to work more: more hours, more work, or another job. Codes 0 if the employed person was asked and does not want to work more. The wish alone is enough, and availability is not required. The owner set this rule on 2026-10-04 (see the construction notes).

## Conceptual intent

This variable standardizes underemployment
(7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `underemployment` after `lstatus`. Populate it only for people with `lstatus = 1` and within the labour-module age universe.

Use a source question that asks an employed person whether the person wants to work more: more hours, more work, or another job. The owner set this rule on 2026-10-04: "Underemployment should basically be a question among the employed, who still want to work more work." The wish alone is enough. Availability is not required, also when the survey asks it in a separate question. Code 1 when the employed person wants to work more. Code 0 only for employed people who were asked the applicable question and do not want to work more. Leave the value missing for an employed person with a blank answer. Also leave it missing when the source asks only about actual hours, job search, or another related concept and does not ask whether the person wants to work more.

Do not use `underemployment` to assign or revise `lstatus`. Its employed universe depends on the completed `lstatus` decision.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte underemployment = .
replace underemployment = . if age < minlaborage & !missing(age)
replace underemployment = . if lstatus != 1
label var underemployment "Underemployment status"
la de lblunderemployment 0 "No" 1 "Yes"
label values underemployment lblunderemployment
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Apply the labour-module age universe before constructing this variable.
- Every populated value must have `lstatus = 1`.
- Code 0 only when the person was in the question universe and the source response supports 0.
- Actual hours alone do not establish underemployment.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire routing conflicts with the apparent underemployment question universe.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Inferring underemployment from low actual hours without a qualifying source question.
- Coding 0 for employed people who were not asked the underemployment question.
- Using `underemployment` to construct `lstatus`.
- Filling observations outside the applicable questionnaire universe.
- Mixing seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added source-evidence, employed-universe, and non-circular construction rules | GLADA knowledge audit |
| 2026-10-04 | 0.3     | The wish to work more alone gives code 1; availability is not required | Owner decision |
