---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-occup_isco_2_year
canonical_label: "ISCO code of the classification, secondary job (12 month ref period)"
variable_name: occup_isco_2_year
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
  - VAR-occup_orig_2_year
derives_to:
  - VAR-occup_2_year

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus_year
    condition: "Populate this job variable only in the employed universe defined by lstatus_year = 1."
  - variable_id: VAR-isco_version
    condition: "Populate isco_version whenever this variable contains an ISCO code."

# --- Cross-references ---
rules: []
exceptions: []
external_standards:
  - "International Labour Organization International Standard Classification of Occupations (ISCO), using the revision declared in isco_version"

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "isco"
    - "occupation code"
    - "ISCO classification"
    - "what kind of work do you do"
    - "main tasks and duties"
    - "job title"
  typical_section_names:
    - "Labour"
---

## Definition

`occup_isco_2_year` is the GLD variable for isco code of the classification, secondary job (12 month ref period).

See occup_isco

## Conceptual intent

This variable standardizes isco code of the classification, secondary job (12 month ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve a valid source ISCO code when its revision is known. When only `occup_orig_2_year` is available, construct `occup_isco_2_year` only if the original classification can be mapped defensibly to at least two-digit ISCO. Populate `isco_version` with the revision used and validate the code against that revision.

For ISCO-88 and ISCO-08, store codes as four-character strings. Pad less detailed valid groups with trailing zeros and preserve meaningful leading zeros. Document the source classification depth separately because the padded value alone does not identify whether the source supplied two, three, or four digits.

When `occup_orig_2_year` cannot be mapped to at least two-digit ISCO, including when it supports only an ISCO major group, leave `occup_isco_2_year` missing. Map `occup_orig_2_year` directly to `occup_2_year` only when it can be mapped defensibly to the ten GLD occupational categories. An unspecified or nonclassifiable code must not be stored as `occup_isco_2_year`.

Occupation describes the person's kind of work, job title, tasks, and duties. Do not classify the economic activity of the employer, enterprise, or company as occupation.

Template implementation:

```stata
gen occup_isco_2_year = ""
label var occup_isco_2_year "ISCO code of secondary job 12 month recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- For ISCO-88 and ISCO-08, every populated value must contain exactly four numeric characters and represent at least a two-digit ISCO mapping.
- Every populated value must belong to the classification universe declared in `isco_version`.
- When `occup_isco_2_year` is populated, `isco_version` must be populated.
- `occup_2_year` must agree with the ISCO major group: leading digits 1-9 map to matching codes 1-9, while leading digit 0 maps to code 10. A valid `occup_isco_2_year` must not derive `occup_2_year = 99`.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original occupation classification cannot be mapped defensibly to at least two-digit ISCO.
- The ISCO revision is unknown or the code cannot be validated against the declared revision.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Constructing `occup_isco_2_year` from an original classification that cannot support at least a two-digit ISCO mapping.
- Creating `occup_isco_2_year` from a one-digit major group instead of mapping directly to `occup_2_year`.
- Dropping meaningful leading zeros or failing to pad a supported broad group to four characters.
- Treating an unspecified or nonclassifiable occupation as a valid ISCO code.
- Classifying the employer's economic activity instead of the person's work, tasks, and duties.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Documented ISCO version, depth, formatting, and concordance rules | GLD Team |
