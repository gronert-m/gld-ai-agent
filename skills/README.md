# GLD Survey Report Skills

This folder contains the skills used to create, review, convert, and publish GLD survey reports such as `GEO_2023_report.md`.

The report workflow is organized around one main orchestrator skill and a set of specialist section skills. The orchestrator controls the order and evidence standards. The specialist skills write the individual report sections.

## Main Orchestrator

Start with [`gld-full-survey-report`](./gld-full-survey-report/SKILL.md) when creating or refreshing a complete GLD survey report.

The orchestrator:

- defines the required report order
- calls the specialist report skills in sequence
- requires an evidence ledger for every substantive claim
- prevents unsupported claims from entering the report
- checks that the final report is complete and internally consistent

The report should be built in this order:

```markdown
# Intake materials
# Variable availability status
# Subnational ID
# Weights and observations
# Migration
# Labor status
# Employment status and sector
# Wages
# Industry and occupation classifications
# Education
```

## Choosing The Workflow

Use a full report only when the survey is the first report for that country-survey series, or when no usable prior report exists.

For later years in the same survey series, do not recreate the whole report from scratch by default. Start from the most recent prior report and create a shortened update report. The update should focus on what changed:

- whether raw variable names changed
- whether questionnaire routing changed
- whether labor-status logic changed
- whether weights, geography, or representativeness changed
- whether wage, industry, occupation, education, or migration source variables changed
- whether previous evidence gaps were resolved or new gaps appeared

If the update checks show no meaningful change in a section, state that briefly rather than repeating the full baseline discussion.

## Recommended Prompt: First Survey In A Series

Use this prompt when there is no prior report for the country-survey series, or when the existing report is not usable as a baseline. The goal is to create the report first and then open a pull request:

```markdown
Please use the `gld-full-survey-report` workflow to create a complete GLD survey report for:

- Country/year/survey: [ISO3 YEAR SURVEY]
- Raw survey folder: [path to ..._V##_M]
- Harmonized survey folder: [path to ..._V##_M_V##_A_GLD]
- GitHub repo for publication: [path to local gld-ai repo, if different from the survey folder]

The goal is to do the report first, then create a pull request into GitHub.

Please:
1. Locate the raw data, questionnaire, official report, technical/methodology notes, existing do-file, and any prior harmonized materials.
2. Create the report in the harmonized survey `Work` folder as `{ISO3}_{YEAR}_report.md`.
3. Open and follow `gld-full-survey-report`, then re-open the relevant specialist skill every time you draft, revise, or audit a section. Do not rely on the orchestrator alone.
4. Build the report in the required order:
   - Intake materials
   - Variable availability status
   - Subnational ID
   - Weights and observations
   - Migration
   - Labor status
   - Employment status and sector
   - Wages
   - Industry and occupation classifications
   - Education
5. Use raw data and documentation as evidence. Do not use harmonized outputs as evidence for raw-variable availability.
6. Explicitly identify what secondary-activity information is available, including secondary-job trigger, `empstat_2`, `ocusec_2`, secondary hours, and secondary earnings/unit variables.
7. Use unweighted counts for mapping decisions and weighted counts for distribution, coverage, or comparability checks.
8. Run a final unsupported-claim review and make sure evidence gaps are stated clearly.
9. After the report is complete, use `gld-report-pr-workflow` to copy the report into the correct GLD folder structure in the GitHub repo, commit only the intended report artifact, push the branch, and open a draft pull request.
```

Short version:

```markdown
Use `gld-full-survey-report` to create a complete GLD survey report for [ISO3 YEAR SURVEY] using the raw folder [path] and harmonized folder [path]. Save the report as `{ISO3}_{YEAR}_report.md` in the harmonized `Work` folder. After the report is complete and reviewed for unsupported claims, use `gld-report-pr-workflow` to publish only the report artifact to GitHub and open a draft PR.
```

## Recommended Prompt: Follow-Up Survey Year

Use this prompt when a prior report already exists for the same country-survey series:

