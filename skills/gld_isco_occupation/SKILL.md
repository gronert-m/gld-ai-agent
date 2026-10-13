---
name: gld_isco_occupation
description: Use when identifying `isco_version` and creating `occup_isco` in GLD harmonization do-files. Helps compare raw survey occupation codes to the shared ISCO helper file, test ambiguous leading-zero, trailing-zero, truncation, and extra-digit hypotheses, triangulate against broad occupation variables, decide whether the survey uses `isco_1968`, `isco_1988`, or `isco_2008`, and determine when `occup_isco` should carry a formatted detailed ISCO code versus when it is unnecessary because the raw occupation variable is only 1 digit.
---

# GLD ISCO Occupation

## When to use
- Review or write `isco_version`.
- Review or write `occup_isco`.
- Compare a survey's raw occupation codes against the shared ISCO helper file.
- Decide whether the detailed raw occupation code can be translated directly into GLD `occup_isco`.

## Bundled resources
- `references/sources.md` — link to the shared ISIC/ISCO universe tool (master `isco_codes.txt`) and the helper-file discovery + existence-check commands.
- `scripts/gld_isco_check.ado` — Stata helper that tests a candidate occupation-code variable against every ISCO version in the GLD helper universe and reports the share of distinct codes that match each version.

## Core reference
Use the shared `isco_codes.txt` helper file as the master lookup. Do not hardcode an absolute path — discover it in your local checkout and confirm it exists:

```bash
ISCO_HELPER=$(find / -name 'isco_codes.txt' 2>/dev/null | head -1)
test -f "$ISCO_HELPER" && echo "found: $ISCO_HELPER" || echo "MISSING — fetch from the ISIC/ISCO universe tool (see references/sources.md)"
```

It contains:
- `Code`
- `Label`
- `Version`

Typical GLD `isco_version` values are:
- `isco_1968`
- `isco_1988`
- `isco_2008`

## Working rule
There are two separate decisions:

1. What is the survey's `isco_version`?
2. How should `occup_isco` be constructed?

Do not treat those as the same question.

Always test the detailed source code before using a broad derived classification. A broad occupation, major-group, or derived category may confirm, flag, or explain the detailed-code decision, but it should not replace the detailed code unless the report documents why the detailed code is unavailable, invalid after all defensible transformations, or contradicted by source documentation.

## Step 1: Inspect the survey occupation variables
Find the occupation variables first. Many surveys have:
- a detailed raw occupation code used for `occup_orig`
- a grouped 2-digit or 3-digit code
- a 1-digit major-group code used for `occup`

Look at:
- the number of digits in the raw occupation variable
- whether labels line up with ISCO group labels
- whether there is already a 1-digit major-group variable
- whether there is a broad occupation, major-group, or derived occupation variable that can triangulate the detailed code

Detailed-code-first rule:
- identify the most detailed raw occupation code available
- test that detailed code before considering a broad major-group variable as the coding source
- use broad variables to triangulate the detailed-code decision, not as the default source for `occup_isco`
- switch to the broad variable only when the detailed code is unavailable, invalid after all defensible transformations, or contradicted by documentation, and document that decision in the report and do-file note

## Step 2: Determine `isco_version`
Compare the detailed survey occupation codes and labels to the helper file.

Practical rule:
- choose the ISCO version whose labels and code structure match the survey categories best
- if the survey categories are obviously lifted from one ISCO version but stored at a grouped level, still set `isco_version` to that ISCO family
- create candidate formatted code variables for plausible transformations and run `gld_isco_check` on each one
- a 100 percent `gld_isco_check` match is strong evidence that the candidate codes exist in that ISCO version, but it does not override contradictory documentation, labels, or broad-variable triangulation

## Step 3: Decide whether `occup_isco` is needed
If the only usable raw occupation variable is already 1 digit:
- there is no extra detail to preserve
- do not separately code `occup_isco`
- in that case, `occup` already contains the full available classification

If the raw occupation variable is more detailed than 1 digit:
- code `occup_isco`

## Step 4: Format `occup_isco`
`occup_isco` should be a string variable.

Common pattern: bring the raw code up to a 4-digit string by appending trailing zeros **according to its true granularity**, after restoring leading zeros. The number of trailing zeros depends on how many digits the raw code already has — never left-pad a shorter code to a deeper level, because that invents detail the code does not have (e.g. left-padding the 2-digit sub-major group `11` to `011` implies minor group `011` under major group `0`, which is wrong).

- a 3-digit minor-group code gets ONE trailing zero
- a 2-digit sub-major-group code gets TWO trailing zeros

Examples:
- 3-digit minor group: `111` -> `1110`, `214` -> `2140`, `833` -> `8330`
- 2-digit sub-major group: `11` -> `1100`, `21` -> `2100`, `31` -> `3100`

