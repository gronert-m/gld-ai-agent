---
name: gld-pr-ready-paths
description: Use before finalizing a GLD harmonization do-file or opening a pull request, especially after local Mac/Downloads development. Replaces local development path locals with the WBG synced server root and verifies the canonical GLD `server/country/level_1/level_2_*` path pattern in harmonization and raw conversion do-files.
---

# GLD PR-Ready Paths

## Core Rule

Local paths are acceptable while developing and testing, but final do-files submitted for review or a pull request must use the WBG synced server root and canonical GLD path locals.

Use this skill at the end of harmonization, before packaging files, running final checks for review, or opening a PR.

If the user wants the whole survey package checked for review readiness rather than only the path block, also use `gld_pr_readiness_checklist`.

## Required Final Server Root

For final PR-ready do-files, use the WBG synced Windows root. Some GLD machines
sync the Current Contributors folder under `OneDrive - WBG`, while others use
`WBG`. Use a simple username-based conditional when needed.

Preferred conditional pattern:

```stata
if "`c(username)'" == "wb510859" {
	local server "C:/Users/`c(username)'/OneDrive - WBG/GLD - Current Contributors/510859_AS"
}
else {
	local server "C:/Users/`c(username)'/WBG/GLD - Current Contributors/510859_AS"
}
local country "ARM"
```

Do not leave Mac-local paths such as:

```stata
local server "/Users/..."
local server "/Users/angelosantos/Downloads/..."
```

## Canonical Harmonization Path Block

In `_V##_M_V##_A_GLD/Programs`, use the canonical GLD folder structure:

```stata
if "`c(username)'" == "wb510859" {
	local server "C:/Users/`c(username)'/OneDrive - WBG/GLD - Current Contributors/510859_AS"
}
else {
	local server "C:/Users/`c(username)'/WBG/GLD - Current Contributors/510859_AS"
}
local country "ARM"
local year    "2024"
local survey  "LFS"
local vermast "V01"
local veralt  "V01"

local level_1      "`country'_`year'_`survey'"
local level_2_mast "`level_1'_`vermast'_M"
local level_2_harm "`level_1'_`vermast'_M_`veralt'_A_GLD"

local path_in_stata "`server'/`country'/`level_1'/`level_2_mast'/Data/Stata"
local path_in_other "`server'/`country'/`level_1'/`level_2_mast'/Data/Original"
local path_output   "`server'/`country'/`level_1'/`level_2_harm'/Data/Harmonized"
```

The important convention is that `server` is the parent WBG synced folder and `country` is appended in the path locals.

## Filename Local Hygiene

Keep the PR-ready path block focused on reusable folder paths and survey-version
chunks. Do not add one-off locals for filenames when the filename is used only
once.

Preferred pattern for a single Stata input file:

```stata
use "`path_in_stata'/Data de la Encuesta de Hogares junio 2023.dta", clear
```

Preferred pattern for a single helper file in `Work`:

```stata
import delimited using "`path_work'/hnd_ephpm_2023_region_map.csv", clear varnames(1) stringcols(_all)
```

Preferred pattern for the harmonized output:

```stata
save "`path_output'/`level_2_harm'_ALL.dta", replace
```

Only create filename locals when they remove real repetition, control a loop, or
make a multi-file import/export pattern clearer. Avoid locals such as
`raw_file`, `region_map_file`, or `out_file` for single-use filenames in final
PR-ready do-files.

## Canonical Raw Conversion Path Block

In `_V##_M/Programs`, use the same server root and country nesting:

```stata
if "`c(username)'" == "wb510859" {
	local server "C:/Users/`c(username)'/OneDrive - WBG/GLD - Current Contributors/510859_AS"
}
else {
	local server "C:/Users/`c(username)'/WBG/GLD - Current Contributors/510859_AS"
}
local country "ARM"
local year    "2024"
local survey  "LFS"
local vermast "V01"

local level_1      "`country'_`year'_`survey'"
local level_2_mast "`level_1'_`vermast'_M"

local path_in_other "`server'/`country'/`level_1'/`level_2_mast'/Data/Original"
local path_output   "`server'/`country'/`level_1'/`level_2_mast'/Data/Stata"
```

## What To Check

Before saying a do-file is PR-ready:

- `local server` uses the WBG synced path above, or the approved conditional
  block that selects between `OneDrive - WBG` and `WBG`.
- `local country` is defined once immediately after the `server` block.
- `path_in_stata`, `path_in_other`, and `path_output` include `` `server'/`country'/... ``.
- The do-file does not rely on a local Downloads path.
- Single-use filenames are written directly in `use`, `import`, or `save`
  commands; output filenames should normally be built from `` `level_2_harm'``
  or `` `level_2_mast'`` rather than stored in a separate local.
- The raw conversion do-file and harmonization do-file use compatible `country`, `year`, `survey`, and `vermast` locals.
- The harmonization do-file saves to `_V##_M_V##_A_GLD/Data/Harmonized`.
- The raw conversion do-file saves to `_V##_M/Data/Stata`.

## Upload Packaging Note

When preparing GLD folders for upload to SharePoint or similar synced storage,
do not leave a directory empty if you expect it to be preserved. Empty folders
may disappear during upload or sync.

If a standard GLD folder must exist in the uploaded structure but has no real
files yet, add a small placeholder `README.md` so the folder survives upload.

Use simple folder-identification text, for example:

```text
This is the Programs folder.
```

Apply this only as a placeholder rule for otherwise-empty folders. Do not add
extra README files when the folder already contains substantive files.

## Development Exception

During active local development, it is acceptable to temporarily set `server` to a local folder in order to run the do-file on a Mac. Treat that as a temporary working edit only.

Before final delivery, revert the path block to the PR-ready form in this skill.
