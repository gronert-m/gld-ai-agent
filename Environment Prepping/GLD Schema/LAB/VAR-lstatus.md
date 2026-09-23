---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-lstatus
canonical_label: "Labor status (7-day ref period)"
variable_name: lstatus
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
    condition: "Populate icls_v with the ICLS definition used whenever lstatus is populated."

# --- Cross-references ---
rules: []
exceptions: []
external_standards:
  - "International Conference of Labour Statisticians resolution declared in icls_v"
  - "ILO Model Labour Force Survey questionnaire"

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "did you work during the last seven days"
    - "do you have a job or business"
    - "temporarily absent from work"
    - "looked for work"
    - "available to start work"
  typical_section_names:
    - "Labour"

# --- Benchmarks ---
benchmarks:
  - employment_rate
  - employment_rate_male
  - employment_rate_female
  - unemployment_rate
  - unemployment_rate_male
  - unemployment_rate_female
---

## Definition

`lstatus` is the GLD variable for labor status (7-day ref period).

## Conceptual intent

This variable standardizes labor status (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Prefer constructing `lstatus` from the questionnaire elements that define employment and unemployment, even when the source provides a direct labour-status variable. Both routes use raw survey variables rather than another canonical GLD variable, so `lstatus` is atomic; the component-first route is preferred because it makes the classification auditable.

Apply the following sequence within the eligible questionnaire universe:

1. Identify employed people first. Assign code 1 to anyone who performed at least one hour of qualifying employment during the reference week, or who had a job but was temporarily absent and retained the job attachment required by the applicable ICLS standard and questionnaire flow.
2. Among people not classified as employed, assign code 2 when the source establishes active job search and availability to start work. When availability was not collected, active search may be used according to the survey design and documented ICLS implementation. A future starter qualifies when the job starts within three months and the person is available.
3. Assign code 3 to the remaining eligible people after the employment and unemployment tests have been exhausted. Outside the labour force is commonly the residual category and should not be assigned before testing the other two states.

Use the ICLS resolution declared in `icls_v`. Under ICLS-19, employment is work for pay or profit; subsistence production and own-house construction are excluded. Earlier standards may classify qualifying own-use production differently. Follow the questionnaire flow and documented standard for temporary absences and other detailed cases rather than applying a universal absence rule.

If the source also contains a direct labour-status variable, map it independently to the same three codes and compare it with the component-built result. Document the comparison. For each harmonized group, count records assigned differently by the two methods; escalate if any group has more than 10 disagreements.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte lstatus = .
replace lstatus = . if age < minlaborage
label var lstatus "Labor status"
la de lbllstatus 1 "Employed" 2 "Unemployed" 3 "Non-LF"
label values lstatus lbllstatus
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3.
- Apply the labour-module age universe before constructing this variable.
- `icls_v` must be populated and identify the employment definition used whenever `lstatus` is populated.
- Employment must be resolved before unemployment, and unemployment before assigning the outside-labour-force remainder.
- When a direct source labour-status variable exists, compare it with the component-built result and escalate if any harmonized group has more than 10 disagreements.
- Employment and job variables apply to code 1; unemployment-duration variables apply to code 2; `nlfreason` and `potential_lf` apply to code 3.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire flow cannot establish the components needed to distinguish employed, unemployed, and outside the labour force.
- The component-built result and an independently mapped direct labour-status variable disagree for more than 10 records in any harmonized group.
- The applicable ICLS resolution cannot be determined.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Copying a direct labour-status variable without reconstructing and documenting the underlying employment and unemployment logic.
- Assigning outside the labour force before exhausting the employment and unemployment tests.
- Treating availability as passive job search; availability and active search are distinct concepts.
- Applying the ICLS-19 employment boundary to a survey using an earlier standard, or vice versa.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added component-first construction, ICLS, and direct-status comparison rules | GLD Team |
