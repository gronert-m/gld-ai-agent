---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-wave
canonical_label: "Wave of the survey (e.g., Q1 for quarter 1)"
variable_name: wave
module_id: MOD-SUR
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: string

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
    - "wave"
    - "survey"
    - "quarter"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`wave` identifies the survey round represented by each record. For a quarterly survey, values can be `Q1`, `Q2`, `Q3`, and `Q4`.

## Conceptual intent

This variable separates repeated survey rounds or periods within one harmonized file. It is a string and does not identify panel membership or visit order.

## Construction notes

Use an explicit round, quarter, or wave variable when available. When each raw file represents one documented round, assign the round from the file identity during append. Use short, stable string values and apply one format across the survey.

Keep the source order in the mapping. Do not assume that raw numeric codes start at 1 or that file order equals wave order. Use `panel` for panel membership and `visit_no` for repeated visits.

Template implementation:

```stata
gen wave = ""
label var wave "Survey wave"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Every record in a multi-wave file must have a nonblank value.
- Each raw round or source file must map to one documented wave value.
- `wave` must agree with the time basis of `weight_m` or `weight_q` when those variables are populated.

## Escalation triggers

- Round labels or file identities cannot be ordered or reconciled across the survey.
- The source mixes wave, panel, and visit concepts without enough documentation to separate them.

## Common mistakes

- Storing `wave` as a numeric variable.
- Using row or append order as the wave without source evidence.
- Copying a panel identifier or visit number into `wave`.
- Leaving `wave` blank in a file that stacks several rounds.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added string-wave construction and period consistency rules | GLADA knowledge audit |
