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

Use the payment evidence for the same job to code an apprentice, a trainee, or an intern. Payment evidence is the questionnaire's payment or wage question, a pay category, or an answer option that says paid or unpaid. A paid apprentice, trainee, or intern is code 1, "Paid employee." An unpaid apprentice, trainee, or intern is code 2, "Non-paid employee." When the source says only apprentice, trainee, or intern and gives no payment evidence, leave `empstat` missing. Do not use code 2 or code 5 for that case.

This rule is the owner's approved decision of 2026-10-08. It overrides the apprentice rule of the GLD Labor manual, which maps every apprentice to code 2. Approved decisions rank above the official manuals (see "Where the rules come from" in the README.md of the GLD Schema). Owner, 2026-10-08: "paid apprentices and trainees should be paid employees" and "unpaid is code 2 obviously. If just saying apprentice, then we should leave that missing".

Use code 2 only for contributing family workers, other non-paid workers within a household enterprise, and unpaid apprentices, trainees, and interns. Do not use code 5 solely because compensation is unknown. Reserve code 5 for genuinely structurally ambiguous work arrangements that cannot be classified as employee, contributing family worker, employer, or self-employed.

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
- An apprentice, trainee, or intern is code 1 with evidence of pay, code 2 with evidence of no pay, and missing with no payment evidence.
- Primary-, secondary-, seven-day-, and annual-reference variables must not be substituted for one another.

## Escalation triggers

- `empstat` is populated for unemployed people or people outside the labour force.
- A material share of employed individuals has missing `empstat`, and the questionnaire or skip pattern does not explain the gap.
- The source categories combine paid employees, employers, or self-employed workers in a way that prevents the five-category mapping.
- An apprentice, trainee, or intern category has no payment evidence, so its values stay missing.
- The survey has multiple jobs but does not identify which job should be treated as primary.
- Seven-day and 12-month job-status responses cannot be distinguished in the source data.

## Common mistakes

- Populating `empstat` for the full working-age population rather than employed individuals only.
- Treating unpaid family workers as missing instead of code 2.
- Using code 5 as a generic missing-value category.
- Mapping every apprentice to code 2 from the title alone, without payment evidence.
- Mapping a paid apprentice, trainee, or intern to code 2, or an unpaid one to code 1.
- Giving code 2 or code 5 to an apprentice, trainee, or intern with no payment evidence, in place of a missing value.
- Mapping an employer to self-employed without checking whether the person employs other workers.
- Filling the primary-job variable using secondary-job information.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-28 | 0.1     | Added the official apprentice-to-non-paid-employee rule and separated it from evidence-dependent intern/trainee treatment | GLD Team |
| 2026-10-08 | 0.1     | Replaced the apprentice rule of the GLD Labor manual (every apprentice to code 2, added on 2026-09-28) with the owner's payment rule: a paid apprentice, trainee, or intern is code 1, an unpaid one is code 2, and one with no payment evidence is missing | Owner decision |
