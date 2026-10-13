---
name: gld-adjacent-year-reuse-report
description: Use when creating an abridged GLD adjacent-year reuse report that compares a target raw survey year with a completed reference year to decide which harmonization code blocks can be reused, adapted, or must be rebuilt. Use before adapting a reference-year GLD do-file to a neighboring survey year.
---

# GLD Adjacent-Year Reuse Report

## Goal

Create an abridged report that answers one question:

Can the reference-year harmonization logic be reused for the target raw survey year?

This is not a full GLD survey report. It is a reuse report for adapting one year to another.

## Required companion skill

Open `gld-language-style` before writing the report. The report must be plain, evidence-bound, and useful to a reviewer or do-file agent. State the finding first, then the evidence and practical consequence.

If labor-status reuse is risky, also open `gld-labor-status-report` and `gld-employment-blocks`.

If the user asks to publish the work, also open `gld-report-pr-workflow` and use the same branch, commit, push, and draft pull request discipline used for full survey reports.

## Hard rules

- Use raw data as the evidence for variable availability.
- Do not use harmonized outputs as evidence for raw-variable availability.
- Do not inspect the target-year harmonization do-file unless the user explicitly asks for comparison or review.
- The reference-year report or reference-year do-file may be used to identify required raw variables and coding blocks.
- If evidence is missing, name the missing variable, document, or diagnostic. Do not infer.
- Use unweighted counts for mapping decisions, route checks, and raw cross-tabs.
- Use weighted counts only for distribution, coverage, or comparability checks.
- Store the reuse report in the target-year harmonized `Work` folder. Do not save the report in the repository root, raw-data folder, or a scratch directory.

## Required inputs

Identify or ask for:

- ISO3
- survey acronym
- reference year
- target year
- reference raw data path
- target raw data path
- reference report or reference do-file
- target harmonized `Work` folder

## Required artifacts

Create all artifacts in the target-year harmonized `Work` folder:

```text
{ISO3}_{TARGET_YEAR}_adjacent_year_reuse_report.md
{ISO3}_{TARGET_YEAR}_compare_raw_to_{REFERENCE_YEAR}.do
{ISO3}_{TARGET_YEAR}_compare_raw_to_{REFERENCE_YEAR}.log
{ISO3}_{TARGET_YEAR}_vs_{REFERENCE_YEAR}_raw_variable_metadata.csv
{ISO3}_{TARGET_YEAR}_vs_{REFERENCE_YEAR}_key_variable_reuse_check.csv
{ISO3}_{TARGET_YEAR}_vs_{REFERENCE_YEAR}_gld_variable_reuse_matrix.csv
```

These are the required local artifacts. For GitHub publication, publish the report and CSV files by default. Publish logs only if the user asks for them and after removing local absolute paths or other machine-specific details.

## Diagnostic contract

Before writing the report, create and run a diagnostic do-file or equivalent script that does all of the following:

1. Opens the reference raw data and target raw data.
2. Counts observations and variables in each file.
3. Extracts variable name, storage type, value label, variable label, and nonmissing count.
4. Merges reference and target metadata by variable name.
5. Exports the full metadata comparison.
6. Builds a key-variable list from the reference-year report or reference-year do-file.
7. Checks whether each key variable exists in the target raw data.
8. Exports the key-variable reuse checklist.
9. Builds a GLD-variable reuse matrix for every GLD variable harmonized in the reference year.
10. Exports the GLD-variable reuse matrix.
11. Tests whether the reference-year person ID construction works in the target raw data when possible.
12. If the reference ID is absent, tests plausible target ID candidates and records each failed or successful candidate.
13. Checks whether reference-year weight variables exist in the target raw data and have comparable names and types.
14. Runs sensitive checks for variables or blocks where reuse is risky.

## GLD variable reuse matrix

The report must include a variable-level table for all GLD variables harmonized in the reference year. Use this source priority:

1. Reference report first.
2. Reference do-file second.
3. Reference harmonized schema only to identify the GLD variable inventory if the first two sources are incomplete.

Do not use the reference harmonized schema to prove raw-variable construction. Construction must come from the reference report or reference do-file. Use target-year raw data and documentation to decide whether the construction applies in the target year.

The exported GLD-variable reuse matrix CSV must use exactly these columns:

