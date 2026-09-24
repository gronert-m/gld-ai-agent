---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-wmonths
canonical_label: "Months worked in the last 12 months, primary job (7-day ref period)"
variable_name: wmonths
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
allowed_range:
  min: 0
  max: 12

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
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "months"
    - "worked"
    - "last"
    - "months"
    - "primary"
  typical_section_names:
    - "Labour"
---

## Definition

`wmonths` is the GLD variable for months worked in the last 12 months, primary job (7-day ref period).

The variable follows the primary job identified in the seven-day module. It does not describe months worked across all jobs.

## Conceptual intent

This variable standardizes months worked in the last 12 months, primary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Record the number of months worked during the preceding 12 months in the primary job identified for the seven-day reference family. Count only time in that job. Do not combine months from earlier or different jobs.

Use a direct month count when available. Convert weeks, days, or dated spells only with a documented survey-specific rule. Retain valid fractional months and do not round them without a documented reason. Values may range from 0 through 12.

For a 12-month job page, use the job selected by the annual module. Do not copy the seven-day job's duration, even when the respondent also appears in the current employed universe.

Do not copy or inherit the matching 12-month value.

Template implementation:

```stata
gen wmonths = .
replace wmonths = . if lstatus != 1
label var wmonths "Months of work in past 12 months primary job 7 day recall"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- Populated values must fall between 0 and 12, inclusive. Fractional months are valid.
- Any conversion from weeks, days, or dates must use the documented rule and preserve the 12-month window.
- Populate `wmonths` only in the seven-day employed universe defined by `lstatus = 1` and the questionnaire's primary-job routing.
- For the primary job, compare coverage with the applicable job-holder routing.

## Escalation triggers

- The source reports tenure rather than months worked within the preceding 12 months.
- Weeks, days, or dated spells cannot be converted without an unsupported calendar rule.
- The source combines time from several jobs.
- The source does not identify the primary job or the seven-day reference family.

## Common mistakes

- Using total job tenure without limiting it to the preceding 12 months.
- Combining time worked in different jobs.
- Rounding valid fractional months to whole months.
- Converting weeks or days with an undocumented factor.
- Filling a primary-job or seven-day value from another job or reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
