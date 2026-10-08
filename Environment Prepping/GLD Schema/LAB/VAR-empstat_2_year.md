---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-empstat_2_year
canonical_label: "Employment status, secondary job (12-mon ref period)"
variable_name: empstat_2_year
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
  - variable_id: VAR-lstatus_year
    condition: "Populate this job variable only in the employed universe defined by lstatus_year = 1."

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
    - "past 12 months"
    - "last year"
    - "employee"
    - "employer"
    - "self-employed"
    - "unpaid family worker"
  typical_section_names:
    - "Employment"
    - "Secondary job"
    - "Annual employment"
    - "Labour force"
---

## Definition

`empstat_2_year` records status in employment for the individual's secondary job under the 12-month reference-period framework. It is populated only for people in the annual employed universe who meet an annual secondary-job trigger and receive an annual secondary-job status question.

## Conceptual intent

The variable distinguishes paid employees, non-paid employees, employers, self-employed workers, and workers who cannot be classified by status. It describes the annual secondary job. It does not describe the annual primary job or a seven-day job.

## Construction notes

Require both an explicit annual secondary-job or additional-job trigger and a status-in-employment question tied to that job during the 12-month reference period. `lstatus_year = 1` alone is not a secondary-job trigger. If the annual trigger or the annual secondary-job status source is absent, leave `empstat_2_year` missing. Do not copy or carry forward `empstat_2`.

Confirm the source variable name, question ID, wording, routing, raw variable label, value labels, observed categories, category counts when supplied, and respondent universe. Preserve original-language labels and record an available English translation. Treat supplied counts as unweighted unless the documentation says otherwise. Use the category meanings supported by the questionnaire and labels. Do not infer a mapping from raw numeric codes. If labels and questionnaire wording conflict, use the meaning supported by the questionnaire or codebook, document the conflict, and check the affected cases.

Map the source categories to these five codes:

- 1 `Paid employee`: a source category that identifies a paid employee or another employee relationship that is consistent with the target definition. An apprentice, a trainee, or an intern follows the payment rule below.
- 2 `Non-paid employee`: a documented non-paid employee arrangement. This can include contributing family workers when the questionnaire or source labels treat them as part of that category.
- 3 `Employer`: a self-employed person who employs at least one other worker, when the source evidence identifies hired employees.
- 4 `Self-employed`: an own-account worker who does not employ other workers.
- 5 `Other, workers not classifiable by status`: a genuine populated work arrangement that cannot be assigned to codes 1 through 4.

Use the payment evidence for the same job to code an apprentice, a trainee, or an intern. Payment evidence is the questionnaire's payment or wage question, a pay category, or an answer option that says paid or unpaid. A paid apprentice, trainee, or intern is code 1, "Paid employee." An unpaid apprentice, trainee, or intern is code 2, "Non-paid employee." When the source says only apprentice, trainee, or intern and gives no payment evidence, leave `empstat_2_year` missing. Do not use code 2 or code 5 for that case.

This rule is the owner's approved decision of 2026-10-08. It overrides the apprentice rule of the GLD Labor manual, which maps every apprentice to code 2. Approved decisions rank above the official manuals (see "Where the rules come from" in the README.md of the GLD Schema). Owner, 2026-10-08: "paid apprentices and trainees should be paid employees" and "unpaid is code 2 obviously. If just saying apprentice, then we should leave that missing".

Apply a conditional correction only when the supporting variable covers the same annual secondary job. Use a job-specific count of hired employees to distinguish code 3 from code 4. Do not treat establishment size, household workers, partners, or people supervised as hired employees without source support. Use incorporation status only when the questionnaire or codebook explains how it changes status. Use payment and family-worker evidence according to the questionnaire and source status labels. A paid, unpaid, unknown-pay, or family-worker response does not establish code 1 or code 2 by itself. The payment rule above is the exception for an apprentice, a trainee, or an intern.

When the source category needs a correction but the supporting evidence is absent, keep the mapping best supported by the status question and flag the decision for review. Do not invent a correction. Do not use a primary job or seven-day job to fill the annual secondary-job value.

Keep nonresponse, unknown, refused, not stated, out-of-universe, and not-applicable responses missing. Use code 5 only for a real work-status category. Review every observed source category so that excluded and missing categories are not silently omitted.

Template implementation:

```stata
gen byte empstat_2_year = .
label var empstat_2_year "Employment status during past week secondary job 12 month recall"
label define lblempstat_year 1 "Paid employee" 2 "Non-paid employee" 3 "Employer" 4 "Self-employed" 5 "Other, workers not classifiable by status"
label values empstat_2_year lblempstat_year
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5.
- Apply the labour-module age universe before constructing this variable.
- A populated value requires `lstatus_year = 1`, a positive annual secondary-job trigger, and an annual secondary-job status response.
- The population and missingness must follow the annual secondary-job questionnaire universe and skip pattern.
- Conditional evidence must refer to the same annual secondary job.
- Each observed source category must have a documented mapping or a documented reason for remaining missing.
- An apprentice, trainee, or intern is code 1 with evidence of pay, code 2 with evidence of no pay, and missing with no payment evidence.

## Escalation triggers

- Annual employment is identified, but the survey provides no annual secondary-job trigger.
- An annual trigger identifies a secondary job, but no annual secondary-job status question is available.
- Raw labels, value labels, and questionnaire wording conflict.
- The source does not distinguish the annual primary job from the annual secondary job or the annual family from the seven-day family.
- An employer, self-employed, paid-employee, or family-worker correction depends on evidence that is absent or has a different job scope.
- An apprentice, trainee, or intern category has no payment evidence, so its values stay missing.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Treating `lstatus_year = 1` as proof that the person has an annual secondary job.
- Filling `empstat_2_year` from a primary job or seven-day job.
- Inferring category meanings from raw numeric codes.
- Using incorporation, payment, family-worker, or worker-count evidence from another job or reference period.
- Using code 5 for unknown, refused, or not-applicable responses.
- Mapping every apprentice to code 2 from the title alone, without payment evidence.
- Mapping a paid apprentice, trainee, or intern to code 2, or an unpaid one to code 1.
- Giving code 2 or code 5 to an apprentice, trainee, or intern with no payment evidence, in place of a missing value.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added annual secondary-job evidence, mapping, correction, and missing-value rules | GLADA knowledge audit |
| 2026-10-08 | 0.2     | Added the owner's payment rule for apprentices, trainees, and interns (code 1 when paid, code 2 when unpaid, missing with no payment evidence). It overrides the apprentice rule of the GLD Labor manual (every apprentice to code 2) | Owner decision |
