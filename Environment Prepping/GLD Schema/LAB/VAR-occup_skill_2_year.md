---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-occup_skill_2_year
canonical_label: "Skill level based on ISCO standard"
variable_name: occup_skill_2_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: derived_preferred
data_type: numeric_continuous

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-occup_2_year
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus_year
    condition: "Populate this job variable only in the employed universe defined by lstatus_year = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "skill"
    - "level"
    - "based"
    - "isco"
    - "standard"
  typical_section_names:
    - "Labour"
---

## Definition

`occup_skill_2_year` is the GLD variable for skill level based on isco standard.

https://ilostat.ilo.org/resources/concepts-and-definitions/classification-occupation/

## Conceptual intent

This variable standardizes skill level based on isco standard for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct this variable from the preferred GLD source variable(s) listed in `derived_from` whenever those sources can be harmonized reliably.

Construct `occup_skill_2_year` only after `occup_2_year` has been constructed through its ISCO-first hierarchy. Do not derive skill level directly from `occup_orig_2_year` or from a source classification that has not been mapped defensibly to `occup_2_year`.

Template implementation:

```stata
gen occup_skill_2_year = .
replace occup_skill_2_year = 3 if inrange(occup_2_year, 1, 3)
replace occup_skill_2_year = 2 if inrange(occup_2_year, 4, 8)
replace occup_skill_2_year = 1 if occup_2_year == 9
la de lblskilly2 1 "Low skill" 2 "Medium skill" 3 "High skill"
label values occup_skill_2_year lblskilly2
label var occup_skill_2_year "Skill based on ISCO standard secondary job 12 month recall"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
