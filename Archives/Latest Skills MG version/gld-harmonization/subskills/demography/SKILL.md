---
name: gld-harmonization-demography
description: >-
  Stage 3 code-writing subskill for GLD template Section 4, Demography. Writes
  household size, age, sex, relationship, marital status, and disability fields
  using current schema, manuals, and source metadata.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Demography

Write Section 4 of the GLD harmonization do-file.

## Mandatory Manual Review

Before harmonizing any Section 4 variable, you MUST read the complete canonical
[Demography manual](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Demography.md).
Do not write or revise demography harmonization code if the manual cannot be
accessed; stop and report the blocker.

## Variables

Follow the current template and schema for demography targets, including `hsize`,
`age`, `male`, relationship-to-head variables, `marital`, and disability
variables.

## Coding Rules

- `hsize`: prefer a reliable raw household-size variable; otherwise derive from
  validated `hhid`. If raw and derived disagree, use the documented/defensible
  choice and note it.
- `age`: code completed years; keep impossible values missing per schema.
- `male`: code 1 male, 0 female; inspect labels, not numeric assumptions.
- Relationship: map raw relationship to current GLD categories; check one head
  per household where feasible.
- `marital`: this is a Stage 3 variable-level decision. Identify the raw marital
  variable from labels/questionnaire and map categories to current GLD codes.
- Disability: code only retained functional-difficulty questions that match the
  manual concept; do not infer missing disability domains from unrelated health
  questions.

## Self-Contained Coding

For `marital` and relationship mappings, decide from the current survey labels,
questionnaire, and current schema. Do not import maps from other surveys. If a
category cannot be mapped defensibly, record it in `unmapped_raw_values` and add a
user review item.

## Output

Tagged Stata blocks plus mapping JSON records with explicit value maps and
unmapped raw codes.
