---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-isco_version
canonical_label: "Version of ISCO used"
variable_name: isco_version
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
  - value: "isco_1968"
    label: "ISCO-68"
  - value: "isco_1988"
    label: "ISCO-88"
  - value: "isco_2008"
    label: "ISCO-08"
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
    - "isco"
    - "used"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`isco_version` is the GLD variable for version of isco used.

## Conceptual intent

This variable standardizes version of isco used for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Populate `isco_version` with the ISCO revision used to construct any of `occup_isco`, `occup_isco_2`, `occup_isco_year`, or `occup_isco_2_year`. Use one documented revision identifier consistently across the survey.

Use exactly one supported token: `isco_1968`, `isco_1988`, or `isco_2008`. Use source documentation, an official code list, or a documented crosswalk as primary evidence. Inspect the full observed source code set and test leading-zero, trailing-zero, and broader-digit interpretations against the candidate revision. A one-digit source may support a broad `occup*` variable, but it cannot by itself populate `occup_isco*` or establish `isco_version`.

If all four `occup_isco*` variables are entirely missing, `isco_version` must also be missing. Conversely, if any of the four variables contains a code, `isco_version` must be populated. Escalate when different occupation variables use different ISCO revisions because one `isco_version` value cannot represent multiple revisions.

Template implementation:

```stata
gen isco_version = ""
label var isco_version "Version of ISCO used"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Every populated value must be one of: `isco_1968`, `isco_1988`, `isco_2008`.
- `isco_version` must be populated if at least one of `occup_isco`, `occup_isco_2`, `occup_isco_year`, or `occup_isco_2_year` contains a code.
- `isco_version` must be missing when all four `occup_isco*` variables are entirely missing.
- The populated value must identify the revision used by every populated `occup_isco*` variable and must be invariant within the survey.
- Full-code-set validation must report unmatched source codes and the tested digit interpretation.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Different populated `occup_isco*` variables use different ISCO revisions.
- The candidate revision leaves unexplained source codes or requires an undocumented digit transformation.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Omitting `isco_1968` from the supported revisions.
- Inferring a revision from survey year or code width alone.
- Using a one-digit occupation source by itself to populate `occup_isco*` or `isco_version` rather than a broad `occup*` variable.
- Testing only a sample of observed source codes.
- Populating `isco_version` when all four `occup_isco*` variables are missing.
- Leaving `isco_version` missing when at least one `occup_isco*` variable is populated.
- Filling observations outside the applicable questionnaire universe.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added bidirectional consistency with occupation ISCO variables | GLD Team |
| 2026-09-24 | 0.2     | Added supported tokens and full-code-set evidence rules | GLADA knowledge audit |