```markdown
Please create a shortened GLD survey report update for:

- Country/year/survey: [ISO3 YEAR SURVEY]
- Current raw survey folder: [path to current ..._V##_M]
- Current harmonized survey folder: [path to current ..._V##_M_V##_A_GLD]
- Prior report to use as baseline: [path to prior {ISO3}_{YEAR}_report.md]
- GitHub repo for publication: [path to local gld-ai repo, if different from the survey folder]

The goal is to start from the prior report, check what changed in the new survey year, update only the sections that need changes, and then create a pull request into GitHub.

Please:
1. Read the prior report first and treat it as the baseline.
2. Locate the current raw data, questionnaire, official report, technical/methodology notes, existing do-file, and prior harmonized materials.
3. Open and follow `gld-full-survey-report`, then re-open the relevant specialist skill every time you draft, revise, or audit a section. Do not rely on the orchestrator alone.
4. Compare the current year against the prior report and identify whether any of the following changed:
   - raw variable names or labels
   - questionnaire routing
   - labor-status logic
   - weights or population coverage
   - subnational geography or representativeness
   - migration variables
   - employment-status or sector variables
   - secondary activity variables, including `empstat_2`, `ocusec_2`, secondary hours, and secondary earnings/unit variables
   - wage variables, wage universe, units, or brackets
   - industry or occupation coding/classification
   - education variables or education universe
5. Create the report in the current harmonized survey `Work` folder as `{ISO3}_{YEAR}_report.md`.
6. Keep the report concise. Do not repeat unchanged baseline material at length. For unchanged sections, say briefly that the prior logic still applies and name the evidence checked.
7. Use raw data and documentation as evidence. Do not use harmonized outputs as evidence for raw-variable availability.
8. Use unweighted counts for mapping decisions and weighted counts for distribution, coverage, or comparability checks.
9. Run a final unsupported-claim review and make sure evidence gaps are stated clearly.
10. After the report update is complete, use `gld-report-pr-workflow` to copy the report into the correct GLD folder structure in the GitHub repo, commit only the intended report artifact, push the branch, and open a draft pull request.
```

Short version:

```markdown
Use the prior [ISO3 SURVEY] report as the baseline and create a shortened update report for [ISO3 YEAR SURVEY]. Check whether variable names, questionnaire routing, labor-status logic, weights, geography, wages, classifications, migration, or education changed. Only expand sections where something changed or evidence is unclear. Save the report as `{ISO3}_{YEAR}_report.md`, then use `gld-report-pr-workflow` to publish only the report artifact to GitHub and open a draft PR.
```

## Report Section Skills

Each section of the report is owned by a specialist skill.

| Report section | Main question answered | Skill |
|---|---|---|
| Intake materials | What evidence files do we have? | [`gld-intake-materials-checklist`](./gld-intake-materials-checklist/SKILL.md) |
| Variable availability status | Which GLD variable blocks are visible in the raw data? | [`gld-variable-availability-checklist`](./gld-variable-availability-checklist/SKILL.md) |
| Subnational ID | What geography is available, and what level is representative? | [`gld-subnational-representativeness-report`](./gld-subnational-representativeness-report/SKILL.md) |
| Weights and observations | Does the weighted sample align with expected population coverage? | [`gld-weights-observations-report`](./gld-weights-observations-report/SKILL.md) |
| Migration | Can migration variables be constructed from the raw data? | [`gld-migration-report`](./gld-migration-report/SKILL.md) |
| Labor status | How do the questionnaire routes define employed and unemployed people? | [`gld-labor-status-report`](./gld-labor-status-report/SKILL.md) |
| Employment status and sector | How do raw job-status and ownership categories map to GLD, including secondary activity when available? | [`gld-employment-status-sector-report`](./gld-employment-status-sector-report/SKILL.md) |
| Wages | What income concept is available, and how should main and secondary earnings be constructed? | [`gld-wage-report`](./gld-wage-report/SKILL.md) |
| Industry and occupation classifications | What classification systems are used or inferable? | [`gld-classification-code-report`](./gld-classification-code-report/SKILL.md) |
| Education | How do raw education categories map to GLD education levels? | [`gld-education-report`](./gld-education-report/SKILL.md) |

