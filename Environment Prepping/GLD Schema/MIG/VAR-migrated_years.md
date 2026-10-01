---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-migrated_years
canonical_label: "Years since latest migration"
variable_name: migrated_years
module_id: MOD-MIG
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_continuous

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-migrated_binary
    condition: "Migration follow-up information applies only to migrants."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "years"
    - "since"
    - "latest"
    - "migration"
  typical_section_names:
    - "Migration"
---

## Definition

`migrated_years` is the GLD variable for years since latest migration.

Years since the latest migration commonly corresponds to how long the person has lived at the current usual residence.

## Conceptual intent

This variable standardizes years since latest migration for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Record the elapsed time in years since the interviewed person's latest qualifying move to the current usual residence. Decimal values are valid when supported by the source; for example, `0.5` represents a move six months ago. Preserve source precision and do not round fractional years without justification.

Populate this variable only when `migrated_binary = 1`. Information about when a former household member left does not describe the interviewed current resident and must not be used.

Use a direct duration when the source reports elapsed time. If the source reports a calendar year of the latest move, subtract it from the applicable interview year only after confirming that both values use the same calendar. Keep special codes for nonmovers, unknown dates, and nonresponse out of the calculation. Document how months or partial years are converted.

Template implementation:

```stata
gen migrated_years = .
replace migrated_years = . if migrated_binary != 1
label var migrated_years "Years since latest migration"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Values may contain decimal years, must be nonnegative, and must preserve the precision supported by the source.
- Migration follow-up information applies only to migrants.
- A finite `migrated_ref_time` requires `migrated_years` to be no greater than that reference period, allowing for documented rounding or boundary conventions.
- A derived duration must equal the applicable interview date minus the latest-move date under the documented precision rule.
- Nonmigrants and people outside the migration-module universe must have missing `migrated_years`.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- The source date and interview date use calendars or levels of precision that cannot be reconciled.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Rounding fractional years to whole years without source justification.
- Recording the departure timing of a former household member instead of the interviewed person's latest move to the current residence.
- Subtracting a source year before removing numeric special codes.
- Mixing calendar systems or using the survey title year when the interview year differs.
- Filling observations outside the applicable questionnaire universe.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Clarified decimal duration and destination-based timing | GLD Team |
| 2026-09-24 | 0.2     | Added date-derived construction and calendar checks | GLADA knowledge audit |
