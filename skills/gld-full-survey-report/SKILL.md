---
name: gld-full-survey-report
description: Use when creating or refreshing a complete GLD survey report Markdown file from raw data, questionnaires, official reports, technical documents, and existing harmonization materials. Orchestrates the GLD report-section skills, enforces evidence-first writing, and runs a final unsupported-claim review.
---

# GLD Full Survey Report

## Purpose

Create the complete GLD survey report from one prompt while preserving the rigor of separate specialist prompts.

This is an orchestrator skill. It does not replace the specialist skills. It tells the agent what order to run them in, what evidence each section requires, and how to review the final report for unsupported claims.

## Output file

Save the Markdown report in the harmonized survey `Work` folder.

Use:

```text
{ISO3}_{YEAR}_report.md
```

Example:

```text
GEO_2023_report.md
```

## Required Specialist Skills

Use these section skills in sequence:

- `gld-intake-materials-checklist`
- `gld-variable-availability-checklist`
- `gld-subnational-representativeness-report`
- `gld-weights-observations-report`
- `gld-migration-report`
- `gld-labor-status-report`
- `gld-employment-status-sector-report`
- `gld-wage-report`
- `gld-classification-code-report`
- `gld-education-report`

`gld-variable-availability-checklist` supports both `# Variable availability status` and `# Other constructible GLD variables`.

The agent must open and follow the relevant specialist skill before drafting each section. Do not draft a section from memory, from a previous report, or from the orchestrator alone. The orchestrator defines the order and evidence standard; the specialist skill defines the section-specific structure, required tables, exact columns, status symbols, and validation checks.

Use `gld-language-style` whenever drafting or revising narrative prose. The report should be code-ready without sounding like a code diary. It should use plain language, state evidence gaps directly, and avoid em-dashes or over-polished AI transitions.

Skill reading is repeated, not one-time. Re-open the relevant specialist skill every time a section is drafted, revised, or audited. If returning to a section after working elsewhere, re-read that specialist skill before editing the section again.

Use supporting harmonization skills when needed:

- `gld-language-style`
- `gld-decision-diary`
- `gld_subnational_ids`
- `gld_labor_status`
- `gld-employment-blocks`
- `gld-education-levels`
- `gld_isic_industry`
- `gld_isco_occupation`
- `gld_wage_no_compen`
- `gld_migration`
- `stata-app-location`

Use publication support when the user asks to commit the report, create a branch, or open a pull request:

- `gld-report-pr-workflow`

Use review support after the report is complete and before publishing the PR:

- `gld-report-review`

## Folder Structure Awareness

The human is responsible for preparing the GLD folder structure before this report workflow starts. Do not run the folder-structure workflow, create survey folders, move raw files, rename documentation, or reorganize `Doc` contents during report creation unless the user explicitly asks for folder setup.

GLaDA should still know the expected structure so it can find materials and flag problems:

- raw folder: `COUNTRY_YEAR_SURVEY_V##_M`
- harmonized folder: `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD`
- raw data usually under raw `Data/Original` or `Data/Stata`
- questionnaires under raw and harmonized `Doc/Questionnaires`
- official reports, methodology notes, codebooks, classification files, and `Where is this data from - ReadMe.txt` under raw and harmonized `Doc/Technical`
- report output under harmonized `Work`

If the expected structure is incomplete or files appear misplaced, note the issue in the intake materials section and continue only if the raw folder, harmonized folder, and required evidence files can still be identified.

## Report Order

This is the canonical section order and the owning specialist skill for each heading. It is the single source of truth: specialist skills should not redeclare their neighbors, only say "after the last preceding section present." Do not reorder unless the user explicitly asks.

| # | Report heading | Specialist skill |
|---|---|---|
| 1 | `# Intake materials` | `gld-intake-materials-checklist` |
| 2 | `# Variable availability status` | `gld-variable-availability-checklist` |
| 3 | `# Other constructible GLD variables` | `gld-variable-availability-checklist` |
| 4 | `# Subnational ID` | `gld-subnational-representativeness-report` |
| 5 | `# Weights and observations` | `gld-weights-observations-report` |
| 6 | `# Migration` | `gld-migration-report` |
| 7 | `# Labor status` | `gld-labor-status-report` |
| 8 | `# Employment status and sector` | `gld-employment-status-sector-report` |
| 9 | `# Wages` | `gld-wage-report` |
| 10 | `# Industry and occupation classifications` | `gld-classification-code-report` |
| 11 | `# Education` | `gld-education-report` |

## Orchestration via sub-agents

To produce the report, open and follow `references/orchestration.md` step by step. It is
the single source of truth for the execution recipe: the canonical section map, the
sub-agent briefing template, decision-diary requirement, spawn waves and their
dependencies, file naming, assembly, validation, and stop conditions. Do not
improvise the orchestration from this page alone. Open that file and follow it
exactly.

## Evidence Ledger

The evidence ledger is embedded directly in the report. Do not create a separate evidence-ledger file by default.

Each report section should show its evidence through the required prose, tables, source references, raw variable names, counts, and validation notes from the specialist skill. If evidence is missing or uncertain, state that directly in the relevant section.

