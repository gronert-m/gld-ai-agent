---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-occup_isco_2_year
canonical_label: "ISCO code of the classification, secondary job (12 month ref period)"
variable_name: occup_isco_2_year
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: derived_preferred
data_type: string

# --- Allowed output values ---
value_codes: null
allowed_range: null

# --- Derivation graph ---
derived_from:
  - VAR-occup_orig_2_year
derives_to:
  - VAR-occup_2_year

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus_year
    condition: "Populate this job variable only in the employed universe defined by lstatus_year = 1."
  - variable_id: VAR-isco_version
    condition: "Populate isco_version whenever this variable contains an ISCO code."

# --- Cross-references ---
rules: []
exceptions: []
external_standards:
  - "International Labour Organization International Standard Classification of Occupations (ISCO), using the revision declared in isco_version"

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "isco"
    - "occupation code"
    - "ISCO classification"
    - "what kind of work do you do"
    - "main tasks and duties"
    - "job title"
  typical_section_names:
    - "Labour"
---

## Definition

`occup_isco_2_year` is the GLD variable for isco code of the classification, secondary job (12 month ref period).

See occup_isco

## Conceptual intent

This variable standardizes isco code of the classification, secondary job (12 month ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve a valid annual secondary-job source ISCO code when its revision is known. When only `occup_orig_2_year` is available, construct `occup_isco_2_year` only if the original classification can be mapped defensibly to at least two-digit ISCO. Populate `isco_version` with the revision used and validate the full observed annual secondary-job code set against that revision.

Start with source documentation. Record a digit census with the storage type, declared width, observed lengths, distinct nonmissing codes, labels, and case counts. Test these candidate formats when they apply: the raw code as stored; a numeric code restored to a documented four-digit width with leading zeros; a true three-digit group plus one trailing zero; a true two-digit group plus two trailing zeros; the first four characters of a longer source code; the first two digits plus `00`; and any other transformation supported by the codebook.

Choose the revision and format from this evidence order: explicit source documentation, full-code-set matches to the declared ISCO revision, agreement with a source major-group variable, label meaning, and consistency with the other job and reference-period variables. Do not assume that those other variables use the same system or format.

For ISCO-88 and ISCO-08, store codes as four-character strings. Use the source's true granularity. Add one trailing zero to a true three-digit group and two trailing zeros to a true two-digit group. Use leading-zero padding only when the evidence shows that numeric storage dropped a leading zero. Preserve meaningful leading zeros and document the original source depth.

If the full scheme is defensible at its documented detail, use that detail for all eligible records. If the detailed scheme is not defensible but the first two digits are valid, collapse all eligible records to the first two digits plus `00`. Restore the correct source width before taking the first two digits. Do not mix detailed codes with fallback codes within the annual secondary-job source. Leave values missing when they remain invalid after the fallback.

If the only usable source is a one-digit ISCO major group, leave `occup_isco_2_year` missing and map that source directly to `occup_2_year`. An unspecified or nonclassifiable code must not be stored as `occup_isco_2_year`.

Derive `occup_2_year` from the same chosen `occup_isco_2_year` value. Use a separate broad variable only as a check unless the detailed source is unavailable, invalid after all supported formats, or contradicted by source documentation. Document any source replacement and the affected cases.

Occupation describes the person's kind of work, job title, tasks, and duties. Do not classify the economic activity of the employer, enterprise, or company as occupation.

Template implementation:

```stata
gen occup_isco_2_year = ""
label var occup_isco_2_year "ISCO code of secondary job 12 month recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- For ISCO-88 and ISCO-08, every populated value must contain exactly four numeric characters and represent at least a two-digit ISCO mapping.
- Every populated value must belong to the classification universe declared in `isco_version`.
- When `occup_isco_2_year` is populated, `isco_version` must be populated.
- The revision and format decision must use the full observed nonmissing `occup_orig_2_year` code set.
- Values must use one detail or fallback level for the annual secondary-job source.
- Each unmatched code must have a case count and share of nonmissing source observations before it is set to missing.
- `occup_2_year` must agree with the ISCO major group: leading digits 1-9 map to matching codes 1-9, while leading digit 0 maps to code 10. A valid `occup_isco_2_year` must not derive `occup_2_year = 99`.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original occupation classification cannot be mapped defensibly to at least two-digit ISCO.
- The ISCO revision is unknown or the code cannot be validated against the declared revision.
- Any one invalid or unmatched raw code exceeds 1 percent of nonmissing detailed source observations.
- All invalid or unmatched raw codes together exceed 1 percent of nonmissing detailed source observations.
- Plausible leading-zero, trailing-zero, truncation, and two-digit fallback formats give conflicting results that the documentation cannot resolve.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Constructing `occup_isco_2_year` from an original classification that cannot support at least a two-digit ISCO mapping.
- Creating `occup_isco_2_year` from a one-digit major group instead of mapping directly to `occup_2_year`.
- Dropping meaningful leading zeros or failing to pad a supported broad group to four characters.
- Left-padding a true two- or three-digit group and thereby changing its ISCO level.
- Testing only the most frequent source codes instead of the full observed code set.
- Mixing detailed codes and two-digit fallback codes within the annual secondary-job source.
- Deriving `occup_2_year` from a separate broad source when the chosen `occup_isco_2_year` source is usable.
- Treating an unspecified or nonclassifiable occupation as a valid ISCO code.
- Classifying the employer's economic activity instead of the person's work, tasks, and duties.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Documented ISCO version, depth, formatting, and concordance rules | GLD Team |
| 2026-09-24 | 0.2     | Added full-code-set evidence, format hypotheses, consistent fallback, and review thresholds | GLADA knowledge audit |
