---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-educat7
canonical_label: "Level of education 7 categories"
variable_name: educat7
module_id: MOD-EDU
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_ordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "no education"
  - value: 2
    label: "primary incomplete"
  - value: 3
    label: "primary complete"
  - value: 4
    label: "secondary incomplete"
  - value: 5
    label: "secondary complete"
  - value: 6
    label: "higher than secondary but not university"
  - value: 7
    label: "university incomplete or complete"
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to:
  - VAR-educat5
  - VAR-educat4

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-ed_mod_age
    condition: "Apply the education-module age universe before constructing this variable."

# --- Cross-references ---
rules: []
exceptions: []
external_standards:
  - "UNESCO International Standard Classification of Education (ISCED), using the revision documented for the source survey"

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

`educat7` is the GLD variable for level of education 7 categories.

There is no "Other" category. Source values that cannot be assigned defensibly to one of the seven categories remain missing.

## Conceptual intent

This variable standardizes level of education 7 categories for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Always attempt to construct `educat7` first because it is the most detailed canonical education classification. Construct it only when the source supports all seven distinctions. If the seven-category classification is not feasible, leave `educat7` missing and attempt `educat5`; if the five-category classification is also not feasible, attempt `educat4`.

For this classification, code 4 covers attendance in or completion of lower secondary or junior high without entry into upper secondary. The operational threshold for code 5, "Secondary complete," is entry into upper secondary education, not formal graduation. Attendance in at least one year of upper secondary qualifies even if that year or the full level was not completed.

Code 6 covers post-secondary education above upper secondary but below university or tertiary education. Code 7 covers university or tertiary education, whether complete or incomplete. If the source combines codes 6 and 7 and cannot distinguish them, do not force `educat7`; use the broader `educat5` classification when its five distinctions are supported.

Use the source survey's documented national education structure and declared ISCED revision, where available, to identify primary, lower-secondary, upper-secondary, post-secondary non-university, and university or tertiary boundaries. Document any country-specific correspondence used.

Use highest completed attainment as the main concept. Inspect the full ordered response ladder before mapping any category. A variable for the level currently attended does not usually prove completion of that level. Apply the established `educat7` boundary for upper secondary: confirmed entry into upper secondary maps to code 5 even without graduation. For all other current-attendance levels, use completed-grade or education-system evidence to identify the supported attainment category.

Some surveys use one attainment source for current attendees and another for non-attendees. Map each source only in its stated universe. The combined routes must cover every eligible person exactly once. Document and escalate any overlap, gap, or source that covers an unknown group.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte educat7 = .
label var educat7 "Level of education 1"
la de lbleducat7 1 "No education" 2 "Primary incomplete" 3 "Primary complete" 4 "Secondary incomplete" 5 "Secondary complete" 6 "Higher than secondary but not university" 7 "University incomplete or complete"
label values educat7 lbleducat7
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5, 6, 7.
- Apply the education-module age universe before constructing this variable.
- Code 4 must not include anyone who entered upper secondary; entry into upper secondary maps to code 5 even without formal graduation.
- Every mapping must use the full ordered source ladder and must distinguish completed attainment from current attendance, while preserving the code 5 threshold at entry into upper secondary.
- Split attendee and non-attendee sources must be exhaustive and nonoverlapping within the education-module universe.
- When `educat7` is populated, `educat5` must follow the canonical recode: 1 to 1, 2 to 2, 3-4 to 3, 5 to 4, and 6-7 to 5.
- When `educat7` is populated, `educat4` must follow the canonical recode: 1 to 1, 2-4 to 2, 5 to 3, and 6-7 to 4.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The source does not distinguish all seven categories; leave `educat7` missing and proceed to `educat5` or `educat4` as supported.
- The source's education levels cannot be aligned to primary, lower-secondary, upper-secondary, post-secondary non-university, and university or tertiary boundaries using available documentation.
- A current-attendance source cannot be converted to completed attainment from available evidence.
- Separate attendee and non-attendee sources overlap or leave an eligible group uncovered.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Forcing `educat7` when the source supports only the broader `educat5` or `educat4` distinctions.
- Requiring formal upper-secondary graduation for code 5 instead of using entry into upper secondary as the operational threshold.
- Combining post-secondary non-university and university or tertiary education when assigning codes 6 and 7.
- Mapping each raw category in isolation without first inspecting the full ordered ladder.
- Mapping a current-attendance level as completed without evidence, except for the established code 5 threshold at entry into upper secondary.
- Assigning ambiguous or unmappable source categories to a fabricated "Other" category.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Corrected value codes and documented classification hierarchy, boundaries, and fallback rules | GLD Team |
| 2026-09-24 | 0.2     | Added attainment, full-ladder, and split-source rules | GLADA knowledge audit |
