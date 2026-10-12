---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-icls_v
canonical_label: "Version of the ICLS followed"
variable_name: icls_v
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
    - "version"
    - "icls"
    - "followed"
  typical_section_names:
    - "Survey and identification"
---

## Definition

`icls_v` is the GLD variable for version of the icls followed.

Defines the labor force definitions used according to the rules set out by the nth International Conference of Labour Statisticians.

## Conceptual intent

This variable standardizes version of the icls followed for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

icls_v is "ICLS-13" by default. It is "ICLS-19" when the questionnaire has questions that exclude the people who produce only for their own consumption from employment. When the questionnaire only identifies own-use producers but still counts them as employed, icls_v stays "ICLS-13".

Read the employment questions of the questionnaire. Questions that exclude own-consumption producers from employment give ICLS-19. Questions that only identify own-use producers, while the questionnaire still counts them as employed, do not change the default. Cite the questions that decide it.

If both `lstatus` and `lstatus_year` are entirely missing, `icls_v` must also be missing. Conversely, if either labour-status variable is populated, `icls_v` must be populated and invariant within the survey.

Template implementation:

```stata
gen icls_v = "ICLS-[##]"
label var icls_v "ICLS version underlying questionnaire questions"
```

## Consistency checks

- Populated values must be stored as strings and must preserve meaningful leading zeros.
- `icls_v` must be populated when either `lstatus` or `lstatus_year` is populated.
- `icls_v` must be missing when both labour-status variables are entirely missing.
- The populated value must be invariant within the survey.
- The value follows the icls_v rule and cites the questions that decide it.
- When own-use production is collected, verify whether own-use-only producers are excluded from or counted in employment after separating market-oriented production.
- ICLS-19 needs questions that exclude own-consumption producers from employment.
- When either labour-status variable is used, `icls_v` must remain populated with the same documented resolution for every observation.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Populating `icls_v` when both labour-status variables are missing.
- Leaving `icls_v` missing when either labour-status variable is populated.
- Inferring the resolution from a variable label or a general statement of ILO alignment alone.
- Setting ICLS-19 when the questionnaire only identifies own-use producers and still counts them as employed.
- Assuming that all agricultural production is always included in employment or always excluded from employment.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added bidirectional consistency with labour-status variables | GLD Team |
| 2026-09-24 | 0.2     | Added the evidence hierarchy and own-use production diagnostic | GLADA knowledge audit |
| 2026-10-01 | 0.3 | ICLS-13 by default; ICLS-19 when the questionnaire excludes own-consumption producers from employment | Owner (Angelo), B4b |
