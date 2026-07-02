# GLD Survey Report Skills

This folder contains the skills used to create, review, convert, and publish GLD survey reports such as `GEO_2023_report.md`.

The report workflow is organized around one main authoring orchestrator, a separate report-review gate, and a set of specialist section skills. The authoring orchestrator controls the order and evidence standards. The reviewer checks the PR report against those skills before any do-file generation.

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

## Review Gate

Use [`gld-report-review`](./gld-report-review/SKILL.md) after the report is drafted and before the report PR is opened.

The review gate separates authoring from code generation. The recommended path now includes a pre-PR local review so avoidable problems are fixed before publication:

1. Report Agent creates the report from raw data and documents.
2. Report Agent runs `gld-report-review` in pre-PR local review mode.
3. Report Agent fixes blocking review findings in the local report.
4. Report Agent opens a draft PR containing only the report artifact.
5. If GitHub inline comments are needed, Report Reviewer Agent runs `gld-report-review` in PR review mode.
6. Report Agent reads review comments, updates the report, and pushes fixes to the same PR.
7. Only after the report is approved should a do-file agent use [`gld-report-to-do-file`](./gld-report-to-do-file/SKILL.md).

Do not skip the review gate unless the user explicitly accepts the risk.

## Choosing The Workflow

Use a full report only when the survey is the first report for that country-survey series, or when no usable prior report exists.

For later years in the same survey series, do not recreate the whole report from scratch by default. Start from the most recent prior report and create a shortened update report. The update should focus on what changed:

- whether raw variable names changed
- whether questionnaire routing changed
- whether labor-status logic changed
- whether weights, geography, or representativeness changed
- whether relationship, marital status, disability, firm size, metadata, or other constructible GLD variables changed
- whether wage, industry, occupation, education, or migration source variables changed
- whether previous evidence gaps were resolved or new gaps appeared

If the update checks show no meaningful change in a section, state that briefly rather than repeating the full baseline discussion.

## Recommended Prompt: First Survey In A Series

Use this prompt when there is no prior report for the country-survey series, or when the existing report is not usable as a baseline. The goal is to create an evidence-based report first, then open a pull request with only the report artifact:

```markdown
Please use the `gld-full-survey-report` workflow to create a complete GLD survey report for:

- Country/year/survey: [ISO3 YEAR SURVEY]

Goal:
Create an evidence-based, skill-compliant, code-ready GLD survey report. The report should be detailed enough that another agent could create an independent harmonization do-file from the report alone, without inspecting the current harmonized do-file or harmonized output.

Do not create a do-file.

Please:
1. Open and follow `gld-full-survey-report` first. Treat it as the orchestrator for the whole task.
2. Locate materials automatically.
   - Search expected local locations, including `~/Downloads`, `~/Documents/GitHub/gld-ai-agent`, and `~/Downloads/gld-ai-agent`.
   - Identify the raw survey folder ending in `_V##_M`.
   - Identify the harmonized survey folder ending in `_V##_M_V##_A_GLD`.
   - Identify the local `gld-ai-agent` GitHub repo. If multiple candidates exist, report them and use the active Git repo only after confirming it is the right one.
   - Identify raw data, questionnaires, official reports, codebooks, and methodology notes.
3. Create the report in the harmonized survey `Work` folder as `{ISO3}_{YEAR}_report.md`.
4. Do not inspect prior harmonized do-files, harmonized outputs, quality-check outputs, or prior comparison notes unless the task is explicitly a comparison or review task.
5. Before writing each section, open the named specialist skill and treat it as the section contract. Re-open the relevant specialist skill every time you draft, revise, or audit that section. Do not rely on the orchestrator alone.
6. Use `gld-language-style` for all narrative prose, caveats, and comparison notes. Keep the report plain, evidence-bound, and free of em-dashes or over-polished AI transitions.
7. Build the report in the required order:
   - Intake materials
   - Variable availability status
   - Other constructible GLD variables
   - Subnational ID
   - Weights and observations
   - Migration
   - Labor status
   - Employment status and sector
   - Wages
   - Industry and occupation classifications
   - Education
