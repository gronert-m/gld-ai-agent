---
name: gld-metadata-review
description: Deterministically validate a human-completed GLD metadata-comparison report between Step 1 and Step 2. Use after the reviewer has answered every ITEM-nnn block and the overall Review Approval block, and before gld-identification starts. Writes the machine-readable Metadata_Review_Approval.json gate artifact.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Metadata Review

Validate the human response to Step 1; do not reinterpret the metadata findings.

## Required inputs

- Completed `*_Metadata_Comparison.md`.
- Matching `*_Metadata_Comparison.json`.

Read [references/review_contract.md](references/review_contract.md) when changing
the response format or downstream handoff.

## Workflow

1. Confirm the report and JSON sidecar describe the same survey.
2. Run:

```powershell
py gld-metadata-review/scripts/validate_metadata_review.py `
  --report "<...>/Work/1 - Metadata Comparison/CCC_YYYY_SURVEY_Metadata_Comparison.md" `
  --comparison-json "<...>/Work/1 - Metadata Comparison/CCC_YYYY_SURVEY_Metadata_Comparison.json"
```

3. Treat exit code 0 and `status: approved` as the only open gate.
4. Do not start Step 2 if validation fails or the status is `revise` or
   `reject`.

The validator writes
`CCC_YYYY_SURVEY_Metadata_Review_Approval.json` beside the Step 1 report unless
`--out` is supplied.

## Rules

- Require an exact one-to-one match between disagreement findings and
  `ITEM-nnn` responses.
- Require unique, unchanged ids and no remaining `<<< ... >>>` placeholders.
- Allow only `accept-data`, `accept-doc`, or `custom` for item decisions.
- Require an explanation for every item.
- Require the overall status, reviewer, and explanation for every Step 1 report,
  including agreement and scarce-documentation reports.
- Never modify the completed report.
