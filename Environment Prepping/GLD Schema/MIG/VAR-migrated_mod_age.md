---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_mod_age
canonical_label: "Migration module application age"
variable_name: migrated_mod_age
module_id: MOD-MIG
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_integer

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
    - "migration"
    - "module"
    - "application"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_mod_age` records the minimum age at which the survey asks the migration module. Use 0 when the module applies to people of all ages.

## Conceptual intent

This variable records the questionnaire universe that controls respondent-level
migration outcomes. It separates valid missing values outside the module from
missing answers among eligible people. The survey-level threshold itself remains
populated for every observation.

## Construction notes

Read the migration question routing and its age condition. Store the stated minimum age as one survey-level value. If routing differs by questionnaire form or respondent group, document the difference and use one value only when it describes the full harmonized file.

Do not infer the threshold from the youngest observed respondent with migration data alone. Observed ages can support a stated threshold, but they do not replace questionnaire evidence.

Template implementation:

```stata
gen migrated_mod_age = .
label var migrated_mod_age "Migration module application age"
```

Replace the missing initialization with the documented nonnegative integer in
the survey-specific program.

## Consistency checks

- The value must be a nonnegative integer and must be constant within the survey.
- Respondent-level migration outcome variables must be missing when `age < migrated_mod_age` and age is known. `migrated_mod_age` must remain populated as the survey-level threshold.
- The youngest age with migration responses should agree with the stated routing, subject to normal item nonresponse.

## Escalation triggers

- The questionnaire does not state the migration-module age universe.
- Different files or respondent groups use different age thresholds that one value cannot represent.
- Observed migration responses appear below the documented threshold.

## Common mistakes

- Using the minimum observed age as the rule without checking questionnaire routing.
- Using the labor or education module age as the migration-module age.
- Filling respondent-level migration outcomes for people below the documented threshold.
- Blanking `migrated_mod_age` below its own threshold.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added questionnaire-universe construction and age checks | GLADA knowledge audit |