## Supporting Skills

Some report sections need deeper harmonization logic. These supporting skills are used when the specialist report skill requires additional checks.

| Area | Skill | Purpose |
|---|---|---|
| Folder structure | [`gld_folder_structure`](./gld_folder_structure/SKILL.md) | Confirms the raw and harmonized survey folders follow the GLD layout. |
| Geography | [`gld_subnational_ids`](./gld_subnational_ids/SKILL.md) | Supports `subnatid1`, `subnatid2`, `subnatid3`, and `subnatidsurvey` decisions. |
| Labor status | [`gld_labor_status`](./gld_labor_status/SKILL.md) | Supports GLD labor-force-status coding and review. |
| Labor blocks | [`gld-employment-blocks`](./gld-employment-blocks/SKILL.md) | Reconstructs mutually exclusive employment and unemployment blocks from questionnaire routes. |
| Wages | [`gld_wage_no_compen`](./gld_wage_no_compen/SKILL.md) | Supports `wage_no_compen`, `unitwage`, `wage_no_compen_2`, and `unitwage_2` coding decisions. |
| Migration | [`gld_migration`](./gld_migration/SKILL.md) | Supports construction of `migrated_*` variables. |
| Industry | [`gld_isic_industry`](./gld_isic_industry/SKILL.md) | Supports ISIC version and `industrycat_isic` decisions. |
| Occupation | [`gld_isco_occupation`](./gld_isco_occupation/SKILL.md) | Supports ISCO version and `occup_isco` decisions. |
| Education | [`gld-education-levels`](./gld-education-levels/SKILL.md) | Supports education-level harmonization into `educat7`; `educat5` and `educat4` are downstream givens and should not be mapped separately. |
| Stata execution | [`stata-app-location`](./stata-app-location/SKILL.md) | Helps run Stata diagnostics or harmonization scripts locally. |

## Evidence Rule

The report is evidence-first.

Every substantive claim should be traceable to one of the following:

- raw data
- questionnaire
- official survey report
- technical or methodology note
- codebook, data dictionary, or value labels
- trusted external reference, such as an administrative-division source
- existing do-file, but only as a comparison or check

The report should not use harmonized output as evidence for raw-variable availability.

## Count Rule

Use unweighted counts for mapping decisions, such as raw category mappings, questionnaire route counts, or code-validity checks.

Use weighted counts for distribution or comparability checks, such as year-to-year comparisons, suspicious employment-status shares, wage coverage, or population representativeness.

## How The Workflow Fits Together

The report is the evidence layer that sits before harmonization coding. It documents what the raw data, questionnaire, official report, and technical materials support, so later coding decisions are traceable and reviewable.

The intended workflow has two phases. The first phase creates the report. The second phase publishes the completed report to GitHub.

Report phase for a first survey:

1. Read the raw data and documents.
2. Write the report using [`gld-full-survey-report`](./gld-full-survey-report/SKILL.md).
3. Run the final unsupported-claim review.
4. Make evidence gaps visible to the reviewer.

Report phase for a follow-up survey year:

1. Read the most recent prior report for the same country-survey series.
2. Compare the current raw data and documentation against the prior report.
3. Update only sections where variables, questionnaire logic, weights, geography, or other evidence changed.
4. Keep unchanged sections short and explicitly say what was checked.
5. Run the final unsupported-claim review.

Publication phase:

1. Use [`gld-report-pr-workflow`](./gld-report-pr-workflow/SKILL.md).
2. Copy only the completed report into the correct GLD folder structure in the GitHub repository.
3. Commit and push only the intended report artifact.
4. Open a draft pull request.

The report can later become the evidence base for coding. That separate handoff uses [`gld-report-to-do-file`](./gld-report-to-do-file/SKILL.md).

