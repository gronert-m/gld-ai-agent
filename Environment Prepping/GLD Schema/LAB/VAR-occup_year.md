---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-occup_year
canonical_label: "1 digit occupational classification, primary job (12-mon ref period)"
variable_name: occup_year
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
    label: "Managers"
  - value: 2
    label: "Professionals"
  - value: 3
    label: "Technicians and associate professionals"
  - value: 4
    label: "Clerical support workers"
  - value: 5
    label: "Service and sales workers"
  - value: 6
    label: "Skilled agricultural, forestry and fishery workers"
  - value: 7
    label: "Craft and related trades workers"
  - value: 8
    label: "Plant and machine operators, and assemblers"
  - value: 9
    label: "Elementary occupations"
  - value: 10
    label: "Armed forces occupations"
  - value: 99
    label: "Other/unspecified"
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-occup_isco_year
  - VAR-occup_orig_year
derives_to:
  - VAR-occup_skill_year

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
    - "occupational"
    - "classification"
    - "what type of occupation"
  typical_section_names:
    - "Labour"
---

## Definition

`occup_year` is the GLD variable for 1 digit occupational classification,
primary job (12-mon ref period).

## Conceptual intent

This variable standardizes 1 digit occupational classification,
primary job (12-mon ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Follow this hierarchy when constructing `occup_year`:

1. When `occup_isco_year` is available, derive `occup_year` from its ISCO major group: ISCO codes beginning with 1 through 9 map to the matching GLD codes, and ISCO codes beginning with 0 map to code 10 (armed forces occupations).
2. When `occup_orig_year` can be mapped to at least two-digit ISCO, construct `occup_isco_year` first and then derive `occup_year` from it.
3. When the original classification cannot be mapped to at least two-digit ISCO, leave `occup_isco_year` missing and map `occup_orig_year` directly to the ten GLD occupational categories as closely as the documented source classification permits.
4. When `occup_orig_year` cannot be mapped defensibly to the ten GLD occupational categories, leave `occup_year` missing and raise a concern. Do not use code 99 for unmappable, unknown, refused, or missing occupation information.

When `occup_isco_year` is populated, derive `occup_year` from that same chosen and formatted source. Use a separate major-group or broad occupation variable only to check the result. Replace the detailed source only when it is unavailable, remains invalid after all supported formats, or conflicts with explicit source documentation. Document the reason and affected cases. If the only usable annual source is already one digit, populate `occup_year` directly and leave `occup_isco_year` missing.

Use code 99 only for a genuine populated source category explicitly representing other or unspecified occupation.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte occup_year = .
label var occup_year "1 digit occupational classification, primary job 12 month recall"
la de lbloccup_year 1 "Managers" 2 "Professionals" 3 "Technicians" 4 "Clerks" 5 "Service and market sales workers" 6 "Skilled agricultural" 7 "Craft workers" 8 "Machine operators" 9 "Elementary occupations" 10 "Armed forces"  99 "Others"
label values occup_year lbloccup_year
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 99.
- When `occup_isco_year` is populated, `occup_year` must agree with its ISCO major group.
- When `occup_isco_year` is populated, `occup_year` must use the same chosen classification source.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original occupation classification cannot be mapped to the ten GLD occupational categories.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Deriving `occup_year` directly from `occup_orig_year` when a two-digit ISCO mapping is available.
- Deriving `occup_year` from a separate broad source that disagrees with a usable `occup_isco_year` source.
- Creating `occup_isco_year` when the only usable source is already a one-digit major group.
- Using code 99 for an occupation classification that cannot be mapped to the GLD categories.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added same-source derivation and one-digit-source rules | GLADA knowledge audit |
