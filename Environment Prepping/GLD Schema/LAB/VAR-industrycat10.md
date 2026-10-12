---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-industrycat10
canonical_label: "1 digit industry classification, primary job (7-day ref period)"
variable_name: industrycat10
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
  - VAR-industrycat_isic
  - VAR-industry_orig
derives_to:
  - VAR-industrycat4

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."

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

# --- Benchmarks ---
benchmarks:
  - share_agriculture
  - share_industry
  - share_services
---

## Definition

`industrycat10` is the GLD variable for 1 digit industry classification,
primary job (7-day ref period).

## Conceptual intent

This variable standardizes 1 digit industry classification,
primary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Follow this hierarchy when constructing `industrycat10`:

1. When `industrycat_isic` is available, derive `industrycat10` from its ISIC section or division using the deterministic crosswalk below for the declared ISIC version.
2. When `industry_orig` can be mapped defensibly to at least a two-digit ISIC code, or to an ISIC section letter, construct `industrycat_isic` first and then derive `industrycat10` from it. Do not derive `industrycat10` directly by bypassing an available ISIC mapping.
3. When the original classification cannot be mapped to a two-digit ISIC code or section letter, leave `industrycat_isic` missing. Map `industry_orig` directly to the ten GLD industry categories only when all ten categories can be identified defensibly from the documented source classification.
4. When `industry_orig` cannot support either an ISIC mapping or a defensible mapping to all ten GLD categories, leave both `industrycat10` and its derived `industrycat4` missing and escalate the unsupported classification. Do not use code 10 as a substitute for an unmappable source classification.

When `industrycat_isic` is populated, derive `industrycat10` from that same chosen and formatted source. Use a separate broad source variable only to check the result. Replace the detailed source only when it is unavailable, remains invalid after all supported formats, or conflicts with explicit source documentation. Document the reason and affected cases.

Use code 10 for a genuine populated source category representing other services or an explicitly unspecified industry item. Preserve the documented universe and do not infer values from unrelated variables.

### ISIC-to-industrycat10 crosswalk

Use the ISIC version declared in `isic_version`. A section letter is sufficient when it maps uniquely below; otherwise use the listed division range. The GLD grouping is a legacy ten-category classification largely based on ISIC Rev. 2.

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
gen byte industrycat10 = .
replace industrycat10 = . if lstatus != 1
label var industrycat10 "1 digit industry classification, primary job 7 day recall"
la de lblindustrycat10 1 "Agriculture" 2 "Mining" 3 "Manufacturing" 4 "Public utilities" 5 "Construction"  6 "Commerce" 7 "Transport and Communications" 8 "Financial and Business Services" 9 "Public Administration" 10 "Other Services, Unspecified"
label values industrycat10 lblindustrycat10
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10.
- When `industrycat_isic` is populated, `industrycat10` must agree with the crosswalk for the declared ISIC version.
- When `industrycat_isic` is populated, `industrycat10` must use the same chosen classification source.
- When `industrycat_isic` is missing because the original classification cannot support the required ISIC mapping, retain documentation of the direct mapping from `industry_orig` to `industrycat10`.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original industry classification cannot be mapped to ISIC or cannot identify all ten GLD industry categories.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Deriving `industrycat10` directly from `industry_orig` when an ISIC mapping is available.
- Deriving `industrycat10` from a separate broad source that disagrees with a usable `industrycat_isic` source.
- Using code 10 for an industry classification that cannot be mapped to the GLD categories.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added the same-source broad-classification rule | GLADA knowledge audit |
