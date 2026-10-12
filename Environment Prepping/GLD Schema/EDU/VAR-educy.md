---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-educy
canonical_label: "Years of education"
variable_name: educy
module_id: MOD-EDU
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
  - variable_id: VAR-ed_mod_age
    condition: "Apply the education-module age universe before constructing this variable."
  - variable_id: VAR-age
    condition: "Completed years of education must be nonnegative and must not exceed age."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "years"
    - "education"
  typical_section_names:
    - "Education"
---

## Definition

`educy` records completed years of formal education.

## Conceptual intent

This variable provides a continuous measure of completed schooling. It does not record the current grade attended or the total time enrolled when years were not completed.

## Construction notes

Prefer a direct completed-years variable. If the survey reports highest level and completed grade, use the documented national education ladder to convert the pair to completed years. Do not add the current grade for a person who has not completed it.

If current attendees and non-attendees answer separate source questions, define both routes. The two source universes must be exhaustive and must not overlap within the education-module universe. Keep cases missing when the route or completed-year meaning is unclear.

Template implementation:

```stata
gen byte educy = .
label var educy "Years of education"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Apply the education-module age universe before constructing this variable.
- Completed years of education must be nonnegative and must not exceed age.
- Derived values must agree with the source level and completed-grade ladder.
- Split attendee and non-attendee sources must cover each eligible person once, with no overlap.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- Completed years of education must be nonnegative and must not exceed age. Escalate when the discrepancy cannot be explained by documented survey design.
- A level and grade pair cannot be converted to completed years from available education-system evidence.
- Attendee and non-attendee source routes overlap or leave an eligible group uncovered.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Treating the current grade attended as a completed year.
- Converting education levels to years without a documented national ladder.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added completed-years meaning and split-source checks | GLADA knowledge audit |
