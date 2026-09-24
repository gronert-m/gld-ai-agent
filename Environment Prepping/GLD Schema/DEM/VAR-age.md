---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-age
canonical_label: "Age in years"
variable_name: age
module_id: MOD-DEM
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_integer

# --- Allowed output values ---
value_codes: null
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
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "years"
  typical_section_names:
    - "Demography"
---

## Definition

`age` is the GLD variable for age in years.

## Conceptual intent

This variable standardizes age in years for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Use a source variable that records age in completed years when one is available. Confirm whether the source is an exact age or an age group and whether special values represent infants, unknown age, or nonresponse. Preserve an exact reported age in years.

An age group does not identify one exact age. Do not copy its category code or midpoint into `age` as though it were observed age. If age groups are the only source, use a point value only under an approved and documented imputation rule. Declare the imputation and its assumptions in the variable card; otherwise leave `age` missing and flag the gap.

Use an age calculated from dates only when the source documentation or retained date fields support the calculation and its interview reference date. Keep source placeholder and unknown values missing. Do not infer age from school level, marital status, labour-force routing, household relationship, or another proxy.

Template implementation:

```stata
gen age = .
label var age "Individual age"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Populated values must be whole years and must be nonnegative.
- A date-based construction must use the documented interview reference date and must agree with a retained reported age when both exist.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The source provides only age groups or an age unit that cannot be converted to years without an unsupported assumption.
- Reported age and a supported date-based age conflict and the source documentation does not identify which is authoritative.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Replacing an age group with a midpoint and presenting it as exact age.
- Inferring age from education, work, marital status, or household relationship.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added exact-age evidence, declared-imputation, unit, and proxy safeguards | GLADA knowledge audit |
