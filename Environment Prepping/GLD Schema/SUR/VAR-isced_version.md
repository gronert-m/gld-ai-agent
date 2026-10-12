---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-isced_version
canonical_label: "Version of ISCED used"
variable_name: isced_version
module_id: MOD-SUR
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: string

# --- Allowed output values ---
value_codes:
  - value: "isced_1976"
    label: "ISCED 1976"
  - value: "isced_1997"
    label: "ISCED 1997"
  - value: "isced_2011"
    label: "ISCED 2011"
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
    - "isced"
    - "used"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`isced_version` identifies the ISCED revision used in `educat_isced`.

## Conceptual intent

This variable makes the meaning of three-digit `educat_isced` codes explicit.

## Construction notes

Use exactly one supported token: `isced_1976`, `isced_1997`, or `isced_2011`. Base the decision on a source statement, an official crosswalk, or the documented structure of the code list used to construct `educat_isced`. Survey year alone is not enough evidence.

Populate `isced_version` only when `educat_isced` contains valid codes. Use one value for the full survey. If the source contains national education codes without a defensible ISCED crosswalk, leave both the version claim and `educat_isced` missing.

Template implementation:

```stata
gen isced_version = ""
label var isced_version "Version of ISCED used for educat_isced"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Every populated value must be one of: `isced_1976`, `isced_1997`, `isced_2011`.
- The value must be invariant within the survey.
- `isced_version` must be populated if `educat_isced` is populated and must be blank when `educat_isced` is entirely missing.

## Escalation triggers

- The ISCED revision cannot be established from the source or crosswalk evidence.
- Populated education codes use more than one ISCED revision.

## Common mistakes

- Inferring the ISCED revision from survey year alone.
- Populating a version while `educat_isced` is empty.
- Using an unsupported spelling or token.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added supported tokens and evidence requirements | GLADA knowledge audit |
