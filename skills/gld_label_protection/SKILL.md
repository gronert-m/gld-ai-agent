---
name: gld_label_protection
description: Use when editing or reviewing GLD harmonization do-files that create standard GLD variables. Protects the standard GLD label definitions and label values from survey-specific rewrites, especially for variables like ocusec, empstat, lstatus, industrycat10, educat7, and similar harmonized outputs.
---

# GLD Label Protection

Use this skill when the task involves editing, reviewing, or debugging GLD harmonized variables in a `.do` file.

## Core Rule

Do not rewrite the standard GLD label definitions for harmonized GLD variables.

If the user asks you to change how a GLD variable is coded:

- change the coding logic
- do not change the standard GLD `label define` values
- do not replace a standard GLD label set with a survey-specific one

This is a strong GLD consistency rule.

## What This Means

For standard harmonized variables such as:

- `ocusec`
- `ocusec_2`
- `empstat`
- `empstat_2`
- `lstatus`
- `nlfreason`
- `industrycat10`
- `industrycat4`
- `educat7`
- `educat5`
- `educat4`
- other standard GLD categorical outputs

keep the GLD label system intact.

You may:

- recode raw survey values into the GLD categories
- set some GLD categories unused in a particular survey
- leave some GLD categories absent from the data if the survey does not support them

You may not:

- collapse the label definition to only the categories used in this survey
- rename GLD categories to survey-specific wording
- replace the standard `label define` with a shortened custom scheme
- “clean up” labels just because some categories are not used

## Correct Pattern

If the survey-specific decision is:

- raw `1` should map to GLD `1`
- raw `3` and `4` should map to GLD `2`

then change the recode logic only.

Good:

```stata
gen byte ocusec = Sector_ownership
recode ocusec (3 4 = 2) (97 98 = .)
replace ocusec = . if lstatus != 1
label var ocusec "Sector of activity primary job 7 day recall"
label define lblocusec 1 "Public Sector, Central Government, Army" 2 "Private, NGO" 3 "State owned" 4 "Public or State-owned, but cannot distinguish", replace
label values ocusec lblocusec
```

The data may only use codes `1` and `2`, but the label definition still stays standard.

Bad:

```stata
label define lblocusec 1 "State-owned/Public sector" 2 "Private/Non-state", replace
```

That is not allowed for a standard GLD output variable.

## Raw Variables

If you want to document or label a raw survey variable for temporary interpretation:

- that is allowed
- but it is usually not necessary

If you create labels for a raw helper variable:

- keep them local to the raw/helper variable
- do not overwrite the GLD label name used by the harmonized output

Good:

```stata
label define lbl_sector_ownership_raw 1 "State ownership" 2 "Private ownership" 3 "NGO" 4 "International organization", replace
label values Sector_ownership lbl_sector_ownership_raw
```

Bad:

```stata
label define lblocusec 1 "State ownership" 2 "Private ownership" 3 "NGO" 4 "International organization", replace
```

## Review Rule

When reviewing a GLD do-file, treat any survey-specific rewrite of a standard harmonized label definition as suspicious.

Ask:

- Is this a standard GLD output variable
- Did the agent change the coding logic, or did it also change the label system

If the answer is that the label system changed, that is usually wrong.

## Exception Standard

Only change a standard GLD label definition if:

- the user explicitly instructs you to change the GLD standard itself, not just the survey coding, and
- there is a very strong cross-survey reason

That is rare.

In normal harmonization work, assume the answer is no.

## Checklist

Before finishing edits to a GLD do-file:

- identify which variables are standard GLD outputs
- check whether any `label define` for those variables was rewritten
- if yes, revert the label definition to the GLD standard
- keep only the coding changes
- if you need survey-specific wording, put it in a note block or the CSD, not in the standard GLD label set

