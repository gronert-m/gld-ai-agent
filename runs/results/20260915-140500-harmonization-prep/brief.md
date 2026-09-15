# Brief: 20260915-140500-harmonization-prep

harmonization-prep on IND_1999_EUS: FAILED with exit code 1 on PCACL-9BKHST3.
Started 2026-09-15 14:35 UTC, took 108m 6s.
The request carried billable consent for: labels, interpretation.

## Headline numbers
The numbers come only from files this run wrote.
- 3 unresolved label(s) across 1 dataset file(s).
- Interpretation: 12 proposal(s), 0 confirmed by measurement, 0 rejected.
- 73 dataset relationship issue(s).
- Merge investigations: 12 pair(s), 7 dead-ended, 5 open.

## Error
First error line from the console:
    Preparation finished with 2 failed step(s): variable and categories profile, variable completeness. 2 step(s) need review; 2 skipped. Reports are under C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M_V06_A_GLD\Work\harmonization-readiness

## Watcher log for this run
All 11 line(s) of watcher.log, the watcher's own record of this run:
```
2026-09-15T10:35:04-04:00 === tick start ===
2026-09-15T10:35:15-04:00 git pull: Updating 0f696b3..5274752
2026-09-15T10:35:15-04:00 git pull: Fast-forward
2026-09-15T10:35:15-04:00 git pull:  runs/requests/20260915-140500-harmonization-prep.json | 18 ++++++++++++++++++
2026-09-15T10:35:15-04:00 git pull:  1 file changed, 18 insertions(+)
2026-09-15T10:35:15-04:00 git pull:  create mode 100644 runs/requests/20260915-140500-harmonization-prep.json
2026-09-15T10:35:15-04:00 git pull: From https://github.com/gronert-m/gld-ai-agent
2026-09-15T10:35:15-04:00 git pull:    0f696b3..5274752  harmonization-prep      -> origin/harmonization-prep
2026-09-15T10:35:15-04:00 git pull:    976ce47..5274752  harmonization-readiness -> origin/harmonization-readiness
2026-09-15T10:35:16-04:00 running 20260915-140500-harmonization-prep ...
2026-09-15T12:23:23-04:00   exit 1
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
- artifacts/harmonization-readiness/varprofile/run_all.log
- artifacts/Stata/India_occup_correspondences/apply_labels_FROM_DOCS_PROPOSED.do
- artifacts/Stata/India_occup_correspondences/document_label_proposals.json
- artifacts/Stata/India_occup_correspondences/document_label_proposals.md
- artifacts/Stata/India_occup_correspondences/variable_completeness.json
- artifacts/Stata/India_occup_correspondences/variable_completeness.md
From an earlier run (the numbers above exclude these):
- artifacts/harmonization-readiness/metadata/data_check.md
