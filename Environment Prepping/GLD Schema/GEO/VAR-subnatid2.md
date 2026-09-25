---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-subnatid2
canonical_label: "Subnational ID - second level"
variable_name: subnatid2
module_id: MOD-GEO
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: string

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites: []

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "district of residence"
    - "second subnational level"
    - "admin 2"
    - "NUTS 2"
  typical_section_names:
    - "Geography"
---

## Definition

`subnatid2` records the second available level in the source subnational geographic hierarchy for the household's current residence.

## Conceptual intent

This variable standardizes the subnational identifier at the second administrative level for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Populate `subnatid2` only when `subnatid1` is populated. Follow the source geographic hierarchy, which may be administrative, statistical, or a documented combination. Geographic identifiability does not imply survey representativeness; record representativeness separately in `subnatidsurvey`.

Record current residence at interview. Preserve documented source codes, labels, leading zeros, and hierarchy. Ensure second-level identifiers are unambiguous within the file by including or prefixing the `subnatid1` code when local codes repeat across first-level areas. Do not derive geography from undocumented sampling identifiers.

Prefer `code - name` when both forms exist. Code-only and name-only strings are also valid when that is all the source provides. Use the official code-list width for padding. Review the full source category set and do not invent missing names.

Template implementation:

```stata
gen str subnatid2 = ""
label var subnatid2 "Subnational ID at Second Administrative Level"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Code-and-name, code-only, and name-only values are valid when they reflect the source evidence consistently.
- Codes must use the documented code-list width and must be unique within the stored parent context.
- `subnatid2` may be populated only when `subnatid1` is populated.
- When `hhid` is available, `subnatid2` ought to be invariant within household-wave; variation triggers a review warning.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Second-level codes cannot be made unambiguous within the documented first-level hierarchy.
- Source labels and code lists disagree or omit observed areas.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Treating geographic identifiability as evidence of survey representativeness.
- Populating `subnatid2` without `subnatid1` or retaining ambiguous local codes that repeat across first-level areas.
- Forcing an arbitrary code width or inventing area names.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Defined source hierarchy, parent requirement, and representativeness separation | GLD Team |
| 2026-09-24 | 0.2     | Added source-format, code-width, and category-coverage checks | GLADA knowledge audit |
