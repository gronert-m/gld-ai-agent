---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-subnatid1
canonical_label: "Subnational ID - first level"
variable_name: subnatid1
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
    - "province of residence"
    - "state of residence"
    - "region of residence"
    - "governorate"
    - "first subnational level"
    - "admin 1"
  typical_section_names:
    - "Geography"
---

## Definition

`subnatid1` records the highest available subnational geographic classification for the household's current residence.

## Conceptual intent

This variable standardizes the subnational identifier at the first administrative level for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Record the highest available source subnational geography below the national level. This is often the first administrative level, such as a state, province, region, or governorate, but it may instead be a higher-level statistical geography that does not formally exist in the administrative hierarchy. For example, a survey may provide NUTS-1 and NUTS-2 regions even when the country's administrative units follow a different structure. Preserve and document the source hierarchy rather than forcing it into an administrative definition.

Geographic identifiability is independent of statistical representativeness. Populate `subnatid1` whenever the source identifies the geography, even if survey estimates are not representative at that level. Use `subnatidsurvey` separately to describe the lowest geography at which the survey is representative.

Record the household's current residence at interview, not birthplace, previous residence, workplace, or migration origin. Prefer the source code and label together, for example `"01 - Province A"`, and preserve meaningful leading zeros. If only a name is available, retain the documented name; if only a code is available, retain the code as a string without inventing a label.

When a code list defines a fixed width, pad codes to that width before joining them to names. Do not impose two digits when the official code list uses another width. Review the full source category set so each source code maps to one name and no valid area is omitted.

Use the geographic classification applicable at the survey date. If comparison with a prior survey reveals that boundaries or classifications changed, do not populate `subnatid1_prev`; report the change for review and document the evidence.

Keep `subnatid1` and `gaul_adm1_code` separate. Do not replace, derive, or validate one through the other as part of constructing `subnatid1`.

Populate `subnatid2` only when `subnatid1` is populated, and continue the hierarchy for lower levels. Lower-level identifiers must be unambiguous within the file; include parent codes when local codes repeat across higher-level areas.

Do not infer geography from PSU, strata, or other sampling identifiers unless survey documentation supplies a deterministic mapping. When geography is suppressed or unavailable for confidentiality, leave it missing and document the limitation. Apply consistent code-label formatting and spelling throughout the survey and, where classifications are comparable, across survey years.

Template implementation:

```stata
gen str subnatid1 = ""
label var subnatid1 "Subnational ID at First Administrative Level"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Code-and-name, code-only, and name-only values are valid when they reflect the source evidence consistently.
- Codes must use the documented code-list width, and each code must map to one area name when names are used.
- `subnatid2` may be populated only when `subnatid1` is populated.
- When `hhid` is available, `subnatid1` ought to be invariant within each household-wave; variation triggers a review warning rather than an automatic error.
- In panel data, `subnatid1` may change across waves because the household moved or the geographic classification changed.
- `subnatid1` and `subnatidsurvey` must not be treated as equivalent unless the survey's identifiable and representative levels actually coincide.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The source subnational hierarchy cannot be identified or mixes administrative and statistical levels without sufficient documentation.
- Boundaries or classifications appear to have changed relative to a prior survey; report the evidence but do not populate `subnatid1_prev`.
- `subnatid1` varies within a household-wave and the difference cannot be explained by data structure or documented survey design.
- Lower-level codes repeat across higher-level areas and cannot be made unambiguous from available source information.
- Source labels, value labels, and external code lists assign different names to the same code.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Treating identifiability at a geographic level as evidence that estimates are representative at that level.
- Forcing a statistical geography into a nonexistent administrative hierarchy.
- Recording birthplace, previous residence, workplace, or migration origin instead of current residence.
- Inferring geography from undocumented sampling codes.
- Forcing every value into a two-digit code or inventing a name when the source provides only one form.
- Populating `subnatid1_prev` when a boundary change is detected instead of reporting it for review.
- Replacing the source-specific `subnatid1` with `gaul_adm1_code` or treating the two as interchangeable.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Defined source geography, representativeness separation, and change warnings | GLD Team |
| 2026-09-24 | 0.2     | Added source-format, code-width, and category-coverage checks | GLADA knowledge audit |
