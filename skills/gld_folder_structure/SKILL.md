---
name: gld_folder_structure
description: Use when organizing survey files into the World Bank GLD folder layout, especially when converting a raw survey package into a master `..._V##_M` folder and a harmonized `..._V##_M_V##_A_GLD` folder and deciding which materials belong in raw versus harmonized storage.
---

# GLD Folder Structure

Use this skill when the user asks to turn raw deliveries from the data producer into a GLD-ready folder structure, reorganize raw files into GLD conventions, or explain where files belong in `_M` versus `_M_A_GLD`.

Raw deliveries are the files received from the statistics office or data producer before GLD organization. They include raw microdata, questionnaires, official reports, methodology notes, codebooks, readme files, and producer-provided programs.

## Core Rule

In the GFFS, each country folder contains survey folders named:

- `COUNTRY_YEAR_SURVEY`

Inside that survey folder, create the master data folder and the harmonized folder. These names are fixed rules, not preferences:

- `COUNTRY_YEAR_SURVEY_V##_M`
- `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD`

The `_M` folder is for raw/original survey materials.

The `_M_A_GLD` folder is for harmonization outputs and GLD work products.

The first `V##` is the raw/master version. The second `V##` is the harmonization version. They increment independently, so `V01_M_V02_A_GLD` is valid when the raw data are unchanged but the harmonization is revised.

Do not place raw survey data directly in `_M_A_GLD`.

For documentation, keep the `Doc` trees aligned across the `_M` and `_M_A_GLD` folders:
- the questionnaire files in `_M/Doc/Questionnaires/` should also appear in `_M_A_GLD/Doc/Questionnaires/`
- the technical documentation in `_M/Doc/Technical/` should also appear in `_M_A_GLD/Doc/Technical/`
- the provenance readme `Where is this data from - ReadMe.txt` should appear in both raw and harmonized `Doc/Technical/` folders

In practice, the harmonized `Doc` folder should usually duplicate the raw `Doc`
folder for the survey materials used in harmonization.

Use the provenance template. Do not hardcode a machine path: locate it by filename
in the GLD checkout, for example

```bash
find . -name "Where is this data from - ReadMe.txt" -path "*Templates*"
# or, if the gld repo root is known:
rg --files -g "Where is this data from - ReadMe.txt"
```

The canonical copy lives under `Support/C - Templates/` in the worldbank/gld repo.
Confirm the file exists before copying it; if it cannot be found locally, fetch it
from the repo rather than inventing one.

The template allows these `Data access` values:
- `datalibweb`
- `official website`
- `other`

Keep this readme short and survey-year-specific. It should focus on where the
survey data were obtained from and the access classification.

## Standard Layout

Inside the survey folder, create:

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
      Additional Data/
    Doc/
      Questionnaires/
      Technical/
    Programs/
    Work/
