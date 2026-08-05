---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-educat4
canonical_label: "Highest education level, 4 categories"
variable_name: educat4
module_id: MOD-EDU
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: derived_preferred
data_type: categorical_ordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "No education"
  - value: 2
    label: "Primary"
  - value: 3
    label: "Secondary"
  - value: 4
    label: "Post-secondary"
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-educat7
  - VAR-educat5
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-ed_mod_age
    condition: "Apply the education-module age universe consistently to educat4 and the other education variables."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "highest level of education"
    - "highest grade completed"
    - "level of schooling"
    - "educational attainment"
  typical_section_names:
    - "Education"
    - "Schooling"
    - "Human capital"
    - "Demographics"
---

## Definition

`educat4` records the individual's highest education level using four ordered
GLD categories: no education, primary, secondary, and post-secondary.

Category 2 includes primary education, whether complete or incomplete, and
incomplete secondary education. Category 3 begins with completed secondary
education. Category 4 includes post-secondary or tertiary education, whether
complete or incomplete.

## Conceptual intent

`educat4` is the broadest GLD education classification. It supports comparable
analysis when a survey cannot sustain the finer distinctions in `educat7` or
`educat5` and provides a common downstream grouping when those variables are
available.

## Construction notes

Construct the most detailed defensible education variable first. When
`educat7` is available, derive `educat4` using the template recode:

```stata
gen byte educat4 = educat7
recode educat4 (2 3 4 = 2) (5 = 3) (6 7 = 4)
```

This maps `educat7` as follows:

| `educat7` | `educat4` |
|------------|------------|
| 1 No education | 1 No education |
| 2 Primary incomplete | 2 Primary |
| 3 Primary complete | 2 Primary |
| 4 Secondary incomplete | 2 Primary |
| 5 Secondary complete | 3 Secondary |
| 6 Higher than secondary but not university | 4 Post-secondary |
| 7 University incomplete or complete | 4 Post-secondary |

If `educat7` cannot be produced but `educat5` can, derive `educat4`
consistently with the same conceptual boundaries. Direct mapping from raw
survey categories is acceptable only when neither more detailed GLD education
variable can be constructed reliably. Document the path used.

Apply the education-module age universe consistently. Individuals below
`ed_mod_age` should be missing rather than assigned an assumed education level.

## Consistency checks

- Populated values must be integers from 1 through 4.
- If `educat7` is populated, `educat4` must also be populated and must follow
  the template recode above.
- If `educat5` is populated, `educat4` must also be populated and agree with
  its broader grouping.
- Individuals below `ed_mod_age` must not have a populated `educat4` value.
- `educat4 = 1` should be consistent with zero completed years of education
  when `educy` is available.

## Escalation triggers

- A populated `educat7` or `educat5` variable cannot be reconciled with
  `educat4`.
- A more detailed education variable is populated while `educat4` is absent,
  entirely missing, or partly missing in the same applicable universe.
- Raw education categories cannot be placed on the four-category scale without
  imposing an unsupported completion boundary.
- The survey does not distinguish no education from some schooling and its
  documentation does not resolve the ambiguity.

## Common mistakes

- Coding incomplete secondary education as category 3 rather than category 2.
- Mapping directly from raw data when `educat7` or `educat5` has already been
  constructed.
- Applying different age universes across `educat7`, `educat5`, and `educat4`.
- Treating missing or unknown education as no education.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |