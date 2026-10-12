---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-njobs
canonical_label: "Total number of jobs"
variable_name: njobs
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_continuous

# --- Allowed output values ---
value_codes: null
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

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "total"
    - "number"
    - "jobs"
  typical_section_names:
    - "Labour"
---

## Definition

`njobs` is the GLD variable for total number of jobs.

This count supports total labour measures. The reference window must be documented, all jobs must be included, and the same job must not be counted in both the seven-day and 12-month modules.

## Conceptual intent

This variable standardizes total number of jobs for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Use a direct count of distinct jobs when the source provides one for the intended reference window. Otherwise, count distinct job records or job indicators only after matching job identities across the seven-day and 12-month modules.

Count each job once. A primary-job record, a secondary-job record, and an other-jobs aggregate can overlap across modules. Do not add seven-day and annual counts. Use questionnaire routing to distinguish no job from a missing count.

Template implementation:

```stata
gen njobs = .
label var njobs "Total number of jobs"
```

## Consistency checks

- Apply the labour-module age universe before constructing this variable.
- The population and missingness of this variable must follow the questionnaire universe and skip pattern.
- Populated values must be nonnegative integers and must exclude source placeholder codes.
- A populated secondary-job block should usually imply at least two jobs in the matching reference window.
- A populated other-jobs block should usually imply at least three jobs in the matching reference window.
- Compare the count with primary, secondary, and other-job routing.
- Confirm that the reference window used for the count is documented.

## Escalation triggers

- Job identities cannot be matched across seven-day and annual modules.
- The source gives activities, employers, or work spells but does not identify distinct jobs.
- A direct job count conflicts with the detailed job blocks.
- The reference window for the count is not clear.

## Common mistakes

- Adding seven-day and annual job counts.
- Counting the same job once in each module.
- Treating every work spell or income source as a separate job.
- Setting missing counts to zero without routing evidence.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added construction and validation guidance | GLADA knowledge audit |
