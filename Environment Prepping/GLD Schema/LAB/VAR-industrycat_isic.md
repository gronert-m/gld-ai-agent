---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-industrycat_isic
canonical_label: "ISIC code of the classification, primary job (7-day ref period)"
variable_name: industrycat_isic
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
  - VAR-industry_orig
derives_to:
  - VAR-industrycat10

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."
  - variable_id: VAR-isic_version
    condition: "Populate isic_version with the revision used for every populated industrycat_isic code."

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
    - "primary"
    - "period"
  typical_section_names:
    - "Labour"
---

## Definition

`industrycat_isic` is the GLD variable for isic code of the classification,
primary job (7-day ref period).

Code of ISIC - 4 for example is Q - Human health and social work activities 86 Human health activities 861 8610 Hospital activities 8620 Medical dental practice activities The four options would be coded as "Q", 8600, 8610, 8620 respectively.

## Conceptual intent

This variable standardizes isic code of the classification,
primary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve a source ISIC code when available. When only `industry_orig` is available, construct `industrycat_isic` only if the original classification can be mapped defensibly to at least a two-digit ISIC code or to an ISIC section letter. Record the ISIC revision in `isic_version`.

Start with source documentation. Then inspect the full observed nonmissing code set, not a sample of common codes. Record a digit census with the storage type, declared width, observed lengths, distinct codes, labels, and case counts. Test these candidate formats when they apply: the raw code as stored; a numeric code restored to its documented width with leading zeros; a documented two- or three-digit group padded on the right; the first four characters of a longer source code; the first two digits plus `00`; and any other transformation supported by the codebook.

Choose the classification and format from this evidence order: explicit source documentation, full-code-set matches to the declared ISIC revision, agreement with a source broad industry variable, label meaning, and consistency with other job or reference-period industry variables. A high match rate alone does not override contradictory documentation or labels.

Store section-level classifications as their ISIC letter. Store numeric classifications as four-character strings and preserve leading zeros. If the full numeric scheme is defensible at its documented detail, format all eligible codes at that detail. If the detailed scheme is not defensible but the first two digits are valid, collapse all eligible numeric codes to the first two digits plus `00`. Restore the source width before taking the first two digits. Apply one level consistently across this survey, job, and reference-period source. Do not mix detailed values with fallback values. Leave codes missing when they remain invalid after the fallback.

Derive `industrycat10` from the same chosen `industrycat_isic` value. Use a separate broad industry variable only as a check unless the detailed source is unavailable, invalid after all supported formats, or contradicted by source documentation. Document any source replacement and the affected cases.

Template implementation:

```stata
gen industrycat_isic = ""
replace industrycat_isic = "" if lstatus != 1
label var industrycat_isic "ISIC code of primary job 7 day recall"
```

## Consistency checks

- Populated values must be stored as strings and preserve leading zeros and ISIC section letters.
- A populated `industrycat_isic` must represent at least a two-digit ISIC mapping or an ISIC section letter and must support the corresponding `industrycat10` value.
- The version and format decision must use the full observed nonmissing `industry_orig` code set.
- Numeric values must use one survey-wide detail or fallback level for this job and reference period.
- Each unmatched code must have a case count and share of nonmissing source observations before it is set to missing.
- `industrycat10` must come from the same chosen classification source when `industrycat_isic` is populated.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original industry classification cannot be mapped defensibly to at least a two-digit ISIC code or an ISIC section letter.
- Any one invalid or unmatched raw code exceeds 1 percent of nonmissing detailed source observations.
- All invalid or unmatched raw codes together exceed 1 percent of nonmissing detailed source observations.
- Plausible padding, truncation, and two-digit fallback formats give conflicting results that the documentation cannot resolve.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Constructing `industrycat_isic` from an original classification that cannot support at least a two-digit ISIC mapping or an ISIC section letter.
- Testing only the most frequent source codes instead of the full observed code set.
- Dropping leading zeros before testing or applying the two-digit fallback.
- Mixing detailed numeric codes and two-digit fallback codes within the same classification source.
- Deriving `industrycat10` from a separate broad variable when the chosen `industrycat_isic` source is usable.
- Filling observations outside the applicable questionnaire universe.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added full-code-set evidence, format hypotheses, consistent fallback, and review thresholds | GLADA knowledge audit |
