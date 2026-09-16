# Brief: 20260916-161817-full-prep-fresh

full-prep-fresh on IND_1999_EUS: FAILED with exit code 1 on PCACL-9BKHST3.
Started 2026-09-16 16:19 UTC, took 105m 29s.
The request carried billable consent for: labels, interpretation.

## Headline numbers
The numbers come only from files this run wrote.
- 243 unresolved label(s) across 15 dataset file(s).
- Interpretation: 12 proposal(s), 0 confirmed by measurement, 0 rejected.
- 75 dataset relationship issue(s).
- Merge investigations: 12 pair(s), 7 dead-ended, 5 open.

## Error
First error line from the console:
    Preparation finished with 1 failed step(s): assembly verification. 3 step(s) need review; 0 skipped. Reports are under C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M_V06_A_GLD\Work\harmonization-readiness

## Watcher log for this run
The last 40 of 989 lines of watcher.log, the watcher's own record of this run:
```
2026-09-16T14:01:04-04:00 git push: error: failed to push some refs to 'https://github.com/gronert-m/gld-ai-agent.git'
2026-09-16T14:01:04-04:00 git push: hint: Updates were rejected because the remote contains work that you do not
2026-09-16T14:01:04-04:00 git push: hint: have locally. This is usually caused by another repository pushing to
2026-09-16T14:01:04-04:00 git push: hint: the same ref. If you want to integrate the remote changes, use
2026-09-16T14:01:04-04:00 git push: hint: 'git pull' before pushing again.
2026-09-16T14:01:04-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-16T14:01:04-04:00 git push exited 1
2026-09-16T14:02:02-04:00 git rev-list: 1
2026-09-16T14:02:05-04:00 git push: To https://github.com/gronert-m/gld-ai-agent.git
2026-09-16T14:02:05-04:00 git push:  ! [rejected]        harmonization-prep -> harmonization-prep (fetch first)
2026-09-16T14:02:05-04:00 git push: error: failed to push some refs to 'https://github.com/gronert-m/gld-ai-agent.git'
2026-09-16T14:02:05-04:00 git push: hint: Updates were rejected because the remote contains work that you do not
2026-09-16T14:02:05-04:00 git push: hint: have locally. This is usually caused by another repository pushing to
2026-09-16T14:02:05-04:00 git push: hint: the same ref. If you want to integrate the remote changes, use
2026-09-16T14:02:05-04:00 git push: hint: 'git pull' before pushing again.
2026-09-16T14:02:05-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-16T14:02:05-04:00 git push exited 1
2026-09-16T14:03:02-04:00 git rev-list: 1
2026-09-16T14:03:07-04:00 git push: To https://github.com/gronert-m/gld-ai-agent.git
2026-09-16T14:03:07-04:00 git push:  ! [rejected]        harmonization-prep -> harmonization-prep (fetch first)
2026-09-16T14:03:07-04:00 git push: error: failed to push some refs to 'https://github.com/gronert-m/gld-ai-agent.git'
2026-09-16T14:03:07-04:00 git push: hint: Updates were rejected because the remote contains work that you do not
2026-09-16T14:03:07-04:00 git push: hint: have locally. This is usually caused by another repository pushing to
2026-09-16T14:03:07-04:00 git push: hint: the same ref. If you want to integrate the remote changes, use
2026-09-16T14:03:07-04:00 git push: hint: 'git pull' before pushing again.
2026-09-16T14:03:07-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-16T14:03:07-04:00 git push exited 1
2026-09-16T14:04:03-04:00 git rev-list: 1
2026-09-16T14:04:07-04:00 git push: To https://github.com/gronert-m/gld-ai-agent.git
2026-09-16T14:04:07-04:00 git push:  ! [rejected]        harmonization-prep -> harmonization-prep (fetch first)
2026-09-16T14:04:07-04:00 git push: error: failed to push some refs to 'https://github.com/gronert-m/gld-ai-agent.git'
2026-09-16T14:04:07-04:00 git push: hint: Updates were rejected because the remote contains work that you do not
2026-09-16T14:04:07-04:00 git push: hint: have locally. This is usually caused by another repository pushing to
2026-09-16T14:04:07-04:00 git push: hint: the same ref. If you want to integrate the remote changes, use
2026-09-16T14:04:07-04:00 git push: hint: 'git pull' before pushing again.
2026-09-16T14:04:07-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-16T14:04:07-04:00 git push exited 1
2026-09-16T14:04:37-04:00 20260916-161817-full-prep-fresh: stage summary
2026-09-16T14:04:39-04:00 20260916-161817-full-prep-fresh: stage collecting reports
2026-09-16T14:04:40-04:00   exit 1
```