```text
gld_variable,reference_raw_sources,target_raw_sources,reuse_status,target_year_implication,evidence_note
```

The CSV `reuse_status` column must use exactly these letter grades:

- `A`: the target year supports the same raw variables and the same harmonization code can be reused.
- `B`: the target year supports the same concept and logic, but raw variable names changed.
- `C`: the target year has the information, but harmonization code must change because categories, routing, labels, units, universes, or construction logic changed.
- `D`: the target year does not have the information needed to construct the variable.

The report table must display the status as a colored letter circle, not as plain text. Use this legend and these exact HTML markers:

| Report marker | CSV status | Meaning |
|---|---|---|
| <span style="display:inline-block;width:1.4em;height:1.4em;line-height:1.4em;border-radius:50%;background:#1a9850;color:white;text-align:center;font-weight:700;">A</span> | `A` | Same raw variables and same harmonization code can be reused. |
| <span style="display:inline-block;width:1.4em;height:1.4em;line-height:1.4em;border-radius:50%;background:#91cf60;color:white;text-align:center;font-weight:700;">B</span> | `B` | Same concept and logic, but raw variable names changed. |
| <span style="display:inline-block;width:1.4em;height:1.4em;line-height:1.4em;border-radius:50%;background:#fee08b;color:#222;text-align:center;font-weight:700;">C</span> | `C` | Information exists, but categories, routing, labels, units, universes, or logic changed. |
| <span style="display:inline-block;width:1.4em;height:1.4em;line-height:1.4em;border-radius:50%;background:#d73027;color:white;text-align:center;font-weight:700;">D</span> | `D` | Information needed to construct the variable is absent. |

Do not use harmonized target-year output as evidence for the status.

## Sensitive checks

Always run a labor-status check if the reference year constructs `lstatus` from questionnaire routes.

The labor-status check must:

- Apply the reference-year route logic to target raw data where variables are available.
- Skip only routes whose raw variables are absent.
- State which routes could not be tested.
- Tabulate the resulting target-year route status.
- Cross-tab the route status against a target-year summary labor/activity variable if one exists, such as `CONDACT`.

If any variables required for the reference-year labor-status route are missing, renamed, or not testable in the target year, redo the target-year labor-status section the same way as a full survey report:

- reopen `gld-labor-status-report` and `gld-employment-blocks`
- identify the target-year labor-module universe and minimum labor age
- reconstruct target-year employment blocks from the target questionnaire route and retained raw variables
- reconstruct target-year unemployment from the target non-employed route
- cross-tab constructed target labor status against any retained target summary labor/activity variable
- document which reference-year labor routes are reusable, which require target-year-specific coding, and which are not testable from current evidence

Do not treat missing labor-route variables as a simple reuse note. Missing labor-status inputs require a target-year labor-status reconstruction before a do-file agent can adapt `lstatus`, `nlfreason`, `potential_lf`, or unemployment-duration logic.

Run additional sensitive checks only when the reference logic depends on variables that are missing, renamed, type-changed, or label-changed in the target year.

## Required report structure

The report must use exactly this section order and these table columns:

