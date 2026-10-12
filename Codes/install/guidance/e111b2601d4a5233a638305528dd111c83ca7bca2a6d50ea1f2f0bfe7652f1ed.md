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
    condition: "Code uses the household identifier, with pid, male and age, to give each household exactly one head."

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

Code biological, adopted, and stepchildren of the head as code 3. Code the head's own parents as code 4. Code a parent-in-law (a parent of the spouse) and a foster child as code 5 (other relatives). Do not test whether the linking spouse is a member of the household. The owner set this rule on 2026-10-02: "Treat them as other relatives". Other family relationships map to code 5, and unrelated household members map to code 6.

Propose the relationship mapping only, and do not repair the heads. After the mapping, code gives each household (`hhid`) exactly one head, by the GLD house style of the skill `gld_hh_head_recode`. The owner set this rule on 2026-10-02: "So there should be one household head... Its the spouse thats next as household head." A household with one head does not change. In a household with no head, the spouse (code 2) becomes the head. With two or more spouses, the rank decides among the spouses. With no spouse, the rank decides among all members. In a household with two or more heads, the rank-1 head stays and the other heads get code 5 (other relatives). The rank is male first, then older. A person with a missing sex or age ranks after every person with a known value. A remaining tie takes the lowest `pid`, and the card counts the tied households. A household whose members are all missing on `relationharm` gets no head, and the card counts it. The rule changes only the head assignments, and no other member's code changes.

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
- After the head rule, each household has exactly one member with code 1, except a household whose members are all missing on `relationharm`.
- The head rule changes only the head assignments: a new head, or an extra head recoded to 5. No other member's code changes.
- A parent-in-law and a foster child have code 5.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Available labels and household relationships are insufficient to map a source category defensibly.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Assuming that `relationcs` has a universal direct numeric mapping to `relationharm` without examining its labels and relationship logic.
- Treating polygamous spouses as non-spouses for the harmonized classification.
- Mapping a parent-in-law or a foster child to code 4 or code 3. Both map to code 5.
- Repairing the heads in the proposal. Code applies the head rule after the mapping.
- Recalculating other members' relationships after the head rule changes a head.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Documented country-specific mapping and household-head rules | GLD Team |
| 2026-10-02 | 0.2     | One head per household by code; a parent-in-law and a foster child map to 5 | Owner decision |
