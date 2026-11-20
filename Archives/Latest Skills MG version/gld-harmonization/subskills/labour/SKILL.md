---
name: gld-harmonization-labour
description: >-
  Stage 3 code-writing subskill for GLD template Section 8, Labour. Uses
  validated identification decisions for lstatus, classification versions,
  weights, and IDs, then writes remaining labour variable blocks from the current
  Labor manual, source metadata, and documentation.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Labour

Write Section 8 of the GLD harmonization do-file.

## Mandatory Manual Review

Before harmonizing any Section 8 variable, you MUST read the complete canonical
[Labor manual](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Labor.md).
Do not write or revise labour harmonization code if the manual cannot be
accessed; stop and report the blocker.

## Inputs From Identification

Use validated decisions for:

- `lstatus` and ICLS concept
- ISIC/ISCO classification versions and source variables
- IDs and weights where labour code depends on them
- education/migration decisions only where labour variables depend on those
  concepts

If the `lstatus` decision is missing or inconsistent, stop and return to
`gld-identification`.

## Coding Rules

- `lstatus`: implement the validated 7-day condition table in branch order. Do not
  re-decide ICLS or employment logic inside this skill.
- Annual/12-month labour status: code only when the survey supports the annual
  concept and the identification report/documentation provides enough evidence.
- Employment, unemployment, and inactivity follow-up variables must respect their
  universes.
- Job characteristics are filled only for workers/jobs to which the source
  question applies.
- Industry and occupation variables must use the validated source variables and
  classification versions; do not mix versions without a documented crosswalk.
- Earnings variables must preserve reported periodicity and units before any
  current-template conversion. Record non-obvious annualization or aggregation.
- Secondary-job variables are coded only when the survey asks about a second job.
- Keep variables missing when the concept is not collected; do not manufacture
  labour details from adjacent questions.

## Variable-Level Decisions Still Made Here

The identification stage does not choose every labour variable. This stage still
selects and maps raw variables for details such as contract type, employer type,
hours, wages, benefits, job tenure, firm size, unemployment search, availability,
and reason variables. Make those decisions from questionnaire wording, metadata,
manual definitions, and precedents.

## Reference Lists

Validate ISIC/ISCO codes against the canonical GLD universes:

- ISIC: <https://github.com/worldbank/gld/blob/main/Support/D%20-%20Q%20Checks/Single%20survey%20checks/Helper_programs_1.5/isic_codes.txt>
- ISCO: <https://github.com/worldbank/gld/blob/main/Support/D%20-%20Q%20Checks/Single%20survey%20checks/Helper_programs_1.5/isco_codes.txt>

Use the validated ind-occ-class versions and source variables. Stage 3 is
self-contained to the survey's own year folder; when documentation conflicts with
the current schema or Labor manual, use the current source and add a user review
item rather than importing another survey's code.

## Output

Tagged Stata blocks plus mapping JSON records for every Labour target, including
explicit universes and low-confidence review items.
