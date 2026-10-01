---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-laborincome
canonical_label: "Total annual individual labor income in all jobs, incl. bonuses, etc."
variable_name: laborincome
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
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
  - VAR-t_wage_total_year
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "total"
    - "annual"
    - "individual"
    - "labor"
    - "income"
  typical_section_names:
    - "Labour"
---

## Definition

`laborincome` is the GLD variable for total annual individual labor income
in all jobs, incl. bonuses, etc. It is derived from `t_wage_total_year`.

## Conceptual intent

This variable standardizes total annual individual labor income
in all jobs, incl. bonuses, etc. for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `laborincome` only as an exact copy of `t_wage_total_year`. Resolve job coverage, compensation components, currency, scale, and annualization in `t_wage_total_year` before this derivation. Do not substitute a direct raw income variable or add wage, business, self-employment, or other income components in the `laborincome` block.

Template implementation:

```stata
gen laborincome = t_wage_total_year
label var laborincome "Total annual individual labor income in all jobs, incl. bonuses, etc."
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be numeric and must exclude source placeholder codes.
- `laborincome` and `t_wage_total_year` must have the same values, units, and missingness.
- Any issue with job coverage, compensation components, currency, scale, or annualization must be resolved in `t_wage_total_year`.

## Escalation triggers

- `t_wage_total_year` is unavailable or its construction is not cleared.
- A requirement would make `laborincome` differ from `t_wage_total_year`. Escalate the contract question instead of changing this derivation.

## Common mistakes

- Constructing `laborincome` directly from a raw income variable.
- Adding wage, business, self-employment, or other income components after copying `t_wage_total_year`.
- Changing the units, values, universe, or missingness during the copy.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
