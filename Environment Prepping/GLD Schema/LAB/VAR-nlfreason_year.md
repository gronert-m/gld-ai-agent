---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-nlfreason_year
canonical_label: "Reason not in the labor force (12-mon ref period)"
variable_name: nlfreason_year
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
  - variable_id: VAR-lstatus_year
    condition: "Construct nlfreason_year after lstatus_year and populate it only when lstatus_year = 3."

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

`nlfreason_year` is the GLD variable for reason not in the labor force
(12-mon ref period).

## Conceptual intent

This variable standardizes reason not in the labor force
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `nlfreason_year` only when the questionnaire asks an explicit annual reason that belongs to the annual labour-status branch. Do not copy the seven-day `nlfreason` value into this variable.

Construct the variable after `lstatus_year`. Populate it only for people with `lstatus_year = 3`. Prefer the annual question that asks why the person was not available to work. If the annual module asks only why the person did not look for work, use that question and document the limitation. Do not combine answers from different reference periods or separate branches to create a reason.

If more than one annual source reason applies, follow the questionnaire's own category order or routing unless the documentation gives another priority. State the priority in the harmonization note. Partial coverage is valid when the annual skip pattern asks a reason on only one branch.

Do not use `nlfreason_year` to assign `lstatus_year = 3`. Its universe depends on the completed annual status decision.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte nlfreason_year = .
replace nlfreason_year = . if lstatus_year != 3
label var nlfreason_year "Reason not in the labor force"
la de lblnlfreason_year 1 "Student" 2 "Housekeeper" 3 "Retired" 4 "Disabled" 5 "Other"
label values nlfreason_year lblnlfreason_year
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
- Apply the labour-module age universe before constructing this variable.
- Every populated value must have `lstatus_year = 3`.
- Every populated value must come from an explicit annual reason question.
- The source reason and any priority among multiple reasons must be documented.
- Missing values that follow a documented annual questionnaire branch are not coding errors.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire has no reason question for the annual outside-labour-force population.
- Annual availability-reason and search-reason variables give conflicting categories for the same person.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Carrying the seven-day `nlfreason` value into the annual variable.
- Creating a synthetic annual reason from different reference periods or questionnaire branches.
- Using `nlfreason_year` to assign or revise `lstatus_year`.
- Filling observations outside the applicable questionnaire universe.
- Mixing seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added annual-source, source-priority, universe, and non-circular construction rules | GLADA knowledge audit |