## Files that rode back
This run wrote:
- artifacts/harmonization-readiness/metadata/data_log.md
- artifacts/harmonization-readiness/metadata/dataset_interpretation.json
- artifacts/harmonization-readiness/metadata/dataset_interpretation.md
- artifacts/harmonization-readiness/metadata/dataset_relationships.json
- artifacts/harmonization-readiness/metadata/dataset_relationships.md
- artifacts/harmonization-readiness/metadata/DatasetAssembly_PROPOSED.do
- artifacts/harmonization-readiness/metadata/DatasetAssembly_VERIFY.do
- artifacts/harmonization-readiness/metadata/merge_investigations.json
- artifacts/harmonization-readiness/metadata/merge_investigations.md
- artifacts/Stata/Block3-sch10--Household-Characteristics-records/document_label_proposals.json
- artifacts/Stata/Block3-sch10--Household-Characteristics-records/document_label_proposals.md
- artifacts/Stata/Block3-sch10--Household-Characteristics-records/variable_completeness.json
- artifacts/Stata/Block3-sch10--Household-Characteristics-records/variable_completeness.md
- artifacts/Stata/Block31-sch10-Indebtedness-rural-labour-households-Records/document_label_proposals.json
- artifacts/Stata/Block31-sch10-Indebtedness-rural-labour-households-Records/document_label_proposals.md
- artifacts/Stata/Block31-sch10-Indebtedness-rural-labour-households-Records/variable_completeness.json
- artifacts/Stata/Block31-sch10-Indebtedness-rural-labour-households-Records/variable_completeness.md
- artifacts/Stata/Block4-sch10-and-10dot1-Records-combined/document_label_proposals.json
- artifacts/Stata/Block4-sch10-and-10dot1-Records-combined/document_label_proposals.md
- artifacts/Stata/Block4-sch10-and-10dot1-Records-combined/variable_completeness.json
- artifacts/Stata/Block4-sch10-and-10dot1-Records-combined/variable_completeness.md
- artifacts/Stata/Block4-sch10-persons-demographic-migration-records/document_label_proposals.json
- artifacts/Stata/Block4-sch10-persons-demographic-migration-records/document_label_proposals.md
- artifacts/Stata/Block4-sch10-persons-demographic-migration-records/variable_completeness.json
- artifacts/Stata/Block4-sch10-persons-demographic-migration-records/variable_completeness.md
- artifacts/Stata/Block51-sch10-and-10dot1-Records-combined/document_label_proposals.json
- artifacts/Stata/Block51-sch10-and-10dot1-Records-combined/document_label_proposals.md
- artifacts/Stata/Block51-sch10-and-10dot1-Records-combined/variable_completeness.json
- artifacts/Stata/Block51-sch10-and-10dot1-Records-combined/variable_completeness.md
- artifacts/Stata/Block51-sch10-Persons-usual-principal-activity-Records/document_label_proposals.json
- artifacts/Stata/Block51-sch10-Persons-usual-principal-activity-Records/document_label_proposals.md
- artifacts/Stata/Block51-sch10-Persons-usual-principal-activity-Records/variable_completeness.json
- artifacts/Stata/Block51-sch10-Persons-usual-principal-activity-Records/variable_completeness.md
- artifacts/Stata/Block52-sch10-and-10dot1-Records-combined/document_label_proposals.json
- artifacts/Stata/Block52-sch10-and-10dot1-Records-combined/document_label_proposals.md
- artifacts/Stata/Block52-sch10-and-10dot1-Records-combined/variable_completeness.json
- artifacts/Stata/Block52-sch10-and-10dot1-Records-combined/variable_completeness.md
- artifacts/Stata/Block52-sch10-Persons-subsidiary-activity-Records/document_label_proposals.json
- artifacts/Stata/Block52-sch10-Persons-subsidiary-activity-Records/document_label_proposals.md
- artifacts/Stata/Block52-sch10-Persons-subsidiary-activity-Records/variable_completeness.json
- and 32 more.
From an earlier run (the numbers above exclude these):
- artifacts/harmonization-readiness/metadata/data_check.md
- artifacts/harmonization-readiness/varprofile/run_all.log