```

For a new survey setup, create the full standard skeleton above. `Data/Additional Data/` is part of the harmonized folder even when it is empty; leave it in place unless a human explicitly asks to remove it.

Create no `Work/` folder inside the raw `_M` folder.

## Placement Rules

Place these in `_M`:

- Raw microdata files: individual- or household-level files that contain respondent records, such as worker-level or person-level information, in formats such as `.sav`, `.dta`, `.csv`, `.xlsx`, `.tab`, `.por`, or `.dat`
- Raw files received from the data producer, including raw microdata, questionnaires, reports, codebooks, readme files, and producer-provided programs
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
- Auxiliary files read by the harmonization do-file that are not part of the raw microdata
- Temporary or analyst work products

Preferred locations in `_M_A_GLD`:

- Harmonized output datasets: `Data/Harmonized/`
- Auxiliary harmonization inputs: `Data/Additional Data/`
- Duplicated questionnaires: `Doc/Questionnaires/`
- Duplicated technical documentation: `Doc/Technical/`
- Duplicated provenance readme: `Doc/Technical/Where is this data from - ReadMe.txt`
- GLD programs: `Programs/`
- Working files: `Work/`

## Practical Workflow

When organizing a new survey package:

1. Infer the survey folder name (`COUNTRY_YEAR_SURVEY`) and the `_M` and `_M_A_GLD` folder names from the survey country, year, and survey acronym.
2. Create the survey folder first.
3. Create both the master `_M` folder and the harmonized `_M_A_GLD` folder inside it.
4. Move raw data and original documentation into `_M`.
5. Add or update `Where is this data from - ReadMe.txt` in the raw `Doc/Technical` folder.
6. Duplicate the relevant questionnaire, technical documentation, and provenance readme into `_M_A_GLD/Doc/` so the raw and harmonized `Doc` folders match.
7. Leave the rest of `_M_A_GLD` mostly empty except for the standard scaffolding unless harmonized outputs or GLD programs already exist.
8. If a previous attempt put raw files into `_M_A_GLD`, move them back into `_M`.

## Naming Rules

- The raw folder must end in `_M` and the harmonized folder must end in `_M_V##_A_GLD`. These suffixes are required, not stylistic.
- Use `COUNTRY_YEAR_SURVEY_V01_M` and `COUNTRY_YEAR_SURVEY_V01_M_V01_A_GLD` unless a survey already uses a different version number.
- Do not assume the two version numbers must match. The raw/master version and harmonization version increment independently.
- Name the harmonized output as `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD_ALL.dta`.
- Name the harmonization do-file as `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD.do`.
- Match casing and separators already used in the surrounding GLD workspace, meaning nearby existing GLD survey folders in the same country folder or repository, only for the country/year/survey acronym tokens, never for the fixed `_M` and `_A_GLD` suffixes.

## Document Placement and Naming

When organizing documentation as part of folder setup, use these GFFS rules:

- Files in `Doc/Questionnaires/` and `Doc/Technical/` should generally follow `COUNTRY_YEAR_SURVEY_Further-Details`.
- Actual questionnaire files should use a `Q-` detail prefix, for example `COUNTRY_YEAR_SURVEY_Q-Main.pdf`.
- Technical reports, license agreements and classification files should use clear detail prefixes when renaming is requested or needed: `AR-` for annual reports, `QR-` for quarterly reports, `MR-` for monthly reports, `License-Agreement-` for license agreements with the data provider, `ISIC-R#-` for ISIC classifications, `Ind-Class-` for non-ISIC industry classifications, `ISCO-YYYY-` for ISCO classifications, `Occ-Class-` for non-ISCO occupation classifications, and `Subnat-Class-` for subnational classifications.
- When the same document exists in more than one language, add a language suffix right before the extension on every version, for example `COUNTRY_YEAR_SURVEY_Q-Main-ENG.pdf` and `COUNTRY_YEAR_SURVEY_Q-Main-MON.pdf`. Use the uppercase three-letter ISO 639-2 code from the `Language_Codes_Simple` sheet in `Environment Prepping/language_schema.xlsx`. A document in only one language takes no suffix.
- If files are loose directly under `Doc/`, classify them into `Questionnaires/` or `Technical/` based on content. Flag uncertainty rather than forcing a rename.
- Preserve the original file extension.
- Do not rename `Where is this data from - ReadMe.txt`, and never give it a prefix or a language suffix. It is always written in English.

## Checks Before Finishing

- Confirm raw data are not sitting in `_M_A_GLD/Data/`.
- Confirm questionnaires are in `_M/Doc/Questionnaires/` and duplicated in `_M_A_GLD/Doc/Questionnaires/`.
- Confirm technical documentation is in `_M/Doc/Technical/` and duplicated in `_M_A_GLD/Doc/Technical/` when available.
- Confirm exactly one `Where is this data from - ReadMe.txt` exists in each raw and harmonized `Doc/Technical/` folder. Do not rename this file.
- Confirm `_M_A_GLD/Data/Harmonized/`, `_M_A_GLD/Data/Additional Data/`, `_M_A_GLD/Programs/`, and `_M_A_GLD/Work/` exist.
- Standard GLD folders may be created and left empty if not yet populated. SharePoint preserves empty folders, so no placeholder file is needed.
- Keep existing user files unless the user asked to delete or rename them.
