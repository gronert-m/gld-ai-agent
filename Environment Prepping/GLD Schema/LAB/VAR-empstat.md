---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-empstat
canonical_label: "Employment status, primary job, 7-day reference period"
variable_name: empstat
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
    condition: "The individual must be within the survey's labour-module age universe."
  - variable_id: VAR-lstatus
    condition: "Employment status applies only when lstatus = 1 (employed)."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "employment status"
    - "status in employment"
    - "employee"
    - "employer"
    - "self-employed"
    - "unpaid worker"
  typical_section_names:
    - "Employment"
    - "Main job"
    - "Primary job"
    - "Labour force"

# --- Benchmarks ---
benchmarks:
  - share_paid_employee
  - share_employer
  - share_self_employed
  - share_non_paid
---

## Definition

`empstat` records status in employment for the individual's primary job under the seven-day reference-period framework. It is populated only for individuals classified as employed in `lstatus`.

## Conceptual intent

The variable distinguishes the employment relationship of employed people: paid and unpaid employees, employers, self-employed workers, and workers who cannot be classified into those groups. It describes the primary job rather than the person independently of a job.

## Construction notes

Map the source survey's status-in-employment categories to the five GLD codes. Resolve the primary job using the survey's own main-job definition. Do not use a secondary or occasional job to fill `empstat` when primary-job information is missing.

Identify a source question about status in the primary job during the seven-day reference period. Confirm its source variable name, question ID, wording, routing, raw variable label, value labels, observed categories, category counts when supplied, and respondent universe. Preserve original-language labels and record an available English translation. Treat supplied counts as unweighted unless the documentation says otherwise. Use the category meanings supported by the questionnaire and labels. Do not infer a mapping from raw numeric codes. If labels and questionnaire wording conflict, use the meaning supported by the questionnaire or codebook, document the conflict, and check the affected cases.

Populate `empstat` only for people in the labour-module age universe who are employed under `lstatus = 1` and were asked the primary-job status question. A populated value must refer to that same primary job and seven-day reference period.

Set `empstat` to missing outside the employed universe:

```stata
gen byte empstat = .
replace empstat = . if lstatus != 1
label var empstat "Employment status during past week primary job 7 day recall"
label define lblempstat 1 "Paid employee" 2 "Non-paid employee" ///
    3 "Employer" 4 "Self-employed" ///
    5 "Other, workers not classifiable by status"
label values empstat lblempstat
```

Use code 5 only for a genuine populated category that cannot be classified as codes 1 through 4. Do not use it for missing, unknown, refused, or not-applicable responses.

Use code 1 when the questionnaire or source labels identify a paid employee or another employee relationship that is consistent with the target definition. Map interns, trainees, and similar workers to code 1 only when the source evidence establishes that relationship.

Use code 2 for documented non-paid employee arrangements. This can include contributing family workers when the questionnaire or source labels treat them as part of that category. Do not assign code 1 or code 2 from payment status, family relationship, or job title alone. Reserve code 5 for a genuine populated category that cannot be classified as employee, non-paid employee, employer, or self-employed.

Apply a conditional correction only when the supporting variable covers the same primary job and seven-day reference period:

- Use a job-specific count of hired employees to distinguish an employer from a self-employed worker. A count of all establishment workers, household members, partners, or people supervised does not by itself show that the person employs workers.
- Use incorporation status only when the questionnaire or codebook explains how it changes status in employment. Incorporation alone does not justify changing an employer or self-employed worker to a paid employee.
- Use payment evidence together with the questionnaire and source status labels. A paid or unpaid response supports a correction only when the documented employment arrangement matches code 1 or code 2.
- Use family-worker evidence according to the source classification. A contributing family worker can map to code 2 when the questionnaire or source labels treat that arrangement as non-paid employment. Family relationship alone does not establish the code.

When the source category needs one of these corrections but the supporting evidence is absent, keep the mapping best supported by the status question and flag the decision for review. Do not invent the correction. Leave the value missing when no source meaning supports any of the five GLD categories.

Keep source unknown, refused, not stated, out-of-universe, and not-applicable responses missing. Review every observed source category so that excluded and missing categories are not silently omitted.

The same conceptual mapping should be reused for the related variables:

- `empstat_2`: secondary job, seven-day reference period.
- `empstat_year`: primary job, 12-month reference period.
- `empstat_2_year`: secondary job, 12-month reference period.

Their job scope and reference period must remain distinct even when they share the same value codes.

## Consistency checks

- Every populated value must be an integer from 1 through 5.
- `empstat` must be missing when `lstatus` is 2 (unemployed) or 3 (outside the labour force).
- `empstat` must be missing below `minlaborage`.
- A populated `empstat` requires `lstatus = 1`.
- A populated `empstat` must be supported by the primary-job status question and its documented seven-day universe.
- Conditional evidence must refer to the same primary job and seven-day reference period.
- Each observed source category must have a documented mapping or a documented reason for remaining missing.
- Primary-, secondary-, seven-day-, and annual-reference variables must not be substituted for one another.

## Escalation triggers

- `empstat` is populated for unemployed people or people outside the labour force.
- A material share of employed individuals has missing `empstat`, and the questionnaire or skip pattern does not explain the gap.
- The source categories combine paid employees, employers, or self-employed workers in a way that prevents the five-category mapping.
- The survey has multiple jobs but does not identify which job should be treated as primary.
- Seven-day and 12-month job-status responses cannot be distinguished in the source data.
- Raw labels, value labels, and questionnaire wording conflict.
- An employer, self-employed, paid-employee, or family-worker correction depends on evidence that is absent or has a different job scope.

## Common mistakes

- Populating `empstat` for the full working-age population rather than employed individuals only.
- Ignoring a documented non-paid employee arrangement, including a contributing family worker category when the source treats it that way.
- Using code 5 as a generic missing-value category.
- Classifying interns or trainees from the job title without checking the source employment relationship.
- Mapping an employer to self-employed without checking whether the person employs other workers.
- Inferring category meanings from raw numeric codes.
- Using incorporation, payment, family-worker, or worker-count evidence from another job or reference period.
- Filling the primary-job variable using secondary-job information.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added source-evidence, universe, conditional-correction, and missing-value rules | GLADA knowledge audit |