In Stata this means: for a 3-digit raw code, `string(raw_occup, "%03.0f") + "0"`; for a 2-digit raw code, `string(raw_occup, "%02.0f") + "00"` (the same 2-digit-plus-`00` form used by the fallback rule below).

Do not compare raw numeric occupation codes to the helper file without restoring leading zeros first.

## Step 4A: Run the ISCO universe check

When Stata is available, run the bundled `gld_isco_check.ado` during analysis.
This is the preferred way to compare candidate occupation-code variables across
all ISCO versions.

Add the skill's script folder to the Stata adopath:

```stata
adopath ++ "/path/to/gld_isco_occupation/scripts"
```

For each plausible candidate variable, run:

```stata
gld_isco_check, occupation(candidate_occup_isco)
gld_isco_check, occupation(candidate_occup_isco) show
```

The command reports the percent of distinct nonmissing candidate codes that match
each ISCO version. With `show`, it lists codes not found in each version.

Use the output as follows:

- If one candidate transformation gives a 100 percent match for one ISCO version
  and source documentation or labels do not contradict it, treat that as strong
  evidence for `isco_version` and the candidate coding level.
- If several versions give 100 percent matches, use documentation, labels, code
  structure, and broad-variable triangulation to choose among them.
- If no candidate gives a 100 percent match, list the unmatched codes from
  `show`, count affected observations in the raw data, and decide whether the
  defensible coding level is detailed, first two digits plus `00`, or missing.
- Do not choose a version from the highest percent alone if the remaining
  unmatched codes are substantively important or contradict documentation.

The check is code-level, not observation-weighted. Always supplement it with
unweighted affected-case counts for unmatched codes.

Human-review rule for unmatched occupation codes:

- Use the denominator of nonmissing detailed source occupation observations in
  the relevant universe before invalid values are recoded to missing.
- If any one invalid or unmatched raw code accounts for more than 1 percent of
  that denominator, flag the code for human review.
- If all invalid or unmatched raw codes together account for more than 1 percent
  of that denominator, flag the occupation coding decision for human review.
- In the report, include a table with raw code, candidate formatted code,
  label or raw description, cases, share of nonmissing source, action, and
  reason.
- In the do-file note, state how many distinct codes and cases were recoded to
  missing after all defensible transformations and fallbacks.

## Ambiguous formatting and triangulation protocol

When raw occupation codes have unexpected length or fail the helper check, do not declare them
invalid until plausible formatting explanations have been tested.

Test the relevant hypotheses:

- raw code as stored
- numeric code padded to 4 digits with leading zeros
- numeric 3-digit code padded to 3 digits plus trailing `0`
- first 4 digits of a longer source code
- first two digits plus `00`
- other documentation-supported transformations from the codebook or questionnaire

For each candidate, inspect:

- distinct codes matched and unmatched against the helper file
- observation count attached to unmatched codes
- whether the implied ISCO major group agrees with any broad occupation variable
- whether labels, questionnaire wording, or coder instructions support or contradict the candidate
- whether the same logic works for secondary-job occupation variables, if present

Do not choose a candidate only because it gives a high helper-file match rate. Prefer the
candidate supported by this hierarchy:

1. explicit source documentation
2. helper-file match results for the full observed code set
3. agreement with broad or major-group occupation variables in the raw data
4. label meaning
5. consistency between main-job and secondary-job variables

If a broad occupation or major-group variable is missing, unknown, or nonresponse for suspect
records, say it cannot triangulate those cases. If it contradicts the detailed code, inspect
labels and source documentation before deciding. Do not silently override one source with the
other. Do not use the broad major-group variable as the source for `occup_isco` only because it
is cleaner, labeled, or easier to map when a detailed occupation code is available and defensible.

If a code is still invalid after the defensible transformation and after two-digit fallback, set
`occup_isco` to missing for those observations and document the raw values and counts.

Do not repair occupation codes by guessing from nearby valid codes, labels alone, or smoother
year-to-year distributions. Triangulation can support a defensible broad-level code, but it
cannot create detailed ISCO precision that the source does not support.

## Matching rule
Use the helper file to test whether the raw occupation coding supports a defensible detailed
`occup_isco` value.

Practical rule:

- always check the full raw occupation classification against the chosen ISCO version before
  deciding how to code `occup_isco`
- if the survey's raw occupation scheme is fully defensible at the 4-digit string level, retain
  that detailed coding
- if the survey's raw occupation scheme is not fully defensible at the 4-digit level overall, do
  not mix exact 4-digit values with fallback values
- instead, code `occup_isco` consistently for all nonmissing eligible cases using the first two
  digits plus `00`
