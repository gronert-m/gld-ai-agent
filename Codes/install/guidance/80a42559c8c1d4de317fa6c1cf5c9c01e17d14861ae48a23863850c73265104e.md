---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-literacy
canonical_label: "Individual can read and write"
variable_name: literacy
module_id: MOD-EDU
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: binary

# --- Allowed output values ---
value_codes:
  - value: 0
    label: "No"
  - value: 1
    label: "Yes"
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

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "individual"
    - "read"
    - "write"
  typical_section_names:
    - "Education"
---

## Definition

`literacy` indicates whether the person can both read and write under the source survey's literacy question.

## Conceptual intent

This variable records the survey's direct literacy concept. It does not infer literacy from school attendance or education level.

## Construction notes

Use a direct question or test that establishes both reading and writing ability. If reading and writing are separate binary questions, code 1 only when both are positive and code 0 when either is explicitly negative. Keep the result missing when one required component is unknown or was not asked.

Preserve the source universe and the type of evidence, such as self-report or assessment. Do not treat a generic language, school-attendance, or education-level variable as literacy evidence.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte literacy = .
label var literacy "Individual can read & write"
la de lblliteracy 0 "No" 1 "Yes"
label values literacy lblliteracy
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Apply the education-module age universe before constructing this variable.
- Code 1 requires evidence for both reading and writing.
- When separate source questions are used, no person with one negative component may have `literacy = 1`.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The source measures only reading or only writing, or the response scale cannot support the binary concept.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Assuming literacy from years of education, attainment, age, or school attendance.
- Coding 1 when only one of reading and writing is observed.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added direct read-and-write evidence and component checks | GLADA knowledge audit |
