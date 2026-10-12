---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-minlaborage
canonical_label: "Labor module application age"
variable_name: minlaborage
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_integer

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
    - "labor"
    - "module"
    - "application"
  typical_section_names:
    - "Labour"
---

## Definition

`minlaborage` is the GLD variable for labor module application age.

## Conceptual intent

This variable standardizes labor module application age for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Set `minlaborage` to the lowest age that the questionnaire routes into the labour module. Establish the threshold from an explicit eligibility instruction, questionnaire routing condition, or documented universe for the first labour-screen question. Store the same documented threshold for every record in the survey.

Look once: use the shortlist of the find and at most one search. When the questionnaire states no minimum age, the proposal is unresolved with the reason "the questionnaire states no minimum age", and it names the column of the first question of the labour module. Code then sets `minlaborage` on every row to the youngest approved age with an answer in that column (the data minimum). The card says "from the data", and the person approves it. The proposal never holds that value. When a document states the threshold, that threshold wins, and the card shows the data minimum as a cross-check: eligible people may have missing answers, and routing errors may produce answers below the documented threshold.

Template implementation:

```stata
gen byte minlaborage = .
label var minlaborage "Labor module application age"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- `minlaborage` must be a survey-constant whole-number age. A documented labour-module eligibility or routing supports it, or the data minimum when no document states the age.
- Count and flag people at or above `minlaborage` who are missing the first labour-screen response.
- Count and flag people below `minlaborage` who have a nonmissing first labour-screen response.
- When a document states the threshold, compare it with the data minimum as a cross-check.
- `minlaborage` must remain populated with the same threshold for every observation, including people below that age.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Different instruments imply conflicting thresholds.
- No column of the first labour-screen question has an answer, so code cannot take the data minimum.
- Missing first-screen responses among eligible people or first-screen responses below the threshold cannot be explained by documented routing.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Leaving `minlaborage` missing for people outside the labour-module age universe.
- Writing the youngest observed age into the proposal. Code sets the data minimum, and only when no document states the threshold.
- Varying `minlaborage` across records instead of storing the survey's threshold as a constant.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added questionnaire-threshold construction and routing validation checks | GLADA knowledge audit |
| 2026-10-07 | 0.3 | Look once; the data minimum is the value when no document states the threshold | Owner (Angelo), later list |
