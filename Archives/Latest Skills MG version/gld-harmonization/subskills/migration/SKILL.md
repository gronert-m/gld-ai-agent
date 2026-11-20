---
name: gld-harmonization-migration
description: >-
  Stage 3 code-writing subskill for GLD template Section 5, Migration. Uses the
  migration identification inventory to write current-template migrated_* Stata
  blocks and mapping JSON when the survey supports them.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Migration

Write Section 5 of the GLD harmonization do-file.

## Mandatory Manual Review

Before harmonizing any Section 5 variable, you MUST read the complete canonical
[Migration manual](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Migration.md).
Do not write or revise migration harmonization code if the manual cannot be
accessed; stop and report the blocker.

## Inputs

Use the validated migration identification report for:

- whether migration questions exist
- the reference time frame
- the raw migration variables and labels

## Coding Rules

- If no migration section exists, keep migration variables missing using the
  template structure and record that in mapping JSON.
- `migrated_mod_age`: code the documented module universe; use 0 only when asked
  of all persons.
- `migrated_ref_time`: use the identified time frame. Use 99 only when the concept
  is lifetime/ever or cannot be expressed as a finite year window per the manual.
- `migrated_binary`: define from the migration concept, not merely from nonmissing
  origin variables.
- Follow-up variables (`migrated_years`, origin, country, urban, reason) are
  filled only for migrants and the module universe.
- Compare origin and current geography only at the same administrative level.
- Do not invent origin names, countries, or category crosswalks.

## Reference Lists

Use the canonical GLD country-code list for `migrated_from_country` (ISO3):
<https://github.com/worldbank/gld/blob/main/Support/D%20-%20Q%20Checks/Single%20survey%20checks/Helper_programs_1.5/ccodes.csv>

Migration modules vary strongly by concept. Code strictly from the validated
migration identification inventory and the survey questionnaire wording; do not
import interpretations from other surveys.

## Output

Tagged Stata blocks plus mapping JSON records with `universe` set for follow-up
variables.
