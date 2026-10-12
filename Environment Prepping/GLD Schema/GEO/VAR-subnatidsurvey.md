---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-subnatidsurvey
canonical_label: "Lowest level of Subnational ID"
variable_name: subnatidsurvey
module_id: MOD-GEO
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: string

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
    - "lowest"
    - "level"
    - "subnational"
  typical_section_names:
    - "Geography"
---

## Definition

`subnatidsurvey` is the GLD variable for lowest level of subnational id.

subnatidsurvey is a string variable that refers to the lowest level of the administrative level at which the survey is representative. In most cases this will be equal to “subnatid1” or “subnatid2”. However, in some cases the lowest level is classified in terms of urban, rural or any other regional categorization cannot be mapped to subnatids. The variable would contain survey representation at lowest level irrespective of its mapping to subnatids.

## Conceptual intent

This variable standardizes lowest level of subnational id for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Use survey-design documentation to identify the lowest level at which estimates are representative. Do not infer representativeness merely because a geography or sampling field exists.

When the design establishes representation at an intersection such as province by urban/rural, construct the string from documented components. For example, route the documented urban code to a literal `" urban"` suffix and the documented rural code to a literal `" rural"` suffix, then concatenate that suffix to the province string. This is a reviewed multi-question construction: the source codes and design basis must be explicit, and no generic decode or assumed urban/rural coding is allowed.

Template implementation:

```stata
gen str subnatidsurvey = ""
label var subnatidsurvey "Administrative level at which survey is representative"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- A multi-dimension label must use documented response codes and must be supported by evidence that the survey is representative at their intersection.
- The official province-by-urban/rural form is `subnatid1` followed by the text `urban` or `rural`, for example `"1 - Province A urban"`.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Geography components exist, but the sample design does not establish representation at their intersection.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Concatenating a numeric urban/rural code directly to the province name instead of routing it to the documented text label.
- Assuming a universal numeric encoding for urban and rural.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-28 | 0.1     | Documented the official province-by-urban/rural construction and its design-evidence requirement | GLD Team |
