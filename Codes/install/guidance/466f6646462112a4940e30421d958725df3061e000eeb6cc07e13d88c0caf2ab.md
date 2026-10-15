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

Compare the sums of the source weight with the population of its universe (the WDI total population, or the population aged 15 and over). Within 10% is close. An annual source weight gives weight = source and no weight_q. A weight for each period gives weight_q = source and weight = source / k with the operation divide_by_periods, where k is the number of periods in the file. With any other result, reason from the design documents and the ratios. These copy/division defaults apply when no documented scale conversion or other design calculation is needed; otherwise use arithmetic with evidence for the resulting scale and time basis.

When the source needs a documented scale conversion or other survey-design calculation, use the operation `arithmetic`. For example, a weight expressed in thousands of people becomes `source * 1000`. State each input's unit, the reason for the factor, and the resulting population universe and time basis. If both a scale conversion and a period adjustment are needed, include both in the formula. The source-weight comparison above describes the untransformed source; review the resulting totals as well. Do not choose a factor merely to force agreement with a population benchmark.

Use the blank rule `blank` for a missing weight. A declared missing code gives a blank result, and a row with every formula column blank stays blank. Use `zero` for a component only when the survey documents that a blank means zero.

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
- For stacked periods, compare the full-file sum and each period sum with the population of the weight's universe. The construction notes use these sums to decide the time basis.

## Escalation triggers

- Several plausible weights exist and their units, universes, or time bases cannot be distinguished.
- Only a household weight is available for an individual-level file and its person-level use is not documented.
- A candidate weight is absent for part of the harmonized population.
- The sums do not decide between an annual weight and a weight for each period, and the design documents do not decide it.

## Common mistakes

- Selecting a weight by variable name alone.
- Treating household and person weights as interchangeable.
- Applying an adult-module weight to people outside its universe.
- Summing a period weight across stacked periods as if it were an annual weight.
- Dividing an annual source weight by the number of periods.
- Confusing a conversion from thousands of people with a change from period to annual weights.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added weight unit, universe, time-basis, and diagnostic rules | GLADA knowledge audit |
| 2026-10-01 | 0.3 | The weight rule: an annual source weight gives weight = source; a weight for each period gives weight_q = source and weight = source / k | Owner (Angelo), B4b |
| 2026-10-14 | 0.4 | Allow documented arithmetic conversions and review the resulting scale and time basis | Owner (Angelo) |
