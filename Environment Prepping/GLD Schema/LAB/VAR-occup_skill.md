---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-occup_skill
canonical_label: "Skill level based on ISCO standard"
variable_name: occup_skill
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
  - VAR-occup
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."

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

`occup_skill` is the GLD variable for skill level based on isco standard.

https://ilostat.ilo.org/resources/concepts-and-definitions/classification-occupation/

## Conceptual intent

This variable standardizes skill level based on isco standard for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct this variable from the preferred GLD source variable(s) listed in `derived_from` whenever those sources can be harmonized reliably.

Construct `occup_skill` only after `occup` has been constructed through its ISCO-first hierarchy. Do not derive skill level directly from `occup_orig` or from a source classification that has not been mapped defensibly to `occup`.

Template implementation:

```stata
gen occup_skill = .
replace occup_skill = 3 if inrange(occup, 1, 3)
replace occup_skill = 2 if inrange(occup, 4, 8)
replace occup_skill = 1 if occup == 9
la de lblskill 1 "Low skill" 2 "Medium skill" 3 "High skill"
label values occup_skill lblskill
label var occup_skill "Skill based on ISCO standard primary job 7 day recall"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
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
