---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-firmsize_u_2_year
canonical_label: "Firm size (upper bracket), secondary job (12-mon ref period)"
variable_name: firmsize_u_2_year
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
    - "firm"
    - "size"
    - "upper"
    - "bracket"
    - "secondary"
  typical_section_names:
    - "Labour"
---

## Definition

`firmsize_u_2_year` is the GLD variable for firm size (upper bracket),
secondary job
(12-mon ref period).

## Conceptual intent

This variable standardizes firm size (upper bracket),
secondary job
(12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `firmsize_l_2_year` and `firmsize_u_2_year` together for the same secondary job in the 12-month reference family. Preserve the exact workplace unit named by the questionnaire, such as an establishment, firm, enterprise, workplace, or local unit. Do not silently convert one workplace unit into another. Do not substitute unrelated counts such as people supervised by the respondent, household workers, or owners.

If the source gives an exact worker count `n`, set both bounds to `n`. If the source gives a closed interval, set `firmsize_l_2_year` to its lower endpoint and `firmsize_u_2_year` to its upper endpoint. For a bottom interval, use only the smallest count stated or implied by the question. Do not assume zero or one. For an open top interval, set the lower bound to the stated threshold and leave the upper bound missing unless the source gives a real cap.

Map bracket labels to their numeric endpoints. Do not store the raw category code as a bound. Keep unknown, refused, and not-applicable categories missing.

Do not copy or inherit the matching seven-day value.

Template implementation:

```stata
gen firmsize_u_2_year = .
label var firmsize_u_2_year "Firm size (upper bracket) secondary job 12 month recall"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- When both bounds are observed, `firmsize_u_2_year` must be greater than or equal to `firmsize_l_2_year`.
- An exact count must produce equal values in `firmsize_l_2_year` and `firmsize_u_2_year`.
- Each closed bracket must reproduce the questionnaire endpoints. An open top bracket must have a missing upper bound unless a cap is documented.
- Populate the pair only in the 12-month employed universe defined by `lstatus_year = 1` and the questionnaire's secondary-job routing.
- Compare coverage with employment status and questionnaire routing for the workplace unit named by the questionnaire.

## Escalation triggers

- The questionnaire does not identify the workplace unit covered by the count, or the raw variable conflicts with the questionnaire wording.
- A bracket label or endpoint is missing, overlaps another interval, or conflicts with the raw codebook.
- The top bracket is open but an upper bound is required by a downstream use.
- The source does not identify the secondary job or the 12-month reference family.

## Common mistakes

- Using the raw bracket code as the number of workers.
- Using the number of workers supervised by the respondent as firm size.
- Inventing an upper bound for an open top interval.
- Assigning zero or one to an unclear bottom interval.
- Constructing lower and upper bounds from different source questions.
- Filling a secondary-job or 12-month bound from another job or reference family.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
