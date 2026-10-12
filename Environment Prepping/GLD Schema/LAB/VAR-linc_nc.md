---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-linc_nc
canonical_label: "Total annual wage income in all jobs, excl. bonuses, etc."
variable_name: linc_nc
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
    - "annual"
    - "wage"
    - "income"
    - "jobs"
  typical_section_names:
    - "Labour"
---

## Definition

`linc_nc` is the GLD variable for total annual wage income in all
jobs, excl. bonuses, etc. `t_wage_nocompen_total_year` can supply this variable when its annual job coverage and exclusions match this definition.

## Conceptual intent

This variable standardizes total annual wage income in all
jobs, excl. bonuses, etc. for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Use a direct total annual wage-income amount for all jobs when it excludes tips, bonuses, and other compensation as required by this target. Otherwise, use `t_wage_nocompen_total_year` when its job coverage and wage concept are complete and match this definition.

Align currency and scale before aggregation. Include each job once. Do not add an all-jobs amount to its components. Do not copy a seven-day total into `linc_nc`. A current-period amount can contribute only through a documented annualization method with valid exposure information. Do not add business profit or self-employment income unless the target definition and source concept explicitly classify it as wage income.

Template implementation:

```stata
gen linc_nc = .
label var linc_nc "Total annual wage income in all jobs, excl. bonuses, etc."
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- The amount must cover all included jobs for the documented 12-month window.
- The amount must exclude the compensation components named as exclusions in the target definition.
- Each job and wage component must appear once.
- Any derivation from shorter-period amounts must document the unit and exposure used for annualization.

## Escalation triggers

- The source cannot separate base wage from bonuses or other compensation.
- Job-level components use currencies, scales, periods, or annualization rules that cannot be aligned.
- The only available total mixes wage income with business or self-employment income.
- Only current-period values exist and annual exposure is missing.

## Common mistakes

- Copying a seven-day total into an annual income variable.
- Adding an all-jobs amount to one or more of its components.
- Including bonuses or other excluded compensation.
- Counting the same job in more than one component.
- Treating business or self-employment income as wage income without support from the target definition.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
