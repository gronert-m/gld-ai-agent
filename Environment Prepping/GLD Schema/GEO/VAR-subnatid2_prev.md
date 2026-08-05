---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-subnatid2_prev
canonical_label: "Subnatid previous - [ith] level"
variable_name: subnatid2_prev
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
    - "subnatid"
    - "previous"
    - "level"
  typical_section_names:
    - "Geography"
---

## Definition

`subnatid2_prev` is a reserved field that remains missing.

## Conceptual intent

This variable standardizes subnatid previous - [ith] level for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Do not populate `subnatid2_prev`. If evidence indicates that second-level geographic boundaries or classifications changed relative to a prior survey, report the evidence for review and document it outside this variable.

Template implementation:

```stata
gen subnatid2_prev = ""
label var subnatid2_prev "Classification used for subnatid2 from previous survey"
```

## Consistency checks

- `subnatid2_prev` must be entirely missing.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Evidence indicates a boundary or classification change relative to a prior survey; report it for review without populating this variable.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Populating `subnatid2_prev` to encode a prior classification.
- Silently ignoring evidence of changed boundaries or classifications instead of reporting it for review.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Reserved field as missing; boundary changes are reported for review | GLD Team |
