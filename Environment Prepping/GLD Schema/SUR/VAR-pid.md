---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-pid
canonical_label: "Personal ID"
variable_name: pid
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
derived_from:
  - VAR-hhid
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
    - "person number"
    - "member number"
    - "within-household number"
    - "individual identifier"
    - "person ID"
    - "line number"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`pid` is the GLD variable for personal id.

## Conceptual intent

This variable standardizes personal id for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Store `pid` as a string. Prefer a complete source person identifier that uniquely identifies individuals in the harmonized file. Preserve meaningful leading zeros.

`hhid` is a preferred construction input when no complete source person identifier exists, but it is not a prerequisite for `pid`. When `hhid` is available, construct `pid` by concatenating `hhid` with a fixed-width household-member or line number. Document every component, its order, width, and padding. For example, `hhid = "00702014"` and member number 3 at width 2 produce `pid = "0070201403"`.

Test candidate person keys from the smallest to the largest. Use duplicate-record diagnostics to show which shorter candidate fails and which complete key succeeds. Keep a runtime uniqueness check after construction, such as `isid pid` for a cross-section or `isid pid wave` for person-wave records.

When `hhid` is wholly unavailable but the source contains only a within-household number that repeats across households, create `pid` as a survey-wide running number across all person records. Generate it once on the finalized person-record dataset using the documented released record order, store it as a string, and comment the construction clearly in the harmonization code. This synthetic identifier is specific to that harmonized release: it must not be used for household reconstruction, linkage to the source member number, longitudinal linkage, or comparison across differently sorted or filtered releases.

Do not convert identifiers through floating-point values or scientific notation. Except for the documented running-number fallback above, do not generate `pid` from row order or unstable sequential grouping.

When harmonization-prep proves that distinct retained person records share the best source key, it may add the content-stable technical component `dup_seq` as a **person disambiguator**. This component belongs in `pid` but never in `hhid`. It must be derived from a canonical ordering of the retained row contents rather than source-file row order. If the duplicate bucket is unresolved, the resulting `pid` is provisional and release-specific: it provides uniqueness for processing but must not be used for longitudinal linkage or compared across releases. The duplicate-resolution report must keep that limitation visible.

In panel data, prefer a stable source person identifier over `hhid` plus household-member number because people may change households. Preserve stable `pid` across waves and use (`pid`, `wave`) as the person-wave record key. If no stable panel-person identifier exists, do not claim longitudinal person linkage.

If no defensible source or synthetic person identifier can be constructed, leave `pid` entirely missing and document the limitation. This produces a review warning rather than invalidating supported aggregate analysis.

Template implementation:

```stata
gen  pid = ""
label var pid "Individual ID"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- If `pid` is available, every individual record must have a nonmissing, nonblank value; partial missingness is not allowed.
- In cross-sectional data, `pid` must be unique across the harmonized file.
- In panel data, `pid` must remain stable across waves and (`pid`, `wave`) must uniquely identify person-wave records.
- The harmonization code must run the uniqueness check that matches the file structure after constructing `pid`.
- A synthetic running `pid` must be documented as release-specific and must not be presented as a household or longitudinal identifier.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- `pid` is duplicated in a cross-section or (`pid`, `wave`) is duplicated in panel data.
- The smallest complete key differs across modules or periods and cannot be reconciled.
- A purported panel-person identifier changes across waves or cannot support defensible longitudinal linkage.
- No defensible person identifier can be constructed; leave `pid` entirely missing, document the limitation, and continue with supported aggregate analysis.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Treating a repeating within-household number as survey-wide unique.
- Concatenating `hhid` and a variable-width member number without documented padding.
- Claiming uniqueness without a duplicate-record diagnostic or runtime `isid` check.
- Using a synthetic running `pid` as evidence of household membership or longitudinal identity.
- Regenerating a running `pid` after sorting, filtering, or changing the person-record dataset without documenting that identifiers changed.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added person-key hierarchy, panel stability, and synthetic running-ID fallback | GLD Team |
| 2026-09-24 | 0.2     | Added candidate-key diagnostics and runtime uniqueness checks | GLADA knowledge audit |
