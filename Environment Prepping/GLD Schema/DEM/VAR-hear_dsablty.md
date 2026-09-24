---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-hear_dsablty
canonical_label: "Difficulty hearing"
variable_name: hear_dsablty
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
    - "hearing"
  typical_section_names:
    - "Demography"
---

## Definition

`hear_dsablty` records the person's degree of difficulty hearing.

## Conceptual intent

This variable records functional difficulty in the hearing domain. It does not record a general health condition or a medical diagnosis.

## Construction notes

Use a domain-specific question about difficulty hearing, including the source wording about hearing aids when present. Map response meanings to no difficulty, some difficulty, a lot of difficulty, and cannot hear at all.

Do not construct this variable from a generic disability flag, poor health, a named hearing condition, use of a hearing aid, or a work-limitation question. A binary source response that combines all degrees of difficulty cannot support codes 2 through 4 without more evidence.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen hear_dsablty = .
label values hear_dsablty dsablty
label var hear_dsablty "Disability related to hearing"
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4.
- Each populated value must come from a hearing-specific functional-difficulty question.
- Source severity order must match the GLD order from no difficulty to cannot at all.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The source measures a diagnosis, aid use, or general disability but not degree of difficulty hearing.
- The response scale cannot distinguish the required severity levels.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Inferring hearing difficulty from aid use, deafness status, or a generic health variable.
- Mapping a binary yes response to an unsupported severity code.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added hearing-domain evidence and severity rules | GLADA knowledge audit |