Only create a separate evidence-ledger file if the user explicitly asks for one.

| Section | Required evidence | If missing |
|---|---|---|
| Intake materials | folder contents in `Doc`, `Data`, `Programs`, prior harmonized folders | say not found or partial |
| Variable availability | raw data metadata and variable/value labels only | mark unavailable or uncertain; do not use harmonized variables as raw evidence |
| Other constructible GLD variables | dataset evidence for constructible variables not fully covered by specialist sections, including `relationharm`, `marital`, `disability`, `firmsize`, secondary-job detail, annual hours, and survey or classification metadata | state unavailable, uncertain, or covered in another section; do not silently omit constructible variables |
| Subnational ID | official report geography, raw geography variables, a durable external admin reference (the GLD Geography manual, ISO 3166-2, the national statistics office, or the Wikipedia list of administrative divisions by country) | do not claim representativeness beyond evidence |
| Weights and observations | raw observations, raw weight variable, raw age/sex/urban/geography variables, WDI benchmark where available, record-completion missingness diagnostic, completion-status variable search | flag benchmark or coverage gaps plainly; say explicitly when no completion-status variable is identified |
| Migration | questionnaire migration wording, raw migration variables, migration reference period, origin geography, reason labels, do-file only as a check | do not infer migration from variable names alone |
| Labor status | questionnaire skip flow, raw labor variables, raw counts, constructed labor-status diagnostic, cross-tab with any retained summary labor-status variable, off-diagonal mismatch review, do-file only as a check | do not infer from GLD code alone; do not use a summary labor variable as the primary construction without reconstructed buckets, cross-tab evidence, and mismatch review |
| Employment status and sector | questionnaire wording, raw status/sector variables, raw labels, secondary-job trigger and secondary status/sector variables, do-file only as a check | flag suspect raw value labels; say explicitly when secondary details are absent |
| Wages | questionnaire income wording, wage universe, exact and bracket variables, currency, raw monetary scale, frequency, business/self-employment and in-kind income sources, secondary-job earnings and unit variables, do-file only as a check | do not code wages from availability alone; say explicitly when secondary earnings are absent |
| Industry and occupation | raw code shape (digit length, padding, and storage type), data labels, questionnaire/codebook/technical docs, secondary-job industry/occupation variables if present, `gld_isic_check`/`gld_isco_check` | say version is inferred if not documented; say whether secondary variables follow the same classification |
| Education | questionnaire education universe, raw education variables, raw labels, raw age checks, do-file only as a check | do not ignore separate attendee/non-attendee variables |

## Anti-Hallucination Rules

- If the questionnaire, raw data, official report, technical note, codebook, do-file, or trusted external admin reference does not support a claim, do not write it as fact.
- Use "not identified", "not stated in the available materials", or "inferred from..." when evidence is incomplete.
- Do not use harmonized output as evidence for raw-variable availability.
- Do not inspect current harmonized do-files, harmonized outputs, quality-check outputs, or prior comparison notes during first-pass report authoring unless the user explicitly asks for a comparison or review task.
- Do not treat raw variable names as proof of meaning when labels or questionnaire contradict them.
- Do not treat every official-report breakdown as representativeness unless the report or methodology supports that interpretation.
- Do not infer ISIC/ISCO/ISCED versions from a few examples; test the full observed code set.
- Do not invent administrative names, education labels, industry labels, or occupation labels.
- If value labels look contaminated (for example, labels are copied from another variable, contradict the questionnaire/codebook, or do not match the variable meaning), say so and use questionnaire/codebook labels when available.
- Do not propose survey-specific mappings for `industrycat5`, `industrycat4`, `educat5`, or `educat4`; treat them as given downstream GLD variables.

## Translation Rule

If raw categories, labels, questionnaire wording, value labels, codebook text, or other source information are not in English, preserve the original wording and add a separate English translation in the report.

For tables that include non-English raw text, add an English translation column immediately after the original raw-text column. This translation column is the only permitted extra column when a specialist skill requires exact table columns.

Examples:

```markdown
| Raw variable code | Raw variable label | English translation | GLD mapping |
|---|---|---|---|
```

```markdown
| Raw reason variable | Raw code | Raw reason label | English translation | GLD `migrated_reason` mapping |
|---|---:|---|---|---|
```

Do not replace the original source wording with the translation. The report should show both when the source is not in English.

## Workflow

### 0. Folder Structure Awareness Check

Before drafting report sections, confirm the human-prepared survey package is understandable enough to proceed.

Check that:

- the raw `_V##_M` folder and harmonized `_V##_M_V##_A_GLD` folder are both inside the survey-year folder
- raw data are not stored directly in the harmonized folder
- `Data/Original`, `Data/Stata`, `Doc/Questionnaires`, `Doc/Technical`, and `Programs` exist where expected in the raw folder
- `Data/Harmonized`, `Data/Additional Data`, `Doc/Questionnaires`, `Doc/Technical`, `Programs`, and `Work` exist where expected in the harmonized folder
- questionnaires and technical documentation are present in the raw folder and duplicated into the harmonized `Doc` folders when available
- each `Doc/Technical` folder has exactly one `Where is this data from - ReadMe.txt`
- loose files directly under `Doc/` are flagged before section drafting begins

