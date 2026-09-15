# Brief: 20260915-182403-harmonization-prep

harmonization-prep on IND_1999_EUS: TIMED OUT on PCACL-9BKHST3. run exceeded 7200s timeout; stopped before completion.
Started 2026-09-15 18:24 UTC, took 120m 3s.
The request carried billable consent for: labels, interpretation.

## Run stopped before completion
The command started but did not complete. Some steps may have run; review the available reports and log before retrying.
Partial console output is preserved in console.log.

## Watcher log for this run
The last 40 of 993 lines of watcher.log, the watcher's own record of this run:
```
2026-09-15T16:19:14-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-15T16:19:14-04:00 git push exited 1
2026-09-15T16:20:11-04:00 git rev-list: 1
2026-09-15T16:20:16-04:00 git push: To https://github.com/gronert-m/gld-ai-agent.git
2026-09-15T16:20:16-04:00 git push:  ! [rejected]        harmonization-prep -> harmonization-prep (non-fast-forward)
2026-09-15T16:20:16-04:00 git push: error: failed to push some refs to 'https://github.com/gronert-m/gld-ai-agent.git'
2026-09-15T16:20:16-04:00 git push: hint: Updates were rejected because the tip of your current branch is behind
2026-09-15T16:20:16-04:00 git push: hint: its remote counterpart. If you want to integrate the remote changes,
2026-09-15T16:20:16-04:00 git push: hint: use 'git pull' before pushing again.
2026-09-15T16:20:16-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-15T16:20:16-04:00 git push exited 1
2026-09-15T16:21:12-04:00 git rev-list: 1
2026-09-15T16:21:16-04:00 git push: To https://github.com/gronert-m/gld-ai-agent.git
2026-09-15T16:21:16-04:00 git push:  ! [rejected]        harmonization-prep -> harmonization-prep (non-fast-forward)
2026-09-15T16:21:16-04:00 git push: error: failed to push some refs to 'https://github.com/gronert-m/gld-ai-agent.git'
2026-09-15T16:21:16-04:00 git push: hint: Updates were rejected because the tip of your current branch is behind
2026-09-15T16:21:16-04:00 git push: hint: its remote counterpart. If you want to integrate the remote changes,
2026-09-15T16:21:16-04:00 git push: hint: use 'git pull' before pushing again.
2026-09-15T16:21:16-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-15T16:21:16-04:00 git push exited 1
2026-09-15T16:22:13-04:00 git rev-list: 1
2026-09-15T16:22:16-04:00 git push: To https://github.com/gronert-m/gld-ai-agent.git
2026-09-15T16:22:16-04:00 git push:  ! [rejected]        harmonization-prep -> harmonization-prep (non-fast-forward)
2026-09-15T16:22:16-04:00 git push: error: failed to push some refs to 'https://github.com/gronert-m/gld-ai-agent.git'
2026-09-15T16:22:16-04:00 git push: hint: Updates were rejected because the tip of your current branch is behind
2026-09-15T16:22:16-04:00 git push: hint: its remote counterpart. If you want to integrate the remote changes,
2026-09-15T16:22:16-04:00 git push: hint: use 'git pull' before pushing again.
2026-09-15T16:22:16-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-15T16:22:16-04:00 git push exited 1
2026-09-15T16:23:13-04:00 git rev-list: 1
2026-09-15T16:23:17-04:00 git push: To https://github.com/gronert-m/gld-ai-agent.git
2026-09-15T16:23:17-04:00 git push:  ! [rejected]        harmonization-prep -> harmonization-prep (non-fast-forward)
2026-09-15T16:23:17-04:00 git push: error: failed to push some refs to 'https://github.com/gronert-m/gld-ai-agent.git'
2026-09-15T16:23:17-04:00 git push: hint: Updates were rejected because the tip of your current branch is behind
2026-09-15T16:23:17-04:00 git push: hint: its remote counterpart. If you want to integrate the remote changes,
2026-09-15T16:23:17-04:00 git push: hint: use 'git pull' before pushing again.
2026-09-15T16:23:17-04:00 git push: hint: See the 'Note about fast-forwards' in 'git push --help' for details.
2026-09-15T16:23:17-04:00 git push exited 1
2026-09-15T16:24:12-04:00 20260915-182403-harmonization-prep: stage collecting reports
2026-09-15T16:24:13-04:00   timed out: run exceeded 7200s timeout; stopped before completion
```

## Files that rode back
This run wrote:
- artifacts/harmonization-readiness/varprofile/run_all.log
From an earlier run (the numbers above exclude these):
- artifacts/harmonization-readiness/metadata/data_check.md
- artifacts/harmonization-readiness/metadata/data_log.md
- artifacts/harmonization-readiness/metadata/dataset_interpretation.json
- artifacts/harmonization-readiness/metadata/dataset_interpretation.md
- artifacts/harmonization-readiness/metadata/dataset_relationships.json
- artifacts/harmonization-readiness/metadata/dataset_relationships.md
- artifacts/harmonization-readiness/metadata/DatasetAssembly_PROPOSED.do
- artifacts/harmonization-readiness/metadata/DatasetAssembly_VERIFY.do
- artifacts/harmonization-readiness/metadata/merge_investigations.json
- artifacts/harmonization-readiness/metadata/merge_investigations.md
- artifacts/Stata/India_occup_correspondences/apply_labels_FROM_DOCS_PROPOSED.do
- artifacts/Stata/India_occup_correspondences/document_label_proposals.json
- artifacts/Stata/India_occup_correspondences/document_label_proposals.md
- artifacts/Stata/India_occup_correspondences/variable_completeness.json
- artifacts/Stata/India_occup_correspondences/variable_completeness.md
