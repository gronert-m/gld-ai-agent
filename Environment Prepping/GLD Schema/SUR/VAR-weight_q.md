---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-weight_q
canonical_label: "Survey weights for each quarter"
variable_name: weight_q
module_id: MOD-SUR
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
prerequisites: []

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "survey"
    - "weights"
    - "each"
    - "quarter"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`weight_q` is the sampling weight used to produce estimates for each survey period of the file. The period is usually a quarter.

## Conceptual intent

This variable preserves a delivered weight for each period and its estimation basis. It does not represent an annual weight.

## Construction notes

weight_q is the source weight only when it is a weight for each period: each period sum is within 10% of the population. An annual source weight leaves weight_q missing. These copy/division defaults apply when no documented scale conversion or other design calculation is needed; otherwise use arithmetic with evidence for the resulting scale and time basis. The weight rule of `weight` gives this verdict from the sums of the source weight and the population of its universe.

The period is usually a quarter. A weight for each month also goes into `weight_q`, because `weight_m` is not an active variable. Record whether it is a person or household weight and which population universe it covers.

Preserve the period estimation basis. Use the operation `arithmetic` when a documented scale conversion or other survey-design calculation is needed; for example, multiply a source expressed in thousands of people by 1000. State the input units, reason for the factor, and resulting universe and period. The source-weight comparison above describes the untransformed source; review the resulting totals as well. Do not choose a factor merely to force agreement with a population benchmark.

Do not divide or multiply `weight_q` to make an annual total. If an annual weight is also needed, construct `weight` separately and document the evidence for that construction. Use the blank rule `blank` for a missing weight. A declared missing code gives a blank result, and a row with every formula column blank stays blank. Use `zero` for a component only when the survey documents that a blank means zero.

Template implementation:

```stata
gen weight_q = .
label var weight_q "Survey sampling weight to obtain national estimates for each quarter"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- The quarter identified by `wave` must agree with the source weight's time basis.
- Missingness must match the documented universe in every quarterly file or stacked quarter.
- Quarterly weighted totals should be compared across quarters and with a matched population benchmark when available.

## Escalation triggers

- The sums do not decide between an annual weight and a weight for each period, and the design documents do not decide it.
- Quarterly files use different weight definitions or universes.

## Common mistakes

- Copying an annual weight into `weight_q`.
- Changing a period weight into an annual weight inside `weight_q`, or applying an undocumented scale factor.
- Filling people outside the documented quarterly weight universe.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added quarterly scale, universe, and preservation rules | GLADA knowledge audit |
| 2026-10-01 | 0.3 | The weight rule: weight_q is the source weight only when it is a weight for each period, also a month; an annual source weight leaves weight_q missing | Owner (Angelo), B4b |
| 2026-10-14 | 0.4 | Allow documented arithmetic conversions while keeping the period estimation basis | Owner (Angelo) |
