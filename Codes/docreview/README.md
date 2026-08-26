# Doc review process

## Purpose
The document review process evaluates whether the data 


## Ontology


## Step-by-step processes


### Intake process

The intake process ([`intake.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/intake.py)) involves reading the files in the Doc folder that are un-filed in either Technical or Questionnaire and preparing a so-called **Intake Manifest**, which does the following:

(1) Identify the survey ID and whether this conforms to the GLD Folder Structure. A survey ID misaligned with the folder structure, example, GEO_LFS_2024, will be flagged as incorrect in the [blocking stage](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/blocking.py), where every file in that survey is sent to a person.

(2) It also checks whether a Readme - where is this data from.md is available in the Doc/Technical folder. Otherwise, this is also flagged in the blocking stage, and it stops the whole batch from filing.

(3) It creates a worklist of the files inside the Doc folder. The worklist has the following properties:

| Property | Definition | Example |
|---|---|---|
| name | The filename as it arrived | `GEO_2024_LFS_household_questionnaire.pdf` |
| path | Where the file sits on disk | `/…/GEO_2024_LFS_V01_M/Doc/GEO_2024_LFS_household_questionnaire.pdf` |
| extension | The file type, lowercased | `.pdf` |
| size | Size in bytes | `1508` |
| sha256 | A fingerprint of the contents | `ed742498361afdc1b7fc723f…` |

The Intake Manifest:

```text
IntakeManifest
    survey_id            = 'GEO_2024_LFS'
    survey_identifier_ok = True
    folder_context       = 'master'
    readme_present       = True
    files                = [13 FileRecord]
    subfolder_files      = {'Doc/Questionnaires': [],
                            'Doc/Technical': ['GEO_2024_LFS_ISCO-2008-OccupationCodes.pdf',
                                              'Where is this data from - ReadMe.txt']}
```

The worklist:

```text
name                                       ext     size   sha256
GEO_2024_LFS_annual_report_2024.pdf        .pdf    1472   1bdd1d60fa6e9145…
GEO_2024_LFS_household_questionnaire.pdf   .pdf    1508   ed742498361afdc1…
GEO_2024_LFS_isic_codes.pdf                .pdf    1443   5ebe02a4b578f957…
GEO_2024_LFS_isic_codes_v2.pdf             .pdf    1443   8b2cc99a96306a97…
GEO_2024_LFS_occupation_codes.pdf          .pdf    1427   3717d72b40848037…
```

**Important note: files that are in the Doc/Technical and Doc/Questionnaire will not be read by the model as they are already considered FILED.** The code does not look inside those two folders for work. It reads the names there so that a new file is not given a name that already exists, and nothing more. Those files are never opened, never sent to the model, and never renamed.

This protects work that is already done. A mistake in classification cannot touch a document someone has already placed. It also means a badly named file that was filed by hand stays as it is, because there is no way to send it back through the review.


### Readability process

The readability process ([`readability.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/readability.py)) takes each file in the worklist and answers one question: can this be opened and read? It does not classify the document, extract its text, or run OCR. It gives each file one status, and that status decides whether the file is worth showing to the model.

It works in three passes:

(1) It checks the size first. A file of zero bytes is `empty`, whatever its extension. Size comes first so that an empty file always gets the same answer.

(2) It checks the extension. The supported types are `.pdf`, `.txt`, `.csv`, `.dcf`, `.xlsx`, `.xlsm`, and `.docx`. Anything else is `unsupported` and is never opened.

(3) It opens the file with a probe suited to the format. A PDF is opened and its pages are read until text is found. A spreadsheet is opened read-only and the first 20 rows and 20 columns are inspected. A text file is decoded. Each probe answers whether the file opens, whether it is locked, and whether it holds anything.

The statuses are fixed in [`readability_statuses.yaml`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Environment%20Prepping/readability_statuses.yaml):

| Status | Meaning | Goes to the model |
|---|---|---|
| machine_readable | The file opened and its text came out | Yes |
| image_scan | The file opened but holds no text, so it is a picture of a page | Yes, if it is a PDF |
| partial | Only part of the file could be read | Defined in the contract, never produced by the code |
| encrypted | The file is locked | No |
| corrupted | The file will not open | No |
| unsupported | The format is not one we handle | No |
| empty | The file holds nothing | No |

The output is one word per file:

```text
GEO_2024_LFS_annual_report_2024.pdf        machine_readable
GEO_2024_LFS_household_questionnaire.pdf   machine_readable
GEO_2024_LFS_isic_codes.pdf                machine_readable
GEO_2024_LFS_isic_codes_v2.pdf             machine_readable
GEO_2024_LFS_occupation_codes.pdf          machine_readable
confident_but_wrong.pdf                    machine_readable
mystery_document.pdf                       machine_readable
report_with_questionnaire_inside.pdf       machine_readable
```

**Important note: four of the seven statuses stop a file before it reaches the model.** A file marked `encrypted`, `corrupted`, `unsupported`, or `empty` is never sent. Its certainty is recorded as `not_applicable`, because nothing was judged, and it goes to a person.

This saves the cost of the call, and it avoids a worse problem. A model asked about a file it cannot open would answer from the filename and the folder, and it might sound confident doing it.

A scan is not one of the four. A scanned PDF is still sent, because the model reads the page as an image. The same status on a Word or Excel file is refused, since there is no text to convert and nothing to show.

Two limits are worth knowing. The PDF probe stops at the first page that yields text, so a long document with a text cover page and scanned pages after it is still called `machine_readable`. The spreadsheet probe looks only at the first 20 rows and columns, so a workbook whose data starts below that is called `empty` and is dropped. This is also why `partial` never appears: the PDF probe stops early, and the other probes have no idea of partial readability at all.
