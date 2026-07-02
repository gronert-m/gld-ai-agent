---
name: gld_full_harmonization
description: "Use when the user wants the full GLD workflow for a country or survey: organize folders, create the do-file from the canonical template, harmonize from raw data and questionnaires, document issues, run QC, interpret flags, and update the repo/CSD."
---

# GLD Full Harmonization

Use this skill when the user wants a survey handled end-to-end rather than as a narrow coding fix.

## Core rule

Treat the task as a workflow, not a single do-file edit.

The expected order is:

1. inspect the raw survey folder
2. organize it into GLD structure if needed
3. create the do-file from the canonical GLD template
4. harmonize from the received raw data and questionnaire
5. document important issues in the do-file, issue log, and CSD as appropriate
6. run output sanity checks and QC
7. interpret the flags and decide what truly needs fixing
8. update the correct repo branch when the user wants the results synced

## Skills to use together

This umbrella workflow normally calls on:

- `gld_folder_structure`
- `gld_do_file_template`
- `gld_labor_status`
- `gld_isco_occupation`
- `gld_isic_industry`
- `gld_wage_no_compen`
- `gld_subnational_ids`
- `gld_harmonization_issue_log`
- `gld_csd`
- `gld-quality-checks`
- `gld_qc_interpretation`

## Execution pattern

### 1. Folder and versioning

- identify the survey-year folder and the correct `_M` and `_A_GLD` versions
- confirm raw materials are in `_M`
- confirm harmonization materials are in `_A_GLD`
- create missing GLD subfolders when needed

### 2. Do-file creation

- copy the canonical template
- rename it to the survey-specific GLD do-file name
- preserve the template structure and HTML-style tags
- fill the metadata and path sections first

### 3. Harmonization logic

- inspect the questionnaire before trusting the raw variables
- inspect raw variable distributions before trusting labels or names
- preserve template blocks even when a concept cannot be coded
- document conservative choices

### 4. Documentation

Use the right home for each issue:

- do-file note for variable-level logic
- Excel issue log for survey-level harmonization caveats
- CSD for interpretation issues that matter across survey rounds

### 5. Review and QC

Before formal QC, do a quick output review:

- missingness of core GLD variables
- lstatus adult/child coverage
- suspicious value distributions
- obvious year-to-year breaks if a series exists

Then run formal QC and interpret the flags rather than treating every flag as a coding error.

### 6. Repo workflow

If the user wants repo updates:

- identify the correct branch first
- avoid disturbing unrelated local changes
- use a worktree if necessary
- sync the intended do-files, CSD, and supporting notes

## Practical standard

The workflow is not complete unless you have considered:

- folder structure
- do-file structure
- harmonized output
- documentation
- QC
- repo synchronization

Do not stop at analysis if the user clearly wants end-to-end execution.