Do not create, move, classify, or rename survey files as part of the report workflow. If the folder structure is incomplete or materials are misplaced, flag the issue in the intake materials section and ask the human when the required raw or documentation paths cannot be identified.

### 1. Locate Materials

Identify:

- raw `_V##_M` folder
- harmonized `_V##_M_V##_A_GLD` folder
- raw Stata files
- questionnaires
- official reports
- technical/methodology notes
- existing do-file and prior harmonized materials only as inventory items, not as evidence, unless the task is explicitly a comparison or review task

### 2. Inspect Data Safely

Use summarized outputs, metadata, value labels, counts, and tabulations. Avoid exposing individual records in report text.

Run temporary diagnostics when needed, especially for:

- unique ID checks
- raw variable availability
- other constructible GLD variable checks, including demographics, relationship, marital status, disability, firm size, secondary activity, annual hours, and metadata
- raw value labels
- weighted/unweighted coverage
- migration status, origin, and reason checks
- labor-status building blocks
- cross-tab between reconstructed labor-status buckets and any retained summary labor or activity-status variable, plus review of off-diagonal mismatch groups
- wage exact-value, bracket, currency, scale, and universe checks
- secondary activity trigger, status, sector, hours, and earnings checks
- ISIC/ISCO helper checks
- education mapping tables

### 3. Draft Sections Using Specialist Skills

For each report section:

1. Load the relevant specialist skill.
2. Gather the required evidence.
3. Preserve the specialist skill's required headings, table columns, status vocabulary, and validation checks.
4. Write only the section requested by that skill.
5. If evidence is missing, say so in the section.
6. If revising the section later, re-open the specialist skill before making the revision.
7. Apply `gld-language-style` to keep the prose plain, evidence-bound, and user-facing.

Do not replace required specialist-skill tables with custom table formats unless the user explicitly asks. If additional detail is useful, add it after the required table as a supplemental table or prose note.

### Required Section: Other Constructible GLD Variables

After `# Variable availability status`, add `# Other constructible GLD variables`.

This section prevents constructible GLD variables from being missed merely because they do not have a dedicated specialist section. Use the expanded `gld-variable-availability-checklist` as the starting evidence source, then write a short code-ready table.

Required table:

| GLD variable/block | Raw source variable(s) | Availability | Construction note | Report-to-code action |
|---|---|---|---|---|

Minimum rows to consider:

- `relationharm`
- `marital`
- `disability`
- `firmsize`
- secondary-job detail not already covered elsewhere
- `whours_year` or other annual/full-year hours variables
- survey metadata such as year, wave, quarter, visit, panel, or module identifiers
- classification metadata such as ISCED, ISIC, ISCO, ICLS, or national-classification variables
- any other GLD variable visibly constructible from the raw data

Use `covered elsewhere` in `Report-to-code action` when the construction is fully documented in a later specialist section. Use `hold` when the raw evidence is incomplete. Do not leave a constructible variable out without saying whether it is unavailable, covered elsewhere, code-ready, or held.

### 4. Final Review Pass

Before finishing, review the full report:

- every section exists in the required order
- every table has the expected columns
- every section follows the relevant specialist skill's required headings, table formats, status symbols, and validation checks
- `# Other constructible GLD variables` identifies non-core but constructible GLD variables, or states that none were found
- every statistic comes from raw data, official reports, or documented diagnostics
- every source-based claim names the source type
- no section uses harmonized variables as raw evidence
- labor-status construction starts from questionnaire-route buckets, and any retained summary labor or activity-status variable is cross-tabbed against the constructed status before fallback is considered
- no unsupported classification, representativeness, or questionnaire claim remains
- "not identified" is used where evidence is missing
- stale or duplicated paragraphs are removed
- no em-dashes or filler transitions remain
- comparison notes explain questionnaire meaning and practical consequence, not only GLD versus comparator code differences

## Optional GitHub Publication

If the user asks to publish the report to the `gld-ai` repository:

1. Load `gld-report-review`.
2. Run `gld-report-review` in pre-PR local review mode on the completed report.
3. Fix blocking findings before publication.
4. Load `gld-report-pr-workflow`.
5. Use `{ISO3}_{YEAR}` as the country-year working unit.
6. Preserve the GLD folder structure in the repository.
7. Place the report under the harmonized survey `Work` folder.
8. Commit only the intended report artifact and open a draft pull request.
9. Stop after opening the PR unless the user asks for PR inline review.

## Completion Standard

The task is complete when:

- the report is saved in the harmonized `Work` folder
- all required sections are present or explicitly marked unavailable
- specialist logic was applied for each section
- final review found no unsupported claims
- any unresolved evidence gaps are visible to the human reviewer
- if a PR is opened, the report has passed pre-PR `gld-report-review` or unresolved review risks were explicitly accepted
