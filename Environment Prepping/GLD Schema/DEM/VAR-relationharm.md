---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: VAR-relationharm
canonical_label: "Relationship to head of household harmonized across all regions"
variable_name: relationharm
module_id: MOD-DEM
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
    label: "head"
  - value: 2
    label: "spouse"
  - value: 3
    label: "children"
  - value: 4
    label: "parents"
  - value: 5
    label: "other relatives"
  - value: 6
    label: "non-relatives"
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-relationcs
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-hhid
    condition: "Use the household identifier to apply household-level relationship and absent-head rules."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "relationship to household head"
    - "relationship to reference person"
    - "how is this person related to the head"
    - "how is [name] related to the head"
  typical_section_names:
    - "Demography"
    - "Household composition"
    - "Household members"
---

## Definition

`relationharm` is the GLD variable for relationship to head of household harmonized across all regions.

GMD - Harmonized categories across all regions. Same as I2D2 categories.

## Conceptual intent

This variable standardizes relationship to head of household harmonized across all regions for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Derive `relationharm` from the country- or region-specific `relationcs` categories. There is no universal direct recode: inspect the source value labels and use the logical relationships documented by the questionnaire to assign the six harmonized categories. Document the survey-specific mapping.

Code spouses and marital partners as code 2. Polygamous marriages count as marriage for this classification, so each spouse of the household head maps to code 2.

Code biological, adopted, and stepchildren of the head as code 3. Code the head's parents as code 4. A parent-in-law also maps to code 4 when the linking spouse is a member of the household; otherwise map that person according to the relationship that can be established from the observed household information. Other family relationships map to code 5, and unrelated household members map to code 6.

Retain the household's reported head assignments, including households that report two or more heads. Apply the replacement rule only when no observed member is coded as head because the recorded head is absent or a migrant. First select from observed spouses. If there is no spouse, select the eldest observed household member. When more than one candidate exists at the selected tier, choose the eldest candidate; among candidates of the same age, choose the male candidate when this produces a unique selection. If the tie cannot be resolved, leave the household without a harmonized head and escalate. Do not recalculate any other household member's relationship after assigning a replacement head.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen relationharm = .
label var relationharm "Relationship to the head of household - Harmonized"
la de lblrelationharm  1 "Head of household" 2 "Spouse" 3 "Children" 4 "Parents" 5 "Other relatives" 6 "Other and non-relatives"
label values relationharm  lblrelationharm
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4, 5, 6.
- Every populated value must be an integer.
- Preserve households with two or more reported heads; multiple heads are not, by themselves, an error.
- When a replacement head is assigned, the selection must follow the spouse, age, and sex hierarchy without changing other members' relationship codes.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Available labels and household relationships are insufficient to map a source category defensibly.
- An absent-head household has multiple equally eligible candidates after applying the spouse, age, and sex hierarchy.
- A parent-in-law category cannot be resolved because the linking spouse's household membership cannot be established.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Assuming that `relationcs` has a universal direct numeric mapping to `relationharm` without examining its labels and relationship logic.
- Treating polygamous spouses as non-spouses for the harmonized classification.
- Assigning a parent-in-law to code 4 when the linking spouse is not an observed household member.
- Forcing every household to have exactly one head or treating multiple reported heads as invalid.
- Recalculating other members' relationships after assigning a replacement head.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Documented country-specific mapping and household-head rules | GLD Team |
