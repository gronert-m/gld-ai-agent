---
name: gld_harmonization_issue_log
description: Use when doing GLD harmonization and the user wants important caveats documented outside the do-file. Creates or updates an Excel issue log in the survey Work folder to record questionnaire-vs-raw mismatches, coding approximations, constructed identifiers, and other noteworthy harmonization decisions.
---

# GLD Harmonization Issue Log

Use this skill when harmonizing a survey into GLD format and there are noteworthy issues that should be documented in a separate Excel file, not only in do-file notes.

## Core rule

As you harmonize, keep track of material issues and write them to an `.xlsx` file in the survey's `Work` folder.

Default pattern:

- location: `..._V##_M_V##_A_GLD/Work/`
- filename: `[SURVEY]_Harmonization_Notes.xlsx`
- one row per issue
- start from the canonical template workbook stored at `/Users/angelosantos/Documents/Harmonization_Notes_Template.xlsx`
- preserve the template formatting exactly rather than recreating it from memory

## What counts as a documentable issue

Document issues that materially affect interpretation, reproducibility, or coding choices, such as:

- questionnaire vs raw-data mismatches
- variables collapsed or missing in the delivered raw file
- interval-to-point reconstructions
- classification approximations or proxy mappings
- constructed identifiers such as `pid`
- use of source-derived indicators instead of full questionnaire reconstruction
- notable missingness affecting harmonized variables

Do not log trivial implementation details.

## Recommended columns

Use these columns unless the user asks for something else:

- `Category`
- `Issue`
- `Source`
- `Implication for harmonization`
- `Status / coding response`

These columns should come from the template workbook and stay in the same order.

## Workflow

1. Identify issues while reading the questionnaire, raw data, and coding the do-file.
2. Keep the issue list MECE where practical.
3. Copy the canonical template workbook into the survey `Work` folder and rename it for the survey.
4. Fill or update the issue rows without changing the template structure or formatting unless the user asks.
5. Make sure each row explains both the problem and what was done about it.
6. Keep the do-file notes and the Excel log consistent.

## Relationship to do-file notes

The Excel log complements the do-file.

- use the do-file for variable-level notes close to the code
- use the Excel log for a survey-level record of noteworthy caveats and decisions

If an issue is important enough to affect interpretation of a variable, it should usually appear in both places:

- briefly in the do-file note
- more explicitly in the Excel issue log
- and in the CSD when it affects interpretation of the survey series

## Output standard

The Excel file should be easy to scan:

- keep the exact template formatting
- freeze the header row
- use wrapped text
- keep one issue per row
- do not alter header order, sheet name, widths, or styling unless requested

## Validation

- the file lives in the survey `Work` folder
- the issues are material and non-duplicative
- each issue states the coding consequence
- the log matches the actual harmonization choices in the do-file
