---
name: gld-report-pr-workflow
description: Use when publishing a GLD survey report Markdown artifact to the gld-ai repository after pre-PR report review. Creates a country-year branch, preserves the GLD folder structure, places the report in the harmonized Work folder, commits only intended files, opens a draft pull request, and blocks code generation until the report is approved.
---

# GLD Report PR Workflow

Use this skill to publish a generated GLD survey report (e.g.
`{ISO3}_{YEAR}_report.md`) to the `gld-ai` repository for review — after the
report has been created in the local GLD harmonization `Work` folder, has passed
`gld-report-review` in pre-PR local review mode, and the user asks to commit it,
create a branch, or open a pull request.

The mechanical branch -> copy -> commit -> push -> draft-PR sequence is bundled
as a runnable script. This SKILL.md holds the judgment: naming, where the file
must live, and the safety guardrails that bound the whole operation.

Terms used here:
- **Raw microdata**: the record-level survey file (one row per person or
  household), stored in the raw `_M` folder before GLD harmonization. This
  includes individual-level or household-level files containing respondent or
  worker-level information in formats such as `.dta`, `.sav`, `.csv`, `.xlsx`,
  `.dat`, `.por`, `.txt`, or equivalent record-level files. Never committed.
- **Report artifact**: the human-readable `{ISO3}_{YEAR}_report.md` produced from
  the harmonization `Work` folder. For this workflow, this is the only intended
  commit.

## Bundled resources

- `scripts/publish_report_pr.sh` — the fixed 10-step git/gh sequence (branch from
  remote default, copy into the GLD folder structure, stage only the report,
  commit, push, open a draft PR). Fill the FILL placeholders (ISO3, YEAR,
  SURVEY, package folder name, paths, base branch). Do not reorder the steps.
- `assets/pr_body_template.md` — the short, review-oriented PR description to
  copy and pass to the script with `--body-file`.

## Naming

Use the country-year identifier `{ISO3}_{YEAR}` as the working unit (e.g.
`GEO_2023`, `AFG_2013`, `COD_2004`):
- branch: `{ISO3}_{YEAR}`, unless that branch already exists, then
  `{ISO3}_{YEAR}_report`
- report file: `{ISO3}_{YEAR}_report.md`
- commit message and PR title: `Add {ISO3} {YEAR} survey report`

## GLD folder structure

Preserve the GLD survey-folder structure in the repository. The report belongs in
the harmonized survey `Work` folder:

```text
{ISO3}/{ISO3}_{YEAR}_{SURVEY}/{ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD/Work/{ISO3}_{YEAR}_report.md
```

Example: `GEO/GEO_2023_LFS/GEO_2023_LFS_V01_M_V03_A_GLD/Work/GEO_2023_report.md`

Do not place report artifacts in a generic reports folder or the raw `_V##_M`
folder.

Never commit raw `_M` folder contents, raw microdata, local AI-agent, editor, or tool configuration, or hidden tooling directories (any `.<tool>` config folder), regardless of which AI agent, editor, or tool produced the report. Staging only the named report file(s), never `git add -A`, already prevents this.

## Workflow

Run `scripts/publish_report_pr.sh` after filling its placeholders. The script
performs, in order:

1. Confirm the local report exists in the source GLD harmonized `Work` folder.
2. Confirm pre-PR `gld-report-review` passed, or the user explicitly accepts
   unresolved review risk. (Manual gate — do not bypass silently.)
3. Inspect repo status before changing branches.
4. Create or switch to the country-year branch from the remote default branch.
5. Copy the report into the matching GLD folder structure.
6. Stage only the report and any intentional placeholder files.
7. Commit with `Add {ISO3} {YEAR} survey report`.
8. Push the branch.
9. Open a draft pull request to the default branch (unless the user requests
   another base), using `assets/pr_body_template.md`.
10. Tell the user the next step is human review, or `gld-report-review` in PR mode
    for inline GitHub comments. Do not proceed to do-file generation from an
    unapproved report.

## Guardrails

These bound the whole operation; keep them even when running the script by hand.

- Do not commit raw microdata.
- Do not commit anything from the raw `_M` folder.
- Do not commit generated quality-check output unless explicitly requested.
- Do not use `git add -A` when the repository contains unrelated changes; stage
  only the named report file(s).
- Do not open the PR from a branch that includes unrelated previous work.
- Do not publish the report PR before pre-PR `gld-report-review` passes unless the
  user explicitly accepts the risk.
- Open a **draft** PR. If empty folders are needed for structure, use minimal
  placeholder files only when necessary.
- Opening the report PR is **not** approval for report-to-code. Human or reviewer
  approval still comes before any do-file generation.