- if the raw occupation variable is only 1 digit, do not separately code `occup_isco`

Examples:

- survey-level exact match: if a survey's grouped 3-digit occupation scheme cleanly maps to
  ISCO-08 throughout, `214` can become `2140`
- survey-level fallback: if the raw scheme has inconsistent detailed groups, then all nonmissing
  cases should be collapsed consistently, for example `214 -> 2100` and `111 -> 1100`

This keeps `occup_isco` within the correct ISCO family without pretending that the survey
supports exact detailed codes when it does not.

Operational rule:

- if fallback is required at the survey level, apply the 2-digit plus `00` fallback to all
  nonmissing raw occupation codes in scope
- after building `occup_isco`, check again that the retained values are consistent with the chosen
  ISCO version
- if some cases are still inconsistent after the fallback, document those cases in the do-file note
  and set `occup_isco` to missing for those observations
- when setting values to missing because the code is not defensible, mention the number of affected
  cases in the comment

## Decision rule
- if the raw occupation variable has more than 1 digit and the whole coding scheme matches grouped
  ISCO categories cleanly, build `occup_isco` as a formatted detailed string
- if the detailed 4-digit match is not defensible for the survey as a whole, use the first two
  digits and append `00` for all nonmissing cases
- if the raw occupation variable only has 1 digit, leave `occup_isco` uncoded because it adds no information beyond `occup`
- do not invent more detailed occupation codes than the survey supports

## Recommended code shape

```stata
*<_isco_version_>
gen strL isco_version = "isco_2008"
label var isco_version "Version of ISCO used"
*</_isco_version_>

*<_occup_isco_>
/*
If the detailed raw occupation code is a grouped ISCO code stored numerically,
restore leading zeros and append trailing zeros to produce the 4-digit string.
Set the format width to the raw code's TRUE digit length, not a fixed %03.0f:
the lines below assume a 3-digit raw detailed code; for a 2-digit raw code use
string(raw_occup, "%02.0f") + "00" (exact) and string(raw_occup, "%02.0f")
already gives the 2-digit group for the fallback. Do not %03.0f-pad a 2-digit
code first, or sub-major group 11 becomes 01 (0100) instead of 1100.
If only a 1-digit occupation variable exists, do not separately code occup_isco.
*/
gen str4 occup_isco = ""
* 3-digit raw detailed code shown; adjust width to the actual raw digit length.
replace occup_isco = string(raw_occup, "%03.0f") + "0" if !missing(raw_occup) & survey_supports_exact_4digit == 1
replace occup_isco = substr(string(raw_occup, "%03.0f"), 1, 2) + "00" if !missing(raw_occup) & survey_supports_exact_4digit != 1
replace occup_isco = "" if unresolved_after_fallback
replace occup_isco = "" if lstatus != 1
label var occup_isco "ISCO code of primary job 7 day recall"
*</_occup_isco_>
```

## Validation checklist
- `isco_version` matches the helper file labels and structure.
- `gld_isco_check` is run on each plausible candidate transformation when Stata is available.
- The version/coding decision records the percent of distinct codes matched for each plausible candidate.
- Any unmatched codes from `gld_isco_check, show` have unweighted affected-case counts.
- Leading zeros are restored before creating `occup_isco`.
- `occup_isco` is stored as a string.
- The code does not pretend to be more detailed than the survey.
- When the survey does not support a defensible detailed coding overall, `occup_isco` falls back
  consistently to the 2-digit group plus `00`.
- The fallback is applied only to nonmissing raw occupation codes.
- Ambiguous code formats are tested before unresolved values are declared invalid.
- Broad occupation or major-group variables are used as triangulation evidence when present, but not treated as automatically authoritative.
- The detailed occupation code is tested before any broad or derived occupation variable is used as a coding source.
- If a broad variable replaces the detailed code, the report documents why the detailed code is unavailable, invalid after defensible transformations, or contradicted by source documentation.
- Invalid or unmatched codes recoded to missing are counted by raw code, and any single code or total unmatched group above 1 percent of nonmissing source observations is flagged for human review.
- Any cases still inconsistent after fallback are documented and left missing.
- If the raw occupation variable is only 1 digit, `occup_isco` is not separately coded.
- `occup_isco` is restricted to the employed universe where appropriate.

## Search tips
Find the helper file quickly:

```bash
rg -n "\"Version\"" "$ISCO_HELPER"   # $ISCO_HELPER discovered above
```

Inspect occupation variables in GLD scripts (`$GLD_ROOT` = your local clone's `GLD` directory, e.g. `find / -type d -name GLD 2>/dev/null`):

```bash
rg -n "occup_orig|occup_isco|isco_version" "$GLD_ROOT" -g '*_ALL.do'
```
