---
name: gld-github-programs-only
description: >-
  Use when the user says "do a GitHub", "put this in GitHub", "copy to the GLD GitHub repo", or otherwise asks to move GLD harmonization work, Country Survey Details content, or utility reference files into the GLD GitHub repository. For GLD harmonization code, create only the minimal GitHub structure: `COUNTRY_YEAR_SURVEY/COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD/Programs/[do-file]`. Do not create raw `_M`, `Data`, `Doc`, `Work`, or provenance-readme folders unless the user explicitly asks for a full GLD delivery package.
---

# GLD GitHub Programs Only

## GLD Repository Layout

The GLD GitHub repository has two main areas that matter for harmonization uploads:

- `GLD/`
  This is the harmonization code tree. It is organized first by ISO3 country, then by survey-year folder, for example:

  ```text
  GLD/PHL/PHL_2024_LFS/
    PHL_2024_LFS_V01_M_V01_A_GLD/
      Programs/
        PHL_2024_LFS_V01_M_V01_A_GLD_ALL.do
  ```

- `Support/B - Country Survey Details/`
  This is the Country Survey Details (CSD) area. It is separate from the harmonization code tree and is organized by country and survey series, for example:

  ```text
  Support/B - Country Survey Details/PHL/LFS/
  ```

  This is where the country-survey introduction page, topical notes, and survey-series documentation live.

Within some CSD country-survey folders there is also a `utilities/` folder. Use that for supporting reference material that belongs with the survey-series documentation, such as local classification PDFs, crosswalks, or other reusable reference files.

If a user is asking about where something belongs in the GLD GitHub repo, route it by type:

- harmonization `.do` files -> `GLD/<ISO3>/.../_A_GLD/Programs/`
- CSD markdown or survey-series notes -> `Support/B - Country Survey Details/<country>/<survey>/`
- survey-series reference material like classification PDFs or crosswalks -> `Support/B - Country Survey Details/<country>/<survey>/utilities/`

## Branch Safety Rule

Before copying files into the GLD GitHub repo or editing repo contents:

1. Check the current git branch.
2. Tell the user which branch is currently checked out.
3. If the branch is obviously suitable for the task, do not assume that is what the user wants. Ask whether to:
   - proceed on the current branch,
   - switch to another existing branch, or
   - create a new branch first.
4. If the current branch looks unrelated to the requested work, say so clearly and recommend switching branches or creating a new one before proceeding.

The AI's role is to protect branch hygiene proactively. Do not quietly edit the GLD repo on whatever branch happens to be checked out.

## Core Rule

For GLD harmonization requests involving GitHub, use the minimal repository shape:

```text
GLD/<ISO3>/<ISO3>_<YEAR>_<SURVEY>/
  <ISO3>_<YEAR>_<SURVEY>_V##_M_V##_A_GLD/
    Programs/
      <harmonization-do-file>.do
```

This is a code-only GitHub layout. It is different from the full GLD delivery layout. Do not commit raw `_M` folder contents or raw microdata files. Raw microdata means individual- or household-level files containing respondent or worker-level information.

For harmonized survey uploads in `GLD/`, only the `Programs/` folder from the harmonized `_A_GLD` package is normally uploaded unless the user explicitly asks for more than the code-only GitHub copy.

## What To Create

Create only:

- the ISO3 country folder if missing
- the survey-year folder, such as `HND_2023_EPHPM`
- the harmonized `_V##_M_V##_A_GLD` folder
- the `Programs/` folder
- the requested harmonization `.do` file inside `Programs/`

Use `V01_M_V01_A_GLD` unless the surrounding GLD repo already shows a different version for that exact survey-year or the user specifies another version.

## What Not To Create

Do not create these for a GitHub-only GLD harmonization copy:

- raw `_V##_M` folder
- `Data/`
- `Doc/`
- `Work/`
- `Data/Harmonized/`
- `Doc/Questionnaires/`
- `Doc/Technical/`
- `Where is this data from - ReadMe.txt`

Those belong to a fuller GLD delivery/package workflow, not to the GitHub code-only layout.

## Workflow

1. Locate the GLD GitHub repository root, usually `/Users/angelosantos/Documents/GitHub/gld/`.
2. Check the current branch and confirm with the user whether to use it, switch, or create another branch before editing anything in the repo.
3. Infer the survey-year folder from the code filename or user request: `<ISO3>_<YEAR>_<SURVEY>`.
4. Create the minimal `_V##_M_V##_A_GLD/Programs/` path under `GLD/<ISO3>/`.
5. Copy the requested `.do` file into `Programs/`.
6. Verify the copy with `shasum -a 256` or `cmp`.
7. Show the resulting tree and `git status --short` for the created path.

## Cleanup Rule

If a previous step accidentally created the full GLD delivery scaffold for a GitHub-only request, remove the extra raw `_M`, `Data`, `Doc`, and `Work` folders while preserving the copied `.do` file in `_A_GLD/Programs/`.

If a folder must exist in GitHub but would otherwise be empty, add a tiny placeholder such as `README.md` so the folder does not disappear in upload or sync workflows.

## Examples

### Example 1: Harmonized program upload

```text
GLD/PHL/PHL_2024_LFS/
  PHL_2024_LFS_V01_M_V01_A_GLD/
    Programs/
      PHL_2024_LFS_V01_M_V01_A_GLD_ALL.do
```

### Example 2: Country Survey Details location

```text
Support/B - Country Survey Details/PHL/LFS/
  1.--Introduction-to-PHL.md
  Education_Levels.md
  utilities/
    433680126-PSCEd-2008.pdf
```

### Example 3: What not to upload for a GitHub-only harmonization copy

Do not create or copy:

```text
PHL_2024_LFS_V01_M/
PHL_2024_LFS_V01_M_V01_A_GLD/Data/
PHL_2024_LFS_V01_M_V01_A_GLD/Doc/
PHL_2024_LFS_V01_M_V01_A_GLD/Work/
```
