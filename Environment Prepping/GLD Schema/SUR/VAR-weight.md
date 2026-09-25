---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-weight
canonical_label: "Survey weights"
variable_name: weight
module_id: MOD-SUR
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
prerequisites: []

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "survey"
    - "weights"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`weight` is the survey sampling weight for the main analysis universe and time basis represented by the harmonized file.

## Conceptual intent

This variable lets analysts expand individual records to the population covered by the survey. Its meaning depends on the source weight's unit, universe, and time basis.

## Construction notes

Identify all source weight candidates. For each candidate, establish whether it is a person or household weight, which people receive it, and whether it represents one month, one quarter, one wave, or the full survey year. Prefer a person weight for an individual-level GLD file. Do not treat a household weight as a person weight without design evidence that supports that use.

Require universe evidence from the source label, technical report, sampling documentation, or observed file coverage. A weight found only in an adult or labor module does not automatically cover children or people in other modules. Leave records outside the documented weight universe missing and explain the gap.

Preserve delivered monthly and quarterly weights in `weight_m` and `weight_q`. Construct or rescale `weight` for an annual stacked file only when survey design evidence supports an annual adjustment. A benchmark comparison or fitted divisor can validate the time basis and reveal likely stacking. It is diagnostic evidence, not a universal instruction to divide every period weight.

Template implementation:

```stata
gen weight = .
label var weight "Survey sampling weight"
```

## Consistency checks

- Populated values must be numeric and must exclude source placeholder codes.
- Populated weights must have a documented person or household unit, population universe, and time basis.
- Missingness must match the documented weight universe across all merged modules.
- Nonpositive values and extreme discontinuities must be reviewed against the source documentation.
- Benchmark totals must use a population with the same universe and reference year as the weight.
- For stacked periods, compare full-file and period-specific weighted totals. Use divisor tests only as validation evidence for a documented adjustment.

## Escalation triggers

- Several plausible weights exist and their units, universes, or time bases cannot be distinguished.
- Only a household weight is available for an individual-level file and its person-level use is not documented.
- A candidate weight is absent for part of the harmonized population.
- Period stacking is indicated but no source evidence supports an annual adjustment.

## Common mistakes

- Selecting a weight by variable name alone.
- Treating household and person weights as interchangeable.
- Applying an adult-module weight to people outside its universe.
- Summing a period weight across stacked periods as if it were an annual weight.
- Dividing by the number of periods only because a benchmark ratio is close to that number.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added weight unit, universe, time-basis, and diagnostic rules | GLADA knowledge audit |
