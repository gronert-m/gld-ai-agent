---
name: gld-folder-cleanup
description: Use when cleaning a GLD country or survey folder, especially to remove irrelevant system files such as `.DS_Store`, preserve empty GLD folders with placeholder readmes, and standardize provenance readme placement in `Doc/Technical`.
---

# GLD Folder Cleanup

Use this skill when the user asks to clean a GLD folder, remove files that should not be there, prepare folders for SharePoint upload, or standardize basic folder hygiene after organizing survey materials.

## Core Rule

Clean only clearly irrelevant or purely system-generated files unless the user explicitly asks for broader reorganization.

Examples of safe cleanup targets:

- `.DS_Store`
- duplicate provenance files placed directly under `Doc/` when the standard copy exists in `Doc/Technical/`
- empty placeholder gaps in required GLD folders
- transient harmonization run logs such as `*_ALL.log` created while testing a do-file

Do not delete survey materials, working files, or documentation just because they look untidy. If a file might be meaningful, identify it first and ask or report before removing it.

Important distinction for log files:

- keep meaningful quality-check logs in `Work/`, such as `*_Q_Checks.log`
- keep logs the user explicitly wants for documentation or troubleshooting
- remove ad hoc run logs created by executing a harmonization do-file when they sit outside the meaningful review workflow or are only local test artifacts

## Main Tasks

### 1. Remove system junk

Safe to remove without escalation:

- `.DS_Store`

Recommended check:

```bash
find /path/to/folder -name '.DS_Store' | sort
```

Then remove:

```bash
find /path/to/folder -name '.DS_Store' -delete
```

### 1b. Remove transient run logs

Safe to remove when they are only local execution artifacts:

- `*_ALL.log`
- logs created beside a harmonization do-file during test runs
- temporary logs in `/tmp` or other local scratch folders

Do not remove:

- `*_Q_Checks.log` in `Work/`
- review logs the user is still using
- logs that are part of a documented delivery workflow

### 2. Preserve empty GLD folders for SharePoint

If a required GLD folder is empty and the user wants it preserved on SharePoint, add a small `README.md` placeholder.

Common cases:

- raw `Programs/`
- harmonized `Work/`
- empty `Doc/Questionnaires/`
- empty `Data/Original/`

Use short wording such as:

```markdown
# Work

This is the harmonized `Work` folder.

This placeholder file is here so the folder is preserved when uploaded to SharePoint, even when there are no working files stored here yet.
```

Only add placeholders to the scope the user requested. If they say only the latest version, do not backfill older versions.

### 3. Standardize provenance readmes

The standard provenance file belongs in:

- `_V##_M/Doc/Technical/Where is this data from - ReadMe.txt`
- `_V##_M_V##_A_GLD/Doc/Technical/Where is this data from - ReadMe.txt`

If duplicate copies appear directly under `Doc/`, keep the `Doc/Technical` copy and remove the duplicate only after confirming the standard copy exists.

When updating provenance text, preserve the user-specified classification wording exactly.

### 4. Check folder placement before deleting anything else

If the user asks what should not be in the folder, identify first:

- files directly under `Doc/` that should likely live in `Doc/Questionnaires/` or `Doc/Technical/`
- nonstandard `Data/` subfolders
- stray top-level files outside the survey-year structure

Report those before moving or deleting them unless the user clearly asked you to proceed.

## Practical Workflow

1. Inspect the folder tree and list safe cleanup candidates.
2. Remove `.DS_Store` files immediately if requested.
3. Remove transient local run logs that are not meaningful review artifacts.
4. Check required GLD folders for empty directories that need placeholder `README.md` files.
5. Confirm that provenance readmes exist in `Doc/Technical`.
6. Remove duplicate provenance files outside `Doc/Technical` only after confirming the standard copy exists.
7. Re-scan the folder tree and verify the cleanup result.

## Validation

After cleanup:

- confirm no `.DS_Store` files remain in the requested scope
- confirm transient local run logs are removed when requested
- confirm required empty folders now contain a placeholder file when requested
- confirm provenance readmes remain in `Doc/Technical`
- confirm no accidental deletions of survey materials occurred

## Related Skills

- Use `gld_folder_structure` when the task is broader folder organization rather than cleanup.
- Use `gld-sharepoint-upload` when the next step is uploading the cleaned folder tree to SharePoint.
