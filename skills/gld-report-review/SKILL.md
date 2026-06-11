---
name: gld-report-review
description: Use when reviewing a GLD survey report before any do-file generation, either as a local pre-PR readiness review or as a GitHub PR review. Checks the report against GLD report and specialist skills, flags missing code-ready evidence, and blocks report-to-code until comments or findings are resolved.
---

# GLD Report Review

## Purpose

Review a GLD survey report as a separate quality gate before code generation.

This skill has two modes:

- Pre-PR local review: use after the report is drafted and before publishing the report PR. The reviewer reads the local report artifact and returns blocking findings or a passed review decision. The author fixes the report before PR publication.
- PR review: use after a report PR exists when GitHub inline comments are needed. The reviewer reads the PR report artifact, checks it against the GLD report skills, and leaves actionable GitHub review comments directly on the report lines that need changes.

Only after the reviewer confirms the report is approved should a do-file agent use `gld-report-to-do-file`.

## Required Inputs

Before reviewing, identify:

- review mode: `pre-PR local review` or `PR review`
- local report file path, usually `.../Work/{ISO3}_{YEAR}_report.md`, or GitHub PR number or URL
- report file path in the PR, if reviewing a PR
- country, year, and survey name
- raw survey folder, if available locally
- harmonized survey folder, if available locally
- relevant questionnaires, official reports, codebooks, and technical notes, if available locally

If the raw files are not available, still review structure, completeness, internal consistency, and unsupported claims. Mark any data-evidence check that cannot be independently verified.

## Required Skills To Re-Read

Always re-open:

- `gld-full-survey-report`
- `gld-language-style`
- `gld-variable-availability-checklist`
- `gld-subnational-representativeness-report`
- `gld-weights-observations-report`
- `gld-migration-report`
- `gld-labor-status-report`
- `gld-employment-status-sector-report`
- `gld-wage-report`
- `gld-classification-code-report`
- `gld-education-report`

Re-open the relevant specialist skill immediately before reviewing that report section. Do not review from memory.

## Review Scope

Review only the report artifact unless the user explicitly asks to review code too.

The reviewer checks whether the report is good enough to serve as the source of truth for do-file generation. That means the report must be code-ready, not just narratively plausible.

Language review is part of code-readiness. The report should be plain, evidence-bound, and user-facing. It should not use em-dashes, filler transitions, or comparison paragraphs that only say one source uses one code and another source uses another code.

## Workflow

### 1. Open The PR And Report Diff

If reviewing a PR, use GitHub tools or `gh` to inspect the PR.

Confirm:

- the PR contains the intended report artifact
- no unrelated files are mixed into the report PR
- the report path is the expected harmonized survey `Work` path
- the report is a Markdown file named `{ISO3}_{YEAR}_report.md`

If unrelated files are present, leave a PR-level comment asking the author to remove or split them.

Useful `gh` commands:

```bash
gh pr view [PR_NUMBER] --json title,files,headRefOid,reviewDecision
gh pr diff [PR_NUMBER] --name-only
gh pr diff [PR_NUMBER] -- [REPORT_PATH]
```

If reviewing a local report before PR publication, open the local report file directly and confirm:

- the report path is the expected harmonized survey `Work` path
- the report is a Markdown file named `{ISO3}_{YEAR}_report.md`
- the report is the only artifact being prepared for publication
- the report has not been replaced by notes, logs, or a do-file draft

### 2. Review Required Sections

The report must include these sections in this order:

```markdown
# Intake materials
# Variable availability status
# Other constructible GLD variables
# Subnational ID
# Weights and observations
# Migration
# Labor status
# Employment status and sector
# Wages
# Industry and occupation classifications
# Education
```

If a section is absent, out of order, or renamed in a way that breaks the workflow, leave an inline comment at the nearest heading.

### 3. Check Code-Ready Content

For each section, ask:

- Does the section name the raw variables used?
- Does it state the questionnaire/documentation evidence?
- Does it state the relevant universe?
- Does it show counts where a mapping or availability decision depends on counts?
- Does it state missing, refusal, don't know, zero, or not-applicable rules when relevant?
- Does it distinguish raw-data evidence from harmonized-output checks?
- Does it leave uncertain items as `not identified`, `hold`, or unresolved rather than guessing?
- Does the prose follow `gld-language-style`, especially for caveats and GLD versus GMD or SARMD comparisons?

