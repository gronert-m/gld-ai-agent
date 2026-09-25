---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-wage_total_2_year
canonical_label: "Annualized total wage, secondary job (12-mon ref period)"
variable_name: wage_total_2_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_continuous

# --- Allowed output values ---
value_codes: null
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
    condition: "Populate this job variable only in the employed universe defined by lstatus_year = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "annualized"
    - "total"
    - "wage"
    - "secondary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`wage_total_2_year` is the GLD variable for annualized total wage,
secondary job
(12-mon ref period).

## Conceptual intent

This variable standardizes annualized total wage,
secondary job
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `wage_total_2_year` for the secondary job in the 12-month reference family. Prefer a direct gross total wage when the source definition matches this target. If no matching total exists, start with `wage_no_compen_2_year` and add only non-overlapping compensation components that belong to the same job.

Use gross pay before net pay when both are available. Do not add gross and net values together. Put all components in the same currency and monetary scale. Use `unitwage_2_year` or the component-specific source period to annualize each amount with a documented factor before addition. Do not treat a missing component as zero unless questionnaire routing shows that the component was not received.

Keep business profit and self-employment income out of this wage total unless the target definition and source concept explicitly permit them. Apply the final universe with OR logic: blank the total when `lstatus_year != 1` or when another approved eligibility condition fails. Do not source a 12-month total from the other reference family.

Do not copy or inherit the matching seven-day value.

Template implementation:

```stata
gen wage_total_2_year = .
label var wage_total_2_year "Annualized total wage secondary job 12 month recall"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- All included components must use the same currency, scale, annual basis, job, and reference family.
- No gross amount may be added to a net version of the same wage, and no aggregate may be added to its own components.
- The annualization factor for `wage_no_compen_2_year` must agree with `unitwage_2_year` or with the documented fixed source period.
- Investigate cases where `wage_total_2_year` is below the comparable annualized `wage_no_compen_2_year` amount.
- Populate `wage_total_2_year` only in the 12-month employed universe defined by `lstatus_year = 1` and the questionnaire's secondary-job routing.

## Escalation triggers

- Gross and net concepts cannot be distinguished.
- A component's currency, scale, reference unit, or overlap with another component is not clear.
- Annualization requires an unsupported number of paid periods or months worked.
- The source does not identify the secondary job or the 12-month reference family.
- The only available amount is business or self-employment income and its fit with the wage definition is not documented.

## Common mistakes

- Using net pay when a matching gross amount is available.
- Adding gross and net pay, or adding a reported total to its components.
- Annualizing every component with one factor even when the source periods differ.
- Treating a routed or unanswered component as zero without evidence.
- Adding business profit or self-employment income to a wage total without support from the target definition.
- Filling a secondary-job or 12-month total from another job or reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
