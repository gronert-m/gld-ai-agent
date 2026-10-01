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

Use the minimum observed age among people who answered the first labour-screen question only as a validation check. Do not use that observed minimum to construct `minlaborage`: eligible people may have missing answers, and routing errors or other exceptions may produce answers below the documented threshold.

Template implementation:

```stata
gen byte minlaborage = .
label var minlaborage "Labor module application age"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- `minlaborage` must be a survey-constant whole-number age supported by the questionnaire's labour-module eligibility or routing.
- Count and flag people at or above `minlaborage` who are missing the first labour-screen response.
- Count and flag people below `minlaborage` who have a nonmissing first labour-screen response.
- Compare the documented threshold with the minimum observed respondent age as a validation check only.
- `minlaborage` must remain populated with the same documented threshold for every observation, including people below that age.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire does not identify a defensible labour-module age threshold, or different instruments imply conflicting thresholds.
- Missing first-screen responses among eligible people or first-screen responses below the threshold cannot be explained by documented routing.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Leaving `minlaborage` missing for people outside the labour-module age universe.
- Inferring `minlaborage` from the youngest observed respondent to the labour questions.
- Varying `minlaborage` across records instead of storing the survey's documented threshold as a constant.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added questionnaire-threshold construction and routing validation checks | GLADA knowledge audit |
