---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-wage_no_compen_2_year
canonical_label: "last wage payment, secondary job, excl. bonuses, etc. (12-mon ref period)"
variable_name: wage_no_compen_2_year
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
    - "last"
    - "wage"
    - "payment"
    - "secondary"
    - "excl"
  typical_section_names:
    - "Labour"
---

## Definition

`wage_no_compen_2_year` is the GLD variable for last wage payment, secondary job,
excl. bonuses, etc.
(12-mon ref period).

## Conceptual intent

This variable standardizes last wage payment, secondary job,
excl. bonuses, etc.
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Use the questionnaire and the raw data to identify the wage concept, secondary job, 12-month reference family, eligible workers, currency, monetary scale, and amount reference unit before construction.

Use this order:

1. Use a valid exact amount when the raw data retain it. Apply any documented currency or scale conversion before assignment.
2. If the raw data retain brackets only, use the midpoint for each closed interval. For a bottom interval with no stated lower bound, use zero only when the category means a nonnegative amount below the upper bound. Otherwise, escalate the interval. For an open top interval, use its lower bound and do not invent an upper bound.
3. If exact amounts and fallback brackets both exist, keep the exact amounts. Impute bracket-only cases from valid exact reporters in the same bracket and in approved donor cells. Set a documented minimum donor count. If a cell is sparse, collapse approved cell dimensions or use the bracket rule. Do not use previously imputed values as donors.
4. Put every included cash or in-kind component in the same currency, scale, and reference unit before combining it. Include a component only when its concept and frequency match this wage definition.

Do not add business profit, employer income, or self-employment income unless the target definition and the documented source concept permit it. Link `unitwage_2_year` to the final amount and its source reference unit. Apply the final universe with OR logic: blank the amount when `lstatus_year != 1` or when any other approved eligibility condition fails. The intended universe is the 12-month employed universe defined by `lstatus_year = 1` and the questionnaire's secondary-job routing.

Do not copy or inherit the matching seven-day value.

Template implementation:

```stata
gen double wage_no_compen_2_year = .
label var wage_no_compen_2_year "Last wage payment secondary job 12 month recall"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- Confirm that observed values are monetary amounts in the documented currency and scale, not bracket or response-status codes.
- Exact reporters must keep their valid exact amount after approved scale conversions.
- Closed-interval values must match the stated midpoint rule. Open top intervals must use the stated lower bound.
- Each donor-based value must use valid exact reporters from the approved donor cell. Report donor counts and fallback use.
- `unitwage_2_year` must normally be missing when `wage_no_compen_2_year` is missing, and it must describe the period covered by the amount.
- Populate `wage_no_compen_2_year` only in the 12-month employed universe defined by `lstatus_year = 1` and the questionnaire's secondary-job routing.
- Check missingness and the wage distribution by employment status and by job holder status.

## Escalation triggers

- The currency, raw monetary scale, amount reference unit, wage concept, or eligible worker group is not clear.
- Questionnaire wording and delivered raw variables disagree about exact amounts, brackets, or routing.
- A bottom or open top interval cannot be converted without an unsupported bound.
- Approved donor cells are sparse, have no exact reporters, or produce values outside their source bracket.
- Cash, in-kind, or other components use reference units that cannot be aligned.
- The source does not identify the secondary job or the 12-month reference family.

## Common mistakes

- Using bracket codes as wage amounts or treating response-status codes as money.
- Replacing valid exact amounts with bracket midpoints or donor means.
- Inventing an upper bound for an open top bracket or a lower bound for an unclear bottom bracket.
- Using imputed cases as donors or using donor cells with too few exact reporters.
- Combining components before aligning currency, scale, and reference unit.
- Treating business or self-employment income as wage without support from the target definition.
- Using AND logic when either labour status or another eligibility condition should exclude a case.
- Filling a secondary-job or 12-month value from another job or reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
