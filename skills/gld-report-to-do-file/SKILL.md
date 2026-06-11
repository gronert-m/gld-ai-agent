---
name: gld-report-to-do-file
description: Use when converting an approved GLD survey report such as `{ISO3}_{YEAR}_report.md` into a harmonized GLD Stata do-file. Builds a traceable report-to-code plan, applies the GLD do-file template and variable-specific skills, runs the do-file and quality checks, and routes unresolved evidence gaps back to the report or issue log.
---

# GLD Report To Do-File

## Purpose

Convert an approved GLD survey report into a harmonized Stata do-file in a consistent, reviewable way.

The report is the decision and evidence layer. It is not the only source of truth. The do-file must also use the raw data structure, existing do-file or GLD template, GLD dictionary/manual rules, questionnaires, technical documents, and quality-check results.

## Required Inputs

Identify these before writing code:

- harmonized survey folder: `{ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD`
- raw survey folder: `{ISO3}_{YEAR}_{SURVEY}_V##_M`
- approved report: `Work/{ISO3}_{YEAR}_report.md`
- existing harmonization do-file, if any: `Programs/{ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD_ALL.do`
- raw Stata files and any conversion/assembly code
- questionnaires and technical documents used by the report
- GLD do-file template and dictionary/manual references available in the repo

If any input is missing, record the gap and continue only for blocks where evidence is sufficient.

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
- Do not use harmonized output as raw evidence.
- Do not relabel standard GLD variables or value labels.
- Do not overwrite unrelated user edits in an existing do-file.
- Do not drop all-missing variables through broad automated cleanup unless this is already part of the approved GLD template and reviewed.
- Do not invent mappings for wage, migration, education, industry, occupation, geography, or labor status when the report marks evidence as missing or inferred.
- Preserve missing GLD variables intentionally when the report says the source is unavailable or not cleared.

## Workflow

### 1. Create The Report-To-Code Plan

Before editing the do-file, write `Work/{ISO3}_{YEAR}_report_to_code_plan.md`.

Use this table:

| GLD block | Report section | Evidence status | Coding action | Source variables | Supporting skill | Notes |
|---|---|---|---|---|---|---|
| Survey metadata | Intake materials | cleared / partial / missing | code / preserve / hold |  | `gld_metadata_completion` |  |
| IDs and assembly | Variable availability | cleared / partial / missing | code / preserve / hold |  | `gld_do_file_template` |  |
| Weights | Weights and observations | cleared / partial / missing | code / preserve / hold |  | `gld-weights-observations-report` |  |
| Geography | Subnational ID | cleared / partial / missing | code / preserve / hold |  | `gld_subnational_ids` |  |
| Demographics | Variable availability | cleared / partial / missing | code / preserve / hold |  | `gld_do_file_template` |  |
| Education | Education | cleared / partial / missing | code / preserve / hold |  | `gld-education-levels` |  |
| Labor status | Labor status | cleared / partial / missing | code / preserve / hold |  | `gld_labor_status` |  |
| Employment status and sector | Employment status and sector | cleared / partial / missing | code / preserve / hold |  | `gld-employment-status-sector-report` |  |
| Industry | Industry and occupation classifications | cleared / partial / missing | code / preserve / hold |  | `gld_isic_industry` |  |
| Occupation | Industry and occupation classifications | cleared / partial / missing | code / preserve / hold |  | `gld_isco_occupation` |  |
| Wages and hours | Wages / questionnaire / existing do-file | cleared / partial / missing | code / preserve / hold |  | `gld-wage-report`; `gld_wage_no_compen` |  |
| Migration | Migration / questionnaire / existing do-file | cleared / partial / missing | code / preserve / hold |  | `gld-migration-report`; `gld_migration` |  |

Coding action definitions:

- `code`: evidence is sufficient to write or revise code.
- `preserve`: keep an existing approved block unchanged, or keep the variable missing.
- `hold`: do not code until the report, questionnaire review, or human decision is updated.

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

### 4. Translate Report Evidence Into Code

For each block marked `code`:

1. Read the report section.
2. Re-open the raw data and verify the cited source variables exist.
3. Reproduce the counts or mappings from the report.
4. Apply the variable-specific hard rules before writing code. In particular:
   - derive `industrycat10` from `industrycat_isic` using the selected ISIC-version shortcut, not from an ad hoc raw-code range;
   - do not manually map or revise `industrycat5` or `industrycat4`; treat them as given downstream GLD variables and preserve approved template logic;
   - for ISIC Rev. 4, code `55/56` as commerce and `49/53 58/63` as transport and communications;
   - derive `occup` from `occup_isco` and recode armed-forces ISCO codes beginning with `0` to GLD `occup = 10`;
   - map survey education evidence to `educat7` only; do not manually map or revise `educat5` or `educat4`;
   - block wage and migration coding unless the report or specialist note gives enough detail for the exact construction.
5. Write Stata code using GLD template marker blocks.
6. Add comments only for non-obvious decisions, evidence gaps, or conservative missing-value choices.
7. Protect standard labels and variable labels.

For each block marked `partial` or `hold`, do not silently guess. Leave the GLD variables missing or preserve the existing approved code, and record the reason in the plan.

### 5. Run The Do-File

Use the local Stata app location skill to run the do-file in batch mode.

Minimum execution checks:

- do-file runs without Stata errors
- output `.dta` is saved in `Data/Harmonized`
- expected GLD variables exist
- no broad all-missing cleanup dropped intentionally missing variables
- main row count is plausible relative to the raw analysis file

If the do-file fails, fix the first real error and rerun. Do not stack speculative edits.

### 6. Run Quality Checks

Run the standard GLD quality checks after the do-file runs.

Interpret results in this order:

1. structural errors that block use of the data
2. variable-not-found errors
3. invalid labels, types, or coding universes
4. internal consistency failures
5. external/series flags that may require documentation rather than code changes

If a QC issue contradicts the report, update the report-to-code plan and either revise the code or mark the issue for human review.

### 7. Final Review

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
