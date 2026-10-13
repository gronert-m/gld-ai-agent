---
name: gld_qc_interpretation
description: Use when reviewing the outputs of the standard GLD single-survey quality checks, especially to find the most important summary files, separate acceptable data gaps from true harmonization problems, and decide which flags should trigger edits to the GLD do-file.
---

# GLD QC Interpretation

## When to use
- Review the outputs after running the GLD single-survey quality checks.
- Summarize the QC findings for a survey.
- Decide which QC flags need fixes in the harmonization do-file and which are acceptable gaps.

## Where the outputs are
The survey-specific QC do-file writes outputs into the survey `Work` folder, usually in a
timestamped subfolder such as:

`.../[survey]_V##_M_V##_A_GLD/Work/[country]_[year]_[date_time]/`

The most useful outputs are under:

- `01_summary/B1_format_results.xlsx`
- `01_summary/B2_external_results.xlsx`
- `01_summary/B3_missing_vars.xlsx`

There are also block-level outputs such as:

- `Block1_Format/[survey]_Q_Format_Checks.dta`
- `Block2_External/...`
- `Block3_Missing/...`
- `Block4_Bivariate/...`

## Most important file
Start with:

`01_summary/B1_format_results.xlsx`

This is the fastest way to review whether the harmonized file has:

- variables outside valid ranges
- invalid code formats
- unexpected string/code values
- variables missing from the final `.dta`

Use the block-level `Block1_Format` output only when you need to inspect the exact offending
rows or codes.

## How to classify flags
Do not treat every flag as an error. Separate them into three groups.

### 1. True harmonization problems
These usually warrant changes in the do-file.

Examples:

- values outside the valid GLD range
- invalid ISCO or ISIC codes
- impossible labels or malformed string formats
- inconsistent labour status logic caused by coding, not by survey skips

### 2. Acceptable gaps
These are often fine as long as they are documented.

Examples:

- `Variable not in data`
- survey variables not available in the raw files even though they exist in the full GLD schema
- variables intentionally left missing because the raw data do not support a defensible mapping

These are not format bugs by themselves.

### 3. Acceptable skip-pattern flags
These may be okay if they reflect the questionnaire routing.

Examples:

- `nlfreason` not filled for every `Non-LF` person
- some potential labour-force respondents lacking a reason because the questionnaire only asked
  why not looking or only why not available

Practical rule:

- `nlfreason` partial coverage is often acceptable
- review the questionnaire skip pattern first
- if the survey only asks one branch, keep the documented limitation and do not force a fake reason

## Recommended review order
1. Open `B1_format_results.xlsx`.
2. Ignore pure `Variable not in data` flags unless they reveal an unintended dropped variable.
3. Inspect range failures, malformed codes, and invalid classification codes.
4. Use questionnaire logic to judge labour-related flags such as `nlfreason`.
5. Cross-check any real issue against the harmonization do-file and issue log.
6. Keep the do-file notes and survey issue log aligned.

## Practical examples
- `Variable not in data`: usually acceptable, document if important.
- `nlfreason` odd/incomplete: often acceptable if the questionnaire only asks one reason branch.
- `occup_isco` code not in universe: usually a real coding issue or a required aggregation.
- education levels outside GLD range: real harmonization issue.
- `whours` above the QC helper threshold: review the questionnaire before changing it; some surveys
  truly allow values above 84.

## Output expectation
When interpreting QC results, provide:

- the total number of flags
- how many are acceptable gaps
- how many are real coding issues
- the specific variables that likely need edits
- any survey-specific exceptions that should stay documented rather than “fixed”
