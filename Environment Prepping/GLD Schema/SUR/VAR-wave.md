---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-wave
canonical_label: "Wave of the survey (e.g., Q1 for quarter 1)"
variable_name: wave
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
    - "wave"
    - "survey"
    - "quarter"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`wave` is the GLD variable for wave of the survey (e.g., q1 for quarter 1).

## Conceptual intent

This variable standardizes wave of the survey (e.g., q1 for quarter 1) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map the corresponding source-survey information to the GLD definition. Preserve the documented universe and do not infer values from unrelated variables.

Template implementation:

```stata
gen wave = ""
label var wave "Survey wave"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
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
