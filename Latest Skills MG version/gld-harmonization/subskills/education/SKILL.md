---
name: gld-harmonization-education
description: >-
  Stage 3 code-writing subskill for GLD template Section 6, Education. Uses the
  education identification table to code the highest safe educat# target and the
  remaining education variables in the current GLD template.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Education

Write Section 6 of the GLD harmonization do-file.

## Mandatory Manual Review

Before harmonizing any Section 6 variable, you MUST read the complete canonical
[Education manual](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Education.md).
Do not write or revise education harmonization code if the manual cannot be
accessed; stop and report the blocker.

## Inputs

Use the validated education identification report for the highest safe education
attainment target and raw mapping table. Use source metadata and documentation for
other variables such as school attendance, literacy, years, original code, and
ISCED when available.

## Coding Rules

- `ed_mod_age`: code the documented education module universe.
- `school`: current formal attendance, 0/1.
- `literacy`: read/write concept, 0/1, only when retained.
- `educy`: years of completed education; do not let values exceed plausible age.
- Code the highest safe `educat#` target from identification (`educat7`,
  `educat5`, or `educat4`).
- Derive lower-detail education variables using current template logic when the
  higher-detail target exists. Do not independently remap lower-detail variables
  unless the highest safe target itself is lower-detail.
- `educat_orig`: preserve the original education code when a defensible single or
  combined source exists; leave missing and note if split sources cannot be
  combined clearly.
- `educat_isced`: code only when the survey provides enough ISCED information.

## Self-Contained Coding

Education ladders are country- and survey-specific. Code the highest safe
`educat#` target strictly from the validated education identification table and
the current survey documentation. Do not import ladders from other surveys. If a
ladder is ambiguous, add a user review item and flag it in the reviewer-notes
channel for the human reviewer.

## Output

Tagged Stata blocks plus mapping JSON records for every education target.


