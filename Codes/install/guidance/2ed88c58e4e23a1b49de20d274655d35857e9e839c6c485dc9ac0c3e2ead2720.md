---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-lstatus
canonical_label: "Labor status (7-day ref period)"
variable_name: lstatus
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

1. Identify employed people first. Build ordered, mutually exclusive evidence blocks that follow the questionnaire route. Each later block must exclude people already assigned by an earlier block. Inspect all retained routes for direct work for pay or profit, work in a household business, agriculture, fishing, livestock, unpaid family work, and own-use versus market-oriented production. Include each route only when its wording and skip pattern support employment under the applicable ICLS standard. For agriculture, fishing, livestock and other goods production, apply the own-use rule of the ICLS paragraph below.
2. Among people not classified as employed, assign code 2 when the source establishes active job search and availability to start work. When availability was not collected, active search may be used according to the survey design and documented ICLS implementation. A future starter qualifies when the job starts within three months and the person is available.
3. Assign code 3 to the remaining eligible people after the employment and unemployment tests have been exhausted. Outside the labour force is commonly the residual category and should not be assigned before testing the other two states.

Count the records in each employment evidence block and the records in the component-built employed total. The block counts must add to that total. Resolve every overlap and every record that the component logic marks as employed but no block explains.

Use the ICLS resolution declared in `icls_v`. Under ICLS-19, employment is work for pay or profit; subsistence production and own-house construction are excluded. Earlier standards may classify qualifying own-use production differently. For temporary absence, inspect the questionnaire route, absence reason, continued pay or profit, expected return, duration, and other evidence of job attachment. Apply the questionnaire flow and documented standard. Do not impose one duration cutoff on every survey.

Under ICLS-19, an employment route from agricultural, fishing, livestock or other goods production must require that the production is mainly for sale or exchange. Production mainly for own final use is own-use production work, also when some or part of it is sold, and it does not support employment. If the questionnaire offers "mainly for own use" and "some for sale" or "partly for sale" as separate answers, map each answer by its main intention. Only an answer whose main intention is sale or exchange supports employment. An answer that does not show the main intention does not support employment by itself. Name such an answer in the own-use treatment of the proposal, so the card shows it.

Treat an official summary labour-status variable as a diagnostic first. Map it independently to the same three codes and cross-tabulate it against the component-built result, including missing values. Inspect off-diagonal cells with the raw work, absence, job-search, availability, and job-module variables. Use the official summary variable as a fallback only when the retained components cannot reconstruct the questionnaire route. Document the missing component and reason for each fallback, and retain the disagreement cross-tabulation. For each harmonized group, count records assigned differently by the two methods; escalate if any group has more than 10 disagreements.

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
- Employment evidence blocks must follow questionnaire order and must be mutually exclusive.
- Employment evidence block counts must add to the component-built employed total.
- Review retained routes for household business, agriculture, fishing, livestock, unpaid family work, and own-use versus market-oriented production.
- Under ICLS-19, every employment route from agricultural, fishing, livestock or other goods production requires production mainly for sale or exchange. An answer of mainly for own use, with some or part for sale, is in no employment route.
- Document how route, reason, pay or profit, expected return, duration, and job attachment affect temporary-absence cases.
- When an official summary labour-status variable exists, cross-tabulate it against the component-built result, including missing values, before using any fallback. Escalate if any harmonized group has more than 10 disagreements.
- Employment and job variables apply to code 1; unemployment-duration variables apply to code 2; `nlfreason` and `potential_lf` apply to code 3.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire flow cannot establish the components needed to distinguish employed, unemployed, and outside the labour force.
- Employment evidence blocks overlap, do not add to the employed total, or leave an employed record unexplained.
- A retained household-business, agriculture, fishing, livestock, unpaid-family-work, own-use, or temporary-absence route cannot be classified from the available evidence.
- An official summary status is needed as a fallback, but the component comparison or the reason for fallback cannot be documented.
- The component-built result and an independently mapped direct labour-status variable disagree for more than 10 records in any harmonized group.
- The applicable ICLS resolution cannot be determined.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Copying a direct labour-status variable without reconstructing and documenting the underlying employment and unemployment logic.
- Letting employment evidence blocks overlap or failing to test that their counts add to the employed total.
- Overlooking household business, agriculture, fishing, livestock, unpaid family work, or the distinction between own-use and market-oriented production.
- Under ICLS-19, counting a person as employed because some or part of the production is sold, when the production is mainly for own final use.
- Applying one temporary-absence duration cutoff to every survey instead of using the route and job-attachment evidence.
- Using an official summary status as the starting point when retained components can reconstruct the questionnaire route.
- Assigning outside the labour force before exhausting the employment and unemployment tests.
- Treating availability as passive job search; availability and active search are distinct concepts.
- Applying the ICLS-19 employment boundary to a survey using an earlier standard, or vice versa.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added component-first construction, ICLS, and direct-status comparison rules | GLD Team |
| 2026-09-24 | 0.2     | Added employment-route, temporary-absence, and summary-status guardrails | GLADA knowledge audit |
| 2026-10-08 | 0.3     | Under ICLS-19, goods production supports employment only when it is mainly for sale or exchange; mainly for own use, with some for sale, is own-use production | Owner (Angelo), own-use rule |
