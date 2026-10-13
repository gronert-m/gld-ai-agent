---
name: gld-raw-to-stata
description: Use when a GLD survey package includes non-Stata raw files such as .sav, .csv, .xlsx, .txt, or fixed-width files and the workflow needs a raw-folder conversion do-file. Ensures raw-format imports happen in `_V##_M/Programs`, converted `.dta` files are saved in `_V##_M/Data/Stata`, and GLD harmonization do-files in `_V##_M_V##_A_GLD/Programs` load only Stata `.dta` inputs.
---

# GLD Raw-To-Stata Preparation

## Core Rule

Keep raw data conversion separate from harmonization.

The raw master folder (`_V##_M`) may import non-Stata files. The GLD harmonization folder (`_V##_M_V##_A_GLD`) should not import `.sav`, `.csv`, `.xlsx`, `.txt`, fixed-width, or other source formats.

## Folder Responsibilities

Use `_V##_M/Programs` for raw-format conversion:

- Read original files from `_V##_M/Data/Original`.
- Import non-Stata formats with commands such as `import spss`, `import delimited`, `import excel`, or fixed-width readers.
- Save the converted Stata file to `_V##_M/Data/Stata`.
- Name the output with the same basename as the raw source file, changing only the extension to `.dta`.
- Use `path_in_stata` for the converted raw Stata folder. Do not call this location `path_output` in raw conversion programs.

Use `_V##_M_V##_A_GLD/Programs` for harmonization only:

- Load the prepared Stata file from `_V##_M/Data/Stata`.
- Do not directly import raw non-Stata source files.
- Keep all GLD variable construction inside the harmonization do-file.

## Step 1: Identify The Case

Before writing code, identify which case applies:

- Single non-Stata data file: convert one raw file to one `.dta`.
- Multiple non-Stata data files to merge: convert each raw file one-to-one, then merge the `.dta` files in the harmonization do-file.
- Multiple non-Stata data files to append: convert each raw file one-to-one, then append the `.dta` files in the harmonization do-file.
- Raw files already in Stata format: no import is needed; make sure the `.dta` files are in `_V##_M/Data/Stata`.
- Mixed formats: convert only the non-Stata files; load already-Stata files from `_V##_M/Data/Stata`.

After identifying the case, follow the closest template below and improvise only where the raw file format requires it.

## Template A: Single Non-Stata File

Create a survey-specific raw conversion do-file in the raw folder:

```stata
clear
set more off
set varabbrev off

local server  "[server root]"
local country "ARM"
local year    "2024"
local survey  "LFS"
local vermast "V01"

local level_1      "`country'_`year'_`survey'"
local level_2_mast "`level_1'_`vermast'_M"

local path_in_stata "`server'/`country'/`level_1'/`level_2_mast'/Data/Stata"
local path_in_other "`server'/`country'/`level_1'/`level_2_mast'/Data/Original"

import spss using "`path_in_other'/raw_file.sav", clear
save "`path_in_stata'/raw_file.dta", replace
```

Adjust the import command to the raw file type. The output `.dta` should be the only file the harmonization do-file needs from the raw data conversion step.

In the GLD harmonization do-file, load the Stata file produced by the raw conversion step:

```stata
use "`path_in_stata'/raw_file.dta", clear
```

## Template B: Multiple Files To Merge

In `_V##_M/Programs`, convert every non-Stata source one-to-one:

```stata
import spss using "`path_in_other'/lfs_2023_1.sav", clear
save "`path_in_stata'/lfs_2023_1.dta", replace

import spss using "`path_in_other'/lfs_2023_2.sav", clear
save "`path_in_stata'/lfs_2023_2.dta", replace
```

In `_V##_M_V##_A_GLD/Programs`, merge the prepared `.dta` files:

```stata
use "`path_in_stata'/lfs_2023_1.dta", clear
merge 1:1 id using "`path_in_stata'/lfs_2023_2.dta"
```

Adjust the merge key and merge type to the actual file structure. Merge logic belongs in harmonization because it is part of assembling the analytic file from prepared Stata inputs.

## Template C: Multiple Files To Append

In `_V##_M/Programs`, convert every source file one-to-one:

```stata
import delimited using "`path_in_other'/quarter_1.csv", clear
save "`path_in_stata'/quarter_1.dta", replace

import delimited using "`path_in_other'/quarter_2.csv", clear
save "`path_in_stata'/quarter_2.dta", replace
```

In `_V##_M_V##_A_GLD/Programs`, append the prepared `.dta` files:

```stata
use "`path_in_stata'/quarter_1.dta", clear
append using "`path_in_stata'/quarter_2.dta"
```

## Template D: Already-Stata Raw Files

If the raw source already arrives as `.dta`, no non-Stata conversion is needed. Ensure the file is stored in `_V##_M/Data/Stata`, then load it in harmonization:

```stata
use "`path_in_stata'/raw_file.dta", clear
```

If a raw `.dta` is only in `Data/Original`, place or copy the Stata input into `Data/Stata` according to project folder practice before harmonization.

## Harmonization Restrictions

Do not use these commands in the harmonization do-file:

```stata
import spss ...
import delimited ...
import excel ...
```

If one appears in `_V##_M_V##_A_GLD/Programs`, move it to a raw-folder program and replace it with `use`.

## Consistency Checks

Before finalizing:

- Confirm `_V##_M/Programs` contains the raw conversion do-file.
- Confirm `_V##_M/Data/Stata` contains the converted `.dta`.
- Confirm the GLD harmonization do-file loads that exact `.dta`.
- Confirm the harmonization do-file has no direct non-Stata imports.
- Confirm raw conversion and harmonization use matching converted `.dta` filenames.
- Confirm `path_output` is not used in the raw conversion do-file for `_V##_M/Data/Stata`.
- Confirm `path_output` is reserved for the GLD harmonization output folder in the harmonization do-file.

## Naming

Use the same basename as the raw source file:

```stata
import spss using "`path_in_other'/LFS_2024_for web (residents).sav", clear
save "`path_in_stata'/LFS_2024_for web (residents).dta", replace
```

The harmonization do-file should then load the matching Stata file:

```stata
use "`path_in_stata'/LFS_2024_for web (residents).dta", clear
```

Do not rename the converted file to the survey folder name unless the raw source file already uses that basename. The goal is traceability from `xxx.sav` to `xxx.dta`.