```markdown
# {ISO3} {TARGET_YEAR} Adjacent-Year Reuse Report

Reference year: {REFERENCE_YEAR}<br>
Target year: {TARGET_YEAR}<br>
Date: {DATE}

## 1. Inputs Checked

Briefly state the raw files, reference do-file or report, and documents checked.

Also state what was not inspected:

The existing {TARGET_YEAR} harmonization do-file was not inspected. This report compares the {TARGET_YEAR} raw data with the {REFERENCE_YEAR} raw data and the variables required by the {REFERENCE_YEAR} harmonization logic.

## 2. Overall Reuse Finding

Write one short paragraph with the conclusion.

Example:

The {REFERENCE_YEAR} code is partly reusable for {TARGET_YEAR}. The demographic, education, labor, main-job status, classification, and main-job wage variables mostly match. The main exceptions are {specific variables or blocks}. These blocks require target-year-specific coding before the do-file can be reused safely.

## 3. Raw Data Structure Comparison

| Item | Reference year | Target year |
|---|---:|---:|
| Observations |  |  |
| Variables |  |  |
| Common variable names |  |  |
| Variables only in reference year |  |  |
| Variables only in target year |  |  |
| Common variables with type differences |  |  |
| Common variables with label differences |  |  |

After the table, write one paragraph explaining whether the raw data structure is close enough for reuse.

## 4. Key Variable Availability

Start this section with a GLD-variable reuse matrix. Include every GLD variable harmonized in the reference year, not only the variables with problems. This is the main summary table for the adjacent-year reuse decision.

| GLD variable | Reference-year raw source(s) | Target-year raw source(s) | Reuse status | Target-year implication |
|---|---|---|---|---|
| `weight` |  |  | <span style="display:inline-block;width:1.4em;height:1.4em;line-height:1.4em;border-radius:50%;background:#1a9850;color:white;text-align:center;font-weight:700;">A</span> |  |

After the variable-level matrix, add the block-level summary below. Focus on variables that affect harmonization decisions. Do not list every difference unless it matters for coding.

| Block | Reference-year variables absent from target year | Reuse consequence |
|---|---|---|
| IDs and weights |  |  |
| Geography |  |  |
| Migration |  |  |
| Labor status |  |  |
| Employment status and sector |  |  |
| Wages |  |  |
| Industry and occupation |  |  |
| Education |  |  |

## 5. Identifier and Weight Checks

Briefly state:

- whether the reference-year person ID exists in the target year
- whether a target-year substitute is unique
- whether weights exist and have comparable names and types
- whether there is any duplicate ID issue

This section should be concrete. If an ID candidate fails, state the tested candidate and the duplicate count.

## 6. Sensitive Variable Checks

Include only variables or blocks where reuse is risky.

For HND 2022 from HND 2023, this was `lstatus`.

### Labor Status

The reference-year route-based labor-status rule was applied to the target raw data where variables were available. The target year lacks `{missing_variable}`, so that route could not be tested.

If any required labor-status route variable is missing, add a target-year reconstruction note after this paragraph. The note must follow the `gld-labor-status-report` logic: minimum labor age, employment blocks, unemployment route, summary-variable comparison if available, and coding implication.

| Status from reference-year rule | Count |
|---|---:|
| Employed |  |
| Unemployed |  |
| Outside labor force |  |
| Missing |  |

Comparison against target-year summary activity variable:

| Summary activity category | Employed route | Unemployed route | Non-LF route | Missing route | Total |
|---|---:|---:|---:|---:|---:|
|  |  |  |  |  |  |

After each sensitive check, write one short paragraph explaining the practical consequence for reuse.
```

## Final validation

Before finalizing, check that:

- all required artifacts exist
- the diagnostic completed
- the report has all six required sections in order
- Section 4 includes a GLD-variable reuse matrix covering every GLD variable harmonized in the reference year
- the report reuse matrix displays status as colored letter circles, not text labels
- the CSV reuse matrix uses only `A`, `B`, `C`, or `D` in `reuse_status`
- Section 4 uses the required block rows
- every reuse claim is backed by target raw-variable availability or marked as an evidence gap
- every missing key variable that affects coding appears in Section 4 or Section 6
- if labor-status route variables are missing or not testable, Section 6 includes a target-year labor-status reconstruction using `gld-labor-status-report` and `gld-employment-blocks`
- no target-year harmonization code was inspected unless explicitly allowed
- no unsupported questionnaire or documentation claim was added
- the prose follows `gld-language-style`

## GitHub pull request

After the local report and diagnostics are complete, publish the adjacent-year reuse artifacts through a draft pull request when the user asks for GitHub publication.

Use the same safeguards as `gld-report-pr-workflow`:

- preserve the GLD folder structure in the GLD report repository identified by `gld-report-pr-workflow` or explicitly provided by the user
- place the reuse report and diagnostic artifacts in the target-year harmonized `Work` folder
- create or switch to a country-year branch from the remote default branch
- stage only the intended adjacent-year reuse artifacts
- do not commit raw microdata, harmonized output data, local configuration, or unrelated files
- commit with a message such as `Add {ISO3} {TARGET_YEAR} adjacent-year reuse report`
- push the branch and open a draft pull request
- state in the PR body that the artifacts are reuse diagnostics, not harmonization code changes

Stop after opening the draft pull request unless the user explicitly asks to continue into do-file adaptation.
