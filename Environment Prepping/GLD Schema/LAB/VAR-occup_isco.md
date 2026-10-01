---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-occup_isco
canonical_label: "ISCO code of the classification, primary job (7-day ref period)"
variable_name: occup_isco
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
  - VAR-occup_orig
derives_to:
  - VAR-occup

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."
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

`occup_isco` is the GLD variable for isco code of the classification,
primary job (7-day ref period).

## Conceptual intent

This variable standardizes isco code of the classification,
primary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Preserve a valid source ISCO code when its revision is known. When only `occup_orig` is available, construct `occup_isco` only if the original classification can be mapped defensibly to at least two-digit ISCO. Populate `isco_version` with the revision used and validate the full observed code set against that revision.

Start with source documentation. Record a digit census with the storage type, declared width, observed lengths, distinct nonmissing codes, labels, and case counts. Test these candidate formats when they apply: the raw code as stored; a numeric code restored to a documented four-digit width with leading zeros; a true three-digit group plus one trailing zero; a true two-digit group plus two trailing zeros; the first four characters of a longer source code; the first two digits plus `00`; and any other transformation supported by the codebook.

Choose the revision and format from this evidence order: explicit source documentation, full-code-set matches to the declared ISCO revision, agreement with a source major-group variable, label meaning, and consistency with other job or reference-period occupation variables. A high match rate alone does not override contradictory documentation or labels.

For ISCO-88 and ISCO-08, store codes as four-character strings. Use the source's true granularity. A two-digit sub-major group such as 51 becomes `"5100"`, a three-digit minor group such as 511 becomes `"5110"`, and a four-digit unit group remains unchanged. Do not left-pad a true two- or three-digit group to a deeper level. Use leading-zero padding only when the evidence shows that numeric storage dropped a leading zero. Preserve meaningful leading zeros and document the original source depth.

If the full scheme is defensible at its documented detail, use that detail for all eligible records. If the detailed scheme is not defensible but the first two digits are valid, collapse all eligible records to the first two digits plus `00`. Restore the correct source width before taking the first two digits. Do not mix detailed codes with fallback codes within this survey, job, and reference-period source. Leave values missing when they remain invalid after the fallback.

If the only usable source is a one-digit ISCO major group, leave `occup_isco` missing and map that source directly to `occup`. A genuine other or unspecified source occupation may map to `occup = 99`, but an unspecified or nonclassifiable code must not be stored as `occup_isco`.

Derive `occup` from the same chosen `occup_isco` value. Use a separate broad occupation variable only as a check unless the detailed source is unavailable, invalid after all supported formats, or contradicted by source documentation. Document any source replacement and the affected cases.

Occupation describes the person's kind of work, job title, tasks, and duties. Do not classify the economic activity of the employer, enterprise, or company as occupation.

Template implementation:

```stata
gen occup_isco = ""
replace occup_isco = "" if lstatus != 1
label var occup_isco "ISCO code of primary job 7 day recall"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- For ISCO-88 and ISCO-08, every populated value must contain exactly four numeric characters and represent at least a two-digit ISCO mapping.
- Every populated value must belong to the classification universe declared in `isco_version`.
- When `occup_isco` is populated, `isco_version` must be populated.
- The revision and format decision must use the full observed nonmissing `occup_orig` code set.
- Values must use one detail or fallback level for the primary-job, seven-day source.
- Each unmatched code must have a case count and share of nonmissing source observations before it is set to missing.
- `occup` must agree with the ISCO major group: leading digits 1-9 map to matching codes 1-9, while leading digit 0 maps to code 10. A valid `occup_isco` must not derive `occup = 99`.
- Apply the labour-module age universe before constructing this variable.
- Populate this job variable only in the employed universe defined by lstatus = 1.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The original occupation classification cannot be mapped defensibly to at least two-digit ISCO.
- The ISCO revision is unknown or the code cannot be validated against the declared revision.
- Multiple source depths produce an ambiguous padded code and the original depth is undocumented.
- Any one invalid or unmatched raw code exceeds 1 percent of nonmissing detailed source observations.
- All invalid or unmatched raw codes together exceed 1 percent of nonmissing detailed source observations.
- Plausible leading-zero, trailing-zero, truncation, and two-digit fallback formats give conflicting results that the documentation cannot resolve.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Constructing `occup_isco` from an original classification that cannot support at least a two-digit ISCO mapping.
- Creating `occup_isco` from a one-digit major group instead of mapping directly to `occup`.
- Dropping meaningful leading zeros or failing to pad a supported broad group to four characters.
- Left-padding a true two- or three-digit group and thereby changing its ISCO level.
- Testing only the most frequent source codes instead of the full observed code set.
- Mixing detailed codes and two-digit fallback codes within the same classification source.
- Deriving `occup` from a separate broad source when the chosen `occup_isco` source is usable.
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
