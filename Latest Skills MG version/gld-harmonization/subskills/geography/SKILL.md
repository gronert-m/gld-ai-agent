---
name: gld-harmonization-geography
description: >-
  Stage 3 code-writing subskill for GLD template Section 3, Geography. Writes
  urban/rural, subnational identifiers, subnatidsurvey, previous-boundary fields,
  strata where present in the current template, and GAUL codes when supported.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Geography

Write Section 3 of the GLD harmonization do-file.

## Mandatory Manual Review

Before harmonizing any Section 3 variable, you MUST read the complete canonical
[Geography manual](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Geography.md).
Do not write or revise geography harmonization code if the manual cannot be
accessed; stop and report the blocker.

## Inputs

Use `gld-identification/subskills/geo-significance` for the validated geographic
significance level and raw variables that code it. Use metadata and documentation
for the remaining geography variables.

## Variables

Follow the current template and schema for `urban`, `subnatid#`,
`subnatidsurvey`, previous-boundary variables, strata, and GAUL variables present
in the current template.

## Coding Rules

- `urban` follows the survey definition and must be 0/1.
- Build `subnatid#` top-down. Do not fill a lower level when its parent is
  missing.
- Use readable string IDs when code and name are available: `code - name`.
- Do not fabricate administrative names or GAUL codes.
- `subnatidsurvey` follows the validated geographic significance decision. If the
  survey is nationally representative only, code the ISO3 country code.
- If significance is `subnatid1 + urban/rural`, construct `subnatidsurvey` from
  the harmonized/admin variable and `urban` after both exist.
- Previous-boundary variables are filled only when documentation clearly
  identifies a boundary change.

## Self-Contained Coding

Admin naming and boundary changes are country-specific. Code `subnatid#` and
`subnatidsurvey` from the current survey's own documentation and labels. Do not
import geography strings from other surveys. Keep obsolete-looking strings only
if the current source uses them, and conform to the current template.

## Output

Tagged Stata blocks plus mapping JSON records, including crosswalk sources and
notes for any code-only geography.
