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

A binary indicator taking value only if the person is in the labour force and working (missing if not or unemployed). Codes 1 if person would take on more jobs or more hours at their job if possible/available, 0 otherwise.

## Conceptual intent

This variable standardizes underemployment
(7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `underemployment` after `lstatus`. Populate it only for people with `lstatus = 1` and within the labour-module age universe.

Use a source question that asks an employed person whether the person wants more work, more hours, or another job and would take that work if it were available. When desire and availability are separate questions, code 1 only when the questionnaire evidence supports both parts. Code 0 only for employed people who were asked the applicable question and did not meet the condition. Leave the value missing when the source asks only about actual hours, job search, or another related concept without establishing underemployment.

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
- The source asks about desire for more work but does not establish availability where availability is a separate required condition.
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