8. Use raw data, questionnaires, official reports, codebooks, and methodology notes as evidence. Do not use harmonized outputs as evidence for raw-variable availability.
9. Use unweighted counts for mapping decisions.
10. Use weighted counts for distributions, coverage, or comparability checks.
11. If evidence is missing, say so clearly. Do not fill gaps with assumptions.
12. Write each section so another agent could code the corresponding GLD variables from the report alone. A section is not complete if it names a raw variable but does not give the exact coding rule needed to create the GLD variable.
13. In the labor-status section, reconstruct employed and unemployed buckets from questionnaire-route variables first. If the raw data include a summary labor or activity-status variable, create a constructed labor-status diagnostic, cross-tab it against the summary variable, and review the off-diagonal mismatch groups before deciding whether the summary variable is only a diagnostic or a justified fallback.
14. Explicitly identify what secondary-activity information is available, including secondary-job trigger, `empstat_2`, `ocusec_2`, secondary hours, secondary industry, secondary occupation, and secondary earnings/unit variables.
15. For industry and occupation, document the raw evidence needed for `industry_orig`, `industrycat_isic`, `industrycat10`, `occup_orig`, `occup_isco`, `occup`, and `occup_skill`. Do not manually map `industrycat5` or `industrycat4`; treat them as downstream GLD derivations unless the relevant skill explicitly says otherwise.
16. For education, document the raw evidence needed for `educat7`. Do not manually map `educat5` or `educat4`; treat them as downstream GLD derivations unless the relevant skill explicitly says otherwise.
17. Before finalizing, compare the raw variable inventory against the GLD constructability checklist. Add a short subsection for any constructible GLD variable not already covered. Every constructible GLD variable must either have a code-ready rule in the report or a clear evidence-based explanation for why it is not coded.
18. Run a final unsupported-claim review and make sure evidence gaps are stated clearly.
19. Do not create a do-file and do not publish harmonized outputs.
20. After the report is complete, use `gld-report-review` in pre-PR local review mode on the completed local report. Fix blocking findings before publishing.
21. After the pre-PR review passes, use `gld-report-pr-workflow` to copy only `{ISO3}_{YEAR}_report.md` into the correct GLD folder structure in the GitHub repo, commit only the intended report artifact, push the branch, and open a draft pull request.
22. After opening the PR, stop and wait for human or report-review comments. Do not proceed to do-file generation until the report is marked code-ready.
```

Short version:

```markdown
Use `gld-full-survey-report` to create a complete GLD survey report for [ISO3 YEAR SURVEY]. Locate the raw and harmonized folders automatically, save the report as `{ISO3}_{YEAR}_report.md` in the harmonized `Work` folder, and use raw data plus documentation as evidence. Do not inspect harmonized outputs or current harmonized do-files unless this is explicitly a comparison or review task. Follow each specialist skill section by section, include `# Other constructible GLD variables` after variable availability, reconstruct labor-status buckets from questionnaire-route variables before using any summary labor variable, cross-tab constructed labor status against any retained summary labor variable, protect downstream variables such as `industrycat5`, `industrycat4`, `educat5`, and `educat4`, then use `gld-report-review` in pre-PR local review mode. Fix blocking findings before using `gld-report-pr-workflow` to publish only the report artifact to GitHub and open a draft PR. Stop after opening the PR and wait for human or report-review comments.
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
4. Use `gld-language-style` for all narrative prose, caveats, and comparison notes. Keep unchanged sections short and evidence-specific.
5. Compare the current year against the prior report and identify whether any of the following changed:
   - raw variable names or labels
   - questionnaire routing
   - labor-status logic, including a cross-tab between constructed questionnaire-route status and any retained summary labor or activity-status variable
   - weights or population coverage
   - subnational geography or representativeness
   - migration variables
   - relationship, marital status, disability, firm size, metadata, or other constructible GLD variables
   - employment-status or sector variables
   - secondary activity variables, including `empstat_2`, `ocusec_2`, secondary hours, and secondary earnings/unit variables
   - wage variables, wage universe, units, or brackets
   - industry or occupation coding/classification
   - education variables or education universe
