---
name: gld-weights-observations-report
description: Use when adding or reviewing the `# Weights and observations` section of a GLD survey report. Runs a coverage diagnostic that compares unweighted and weighted observations to WDI population and checks whether the raw survey appears population-representative or limited by age, sex, urban/rural status, geography, or missing weights.
---

# GLD Weights and Observations Report

Use this skill to add or review the `# Weights and observations` section of the `{ISO3}_{YEAR}_report.md` GLD survey report, to judge whether a survey file appears to cover the full population or only a subgroup.

This is a **coverage diagnostic**, not a harmonization decision. Its job is to help a human reviewer see whether the raw data look population-representative, age-limited, geography-limited, sex-skewed, or missing weights.

Terms used here:
- **Microdata / raw data**: the record-level survey file in the `_M` folder, one row per person or household, before any GLD harmonization.
- **Raw weight**: the sampling weight as it appears in the raw file. This section uses the raw weight only — never a harmonized, imputed, rescaled, or do-file-created weight. That is why every table says *Raw weighted population*, not just *Weighted population*.
- **Representative / coverage**: whether the weighted sample expands to the expected population for a group. Judged against WDI, not assumed from the questionnaire.

## Bundled resources

- `scripts/coverage_diagnostics.do` — runs the benchmark, coverage, missingness, and completion-status calculations and writes four CSVs. Set the inputs at the top; do not change the calculation logic unless the survey structure requires it and you document why in the report.
- `assets/weights_section_template.md` — the exact section template to fill in. Do not invent a different table format.
- `references/sources.md` — WDI indicator codes, the WDI API pattern, and the GLD Manual links.

## Workflow

1. **Get the WDI total.** Retrieve `SP.POP.TOTL` for the survey ISO3 and year (see `references/sources.md`). If the survey spans years, use the main interview year; if unknown, use the folder-name year and note the choice only if it affects interpretation.
2. **Run the diagnostic.** Open `scripts/coverage_diagnostics.do`, fill the USER INPUTS block (ISO3, year, WDI total, Work-folder path, assembled raw file, and the raw variable names — leave a raw variable blank if it does not exist), then run it. Save the CSVs in the harmonized survey `Work` folder beside `{ISO3}_{year}_report.md`; use `/tmp` only for throwaway tests.
3. **Fill the template.** Copy `assets/weights_section_template.md` into the report and populate it from the four CSVs. Use the status cell only as a flag indicator: blank means no issue is flagged; `flag` means the row needs reviewer attention. If a raw label is not in English, keep the original and add an English-translation column immediately after it (the only permitted extra column).
4. **Interpret.** Apply the gap-assessment and status rules below, then run the validation checks.

## Evidence boundary

Base the section only on raw data, dataset-derived metadata, raw survey weights, and the WDI series. Do not use harmonized outputs, constructed GLD variables, or do-file-created weights. If a do-file fills or rescales raw weights, mention that only as later harmonization context if asked. Do not infer exclusions from the questionnaire alone — use it only as supporting context once the data show a pattern.

## Gap assessment

Compute `gap_pct = 100 * (raw_weighted_population - WDI_population) / WDI_population`. In the opening paragraph, describe the absolute gap as:
- `negligibly different` if `|gap_pct| <= 10`
- `substantially different` if `|gap_pct| > 10`

If no usable weight exists, write: *No usable weight variable was identified, so the raw file cannot be compared to WDI population totals on a weighted basis.*

## Status rules

Use only blank or `flag`. A blank status means no issue is flagged. `flag` means the row needs reviewer attention. Do not use green, yellow, red, traffic-light symbols, or explanatory text in the status cell.

Apply `flag` sparingly. Use it only when a row is genuinely suspicious, meaning there is specific, observable evidence of an unexpected gap, exclusion, or implausible value:
- **Total vs WDI**: flag if `|gap_pct| > 10` unless the gap is clearly explained by the expected survey universe.
- **Age**: flag if the data clearly exclude children or adults unexpectedly, or a weighted age group is far from its WDI benchmark.
- **Urban/rural**: flag if only urban or only rural is present but the survey is meant to be national.
- **Sex**: flag if only one sex is present in a general-population survey, or the split is clearly implausible.
- **Geography**: flag if major expected regions are absent or the survey is limited to a subset.

If a subgroup is partial but explainable, leave the status blank and explain the shared caveat once in the prose above the table. Do not add notes for ordinary self-explanatory rows.

## Record-completion interpretation

The diagnostic reports the share of records with >50%, >75%, and >90% missing variables (IDs and admin fields excluded). High missingness is often valid skip-pattern behavior:
- Do not flag high `>50% missing` by itself.
- If age 15+ shows high `>75%`/`>90%` missing or nontrivial missing weights, separately inspect age-eligible records with a missing first labor question.
- Interpret sex and urban/rural rows relative to the variables available for those groups (e.g. if urban/rural is missing for children because geography is only in the labor file, say so once in prose).
- Explain patterns in prose, not many row-level notes.

For survey completion status, do not confuse marital status, employment status, or self-assessed labor status with respondent/household completion status.

## Formatting

Thousands separators for counts; whole numbers for weighted populations; one decimal for shares and WDI gaps and completion percentages; blank cells (not `NA`) where a statistic cannot be computed; short notes only when they change interpretation.

## Validation

Before finalizing, confirm: the weight variable is actually nonmissing for the relevant records; weighted totals come only from the raw-file weight; WDI country and year match the survey; subgroup rows use observed data, not documentation; and flagged rows are not over-explained when the issue is obvious.
