---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-hhid
canonical_label: "Household ID"
variable_name: hhid
module_id: MOD-SUR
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
derives_to:
  - VAR-hsize
  - VAR-pid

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
    - "household identifier"
    - "household number"
    - "dwelling number"
    - "sample household number"
    - "cluster and household number"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`hhid` is the GLD variable for household id.

## Conceptual intent

This variable standardizes household id for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Store `hhid` as a string. Prefer a complete source household identifier when it uniquely identifies households throughout the harmonized file. Preserve meaningful leading zeros.

If the source household number is unique only within a PSU, stratum, segment, enumeration area, dwelling, or another sampling unit, construct `hhid` from the minimum complete set of raw components required for uniqueness. Document each component, its order, fixed width, and padding rule. Pad each component to its documented width before concatenation so different component combinations cannot collide. For example, PSU 7 at width 3, segment 2 at width 2, and household 14 at width 3 produce `"00702014"`.

Test candidate component sets from the smallest to the largest. Keep the first set that identifies households across every source module and period where households should match. A component belongs in `hhid` only when the evidence shows that it is needed for household identity.

Use the same construction across every raw file or module before merging. Do not construct `hhid` from row order or unstable sequential grouping, and do not convert identifiers through floating-point values or scientific notation. Document source duplicates, corrections, and any additional components introduced to obtain uniqueness.

In panel data, preserve the stable longitudinal household identifier across waves. Do not append `wave` to `hhid`; use (`hhid`, `wave`) as the household-wave record key.

Some released microdata contain neither a household identifier nor sufficient raw components to construct one. In that case, leave `hhid` entirely missing and document the limitation. This should trigger a review warning, not invalidate individual-level analysis. Household grouping, household-level invariance, household-size reconstruction, and within-household relationship checks are then not available.

Template implementation:

```stata
egen hhid = concat( [Elements] )
label var hhid "Household ID"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- If `hhid` is available, every individual record must have a nonmissing, nonblank value; partial missingness is not allowed.
- An entirely unavailable `hhid` is permitted only when the released data lack both a usable identifier and sufficient construction components, and must produce a documented review warning.
- All records sharing an `hhid` must belong to the same household, and household-level variables must be invariant within the applicable household record.
- In panel data, `hhid` must remain stable across waves and (`hhid`, `wave`) must identify the household-wave record.
- Composite identifiers must use documented fixed-width components and must not contain concatenation collisions.
- The chosen component set must be the smallest tested set that identifies households across required source files.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The available source components cannot uniquely identify households in the harmonized file.
- The released data contain no household identifier or sufficient construction components; leave `hhid` entirely missing, document the limitation, and continue with supported individual-level analysis.
- Source household identifiers are duplicated for apparently different households or change across panel waves without a documented household transition.
- Component widths, padding, or concatenation order cannot be established reliably.
- Different modules require incompatible household keys or padding rules.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Fabricating `hhid` merely to satisfy the schema when the released data contain no defensible household identifier.
- Leaving `hhid` missing for only some records when a usable identifier exists for others.
- Treating a household number that is unique only within a sampling unit as globally unique.
- Concatenating variable-width components without padding or separators, creating identifier collisions.
- Adding geography, stratum, or period components without evidence that they are needed for household identity.
- Generating household identifiers from row order or unstable sequential groups.
- Appending `wave` to `hhid` and thereby discarding stable longitudinal household identity.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added fixed-width construction, uniqueness, and panel identity rules | GLD Team |
| 2026-08-04 | 0.1     | Allowed documented complete unavailability while retaining partial-missingness checks | GLD Team |
| 2026-09-24 | 0.2     | Added minimal-key testing and cross-module padding checks | GLADA knowledge audit |
