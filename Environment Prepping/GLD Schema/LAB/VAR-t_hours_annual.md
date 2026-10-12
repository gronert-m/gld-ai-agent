---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-t_hours_annual
canonical_label: "Total hours worked in all jobs in the previous 12 months"
variable_name: t_hours_annual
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

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "total"
    - "hours"
    - "worked"
    - "jobs"
    - "previous"
  typical_section_names:
    - "Labour"
---

## Definition

`t_hours_annual` is the GLD variable for total hours worked in all jobs
in the previous 12 months.

## Conceptual intent

This variable standardizes total hours worked in all jobs
in the previous 12 months for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Prefer a direct source total for hours worked in all jobs during the previous 12 months. If no matching total exists, sum non-overlapping annual job components only after each component covers the same 12-month window and the same hours concept.

Do not copy a seven-day or usual-week value into this variable. A current-period measure can contribute only through a documented annualization method that also uses valid exposure information, such as weeks or months worked, for the same job. Include every job once and do not add a reported all-jobs total to its components.

Template implementation:

```stata
gen t_hours_annual = .
label var t_hours_annual "Total hours worked in all jobs in the previous 12 months"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- All components must cover the same previous 12 months and use the same actual or usual hours concept.
- Each job must appear once in the total.
- Any annualization from a shorter period must show the hours measure, exposure measure, and conversion rule.
- Compare the result with months worked, job count, and annual labour-force routing.

## Escalation triggers

- Only a current-week hours value is available and annual exposure is missing.
- Job components overlap or cover different 12-month windows.
- Actual and usual hours cannot be distinguished.
- The annualization factor requires an unsupported number of weeks or months.

## Common mistakes

- Copying current-week hours into an annual total.
- Multiplying by 52 without evidence about weeks worked.
- Adding an all-jobs annual total to its job components.
- Counting the same job in more than one component.
- Mixing actual and usual hours without documentation.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
