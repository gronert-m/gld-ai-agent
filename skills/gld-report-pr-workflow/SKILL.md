---
name: gld-report-pr-workflow
description: Use when publishing a GLD survey report Markdown artifact to the gld-ai repository after pre-PR report review. Creates a country-year branch, preserves the GLD folder structure, places the report in the harmonized Work folder, commits only intended files, opens a draft pull request, and blocks code generation until the report is approved.
---

# GLD Report PR Workflow

## Purpose

Publish a generated GLD survey report to the `gld-ai` repository for review.

Use this skill after a report such as `{ISO3}_{YEAR}_report.md` has been created in the local GLD harmonization `Work` folder, passed `gld-report-review` in pre-PR local review mode, and the user asks to commit it, create a branch, or open a pull request.

## Naming

Use the country-year identifier as the working unit:

```text
{ISO3}_{YEAR}
```

Examples:

```text
GEO_2023
AFG_2013
COD_2004
```

Use:

- branch: `{ISO3}_{YEAR}` unless that branch already exists, then use `{ISO3}_{YEAR}_report`
- report file: `{ISO3}_{YEAR}_report.md`
- commit message: `Add {ISO3} {YEAR} survey report`
- PR title: `Add {ISO3} {YEAR} survey report`

## GLD Folder Structure

Preserve the GLD survey-folder structure in the repository. The report belongs in the harmonized survey `Work` folder:

```text
{ISO3}/{ISO3}_{YEAR}_{SURVEY}/{ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD/Work/{ISO3}_{YEAR}_report.md
```

Example:

```text
GEO/GEO_2023_LFS/GEO_2023_LFS_V01_M_V03_A_GLD/Work/GEO_2023_report.md
```

Do not place report artifacts in `.codex`, a generic reports folder, or the raw `_V##_M` folder.

## Workflow

1. Confirm the local report exists in the source GLD harmonized `Work` folder.
2. Confirm the report has passed pre-PR `gld-report-review`, or that the user explicitly accepts unresolved review risk.
3. Inspect the `gld-ai` repo status before changing branches.
4. Create or switch to the country-year branch from the remote default branch.
5. Copy the report into the matching GLD folder structure in the repo.
6. Stage only the report and any intentionally required folder placeholder files.
7. Commit with `Add {ISO3} {YEAR} survey report`.
8. Push the branch.
9. Open a draft pull request to the default branch unless the user requests another base.
10. Tell the user the next step is human review or `gld-report-review` in PR mode if inline GitHub comments are needed; do not proceed to do-file generation from an unapproved report.

## PR Body

Keep the PR description short and review-oriented:

```markdown
## Summary
- Adds the {ISO3} {YEAR} GLD survey report under the harmonized Work folder.
- Preserves the GLD folder structure for the survey package.

## Notes
- This is a report artifact only; it does not change harmonization code or data.
- Pre-PR `gld-report-review` was completed before publication.
- Next step: human review or `gld-report-review` in PR mode if inline GitHub comments are needed before using the report for do-file generation.

## Validation
- Confirmed report file exists at the expected GLD Work-folder path.
- Confirmed pre-PR report review passed or unresolved risk was explicitly accepted.
- Confirmed only intended report files are included in the commit.
```

## Guardrails

- Do not commit raw microdata.
- Do not commit generated quality-check output unless explicitly requested.
- Do not commit local Codex configuration or files under `.codex`.
- Do not use `git add -A` when the repository contains unrelated changes.
- Do not open the PR from a branch that includes unrelated previous work.
- Do not publish the report PR before pre-PR `gld-report-review` passes unless the user explicitly accepts the risk.
- If empty folders are needed for structure, use minimal placeholder files only when necessary.
- Do not treat opening the report PR as approval for report-to-code. Human or reviewer approval still comes before coding.
