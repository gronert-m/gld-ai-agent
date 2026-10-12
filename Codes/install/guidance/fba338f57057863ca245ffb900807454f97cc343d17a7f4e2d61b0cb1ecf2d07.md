---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-nlfreason
canonical_label: "Reason not in the labor force (7-day ref period)"
variable_name: nlfreason
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Student"
  - value: 2
    label: "Housekeeper"
  - value: 3
    label: "Retired"
  - value: 4
    label: "Disabled"
  - value: 5
    label: "Other"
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
    condition: "Construct nlfreason after lstatus and populate it only when lstatus = 3."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "reason"
    - "labor"
    - "force"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`nlfreason` is the GLD variable for reason not in the labor force 
(7-day ref period).

## Conceptual intent

This variable standardizes reason not in the labor force 
(7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `nlfreason` after the employment and unemployment decisions are complete. Populate it only for people with `lstatus = 3`.

Code the reason why the person was not available to work first. This question usually identifies the binding reason for being outside the labour force. Code the reason why the person did not look for work only for a person who gave no reason for no availability, could start work, and did not look for work. The owner set this rule on 2026-09-30: "start with why not available to work, if those people who are available to work are not looking for work, then we go and see what their reason was". Put the routes of the availability reason first. Each route of the search reason tests that the availability reason is blank, that the person could start work, and that the person did not look for work. If the survey does not ask whether the person could start work or whether the person looked for work, the route cannot test that part. Document this limitation. If the questionnaire asks only one of the two reasons, use it inside this rule and document the limitation. Do not combine answers from separate branches to create a reason that the questionnaire did not report.

If one reason question gives more than one reason for the same person, follow the questionnaire's own category order or routing unless the documentation gives another priority. State the priority in the harmonization note. Partial coverage is valid when the skip pattern asks a reason on only one branch of the outside-labour-force population.

Do not use `nlfreason` to assign `lstatus = 3`. The reason variable depends on the completed `lstatus` decision, so using it as the status source creates a circular derivation.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte nlfreason = .
replace nlfreason = . if lstatus != 3
label var nlfreason "Reason not in the labor force"
la de lblnlfreason 1 "Student" 2 "Housekeeper" 3 "Retired" 4 "Disabled" 5 "Other"
label values nlfreason lblnlfreason
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
- Apply the labour-module age universe before constructing this variable.
- Every populated value must have `lstatus = 3`.
- The source reason and any priority among multiple reasons must be documented.
- Missing values that follow a documented questionnaire branch are not coding errors.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Several reasons of one reason question apply and neither the questionnaire nor its routing supports a priority.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Coding a reason for not searching when the person gave a reason for not being available.
- Coding a reason for not searching for a person who could not start work or who looked for work.
- Creating a synthetic reason from separate questionnaire branches.
- Using `nlfreason` to assign or revise `lstatus`.
- Filling observations outside the applicable questionnaire universe.
- Mixing seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added source priority, reason ordering, universe, and non-circular construction | GLADA knowledge audit |
| 2026-10-04 | 0.3     | The reason for no availability comes first; the reason for no job search applies only to a person who could start work and did not look for work | Owner decision of 2026-09-30 |
