---
name: gld-harmonization-code-format-review
description: >-
  Terminal Step 3 subskill that deterministically assembles a GLD Stata
  harmonization program from the live official template and authorized block
  payload, verifies template and executable-code invariants, emits JSON and
  Markdown review artifacts, and atomically promotes the sole production file.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Harmonization Code Format Review

Use this subskill only as the terminal gate inside `gld-harmonization`.
Step 3 authors a structured block payload; it does not freely rewrite the
template do-file.

## Required sequence

1. Require the approved Step 2 handoff, mapping JSON, and block payload.
2. Run `scripts/assemble_harmonization_program.py`. In orchestrated use,
   fetch the live World Bank template; a network failure is a hard stop.
3. Treat the assembled file as a candidate in `Work/3 - Harmonization`,
   never as the production program.
4. Run `scripts/review_harmonization_program.py` with the same payload,
   assembly manifest, production destination, and live template.
5. Continue only when the JSON review has `status: passed` and validates
   with `scripts/validate_format_review.py --require-passed`.

The reviewer never repairs tags, reorders blocks, or edits Section 9. Any such
difference fails the gate and leaves the production file unchanged. Only
presentation spacing inside payload-authorized block interiors may change.
Every other template region must remain identical, and the executable
fingerprint must remain unchanged.

Use `--template-file` only in tests. Read
`references/assembly_contract.md` for the payload and output contract.
