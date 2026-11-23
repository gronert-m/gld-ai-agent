# GLD Folder and File System — Structure and Naming Convention

## Overview

The GLD Folder and File System (GFFS) stores all material associated with each survey: raw microdata, harmonized microdata, harmonization code, and documentation. It is organised hierarchically by country, survey, and data version. This document defines that structure and the naming convention for all folders and files within it.

The naming convention serves a dual purpose: it allows humans to identify a survey's provenance and vintage at a glance, and it enables an AI agent to read the folder tree, understand the role of each component, and — when new material is deposited without pre-assignment — correctly place and name it according to its content.

The folder structure described here can be created automatically using the R script [`Create GLD Folders.R`](https://github.com/worldbank/gld/blob/main/Support/C%20-%20Templates/Create%20GLD%20Folders.R), available in the GLD templates folder. The script takes a country code, a survey name, and a range of years as inputs and generates the complete folder tree for all specified survey vintages in a single pass.

---

## Top-Level Structure

The first level of the GFFS is the **country folder**, identified by the [ISO 3166-1 alpha-3](https://en.wikipedia.org/wiki/ISO_3166-1_alpha-3) three-letter country code (e.g., `ARM`, `ETH`, `IND`).

Within each country folder, each survey occupies its own folder following the pattern:

```
CCC_YYYY_[SurveyName]
```

Where:

- **CCC** is the ISO 3166-1 alpha-3 country code.
- **YYYY** is the four-digit year in which the survey began.
- **[SurveyName]** is the name or recognised acronym of the survey (e.g., `LFS`, `PLFS`, `ENOE`). Permitted characters: `[A-Za-z0-9-]` (letters, numbers, and hyphens). Parsing the folder name should treat any string matching this character set in the third position of the underscore-delimited pattern `CCC_YYYY_[SurveyName]` as the survey name.

**Example:** `ARM_2014_LFS`

---

## Survey Folder Contents

Inside each `CCC_YYYY_[SurveyName]` folder there are two types of subfolders: one **master data folder** and one or more **harmonized data folders**.

---

## Master Data Folder

The master data folder contains the raw microdata and all supporting material needed to produce a harmonization. It follows the pattern:

```
CCC_YYYY_[SurveyName]_V##_M
```

Where `V##` is the version number of the raw data (zero-padded, e.g., `V01`, `V02`), and `_M` denotes master. The version number increments if the producing agency publishes a revision to the underlying data.

**Example:** `ARM_2014_LFS_V01_M`

Inside the master data folder the GFFS has the following structure:

```
Data/
  Original/
  Stata/
Doc/
  Questionnaires/
  Technical/
Programs/
```

| Subfolder | Contents |
|-----------|----------|
| `Data/Original` | Files as received from the data sharer, if not already in Stata `.dta` format. |
| `Data/Stata` | The survey microdata in Stata `.dta` format. |
| `Data/Original/Archive` | Files retired from `Data/Original`. Created on demand. The pipeline files nothing there. See the [archive folders](#the-archive-folders) section below. |
| `Data/Stata/Archive` | Files retired from `Data/Stata`. Created on demand. The pipeline files nothing there. See the [archive folders](#the-archive-folders) section below. |
| `Doc/Questionnaires` | The questionnaire and all documents needed to understand questionnaire design and survey flow. See the [Doc folder](#the-doc-folder) section below for the full naming convention. |
| `Doc/Technical` | All other supporting documentation: reports, classification schemes, license agreements with the data provider, and the mandatory `Where is this data from - ReadMe.txt` file. See the [Doc folder](#the-doc-folder) section below for the full naming convention. |
| `Doc/Questionnaires/Archive` | Documents retired from `Doc/Questionnaires`. Created on demand, never a filing destination. See the [archive folders](#the-archive-folders) section below. |
| `Doc/Technical/Archive` | Documents retired from `Doc/Technical`, and documents whose folder is not known yet, such as the original of a document converted at the top of `Doc`. Created on demand, never a filing destination. See the [archive folders](#the-archive-folders) section below. |
| `Programs` | Any code that operates on the raw data — for example, code that reads from `Data/Original`, converts the files, and writes to `Data/Stata`. |

### The archive folders

An Archive folder sits directly inside the folder of the files it holds. A
survey can have four:

- `Data/Original/Archive` holds files retired from `Data/Original`, of any type,
  such as an earlier delivery.
- `Data/Stata/Archive` holds files retired from `Data/Stata`, such as last
  year's `.dta` or an alternate representation of a dataset.
- `Doc/Questionnaires/Archive` holds documents retired from
  `Doc/Questionnaires`.
- `Doc/Technical/Archive` holds documents retired from `Doc/Technical`, and the
  documents whose folder is not known yet: the original of a document converted
  at the top of `Doc`, or a spare copy of an unfiled document.

The owner set this rule on 2026-10-04: "It should be permitted to do that for
Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It should not
create the Archive in Data or Doc top folders".

**Each one is created on demand.** A survey that never needed one does not have
it. A person creates it, or a tool creates it after a typed yes. The two data
archives belong to the master folder only, because the harmonized folder's
`Data` holds outputs, not deliveries. The two document archives can sit in the
master folder and in the harmonized folder.

**The checks never read them.** Nothing in them is inventoried, profiled,
compared, classified, or sent to a model. The data check and the doc check
report the file count of each one on a line of its own, and an archive does not
put the survey in review. The label and profile steps skip them. The promotion
of `Doc` into the harmonized folder leaves the document archives behind.

**No tool creates a new `Data/Archive` or `Doc/Archive`.** An older survey can
hold an archive at the top of `Data` or `Doc`. It stays: the checks still skip
it and count its files, and nothing moves out of it. New archive moves go to
the four folders above.

**Where each archive move goes.** A document already in `Doc/Technical` or
`Doc/Questionnaires` goes into the Archive of that folder. A copy of a filed
document goes into the Archive of the folder of the filed copy. Of two unfiled
copies, the spare goes into the Archive of the destination folder of the kept
copy. The original of a converted document goes into the Archive of its folder
when the folder is known, and into `Doc/Technical/Archive` otherwise. A data
file goes into the Archive of its own folder, `Data/Original` or `Data/Stata`.

**A folder named `archive` deeper inside `Data/Original` or `Data/Stata` is a
misplaced archive.** `Data/Stata/2022/archive` is an example. Its subfolders are
part of it. The rule applies in the harmonized folder too.

- The data check does not look in a misplaced archive. It counts the files, and
  the line of the folder tells the person to move them to the Archive of that
  folder, such as `Data/Stata/Archive`. The line does not put the survey in
  review.
- The chat refuses to move a file into a misplaced archive or rename a file
  inside one. It also refuses to create one, to convert, split, or merge a file
  into one, and to convert a Nesstar container into one. The refusal asks no
  question, changes nothing, and names the convention place, such as
  `<master>/Data/Stata/Archive`. The chat does not convert a document at any
  depth below `Data/Original` or `Data/Stata`, because it keeps the original in
  an archive folder beside the file. A person converts that file by hand and
  moves the original to an archive.
- The label steps do not skip a misplaced archive. Until its files move, it is
  an ordinary folder for them, and they can read its files. Move the files to
  the Archive of their folder to take them out of the run. The chat can move
  them after a typed yes.

**A folder spelled with other capitals still counts.** A `Data/Stata/archive`
folder is `Data/Stata/Archive`. The check counts its files and adds a note that
asks a person to rename it. The note does not put the survey in review.

---

## Harmonized Data Folder

Each harmonization of a master dataset produces a corresponding harmonized folder. Its name extends the master folder name with the harmonization vintage and the collection identifier:

```
CCC_YYYY_[SurveyName]_V##_M_V##_A_GLD
```

Where the second `V##` is the version number of the harmonization itself (incrementing independently of the master vintage), `_A` denotes an analytical (harmonized) product, and `GLD` identifies the collection.

**Example:** `ARM_2014_LFS_V01_M_V01_A_GLD`

Inside the harmonized folder the GFFS has the following structure:

```
Data/
  Harmonized/
  Additional Data/
Doc/
  Questionnaires/
  Technical/
Programs/
Work/
```

| Subfolder | Contents |
|-----------|----------|
| `Data/Harmonized` | The final harmonized output in Stata `.dta` format, named after the full folder string with "ALL" (denotes the module, of which GLD has but one - ALL) (e.g., `ARM_2014_LFS_V01_M_V01_A_GLD_ALL.dta`). |
| `Data/Additional Data` | Any auxiliary data files used during harmonization that are not part of the raw microdata. See note below. |
| `Doc/Questionnaires` | A copy of the master `Doc/Questionnaires` folder. See note below. |
| `Doc/Technical` | A copy of the master `Doc/Technical` folder. See note below. |
| `Doc/Questionnaires/Archive` | As in the master folder. Created on demand. See the [archive folders](#the-archive-folders) section above. |
| `Doc/Technical/Archive` | As in the master folder. Created on demand. See the [archive folders](#the-archive-folders) section above. |
| `Programs` | The harmonization code (`.do` file) that reads from the master `Data/Stata` folder and writes to `Data/Harmonized`. |
| `Work` | Intermediate or exploratory outputs produced during harmonization. Only finalised files belong in `Data/Harmonized`; everything else goes here. |

### Note on `Data/Additional Data`

This folder is always created by the GFFS setup script and should be treated as a standard part of every harmonized folder, though it may be empty. Its purpose is to ensure reproducibility: a user who has (a) the raw microdata and (b) the harmonization code should be able to fully recreate the harmonized output. If the harmonization code reads in any file that is not part of the raw microdata — for example, a CSV converted from a district code list stored in `Doc/Technical` — that file belongs here. Without it, the harmonization would fail silently for any user trying to replicate the work. If the folder remains empty at the close of a harmonization, a human (not an agent) may delete it; an agent should leave it in place.

### Note on `Doc`

The `Doc/Questionnaires` and `Doc/Technical` folders in the harmonized folder are copies of their counterparts in the master folder. This duplication is intentional: it allows users working within the harmonized folder to access all relevant documentation without navigating up and across the folder tree. All content rules, naming conventions, and mandatory files described in the [Doc folder](#the-doc-folder) section below apply equally here. An agent scanning the harmonized `Doc` should apply the same checks as it would on the master `Doc`.

---

## The `Doc` Folder

The `Doc` folder appears in both the master and harmonized folder structures and holds the same content in each. It is organised into two subfolders: `Questionnaires` and `Technical`. The sections below define the purpose of each subfolder, the naming convention for all files within them, and the logic an agent should use when classifying and renaming unassigned files.

### General Naming Pattern

Except for the mandatory provenance README, files in both subfolders follow the same base pattern:

```
CCC_YYYY_[Survey-Name]_[Further-Details]
```

Where:

- **CCC** is the ISO 3166-1 alpha-3 three-letter country code (e.g., `ETH`, `MEX`, `VNM`).
- **YYYY** is the four-digit survey year (e.g., `2022`).
- **[Survey-Name]** is the name of the survey, matching the name used in the broader GFFS folder in which the `Doc` folder sits. Permitted characters: `[A-Za-z0-9-]` (letters, numbers, and hyphens).
- **[Further-Details]** describes the specific file. Permitted characters: `[A-Za-z0-9-]`. The structure of this segment differs by subfolder and is described in the sections below.

File extensions are unrestricted and should reflect the actual file format (e.g., `.pdf`, `.xlsx`, `.docx`).

#### Language suffix

When the same document is available in more than one language, append `-[Language-Code]` immediately before the file extension on every language version. Keep the same base name across versions. Use the three-letter code from the **ISO 639-2** column of the **Language_Codes_Simple** sheet in [language_schema.xlsx](./language_schema.xlsx), written in uppercase and without brackets.

If a document is available in only one language, no suffix is required. The mandatory provenance README always keeps its fixed filename.

**Examples:**

- One language version: `MNG_2024_LFS_Q-Main.pdf`.
- Two language versions: `MNG_2024_LFS_Q-Main-MON.pdf` (Mongolian) and `MNG_2024_LFS_Q-Main-ENG.pdf` (English).

---

### Subfolder: `Questionnaires`

#### Purpose

This folder contains the questionnaire itself and all documents necessary to understand the questionnaire design and survey flow. This includes, for example, interviewer instructions, skip-logic diagrams, and data layout files that describe how questionnaire items map to variables in the dataset.

> **Note:** The questionnaire and the underlying data need not always be identical. Certain questions may be omitted from the data, and some variables may be expanded — for instance, multiple-choice answers converted into separate binary variables.

#### Naming: `[Further-Details]` segment

The `[Further-Details]` segment is free-form text using `[A-Za-z0-9-]` characters, with one mandatory rule:

- If the file **is** an actual questionnaire (as opposed to a supporting document such as a data layout or flow diagram), `[Further-Details]` **must begin with** `Q-`.

**Examples:**

| File | Meaning |
|------|---------|
| `ETH_2022_LFS_Q-Main.pdf` | Main questionnaire for Ethiopia's 2022 Labour Force Survey |
| `ETH_2022_LFS_Q-Household.pdf` | Household module questionnaire |
| `ETH_2022_LFS_DataLayout.xlsx` | Data layout / variable mapping file (not a questionnaire itself) |
| `ETH_2022_LFS_SkipLogic.pdf` | Survey skip-logic or flow diagram |

---

### Subfolder: `Technical`

#### Purpose

This folder contains all other survey documentation. This includes reports (results, methodology, etc.), classification schemes used in the survey (industry, occupation, region, etc.), and license agreements with the data provider.

#### Mandatory file: `Where is this data from - ReadMe.txt`

Every `Technical` folder **must** contain exactly one file with the fixed filename:

```
Where is this data from - ReadMe.txt
```

This file is the single exception to the general naming convention. It is always written in English and follows its own template. Its name is identical regardless of country, year, or survey: do not rename it, add a prefix, or add a language suffix. The file records the data classification, the date that classification was last assigned or reviewed, the access route to the data, and any additional free-form context.

The file follows this structure:

```
Classification: CONFIDENTIAL | OFFICIAL_USE
Classification_code: CONF | OUO


Classification_last_updated: [YYYY-MM-DD]
Data access: datalibweb | official website | other

Additional Information:

[Any additional information to give context and details — free-form text]
```

Guidance on completing the file:

- **Classification / Classification_code**: Select one of the two options. `CONFIDENTIAL` / `CONF` is used for restricted data; `OFFICIAL_USE` / `OUO` (Official Use Only) is used for data available to World Bank staff but not the general public.
- **Classification_last_updated**: The date on which the classification was assigned or last confirmed, in `YYYY-MM-DD` format.
- **Data access**: Indicate where and how the underlying data can be obtained. `datalibweb` refers to the World Bank's internal data platform; `official website` means the data is publicly available from the producing agency; `other` should be clarified in the Additional Information section.
- **Additional Information**: Free-form text. Use this section to provide any context that aids understanding — such as access restrictions, embargo periods, contact persons, or links to data request procedures.

A blank template for this file is maintained in the GLD repository and should be used as the starting point: [Where is this data from - ReadMe.txt](https://github.com/worldbank/gld/blob/main/Support/C%20-%20Templates/Where%20is%20this%20data%20from%20-%20ReadMe.txt).

> **Agent note:** When an AI agent scans the `Technical` folder, it should verify that this file is present. If it is absent, the agent should flag this as a missing mandatory file. The agent should never rename or apply the standard naming convention to this file.

---

#### Naming: `[Further-Details]` segment

The `[Further-Details]` segment must begin with one of the standardised short-code prefixes listed below, followed by free-form descriptive text using `[A-Za-z0-9-]` characters.

| Short-code prefix | Description |
|-------------------|-------------|
| `AR-` | Annual report |
| `QR-` | Quarterly report |
| `MR-` | Monthly report |
| `License-Agreement-` | License agreement with the data provider that sets out the rules for using the licensed material and names the people authorised to access it. Typically a word-processing document (e.g., Microsoft Word `.docx`) or a PDF. |
| `ISIC-R#-` | Industry classification using the International Standard Industrial Classification (ISIC). `#` denotes the revision number and may include decimals, e.g., `ISIC-R3.1-` or `ISIC-R4-` (used in GLD `industry*` variables). |
| `Ind-Class-` | Any other industry classification not based on ISIC (used in GLD `industry*` variables). |
| `ISCO-[0-9]{4}-` | Occupation classification using the International Standard Classification of Occupations (ISCO). The four-digit suffix is the version year, e.g., `ISCO-1988-` or `ISCO-2008-` (used in GLD `occup*` variables). |
| `Occ-Class-` | Any other occupation classification not based on ISCO (used in GLD `occup*` variables). |
| `Subnat-Class-` | Any subnational geographic or administrative classification (used in GLD `subnatid*` variables). |

> **Conversion tables:** A conversion or correspondence table between classifications takes the prefix of its domain, `Occ-Class-` for occupation and `Ind-Class-` for industry. It never takes a versioned `ISIC-R#-` or `ISCO-[0-9]{4}-` prefix, because it maps between versions and names no single one.

> **Extensibility note:** The list of short-code prefixes above is not exhaustive. Additional prefixes will be added as new classification types or document categories are encountered. Any new prefix should follow the same `[A-Za-z0-9-]` character constraint and end with a hyphen (`-`) to clearly delimit it from the free-form descriptive text that follows.

**Examples:**

| File | Meaning |
|------|---------|
| `ETH_2022_LFS_AR-MainFindings.pdf` | Annual report — main findings |
| `ETH_2022_LFS_License-Agreement-DocumentationUse.docx` | License agreement for use of the survey documentation |
| `ETH_2022_LFS_ISIC-R4-CodeList.xlsx` | ISIC Revision 4 industry code list used in the survey |
| `ETH_2022_LFS_ISCO-2008-OccupationCodes.pdf` | ISCO 2008 occupation classification reference |
| `ETH_2022_LFS_Subnat-Class-RegionCodes.xlsx` | Subnational region classification codes |
| `ETH_2022_LFS_Ind-Class-NationalSectors.pdf` | National (non-ISIC) industry classification |
| `ETH_2022_LFS_Occ-Class-NCO1968-NCO2004.pdf` | Conversion table between the 1968 and 2004 editions of a national occupation classification (NCO) |

### The document archive folders

`Doc/Technical/Archive` and `Doc/Questionnaires/Archive` hold the documents the
doc check sets aside. A `.doc` cannot be read by the pipeline, so a `.docx` is
made from it; the `.doc` itself is then moved into an archive rather than left
at the top of `Doc`, where every later run would report it as unreadable again.
The original of a document converted at the top of `Doc` goes to
`Doc/Technical/Archive`, because its folder is not known yet. A spare copy of a
filed document goes to the Archive of the folder of the filed copy.

Four rules govern them.

**They are created on demand, and only after a person agrees.** A survey that
never needed one does not have the folder. The pipeline asks before it converts
and before it moves a file into an archive. Saying no leaves the files where
they are.

**They are never a filing destination.** A document that belongs to the survey
belongs in `Questionnaires` or `Technical`. `doc_filing_destinations` in
`gffs_folder_schema.yaml` deliberately lists only those two, so the classifier
can never choose an archive as a home for a document.

**Nothing in them is deleted, and nothing in them is overwritten.** A file
whose name is already taken there takes a numbered name: `oldcopy.pdf` becomes
`oldcopy1.pdf`, then `oldcopy2.pdf` (the owner, 2026-10-07: "for an old copy just
rename it to oldcopy.pdf to oldcopy1.pdf"). A name that ends in a digit before
the extension takes an underscore: `LFS_2023.pdf` becomes `LFS_2023_1.pdf`, then
`LFS_2023_2.pdf` (the owner: "Yes _1.pdf works"). The older file does not
change, and deciding which of two copies to keep stays a person's job.

**The review does not read them.** A document that has been archived is out of
the run, and it is never sent to a model. The folder check counts the files in
each archive on a line of its own, and an archive does not put the survey in
review.

An older survey can hold `Doc/Archive` at the top of `Doc`. It stays, the
folder check counts its files, and nothing moves out of it, but no tool creates
a new one. A survey archived before the name took its capital A holds a
lowercase `archive` folder. The pipeline uses that folder and never makes a
second one beside it. The folder check adds a note that asks a person to
rename it, and the note does not put the survey in review.

### Agent Guidance: Auto-Classification of Unassigned Doc Files

When files are deposited into Doc (and not the corresponding subfolders) without pre-assignment, an AI agent should use the following logic to classify and rename them.

#### Determining folder placement

1. **Extract metadata from context**: Identify the country (→ `CCC`), year (→ `YYYY`), and survey name (→ `[SurveyName]`) from the name of the survey folder one level above `Doc`.
2. **Determine the target subfolder**:
   - If the file is a questionnaire or directly describes survey flow or variable-to-question mapping → assign to `Questionnaires`.
   - If the file is a report, methodology document, classification scheme (industry, occupation, geographic), or license agreement → assign to `Technical`.
   - Use the known short-code prefixes as strong signals for `Technical` assignment. A `Q-` prefix is the signal for a questionnaire file within `Questionnaires`.
3. **Construct the filename** following the `CCC_YYYY_[Survey-Name]_[Further-Details]` pattern, selecting the appropriate short-code prefix where applicable. If multiple language versions of the same document exist, append the appropriate language suffix to each version before its extension.
4. **Preserve the original file extension.**

#### Mandatory file check

When scanning any `Technical` folder, an agent must verify that `Where is this data from - ReadMe.txt` is present. If it is absent, the agent should flag this as a missing mandatory file and prompt a human to complete and deposit it. The agent should never rename or apply the standard naming convention to this file.

#### Placement in master versus harmonized folder

The `Doc` folder exists in both the master and harmonized folder. An agent depositing or verifying files should treat both as equivalent and apply the same rules to each. If a file is added to one, the agent should flag that the counterpart folder should be updated to keep both copies in sync.

---

## File Naming in Other Folders

### Master data folder: `Data/Original` and `Data/Stata`

Files in `Data/Original` and `Data/Stata` follow the same base pattern as files in `Doc`, with the addition of the fixed segment `raw` before `[FurtherDetails]`:

```
CCC_YYYY_[SurveyName]_raw_[FurtherDetails]
```

Where `[FurtherDetails]` is free-form text using `[A-Za-z0-9-]` characters (letters, numbers, and hyphens), and the file extension reflects the actual file format.

### Harmonized data folder: `Data/Harmonized`

The harmonized output file is named after the full containing folder string, with the module identifier `ALL` appended:

```
CCC_YYYY_[SurveyName]_V##_M_V##_A_GLD_ALL.dta
```

The module identifier `ALL` reflects that GLD harmonizes all modules into a single output file. For example: `ARM_2014_LFS_V01_M_V01_A_GLD_ALL.dta`.

### Harmonized data folder: `Programs`

The harmonization `.do` file is named after the full containing folder string, with no module identifier appended:

```
CCC_YYYY_[SurveyName]_V##_M_V##_A_GLD.do
```

For example: `ARM_2014_LFS_V01_M_V01_A_GLD.do`.

### All other folders

Files in `Data/Additional Data`, `Work`, master `Programs`, and any other location within the GFFS not covered above have no prescribed naming convention.

---
