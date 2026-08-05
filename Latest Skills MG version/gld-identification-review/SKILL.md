---
name: gld-identification-review
description: Deterministically validate a human-completed GLD identification report between Step 2 and the automatic Step 3+ chain. Use after the reviewer has answered every REV-nnn block and the overall Review Approval block. Writes the machine-readable Identification_Review_Approval.json gate artifact.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Identification Review

Validate the human response to Step 2; do not reinterpret concept decisions.

## Required inputs

- Completed `*_Identification_Report.md`.
- Matching `*_Identification_Decisions.json`.

Read [references/review_contract.md](references/review_contract.md) when changing
the response format or downstream handoff.

## Workflow

1. Confirm the report and decisions JSON describe the same survey.
2. Run:

```powershell
py gld-identification-review/scripts/validate_identification_review.py `
  --report "<...>/Work/2 - Identification/CCC_YYYY_SURVEY_Identification_Report.md" `
  --decisions-json "<...>/Work/2 - Identification/CCC_YYYY_SURVEY_Identification_Decisions.json"
```

3. Treat exit code 0 and `status: approved` as the only open gate.
4. Do not start the Step 3+ chain if validation fails or status is `revise` or
   `reject`.

The validator writes
`CCC_YYYY_SURVEY_Identification_Review_Approval.json` beside the Step 2 report
unless `--out` is supplied.

## Rules

- Require an exact one-to-one match between decisions JSON review items and
  `REV-nnn` responses.
- Require unique, unchanged ids and no remaining `<<< ... >>>` placeholders.
- Validate each response against that item's `allowed_decisions`.
- Require an explanation for every item.
- Require overall status, reviewer, and explanation even when no issue-specific
  items exist.
- Never modify the completed report or identification decisions.
