---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-educat_orig
canonical_label: "Original education code"
variable_name: educat_orig
module_id: MOD-EDU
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
prerequisites:
  - variable_id: VAR-ed_mod_age
    condition: "Apply the education-module age universe before constructing this variable."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "original"
    - "education"
    - "code"
  typical_section_names:
    - "Education"
---

## Definition

`educat_orig` is the GLD variable for original education code.

Code if there is a single original education variable (as is in most cases). If there are two or more variables, leave missing, make a note of it.

## Conceptual intent

This variable standardizes original education code for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Populate `educat_orig` only when one source variable supplies the original education code for the applicable universe. Convert its values to strings without changing the source codes. Preserve meaningful leading zeros.

If the education classification combines two or more source variables, such as separate attendee and non-attendee questions or a level and grade pair, leave `educat_orig` blank and document the inputs. Do not concatenate several codes into a new value that did not exist in the source.

Template implementation:

```stata
gen educat_orig = ""
label var educat_orig "Original survey education code"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- Apply the education-module age universe before constructing this variable.
- Each populated value must reproduce one source education code exactly apart from its string storage type.
- The variable must remain blank when the harmonized education classification uses more than one source variable.
- The variable's population and missingness must follow the questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.
- More than one source variable contributes and no single original code represents the construction.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Filling observations outside the applicable questionnaire universe.
- Replacing original codes with harmonized labels or recoded education levels.
- Concatenating level, grade, or split-universe codes into a fabricated original code.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added single-source preservation and multi-source rules | GLADA knowledge audit |
