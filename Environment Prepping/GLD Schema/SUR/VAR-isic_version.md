---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-isic_version
canonical_label: "Version of ISIC used"
variable_name: isic_version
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
  - value: "isic_2"
    label: "ISIC Revision 2"
  - value: "isic_3"
    label: "ISIC Revision 3"
  - value: "isic_3.1"
    label: "ISIC Revision 3.1"
  - value: "isic_4"
    label: "ISIC Revision 4"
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
    - "isic"
    - "used"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`isic_version` identifies the ISIC revision used in the harmonized `industrycat_isic*` variables.

## Conceptual intent

This variable makes the meaning of harmonized industry codes explicit across jobs and reference periods.

## Construction notes

Use exactly one supported token: `isic_2`, `isic_3`, `isic_3.1`, or `isic_4`. Use source documentation, an official code list, or a documented crosswalk as primary evidence.

Inspect the full observed source code set. Test leading-zero, trailing-zero, and broader-digit interpretations against the candidate revision. A good range match is supporting evidence, but code shape or survey year alone does not establish the revision. When a national classification is crosswalked, record the ISIC revision produced by the crosswalk.

Populate the version if any `industrycat_isic*` variable is populated. Leave it blank when all such variables are empty. Use one revision across main, secondary, and annual industry variables, or escalate the conflict.

Template implementation:

```stata
gen isic_version = ""
label var isic_version "Version of ISIC used"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Every populated value must be one of: `isic_2`, `isic_3`, `isic_3.1`, `isic_4`.
- The value must be invariant within the survey.
- The version must be populated if any `industrycat_isic*` variable is populated and blank when all are empty.
- Full-code-set validation must report unmatched source codes and the tested digit interpretation.

## Escalation triggers

- The candidate revision leaves unexplained source codes or requires an undocumented digit transformation.
- Populated industry variables use different ISIC revisions.

## Common mistakes

- Omitting `isic_2` from the supported revisions.
- Inferring a revision from survey year or code width alone.
- Testing only a sample of observed source codes.
- Populating a version when every harmonized ISIC variable is empty.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added supported tokens and full-code-set evidence rules | GLADA knowledge audit |
