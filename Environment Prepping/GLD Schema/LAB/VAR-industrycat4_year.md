---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-industrycat4_year
canonical_label: "4-category industry classification primary job (12-mon ref period)"
variable_name: industrycat4_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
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

`industrycat4_year` is a closed template derivation. Construct it only from `industrycat10_year` with this recode: 1 to 1; 2 through 5 to 2; 6 through 9 to 3; and 10 to 4. If `industrycat10_year` is missing, leave `industrycat4_year` missing.

Do not map `industrycat4_year` directly from `industry_orig_year`, `industrycat_isic_year`, or any raw broad-industry variable. Resolve source mapping and classification questions in the parent variables before this derivation.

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
- `industrycat4_year` must agree with the canonical recode: 1 to 1, 2 through 5 to 2, 6 through 9 to 3, and 10 to 4.
- `industrycat4_year` must be missing when `industrycat10_year` is missing or outside its canonical codes.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- A populated `industrycat4_year` value does not agree with its `industrycat10_year` parent.
- `industrycat4_year` is populated while `industrycat10_year` is missing or invalid.

## Common mistakes

- Mapping `industrycat4_year` directly from any raw or original industry variable.
- Constructing `industrycat4_year` when `industrycat10_year` is unavailable.
- Using code 4 for an unknown or unmappable source category.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Documented broad-industry hierarchy and concordance rules | GLD Team |
| 2026-09-24 | 0.2     | Restricted construction to the closed industrycat10 template derivation | GLADA knowledge audit |
