---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-educat5
canonical_label: "Level of education 5 categories"
variable_name: educat5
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
    label: "no education"
  - value: 2
    label: "primary incomplete"
  - value: 3
    label: "primary complete but secondary incomplete"
  - value: 4
    label: "secondary complete"
  - value: 5
    label: "post-secondary or tertiary, complete or incomplete"
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-educat7
derives_to:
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

`educat5` is the GLD variable for level of education 5 categories.

## Conceptual intent

This variable standardizes level of education 5 categories for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Always attempt to construct `educat7` first. When `educat7` is feasible, derive `educat5` from it using the canonical recode below; do not map `educat5` independently from the raw source.

When `educat7` is not feasible but the source categories support all five `educat5` distinctions, map the raw education information directly to `educat5` and document why `educat7` could not be constructed. When the five-category distinctions are also not feasible, leave `educat5` missing and attempt to construct `educat4` directly from the raw source.

Direct construction must start from highest completed attainment and the full ordered source ladder. Current attendance does not usually prove completion of that level. Apply the established `educat5` boundary for upper secondary: confirmed entry into upper secondary maps to code 4 even without graduation. If current attendees and non-attendees use separate variables, apply each variable only to its stated universe and confirm that the two routes are exhaustive and nonoverlapping.

For this classification, the operational threshold for code 4, "Secondary complete," is entry into upper secondary education, not formal graduation. Attendance in at least one year of upper secondary qualifies even if that year or the full level was not completed. Attendance or completion of lower secondary or junior high remains code 3. This convention reflects the structure of the GLD education categories and the high completion rate among people who enter upper secondary, while recognizing that the label is not a literal completion test in every case.

Code 5 includes non-university post-secondary education and university or tertiary education, whether complete or incomplete.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte educat5 = educat7
recode educat5 (4 = 3) (5 = 4) (6 7 = 5)
label var educat5 "Level of education 2"
la de lbleducat5 1 "No education" 2 "Primary incomplete"  3 "Primary complete but secondary incomplete" 4 "Secondary complete" 5 "Post-secondary or tertiary, complete or incomplete"
label values educat5 lbleducat5
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
- Apply the education-module age universe before constructing this variable.
- When `educat7` is populated, `educat5` must be derived from it and agree with the canonical recode.
- Code 4 requires entry into upper secondary; lower-secondary attendance or completion alone remains code 3.
- Direct source mappings must distinguish completed attainment from current attendance, while preserving the code 4 threshold at entry into upper secondary.
- Split attendee and non-attendee sources must cover each eligible person once, with no overlap.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- `educat7` cannot be constructed and the raw source does not support all five `educat5` distinctions.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The five-category value must agree with educat7 when populated. Escalate when the discrepancy cannot be explained by documented survey design.
- A direct source mapping depends on a current-attendance level with no completed-equivalent evidence.
- Split source universes overlap or leave an eligible group uncovered.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Mapping `educat5` directly from raw data when `educat7` can be constructed.
- Requiring formal upper-secondary graduation for code 4 instead of using entry into upper secondary as the operational threshold.
- Forcing `educat5` when only the broader `educat4` distinctions can be supported.
- Mapping a current-attendance level as completed without evidence, except for the established code 4 threshold at entry into upper secondary.
- Combining split education sources without testing their universes.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added attainment and split-source rules for direct fallback | GLADA knowledge audit |
