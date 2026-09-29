---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-empstat
canonical_label: "Employment status, primary job, 7-day reference period"
variable_name: empstat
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

Set `empstat` to missing outside the employed universe:

```stata
gen byte empstat = .
replace empstat = . if lstatus != 1
label define lblempstat 1 "Paid employee" 2 "Non-paid employee" \
    3 "Employer" 4 "Self-employed" \
    5 "Other, workers not classifiable by status"
label values empstat lblempstat
```

Use code 5 only for a genuine populated category that cannot be classified as codes 1 through 4. Do not use it for missing, unknown, refused, or not-applicable responses.

Map every apprentice to code 2, "Non-paid employee," as required by the GLD Labor manual. Do not merge apprentices into a broader intern or trainee rule. Interns and trainees who are not documented as apprentices remain evidence-dependent: classify them from the questionnaire's employment relationship and payment evidence rather than their title alone.

Use code 2 only for contributing family workers and other non-paid workers within a household enterprise. Do not use code 5 solely because compensation is unknown. Reserve code 5 for genuinely structurally ambiguous work arrangements that cannot be classified as employee, contributing family worker, employer, or self-employed.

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
- Every documented apprentice must map to code 2; interns and trainees who are not apprentices require separate employment-relationship evidence.
- Primary-, secondary-, seven-day-, and annual-reference variables must not be substituted for one another.

## Escalation triggers

- `empstat` is populated for unemployed people or people outside the labour force.
- A material share of employed individuals has missing `empstat`, and the questionnaire or skip pattern does not explain the gap.
- The source categories combine paid employees, employers, or self-employed workers in a way that prevents the five-category mapping.
- The source combines apprentices with interns or trainees and provides no evidence that separates the required apprentice mapping.
- The survey has multiple jobs but does not identify which job should be treated as primary.
- Seven-day and 12-month job-status responses cannot be distinguished in the source data.

## Common mistakes

- Populating `empstat` for the full working-age population rather than employed individuals only.
- Treating unpaid family workers as missing instead of code 2.
- Using code 5 as a generic missing-value category.
- Classifying interns as code 5 merely because payment information is unavailable.
- Mapping an apprentice to paid employee or other instead of code 2.
- Treating every intern or trainee as an apprentice without documentary evidence.
- Mapping an employer to self-employed without checking whether the person employs other workers.
- Filling the primary-job variable using secondary-job information.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-28 | 0.1     | Added the official apprentice-to-non-paid-employee rule and separated it from evidence-dependent intern/trainee treatment | GLD Team |
