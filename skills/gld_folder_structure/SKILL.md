---
name: gld_folder_structure
description: Use when organizing survey files into the World Bank GLD folder layout, especially when converting a raw survey package into sibling `..._V##_M` and `..._V##_M_V##_A_GLD` folders and deciding which materials belong in raw versus harmonized storage.
---

# GLD Folder Structure

Use this skill when the user asks to turn a survey delivery into a GLD-ready folder structure, reorganize raw files into GLD conventions, or explain where files belong in `_M` versus `_M_A_GLD`.

## Core Rule

GLD surveys are organized inside a survey container folder that holds two sibling folders:

- `COUNTRY_YEAR_SURVEY_V##_M`
- `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD`

The `_M` folder is for raw/original survey materials.

The `_M_A_GLD` folder is for harmonization outputs and GLD work products.

Do not place raw survey data directly in `_M_A_GLD`.

For documentation, keep the `Doc` trees aligned across the two sibling folders:
- the questionnaire files in `_M/Doc/Questionnaires/` should also appear in `_M_A_GLD/Doc/Questionnaires/`
- the technical documentation in `_M/Doc/Technical/` should also appear in `_M_A_GLD/Doc/Technical/`
- the provenance readme `Where is this data from - ReadMe.txt` should appear in both raw and harmonized `Doc/Technical/` folders

In practice, the harmonized `Doc` folder should usually duplicate the raw `Doc`
folder for the survey materials used in harmonization.

Use the provenance template:
- `/Users/angelosantos/Documents/GitHub/gld/Support/C - Templates/Where is this data from - ReadMe.txt`

The template allows these `Data access` values:
- `datalibweb`
- `official website`
- `other`

Keep this readme short and survey-year-specific. It should focus on where the
survey data were obtained from and the access classification.

## Standard Layout

Inside the survey container, create:

```text
COUNTRY_YEAR_SURVEY/
  COUNTRY_YEAR_SURVEY_V##_M/
    Data/
      Original/
      Stata/
    Doc/
      Questionnaires/
      Technical/
    Programs/
  COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD/
    Data/
      Harmonized/
    Doc/
      Questionnaires/
      Technical/
    Programs/
    Work/
```

Create only the folders needed for the task, but preserve this separation between raw and harmonized content.

## Placement Rules

Place these in `_M`:

- Original microdata files such as `.sav`, `.dta`, `.csv`, `.xlsx`, `.tab`, `.por`, `.dat`
- Raw deliveries from the data producer
- Questionnaires and survey instruments
- Technical documentation, reports, codebooks, readme files from the producer
- Raw or source-side processing programs that arrived with the data

Preferred locations in `_M`:

- Raw microdata: `Data/Original/`
- Producer-provided Stata files: `Data/Stata/`
- Questionnaires: `Doc/Questionnaires/`
- Other survey documentation: `Doc/Technical/`
- Provenance readme: `Doc/Technical/Where is this data from - ReadMe.txt`

Place these in `_M_A_GLD`:

- Harmonized GLD datasets
- GLD `.do` files and harmonization scripts
- Copies of questionnaires and technical documents used for harmonization context
- Temporary or analyst work products

Preferred locations in `_M_A_GLD`:

- Harmonized output datasets: `Data/Harmonized/`
- Duplicated questionnaires: `Doc/Questionnaires/`
- Duplicated technical documentation: `Doc/Technical/`
- Duplicated provenance readme: `Doc/Technical/Where is this data from - ReadMe.txt`
- GLD programs: `Programs/`
- Working files: `Work/`

## Practical Workflow

When organizing a new survey package:

1. Infer the survey container name and both sibling folder names from the survey country, year, and survey acronym.
2. Create the survey container folder first.
3. Create both `_M` and `_M_A_GLD` as siblings.
4. Move raw data and original documentation into `_M`.
5. Add or update `Where is this data from - ReadMe.txt` in the raw `Doc/Technical` folder.
6. Duplicate the relevant questionnaire, technical documentation, and provenance readme into `_M_A_GLD/Doc/` so the raw and harmonized `Doc` folders match.
7. Leave the rest of `_M_A_GLD` mostly empty except for the standard scaffolding unless harmonized outputs or GLD programs already exist.
8. If a previous attempt put raw files into `_M_A_GLD`, move them back into `_M`.

## Naming Guidance

- Match the naming style already used in the surrounding GLD workspace when examples are available.
- If no better local convention exists, use `COUNTRY_YEAR_SURVEY_V01_M` and `COUNTRY_YEAR_SURVEY_V01_M_V01_A_GLD`.
- Keep the version number consistent between the raw folder and the GLD folder.

## Checks Before Finishing

- Confirm raw data are not sitting in `_M_A_GLD/Data/`.
- Confirm questionnaires are in `_M/Doc/Questionnaires/` and duplicated in `_M_A_GLD/Doc/Questionnaires/`.
- Confirm technical documentation is in `_M/Doc/Technical/` and duplicated in `_M_A_GLD/Doc/Technical/` when available.
- Confirm `Where is this data from - ReadMe.txt` exists in both raw and harmonized `Doc/Technical/` folders.
- Confirm `_M_A_GLD/Data/Harmonized/`, `_M_A_GLD/Programs/`, and `_M_A_GLD/Work/` exist.
- If a standard GLD folder must survive SharePoint upload but is otherwise empty, add a small placeholder `README.md` such as `This is the Programs folder.` so the folder is not dropped during sync.
- Keep existing user files unless the user asked to delete or rename them.
