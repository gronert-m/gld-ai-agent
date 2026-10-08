---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.2
# ================================================================

# --- Identity ---
variable_id: VAR-ocusec_2
canonical_label: "Sector of activity, secondary job (7-day ref period)"
variable_name: ocusec_2
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: atomic
data_type: categorical_unordered

# --- Allowed output values ---
value_codes:
  - value: 1
    label: "Public sector, Central Government, Army"
  - value: 2
    label: "Private, NGO"
  - value: 3
    label: "State owned"
  - value: 4
    label: "Public or State-owned, but cannot distinguish"
allowed_range: null

# --- Derivation graph ---
derived_from: []
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites:
  - variable_id: VAR-minlaborage
    condition: "Apply the labour-module age universe before constructing this variable."
  - variable_id: VAR-lstatus
    condition: "Populate this job variable only in the employed universe defined by lstatus = 1."

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
    - "enterprise ownership"
    - "institutional sector"
    - "government owned"
    - "state owned"
    - "type of employer"
    - "international organization"
    - "foreign embassy"
    - "cooperative"
    - "household employer"
  typical_section_names:
    - "Labour"
---

## Definition

`ocusec_2` is the GLD variable for sector of activity,
secondary job (7-day ref period).

## Conceptual intent

This variable standardizes sector of activity,
secondary job (7-day ref period) for comparable use across GLD surveys while preserving the scope and reference period defined by the source questionnaire.

## Construction notes

Require an ownership or institutional-sector item that explicitly refers to the secondary job. Also require a documented questionnaire route for secondary-job holders in the seven-day reference period. `lstatus = 1` or evidence of secondary employment alone is not enough to populate `ocusec_2`. If secondary employment exists but the survey has no secondary-job sector detail, leave `ocusec_2` missing. Do not copy the primary-job value.

Map the source enterprise ownership or institutional-sector information as follows:

- Code 1 for government bodies, central or local public administration, and the armed forces.
- Code 2 for privately controlled enterprises, NGOs and international organizations. A public company or public limited company whose shares are publicly traded remains private unless the government controls the enterprise.
- Code 3 for state-owned enterprises, including parastatals and other enterprises where government ownership or control exceeds 50 percent.
- Code 4 only when the source combines public administration and state-owned enterprises and does not permit them to be distinguished.

Review every observed ownership category for the secondary job. Record the source variable, raw code and label, questionnaire or codebook meaning, secondary-job-holder route, and chosen GLD code. Do not omit categories that are excluded or left missing. When a raw label conflicts with the questionnaire or codebook, use the questionnaire or codebook meaning and document the conflict.

Map an international organization to code 2, the same as an NGO. An international organization is, for example, a UN agency, the World Bank, or another multilateral or intergovernmental body. This is the owner's approved decision of 2026-10-08: "Also for ocusec, international organization should be private". An approved decision ranks above the GLD manuals in the authority order of this knowledge base.

Explicitly review foreign embassies, cooperatives, and household employers. If the source evidence supports grouping one of these categories into code 2, document the category and the reason for the grouping. Do not collapse any of them silently into `Private, NGO`. Leave the category missing and flag it for review when the available meaning does not support one of the four GLD codes. When one source category combines an international organization with one of these three categories, document the category and the reason for its code.

Do not derive `ocusec_2` from occupation (ISCO) or industry (ISIC) codes. When the ownership or sector question is asked only of wage employees and therefore excludes own-account and other non-wage workers, classify those excluded workers as private sector (code 2).

Use only the canonical output codes listed above. Source nonresponse, unknown, refused, and not-applicable codes remain standard missing (`.`).

Template implementation:

```stata
gen byte ocusec_2 = .
label var ocusec_2 "Sector of activity secondary job 7 day recall"
label values ocusec_2 lblocusec
```

## Consistency checks

- Every populated value must be one of: 1, 2, 3, 4.
- Publicly traded or public limited companies must map to code 2 unless government control is documented.
- Enterprises with government ownership or control above 50 percent must map to code 3.
- Code 4 requires a combined public/state-owned source category that cannot be separated.
- Every observed ownership category must have a documented mapping or a documented reason for remaining missing.
- Every international organization category maps to code 2. A category that combines it with a foreign embassy, cooperative, or household employer has a documented reason for its code.
- Any foreign embassy, cooperative, or household-employer category mapped to code 2 must have a documented source-based reason.
- Apply the labour-module age universe before constructing this variable.
- A populated value requires `lstatus = 1`, a documented secondary-job-holder route, and a secondary-job ownership response.
- The variable's population and missingness must follow the secondary-job questionnaire universe and skip pattern.

## Escalation triggers

- Source categories or units cannot be mapped to the GLD definition without an unsupported assumption.
- Government participation is reported but the available information does not establish whether government control exceeds 50 percent.
- Secondary employment exists, but the questionnaire does not provide a secondary-job ownership item or route.
- The meaning of a foreign embassy, cooperative, or household-employer category does not support a documented mapping.
- A raw ownership label conflicts with the questionnaire or codebook meaning.
- The questionnaire, data, and documentation imply contradictory universes or reference periods.

## Common mistakes

- Treating source placeholder codes as valid harmonized values.
- Treating a publicly traded or public limited company as public sector solely because its name contains "public."
- Classifying NGOs as public sector.
- Silently grouping a foreign embassy, cooperative, or household employer into code 2.
- Leaving an international organization missing, or mapping it to a code other than 2.
- Deriving institutional sector from ISCO occupation or ISIC industry codes.
- Leaving non-wage workers missing when they were excluded from an employee-only sector question instead of applying the documented private-sector rule.
- Filling observations outside the applicable questionnaire universe.
- Filling `ocusec_2` from primary-job ownership or from a secondary-employment flag without a secondary-job ownership item.
- Mixing primary and secondary jobs or seven-day and 12-month reference periods.
- Applying an undocumented mapping when the source categories are ambiguous.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
| 2026-09-24 | 0.2     | Added exhaustive ownership review and secondary-job routing rules | GLADA knowledge audit |
| 2026-10-08 | 0.3     | International organizations map to code 2, the same as NGOs; foreign embassies, cooperatives and household employers keep the review rule | Owner (Angelo), approved decision of 2026-10-08 |
