---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-underemployment_year
canonical_label: "Underemployment (12-mon ref period)"
variable_name: underemployment_year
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
    condition: "Construct underemployment_year after lstatus_year and populate it only when lstatus_year = 1."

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

`underemployment_year` is the GLD variable for underemployment
(12-mon ref period).

A binary indicator taking value only if the person is in the labour force and working (missing if not or unemployed). Codes 1 if person would take on more jobs or more hours at their job if possible/available, 0 otherwise.

## Conceptual intent

This variable standardizes underemployment
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `underemployment_year` only when the questionnaire asks an explicit annual underemployment question. The question must refer to the annual job or annual labour-status concept. Do not carry the seven-day `underemployment` value into this variable, and do not infer it from annual hours alone.

Construct the variable after `lstatus_year`. Populate it only for people with `lstatus_year = 1`. Use annual source evidence that the person wanted more work, more hours, or another job and would take that work if it were available. When desire and availability are separate annual questions, code 1 only when both parts are supported. Code 0 only for annual workers who were asked the applicable annual question and did not meet the condition.

Do not use `underemployment_year` to assign or revise `lstatus_year`. Its universe depends on the completed annual status decision.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte underemployment_year = .
replace underemployment_year = . if age < minlaborage & !missing(age)
replace underemployment_year = . if lstatus_year != 1
label var underemployment_year "Underemployment status"
la de lblunderemployment_year 0 "No" 1 "Yes"
label values underemployment_year lblunderemployment_year
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Apply the labour-module age universe before constructing this variable.
- Every populated value must have `lstatus_year = 1`.
- Every populated value must come from an explicit annual underemployment question.
- Code 0 only when the person was in the annual question universe and the source response supports 0.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire has no explicit annual underemployment question.
- Annual desire and availability evidence cannot be combined without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Carrying the seven-day `underemployment` value into the annual variable.
- Inferring annual underemployment from annual hours or current underemployment alone.
- Using `underemployment_year` to construct `lstatus_year`.
- Filling observations outside the applicable questionnaire universe.
- Mixing seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added explicit annual evidence, employed-universe, and non-circular construction rules | GLADA knowledge audit |