If the answer is no, leave an inline comment explaining exactly what is missing and why it blocks report-to-code.

### 4. Apply Section-Specific Checks

Use this checklist while re-reading the relevant specialist skill.

| Section | Reviewer must check |
|---|---|
| Intake materials | Documents, raw data, questionnaire, report, technical notes, existing do-file, and prior materials are listed as found, missing, or partial. |
| Variable availability | Required rows are present; status symbols are used correctly; `pid` uniqueness is checked; secondary-job rows are explicit. |
| Other constructible GLD variables | Relationship, marital status, disability, firm size, secondary-job detail, annual hours, survey metadata, classification metadata, and other visible GLD variables are either code-ready, covered elsewhere, unavailable, or held with a reason. |
| Subnational ID | Representativeness level is documented; `subnatidsurvey` aligns with representativeness; code-name formatting such as `01 - Name` is used when constructing IDs. |
| Weights and observations | Raw observations and raw weighted population are shown; WDI/external benchmark is checked where expected; weighted and unweighted uses are not mixed; the record-completion missingness table is present; completion status is either found or explicitly stated as absent. |
| Migration | Migration definition, reference period, origin geography, reason variables, and missing/unavailable pieces are explicit. |
| Labor status | Employment, absence/job attachment, unemployment search/availability, outside-labor-force, and minimum age logic are traceable to questionnaire routes. Any retained summary labor or activity-status variable is cross-tabbed against constructed labor status, and off-diagonal mismatch groups are reviewed before fallback is considered. |
| Employment status and sector | `empstat`, `ocusec`, `empstat_2`, and `ocusec_2` sources are identified or explicitly marked unavailable. |
| Wages | `wage_no_compen`, `unitwage`, `wage_no_compen_2`, and `unitwage_2` rules are stated when supported; currency, scale, frequency, exact/bracket logic, and imputation rule are code-ready. |
| Industry and occupation | Classification evidence is documented; full observed code set is tested; unresolved codes and secondary industry/occupation variables are handled. |
| Education | Mapping targets `educat7`; `educat5` and `educat4` are not separately mapped; raw education ladder and education age are documented. |

### 5. Check For Omitted Constructible Variables

Constructible variables must not disappear silently.

Leave an inline comment when the raw data or report evidence suggests a variable can be constructed but the report does not explain it. Common omissions:

- `relationharm`
- `marital`
- `disability`
- `firmsize`
- `empstat_2`
- `ocusec_2`
- `industrycat10_2`
- `occup_2`
- `whours_2`
- `wage_no_compen_2`
- `unitwage_2`
- `whours_year` or annual/full-year hours
- `migrated_from_code`
- `migrated_reason`
- `educat7`
- `industrycat_isic`
- `occup_isco`
- survey metadata, including year, wave, quarter, visit, module, or panel variables
- classification metadata, including ISCED, ISIC, ISCO, ICLS, or national-classification variables

If a variable cannot be constructed, the report should say why. Missing without explanation is a review finding.

### 6. Check Unsupported Claims

Flag claims that are not supported by raw data or documentation, including:

- classification versions inferred from a few examples
- representativeness inferred only from geography variables
- wage amounts assumed to be monetary values when they may be response codes
- currency or scale assumed without evidence
- questionnaire wording inferred from raw variable names
- labor status taken directly from a summary activity variable without reconstructed questionnaire buckets, cross-tab evidence, and off-diagonal mismatch review
- secondary activity assumed absent without checking the module
- migration or education mappings copied from a prior year without checking current raw data

Also flag language that hides missing evidence. For example, replace vague balance language with a direct evidence statement such as `not identified in the available materials`.

### 7. Leave Review Findings

For PR review, prefer inline comments on the report diff. Do not write a separate local review note as the main output.

For pre-PR local review, return concise findings in the response or in the working notes requested by the user. Do not open a PR until blocking findings are fixed.

Each comment should be actionable and short:

```text
This section needs the raw secondary-job status variable and universe. If `empstat_2` cannot be constructed, please say that explicitly; otherwise the report-to-code agent may omit it.
```

Comment rules:

