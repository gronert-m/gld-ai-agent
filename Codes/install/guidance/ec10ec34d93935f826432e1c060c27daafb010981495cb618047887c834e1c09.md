---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-unitwage
canonical_label: "Time unit of last wages payment, primary job (7-day ref period)"
variable_name: unitwage
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Daily"
  - value: 2
    label: "Weekly"
  - value: 3
    label: "Every two weeks"
  - value: 4
    label: "Twice monthly"
  - value: 5
    label: "Monthly"
  - value: 6
    label: "Quarterly"
  - value: 7
    label: "Every six months"
  - value: 8
    label: "Annually"
  - value: 9
    label: "Hourly"
  - value: 10
    label: "Other"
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
    - "how much were you paid"
    - "wage reference period"
    - "earnings reference period"
    - "pay for last week"
    - "pay for last month"
  typical_section_names:
    - "Labour"
---

## Definition

`unitwage` is the GLD variable for time unit of last wages payment, primary job (7-day ref period).

## Conceptual intent

This variable standardizes time unit of last wages payment, primary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

`unitwage` records the time period covered by the reported `wage_no_compen` amount. It does not record general pay frequency or payment regularity.

Map the source period to the canonical codes. Use the period attached to the amount question, or the fixed period stated in that question. Keep `unitwage` missing when `wage_no_compen` is missing. If the amount was converted from a raw monetary scale, keep the unit for the amount's time period. Do not change the unit because a later variable annualizes the wage.

With wage_no_compen from earnings bands, unitwage is the fixed value of the period that the band question prints, with that question as evidence.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`). Restrict the variable to the seven-day employed universe defined by `lstatus = 1` and the questionnaire's primary-job routing.

Do not copy or inherit the matching 12-month value.

Template implementation:

```stata
gen byte unitwage = .
replace unitwage = . if mi(wage_no_compen)
label var unitwage "Last wages' time unit primary job 7 day recall"
la de lblunitwage 1 "Daily" 2 "Weekly" 3 "Every two weeks" 4 "Twice monthly" 5 "Monthly" 6 "Quarterly" 7 "Every six months" 8 "Annually" 9 "Hourly" 10 "Other"
label values unitwage lblunitwage
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Every populated value must be one of: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10.
- `unitwage` must normally be missing when `wage_no_compen` is missing.
- Each populated unit must describe the period covered by `wage_no_compen`, not a separate payment schedule.
- Populate `unitwage` only in the seven-day employed universe defined by `lstatus = 1` and the questionnaire's primary-job routing.
- Compare the unit distribution with questionnaire routing and with the wage amount distribution.

## Escalation triggers

- The source asks about pay frequency but does not state the period covered by the reported amount.
- One amount combines components with different time units that cannot be converted to one unit.
- `unitwage` is populated for many cases with missing `wage_no_compen`.
- The source does not identify the primary job or the seven-day reference family.

## Common mistakes

- Using a general pay-frequency question instead of the period covered by the wage amount.
- Assigning a unit to a missing wage amount.
- Changing the unit to annual because a later total is annualized.
- Combining amount components with different time units before conversion.
- Filling a primary-job or seven-day unit from another job or reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
| 2026-10-01 | 0.3 | Earnings bands: unitwage is the fixed value of the period that the band question prints | Owner (Angelo), B4b |
