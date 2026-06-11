---
name: gld-report-to-do-file
description: Use when converting a reviewed and approved GLD survey report such as `{ISO3}_{YEAR}_report.md` into a harmonized GLD Stata do-file. Requires a variable-level report-to-code plan, re-reading specialist skills before each touched block, applying the GLD do-file template, running alignment audits, quality checks, and routing unresolved evidence gaps back to the report or issue log.
---

# GLD Report To Do-File

## Purpose

Convert an approved GLD survey report into a harmonized Stata do-file in a consistent, reviewable way.

The report is the decision and evidence layer. It is not the only source of truth. The do-file must also use the raw data structure, existing do-file or GLD template, GLD dictionary/manual rules, questionnaires, technical documents, and quality-check results.

## Required Inputs

Identify these before writing code:

- harmonized survey folder: `{ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD`
- raw survey folder: `{ISO3}_{YEAR}_{SURVEY}_V##_M`
- reviewed and approved report: `Work/{ISO3}_{YEAR}_report.md`
- report PR review status or explicit user acceptance of unresolved review risk
- existing harmonization do-file, if any: `Programs/{ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD_ALL.do`
- raw Stata files and any conversion/assembly code
- questionnaires and technical documents used by the report
- GLD do-file template and dictionary/manual references available in the repo

If any input is missing, record the gap and continue only for blocks where evidence is sufficient.

Do not start report-to-code from an unreviewed draft report unless the user explicitly says to proceed despite the missing `gld-report-review` approval.

## Required Supporting Skills

Load these when available:

- `gld_do_file_template`
- `gld_label_protection`
- `gld_commenting_conventions`
- `gld_comment_review`
- `gld_metadata_completion`
- `gld_folder_structure`
- `gld-variable-availability-checklist`
- `gld-subnational-representativeness-report`
- `gld-weights-observations-report`
- `gld-labor-status-report`
- `gld-employment-status-sector-report`
- `gld-classification-code-report`
- `gld-education-report`
- `gld-wage-report`
- `gld-migration-report`
- `gld_labor_status`
- `gld-employment-blocks`
- `gld_subnational_ids`
- `gld-education-levels`
- `gld_isic_industry`
- `gld_isco_occupation`
- `gld_wage_no_compen`
- `gld_migration`
- `stata-inlist-limits`
- `stata-recode-gen-carrythrough`
- `stata-app-location`
- `gld-quality-checks`
- `gld_qc_interpretation`

If a listed skill is unavailable, use the best local repo guidance and note the fallback in the work log.

Skill loading is not one-and-done. Re-open the relevant specialist skill immediately before coding or revising each topic or variable block. If you return to a topic after working elsewhere, re-read that specialist skill again before editing.

## Output Files

The main output is the survey do-file in:

```text
{HARMONIZED_FOLDER}/Programs/{HARMONIZED_FOLDER}_ALL.do
```

Create a traceability file in:

```text
{HARMONIZED_FOLDER}/Work/{ISO3}_{YEAR}_report_to_code_plan.md
```

If quality checks are run, place check do-files/logs under the harmonized `Work` folder unless the project has a more specific quality-check folder convention.

## Non-Negotiable Rules

- Do not code a variable only because the report mentions a plausible raw variable. The code must be supported by raw data and questionnaire/technical evidence.
- Do not start coding if the report has unresolved blocking review comments, unless the user explicitly accepts the risk.
- Do not start coding until the report-to-code traceability table exists and links each report decision to the exact do-file variable or HTML-style block to be implemented.
- Do not code logic that is more specific than the report. If the do-file needs a decision not already supported by the report, mark the block `hold` and update the report or ask for human approval before coding.
- Do not use harmonized output as raw evidence.
- Do not implement a summary labor or activity-status variable, such as `CONDACT`, as the primary `lstatus` rule unless the approved report documents reconstructed questionnaire-route buckets, a cross-tab against the summary variable, off-diagonal mismatch review, and fallback justification.
- Do not relabel standard GLD variables or value labels.
- Do not overwrite unrelated user edits in an existing do-file.
- Do not drop all-missing variables through broad automated cleanup unless this is already part of the approved GLD template and reviewed.
- Do not invent mappings for wage, migration, education, industry, occupation, geography, or labor status when the report marks evidence as missing or inferred.
- Preserve missing GLD variables intentionally when the report says the source is unavailable or not cleared.
- Do not add survey-specific logic outside the relevant HTML-style variable block unless the GLD template requires it.

## Workflow

