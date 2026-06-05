---
name: "gld_isco_occupation"
description: "Use when identifying `isco_version` and creating `occup_isco` in GLD harmonization do-files. Helps compare raw survey occupation codes to the shared ISCO helper file, decide whether the survey uses `isco_1968`, `isco_1988`, or `isco_2008`, and determine when `occup_isco` should carry a formatted detailed ISCO code versus when it is unnecessary because the raw occupation variable is only 1 digit."
---

# GLD ISCO Occupation

## When to use
- Review or write `isco_version`.
- Review or write `occup_isco`.
- Compare a survey's raw occupation codes against the shared ISCO helper file.
- Decide whether the detailed raw occupation code can be translated directly into GLD `occup_isco`.

## Core reference
Use this file as the master lookup:

- `/Users/angelosantos/Documents/GitHub/gld/Support/D - Q Checks/Single survey checks/Helper_programs_1.5/isco_codes.txt`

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

## Step 1: Inspect the survey occupation variables
Find the occupation variables first. Many surveys have:
- a detailed raw occupation code used for `occup_orig`
- a grouped 2-digit or 3-digit code
- a 1-digit major-group code used for `occup`

Look at:
- the number of digits in the raw occupation variable
- whether labels line up with ISCO group labels
- whether there is already a 1-digit major-group variable

## Step 2: Determine `isco_version`
Compare the detailed survey occupation codes and labels to the helper file.

Practical rule:
- choose the ISCO version whose labels and code structure match the survey categories best
- if the survey categories are obviously lifted from one ISCO version but stored at a grouped level, still set `isco_version` to that ISCO family

## Step 3: Decide whether `occup_isco` is needed
If the only usable raw occupation variable is already 1 digit:
- there is no extra detail to preserve
- do not separately code `occup_isco`
- in that case, `occup` already contains the full available classification

If the raw occupation variable is more detailed than 1 digit:
- code `occup_isco`

## Step 4: Format `occup_isco`
`occup_isco` should be a string variable.

Common pattern:
- if the raw occupation variable is a grouped 3-digit ISCO code stored numerically, convert it to a 4-digit string by zero-padding and appending a trailing `0`

Examples:
- `11` -> `0110`
- `21` -> `0210`
- `31` -> `0310`
- `111` -> `1110`
- `214` -> `2140`
- `833` -> `8330`

This usually means:
1. convert the numeric code to a 3-digit zero-padded string
2. append `0`

Do not compare raw numeric occupation codes to the helper file without restoring leading zeros first.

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
restore leading zeros and append a trailing 0 to produce the 4-digit string.
If only a 1-digit occupation variable exists, do not separately code occup_isco.
*/
gen str4 occup_isco = ""
replace occup_isco = string(raw_occup, "%03.0f") + "0" if !missing(raw_occup) & survey_supports_exact_4digit == 1
replace occup_isco = substr(string(raw_occup, "%03.0f"), 1, 2) + "00" if !missing(raw_occup) & survey_supports_exact_4digit != 1
replace occup_isco = "" if unresolved_after_fallback
replace occup_isco = "" if lstatus != 1
label var occup_isco "ISCO code of primary job 7 day recall"
*</_occup_isco_>
```

## Validation checklist
- `isco_version` matches the helper file labels and structure.
- Leading zeros are restored before creating `occup_isco`.
- `occup_isco` is stored as a string.
- The code does not pretend to be more detailed than the survey.
- When the survey does not support a defensible detailed coding overall, `occup_isco` falls back
  consistently to the 2-digit group plus `00`.
- The fallback is applied only to nonmissing raw occupation codes.
- Any cases still inconsistent after fallback are documented and left missing.
- If the raw occupation variable is only 1 digit, `occup_isco` is not separately coded.
- `occup_isco` is restricted to the employed universe where appropriate.

## Search tips
Find the helper file quickly:

```bash
rg -n "\"Version\"" "/Users/angelosantos/Documents/GitHub/gld/Support/D - Q Checks/Single survey checks/Helper_programs_1.5/isco_codes.txt"
```

Inspect occupation variables in GLD scripts:

```bash
rg -n "occup_orig|occup_isco|isco_version" /Users/angelosantos/Documents/GitHub/gld/GLD -g '*_ALL.do'
```
