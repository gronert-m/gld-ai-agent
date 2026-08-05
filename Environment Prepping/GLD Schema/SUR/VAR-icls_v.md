---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-icls_v
canonical_label: "Version of the ICLS followed"
variable_name: icls_v
module_id: MOD-SUR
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
    - "version"
    - "icls"
    - "followed"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`icls_v` is the GLD variable for version of the icls followed.

Defines the labor force definitions used according to the rules set out by the nth International Conference of Labour Statisticians.

## Conceptual intent

This variable standardizes version of the icls followed for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Populate `icls_v` with the ICLS resolution used to construct `lstatus` or `lstatus_year`. Determine the applicable standard from the questionnaire wording, flow, survey report, and treatment of own-use production and temporary absence.

If both `lstatus` and `lstatus_year` are entirely missing, `icls_v` must also be missing. Conversely, if either labour-status variable is populated, `icls_v` must be populated and invariant within the survey.

Template implementation:

```stata
gen icls_v = "ICLS-[##]"
label var icls_v "ICLS version underlying questionnaire questions"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- `icls_v` must be populated when either `lstatus` or `lstatus_year` is populated.
- `icls_v` must be missing when both labour-status variables are entirely missing.
- The populated value must be invariant within the survey.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire and survey documentation do not support a defensible ICLS determination.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Populating `icls_v` when both labour-status variables are missing.
- Leaving `icls_v` missing when either labour-status variable is populated.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added bidirectional consistency with labour-status variables | GLD Team |
