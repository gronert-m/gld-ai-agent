---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_binary
canonical_label: "Individual has migrated"
variable_name: migrated_binary
module_id: MOD-MIG
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: binary

# --- Allowed output values ---
value_codes:
  - value: 0
    label: "No"
  - value: 1
    label: "Yes"
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to:
  - VAR-migrated_years
  - VAR-migrated_from_urban
  - VAR-migrated_from_cat
  - VAR-migrated_from_code
  - VAR-migrated_from_country
  - VAR-migrated_reason

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-migrated_mod_age
    condition: "Apply the migration-module age universe before constructing this variable."
  - variable_id: VAR-migrated_ref_time
    condition: "Use the survey's declared migration reference period, including decimal years where applicable; 99 denotes an unrestricted or lifetime reference period."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "have you moved"
    - "how long have you lived here"
    - "lived here since birth"
    - "previous usual residence"
    - "place of previous residence"
    - "where did you live before"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_binary` indicates whether the interviewed person migrated to the place where they currently reside within the reference period declared in `migrated_ref_time`.

## Conceptual intent

This variable standardizes individual has migrated for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Migration is a change of usual residence: the interviewed person currently resides at the interview destination and previously lived somewhere else for the significant period defined by the source survey, commonly at least six months. Follow the survey's residence definition rather than imposing a universal minimum duration. Do not count commuting, travel, seasonal absence, or temporary visits that do not meet that definition.

This variable uses the destination perspective. Questions about former household members who left the interviewed household describe migration from the origin and must not be used to populate `migrated_binary` for those absent people. Use information about the interviewed, currently resident person.

Apply `migrated_ref_time`. A finite value, including a decimal such as `0.5` for six months, limits code 1 to qualifying moves within that many years. Code 99 denotes an unrestricted or lifetime reference period. Apply `migrated_mod_age`; observations below the survey's migration-module age remain missing.

Construct code 1 from explicit evidence of a qualifying move or previous usual residence. A reported duration at the current residence that is shorter than the person's age may support code 1 when the questionnaire establishes that the preceding location was a usual residence. Code 0 requires evidence that the person made no qualifying move within the reference period, such as an explicit response that they did not move. Do not convert unknown, unasked, or out-of-universe cases to 0.

Inspect every source code and label before recoding. Some surveys store a move year or duration for migrants and special numeric codes for people who did not move, were born at the current residence, or did not answer. Treat a value as a year or duration only when the questionnaire and labels support that meaning.

Count internal and international migration, including a qualifying move to another usual residence within the same admin3 area. A person may make multiple moves and still receives code 1; `migrated_years` records time since the latest qualifying move. A return migrant also receives code 1 when the interviewed person previously lived elsewhere for the survey-defined significant period and their move back to the current residence occurred within `migrated_ref_time`.

A place of birth different from the current usual residence establishes at least one lifetime move, but it supports code 1 under a finite reference period only when timing evidence places a qualifying move inside that period. Matching birthplace and current residence does not establish code 0 because the person may have lived elsewhere and returned.

If the survey observes only international migration, it cannot support code 0 for the general migration concept because internal moves are unobserved. Document and escalate this restricted scope rather than treating all other respondents as non-migrants.

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen migrated_binary = .
label values migrated_binary lblmigrated_binary
label var migrated_binary "Individual has migrated"
```

## Consistency checks

- Every populated value must be one of: 0, 1.
- Apply the migration-module age universe before constructing this variable.
- Every populated value must use the reference period declared in `migrated_ref_time`.
- Code 0 requires evidence of no qualifying move; unknown, unasked, and out-of-universe observations remain missing.
- Any valid populated migration follow-up implies `migrated_binary = 1`; when `migrated_binary = 0`, all migration follow-ups must be missing.
- `migrated_binary = 1` does not require every follow-up variable to be populated.
- Compare source and harmonized counts for movers, nonmovers, special codes, and missing values.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The survey's definition of usual residence or significant residence duration cannot be established.
- The source captures migration of people who left the household but does not identify migration of interviewed current residents.
- The survey captures only international migration or another restricted migration scope that cannot support the general binary concept.
- The reference period or timing of migration cannot be established sufficiently to apply `migrated_ref_time`.
- Numeric source values mix dates or durations with special codes whose meanings are not documented.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Coding commuting, travel, seasonal absence, or a temporary visit as migration when it does not meet the survey's usual-residence definition.
- Using information about former household members who left to populate migration for interviewed current residents.
- Coding 0 merely because no qualifying move was observed when the question was unasked, unknown, or restricted to international migration.
- Assuming that matching birthplace and current residence proves the person never migrated.
- Treating every numeric source value as a migration year or duration.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Defined destination-based migration, timing, evidence, and follow-up rules | GLD Team |
| 2026-09-24 | 0.2     | Added source-code inspection and count reconciliation checks | GLADA knowledge audit |
