# GLD Survey Report Skills

This folder contains the skills relevant to creating, reviewing, and publishing a GLD survey report such as `GEO_2023_report.md`.

The skills are grouped by their role in the report workflow. The central idea is that the full-report skill orchestrates the report, section skills write each report section, and supporting skills provide the harmonization-specific checks needed when the section requires deeper evidence.

| Group | Skill | Role in the report workflow |
|---|---|---|
| Orchestrator | `gld-full-survey-report` | Runs the complete report workflow, sets section order, requires evidence by section, and performs the unsupported-claim review. |
| Code generation | `gld-report-to-do-file` | Converts an approved survey report into a traceable GLD do-file plan, then guides code generation, execution, QC, and unresolved-issue routing. |
| Publication | `gld-report-pr-workflow` | Publishes a completed report to the `gld-ai` repository using the GLD folder structure and a country-year branch. |
| Folder placement | `gld_folder_structure` | Defines where the report belongs in the raw and harmonized GLD survey folder structure. |
| Intake section | `gld-intake-materials-checklist` | Creates the top-of-report table on questionnaires, official reports, methodology notes, labels, and prior harmonizations. |
| Intake section | `gld-variable-availability-checklist` | Checks whether key raw variables are available for GLD harmonization. |
| Coverage section | `gld-weights-observations-report` | Documents raw observations, weights, WDI comparison, subgroup coverage, and missingness. |
| Geography section | `gld-subnational-representativeness-report` | Documents subnational representativeness, official-report geography, and administrative-unit consistency. |
| Geography support | `gld_subnational_ids` | Supports decisions on `subnatid1`, `subnatid2`, and `subnatid3` coding. |
| Labor section | `gld-labor-status-report` | Builds the labor-status section, including minimum labor age, employment blocks, and unemployment logic. |
| Labor support | `gld_labor_status` | Supports GLD labor-force-status coding and review for `lstatus`, `potential_lf`, `underemployment`, and `nlfreason`. |
| Labor support | `gld-employment-blocks` | Reconstructs mutually exclusive questionnaire labor-status building blocks. |
| Job section | `gld-employment-status-sector-report` | Documents raw-code mappings for `empstat` and `ocusec`. |
| Classification section | `gld-classification-code-report` | Documents raw industry and occupation code inspection and best ISIC/ISCO mapping choice. |
| Classification support | `gld_isic_industry` | Supports `isic_version` and `industrycat_isic` decisions. |
| Classification support | `gld_isco_occupation` | Supports `isco_version` and `occup_isco` decisions. |
| Education section | `gld-education-report` | Documents education age and raw education-category mapping to `educat7`. |
| Education support | `gld-education-levels` | Supports education-level harmonization into `educat7`, `educat5`, and `educat4`. |
| Execution support | `stata-app-location` | Documents the local Stata launch path used when diagnostics require Stata. |

## Expected Use

For a full report, start with `gld-full-survey-report`. It will call the section skills in order and use the supporting skills only when the evidence requires deeper harmonization logic.

For coding from an approved report, use `gld-report-to-do-file`. It first creates a report-to-code plan, then updates the do-file only for blocks with cleared evidence.

For publishing, use `gld-report-pr-workflow`. The report should be placed under:

```text
{ISO3}/{ISO3}_{YEAR}_{SURVEY}/{ISO3}_{YEAR}_{SURVEY}_V##_M_V##_A_GLD/Work/{ISO3}_{YEAR}_report.md
```

Example:

```text
GEO/GEO_2023_LFS/GEO_2023_LFS_V01_M_V03_A_GLD/Work/GEO_2023_report.md
```
