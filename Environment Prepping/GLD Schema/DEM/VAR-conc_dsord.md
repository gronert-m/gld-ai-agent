---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-conc_dsord
canonical_label: "Difficulty concentrating"
variable_name: conc_dsord
module_id: MOD-DEM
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
    label: "No"
  - value: 2
    label: "Yes – some"
  - value: 3
    label: "Yes – a lot"
  - value: 4
    label: "Cannot at all"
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
external_standards:
  - "Washington Group Short Set on Functioning"

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "difficulty"
    - "concentrating"
  typical_section_names:
    - "Demography"
---

## Definition

`conc_dsord` records the person's degree of difficulty remembering or concentrating.

## Conceptual intent

This variable records functional difficulty in the remembering or concentrating domain. It does not record a general health condition, mental-health status, or a medical diagnosis.

## Construction notes

Use a domain-specific question about difficulty remembering or concentrating. Map response meanings to no difficulty, some difficulty, a lot of difficulty, and cannot do it at all.

Do not construct this variable from a generic disability flag, poor health, school performance, a mental-health symptom, or a named diagnosis. A binary source response that combines all degrees of difficulty cannot support codes 2 through 4 without more evidence.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen conc_dsord = .
label values conc_dsord dsablty
label var conc_dsord "Disability related to concentration or remembering"
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4.
- Each populated value must come from a remembering or concentrating functional-difficulty question.
- Source severity order must match the GLD order from no difficulty to cannot at all.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The source measures a diagnosis or general disability but not degree of difficulty remembering or concentrating.
- The response scale cannot distinguish the required severity levels.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Inferring functional difficulty from school performance, mental-health status, or a generic health variable.
- Mapping a binary yes response to an unsupported severity code.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added cognition-domain evidence and severity rules | GLADA knowledge audit |
