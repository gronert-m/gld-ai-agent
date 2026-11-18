# Doc Folder — Structure and Naming Convention

## Overview

The `Doc` folder contains all documentation associated with a given survey. It is organised into two subfolders: `Questionnaires` and `Technical`. This document defines the structure of those folders and the naming convention for all files within them.

The naming convention serves a dual purpose: it allows humans to identify file contents at a glance, and it enables an AI agent to read the folder structure, understand the role of each file, and — when files are deposited without pre-assignment — correctly classify and rename them according to their content.

---

## General Naming Pattern

Except for the mandatory provenance README, files in both subfolders follow the same base pattern:

```
CCC_YYYY_[Survey-Name]_[Further-Details]
```

Where:

- **CCC** is the ISO 3166-1 alpha-3 three-letter country code (e.g., `ETH`, `MEX`, `VNM`).
- **YYYY** is the four-digit survey year (e.g., `2022`).
- **[Survey-Name]** is the name of the survey, matching the name used in the broader folder system in which the `Doc` folder sits. Permitted characters: `[A-Za-z0-9-]` (letters, numbers, and hyphens).
- **[Further-Details]** describes the specific file. Permitted characters: `[A-Za-z0-9-]`. The structure of this segment differs by subfolder and is described in the sections below.

File extensions are unrestricted and should reflect the actual file format (e.g., `.pdf`, `.xlsx`, `.docx`).

### Language suffix

When the same document is available in more than one language, append `-[Language-Code]` immediately before the file extension on every language version. Keep the same base name across versions. Use the three-letter code from the **ISO 639-2** column of the **Language_Codes_Simple** sheet in [language_schema.xlsx](./language_schema.xlsx), written in uppercase and without brackets.

If a document is available in only one language, no suffix is required. The mandatory provenance README always keeps its fixed filename.

**Examples:**

- One language version: `MNG_2024_LFS_Q-Main.pdf`.
- Two language versions: `MNG_2024_LFS_Q-Main-MON.pdf` (Mongolian) and `MNG_2024_LFS_Q-Main-ENG.pdf` (English).

---

## Subfolder: `Questionnaires`

### Purpose

This folder contains the questionnaire itself and all documents necessary to understand the questionnaire design and survey flow. This includes, for example, interviewer instructions, skip-logic diagrams, and data layout files that describe how questionnaire items map to variables in the dataset.

> **Note:** The questionnaire and the underlying data need not always be identical. Certain questions may be omitted from the data, and some variables may be expanded — for instance, multiple-choice answers converted into separate binary variables.

### Naming: `[Further-Details]` segment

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

## Subfolder: `Technical`

### Purpose

This folder contains all other survey documentation. This includes reports (results, methodology, etc.), classification schemes used in the survey (industry, occupation, region, etc.), and license agreements with the data provider.

### Mandatory file: `Where is this data from - ReadMe.txt`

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

### Naming: `[Further-Details]` segment

The `[Further-Details]` segment must begin with one of the standardised short-code prefixes listed below, followed by free-form descriptive text using `[A-Za-z0-9-]` characters.

| Short-code prefix | Description                                                                                                                                                                                                                |
|-------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `AR-`             | Annual report                                                                                                                                                                                                              |
| `QR-`             | Quarterly report                                                                                                                                                                                                           |
| `MR-`             | Monthly report                                                                                                                                                                                                             |
| `License-Agreement-` | License agreement with the data provider that sets out the rules for using the licensed material and names the people authorised to access it. Typically a word-processing document (e.g., Microsoft Word `.docx`) or a PDF. |
| `ISIC-R#-`        | Industry classification using the International Standard Industrial Classification (ISIC). `#` denotes the revision number and may include decimals, e.g., `ISIC-R3.1-` or `ISIC-R4-` (used in GLD industry\w* variables). |
| `Ind-Class-`      | Any other industry classification not based on ISIC (used in GLD industry\w* variables)                                                                                                                                    |
| `ISCO-[0-9]{4}-`  | Occupation classification using the International Standard Classification of Occupations (ISCO). The four-digit suffix is the version year, e.g., `ISCO-1988-` or `ISCO-2008-` (used in GLD occup\w* variables).           |
| `Occ-Class-`      | Any other occupation classification not based on ISCO (used in GLD occup\w* variables)                                                                                                                                     |
| `Subnat-Class-`   | Any subnational geographic or administrative classification (used in GLD subnatid\w* variables)                                                                                                                            |

> **Conversion tables:** A conversion or correspondence table between classifications takes the prefix of its domain, `Occ-Class-` for occupation and `Ind-Class-` for industry. It never takes a versioned `ISIC-R#-` or `ISCO-[0-9]{4}-` prefix, because it maps between versions and names no single one.

> **Extensibility note:** The list of short-code prefixes above is not exhaustive. Additional prefixes will be added as new classification types or document categories are encountered. Any new prefix should follow the same `[A-Za-z0-9-]` character constraint and end with a hyphen (`-`) to clearly delimit it from the free-form descriptive text that follows.

**Examples:**

| File                                         | Meaning                                               |
|----------------------------------------------|-------------------------------------------------------|
| `ETH_2022_LFS_AR-MainFindings.pdf`           | Annual report — main findings                         |
| `ETH_2022_LFS_License-Agreement-DocumentationUse.docx` | License agreement for use of the survey documentation |
| `ETH_2022_LFS_ISIC-R4-CodeList.xlsx`         | ISIC Revision 4 industry code list used in the survey |
| `ETH_2022_LFS_ISCO-2008-OccupationCodes.pdf` | ISCO 2008 occupation classification reference         |
| `ETH_2022_LFS_Subnat-Class-RegionCodes.xlsx` | Subnational region classification codes               |
| `ETH_2022_LFS_Ind-Class-NationalSectors.pdf` | National (non-ISIC) industry classification           |
| `ETH_2022_LFS_Occ-Class-NCO1968-NCO2004.pdf` | Conversion table between the 1968 and 2004 editions of a national occupation classification (NCO) |

---

## Agent Guidance: Auto-Classification of Unassigned Files

When files are deposited into a generic location without pre-assignment, an AI agent should use the following logic to classify and rename them:

1. **Extract metadata from content**: Identify the country (→ `CCC`), year (→ `YYYY`), and survey name (→ `[Survey-Name]`) from the folder name of the folder one level above "Doc".
2. **Determine the target subfolder**:
   - If the file is a questionnaire or directly describes survey flow or variable-to-question mapping → assign to `Questionnaires`.
   - If the file is a report, methodology document, classification scheme (industry, occupation, geographic), or license agreement → assign to `Technical`.
   - Use the known short-code prefixes as strong signals for `Technical` assignment. A `Q-` prefix is the signal for a questionnaire file within `Questionnaires`.
3. **Construct the filename** following the `CCC_YYYY_[Survey-Name]_[Further-Details]` pattern, selecting the appropriate short-code prefix where applicable. If multiple language versions of the same document exist, append the appropriate language suffix to each version before its extension.
4. **Preserve the original file extension.**

---