## Report To Code

Use [`gld-report-to-do-file`](./gld-report-to-do-file/SKILL.md) after a report has been approved.

This skill creates a report-to-code plan and then guides do-file updates only for blocks where the report evidence is sufficient. It is designed to prevent coding from weak assumptions or variable names alone.

The report-to-code plan must be variable-level whenever possible. The agent should re-open the relevant report section and specialist skill immediately before coding each touched block, then record the coding action and validation result in the plan.

Recommended prompt:

```markdown
Please use `gld-report-to-do-file` to convert the approved report into the GLD do-file for:

- Country/year/survey: [ISO3 YEAR SURVEY]
- Approved report: [path to Work/{ISO3}_{YEAR}_report.md]
- Raw survey folder: [path to ..._V##_M]
- Harmonized survey folder: [path to ..._V##_M_V##_A_GLD]

Do not just read the orchestrator once. For every topic or variable block you touch, re-open and follow the relevant specialist skill at the moment you code that block. Read the report section and the specialist skill together before editing.

For each block:
1. Read the relevant report section.
2. Re-read the relevant specialist skill.
3. Inspect the existing do-file block inside its HTML-style tags.
4. Verify the raw variables cited in the report.
5. Implement only the coding decisions supported by the report and raw/questionnaire evidence.
6. Do not add extra assumptions or mappings that are not in the report.
7. If the report is incomplete or conflicts with the raw data, stop coding that block and record it as `hold`.
8. After coding, validate that the do-file logic matches the report exactly.

Create or update `Work/{ISO3}_{YEAR}_report_to_code_plan.md` with one row per coded GLD variable or tightly coupled variable set showing:
- report section
- exact report decision implemented
- raw variables used
- questionnaire/document evidence
- specialist skill re-read
- coding action
- validation result
- unresolved issues

The plan must include separate rows for secondary counterparts such as `empstat_2/ocusec_2`, `industrycat10_2/occup_2/whours_2`, and `wage_no_compen_2/unitwage_2` whenever the report identifies secondary activity or secondary earnings sources. If the report does not support coding them, mark those rows as `hold` rather than omitting them.

Apply these guardrails:
- Do not manually map `educat5`, `educat4`, `industrycat5`, or `industrycat4`; these are downstream givens.
- Preserve standard GLD variable labels and value labels.
- Keep all code inside the relevant HTML-style variable blocks unless the template requires otherwise.
- Use raw data and questionnaire/documentation as evidence; do not use harmonized outputs as raw evidence.
- If secondary activity information exists, do not finish until supported secondary counterparts such as `empstat_2`, `ocusec_2`, `industrycat10_2`, `occup_2`, `whours_2`, `wage_no_compen_2`, and `unitwage_2` are either coded or explicitly marked `hold` in the report-to-code plan.
- If code and report disagree, update the report-to-code plan and ask before choosing a new interpretation.

After implementation, run a final report-code alignment audit before finalizing.
```

## Publication

Use [`gld-report-pr-workflow`](./gld-report-pr-workflow/SKILL.md) when publishing a completed report to the `gld-ai` repository.

The report belongs under the harmonized survey `Work` folder:

```text
{ISO3}/{ISO3}_{YEAR}_{SURVEY}/{ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD/Work/{ISO3}_{YEAR}_report.md
```

Example:

```text
GEO/GEO_2023_LFS/GEO_2023_LFS_V01_M_V03_A_GLD/Work/GEO_2023_report.md
```

## Final Review

Before considering a report complete, check that:

- all required sections are present
- sections appear in the required order
- each table uses the expected columns
- each statistic comes from raw data, official documents, or documented diagnostics
- missing evidence is stated clearly
- no raw-variable meaning is inferred from names alone
- no representativeness claim is made only from raw geography
- no ISIC, ISCO, or ISCED version is inferred from a few examples
- no wage construction is proposed without currency, scale, frequency, and universe checks
