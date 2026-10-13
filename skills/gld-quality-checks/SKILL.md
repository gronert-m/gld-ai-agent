---
name: gld-quality-checks
description: Use when creating, updating, or running a survey-specific GLD quality-checks do-file from the standard single-survey checks template. Copies the template, updates the required path globals, saves the customized checks file in the survey `Work` folder, and runs the checks against the harmonized GLD `.dta`.
---

# GLD Quality Checks

## Overview

Use this skill after a GLD harmonization do-file has produced the survey `.dta` and you want to run the standard single-survey quality checks. This workflow starts from the shared template, customizes only the survey-specific inputs, and stores the resulting checks do-file in the survey `Work` folder.

## Source template

The standard template is:

`/Users/angelosantos/Documents/GitHub/gld/Support/D - Q Checks/Single survey checks/Template_Q_Checks.do`

The helper programs folder used by that template is:

`/Users/angelosantos/Documents/GitHub/gld/Support/D - Q Checks/Single survey checks/Helper_programs_1.5`

## Workflow

### 1. Confirm the survey is ready

Before creating the checks file, confirm that:
- the harmonized GLD `.dta` exists in the survey `Data/Harmonized` folder
- the survey has a `Work` folder
- the checks will be run on the final or current harmonized output, not on a raw or intermediate file

### 2. Copy the template into the survey `Work` folder

Do not edit the master template in place. Copy:

`/Users/angelosantos/Documents/GitHub/gld/Support/D - Q Checks/Single survey checks/Template_Q_Checks.do`

into the survey `Work` folder and rename it to a survey-specific file such as:

`[surveyid]_Q_Checks.do`

Example:
- survey GLD folder: `.../ARM_2024_LFS_V01_M_V01_A_GLD`
- save location: `.../ARM_2024_LFS_V01_M_V01_A_GLD/Work/ARM_2024_LFS_V01_M_V01_A_GLD_Q_Checks.do`

### 3. Update the three user-input globals

In the copied file, edit only the survey-specific input block under:

`*-- Step 2 - User defined arguments (Your input is needed in this step) ----------*`

Update these globals:

- `global helper`
  Set this to:
  `/Users/angelosantos/Documents/GitHub/gld/Support/D - Q Checks/Single survey checks/Helper_programs_1.5`

- `global mydata`
  Point this to the survey harmonized GLD file in `Data/Harmonized`, usually:
  `.../[surveyid]/Data/Harmonized/[surveyid]_ALL.dta`

- `global output`
  Point this to the survey `Work` folder where the checks outputs should be written:
  `.../[surveyid]/Work`

Do not rewrite the helper do-file calls unless the support package version changes.

### 4. Preserve the standard checks sequence

Keep the standard check blocks from the template unless there is a survey-specific reason to disable one and that reason is documented. The normal sequence is:
- preparation
- format and contents checks
- external checks
- missingness checks
- bivariate checks
- wage checks

### 5. Save and run from `Work`

Save the customized checks do-file in the survey `Work` folder and run that copied file, not the master template. This keeps each survey’s checks setup reproducible and localized with its outputs.

## Practical rules

- Treat the master template as read-only.
- Keep the copied checks file next to the output artifacts in `Work`.
- If the GLD `.dta` filename changes, update `global mydata` rather than editing downstream logic.
- If the Q-check helper version changes, update `global helper` and leave a note.
- If a block is skipped, document why in the checks do-file or survey notes.

## Quick verification

Before running the checks, verify these paths exist:

```stata
display "${helper}"
display "${mydata}"
display "${output}"
```

After the run, confirm that outputs were written into the survey `Work` folder and review any flagged problems against the harmonization do-file and notes.
