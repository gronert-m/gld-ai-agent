---
name: gld_pr_readiness_checklist
description: Use when the user wants a GLD survey folder made ready for review or a pull request. Checks the essential files and folders in both the raw and harmonized survey packages, including documentation, provenance readmes, harmonized outputs, programs, and quality-check materials.
---

# GLD PR Readiness Checklist

Use this skill at the end of a GLD harmonization workflow when the user says things like:

- `make this PR ready`
- `is this ready for review`
- `check the essential files`
- `before we do the PR, make sure the folder is complete`
- `clean this for PR`

This skill is about package readiness, not just code logic. Treat `PR ready` as
including file hygiene: the package should contain the files a reviewer needs,
not stale runs, scratch logs, system files, or duplicate older outputs.

Use it together with:

- `gld-pr-ready-paths` for final do-file path blocks
- `gld_preamble_version_control` for later-version preamble notes
- `gld-quality-checks` when the checks file or outputs are missing
- `gld_folder_structure` when the folder layout itself is incomplete

## Core rule

A survey is not PR ready just because the do-file runs.

At minimum, the survey package should have:

- the expected GLD folder structure
- the key documentation files
- a provenance readme saying where the data came from
- the harmonized dataset
- the harmonization program
- a quality-checks do-file or quality-check materials in `Work`
- no obvious stale or unnecessary files in the package

## What to check

Check both:

- `COUNTRY_YEAR_SURVEY_V##_M`
- `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD`

## Raw package essentials (`_M`)

These should usually exist:

- `Data/Original/`
- `Doc/Questionnaires/`
- `Doc/Technical/`
- `Programs/`

Do not require a raw `Work/` folder as part of the standard package. A `Work/`
folder is expected on the harmonized side, not on the raw side, unless the user
explicitly wants one for temporary analyst materials.

Minimum content expectations:

- there should be at least one raw dataset file in `Data/Original/` unless the survey arrived only as Stata files already moved to `Data/Stata/`
- there should be at least one questionnaire or survey instrument in `Doc/Questionnaires/`
- there should be at least one technical file in `Doc/Technical/` such as a report, codebook, methodology note, or producer readme
- there should be `Where is this data from - ReadMe.txt` in `Doc/Technical/`

## Harmonized package essentials (`_A_GLD`)

These should usually exist:

- `Data/Harmonized/`
- `Doc/Questionnaires/`
- `Doc/Technical/`
- `Programs/`
- `Work/`

Minimum content expectations:

- there should be a harmonized `.dta` in `Data/Harmonized/`
- there should be the harmonization `.do` file in `Programs/`
- there should be at least one questionnaire in `Doc/Questionnaires/`
- there should be at least one technical file in `Doc/Technical/`
- there should be `Where is this data from - ReadMe.txt` in `Doc/Technical/`

The harmonized `Doc` folder does not need to be huge, but it should not be empty.
At least some of the documents used in harmonization should be duplicated there.

## Quality-check requirement

The survey should usually have quality-check material in `Work/`.

Acceptable evidence includes:

- a survey-specific Q-checks do-file in `Work/`
- standard check outputs in `Work/`
- issue logs or review files in `Work/`

Best case:

- the survey has a copied and customized checks file such as:
  - `SURVEYID_Q_Checks.do`
- and some outputs from that run in `Work/`

If no quality-check material exists, flag that before calling the survey PR ready.

Quality-check cleanup rule:

- keep the survey-specific Q-checks do-file in `Work/`
- keep only the most recent/current standard QC output folder for each survey year
- delete stale prior QC run folders such as older timestamped `COUNTRY_YEAR_*`
  directories unless the user explicitly asks to preserve them
- keep the current `01_summary` outputs and the block-level folders that belong to
  the current run
- do not keep old root-level Q-check logs as delivery artifacts unless the user
  specifically wants logs retained outside `Work`

When multiple QC folders exist, identify the current run by the most recent
successful run or by the run just executed in the current workflow. If uncertain,
pause before deleting older QC outputs.

## Cleanup requirement

Before calling a survey package PR ready, remove unnecessary files that are not
part of the review package.

Usually remove:

- `.DS_Store` and other OS/system files
- ad hoc scratch logs in the country or survey root
- temporary command logs from exploratory tabulations
- old harmonized outputs with previous `_A_GLD` versions after the new version is confirmed
- copied benchmark or comparison datasets, such as GMD `.dta` files, stored inside
  the GLD package
- duplicate or stale QC output folders, keeping only the current run
- abandoned temp files, caches, and other analyst scratch files

Usually keep:

- raw input data in the raw `_M` package
- source questionnaires and technical documentation
- `Where is this data from - ReadMe.txt`
- the final harmonized `.dta`
- the final harmonization `.do`
- the survey-specific Q-checks `.do`
- the most recent/current QC output folder
- issue logs, coding notes, or comparison notes that explain harmonization
  decisions and are useful to reviewers

Do not delete documentation, source data, final outputs, or explicit review notes
just because they are not tracked in GitHub. If a file may contain unique
harmonization evidence, keep it or ask first.

## Programs folder checks

In the harmonized `Programs/` folder, confirm:

- the survey-specific harmonization do-file exists
- the do-file name matches the folder version
- the path block is PR ready
- the save target is canonical GLD, not a local ad hoc path

In the raw `Programs/` folder, confirm when applicable:

- raw conversion or assembly files exist if the workflow needed them
- the file names match the survey version

## Provenance readme check

The file:

- `Where is this data from - ReadMe.txt`

should exist in:

- `_M/Doc/Technical/`
- `_A_GLD/Doc/Technical/`

It should say, at minimum:

- where the data came from
- the access type
- enough survey-year-specific detail that a reviewer can trace the source

Do not accept a missing provenance readme as PR ready.

## Empty-folder rule

If a standard GLD folder is supposed to exist but would otherwise be empty:

- add a small placeholder `README.md`

Example:

```text
This is the Programs folder.
```

Do this only to preserve standard folders during upload or sync.
Do not add placeholder files to folders that already contain real content.

## What not to require

Do not block PR readiness just because:

- every folder is not full of files
- the harmonized `Doc` folder is not a perfect duplicate of the raw `Doc` folder
- `Work/` contains useful analyst notes or issue logs that explain decisions

The test is whether the essential review materials exist, not whether the package is decorative.
However, do block PR readiness when `Work/` or the survey root contains stale QC
runs, scratch logs, copied benchmark datasets, old-version outputs, or other
files that would confuse a reviewer about what is current.

## Output style

When reporting the result, use a short checklist grouped as:

- ready
- missing
- needs cleanup

Examples:

- `Ready: harmonized do-file, harmonized dataset, questionnaires in both Doc folders`
- `Missing: provenance readme in harmonized Doc/Technical`
- `Needs cleanup: stale QC folders remain in Work`
- `Needs cleanup: save path still points to a local or ad hoc location`

## One-line test

If another GLD reviewer opened the survey folder without the conversation history, they should be able to see:

- where the data came from
- what file produces the harmonized output
- where the harmonized output is
- what documentation supports the harmonization
- whether quality checks were prepared or run
- which QC outputs are current, without stale files creating ambiguity