6. Create the report in the current harmonized survey `Work` folder as `{ISO3}_{YEAR}_report.md`.
7. Keep the report concise. Do not repeat unchanged baseline material at length. For unchanged sections, say briefly that the prior logic still applies and name the evidence checked.
8. Use raw data and documentation as evidence. Do not use harmonized outputs as evidence for raw-variable availability.
9. Use unweighted counts for mapping decisions and weighted counts for distribution, coverage, or comparability checks.
10. Run a final unsupported-claim review and make sure evidence gaps are stated clearly.
11. After the report update is complete, use `gld-report-review` in pre-PR local review mode on the completed local report. Fix blocking findings before publishing.
12. After the pre-PR review passes, use `gld-report-pr-workflow` to copy the report into the correct GLD folder structure in the GitHub repo, commit only the intended report artifact, push the branch, and open a draft pull request.
13. After the draft PR is open, stop and wait for human or report-review comments before any do-file generation.
```

Short version:

```markdown
Use the prior [ISO3 SURVEY] report as the baseline and create a shortened update report for [ISO3 YEAR SURVEY]. Check whether variable names, questionnaire routing, labor-status logic, weights, geography, other constructible GLD variables, wages, classifications, migration, or education changed. Only expand sections where something changed or evidence is unclear. Save the report as `{ISO3}_{YEAR}_report.md`, then use `gld-report-review` in pre-PR local review mode. Fix blocking findings before using `gld-report-pr-workflow` to publish only the report artifact to GitHub and open a draft PR.
```

## Report Section Skills

Each section of the report is owned by a specialist skill.

| Report section | Main question answered | Skill |
|---|---|---|
| Intake materials | What evidence files do we have? | [`gld-intake-materials-checklist`](./gld-intake-materials-checklist/SKILL.md) |
| Variable availability status | Which GLD variable blocks are visible in the raw data? | [`gld-variable-availability-checklist`](./gld-variable-availability-checklist/SKILL.md) |
| Other constructible GLD variables | Which constructible GLD variables outside the main specialist sections should not be missed? | [`gld-variable-availability-checklist`](./gld-variable-availability-checklist/SKILL.md) |
| Subnational ID | What geography is available, and what level is representative? | [`gld-subnational-representativeness-report`](./gld-subnational-representativeness-report/SKILL.md) |
| Weights and observations | Does the weighted sample align with expected population coverage? | [`gld-weights-observations-report`](./gld-weights-observations-report/SKILL.md) |
| Migration | Can migration variables be constructed from the raw data? | [`gld-migration-report`](./gld-migration-report/SKILL.md) |
| Labor status | How do the questionnaire routes define employed and unemployed people? | [`gld-labor-status-report`](./gld-labor-status-report/SKILL.md) |
| Employment status and sector | How do raw job-status and ownership categories map to GLD, including secondary activity when available? | [`gld-employment-status-sector-report`](./gld-employment-status-sector-report/SKILL.md) |
| Wages | What income concept is available, and how should main and secondary earnings be constructed? | [`gld-wage-report`](./gld-wage-report/SKILL.md) |
| Industry and occupation classifications | What classification systems are used or inferable? | [`gld-classification-code-report`](./gld-classification-code-report/SKILL.md) |
| Education | How do raw education categories map to GLD education levels? | [`gld-education-report`](./gld-education-report/SKILL.md) |

## Report Review Skill

| Review phase | Main question answered | Skill |
|---|---|---|
| Report PR review | Is the report code-ready, skill-compliant, and free of unsupported claims before do-file generation? | [`gld-report-review`](./gld-report-review/SKILL.md) |

## Adjacent-Year Reuse Skill

Use this when adapting a completed reference-year harmonization to a neighboring target year without rerunning a full survey report. Include a GLD-variable reuse matrix for every GLD variable harmonized in the reference year, with statuses `green`, `light green`, `yellow`, or `red`. If target-year labor-route variables are missing or not testable, rebuild the labor-status section using the labor report skills. Store the adjacent-year reuse report in the target-year harmonized `Work` folder, then publish the intended reuse artifacts through a draft GitHub pull request when requested.

| Workflow | Main question answered | Skill |
|---|---|---|
| Adjacent-year reuse report | Which reference-year GLD variables and code blocks can be reused, adapted, or must be rebuilt for the target raw year? | [`gld-adjacent-year-reuse-report`](./gld-adjacent-year-reuse-report/SKILL.md) |

## Language And CSD Skills

Use these when drafting user-facing GLD documentation, CSD text, or coding comparison notes.

| Area | Skill | Purpose |
|---|---|---|
| GLD prose | [`gld-language-style`](./gld-language-style/SKILL.md) | Keeps reports, CSDs, review comments, and comparison notes plain, evidence-bound, and free of em-dashes or over-polished AI phrasing. |
| Country Survey Details | [`gld_csd`](./gld_csd/SKILL.md) | Guides CSD intro and topical-note structure, including what belongs in a series-level intro versus a separate note. |
| Coding issue notes | [`gld-coding-issue-notes`](./gld-coding-issue-notes/SKILL.md) | Writes GLD versus GMD, SARMD, old-version, or raw-versus-harmonized comparison notes using issue-first language. |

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

## Harmonization, Review, And Publication Skills

Use these skills after a report is reviewed or when the task is a blind harmonization, code review, quality check, or GitHub sync.

| Area | Skill | Purpose |
|---|---|---|
| Full harmonization | [`gld_full_harmonization`](./gld_full_harmonization/SKILL.md) | Runs the report-to-code, execution, QC, and documentation sequence for a survey. |
| Report to do-file | [`gld-report-to-do-file`](./gld-report-to-do-file/SKILL.md) | Converts an approved report into a harmonization do-file. |
| Do-file template | [`gld_do_file_template`](./gld_do_file_template/SKILL.md) | Preserves the standard GLD do-file structure and marker blocks. |
| Metadata | [`gld_metadata_completion`](./gld_metadata_completion/SKILL.md) | Completes preamble, survey-ID, and classification metadata. |
| Versioning | [`gld_versioning_system`](./gld_versioning_system/SKILL.md) | Guides GLD version increments and folder naming. |
| Version-control notes | [`gld_preamble_version_control`](./gld_preamble_version_control/SKILL.md) | Writes the do-file preamble version-control section. |
| Label protection | [`gld_label_protection`](./gld_label_protection/SKILL.md) | Protects standard GLD value labels and variable labels. |
| Commenting | [`gld_commenting_conventions`](./gld_commenting_conventions/SKILL.md) | Guides useful, evidence-based do-file comments. |
| Comment review | [`gld_comment_review`](./gld_comment_review/SKILL.md) | Reviews and prunes low-value do-file comments. |
| In-list limits | [`stata-inlist-limits`](./stata-inlist-limits/SKILL.md) | Helps avoid Stata `inlist()` expression limits. |
| Recode carry-through | [`gld-recode-gen-carrythrough`](./gld-recode-gen-carrythrough/SKILL.md) | Prevents mistakes from `recode ..., gen(...)` carry-through behavior. |
| Quality checks | [`gld-quality-checks`](./gld-quality-checks/SKILL.md) | Creates and runs standard single-survey GLD quality checks. |
| QC interpretation | [`gld_qc_interpretation`](./gld_qc_interpretation/SKILL.md) | Interprets standard GLD quality-check outputs. |
| Reviewer audit | [`gld_reviewer`](./gld_reviewer/SKILL.md) | Audits harmonized outputs, year-to-year breaks, and suspicious coding. |
| Issue log | [`gld_harmonization_issue_log`](./gld_harmonization_issue_log/SKILL.md) | Records important harmonization caveats outside the do-file. |
| PR readiness | [`gld_pr_readiness_checklist`](./gld_pr_readiness_checklist/SKILL.md) | Checks survey folders before review or a pull request. |
| PR paths | [`gld-pr-ready-paths`](./gld-pr-ready-paths/SKILL.md) | Removes local-machine paths before finalizing a GLD do-file. |
| Branch and PR | [`gld_branch_and_pr_workflow`](./gld_branch_and_pr_workflow/SKILL.md) | Syncs intended GLD changes into GitHub while protecting local work. |
| Programs-only GitHub sync | [`gld-github-programs-only`](./gld-github-programs-only/SKILL.md) | Copies GLD harmonization programs into the repo without extra artifacts. |
| SharePoint upload | [`gld-sharepoint-upload`](./gld-sharepoint-upload/SKILL.md) | Uploads finalized GLD survey folders to the synced SharePoint area. |
| Raw conversion | [`gld-raw-to-stata`](./gld-raw-to-stata/SKILL.md) | Converts non-Stata raw files to Stata when needed. |
| Folder cleanup | [`gld-folder-cleanup`](./gld-folder-cleanup/SKILL.md) | Cleans irrelevant system files while preserving GLD folders. |
| Household head | [`gld_hh_head_recode`](./gld_hh_head_recode/SKILL.md) | Reviews `relationharm` when household head counts are inconsistent. |

## Benchmark And Agent Skills

Use these when evaluating or coordinating agentic GLD workflows rather than harmonizing a standard survey directly.

| Area | Skill | Purpose |
|---|---|---|
| Blind benchmark | [`gld-blind-harmonization-benchmark`](./gld-blind-harmonization-benchmark/SKILL.md) | Recreates reports or do-files without inspecting current harmonized outputs. |
| Classification evaluation | [`gld-classification-skill-eval`](./gld-classification-skill-eval/SKILL.md) | Tests industry and occupation classification skills against completed harmonizations. |
| Decision diary | [`gld-decision-diary`](./gld-decision-diary/SKILL.md) | Records an auditable decision trail for section agents and reviewers. |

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

The intended workflow has five phases. The first phase creates the report. The second phase reviews the local report before PR publication. The third phase publishes the report PR. The fourth phase handles human or GitHub review comments. The fifth phase uses the approved report for do-file generation.

Report phase for a first survey:

1. Read the raw data and documents.
2. Write the report using [`gld-full-survey-report`](./gld-full-survey-report/SKILL.md).
3. Run the final unsupported-claim review.
4. Make evidence gaps visible to the reviewer.
5. Run [`gld-report-review`](./gld-report-review/SKILL.md) in pre-PR local review mode and fix blocking findings.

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

Review phase:

1. Use [`gld-report-review`](./gld-report-review/SKILL.md) in PR review mode if GitHub inline comments are needed.
2. Review the report PR against the GLD report skills.
3. Leave inline GitHub comments on the report file.
4. Have the report author update the same PR.
5. Re-check and approve only when blocking comments are resolved.

Only then can the report become the evidence base for coding. That separate handoff uses [`gld-report-to-do-file`](./gld-report-to-do-file/SKILL.md).

## Report Review

Use [`gld-report-review`](./gld-report-review/SKILL.md) first in pre-PR local review mode after the report is complete and before publishing the PR. Use it again in PR review mode only when GitHub inline comments are needed.

Recommended prompt:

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
- labor-status construction starts from reconstructed questionnaire-route buckets; any retained summary labor or activity-status variable is cross-tabbed against constructed status, with off-diagonal mismatch groups reviewed
- constructible variables are not omitted without explanation
- the `Other constructible GLD variables` section covers relationship, marital status, disability, firm size, annual hours, metadata, and secondary-job details where visible
- unsupported claims are flagged
- narrative prose follows `gld-language-style`, especially caveats and GLD versus GMD/SARMD comparison notes
- secondary activity variables such as `empstat_2`, `ocusec_2`, `industrycat10_2`, `occup_2`, `whours_2`, `wage_no_compen_2`, and `unitwage_2` are either covered or explicitly marked unavailable

Use `Pre-PR changes required` or `Request changes` if the report is not ready to be used by `gld-report-to-do-file`.
```

