<!--
Template for the draft PR description. Copy this, replace {ISO3} and {YEAR},
keep it short and review-oriented. Pass the filled file to
scripts/publish_report_pr.sh via the --body-file FILL placeholder.
The text below is generic; the only fills are {ISO3} and {YEAR}.
-->

## Summary
- Adds the {ISO3} {YEAR} GLD survey report under the harmonized Work folder.
- Preserves the GLD folder structure for the survey package.

## Notes
- This is a report artifact only; it does not change harmonization code or data.
- Pre-PR `gld-report-review` was completed before publication.
- Next step: human review or `gld-report-review` in PR mode if inline GitHub comments are needed before using the report for do-file generation.

## Validation
- Confirmed report file exists at the expected GLD Work-folder path.
- Confirmed pre-PR report review passed or unresolved risk was explicitly accepted.
- Confirmed only intended report files are included in the commit.
