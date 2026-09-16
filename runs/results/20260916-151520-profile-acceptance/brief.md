# Brief: 20260916-151520-profile-acceptance

profile-acceptance on IND_1999_EUS: FAILED with exit code 1 on PCACL-9BKHST3.
Started 2026-09-16 15:16 UTC, took 13m 52s.

## Error
First error line from the console:
    Profile generation failed. Reports are under C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M_V06_A_GLD\Work\harmonization-readiness

## Watcher log for this run
The last 40 of 118 lines of watcher.log, the watcher's own record of this run:
```
2026-09-16T11:24:28-04:00 progress is saved locally; upload will be retried.
2026-09-16T11:25:19-04:00 git rev-list: 0
2026-09-16T11:25:20-04:00 git commit: [harmonization-prep 2951c15] Run progress: 20260916-151520-profile-acceptance
2026-09-16T11:25:20-04:00 git commit:  2 files changed, 10 insertions(+), 2 deletions(-)
2026-09-16T11:25:27-04:00 git push: git exceeded 5s; delivery is pending
2026-09-16T11:25:27-04:00 git push exited 124
2026-09-16T11:25:27-04:00 progress is saved locally; upload will be retried.
2026-09-16T11:26:19-04:00 git rev-list: 0
2026-09-16T11:26:20-04:00 git add: warning: in the working copy of 'runs/results/20260916-151520-profile-acceptance/console.log', CRLF will be replaced by LF the next time Git touches it
2026-09-16T11:26:21-04:00 git commit: [harmonization-prep ddb72cf] Run progress: 20260916-151520-profile-acceptance
2026-09-16T11:26:21-04:00 git commit:  3 files changed, 12 insertions(+), 5 deletions(-)
2026-09-16T11:26:21-04:00 git commit: warning: in the working copy of 'runs/results/20260916-151520-profile-acceptance/console.log', CRLF will be replaced by LF the next time Git touches it
2026-09-16T11:26:27-04:00 git push: git exceeded 5s; delivery is pending
2026-09-16T11:26:27-04:00 git push exited 124
2026-09-16T11:26:27-04:00 progress is saved locally; upload will be retried.
2026-09-16T11:27:20-04:00 git rev-list: 0
2026-09-16T11:27:21-04:00 git commit: [harmonization-prep 347b397] Run progress: 20260916-151520-profile-acceptance
2026-09-16T11:27:21-04:00 git commit:  2 files changed, 10 insertions(+), 2 deletions(-)
2026-09-16T11:27:27-04:00 git push: git exceeded 5s; delivery is pending
2026-09-16T11:27:27-04:00 git push exited 124
2026-09-16T11:27:27-04:00 progress is saved locally; upload will be retried.
2026-09-16T11:28:21-04:00 git rev-list: 0
2026-09-16T11:28:21-04:00 git add: warning: in the working copy of 'runs/results/20260916-151520-profile-acceptance/console.log', CRLF will be replaced by LF the next time Git touches it
2026-09-16T11:28:22-04:00 git commit: [harmonization-prep 6018cc6] Run progress: 20260916-151520-profile-acceptance
2026-09-16T11:28:22-04:00 git commit:  3 files changed, 13 insertions(+), 5 deletions(-)
2026-09-16T11:28:22-04:00 git commit: warning: in the working copy of 'runs/results/20260916-151520-profile-acceptance/console.log', CRLF will be replaced by LF the next time Git touches it
2026-09-16T11:28:29-04:00 git push: git exceeded 5s; delivery is pending
2026-09-16T11:28:29-04:00 git push exited 124
2026-09-16T11:28:30-04:00 progress is saved locally; upload will be retried.
2026-09-16T11:29:21-04:00 git rev-list: 0
2026-09-16T11:29:22-04:00 git add: warning: in the working copy of 'runs/results/20260916-151520-profile-acceptance/console.log', CRLF will be replaced by LF the next time Git touches it
2026-09-16T11:29:22-04:00 git commit: [harmonization-prep b8745f1] Run progress: 20260916-151520-profile-acceptance
2026-09-16T11:29:22-04:00 git commit:  3 files changed, 15 insertions(+), 5 deletions(-)
2026-09-16T11:29:22-04:00 git commit: warning: in the working copy of 'runs/results/20260916-151520-profile-acceptance/console.log', CRLF will be replaced by LF the next time Git touches it
2026-09-16T11:29:28-04:00 git push: git exceeded 5s; delivery is pending
2026-09-16T11:29:28-04:00 git push exited 124
2026-09-16T11:29:28-04:00 progress is saved locally; upload will be retried.
2026-09-16T11:30:04-04:00 20260916-151520-profile-acceptance: stage summary
2026-09-16T11:30:04-04:00 20260916-151520-profile-acceptance: stage collecting reports
2026-09-16T11:30:06-04:00   exit 1
```

## Files that rode back
This run wrote:
- artifacts/varprofile/logs/ind_1999_eus_raw_python_engine.log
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
- artifacts/harmonization-readiness/varprofile/run_all.log
- artifacts/Stata/India_occup_correspondences/apply_labels_FROM_DOCS_PROPOSED.do
- artifacts/Stata/India_occup_correspondences/document_label_proposals.json
- artifacts/Stata/India_occup_correspondences/document_label_proposals.md
- artifacts/Stata/India_occup_correspondences/variable_completeness.json
- artifacts/Stata/India_occup_correspondences/variable_completeness.md
