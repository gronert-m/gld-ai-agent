---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-lstatus_year
canonical_label: "Labor status (12-mon ref period)"
variable_name: lstatus_year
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
    label: "Employed"
  - value: 2
    label: "Unemployed"
  - value: 3
    label: "Not-in-labor force"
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
  - variable_id: VAR-icls_v
    condition: "Populate icls_v with the ICLS definition used whenever lstatus_year is populated."

# --- Cross-references ---
rules: []
exceptions: []
external_standards:
  - "International Conference of Labour Statisticians resolution declared in icls_v"

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "worked during the last twelve months"
    - "had a job or business during the last year"
    - "looked for work during the last twelve months"
    - "available to start work"
  typical_section_names:
    - "Labour"
---

## Definition

`lstatus_year` is the GLD variable for labor status (12-mon ref period).

Entering the subsection for the 12 month recall. The GMD guidelines state that: This section must be filled only for those individuals who responded to labor questions with a reference period of 12 months, regardless of whether they responded to questions with a reference period of the last 7 days.

## Conceptual intent

This variable standardizes labor status (12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Construct `lstatus_year` only when the questionnaire defines an explicit annual labour-status concept. Valid concepts include employment during the last 12 months, usual activity status over the last 12 months, or another documented annual status that maps to the GLD categories. A weak statement that the person worked at some time during the year is not sufficient unless the questionnaire defines that statement as its annual employment concept.

Prefer the questionnaire elements that define annual work, annual job search, and annual availability over a direct annual labour-status variable. Both routes use raw survey variables rather than another canonical GLD variable, so `lstatus_year` is atomic. The component route is preferred because it makes the classification auditable.

Assign code 1 only according to the source's documented annual employment or usual-status definition. Among people with no annual employment under that definition, assign codes 2 and 3 only when annual job-search and availability information supports the distinction between unemployment and being outside the labour force. Apply the ICLS resolution declared in `icls_v`.

Many surveys identify only whether a person worked during the year. When the source cannot distinguish unemployment from outside the labour force among nonworkers, assign code 1 to established workers and leave `lstatus_year` missing for nonworkers. Do not force the combined nonworker group into code 2 or code 3.

When all three states can be supported, identify employment first, unemployment among the remainder, and outside the labour force last. If the source also contains a direct annual labour-status variable, map it independently to the same codes and compare it with the component-built result. Escalate if any harmonized group has more than 10 disagreements.

Do not derive `lstatus_year` from seven-day `lstatus`. Do not use `potential_lf_year`, `nlfreason_year`, or annual unemployment-duration variables to assign `lstatus_year`. These variables depend on the completed annual status decision, so using them as status inputs creates circular derivations.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte lstatus_year = .
replace lstatus_year = . if age < minlaborage & !missing(age)
label var lstatus_year "Labor status during last year"
la de lbllstatus_year 1 "Employed" 2 "Unemployed" 3 "Non-LF"
label values lstatus_year lbllstatus_year
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3.
- Apply the labour-module age universe before constructing this variable.
- `icls_v` must be populated and identify the employment definition used whenever `lstatus_year` is populated.
- Codes 2 and 3 may be populated only when the source supports their distinction for the annual reference period.
- Every populated value must be supported by an explicit annual labour-status concept.
- Seven-day `lstatus` and annual dependent variables must not be inputs to `lstatus_year`.
- When a direct source labour-status variable exists, compare it with the component-built result and escalate if any harmonized group has more than 10 disagreements.
- Annual employment and job variables apply to code 1; annual unemployment-duration variables apply to code 2; `nlfreason_year` and `potential_lf_year` apply to code 3.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Nonworkers cannot be separated into unemployed and outside-the-labour-force groups; leave their `lstatus_year` values missing rather than forcing codes 2 or 3.
- The annual source evidence shows only isolated retrospective work and does not define an annual employment or usual-status concept.
- The component-built result and an independently mapped direct annual labour-status variable disagree for more than 10 records in any harmonized group.
- The applicable ICLS resolution cannot be determined.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Copying a direct annual labour-status variable without reconstructing and documenting the underlying work, search, and availability logic.
- Assigning all annual nonworkers to code 2 or code 3 when the source cannot distinguish those states.
- Using `potential_lf_year`, `nlfreason_year`, or unemployment duration to construct annual labour status.
- Inferring annual status from the seven-day status or mixing the two reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added component-first construction, annual fallback, and ICLS rules | GLD Team |
| 2026-09-24 | 0.2     | Added explicit annual-concept and non-circular construction rules | GLADA knowledge audit |
