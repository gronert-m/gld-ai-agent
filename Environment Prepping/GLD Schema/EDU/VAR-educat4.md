---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-educat4
canonical_label: "Highest education level, 4 categories"
variable_name: educat4
module_id: MOD-EDU
gld_version: "1.0"
schema_version: "0.2"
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
lower-secondary or junior-high education. Category 3 begins with entry into
upper secondary education; formal graduation is not required. Category 4
includes post-secondary or tertiary education, whether complete or incomplete.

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

Follow the full detail hierarchy: attempt `educat7` first; when seven categories
are not feasible but five are, construct `educat5` and derive `educat4` from it.
When neither `educat7` nor `educat5` is feasible, construct `educat4` directly
from the raw survey categories if all four distinctions are defensible. Document
the path used.

Direct construction must start from highest completed attainment and the full
ordered source ladder. Current attendance does not usually prove completion of
that level. Apply the established `educat4` boundary for upper secondary:
confirmed entry into upper secondary maps to category 3 even without graduation.
If attendees and non-attendees use separate source variables, their universes
must cover every eligible person exactly once.

The operational threshold for category 3, "Secondary," is entry into upper
secondary education. Attendance in at least one year of upper secondary
qualifies even without formal completion; lower-secondary or junior-high
attendance or completion remains category 2.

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
- Direct source mappings must distinguish completed attainment from current
  attendance, while preserving the category 3 threshold at entry into upper
  secondary.
- Split attendee and non-attendee sources must be exhaustive and nonoverlapping.

## Escalation triggers

- A populated `educat7` or `educat5` variable cannot be reconciled with
  `educat4`.
- A more detailed education variable is populated while `educat4` is absent,
  entirely missing, or partly missing in the same applicable universe.
- Raw education categories cannot be placed on the four-category scale without
  imposing an unsupported completion boundary.
- The survey does not distinguish no education from some schooling and its
  documentation does not resolve the ambiguity.
- A direct source mapping depends on current attendance with no evidence for the
  completed equivalent.
- Split source universes overlap or leave an eligible group uncovered.

## Common mistakes

- Coding lower-secondary or junior-high education as category 3.
- Requiring formal upper-secondary graduation for category 3 rather than using entry into upper secondary as the operational threshold.
- Mapping directly from raw data when `educat7` or `educat5` has already been
  constructed.
- Applying different age universes across `educat7`, `educat5`, and `educat4`.
- Treating missing or unknown education as no education.
- Mapping a current-attendance level as completed without evidence, except for
  the established category 3 threshold at entry into upper secondary.
- Combining split education sources without testing their universes.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added attainment and split-source rules for direct fallback | GLADA knowledge audit |