### 1. Create The Report-To-Code Plan

Before editing the do-file, write `Work/{ISO3}_{YEAR}_report_to_code_plan.md`.

The plan is mandatory and must be variable-level whenever possible. Use one row per GLD variable or tightly coupled variable set.

Start the plan with a short approval note:

```markdown
Review status: approved through `gld-report-review` / user accepted unresolved review risk / not approved, coding held
```

Then create the report-to-code traceability table before coding. The table must make the handoff explicit:

```text
Report decision -> do-file variable/block -> implementation status
```

Use this table:

| Report section | Report decision | GLD variable/block | Do-file variable/block | Evidence status | Coding action | Implementation status | Raw source variables | Questionnaire/document evidence | Specialist skill re-read | Validation result | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Weights and observations |  | `weight` | `<_weight_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-weights-observations-report` |  |  |
| Other constructible GLD variables |  | `relationharm/marital/disability/firmsize` | relevant HTML-style blocks | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-variable-availability-checklist`; relevant variable skill if available |  |  |
| Subnational ID |  | `subnatid1/subnatidsurvey` | `<_subnatid1_>` `<_subnatidsurvey_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld_subnational_ids` |  |  |
| Education |  | `educat7` | `<_educat7_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-education-levels` |  |  |
| Labor status |  | `lstatus` | `<_lstatus_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld_labor_status` |  |  |
| Employment status and sector |  | `empstat/ocusec` | `<_empstat_>` `<_ocusec_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-employment-status-sector-report` |  |  |
| Employment status and sector |  | `empstat_2/ocusec_2` | `<_empstat_2_>` `<_ocusec_2_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-employment-status-sector-report` |  |  |
| Industry and occupation classifications |  | `industrycat_isic/industrycat10` | `<_industrycat_isic_>` `<_industrycat10_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld_isic_industry` |  |  |
| Industry and occupation classifications |  | `occup_isco/occup` | `<_occup_isco_>` `<_occup_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld_isco_occupation` |  |  |
| Secondary activity details |  | `industrycat10_2/occup_2/whours_2` | relevant secondary HTML-style blocks | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-employment-status-sector-report`; `gld_isic_industry`; `gld_isco_occupation` |  |  |
| Wages |  | `wage_no_compen/unitwage` | `<_wage_no_compen_>` `<_unitwage_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-wage-report`; `gld_wage_no_compen` |  |  |
| Wages |  | `wage_no_compen_2/unitwage_2` | `<_wage_no_compen_2_>` `<_unitwage_2_>` | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-wage-report`; `gld_wage_no_compen` |  |  |
| Migration |  | `migrated_*` | relevant migration HTML-style blocks | cleared / partial / missing | code / preserve / hold | not started / implemented / held |  |  | `gld-migration-report`; `gld_migration` |  |  |

Coding action definitions:

- `code`: evidence is sufficient to write or revise code.
- `preserve`: keep an existing approved block unchanged, or keep the variable missing.
- `hold`: do not code until the report, questionnaire review, or human decision is updated.

Do not start editing a variable block until its plan row has a report decision, do-file variable or block, coding action, and specialist skill listed. Fill `Implementation status` and `Validation result` after coding and rerunning the relevant checks.

### 2. Choose The Do-File Starting Point

Use this decision rule:

| Situation | Starting point |
|---|---|
| Existing do-file is current and mostly correct | edit the existing do-file carefully |
| Existing do-file is stale but structurally useful | copy it, then update only cleared blocks |
| No usable existing do-file | start from the GLD do-file template |

When editing an existing do-file, read the relevant block before changing it. Preserve unrelated changes.

### 3. Implement Blocks In A Fixed Order

Write or revise blocks in this order:

1. Preamble and version control.
2. Paths and input data assembly.
3. IDs and survey metadata.
4. Demographics and geography.
5. Weights.
6. Education.
7. Migration, if cleared.
8. Labor status.
9. Employment status, sector, industry, and occupation.
10. Hours and wages, if cleared.
11. Labels, order, and final save.

This order prevents downstream labor and job variables from being coded before the universe and IDs are stable.

### 4. Report-Code Alignment Contract

For every topic or variable block touched, complete this cycle:

1. Re-read the relevant report section.
2. Re-read the relevant specialist skill, even if it was already read earlier.
3. Inspect the current do-file block inside its HTML-style tags.
4. Verify the raw variables cited in the report exist and reproduce the key counts or mappings.
5. Update the report-to-code plan row before editing.
6. Implement only the report-supported decision.
7. Keep the code inside the relevant HTML-style variable block.
8. Run a targeted validation check and record the result in the plan.

If the report, raw data, questionnaire, and skill do not agree, stop coding that block. Mark it `hold`, record the conflict in the plan, and update the report or ask for human approval before continuing.

### 5. Translate Report Evidence Into Code

For each block marked `code`:

1. Read the report section.
2. Re-read the relevant specialist skill.
3. Re-open the raw data and verify the cited source variables exist.
4. Reproduce the counts or mappings from the report.
5. Apply the variable-specific hard rules before writing code. In particular:
   - derive `industrycat10` from `industrycat_isic` using the selected ISIC-version shortcut, not from an ad hoc raw-code range;
   - do not manually map or revise `industrycat5` or `industrycat4`; treat them as given downstream GLD variables and preserve approved template logic;
   - for ISIC Rev. 4, code `55/56` as commerce and `49/53 58/63` as transport and communications;
   - derive `occup` from `occup_isco` and recode armed-forces ISCO codes beginning with `0` to GLD `occup = 10`;
   - map survey education evidence to `educat7` only; do not manually map or revise `educat5` or `educat4`;
   - derive labor status from the report-approved questionnaire-route buckets; use a summary labor or activity-status variable only if the report documents the cross-tab and why fallback is needed;
   - code secondary-job counterparts such as `empstat_2`, `ocusec_2`, `industrycat10_2`, `occup_2`, `whours_2`, `wage_no_compen_2`, and `unitwage_2` when the report identifies supported secondary-job sources;
   - block wage and migration coding unless the report or specialist note gives enough detail for the exact construction.
6. Write Stata code using GLD template marker blocks.
7. Add comments only for non-obvious decisions, evidence gaps, or conservative missing-value choices.
8. Protect standard labels and variable labels.

For each block marked `partial` or `hold`, do not silently guess. Leave the GLD variables missing or preserve the existing approved code, and record the reason in the plan.

### 6. Run The Do-File

Use the local Stata app location skill to run the do-file in batch mode.

Minimum execution checks:

- do-file runs without Stata errors
- output `.dta` is saved in `Data/Harmonized`
- expected GLD variables exist
- no broad all-missing cleanup dropped intentionally missing variables
- main row count is plausible relative to the raw analysis file

If the do-file fails, fix the first real error and rerun. Do not stack speculative edits.

### 7. Run Quality Checks

Run the standard GLD quality checks after the do-file runs.

Interpret results in this order:

1. structural errors that block use of the data
2. variable-not-found errors
3. invalid labels, types, or coding universes
4. internal consistency failures
5. external/series flags that may require documentation rather than code changes

If a QC issue contradicts the report, update the report-to-code plan and either revise the code or mark the issue for human review.

### 8. Final Report-Code Alignment Audit

Before finishing, run a final alignment audit. Verify:

- every coded variable has a row in the report-to-code plan
- every coded variable cites the report decision it implements
- every coded variable links the report decision to the exact do-file variable or HTML-style block
- every report decision marked `code` appears in the do-file
- if the report identifies secondary-job sources, secondary counterparts such as `empstat_2/ocusec_2`, `industrycat10_2/occup_2/whours_2`, and `wage_no_compen_2/unitwage_2` are either coded or explicitly marked `hold`
- no extra mapping, universe restriction, imputation, or fallback was added without being recorded in the plan
- every specialist skill listed in the plan was re-read for the corresponding block
- all code changes are inside the relevant HTML-style variable blocks unless the template requires otherwise
- standard GLD variable labels and value labels were preserved
- `educat5`, `educat4`, `industrycat5`, and `industrycat4` were not manually mapped or revised
- held or partial blocks are visible to the reviewer

If any audit item fails, fix the code or mark the block `hold` before calling the work complete.

### 9. Final Review

Before finishing, verify:

- every coded block has a row in the report-to-code plan
- every non-obvious code choice traces to the report, questionnaire, technical docs, or raw data diagnostics
- every held block is visible to the reviewer
- comments follow GLD commenting guidance
- labels follow GLD label protection guidance
- the final do-file can be run from the standard GLD folder structure
- the final save path uses the harmonized output folder, not a local scratch path

## Completion Standard

The task is complete when:

- the do-file exists in `Programs`
- the report-to-code plan exists in `Work`
- the do-file runs successfully or the blocker is documented
- quality checks are run if Stata execution succeeds
- unresolved issues are routed back to the report, issue log, or human reviewer
