---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-empstat_2
canonical_label: "Employment status, secondary job (7-day ref period)"
variable_name: empstat_2
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Paid employee"
  - value: 2
    label: "Non-paid employee"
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
    - "employment status"
    - "status in employment"
    - "second job"
    - "secondary job"
    - "additional job"
    - "employee"
    - "employer"
    - "self-employed"
    - "unpaid family worker"
  typical_section_names:
    - "Employment"
    - "Secondary job"
    - "Additional job"
    - "Labour force"
---

## Definition

`empstat_2` records status in employment for the individual's secondary job under the seven-day reference-period framework. It is populated only for employed people who meet the survey's secondary-job trigger and receive a secondary-job status question.

## Conceptual intent

The variable distinguishes paid employees, non-paid employees, employers, self-employed workers, and workers who cannot be classified by status. It describes the secondary job. It does not describe the primary job or the person independently of a job.

## Construction notes

Require an explicit secondary-job or additional-job trigger and a status-in-employment question tied to that job during the seven-day reference period. `lstatus = 1` alone is not a secondary-job trigger. If the trigger or the secondary-job status source is absent, leave `empstat_2` missing.

Confirm the source variable name, question ID, wording, routing, raw variable label, value labels, observed categories, category counts when supplied, and respondent universe. Preserve original-language labels and record an available English translation. Treat supplied counts as unweighted unless the documentation says otherwise. Use the category meanings supported by the questionnaire and labels. Do not infer a mapping from raw numeric codes. If labels and questionnaire wording conflict, use the meaning supported by the questionnaire or codebook, document the conflict, and check the affected cases.

Map the source categories to these five codes:

- 1 `Paid employee`: a source category that identifies a paid employee or another employee relationship that is consistent with the target definition. Map interns and trainees only when the questionnaire or source labels establish that relationship.
- 2 `Non-paid employee`: a documented non-paid employee arrangement. This can include contributing family workers when the questionnaire or source labels treat them as part of that category.
- 3 `Employer`: a self-employed person who employs at least one other worker, when the source evidence identifies hired employees.
- 4 `Self-employed`: an own-account worker who does not employ other workers.
- 5 `Other, workers not classifiable by status`: a genuine populated work arrangement that cannot be assigned to codes 1 through 4.

Apply a conditional correction only when the supporting variable covers the same secondary job and seven-day reference period. Use a job-specific count of hired employees to distinguish code 3 from code 4. Do not treat establishment size, household workers, partners, or people supervised as hired employees without source support. Use incorporation status only when the questionnaire or codebook explains how it changes status. Use payment and family-worker evidence according to the questionnaire and source status labels. A paid, unpaid, unknown-pay, or family-worker response does not establish code 1 or code 2 by itself.

When the source category needs a correction but the supporting evidence is absent, keep the mapping best supported by the status question and flag the decision for review. Do not invent a correction. Do not copy status from the primary job or an annual job.

Keep nonresponse, unknown, refused, not stated, out-of-universe, and not-applicable responses missing. Use code 5 only for a real work-status category. Review every observed source category so that excluded and missing categories are not silently omitted.

Template implementation:

```stata
gen byte empstat_2 = .
label var empstat_2 "Employment status during past week secondary job 7 day recall"
label define lblempstat 1 "Paid employee" 2 "Non-paid employee" 3 "Employer" 4 "Self-employed" 5 "Other, workers not classifiable by status"
label values empstat_2 lblempstat
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
- Apply the labour-module age universe before constructing this variable.
- A populated value requires `lstatus = 1`, a positive secondary-job trigger, and a secondary-job status response in the seven-day reference family.
- The population and missingness must follow the secondary-job questionnaire universe and skip pattern.
- Conditional evidence must refer to the same secondary job and seven-day reference period.
- Each observed source category must have a documented mapping or a documented reason for remaining missing.

## Escalation triggers

- The survey records employment but provides no secondary-job trigger.
- A trigger identifies a secondary job, but no secondary-job status question is available.
- Raw labels, value labels, and questionnaire wording conflict.
- The source does not distinguish the primary job from the secondary job or the seven-day family from the annual family.
- An employer, self-employed, paid-employee, or family-worker correction depends on evidence that is absent or has a different job scope.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Treating `lstatus = 1` as proof that the person has a secondary job.
- Filling `empstat_2` from primary-job or annual-job information.
- Inferring category meanings from raw numeric codes.
- Using incorporation, payment, family-worker, or worker-count evidence from another job or reference period.
- Using code 5 for unknown, refused, or not-applicable responses.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added secondary-job evidence, mapping, correction, and missing-value rules | GLADA knowledge audit |
