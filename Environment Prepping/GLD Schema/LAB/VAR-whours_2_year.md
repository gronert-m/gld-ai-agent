---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-whours_2_year
canonical_label: "Hours of work in last week, secondary job (12-mon ref period)"
variable_name: whours_2_year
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
    - "hours"
    - "work"
    - "last"
    - "week"
    - "secondary"
  typical_section_names:
    - "Labour"
---

## Definition

`whours_2_year` is the GLD variable for hours of work in last week,
secondary job
(12-mon ref period).

## Conceptual intent

This variable standardizes hours of work in last week,
secondary job
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Use hours worked in the last week for the secondary job identified in the 12-month reference family. Prefer a direct actual-hours question. Use usual hours only when the questionnaire treats it as the available measure for this target and document that choice.

If hours are split by day or activity, sum only non-overlapping components for the same job and week. Do not add actual hours to usual hours. Retain valid fractional hours. A reported zero can be valid for an employed person who was temporarily absent, so use routing and absence information before changing it.

For a 12-month job page, use the job selected by the annual module. Do not copy the seven-day job's hours merely because the same person is currently employed.

Do not copy or inherit the matching seven-day value.

Template implementation:

```stata
gen whours_2_year = .
label var whours_2_year "Hours of work in last week secondary job 12 month recall"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- Hours must refer to one week and to the stated job.
- Investigate negative values and values above 168 hours. Do not use 168 as an automatic cap.
- Check zeros against temporary-absence and questionnaire-routing information.
- Populate `whours_2_year` only in the 12-month employed universe defined by `lstatus_year = 1` and the questionnaire's secondary-job routing.
- For the secondary job, compare coverage with the applicable job-holder routing.

## Escalation triggers

- The source does not distinguish actual hours from usual or scheduled hours.
- Daily or activity components overlap, or their job scope is not clear.
- The source period is not one week and no documented conversion is available.
- The source does not identify the secondary job or the 12-month reference family.

## Common mistakes

- Adding actual and usual hours.
- Summing overlapping daily, activity, or job components.
- Changing a valid zero for a temporarily absent worker to missing.
- Capping large values without reviewing the source.
- Filling a secondary-job or 12-month value from another job or reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
