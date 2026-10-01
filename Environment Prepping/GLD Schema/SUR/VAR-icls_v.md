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

Populate `icls_v` with the ICLS resolution used to construct `lstatus` or `lstatus_year`. Use evidence in this order: explicit official documentation that names the resolution; questionnaire wording and routing; retained raw questions and their cross-tabulations; and an official summary status as supporting evidence. A variable label or a general claim of ILO alignment is not enough.

Apply an own-use diagnostic when the questionnaire contains production for household use. First determine whether the questionnaire and retained data separate market-oriented production from own-use or household-consumption production. Excluding own-use-only producers after this separation supports ICLS-19. Counting qualifying own-use production as work supports ICLS-13. Treat this result as evidence and reconcile it with the higher-priority sources. If the route exists but its treatment is unclear, cross-tabulate own-use and market orientation against the constructed and official summary employment measures, then document any conflict.

Also review temporary-absence wording and routing as part of the questionnaire evidence. Do not assign a resolution from one item when the full employment boundary points to another resolution.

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
- The ICLS determination must follow the stated evidence hierarchy and cite the evidence used.
- When own-use production is collected, verify whether own-use-only producers are excluded from or counted in employment after separating market-oriented production.
- The treatment of own-use production must be consistent with the populated ICLS resolution or have a documented explanation.
- When either labour-status variable is used, `icls_v` must remain populated with the same documented resolution for every observation.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- The questionnaire and survey documentation do not support a defensible ICLS determination.
- Official documentation and the observed treatment of own-use production support different ICLS resolutions.
- The questionnaire separates own-use from market-oriented production, but the retained data cannot show how own-use-only producers enter employment.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Populating `icls_v` when both labour-status variables are missing.
- Leaving `icls_v` missing when either labour-status variable is populated.
- Inferring the resolution from a variable label or a general statement of ILO alignment alone.
- Ignoring the split between own-use and market-oriented production when the questionnaire collects it.
- Assuming that all agricultural production is always included in employment or always excluded from employment.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-08-04 | 0.1     | Added bidirectional consistency with labour-status variables | GLD Team |
| 2026-09-24 | 0.2     | Added the evidence hierarchy and own-use production diagnostic | GLADA knowledge audit |
