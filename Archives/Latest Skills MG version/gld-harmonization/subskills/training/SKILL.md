---
name: gld-harmonization-training
description: >-
  Stage 3 code-writing subskill for GLD template Section 7, Training. Writes
  vocational-training variables and their follow-up details using source
  documentation and current schema.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Training

Write Section 7 of the GLD harmonization do-file.

## Mandatory Manual Review

Before harmonizing any Section 7 variable, you MUST read the complete canonical
[Training manual](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Training.md).
Do not write or revise training harmonization code if the manual cannot be
accessed; stop and report the blocker.

## Coding Rules

- `vocational`: code 1/0 only when the survey has a retained vocational or
  training participation question matching the manual concept.
- Follow-up variables are filled only when `vocational == 1` and within the
  module universe.
- Training length lower/upper bounds must be ordered and must reflect the unit in
  the current template/manual.
- Preserve original field codes for `vocational_field_orig` when available.
- Do not infer financing, type, field, or duration from broad program names unless
  documentation supports it.

## Self-Contained Coding

Training modules are often sparse. Decide whether each variable is supported from
the current questionnaire wording and manual concept only. Keep unsupported
variables missing and document them; do not import structure from other surveys.

## Output

Tagged Stata blocks plus mapping JSON records, with missing variables documented
when the survey lacks training content.