## Report To Code

Use [`gld-report-to-do-file`](./gld-report-to-do-file/SKILL.md) only after a report has been approved through `gld-report-review`, unless the user explicitly accepts unresolved review risks.

This skill creates a report-to-code plan and then guides do-file updates only for blocks where the report evidence is sufficient. It is designed to prevent coding from weak assumptions or variable names alone.

The report-to-code plan must be variable-level whenever possible. Before coding, it must include a traceability table that links each report decision to the exact do-file variable or HTML-style block and tracks whether it was implemented. The agent should re-open the relevant report section and specialist skill immediately before coding each touched block, then record the coding action and validation result in the plan.

Recommended prompt:

```markdown
Please use `gld-report-to-do-file` to convert the approved report into the GLD do-file for:

- Country/year/survey: [ISO3 YEAR SURVEY]
- Approved report: [path to Work/{ISO3}_{YEAR}_report.md]
- Raw survey folder: [path to ..._V##_M]
- Harmonized survey folder: [path to ..._V##_M_V##_A_GLD]

Do not just read the orchestrator once. For every topic or variable block you touch, re-open and follow the relevant specialist skill at the moment you code that block. Read the report section and the specialist skill together before editing.

Before editing any do-file block, create or update `Work/{ISO3}_{YEAR}_report_to_code_plan.md` with a traceability table that includes:
- report section
- report decision
- GLD variable/block
- do-file variable/block
- evidence status
- coding action
- implementation status
- raw variables used
- questionnaire/document evidence
- specialist skill re-read
- validation result
- unresolved issues

For each block:
1. Read the relevant report section.
2. Re-read the relevant specialist skill.
3. Confirm the traceability table links the report decision to the do-file variable or HTML-style block.
4. Inspect the existing do-file block inside its HTML-style tags.
5. Verify the raw variables cited in the report.
6. Implement only the coding decisions supported by the report and raw/questionnaire evidence.
7. Do not add extra assumptions or mappings that are not in the report.
8. If the report is incomplete or conflicts with the raw data, stop coding that block and record it as `hold`.
9. After coding, update implementation status and validate that the do-file logic matches the report exactly.

The plan must include separate rows for constructible variables from `# Other constructible GLD variables` and for secondary counterparts such as `empstat_2/ocusec_2`, `industrycat10_2/occup_2/whours_2`, and `wage_no_compen_2/unitwage_2` whenever the report identifies secondary activity or secondary earnings sources. If the report does not support coding them, mark those rows as `hold` rather than omitting them.

Apply these guardrails:
- Do not manually map `educat5`, `educat4`, `industrycat5`, or `industrycat4`; these are downstream givens.
- Preserve standard GLD variable labels and value labels.
- Keep all code inside the relevant HTML-style variable blocks unless the template requires otherwise.
- Use raw data and questionnaire/documentation as evidence; do not use harmonized outputs as raw evidence.
- For labor status, do not implement a summary labor or activity-status variable as the primary rule unless the approved report documents reconstructed buckets, cross-tab evidence, off-diagonal mismatch review, and fallback justification.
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
- no em-dashes, filler transitions, or code-diff-style comparison paragraphs remain
