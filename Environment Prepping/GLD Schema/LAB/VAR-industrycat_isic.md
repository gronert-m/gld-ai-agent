---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-industrycat_isic
canonical_label: "ISIC code of the classification, primary job (7-day ref period)"
variable_name: industrycat_isic
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: derived_preferred
data_type: string

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-industry_orig
derives_to:
  - VAR-industrycat10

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
    - "isic"
    - "code"
    - "classification"
    - "primary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`industrycat_isic` is the GLD variable for isic code of the classification,
primary job (7-day ref period).

Code of ISIC - 4 for example is Q - Human health and social work activities 86 Human health activities 861 8610 Hospital activities 8620 Medical dental practice activities The four options would be coded as "Q", 8600, 8610, 8620 respectively.

## Conceptual intent

This variable standardizes isic code of the classification,
primary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve a source ISIC code when available. When only `industry_orig` is available, construct `industrycat_isic` only if the original classification can be mapped defensibly to at least a two-digit ISIC code or to an ISIC section letter. Record the ISIC version used.

Store section-level classifications as their ISIC letter. For numeric classifications, store the code as a string at the longest available ISIC depth, padding trailing digits with zeros where the source supplies a less detailed level. When `industry_orig` cannot be mapped to at least two-digit ISIC or a section letter, leave `industrycat_isic` missing and assess whether it can instead map directly to all ten categories in `industrycat10`.

Template implementation:

```stata
gen industrycat_isic = ""
replace industrycat_isic = "" if lstatus != 1
label var industrycat_isic "ISIC code of primary job 7 day recall"
```

## Consistency checks

- Populated values must be stored as strings and preserve leading zeros and ISIC section letters.
- A populated `industrycat_isic` must represent at least a two-digit ISIC mapping or an ISIC section letter and must support the corresponding `industrycat10` value.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original industry classification cannot be mapped defensibly to at least a two-digit ISIC code or an ISIC section letter.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Constructing `industrycat_isic` from an original classification that cannot support at least a two-digit ISIC mapping or an ISIC section letter.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
