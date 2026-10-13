---
name: gld-variable-availability-checklist
description: Use when preparing a dataset-only GLD constructability checklist that checks whether raw variables are available for harmonization, including weights, IDs, demographics, household relationship, marital status, disability, geography, education, labor status, firm size, secondary jobs, full-year or annual hours, industry, occupation, wages, migration, and metadata.
---

# GLD Variable Availability Checklist

Use this skill when the user asks whether a raw survey has the information needed for GLD harmonization, especially during intake, triage, recycle/inherit review, or before drafting variable mappings.

The output is a dataset-evidence section in `{ISO3}_{YEAR}_report.md`, not a harmonization decision. It tells the human reviewer whether the raw dataset contains the variable or variables that can support core GLD variables.

This skill owns the `# Variable availability status` section. It also supplies the dataset evidence that feeds the `# Other constructible GLD variables` section — via the single `other constructible GLD variables` row in the availability table — but that separate section is assembled and produced by `gld-full-survey-report`, which owns its template. From this skill, provide the feeding row; do not produce the separate section here.

Terms used here:
- **Microdata / raw data**: the record-level survey file in the `_M` folder, one row per person or household, before GLD harmonization.
- **Survey-derived variable**: a variable already present in the raw dataset that appears to have been created by the survey producer from questionnaire responses, even if that exact variable does not appear as a questionnaire question. Examples include a raw activity-status or labor-status variable that summarizes multiple employment and unemployment questions.
- **Multiple source variables**: two or more raw variables that must be read together to determine whether a GLD variable is constructible. For example, education may require one variable for people currently attending school and another variable for people not attending school.
- **Incomplete labels**: variable labels or value labels are missing for some files, variables, or observed categories, so the raw data alone do not fully explain the values.
- **Nearby survey**: same country+survey series, then all surveys in that country, then ~5 random surveys within 10 years across countries.

## Bundled resources

- `assets/variable_availability_template.md` — the exact section template (heading, intro sentence, and the full required-row table) to copy and fill. Do not invent a different table format.
- `references/sources.md` — GLD Manual links, the ISIC/ISCO universe tool, and the evidence rule.

## Workflow

1. **Gather dataset evidence.** Inspect raw variable names, labels, value labels/observed categories, nonmissing counts and universes, uniqueness checks, and any summarized metadata workbooks (raw-variable profiles, categorical-values sheets).
2. **Assign a status to each required row** using the symbol rules and evidence boundary below.
3. **Fill the template.** Copy `assets/variable_availability_template.md` into `{ISO3}_{year}_report.md`, replace `{ISO3}`/`{year}`, and populate the table. If the report exists, update or insert only this section unless the user asks for broader edits. Place it after the last preceding section present (canonical order owned by gld-full-survey-report).
4. **Route and validate** using the guidance and checklist below.

## Status symbols

Use exactly these (this section's palette includes yellow):
- `🟢` = raw variable, survey-derived variable, or clear set of source variables found in the dataset
- `🟡` = possible candidate found, but availability is unclear from dataset evidence alone
- `🔴` = no dataset variable or dataset-derived evidence found

This is an availability inventory. Do not downgrade a status only because the variable applies to a module, age group, or expected respondent universe; those nuances belong in later specialist notes unless they make the variable impossible to identify.

## Evidence boundary

Base the status only on the dataset or dataset-derived metadata. Do not mark a variable green because it appears in a questionnaire, prior-year do-file, codebook, or harmonized output; those materials can suggest leads only if the user asks for a broader review. When the dataset does not prove availability, use yellow or red and explain the limited evidence in `Notes`.

## Notes and translation

Keep `Raw variable name(s)` literal and concise (e.g. `FACTOR`, `EDAD`, `ED05 ED08`); list multiple raw variables in the same cell when they are jointly needed, and use `possible: ...` for a lead. Keep `Notes` blank unless there is dataset-level information that changes how a reviewer reads the row, such as directly observed versus survey-derived, multiple raw variables required, only a candidate, non-obvious absence, incomplete labels, or a partial set of source variables. If raw labels/categories shown are not in English, preserve the original and add a separate English-translation column (the only permitted extra column).

## Routing guidance

- Green simple rows can usually move to general mapping after human clearance.
- Yellow rows need a targeted data check to confirm the candidate.
- Red rows should usually be left missing unless another dataset variable is found.
- Nuanced mapping decisions belong in later specialist notes, not in this availability section.

## Validation

Before finalizing:
- every required row has exactly one status symbol
- every green row has a raw variable name or an explicit construction source
- every yellow row names the candidate and explains why availability is unclear
- red rows are not over-explained (notes blank unless a nuance matters)
- household and person identifiers are checked with data, not inferred from names
- if `pid` is not unique within household, confirm whether reuse reflects quarters, waves, visits, panels, or another repeated-record structure
- constructible non-labor variables (`relationharm`, `marital`, `disability`, metadata) are not omitted merely for being outside the labor sections
- constructible job-detail variables (`firmsize`, secondary-job, annual hours) are checked explicitly
- no status relies only on a questionnaire, codebook, prior-year do-file, or harmonized output
