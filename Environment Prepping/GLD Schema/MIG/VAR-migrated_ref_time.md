---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_ref_time
canonical_label: "Reference time applied to migration questions"
variable_name: migrated_ref_time
module_id: MOD-MIG
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_continuous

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
    - "reference"
    - "time"
    - "applied"
    - "migration"
    - "questions"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_ref_time` is the GLD variable for reference time applied to migration questions.

If migrated_ref_time = 5 means questions about migration refer to any migration in the last 5 years

## Conceptual intent

This variable standardizes reference time applied to migration questions for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Record the time window, in years, within which a qualifying migration must have occurred. Decimal values are valid when required by the survey definition; for example, `0.5` represents six months. Use code 99 only when the migration questions have no finite time window and cover lifetime or unrestricted migration.

Derive the value from the wording and routing of the migration questions. Do not infer it from the largest observed `migrated_years` value. If several migration questions use different periods, use the period that governs `migrated_binary` and document the questions that fall outside it.

Template implementation:

```stata
gen migrated_ref_time = .
label var migrated_ref_time "Reference time applied to migration questions (in years)"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Finite values may contain decimal years and must be greater than 0; code 99 denotes an unrestricted or lifetime reference period.
- The value must be constant within the survey unless the questionnaire documents different migration modules for separate groups.
- No finite `migrated_ref_time` may be shorter than a populated `migrated_years`, apart from a documented boundary or rounding rule.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- Different migration questions use incompatible reference periods and no single period governs `migrated_binary`.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Rounding a survey's fractional-year reference period to a whole year.
- Using 99 for an unknown reference period rather than only for an explicitly unrestricted or lifetime period.
- Inferring the period from observed migration durations instead of the questionnaire.
- Filling observations outside the applicable questionnaire universe.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Clarified decimal-year and unrestricted reference periods | GLD Team |
| 2026-09-24 | 0.2     | Added questionnaire-based period and cross-variable checks | GLADA knowledge audit |
