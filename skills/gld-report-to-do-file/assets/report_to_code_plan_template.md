<!--
Fillable template for Work/{ISO3}_{YEAR}_report_to_code_plan.md, the mandatory
report-to-code traceability plan. Copy this file, fill the placeholders, and
keep one row per GLD variable or tightly coupled variable set.

The plan must make the handoff explicit:
  Report decision -> do-file variable/block -> implementation status

Do not start editing a variable block until its row has, at minimum, a report
decision, a do-file variable/block, a coding action, and the specialist skill to
re-read. Fill Implementation status and Validation result AFTER coding and
rerunning the relevant checks.

Coding action values:
  - code     : evidence is sufficient to write or revise code
  - preserve : keep an existing approved block unchanged, or keep the variable missing
  - hold     : do not code until the report, questionnaire review, or human decision is updated

Evidence status values: cleared / partial / missing
Implementation status values: not started / implemented / held
-->

Review status: approved through `gld-report-review` / user accepted unresolved review risk / not approved, coding held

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