- comment on or cite the exact heading, table row, or paragraph that needs revision
- one issue per comment
- say what evidence or mapping is missing
- say whether the issue blocks report-to-code
- do not ask for stylistic rewrites unless clarity affects coding
- do ask for style fixes when wording hides a mapping, universe, evidence gap, or GLD versus comparator consequence
- do not approve if blocking comments remain unresolved

If inline comments are not possible, leave a PR review comment with the report path, heading, and line reference.

When using `gh`, get the PR head commit first:

```bash
COMMIT_ID=$(gh pr view [PR_NUMBER] --json headRefOid -q .headRefOid)
```

Then create an inline comment on a changed report line:

```bash
gh api repos/[OWNER]/[REPO]/pulls/[PR_NUMBER]/comments \
  -f body='[ACTIONABLE COMMENT]' \
  -f commit_id="$COMMIT_ID" \
  -f path='[REPORT_PATH]' \
  -F line=[LINE_NUMBER_IN_PR_DIFF] \
  -f side='RIGHT'
```

If GitHub rejects the line because it is not part of the diff, leave a PR-level review comment instead:

```bash
gh pr review [PR_NUMBER] --comment --body '[REPORT_PATH], [HEADING OR LINE]: [ACTIONABLE COMMENT]'
```

### 8. Submit Review Decision

Use one of these outcomes:

- `Pre-PR changes required`: blocking evidence, mapping, section, or code-readiness gaps remain in the local report.
- `Pre-PR passed`: the local report is ready to publish as a report-only PR.
- `Request changes`: blocking evidence, mapping, section, or code-readiness gaps remain.
- `Comment`: non-blocking suggestions only.
- `Approve`: the report is code-ready and can be used by `gld-report-to-do-file`.

Do not approve or mark pre-PR passed for a report that is missing constructible variables without explanation.

## Re-Check Workflow

When the report author pushes fixes:

1. Re-open the PR.
2. Review each unresolved comment.
3. Re-read the relevant specialist skill for each changed section.
4. Confirm the report now states the missing evidence, mapping, universe, or hold decision.
5. Resolve or acknowledge fixed comments when possible.
6. Add a second-round inline comment only if the fix is incomplete or creates a new issue.

Approve only when all blocking comments are resolved.

## Handoff To Code

The do-file agent may start only when:

- the report has passed `gld-report-review` and the user has approved using it for code generation, or
- the user explicitly accepts unresolved review risks.

The approved report becomes the source of truth for `gld-report-to-do-file`. If the code agent finds a report gap later, it should return to report review rather than inventing code.

## Reviewer Prompt

```markdown
Please use `gld-report-review` to review this GLD survey report before any do-file generation:

- Review mode: [pre-PR local review / PR review]
- Local report path or PR: [path to Work/{ISO3}_{YEAR}_report.md OR PR URL/number]
- Country/year/survey: [ISO3 YEAR SURVEY]
- Report path in PR, if applicable: [path to Work/{ISO3}_{YEAR}_report.md]
- Raw survey folder, if available: [path]
- Harmonized survey folder, if available: [path]

Review only the report artifact unless I explicitly ask otherwise.

Re-open `gld-full-survey-report` and `gld-language-style` first. Then, for each report section, re-open the relevant specialist skill before reviewing that section.

For pre-PR local review, return blocking findings and do not publish the PR until they are fixed. For PR review, leave inline GitHub comments on the report lines that need changes.

Check that:
- all required GLD sections are present and in order
- each section has code-ready mappings
- raw variables, universes, counts, and missing rules are stated
- skill-specific rules are followed
- labor-status construction starts from questionnaire-route buckets, and any retained summary labor or activity-status variable is cross-tabbed against constructed status before fallback is considered
- constructible variables are not omitted without explanation
- the `Other constructible GLD variables` section covers relationship, marital status, disability, firm size, annual hours, metadata, and secondary-job details where visible
- unsupported claims are flagged
- caveats and GLD versus GMD/SARMD comparison notes follow `gld-language-style`
- secondary activity variables such as `empstat_2`, `ocusec_2`, `industrycat10_2`, `occup_2`, `whours_2`, `wage_no_compen_2`, and `unitwage_2` are either covered or explicitly marked unavailable

Use `Pre-PR changes required` or `Request changes` if the report is not ready to be used by `gld-report-to-do-file`.
```
