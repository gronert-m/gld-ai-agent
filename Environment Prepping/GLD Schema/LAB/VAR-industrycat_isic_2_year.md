---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-industrycat_isic_2_year
canonical_label: "ISIC code of the classification, secondary job (12 month ref period)"
variable_name: industrycat_isic_2_year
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
  - VAR-industry_orig_2_year
derives_to:
  - VAR-industrycat10_2_year

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus_year
    condition: "Populate this job variable only in the employed universe defined by lstatus_year = 1."
  - variable_id: VAR-isic_version
    condition: "Populate isic_version with the revision used for every populated industrycat_isic_2_year code."

# --- Cross-references ---
rules: []
exceptions: []
external_standards:
  - "United Nations International Standard Industrial Classification (ISIC), using the revision declared in isic_version"

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "isic"
    - "code"
    - "classification"
    - "secondary"
    - "month"
  typical_section_names:
    - "Labour"
---

## Definition

`industrycat_isic_2_year` is the GLD variable for isic code of the classification, secondary job (12 month ref period).

See industrycat_isic

## Conceptual intent

This variable standardizes isic code of the classification, secondary job (12 month ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve a valid annual secondary-job source ISIC code when available. When only `industry_orig_2_year` is available, construct `industrycat_isic_2_year` only if the original classification can be mapped defensibly to at least a two-digit ISIC code or to an ISIC section letter. Record the revision in `isic_version`.

Start with source documentation. Then inspect the full observed nonmissing annual secondary-job code set. Record a digit census with the storage type, declared width, observed lengths, distinct codes, labels, and case counts. Test these candidate formats when they apply: the raw code as stored; a numeric code restored to its documented width with leading zeros; a documented two- or three-digit group padded on the right; the first four characters of a longer source code; the first two digits plus `00`; and any other transformation supported by the codebook.

Choose the classification and format from this evidence order: explicit source documentation, full-code-set matches to the declared ISIC revision, agreement with a source broad industry variable, label meaning, and consistency with the other job and reference-period variables. Do not assume that those other variables use the same system or format.

Store section-level classifications as their ISIC letter. Store numeric classifications as four-character strings and preserve leading zeros. If the full numeric scheme is defensible at its documented detail, format all eligible codes at that detail. If the detailed scheme is not defensible but the first two digits are valid, collapse all eligible numeric codes to the first two digits plus `00`. Restore the source width before taking the first two digits. Apply one level consistently to the annual secondary-job source. Leave codes missing when they remain invalid after the fallback.

Derive `industrycat10_2_year` from the same chosen `industrycat_isic_2_year` value. Use a separate broad variable only as a check unless the detailed source is unavailable, invalid after all supported formats, or contradicted by source documentation. Document any source replacement and the affected cases.

Template implementation:

```stata
gen industrycat_isic_2_year = ""
label var industrycat_isic_2_year "ISIC code of secondary job 12 month recall"
```

## Consistency checks

- Populated values must be stored as strings and preserve leading zeros and ISIC section letters.
- A populated `industrycat_isic_2_year` must represent at least a two-digit ISIC mapping or an ISIC section letter.
- The version and format decision must use the full observed nonmissing `industry_orig_2_year` code set.
- Numeric values must use one detail or fallback level for the annual secondary-job source.
- Each unmatched code must have a case count and share of nonmissing source observations before it is set to missing.
- `industrycat10_2_year` must come from the same chosen classification source when `industrycat_isic_2_year` is populated.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus_year = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Any one invalid or unmatched raw code exceeds 1 percent of nonmissing detailed source observations.
- All invalid or unmatched raw codes together exceed 1 percent of nonmissing detailed source observations.
- Plausible padding, truncation, and two-digit fallback formats give conflicting results that the documentation cannot resolve.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Testing only the most frequent source codes instead of the full observed code set.
- Assuming that another job or reference period supplies the same format without checking it.
- Mixing detailed numeric codes and two-digit fallback codes within the annual secondary-job source.
- Deriving `industrycat10_2_year` from a separate broad variable when the chosen `industrycat_isic_2_year` source is usable.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added full-code-set evidence, format hypotheses, consistent fallback, and review thresholds | GLADA knowledge audit |
