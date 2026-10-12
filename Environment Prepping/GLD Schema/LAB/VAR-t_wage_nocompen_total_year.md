---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-t_wage_nocompen_total_year
canonical_label: "Annualized wage in all jobs excl. bonuses, etc. (12-mon ref period)"
variable_name: t_wage_nocompen_total_year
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
    - "jobs"
    - "excl"
    - "bonuses"
  typical_section_names:
    - "Labour"
---

## Definition

`t_wage_nocompen_total_year` is the GLD variable for annualized wage in all jobs
excl. bonuses, etc.
(12-mon ref period).

## Conceptual intent

This variable standardizes annualized wage in all jobs
excl. bonuses, etc.
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `t_wage_nocompen_total_year` from a direct all-jobs wage total when its concept matches this target. Otherwise, combine the annualized 12-month components for the primary job, secondary job, and other jobs. The relevant component sources are `wage_no_compen_year`, `wage_no_compen_2_year`, and `t_wage_nocompen_others_year`, after any required annualization. Exclude tips, bonuses, and other compensation.

Align currency, monetary scale, reference unit, job scope, and annual basis before addition. Include each job and compensation component once. Do not add a reported all-jobs aggregate to any of its job components. Treat a missing job component as zero only when routing shows that the person had no such job or received no such component.

Apply the exact-versus-bracket rules before aggregation. Do not treat business or self-employment income as wage unless the target definition and source concept permit it. Do not use seven-day components for this 12-month variable.

Template implementation:

```stata
gen t_wage_nocompen_total_year = .
label var t_wage_nocompen_total_year "Annualized wage in all jobs excl. bonuses, etc. 12 month recall"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- All components must use the same currency, scale, annual basis, wage concept, and reference family.
- Each job and each compensation component must appear once in the total.
- Compare a constructed sum with any direct aggregate that has the same scope. Investigate material differences.
- Check missing component treatment against job-count and questionnaire-routing information.
- The population must follow the 12-month labour and job universe.

## Escalation triggers

- An aggregate and its components overlap, or job identities cannot be matched across modules.
- Components use currencies, scales, pay periods, or annualization rules that cannot be aligned.
- The source cannot separate bonuses and other compensation as required by the target.
- A residual for other jobs is negative or uses non-comparable components.
- The available values belong only to the seven-day reference family.

## Common mistakes

- Adding an all-jobs total to one or more of its components.
- Counting the primary or secondary job again in the other-jobs component.
- Adding amounts before aligning currency, scale, reference unit, and annual basis.
- Treating a missing job component as zero without routing evidence.
- Mixing wage concepts that include and exclude bonuses.
- Filling a 12-month total with values from the other reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
