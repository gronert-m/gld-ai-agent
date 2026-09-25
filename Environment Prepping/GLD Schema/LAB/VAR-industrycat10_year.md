---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-industrycat10_year
canonical_label: "1 digit industry classification, primary job (12-mon ref period)"
variable_name: industrycat10_year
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
    label: "Agriculture, Hunting, Fishing, etc"
  - value: 2
    label: "Mining"
  - value: 3
    label: "Manufacturing"
  - value: 4
    label: "Public Utility Services"
  - value: 5
    label: "Construction"
  - value: 6
    label: "Commerce"
  - value: 7
    label: "Transport and Communications"
  - value: 8
    label: "Financial and Business Services"
  - value: 9
    label: "Public Administration"
  - value: 10
    label: "Other Services, Unspecified"
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-industrycat_isic_year
  - VAR-industry_orig_year
derives_to:
  - VAR-industrycat4_year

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
  typical_section_names:
    - "Labour"
---

## Definition

`industrycat10_year` is the GLD variable for 1 digit industry classification,
primary job (12-mon ref period).

## Conceptual intent

This variable standardizes 1 digit industry classification,
primary job (12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Follow this hierarchy when constructing `industrycat10_year`:

1. When `industrycat_isic_year` is available, derive `industrycat10_year` from its ISIC section or division using the deterministic crosswalk below for the declared ISIC version.
2. When `industry_orig_year` can be mapped defensibly to at least a two-digit ISIC code, or to an ISIC section letter, construct `industrycat_isic_year` first and then derive `industrycat10_year` from it.
3. When the original classification cannot be mapped to a two-digit ISIC code or section letter, leave `industrycat_isic_year` missing. Map `industry_orig_year` directly only when all ten GLD categories can be identified defensibly.
4. Otherwise, leave both `industrycat10_year` and its derived `industrycat4_year` missing and escalate the unsupported classification. Do not use code 10 as a substitute for an unmappable classification.

When `industrycat_isic_year` is populated, derive `industrycat10_year` from that same chosen and formatted source. Use a separate broad source variable only to check the result. Replace the detailed source only when it is unavailable, remains invalid after all supported formats, or conflicts with explicit source documentation. Document the reason and affected cases.

Use code 10 only for a genuine other-services or explicitly unspecified source category.

### ISIC-to-industrycat10 crosswalk

Use the ISIC version declared in `isic_version`. A section letter is sufficient when it maps uniquely below; otherwise use the listed division range.

| GLD code | ISIC Rev. 2 | ISIC Rev. 3 / 3.1 | ISIC Rev. 4 |
|---|---|---|---|
| 1 Agriculture, hunting, fishing, etc. | Section 1; divisions 11-13 | Section A; divisions 1-2, and section B; division 5 | Section A; divisions 1-3 |
| 2 Mining | Section 2; divisions 21-23, 29 | Section C; divisions 10-14 | Section B; divisions 5-9 |
| 3 Manufacturing | Section 3; divisions 31-39 | Section D; divisions 15-37 | Section C; divisions 10-33 |
| 4 Public utility services | Section 4; divisions 41-42 | Section E; divisions 40-41 | Section D; division 35, and section E; divisions 36-39 |
| 5 Construction | Section 5; division 50 | Section F; division 45 | Section F; divisions 41-43 |
| 6 Commerce | Section 6; divisions 61-63 | Section G; divisions 50-52, and section H; division 55 | Section G; divisions 45-47, and section I; divisions 55-56 |
| 7 Transport and communications | Section 7; divisions 71-72 | Section I; divisions 60-64 | Section H; divisions 49-53, and section J; divisions 58-63 |
| 8 Financial and business services | Section 8; divisions 81-83 | Section J; divisions 65-67, and section K; divisions 70-74 | Section K; divisions 64-66, section L; division 68, section M; divisions 69-75, and section N; divisions 77-82 |
| 9 Public administration | Section 9; division 91 | Section L; division 75 | Section O; division 84 |
| 10 Other services, unspecified | Section 9; divisions 92-96, and section 0; division 000 | Section M; division 80, section N; division 85, section O; divisions 90-93, section P; division 95, and section Q; division 99 | Section P; division 85, section Q; divisions 86-88, section R; divisions 90-93, section S; divisions 94-96, section T; divisions 97-98, and section U; division 99 |

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte industrycat10_year = .
label var industrycat10_year "1 digit industry classification, primary job 12 month recall"
la de lblindustrycat10_year 1 "Agriculture" 2 "Mining" 3 "Manufacturing" 4 "Public utilities" 5 "Construction"  6 "Commerce" 7 "Transport and Communications" 8 "Financial and Business Services" 9 "Public Administration" 10 "Other Services, Unspecified"
label values industrycat10_year lblindustrycat10_year
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10.
- When `industrycat_isic_year` is populated, `industrycat10_year` must agree with the crosswalk for the declared ISIC version.
- When `industrycat_isic_year` is populated, `industrycat10_year` must use the same chosen classification source.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original industry classification cannot be mapped to ISIC or cannot identify all ten GLD categories.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Deriving `industrycat10_year` directly when an ISIC mapping is available.
- Deriving `industrycat10_year` from a separate broad source that disagrees with a usable `industrycat_isic_year` source.
- Using code 10 for an unmappable classification.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added the same-source broad-classification rule | GLADA knowledge audit |
