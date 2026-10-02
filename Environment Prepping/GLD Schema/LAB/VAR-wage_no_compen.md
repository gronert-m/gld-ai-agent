---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-wage_no_compen
canonical_label: "Last wage payment, primary job, excl. bonuses, etc. (7-day ref period)"
variable_name: wage_no_compen
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.1"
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
  - variable_id: VAR-lstatus
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."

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
    - "primary"
    - "excl"
  typical_section_names:
    - "Labour"
---

## Definition

`wage_no_compen` is the GLD variable for last wage payment,
primary job, excl. bonuses, etc.
(7-day ref period).

## Conceptual intent

This variable standardizes last wage payment,
primary job, excl. bonuses, etc.
(7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Use the last regular wage payment from the primary job in the survey's reported reference period. For paid employees, retain the regular cash wage and exclude tips, bonuses, in-kind compensation such as dwellings or clothes, and other compensation or payments. Those additional components belong in `wage_total`, not `wage_no_compen`.

For self-employed workers and owners of their own businesses, use net revenue after operating costs but before tax payments, or the documented salary drawn from the business. Do not exclude this source merely because it is business or self-employment income; confirm that it is the manual's net-revenue or salary-drawn concept.

Set `wage_no_compen` to zero for non-paid employees (`empstat = 2`). For other eligible workers, preserve valid exact amounts after any documented currency or scale conversion. Keep unknown, refused, not-applicable, and nonresponse codes missing.

When the survey has only earnings bands and no exact amount, use the operation band_midpoint: the midpoint of each closed band, the lower bound of the open top band, and 0 for a non-paid worker (empstat 2). unitwage then takes the period of the band question.

Record the reference period of the final `wage_no_compen` amount in `unitwage`. The unit must describe that amount, not general pay frequency, and any components combined into the amount must first be aligned to the same currency, scale, and reference period.

Template implementation:

```stata
gen double wage_no_compen = .
replace wage_no_compen = . if lstatus != 1
label var wage_no_compen "Last wage payment primary job 7 day recall"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- For paid employees, the amount excludes tips, bonuses, in-kind compensation, and other compensation or payments.
- For self-employed workers and business owners, use net revenue after operating costs but before taxes, or a documented salary drawn from the business.
- Non-paid employees (`empstat = 2`) must have `wage_no_compen = 0`.
- `unitwage` must record the period covered by the final amount and must remain missing when the amount is missing.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- A self-employment or business-income source does not reveal whether it is net of operating costs or represents salary drawn from the business.
- Cash wages, self-employment income, or other candidate components use incompatible currency, scale, or reference periods that cannot be aligned from documentation.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Excluding valid net self-employment revenue or salary drawn from the business simply because it is not an employee wage.
- Including tips, bonuses, in-kind compensation, dwellings, clothes, or other compensation in `wage_no_compen` rather than `wage_total`.
- Leaving non-paid employees with missing wage instead of assigning the required zero.
- Assigning `unitwage` from general pay frequency rather than the period covered by the final amount.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-28 | 0.1     | Aligned employee, self-employment, non-paid employee, excluded-component, and unit-period rules with the official Labor manual | GLD Team |
| 2026-10-01 | 0.3 | Earnings bands: the operation band_midpoint gives the midpoint of each closed band, the lower bound of the open top band, and 0 for a non-paid worker | Owner (Angelo), B4b |
