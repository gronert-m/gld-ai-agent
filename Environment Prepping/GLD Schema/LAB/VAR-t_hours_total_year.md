---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-t_hours_total_year
canonical_label: "Annualized hours worked in all jobs (12-mon ref period)"
variable_name: t_hours_total_year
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
    - "annualized"
    - "hours"
    - "worked"
    - "jobs"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`t_hours_total_year` is the GLD variable for annualized hours worked in all jobs
(12-mon ref period).

## Conceptual intent

This variable standardizes annualized hours worked in all jobs
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `t_hours_total_year` from a direct all-jobs hours total when its concept matches this target. Otherwise, combine the primary-job, secondary-job, and other-jobs hours in the 12-month reference family. Align the hours concept, source period, job scope, and annualization method before addition.

Include each job once. Do not add a reported all-jobs aggregate to any of its components. Treat a missing job component as zero only when routing shows that the person had no such job. Do not use seven-day components for this 12-month variable.

Template implementation:

```stata
gen t_hours_total_year = .
label var t_hours_total_year "Annualized hours worked in all jobs 12 month recall"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- All components must use the same hours concept, source period, annual basis, and reference family.
- Each job must appear once in the total.
- Compare a constructed sum with any direct aggregate that has the same scope.
- Check missing component treatment against job-count and questionnaire-routing information.
- The population must follow the 12-month labour and job universe.

## Escalation triggers

- Job components overlap or job identities cannot be matched across modules.
- Components use actual, usual, weekly, monthly, or annual measures that cannot be aligned.
- A residual for other jobs is negative or uses non-comparable components.
- Annualization requires an unsupported number of weeks or months.
- The available values belong only to the seven-day reference family.

## Common mistakes

- Adding an all-jobs total to one or more of its components.
- Counting the primary or secondary job again in the other-jobs component.
- Adding actual and usual hours or values with different source periods.
- Treating a missing job component as zero without routing evidence.
- Annualizing components with different or undocumented factors.
- Filling a 12-month total with values from the other reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
