---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.5
# ================================================================

# --- Identity ---
variable_id: VAR-age
canonical_label: "Age in years"
variable_name: age
module_id: MOD-DEM
gld_version: "1.0"
schema_version: "0.5"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_integer

# --- Allowed output values ---
value_codes: null
allowed_range:
  min: 0
  max: 200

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
    - "years"
  typical_section_names:
    - "Demography"

# --- Binding rules compiled into the variable contract ---
binding:
  source_policy:
    options:
      - id: exact_age_years
        source_kind: exact
        allowed_transforms: []
        required_transforms: []
        fallback_after: []
        evidence_requirements:
          - unit_years
      - id: age_from_dates
        source_kind: components
        allowed_transforms:
          - arithmetic
        required_transforms:
          - arithmetic
        fallback_after:
          - exact_age_years
        evidence_requirements:
          - birth_component_role
          - interview_component_role
          - date_units_and_formats
          - interview_reference_date
          - completed_years_calendar_logic
      - id: age_band_years
        source_kind: interval
        allowed_transforms:
          - imputation
        required_transforms:
          - imputation
        fallback_after:
          - exact_age_years
          - age_from_dates
        evidence_requirements:
          - printed_interval_bounds
      - id: no_usable_source
        source_kind: none
        allowed_transforms: []
        required_transforms: []
        fallback_after:
          - exact_age_years
          - age_from_dates
          - age_band_years
        evidence_requirements: []
  imputation_policy:
    source_options:
      - age_band_years
    declaration_required: true
    bounds_evidence: value_label_or_question_option
    closed_interval: lower_integer_median
    open_upper_interval: lower_bound
    open_lower_interval: forbidden
---

## Definition

`age` is the GLD variable for age in years.

## Conceptual intent

This variable standardizes age in years for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Use a source variable that records exact age in completed years when one is available. Confirm whether the source is an exact age or an age group and whether special values represent infants, unknown age, or nonresponse. Preserve an exact reported age in years. If exact age is stored as numeric text, convert it to numeric only when every ordinary value converts losslessly; explicitly declare nonnumeric placeholders as missing. This changes storage representation, not the age concept, so it does not count as age inference.

When no usable exact reported age exists, calculate age from retained birth and interview dates only when the source documentation supports that calculation and identifies the interview reference date.

The runtime verifies that every selected date component is mapped and used by the final code, but it does not interpret date units or formats and does not prove completed-years calendar arithmetic. The human reviewer must confirm which components represent birth and interview dates, their units and formats, the applicable interview reference date, and that the formula subtracts a year when the interview date falls before the birthday in that year.

Use age bands only when neither a usable exact-age source nor supported date components are available. The band code may be numeric or text, but each observed interval category must match an exact source code and printed questionnaire option or value label. For a closed integer band, assign its lower integer median: `floor((lower + upper) / 2)`. For the final open-ended upper band, assign its lower bound; for example, map 85 years and above to 85. Declare this operation as an imputation in the variable card and retain the printed bounds as evidence. The human reviewer must confirm the agent's documented claim that the preferred sources were unavailable or unusable.

Keep source placeholder and unknown values missing. Do not infer age from school level, marital status, labour-force routing, household relationship, or another proxy.

Template implementation:

```stata
gen age = .
label var age "Individual age"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Numeric text used as exact age must convert losslessly; an undeclared nonnumeric value is not a valid exact-age source value.
- Populated values must be whole years and must be nonnegative.
- Keep age between 0 and 200 inclusive. The official GLD manual rejects ages above 120; the owner set 200 for this pipeline on 2026-10-02: "Dont restrict the age!! Use 200 as the age cap". A value above 200 or below 0 is a review flag with its count, not a fail.
- A closed age band must use `floor((lower + upper) / 2)`; the final open-ended upper band must use its lower bound.
- Numeric and text band codes must retain their source type and identity when they are matched to printed bounds.
- An age-band construction must carry an imputation declaration and evidence that exact age and supported date components were unavailable or unusable.
- A date-based construction must use the documented interview reference date and must agree with a retained reported age when both exist.
- For a date-based construction, dependency checks do not verify calendar semantics; the reviewer must confirm the component roles, date units and formats, interview reference date, and completed-years formula.
- When none of the three source forms is usable, leave `age` missing and document where each source form was checked.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The source provides age groups, but the printed bounds cannot be verified or a preferred exact-age or date-component source may also be available.
- Reported age and a supported date-based age conflict and the source documentation does not identify which is authoritative.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Treating a failed numeric-text conversion as ordinary missingness without declaring and reviewing the source token.
- Filling observations outside the applicable questionnaire universe.
- Using age bands while a usable exact-age or supported date-component source exists.
- Replacing an age group with a point value without declaring the imputation.
- Using the midpoint of an open-ended upper band instead of its lower bound.
- Inferring age from education, work, marital status, or household relationship.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added exact-age evidence, declared-imputation, unit, and proxy safeguards | GLADA knowledge audit |
| 2026-09-24 | 0.3     | Bound exact-age precedence and deterministic closed/open age-band imputation | GLD Team decision |
| 2026-09-24 | 0.4     | Made every date-component semantic duty explicit and review-required | GLD Team decision |
| 2026-09-24 | 0.5     | Covered lossless numeric-text exact ages and exact identity for text-coded age bands | GLD Team decision |
| 2026-10-02 | 0.6     | Set the age cap of this pipeline to 200; the official GLD manual rejects ages above 120 | Owner decision |
