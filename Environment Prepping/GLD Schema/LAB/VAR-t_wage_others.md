---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-t_wage_others
canonical_label: "Annualized wage (including tips, bonuses, etc.) in all other jobs excluding the primary and secondary ones. (7 day ref)."
variable_name: t_wage_others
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
    - "wage"
    - "including"
    - "tips"
    - "bonuses"
  typical_section_names:
    - "Labour"
---

## Definition

`t_wage_others` is the GLD variable for annualized wage, including tips, bonuses, and other compensation, in all jobs other than the primary and secondary jobs (7-day ref period).

## Conceptual intent

This variable standardizes annualized wage, including tips, bonuses, and other compensation, in all jobs other than the primary and secondary jobs for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `t_wage_others` for jobs other than the primary and secondary jobs in the seven-day reference family. Use a direct aggregate for these other jobs when its scope is clear. Otherwise, sum distinct job-level amounts after each amount is converted to the same currency, scale, and annual basis. Include the compensation components allowed by the target definition.

Include each other job once. Do not include the primary or secondary job, and do not add a direct other-jobs aggregate to its job-level components. A residual from an all-jobs total is allowed only when the all-jobs total and both subtracted job components use the same concept, currency, scale, period, and annualization method. Review any negative residual.

Apply the exact-versus-bracket rules at the job-component level. Do not treat business or self-employment income as wage unless the target definition and source concept permit it. Do not use 12-month components for this seven-day variable.

Template implementation:

```stata
gen t_wage_others = .
label var t_wage_others "Annualized wage in all but primary and secondary jobs (7-day recall)"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- All components must use the same currency, scale, annual basis, wage concept, and reference family.
- Each job and each compensation component must appear once in the total.
- Compare a constructed sum with any direct aggregate that has the same scope. Investigate material differences.
- Check missing component treatment against job-count and questionnaire-routing information.
- The population must follow the seven-day labour and job universe.

## Escalation triggers

- An aggregate and its components overlap, or job identities cannot be matched across modules.
- Components use currencies, scales, pay periods, or annualization rules that cannot be aligned.
- The source cannot separate bonuses and other compensation as required by the target.
- A residual for other jobs is negative or uses non-comparable components.
- The available values belong only to the 12-month reference family.

## Common mistakes

- Adding an all-jobs total to one or more of its components.
- Counting the primary or secondary job again in the other-jobs component.
- Adding amounts before aligning currency, scale, reference unit, and annual basis.
- Treating a missing job component as zero without routing evidence.
- Mixing wage concepts that include and exclude bonuses.
- Filling a seven-day total with values from the other reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
