---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-empstat_2
canonical_label: "Employment status, secondary job (7-day ref period)"
variable_name: empstat_2
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Paid Employee"
  - value: 2
    label: "Non-Paid Employee"
  - value: 3
    label: "Employer"
  - value: 4
    label: "Self-employed"
  - value: 5
    label: "Other, workers not classifiable by status"
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to: []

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
    - "employment"
    - "status"
    - "secondary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`empstat_2` is the GLD variable for employment status,
secondary job (7-day ref period).

## Conceptual intent

This variable standardizes employment status,
secondary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Map the source survey's secondary-job status-in-employment categories to the five GLD codes. Require an explicit secondary-job trigger and evidence tied to that job; do not copy the primary-job status.

Map every apprentice to code 2, "Non-Paid Employee," as required by the GLD Labor manual. Do not merge apprentices into a broader intern or trainee rule. Interns and trainees who are not documented as apprentices remain evidence-dependent: classify them from the questionnaire's employment relationship and payment evidence rather than their title alone.

Use code 5 only for a genuine populated work arrangement that cannot be classified as codes 1 through 4. Keep unknown, refused, not-applicable, and nonresponse values missing.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte empstat_2 = .
label var empstat_2 "Employment status during past week secondary job 7 day recall"
label values empstat_2 lblempstat
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- Require an observed secondary job and status evidence tied to that job.
- Every documented apprentice must map to code 2; interns and trainees who are not apprentices require separate employment-relationship evidence.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The source combines apprentices with interns or trainees and provides no evidence that separates the required apprentice mapping.
- A secondary job exists but its status cannot be distinguished from primary-job or annual-period status.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Mapping an apprentice to paid employee or other instead of code 2.
- Treating every intern or trainee as an apprentice without documentary evidence.
- Using code 5 for unknown, refused, not-applicable, or missing responses.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-28 | 0.1     | Added the official apprentice-to-non-paid-employee rule and secondary-job safeguards | GLD Team |
