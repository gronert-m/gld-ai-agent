---
name: gld_versioning_system
description: Use when the user asks how to version GLD survey folders or do-files, when deciding whether to increment `_V##_M` or `_V##_A_GLD`, or when creating the next harmonized counterpart after a raw data update.
---

# GLD Versioning System

Use this skill when working on GLD folder names, version bumps, or deciding whether a change belongs to the raw-data version (`_M`) or the harmonized-data version (`_A_GLD`).

## Core Meaning

- `V##_M` is the version of the raw data.
- `V##_A_GLD` is the version of the harmonized data built from that raw data.

Interpret the full GLD folder name as:

- `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD`

Example:

- `PHL_2016_LFS_V01_M_V06_A_GLD`

This means:

- raw data version = `V01_M`
- harmonized data version = `V06_A_GLD`

## When To Increment `_A_GLD`

Increment only the harmonized version when the raw data did not change, but the harmonization needs an update.

Typical reasons:

- bug in the harmonization code
- recode correction
- label or construction fix
- output issue caused by the GLD program

Pattern:

- from `..._V01_M_V03_A_GLD`
- to `..._V01_M_V04_A_GLD`

Rule:

- keep `V##_M` unchanged
- increase only the GLD harmonized version

## When To Increment `_M`

Increment the raw-data version when the source data delivery itself changes.

Typical reasons:

- revised raw files received
- corrected producer microdata
- new official release of the source dataset

Pattern:

- from `..._V01_M`
- to `..._V02_M`

When this happens, start a new harmonized branch from that raw version:

- `..._V02_M_V01_A_GLD`

Rule:

- a new raw-data version gets its own new harmonized counterpart
- the harmonized version resets to `V01_A_GLD` for that new raw-data base

## Practical Decision Rule

Ask:

1. Did the raw/source data change?
2. Or is the problem only in the harmonization?

If only harmonization changed:

- bump `_A_GLD`

If raw data changed:

- bump `_M`
- create the corresponding harmonized folder as `_V##_M_V01_A_GLD`

## Examples

Harmonization-only update:

- current: `PHL_2014_LFS_V01_M_V03_A_GLD`
- next: `PHL_2014_LFS_V01_M_V04_A_GLD`

Raw-data update:

- current raw folder: `PHL_2014_LFS_V01_M`
- new raw folder: `PHL_2014_LFS_V02_M`
- first harmonized folder on top of that raw update: `PHL_2014_LFS_V02_M_V01_A_GLD`

## Implementation Guidance

When creating a new GLD version:

1. Identify the latest existing version for that survey year.
2. Decide whether the change is raw-data or harmonization-only.
3. If harmonization-only, clone the latest `_A_GLD` folder and increment only the GLD version.
4. If raw-data update, create or use the new `_M` folder and then create the first harmonized counterpart as `_V##_M_V01_A_GLD`.
5. Keep folder names, do-file names, and internal output paths aligned with the same version string.

## Naming Reminder

For new GLD work, use uppercase version tags in the GLD naming pattern:

- `V##_M`
- `V##_A_GLD`
- `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD`
