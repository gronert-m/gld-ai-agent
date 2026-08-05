---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-industrycat4_year
canonical_label: "4-category industry classification primary job (12-mon ref period)"
variable_name: industrycat4_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: derived_preferred
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Agriculture"
  - value: 2
    label: "Industry"
  - value: 3
    label: "Services"
  - value: 4
    label: "Other"
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-industrycat10_year
  - VAR-industry_orig_year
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
    - "industry"
    - "classification"
    - "what type of industry"
    - "what type of activity does your employer or company do"
  typical_section_names:
    - "Labour"
---

## Definition

`industrycat4_year` is the GLD variable for 4-category industry classification
primary job (12-mon ref period).

## Conceptual intent

This variable standardizes 4-category industry classification
primary job (12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

When `industrycat10_year` is populated, derive `industrycat4_year` from it using the inherited canonical recode: 1 to 1; 2-5 to 2; 6-9 to 3; and 10 to 4.

When `industrycat10_year` cannot be constructed because the source does not support all ten categories, map `industry_orig_year` directly to `industrycat4_year` only when every source category can be assigned defensibly to one of the four broad categories. If the four-category distinctions are also unsupported, leave `industrycat4_year` missing and escalate.

Industry describes the economic activity of the employer, enterprise, establishment, or company. Do not classify the worker's own tasks or occupation as industry.

The inherited recode maps `industrycat10_year` code 10, "Other services, unspecified," to `industrycat4_year` code 4, "Other." Preserve this mapping for consistency with the existing GLD classification. Do not use code 4 as a catch-all for unknown or otherwise unmappable source categories.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte industrycat4_year = industrycat10_year
recode industrycat4_year (1 = 1) (2 3 4 5 = 2) (6 7 8 9 = 3) (10 = 4)
label var industrycat4_year "Broad Economic Activities classification, primary job 12 month recall"
la de lblindustrycat4_year 1 "Agriculture" 2 "Industry" 3 "Services" 4 "Other"
label values industrycat4_year lblindustrycat4_year
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4.
- When `industrycat10_year` is populated, `industrycat4_year` must agree with the canonical recode: 1 to 1, 2-5 to 2, 6-9 to 3, and 10 to 4.
- When `industrycat10_year` is missing and `industrycat4_year` is mapped directly from `industry_orig_year`, retain documentation showing how every populated source category maps to the four-category classification.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- `industrycat10_year` cannot be constructed and `industry_orig_year` cannot support all four broad categories.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Mapping `industrycat4_year` directly from `industry_orig_year` when `industrycat10_year` can be constructed.
- Classifying the worker's occupation or tasks instead of the employer's or enterprise's economic activity.
- Using code 4 for an unknown or unmappable source category.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Documented broad-industry hierarchy and concordance rules | GLD Team |
