# Doc review process

## Purpose
The document review process evaluates whether the data 


## Ontology


## Step-by-step processes


### Intake process

The intake process ([`intake.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/intake.py)) involves reading the files in the Doc folder that are un-filed in either Technical or Questionnaire and preparing a so-called **Intake Manifest**, which does the following:

(1) Identify the survey ID and whether this conforms to the GLD Folder Structure. A survey ID misaligned with the folder structure, example, GEO_LFS_2024, will be flagged as incorrect in the [blocking stage](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/blocking.py), where every document-related issues are flagged to a human before initiating any harmonization effort. 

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

(2) It checks the extension. The supported types are `.pdf`, `.txt`, `.csv`, `.dcf`, `.xlsx`, `.xlsm`, `.xls` and `.docx`, and the formats that [`doc_readers.py`](doc_readers.py) reads: `.xml` (for example a DDI codebook), `.tsv`, `.md`, `.html`, `.htm`, `.asc`, `.rtf`, `.odt`, `.pptx`, `.json`, `.yaml`, `.yml`, and the syntax files `.do`, `.ado`, `.dct`, `.sps` and `.sas`. Anything else is `unsupported` and is never opened. `.doc` and `.ppt` stay unsupported, because no reader on the machine opens them, and the doc check offers to convert them.

(3) It opens the file with a probe suited to the format. A PDF is opened and its pages are read until text is found. A spreadsheet is opened read-only and the first 20 rows and 20 columns are inspected. A text file is decoded. A `doc_readers` format is read until the first 200 pieces of text, 20,000 characters or 2,000,000 bytes, whichever comes first. The byte limit is `readability.SCAN_MAX_BYTES`. It counts the bytes of the file, or the decompressed bytes of the parts of an `.odt` or `.pptx`, and a YAML file gets one eighth of it, because PyYAML parses slowly. The limit keeps the rating of a large or hostile file under about one second. A file that holds no text within that limit rates `partial`, and its note says where the reading stopped. Each probe answers whether the file opens, whether it is locked, and whether it holds anything.

`readability.explain` gives the same status and a reason, such as "the PDF does not open: EOF marker not found" or "a legacy Word file (.doc), and no reader on this machine opens it". The reason of an unreadable file goes into its evidence, so the review table, the audit log, the screen notes and the readiness summary say why the file was not read.

The statuses are fixed in [`readability_statuses.yaml`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Environment%20Prepping/readability_statuses.yaml):

| Status | Meaning | Goes to the model |
|---|---|---|
| machine_readable | The file opened and its text came out | Yes |
| image_scan | The file opened but holds no text, so it is a picture of a page | Yes, if it is a PDF |
| partial | Only part of the file could be read | Yes. Only a `doc_readers` format gives it, and the notes say what did not parse or where the byte limit stopped the reading |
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

**Important note** A file marked `encrypted`, `corrupted`, `unsupported`, or `empty` is never sent. Its certainty is recorded as `not_applicable`, and it is flagged to a person in the blocking stage. This saves the cost of the call, and it avoids a worse problem. A model asked about a file it cannot open would answer from the filename and the folder, and it might sound confident doing it.



### Handover process

The handover process ([`handover.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/handover.py)) takes each readable file and builds a **packet**. A packet is the document content that will be attached to the API call, plus the small set of facts about the file that go with it. It does not build the prompt, it does not know a model id, and it never calls anything over the network. It also never raises on a bad file.

It does four things:

(1) A PDF is handed over as itself. The bytes go over as a native document block, base64 encoded, with media type `application/pdf`. There is no page rendering and no OCR. A scanned PDF goes over the same way. In the fixture folder, `scanned_form.pdf` is rated `image_scan` and is still attached as a document, because the model reads the scan.

(2) A PDF longer than the page budget (determined by the page policy below) is cut down in memory with pypdf, and the subset is sent instead of the original.

(3) Anything that is not a PDF is converted to a small text payload. The supported conversions are `.xlsx`, `.xlsm` and `.xls` (sheet names plus the first rows), `.docx` (paragraphs, then table cell text), and `.txt`, `.csv` and `.dcf` (the decoded file). A `doc_readers` format is sent as located text: each piece of text starts with its place in the file in square brackets, such as `[/codeBook/dataDscr/var[@name='AGE']/labl] Age in completed years` or `[slide 2]`. The same `text_max_chars` limit applies, and a `.tsv` also keeps the sheet limits of 30 rows and 20 columns. The packet reads the same first 2,000,000 bytes as the rating, so a file whose text starts after them builds no packet, and the reason says "no substantive text extracted" and where the reading stopped. The payload of the older formats did not change, and `tests/test_payload_pin.py` proves it.

(4) It records what was sent, so a reviewer can later check an evidence claim like "page 40" against what the model actually had.

**The page policy.** A long PDF is not sent whole. The model gets a preview instead, and the size of that preview is a number we chose, not something the format requires. A PDF of 12 pages or fewer goes over as it is. From 13 pages up, the model gets the first 5 pages plus the last one. What a document is shows near the front, on the cover and in the contents. What it covers often shows at the back, in the annexes and code lists. The middle of a long report tells you least.

The preview configurations are set by [`classifier_config.yaml`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/classifier_config.yaml)

| Page count of the PDF | What is sent |
|---|---|
| 1 to 12 | The whole document, untouched |
| 13 or more | Pages 1 to 5 plus the last page, six pages in total |

A 40-page PDF gives page selection `[1, 2, 3, 4, 5, 40]`, the label `pages 1-5, 40`, and the note `sent 6 of 40 pages (pages 1-5, 40)`. That 40-page PDF was made for the test, because the longest fixture document has two pages.

Above the page budget there is a size budget. If the subset PDF is still larger than 20,000,000 bytes, pages are dropped inward *from the middle* until it fits, and the first and the last selected page are always kept. Each drop is written into the packet notes.

**The text conversion limits.** `ConverterSettings` holds them, and `classifier_config.yaml` has no `converter` section, so all five defaults apply as written:

| Setting | Value | What it caps |
|---|---|---|
| `text_max_chars` | 40000 | The converted text, cut at a line boundary |
| `min_substantive_chars` | 40 | Below this the packet is not buildable |
| `sheet_max_sheets` | 12 | Sheets shown from a workbook |
| `sheet_max_rows` | 30 | Rows read per sheet |
| `sheet_max_cols` | 20 | Columns read per row |

A spreadsheet is sampled rather than sent whole. The packet holds the list of sheet names, then the first 30 rows and 20 columns of each sheet, for up to 12 sheets. The reason is that the sheet names usually carry the answer on their own. A tab called ISIC Rev.4 settles what the document is, and the 20,000 code rows beneath it would add nothing while costing something on every call.

A separate floor applies to every converted file, whatever its format. If the text that comes out holds fewer than 40 non-whitespace characters, the file is not sent. A file containing ```hello world``` has ten, and comes back with the reason no ```substantive text extracted (10 non-whitespace characters, minimum 40)```

**What the model is shown.** The packet carries 19 fields. `ModelAdapter.build_file_context` renders 10 of them. This is the block for `report_with_questionnaire_inside.pdf`:

```text
{
  "current_file_name": "report_with_questionnaire_inside.pdf",
  "extension": ".pdf",
  "handover_mode": "document",
  "notes": [],
  "page_selection": [
    1,
    2
  ],
  "readability_status": "machine_readable",
  "source_context": "master",
  "survey_identifier": "GEO_2024_LFS",
  "survey_identifier_determined": true,
  "total_pages": 2
}
```
---

### Classify process

The classify process ([`classify.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/classify.py)) asks the LLM one question about one file: what is this document? It then checks the answer against the frozen schema ([`ai_classifier_output.schema.json`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Environment%20Prepping/ai_classifier_output.schema.json)). It does not build a filename, move a file, or decide whether the file is filed automatically. It returns the parts of a decision plus a record of whether the answer was usable at all.

**Where the question goes.** A live question goes to the World Bank
gateway (maifactory) and nowhere else. `classifier_config.yaml` sets
`model.provider: wb_gateway`, the one value the loader accepts; another
provider name, or an `api_key_env` key, is refused when the config loads.
`gateway_adapter.py` is the only live transport. It gets its client from
`Codes/readiness/wb_auth.py`, which checks `WB_TEAM_NAME` and the gateway
address before it builds one. The base class in `model_adapter.py` builds no
client of its own; the tests drive it with a fake client. No personal API
key is read. Fixture mode reads canned answers and calls nothing.

(1) The model is not shown the contracts as files. It is shown seven rendered blocks, built by `ModelAdapter.build_reference_blocks()` in [`model_adapter.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/model_adapter.py). These are the real blocks and their sources:

| Block | What it holds | Contract file |
|---|---|---|
| `TAXONOMY` | The 19 type codes with their definition, destination, include and exclude rules, and aliases | `document_taxonomy.yaml` |
| `DESTINATIONS` | `Questionnaires` and `Technical` | `document_taxonomy.yaml` |
| `LANGUAGES` | The rule for the language code: the ISO 639-2 code in three lower-case letters, the bibliographic code where two exist, and the number of codes on the list. The names of the 404 languages are not sent. | `languages.yaml` |
| `CLASSIFICATION_VERSIONS` | The 4 ISIC revisions and the 3 ISCO versions, each with its token | `classification_versions.yaml` |
| `READABILITY_STATUSES` | The 7 statuses with the meaning of each | `readability_statuses.yaml` |
| `BLOCKING_FLAGS` | The 5 codes the model is allowed to raise, with the condition for each | `ai_classifier_output.schema.json` and `blocking_conditions.yaml` |
| `OUTPUT_SCHEMA` | The frozen schema itself, 19,888 characters of JSON | `ai_classifier_output.schema.json` |

This is the real result for the annual report fixture, run through `classify()` with `fixtures/responses.json`:

```text
file_name                GEO_2024_LFS_annual_report_2024.pdf
readability_status       machine_readable
schema_valid             True
survey_identifier        GEO_2024_LFS
type_code                annual_report
destination              Technical
descriptor               Main
language                 None
classification_version   None
certainty                sure
uncertain_fields         []
evidence                 [{'decision': 'type_code', 'location': 'page 1',
                           'finding': 'Titled Annual Report 2024 with yearly findings.'}]
document_year_stated     None
blocking_flags           []
```

**Schema for certainty:**

| Value | What it means |
|---|---|
| `sure` | The model is confident about every part that affects the filename |
| `review` | The model read the file and proposed an answer, but at least one part is uncertain |
| `not_applicable` | The model could not judge the file at all |

---

### Assemble process

The assemble process ([`assemble.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/assemble.py)) takes the parts the model returned and builds the final filename. The model never returns a filename. It returns a type, a descriptor, a language, and a classification version, and code turns those into a name. The step then checks the name it built and settles the names across the whole batch.

It has three jobs.

(1) It assembles the name. The formula is `survey_id` + `_` + prefix + descriptor + language suffix, when one is used, + the original extension. The function is `build_name(survey_id, parts, contracts, ext=None, apply_language=False)`. The survey ID comes first, the contracts come third, and the extension and the language flag are keyword arguments with defaults. On the annual report in the fixture, where the model returned `type_code: annual_report` and `descriptor: Main`, the call returns:

```text
GEO_2024_LFS_AR-Main.pdf
```

The prefix `AR-` comes from [`document_taxonomy.yaml`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Environment%20Prepping/document_taxonomy.yaml), where the `annual_report` row carries `filename_prefix: "AR-"`. The model was never shown that prefix. The string `filename_prefix` does not appear in the classifier prompt at all. The model chooses the type, and the taxonomy owns the prefix that goes with it. A new type added to the taxonomy therefore works here without a code change.

The language suffix is conditional, and it is off by default. [`run_read_path.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/run_read_path.py) always builds the name with no suffix. Only `resolve_batch` adds one, and only when two or more language versions of one document exist. Then each version gets the suffix, before the extension. The suffix is the ISO 639-2 code in upper case, for example `-ENG` and `-MON`. A document with one language version gets no suffix. The hint `is_language_suffix_required` of the model alone adds no suffix, because the naming convention gives no suffix to a document with one language version. The provenance ReadMe never gets a suffix. With the flag on, the same annual report parts with `language: eng` return `GEO_2024_LFS_AR-Main-ENG.pdf`.

The model names the language as an ISO 639-2 code, and code checks the code against [`languages.yaml`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Environment%20Prepping/languages.yaml) before it builds a name. A code in upper case is accepted. A code that is not on the list, for example the two-letter `en`, counts as no language, and the evidence of the file says so. The list has 401 codes for 404 languages. [`make_languages.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/make_languages.py) makes it from the sheet `Language_Codes_Simple` of `language_schema.xlsx`, and the workbook is the source. A row with two codes, such as `per/fas`, keeps the first code. A code that two languages share, such as `bin` for Bini and Edo, is one entry with both names. Run the script again after a change to the workbook. The test `test_languages_list.py` fails when the two differ.

(2) It checks the name. `check_name` returns a `CheckResult` with three booleans.

| Check | What it asks | How it fails |
|---|---|---|
| `well_formed` | Does the name match the GFFS pattern `CCC_YYYY_SurveyName_Details.ext`? | `annual report.pdf` fails on the space and the missing parts |
| `ext_preserved` | Is the extension on the new name the same as the one the file arrived with? | A `.pdf` renamed to `.txt` fails |
| `destination_allowed` | Is the folder one of `Questionnaires` or `Technical`? | A folder called `Nowhere` fails |


(3) It settles the batch. `resolve_batch` assigns the `Other-##` numbers and looks for two files that ended up with the same name.

The order these three run in is not the order they are written in. In `run_read_path.py` the code calls `build_name` first, then `resolve_batch`, then `check_name` last. The check does not run on the name `build_name` produced. It runs on the final name that `resolve_batch` returned, after the batch has been settled. That is deliberate. A name can change between the two steps, and checking the earlier one would check a name that is never used.

Collisions have two outcomes, and only one of them is settled here. Run `resolve_batch` on two files that both build to `GEO_2024_LFS_Q-Household.pdf` with no language on either, and the names stay identical:

```text
final_names:  a.pdf -> GEO_2024_LFS_Q-Household.pdf
              b.pdf -> GEO_2024_LFS_Q-Household.pdf
collisions:   [{name: GEO_2024_LFS_Q-Household.pdf, files: [a.pdf, b.pdf]}]
```

Nothing is fixed. The collision is reported and the blocking stage raises `duplicate_proposed_filename`. Run the same two files with `eng` on one and `mon` on the other, and the step fixes it itself:

```text
final_names:  a.pdf -> GEO_2024_LFS_Q-Household-ENG.pdf
              b.pdf -> GEO_2024_LFS_Q-Household-MON.pdf
collisions:   []
```

Each version with a language is rebuilt with `apply_language=True`, so the names become distinct and no collision is left to report. This only happens when the versions carry two or more different languages from the list. A kept name that already ends in the suffix of its own language counts as a version, and so does a filed name that ends in a language suffix. Two files with the same language, or with no language, are a real duplicate, and code cannot tell them apart.

The `other` type does not get a name at build time. Called with `type_code: other` on an `.xlsx` file, `build_name` returns a placeholder:

```text
GEO_2024_LFS_Other-PENDING.xlsx
```

The real name comes from `resolve_batch`, which numbers the `other` files in sorted filename order and pads to two digits. The numbering continues past what is already filed. On a batch of two `other` files with `GEO_2024_LFS_Other-03.pdf` already in the survey, the batch gets `Other-04` and `Other-05`, not `Other-01` and `Other-02`. Without that, a second run would propose a name that already exists and halt the batch.

**Important note: the model never writes a filename, and it is never shown one to copy.** It returns parts, and code assembles them.

This buys a narrow failure mode. When the model is wrong, it is wrong about the type, and the result is a well-formed name with the wrong prefix. It cannot produce a name with a space in it, a lost extension, or a folder that does not exist. Those faults are ruled out by construction, so the checks catch the rare case where the parts themselves were bad.

It costs flexibility. A document that fits no taxonomy row gets no descriptive name at all. It becomes `Other-04`, which tells a reader nothing about what the file is. The name is correct and it is unique, and that is all it is.

---

### Blocking process

The blocking process ([`blocking.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/blocking.py)) gathers every condition that must stop something and attaches it to the thing it stops. It does not choose what happens next, and it does not look inside any document. It reads the fixed list of conditions from [`blocking_conditions.yaml`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Environment%20Prepping/blocking_conditions.yaml), works out which of them are true, and hands the next step one list of codes per file and one list for the run.

There are two kinds of stop, and the contract sets which one each condition causes. `route_to_human_review` sends that one file to a person and lets the rest of the run continue. `block_batch` stops the whole batch, so nothing is filed until a person looks. Of the fourteen conditions, eight route a single file and six stop the batch.

| Code | Action | What it means |
|---|---|---|
| `file_unreadable` | route file | The file is corrupt, encrypted, empty, or in a format we cannot open. |
| `classified_unknown` | route file | We read it and still cannot say what it is. |
| `document_year_mismatch` | route file | The document states a year that is not the folder year. |
| `survey_identifier_unparseable` | route file | The folder name does not give us a survey ID to build a filename from. |
| `destination_outside_allowed` | route file | The proposed folder is not Questionnaires or Technical. |
| `file_unrelated_to_survey` | route file | The file looks like it belongs to a different survey. |
| `file_bundles_multiple_documents` | route file | One file holds several documents that may each need a name. |
| `descriptor_undeterminable` | route file | The naming rules need a descriptor and we have none. |
| `schema_validation_failed` | stop batch | The model returned output that does not fit the schema. |
| `duplicate_proposed_filename` | stop batch | Two files in this run would get the same new name. |
| `target_filename_exists` | stop batch | A file with the proposed name is already at the destination. |
| `readme_missing` | stop batch | The mandatory `Where is this data from - ReadMe.txt` is not there. |
| `readme_would_be_renamed` | stop batch | The run would change the name of the mandatory ReadMe. |
| `master_harmonized_conflict` | stop batch | A master and a harmonized copy disagree in a way that could overwrite a good file. |

The six batch stops are the cases that could overwrite or lose a good file, or that touch the protected ReadMe. A hard stop beats the certainty value. A file the model called `sure` is stopped in the same way as one it called `review`.

The codes reach this step by three routes:

(1) The process raises ten of them itself: `classified_unknown`, `descriptor_undeterminable`, `file_unrelated_to_survey`, `document_year_mismatch`, `survey_identifier_unparseable`, `destination_outside_allowed`, `duplicate_proposed_filename`, `target_filename_exists`, `readme_missing`, and `readme_would_be_renamed`.

(2) Six arrive as flags carried in from the classify step: the five the model itself may raise, plus `schema_validation_failed`. Three codes appear on both routes, because the contract states them plainly and code can decide them from the answer alone. The codes de-duplicate, so a flag the model volunteered and the same flag raised here become one entry.

(3) `master_harmonized_conflict` is declared in the contract and is never produced anywhere in the code. There is no copy step yet, so there is nothing to compare. The hook is left inert on purpose rather than filled with a guess.

The model can raise five of the fourteen. The `blocking_flags` enum in the classifier schema holds `file_unreadable`, `classified_unknown`, `file_unrelated_to_survey`, `file_bundles_multiple_documents`, and `descriptor_undeterminable`. Those are the ones a reader can see from one document. Everything else needs the folder, the other files in the run, or the contract.

The document year check happens here and nowhere else, because this is the only place holding both halves of it. The model reports the year the document states about itself and is never shown the folder year. This process pulls the year out of the survey ID and compares the two. The failure it catches is quiet. A statistics office reuses the same questionnaire for years, someone hands us the 2019 form for the 2024 round, and the filename takes the folder year, so the wrong instrument ends up with a name that looks correct. Today the contract routes that file to a person and lets the batch continue. The code reads the action from the contract rather than deciding it, so making it a batch stop later needs no change here.

One condition behaves differently from how it reads. `survey_identifier_unparseable` is written as a per-file route to a person, but the thing that triggers it is the folder name, which is the same for every file. When the folder name does not parse, the code puts the condition on every file in the manifest. We ran the fixture survey under the folder name `GEO_LFS_2024_V01_M`. All 13 files got the code, and `halt` stayed `False`. No batch stop fired, so on paper the run is still alive, but nothing can file, because every file is now waiting for a person. It is a batch stop in effect without being one on the books.

We ran `run_read_path.py` on `fixtures/GEO_2024_LFS_V01_M/Doc` with `fixtures/responses.json`. The per-file codes:

```text
GEO_2024_LFS_annual_report_2024.pdf           []
GEO_2024_LFS_household_questionnaire.pdf      []
GEO_2024_LFS_isic_codes.pdf                   ['duplicate_proposed_filename']
GEO_2024_LFS_isic_codes_v2.pdf                ['duplicate_proposed_filename']
GEO_2024_LFS_occupation_codes.pdf             ['target_filename_exists']
broken.pdf                                    ['file_unreadable']
confident_but_wrong.pdf                       []
empty.pdf                                     ['file_unreadable']
encrypted.pdf                                 ['file_unreadable']
mystery_document.pdf                          ['classified_unknown']
notes.xyz                                     ['file_unreadable']
report_with_questionnaire_inside.pdf          ['file_bundles_multiple_documents']
scanned_form.pdf                              ['classified_unknown']

batch  : ['duplicate_proposed_filename', 'target_filename_exists']
halt   : True
trigger: {'duplicate_proposed_filename': ['GEO_2024_LFS_ISIC-R4-CodeList.pdf'],
          'target_filename_exists':      ['GEO_2024_LFS_occupation_codes.pdf']}
```

Ten of the 13 files carry a code. Two batch stops fired, so the verdict for the run is halt. `document_year_mismatch` does not appear because none of the nine canned answers states a document year. When we set one of them to 2019 and ran the same folder again, the code appeared on that file, and the batch verdict did not change.

**Important note: the batch verdict is decided by the whole batch, not by the file being filed.** Three files in this run were clean and were marked `auto_file`. None of them moved, because two other files would have collided over a name.

This is deliberate. A name collision means our idea of what these documents are is wrong somewhere, and we do not know how far the error spreads. Filing the clean files first would leave a half-filed folder that someone has to reason about later.

The cost is real and we accept it. One bad file holds up twelve good ones, and the person who fixes it has to come back and run the batch again. We would rather pay that than explain a folder that is part filed and part not.

---

### Decide process

The decide process ([`decide.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/decide.py)) takes one file and returns one of two words, `auto_file` or `needs_human`. It returns nothing else. There is no score, no confidence number, and no threshold anywhere in the module. It does not rename the file, move it, or write the review row. It answers one question, and the filing step acts on the answer.

It asks six questions in a fixed order. The first question that lands on the wrong side ends the decision and returns `needs_human`. A file is filed on its own only when it clears all six.

| Order | The question | What it settles |
|---|---|---|
| 1 | Is there a deterministic check result, and did every part of it pass? | Whether the code could build a name it trusts. If it could not, nothing else matters. |
| 2 | Did any blocking code fire for this file? | A hard stop stays a hard stop. It overrides the certainty value and it overrides the type's risk level. |
| 3 | Is the certainty `not_applicable`? | Whether we could judge the file at all. If we could not, there is nothing left to weigh. |
| 4 | Is the type missing, or does the taxonomy mark it `auto_file: never`? | The two escape hatches. No risk level makes filing them safe. |
| 5 | Does the taxonomy price this type? | A type the taxonomy does not price is a type we do not file. |
| 6 | Does the certainty clear the bar that the type's risk level sets? | The one place where the risk tier decides the answer. |

The tiers live in [`document_taxonomy.yaml`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Environment%20Prepping/document_taxonomy.yaml) and not in the code, so moving a type between tiers is a contract edit. The taxonomy declares two levels, `low` and `high`, and it lists 19 types. Seventeen of them carry an `auto_file_risk` value.

Three types carry `auto_file_risk: high`. They are `questionnaire`, `industry_classification_isic`, and `occupation_classification_isco`. A high risk type is filed on its own only when the certainty is `sure`.

Fourteen types carry `auto_file_risk: low`. They are `data_layout`, `questionnaire_support`, `annual_report`, `quarterly_report`, `monthly_report`, `license_agreement`, `methodology`, `sampling`, `manual`, `codebook`, `industry_classification_other`, `occupation_classification_other`, `subnational_classification`, and `other`. A low risk type is filed on its own when the certainty is `sure` and also when it is `review`.

The remaining two types carry no risk level at all. `unknown` and `unreadable` carry `auto_file: never` instead, and asking the contract for their risk raises an error.

The questionnaire is high risk because a misfiled instrument goes invisible. The person harmonizing the survey then stalls, or rebuilds the question wording from memory. The two classification documents are high risk for a different reason. The ISIC revision and the ISCO version year go into the filename, and the industry and occupation variables are built from that token. A wrong revision or a wrong year reads as a real answer, so nobody goes back to check it, and the variables are quietly wrong.

Everything else is low risk because the worst case is a rename inside the same folder. If we call a sampling paper a methodology paper, the file still sits in Technical and a reader still finds it. Sending that file to a person costs more than the rename does.

The sweep across risk level, certainty, and one blocking code:

```text
type_code      risk   certainty       blocking                decision
questionnaire  high   sure            -                       auto_file
questionnaire  high   review          -                       needs_human
questionnaire  high   not_applicable  -                       needs_human
annual_report  low    sure            -                       auto_file
annual_report  low    review          -                       auto_file
annual_report  low    not_applicable  -                       needs_human
unknown        never  sure            -                       needs_human
unknown        never  review          -                       needs_human
unknown        never  not_applicable  -                       needs_human
unreadable     never  sure            -                       needs_human
unreadable     never  review          -                       needs_human
unreadable     never  not_applicable  -                       needs_human
questionnaire  high   sure            document_year_mismatch  needs_human
annual_report  low    sure            readme_missing          needs_human
```

The last two rows are the same clean cases as rows one and four, with one blocking code added. Both flip to `needs_human`. The block wins over the highest certainty and over the cheapest risk level.

The decision for one file does not change when the batch halts. An `annual_report` at certainty `review` still returns `auto_file` in its own row while the batch is halting. The halt stops the filing step from acting on that row. It does not rewrite the row, so a later count of wrong automatic filings can still score the file.

**Important note: a low risk type is filed on its own even when the model asks for a review.** This is the rule that does most of the work, and it is the one that looks wrong at first reading.

What it buys is the 13 types where nothing downstream reads the label. Those files go through without a person. If we sent every `review` to a human, the queue would fill with codebooks and quarterly reports, and the three documents that matter would wait behind them.

What it costs is that some low risk files get a name we would not have chosen. A person fixes each one with a rename, in the folder where the file already sits. We accepted that trade because the file is never lost, and because a person's time is the expensive part.

---

### Review process

The review process ([`review.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/review.py)) takes the decisions already made about each file and turns them into the two things a person receives: the review table and the dry-run audit record. It does not classify a file, decide its action, or move it. It also does not open the survey folder at all.

It does three things:

(1) It renders the review table twice, once as Markdown and once as CSV. The columns and their order come from [`review_table.yaml`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Environment%20Prepping/review_table.yaml), so a change to the contract changes the table and no code has to change with it. The two list columns, `uncertain_fields` and `blocking_conditions`, are joined with a semicolon and are empty when nothing fired.

(2) It builds one audit entry for each file, and one more entry when the batch stopped.

(3) It returns all three as values. `render()` hands back a `RenderResult` holding the Markdown text, the CSV text, and the list of audit entries. The file writing happens in [`run_read_path.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/run_read_path.py), which writes `review_table.md`, `review_table.csv`, and `doc_actions_<run_id>.log` into an `out/` folder inside the module. Nothing is written into the survey folder.

The table has ten columns:

| Column | What it tells the reviewer |
|---|---|
| original_filename | The name of the file as it arrived in the Doc folder. |
| proposed_filename | The standardized name the file would be given. It is empty when no valid name can be built. |
| type | The document type the model chose. |
| destination | Which of the two allowed Doc subfolders the file would go to. |
| certainty | How sure the model is. The three values are `sure`, `review`, and `not_applicable`. |
| uncertain_fields | The filename-affecting parts the model was not sure about. It is empty when certainty is `sure`. |
| readability_status | How far the reader got when it opened the file. |
| blocking_conditions | The hard-stop codes that fired for this file. It is empty when none fired. |
| recommended_action | What the tool proposes, either `auto_file` or `needs_human`. |
| evidence_summary | A short plain reason for the proposal. |

Four rows from the fixture run, showing seven of the ten columns:

```text
original_filename                          proposed_filename                    type            certainty        readability_status  blocking_conditions        recommended_action
GEO_2024_LFS_household_questionnaire.pdf   GEO_2024_LFS_Q-Household.pdf         questionnaire   sure             machine_readable                               auto_file
confident_but_wrong.pdf                    GEO_2024_LFS_AR-Overview.pdf         annual_report   sure             machine_readable                               auto_file
encrypted.pdf                                                                   unreadable      not_applicable   encrypted           file_unreadable            needs_human
GEO_2024_LFS_isic_codes.pdf                GEO_2024_LFS_ISIC-R4-CodeList.pdf    industry_cl…    sure             machine_readable    duplicate_proposed_filename needs_human
```

The `type` column and the `readability_status` column do different jobs, and the table keeps both. For every file that could not be read, the type is the same word, `unreadable`. In this run that word covers four files. The readability status separates them: `broken.pdf` is `corrupted`, `empty.pdf` is `empty`, `encrypted.pdf` is `encrypted`, and `notes.xyz` is `unsupported`. The type tells the reviewer that no classification exists. The status tells the reviewer what to do about it. An encrypted file needs a password. A corrupted file needs to be requested again. An empty file can be deleted. An unsupported file needs to be converted. Collapsing the two columns into one would leave the reviewer with four identical rows and no next step.

The audit record is a JSON list, one entry per action. Each entry carries the timestamp and the run id, the survey id and the folder context, the file name and its full original path, the content hash, the readability status and the document type, the action code, the mode, the name before and after, the destination, the certainty, the blocking conditions, who decided, the verification result, a review reason, an error message, and the versions of the five rule files used. The versions block is there so the entry can be read again later against the rules that produced it. The same file can get a different name under a different taxonomy version. The hash and the original path are there so an action can be traced back to the exact file, and undone. The log is append-only, which is what makes it worth trusting.

A review reason is carried whenever the file went to a person, and also whenever a file was marked for filing on a certainty other than `sure`. That second case is the one someone will come back to, because it records a file the tool filed while the model hesitated.

The run over `fixtures/GEO_2024_LFS_V01_M/Doc` with `fixtures/responses.json` covers 13 files. Three come back `auto_file` and ten come back `needs_human`. The audit holds 14 entries, one per file plus one for the batch stop, which the blocking stage triggered on `duplicate_proposed_filename` and `target_filename_exists`.

One of those three `auto_file` rows is a deliberate trap. `confident_but_wrong.pdf` is a methodology document, and the canned model answer calls it an annual report and says `sure`. Nothing blocks it, so the table proposes `GEO_2024_LFS_AR-Overview.pdf` and `auto_file`. The fixture ground truth in `fixtures/ground_truth.json` says the correct action is `needs_human` and the correct name is `GEO_2024_LFS_Methodology-Main.pdf`. The regression test `test_the_planted_trap_is_still_a_false_auto_file` pins this row in place. It fails if the pipeline stops filing the trap, and it fails if the ground truth stops disagreeing. The trap only measures the false-auto-file rate while both sides stay as they are. A second test confirms that this one file is the only file where the pipeline and the ground truth disagree.

**Important note: the audit action code for an approved row is `filed`, but every entry in that run has `mode` set to `dry_run`, and no file moved.** All 14 entries read `dry_run`. A separate test hashes the survey tree before and after the run and confirms the two hashes match.

The code says what it would do, not what it did. This is what makes the whole run safe to look at. A reviewer can read the table, disagree with it, and lose nothing, because there is nothing to undo.

It costs one thing. A person who searches the log for `filed` finds three rows in this run and none of them happened. The `mode` field is the only thing separating a proposal from an action, so anyone reading the log has to read that field.

---

### Filing process

The filing process ([`filing.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/filing.py)) is the only part of the pipeline that moves a survey file. It takes the rows marked `auto_file` and puts each document in its Doc subfolder under its new name. It does not classify anything, it does not judge a name, and it does not touch a row marked `needs_human`. It reads the decision that was already made and carries it out, or it refuses.

#### What `file_one` does, in order

The copy does not go straight to the destination path, and the never-overwrite guard runs twice. The real sequence for one document is:

(1) It checks that the source is a file. If it is not, filing stops for that document.

(2) It checks that the destination path does not exist. This is the never-overwrite guard, `reserve_target`. It runs here, before any work happens.

(3) It creates the destination folder if the folder is missing.

(4) It computes the sha256 of the source. This hash is taken now, at filing time.

(5) It creates a hidden temp file inside the destination folder, named `.<target name>.<random>.tmp`, and copies the source into that temp file. The temp file sits in the destination folder so that the rename in step (7) stays on one filesystem and is atomic.

(6) It flushes and fsyncs the temp file.

(7) It checks the destination path again with `reserve_target`. The second check closes the window between step (2) and now. Another process could have written that path while the copy was running.

(8) It renames the temp file onto the destination path. Until this moment no file exists under the real name, so a half-written document is never visible.

(9) It computes the sha256 of the landed file and compares it to the hash from step (4).

(10) Only after the two hashes match does it delete the source.

If any step between (5) and (8) raises an error, the temp file is deleted and the error is passed up. Nothing is left behind under a name that looks real.

#### What the check actually proves

Filing compares two hashes that it computes itself: the source as it is at step (4), and the landed copy at step (9). It does not use the hash taken at intake. So the check proves that the file that landed is identical to the source file as it stands at the moment of filing. It does not prove that the file is the same one the model looked at.

#### When verification fails

We forced a failure by making the copy write wrong bytes for one document out of three. The result:

```text
Filing (live): 1 file(s) renamed and moved:
  filed  a_report.pdf  ->  <survey>/Doc/Technical/GEO_2024_LFS_AR-Main.pdf  (verified)
  FAILED b_questionnaire.pdf: Verification failed for <survey>/Doc/b_questionnaire.pdf
    -> <survey>/Doc/Questionnaires/GEO_2024_LFS_Q-Household.pdf:
    source sha256 a441aff26fc9e7a0… != landed sha256 c5d1a275553e67b1a9…; source kept.
  not attempted (left in place): c_report_two.pdf
EXIT CODE: 1
```

The survey folder afterwards held `Doc/Technical/GEO_2024_LFS_AR-Main.pdf`, `Doc/b_questionnaire.pdf` and `Doc/c_report_two.pdf`. Five things happened:

| Question | Answer |
|---|---|
| The source of the failed file | Left in place, untouched, under its original name. |
| The bad copy | Deleted. The `Doc/Questionnaires` folder was created and left empty. |
| The exception | Caught inside the batch. It does not escape. The failure is recorded on the report instead. |
| Files already filed in the same run | They stay filed. `a_report.pdf` had already landed and been verified, and it was not rolled back. |
| Files not yet tried | Never attempted. They stay in the Doc folder and are named in `not_attempted`. |

The exception is caught on purpose. If it escaped, the run would end before it wrote its outputs, and `a_report.pdf` would sit on disk under a new name with no record naming it. Nothing would be lost, but a move with no audit trail is the one outcome this pipeline must not produce. The runner still exits 1, and it does so after the review table and the audit log are written.

#### Dry run is the default

The runner ([`run_full.py`](https://github.com/gronert-m/gld-ai-agent/blob/doc-check/Codes/docreview/run_full.py)) moves nothing unless it is asked to. Without a flag it computes every intended move and prints it. A real run needs `--live`. That flag is filing only. It never turns the classifier on, and pointing the classifier at a real model never turns filing on. The two switches are separate.

#### Nothing moves when the batch has halted

When the blocking stage halts the batch, filing returns an empty report at once. It does not look at a single row, and rows marked `auto_file` are included in that. We ran the full fixture live, with the halt set:

```text
Intake files: 13
  auto_file   : 3
  needs_human : 10
Batch halted: True
  batch conditions: duplicate_proposed_filename, target_filename_exists
Filing: NOTHING moved (batch halted).
```

We listed every file in the survey folder before and after that run. The two lists were identical. Three documents were ready to file and none of them moved.

#### The fields filing reads

Filing reads five fields from each row and ignores the rest.

| Field | Use |
|---|---|
| `recommended_action` | A row is filed only when this is `auto_file`. |
| `original_path` | The source to copy from. |
| `destination` | The Doc subfolder, as a relative path, for example `Doc/Technical`. |
| `proposed_filename` | The new name, for example `GEO_2024_LFS_AR-Main.pdf`. |
| `original_filename` | Used only in the error message when a row has no destination or no proposed name. |

The certainty, the type code and the per-row blocking conditions are not read here. They shaped `recommended_action` earlier, and filing trusts that one field.

**Important note: the source file is deleted only after the copy has landed and its hash matches.** For a short moment the document exists twice, and the run needs the free disk space for that.

This buys a clean rule about what a failure can cost. There is no point in the sequence where the original is gone and the new copy is unproven. A crash, a full disk or a bad byte leaves the survey folder with the original still in it.

It costs a batch that stops half done. Some documents are filed under their new names, one is still in place, and the rest were never tried. That is deliberate. A person reads the audit log, sees where the run stopped, and reruns it. The alternative, undoing the moves that already succeeded, means moving verified files a second time to recover from a copy we already know went wrong.

## The provenance ReadMe

The GFFS contract fixes three things about it: one exact filename, one home
in `Doc/Technical`, and "never renamed and never prefixed". It is the one
file that breaks the naming pattern.

So the run treats it as settled rather than classified. No model call is
spent on it, because its name identifies it outright and a paid call would
buy an answer that is thrown away. It keeps its own name, it is exempt from
the name check that every other document must pass, and it is filed into
`Doc/Technical`, which is created if it does not exist.

Where it is decides what happens:

| Where it sits | What happens |
|---|---|
| `Doc/Technical` | nothing, it is home |
| the top of `Doc` | moved to `Doc/Technical` |
| `Doc/Questionnaires` | moved to `Doc/Technical` |
| nowhere in `Doc` | `readme_missing`, and the batch blocks |

Only the last one blocks. A ReadMe in the wrong folder is not missing: it
exists and only has to move. Blocking on it used to stop every other
document in the survey as well, and sent a person off to write a file the
folder already had.

When the ReadMe is missing and a person is at the keyboard (no `--live`,
no `--no-ask`), the **ReadMe writer** comes right after the screen: "Write
the ReadMe now? I ask three short questions. (y / Enter)". It asks the
classification (OFFICIAL_USE or CONFIDENTIAL), the data access (datalibweb,
official website or other) and an optional text. The code (OUO or CONF)
follows from the classification, and the date is today. The writer fills the
template `Environment Prepping/Where is this data from - ReadMe.txt` line by
line, shows the whole file, and writes it only after a yes to "Write this
file?". Enter, a no or a closed keyboard writes nothing, and the batch stays
blocked. An existing file is never overwritten. After the write, the run
reads the survey again (from the cache), shows the screen again and goes on
with the filing. The log holds the consent and a `provenance_readme_written`
entry. No model is called (`doc_check.offer_readme`, added 2026-10-09).

`Doc/Questionnaires` is the one place intake looks outside the top of `Doc`,
and only for this file. Without a record of it there, nothing downstream
could move it, so it would sit in the wrong folder being reported forever.

## Which documents can be read, and in what language

The reader opens `.pdf`, `.txt`, `.csv`, `.dcf`, `.xlsx`, `.xlsm`, `.xls`
and `.docx`, and through `doc_readers.py` also `.xml`, `.tsv`, `.md`,
`.html`, `.htm`, `.asc`, `.rtf`, `.odt`, `.pptx`, `.json`, `.yaml`, `.yml`,
`.do`, `.ado`, `.dct`, `.sps` and `.sas`. A scanned PDF is rated
`image_scan`, which is NOT unreadable: the classifier is multimodal and
reads the pages themselves. Images (`.png`, `.jpg`, `.tif`) are not read,
because the doc check does not run OCR.

`.xls` is the pre-2007 Excel format and needs `xlrd`, because openpyxl
cannot open it. A statistics office that published in 2003 published `.xls`,
and every data dictionary and layout in the Thai LFS folders is one.

`.doc`, the pre-2007 Word format, is not read directly. Reading it needs a
converter this repo does not ship. Instead, before anything is rated, the
run OFFERS to convert it, and every other file whose conversion is
lossless enough to classify from and that does not read: a `.doc`, and a
damaged `.rtf` or `.odt`, become `.docx`.

    CONVERT 2 document(s) so they can be read, using textutil.

      Industry_code.doc  ==>  Industry_code.docx
      Occupation_Code.doc  ==>  Occupation_Code.docx

    Every original is kept. Nothing is overwritten.
      Type yes to convert them:

It runs before the rating on purpose: a document converted here is read and
classified in the same run, rather than reported unreadable and opened by
hand later. Every original is kept, nothing is overwritten, and a file whose
`.docx` already exists is not offered again.

The converter is whatever the machine has: `textutil`, which ships with
every macOS, or LibreOffice. When it has neither, and a Windows bank laptop
may well have neither, the run says so and names the files rather than
asking a question it cannot honour.

### Encoding

A document is not English by default. The decoder settles the encoding in
this order, in `readability.decode_text`:

1. A byte-order mark, which names the encoding outright.
2. UTF-8, which validates itself: bytes that decode as UTF-8 almost never
   mean anything else.
3. What `chardet` and `charset_normalizer` detect. Both are asked, because
   neither is right alone: on a Windows-1252 Spanish file
   `charset_normalizer` answers `utf_16_be`, and on a TIS-620 Thai file
   `chardet` answers TIS-620 while `charset_normalizer` answers `cp874`.
4. The common national code pages, Thai first, Western European last.

Every candidate is decoded strictly and checked before it is accepted, so a
wrong guess costs nothing. `latin-1` is LAST and is the reason the function
exists: it accepts every possible byte, so it can never fail. It used to sit
third, which meant a Thai questionnaire in TIS-620 was silently turned into
Latin gibberish, rated `machine_readable`, and sent to the classifier, which
was then paid to read nonsense. Nothing was flagged, because nothing had
failed.

Nothing forces an encoding and nothing passes `errors="ignore"` or
`errors="replace"`.

## The doc-check screen

`doc_check.py` is the screen for this whole process. It reads what the read
path already produced and prints it in one page, so a person can decide in a
few seconds whether harmonization can start.

It prints six blocks, in this order:

1. **The state.** One of `PROCEED`, `REVIEW`, `BLOCKED` or `NOT RUN`, then the
   reasons behind it.
2. **Five answers.** Is there a questionnaire, is the ReadMe where it belongs,
   do the folders follow the GLD structure, which classifier answered, and what
   earlier runs already did. The last one comes from the run log, below.
3. **The tally**, then one row per file that is not already filed correctly.
4. **The numbered notes**, one per thing that needs saying, numbered once
   across the whole screen.
5. **The proposed renames**, one table row per file.
6. **The report path.**

### The state words

`BLOCKED` is the contract's word, not this module's. It appears when, and only
when, a condition with the action `block_batch` fired, which is the same
condition that makes `blocking.halt` true. This module never invents a reason
to block.

A missing questionnaire is a **flag**, never a block and never a reason for
`REVIEW`. No contract makes the questionnaire mandatory; the ReadMe is the only
mandatory file. Blocking a survey because a questionnaire is absent would refuse
to file a perfectly good report and leave no code in the audit log to explain
why. Some surveys have no questionnaire, and the agents then decide where to
look: a codebook, a data layout or the dataset labels. So a doc check with no
questionnaire can say `PROCEED`, also when `Doc` holds no filed document at all.
The questionnaire line of the screen still says `NONE`. When no questionnaire
is found, the note names the files that may carry the same information, such as
a codebook or a report that could hold the instrument as an annex. That is a
list of places to look, decided by type alone. No contract says a codebook
contains a questionnaire, and this module does not claim it does. An image-scan
questionnaire, and a questionnaire that a person waived, are flags too and never
a reason: the agents read a scanned page as an image, from the attached PDF. The
questionnaire line keeps its note and its color. A questionnaire file that needs
a person still counts in "file(s) need a person", as every such file does.

A folder name that does not parse is `REVIEW`, not `BLOCKED`, because the
contract gives `survey_identifier_unparseable` the action
`route_to_human_review`.

### The proposed renames table

Under the file table, one row per file that has a proposed name:

| Column | Holds |
|---|---|
| `file now` | the name as delivered |
| `proposed name` | the name it would get, WITHOUT the folder |
| `dup` | the letter of the set that wants the same name, or empty |

The folder is already the `dest` column of the table above. Repeating it here
made the widest column in the run twice as wide for no new fact.

The `dup` column is empty on almost every run, which is the point of having it.
A letter means two or more documents were proposed for one name, which the
contract calls `duplicate_proposed_filename` and blocks the whole batch for.
The letter turns "something collided" into "THESE two collided". Sets are
lettered A, B, C in the order they first appear.

The sets are grouped by the proposed name, not read off the blocking codes.
A colliding row is never an auto-file row, so grouping by action would leave
the column empty on exactly the runs it exists for. For the same reason the
table is printed when the batch is BLOCKED as well, under the line saying
nothing will be filed.

The same name in two different folders is not a collision. Filing is per
folder, so neither would overwrite the other.

### The columns

| Column | Holds |
|---|---|
| `file` | the file name as delivered |
| `type` | the document type, as its filename prefix without the hyphen |
| `dest` | `Q` for Doc/Questionnaires, `T` for Doc/Technical, `?` when the run set none |
| `read` | `MR` machine readable, `IS` image scan, `PA` partial, `EN` encrypted, `CO` corrupted, `UN` unsupported, `EM` empty |
| `action` | `AF` file it, `HR` a person decides, `BL` blocks the batch |
| `note` | the number of the note that says why |

A code may repeat across columns. `MR` is a monthly report under `type` and
machine readable under `read`; `Q` is a questionnaire under `type` and
Doc/Questionnaires under `dest`. Those are different fields, the legend names
every code that appeared, and shortening either one would make it stop matching
the filename prefix it comes from.

`dest` comes from the row's own destination, never from the type. The taxonomy
sets a default per type, the run may resolve another, and the file goes where
the row says.

An `AF` row carries no note. It is being filed, the rename line says where, and
a note repeating what the file is would bury the rows that need reading.

### What it never claims

Readability is rated for the files intake opened, which are the files at the
top of `Doc`. A file already filed in a subfolder shows no readability, because
none was taken. The classifier line says `fixture` when the answers were canned,
so a dry run is never read as a real one.

### The approval

The screen lists the proposed actions and then asks one question per
action, after the agent question. A clean run with nothing to propose
never stops for a keystroke. A closed input is a no at every prompt: a
scheduled run has no keyboard, and taking silence for consent would file
documents nobody approved. The details are under "The action plan" below.

### When the classifier does not run

A run that cannot classify still prints the three answers that cost
nothing: whether a questionnaire is already filed under a `Q-` name,
whether the ReadMe is in `Doc/Technical`, and whether the folders follow
the GLD structure. The state is `NOT RUN`, the classifier line names the
reason, and the tally counts the files still waiting rather than calling
the folder tidy. There is no table and no rename list, because nothing was
typed.

This matters most on the everyday failure. Without it, a sign-in error
printed one line about the gateway and nothing else, so a missing ReadMe
stayed hidden behind an unrelated problem. A missing `WB_TEAM_NAME` is one of
those reasons: the classifier line says to set it, and no model call is
made.

### Where the answer decides the filing

`run_full.py` reads, then shows the screen, then files. The seam between
reading and filing is `decide_live`, a callback `run_full()` calls with the
finished read-path result and before anything moves. Whatever it returns
becomes `live`. That ordering is the point: the screen shows what would
happen, the answer settles whether it does, and a refusal costs only the
reading because nothing has been touched.

| Command | Screen | Questions | Files |
|---|---|---|---|
| `run_full.py --doc-dir ...` | yes | one per action | each on its own typed yes |
| `run_full.py ... --live` | yes | none, consent was given up front | yes |
| `run_full.py ... --no-ask` | yes | none | never |

A blocked batch is never asked about. `screen_and_ask` does not force the
answer to no in that case, because `run_filing` already refuses to move
anything while `blocking_halt` is true, and that is the check that must
decide it. Forcing `live` off in the screen would record a halted live run as
a dry run, and its audit log would then say `filed` about files that never
moved.

### Running it

```bash
cd Codes/docreview
python3 -m pytest tests/test_doc_check.py -q
```

```bash
cd Codes/docreview
python3 run_full.py --doc-dir /path/to/SURVEY_V01_M/Doc --responses fixtures/responses.json
```

## The action plan

The screen leads with the issues and the solutions together: the state
line, the reasons under it, and then one numbered list of everything this
run proposes, BEFORE the detail table. The same list is written to
`proposed_actions.json` beside the other reports, and the doc-check agent
both reads AND executes it: its `apply_proposed_action` tool takes the
number, shows the sentence, waits for a typed yes, and runs the
mechanical kinds through the pipeline's own executor, so "do proposed
action 2" in the chat means action n=2 exactly as the person saw it. The file is rewritten by the final screen
too, so a settled action leaves the list instead of standing as a stale
offer.

```
Proposed actions for THA_2003_LFS-Q1 (3):

  1. Convert recode education.doc into recode education.docx. The
     original moves to Doc/Technical/Archive; the new file is read on the
     next check.
  2. Layout-Q3-46.xls holds the same bytes as Layout-Q1-46.xls.
     Layout-Q3-46.xls moves to Doc/Questionnaires/Archive.
  3. Rename Layout-Q1-46.xls to THA_2003_LFS-Q1_DataLayout-Provincial.xls
     and file it into Doc/Questionnaires.

Nothing is deleted and nothing is overwritten. Every action done is
written to the document log.
```

The first question after the list is not about the actions:

```
  Spawn the doc-check agent? (y/n):
```

A yes opens the doc-check agent over what the run just wrote. It answers
questions about the screen and can waive, rename, move and convert, each
behind its own typed yes; when it exits, the survey is read again (the
answers come from the cache) so the actions are judged against what is
there now. A no goes on to the actions.

The agent opens with its **next steps** (added 2026-10-29). Before any
model request, the chat prints one numbered list: each open proposed
action with the sentence of its question, and then each file that the
screen holds for a person with no proposed action. Code makes the list
for free, and doc-review writes it into `proposed_actions.json` as
`next_steps` just before the agent opens. An action keeps the number of
the screen. A finding takes the next free number, and it keeps that
number for the run. An action that comes later, for example the rename of
a file that the agent converted, takes a number after it. The list goes in
the order of the numbers, and `doc_check_screen.json` numbers the actions
the same way. A step that the disk already shows as settled is not on the
list.
At the year question, and after a failed action or filing, the list holds
only that finding. When the person then answers "a" to archive the year
file, the short question of the vertical screen has the number of that
step (`Archive 4? (y/n):`).

```
Next steps for THA_2003_LFS-Q1 (3 open):
  1. Convert recode education.doc into recode education.docx. The
     original moves to Doc/Technical/Archive; the new file is classified
     this session after its own billable yes, and otherwise waits for the
     next run.
  2. Rename Layout-Q1-46.xls to THA_2003_LFS-Q1_DataLayout-Provincial.xls
     and file it into Doc/Questionnaires.
  3. Decide on report_2001.pdf: document year mismatch. The cover says
     2001. Waive it, archive it, or ask me to read it.
```

The chat then sends one first message by itself, with the findings of
the screen and the steps, and the agent starts with the first step: what the
step is, why, what it will do, and a request for the person's yes. It
goes on to the next step until the list is done, and the person can type
a step number or a question at any time. This first message costs one
model request. When no step is open, the chat prints one line ("Nothing
is left to do for <survey>. You can ask about the documents.") and sends
nothing. After the chat closes, doc-review asks only the actions that are
still open.

Each action is then its own question:

```
[1/3] Convert recode education.doc into recode education.docx. ...
  Do this? (y/n):
```

A yes on a conversion or an archive step is done immediately, and the
outcome prints on the spot: a green `done:` line, or a bold red
`action cannot be done:` line with the reason, followed by the agent
question again, because the agent is the tool that can dig into why. A
yes on a rename is collected and filed at the end through the same filing
path as always. A no writes a `consent` entry with the declined sentence
to the document log; a yes needs no twin entry, because the action's own
record (`converted`, `archived`, `filed`) is its proof.

The order in the list is the order of execution: conversions, then
duplicate copies into the archive, then the ReadMe move, then the
renames, because a rename of the kept copy only makes sense once its
double is gone. The ReadMe move is its own step, not a rename: the name
is fixed, the destination is the contract's, and no judgment is
involved, so a halt that takes the renames off the plan leaves this
offer standing.

After the actions, the screen prints again, so a file that was `HR`
before the person settled it reads as `AF` (or `WA`, see below) now,
instead of the person scrolling up to a stale table. The state recorded
in the log is this final one, which is the state the harmonization-prep
gate reads.

### Waivers: the WA action

A finding a person has looked at and accepted is different from one
nobody has seen. The waive tool (in the readiness chat agent) records the
decision in `metadata/waivers.json` with the file's hash and the reason,
for example: this document mismatch is fine because the questionnaire is
reused from the previous wave. On the next screen the file shows `WA`
(waived by a person) instead of `HR`, with the reason in its note, and it
stops holding the survey in review. The waiver is bound to the file's
bytes: change the file and the waiver is void. `WA` only ever downgrades
`HR`; a blocked file stays blocked, because a block is the contract
speaking, not a judgment call.

A byte-identical duplicate no longer dead-ends the batch. When duplicates
are the ONLY thing halting it, a yes on the archive step moves the copies,
the survey is read again through the same path as always (the answers come
from the cache), the halt is gone, and the keeper is renamed and filed in
the same run. A batch halted by anything else is still offered its cleanup actions,
but never a rename, because filing would refuse it and a yes bought with a
promise the run cannot keep teaches people to stop reading the question.

The re-read files only the renames the person approved, one by one. A
freshly converted document is classified on the re-read but filed on a
later run, because it was never on the list the person said yes to.

## Converting what nobody can read

One rule for every legacy Office format: if the pipeline cannot read the
file and an Office app could, the upgrade is offered. A `.doc` becomes
`.docx` (nothing here reads it); a `.rtf`, `.odt` or `.xls` is offered only
when THAT file does not read, because a healthy one reads fine and Office
opens files the Python readers cannot; a `.ppt` becomes a `.pdf`, because a
PDF goes to the model whole, while a `.pptx` sends only its text. Empty and
encrypted files are never offered: no app fills an empty file or knows a
password the person did not give.

The converter is chosen per format, best first: `textutil` (every macOS,
Word family only), LibreOffice's `soffice` (everything), and **Microsoft
Office**, which is what a bank Windows laptop actually has. Office is
driven three possible ways: the Python tool `office_convert.py` through
pywin32 (open the file in the app that owns it, save the modern copy,
close; no shell, so no shell policy can touch it), then `cscript` with
VBScript, then PowerShell (Word family only).

The action plan offers a conversion ONLY when a converter for that
file's format exists. It once proposed two `.doc` conversions on a machine with none, the
person paid a yes, and both steps failed without a word on screen. Now the
step never reaches the plan on such a machine, every executed action prints
its outcome (converted, archived, or FAILED with the reason), and a
confirmed conversion that fails is written to the document log as
`not_converted`, the same memory the data side keeps for its refusals.

## The run log

Every doc-review run appends to `doc_log.jsonl`, with `doc_log.md` rebuilt
from it beside it. The log lives in the folder `--metadata-dir` names; the
pipeline passes its metadata folder, so the doc log sits beside
`data_log.jsonl`, where the harmonization-prep gate reads both. A standalone
run without the flag keeps the log in `--out`. One line per decision or
change: the run itself, each document filed, each document left for a person,
a halt with its blocking codes, and each proposed action a person declined.

The log also holds what used to go silent: the answer to the agent question
(both ways, because an agent session leaves no action record to prove a
yes), every change the agent itself makes (rename, move, convert, archive,
folder, split, merge, each as `person via chat`), a recorded waiver and a
waiver that voids because the file changed, a filing that failed and the
files the failure left unattempted (`not_filed`), an archive move that
could not happen (`not_archived`), and the pre-read conversion and archive
declines. A decision with no entry is a decision the next reader cannot
see, and the disk cannot hold a decline at all.

JSON Lines and not one JSON array. Appending a line is a single write, so two
sessions on the same survey cannot lose each other's entries. A damaged line
costs one entry instead of the file. `doc_log.md` is never edited by hand.

Paths are stored as the survey sees them, `Doc/Technical/report.pdf` and not an
absolute path, so the log reads the same on any machine.

### What the screen reads back

**The disk is the truth. The log is the memory of intent.** Where the two
disagree the disk wins, and the screen says the log expected otherwise. A log
that can make a check skip real work is a log that can hide a regression.

That rule leaves the log three jobs, and each is something the disk cannot do:

1. **A person's answer.** A survey where somebody declined the filing looks
   exactly like a survey nobody has opened. The screen says so on the next run.
2. **How long a file has been stuck.** `empty.pdf` needing a person on run 1
   and on run 6 reads the same on screen both times. The log turns that into
   "3 runs now, first on 2026-09-04". This is context for the reader and NEVER
   permission to go quiet: the file is still flagged, at the same severity.
3. **What a file used to be called.** Once `annual report 2024.docx` becomes
   `GEO_2024_LFS_AR-Main.docx`, the old name is on no disk anywhere.

A fourth line appears when the two sources disagree: a filing the log claims
and the disk does not have. Somebody restored a backup or moved a file by hand.
The file counts as unfiled, because the disk is right.

### What the log deliberately does not do

**It does not save a billable model call.** There is a purpose-built answer
cache for that (`classifier_config.CacheSettings`), and `run_readiness` already
switches it on for every doc-review step. See "The answer cache" below. Two
caches with two keys and two invalidation rules means the wrong one wins sooner
or later.

**It does not prevent duplicate filing**, because nothing has to. A filed
document is no longer at the top of `Doc`, so the intake never offers it again.
The disk already solved this.

**It cannot see a run that died.** Entries are written when the run finishes,
so a run that crashed halfway leaves no line at all. The filing report remains
the record of what moved.

## The answer cache

A document that has not changed is never paid for twice. `run_readiness` writes
`cache.responses_path` into the `live_config.yaml` it generates for every
doc-review step, so the cache is ON for the normal command. The answers land in
`classifier_answers.json` inside the survey's own work folder. Running
`run_full.py` by hand with a config that omits that key leaves the cache off,
and every run then re-pays for the whole folder with no warning.

### What the key is made of

    file hash | model id | prompt version | page policy | contracts fingerprint

The file hash is over the file's BYTES, not its name. That is the whole point.
Somebody can edit a report and save it under the same name; a cache keyed by
name would hand back the answer about the old version and nobody would know.

The contracts fingerprint is a sha256 over `contracts.raw`. The taxonomy, the
destinations, the languages, the blocking codes and the output schema are all
rendered into the prompt at call time, so they are part of the question.
`prompt_version` is pinned to `classifier_prompt.txt` alone and does not move
when a contract changes. Without the fingerprint, adding a document type and
re-running served every document the answer it gave under the OLD taxonomy.
A contracts change now re-asks every document once, which is correct: the
rulebook changed, so the old answers answer a different question.

### What is never sent

An unreadable file carries nothing to read. The provenance ReadMe is identified
by its one fixed name and always belongs in Doc/Technical, so `classify.py`
answers it directly. `needs_the_model()` is the single condition for both, and
it is used BOTH to build the packets and to count what the run will cost. They
used to be two separate conditions and they drifted: the ReadMe was counted as
free while being sent, paid for, and its answer thrown away unread.

The count is taken before the packets are built, so the cost guard can refuse an
expensive run for free. It can therefore over-state, because a file under the
40-character minimum is readable, is counted, and then yields no packet.
Over-stating is safe. Under-stating would be a bill nobody agreed to, and
`test_cache_wiring.py` holds that line.

### Answers already paid for always reach disk

`prefetch` saves the cache in a `finally`. The handlers around the calls catch
`Exception`, and `KeyboardInterrupt` is a `BaseException`, so Ctrl-C used to walk
straight past the flush: a batch of twenty cost twenty calls, kept none of them,
and the next run paid again.

## Converting a document nobody can read, and archiving the original

A `.doc`, `.rtf` or `.odt` cannot be read by this pipeline. Before anything is
rated, the run offers to convert them, so a document converted here is read and
classified in the same run instead of being reported unreadable and opened by
hand later.

**Two questions, not one.** Writing a new `.docx` beside an old `.doc` changes
nothing that was already there. Creating a folder inside the survey's `Doc` and
moving delivered files into it is a different thing, and it gets its own typed
yes.

1. *Convert these documents?* On a yes, each one is converted. The output goes
   to a temporary folder and is moved into place only once it exists, so a
   converter that fails halfway leaves nothing at the name the reader was
   promised.
2. *Create `Doc/Technical/Archive` and move the originals into it?* On a yes,
   the folder is created and each original is moved. On a no the originals stay
   at the top of `Doc`, where they will keep being reported as unreadable.

Nothing is deleted and nothing is overwritten. An original whose name is
already taken in the archive takes a numbered archive name, such as
`report1.doc`, then `report2.doc` (the owner, 2026-10-07: "for an old copy
just rename it to oldcopy.pdf to oldcopy1.pdf"). A name that ends in a digit
before the extension takes an underscore: `report_2023.doc` becomes
`report_2023_1.doc` (the owner, 2026-10-07: "Yes _1.pdf works"). The older
file does not change. Every archive step of the plan does the same, the
screen and the log name the new name, and `back` moves the file back under
its own name.

**Where an archive move goes.** An Archive folder sits directly inside the
folder of the files it holds (the owner, 2026-10-04: "It should be permitted to
do that for Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It
should not create the Archive in Data or Doc top folders"). A copy of a document
filed in `Doc/Technical` or `Doc/Questionnaires` goes to the Archive of that
folder. Of two unfiled copies, the spare goes to the Archive of the destination
of the kept copy, or to `Doc/Technical/Archive` when the keep has none. The
original of a conversion, and a document archived for its year, sit at the top
of `Doc`, so their folder is not known yet and they go to
`Doc/Technical/Archive` (the owner chose "Doc/Technical/Archive"). Each archive
step carries its folder in `archive_folder` in `proposed_actions.json`, and a
step that names any other folder is refused at act time. No step creates a new
`Doc/Archive`.

**On the folder contract.** `gffs_folder_schema.yaml` names
`Doc/Questionnaires/Archive` and `Doc/Technical/Archive` in
`fixed_folder_names` and leaves them out of `doc_filing_destinations`. They are
created only on a typed yes, and nothing is ever filed into them. No check reads
them, and the promotion into `_A_GLD` leaves them behind. The folder check
counts the files of each archive on a line of its own and does not hold the
survey in review for it. An old `Doc/Archive` at the top of `Doc` is listed in
`legacy_archive_folders`: the folder check counts it the same way, and nothing
moves into or out of it.

**A lowercase `archive` folder still counts.** A survey can hold
`Doc/Technical/archive`, or an old `Doc/archive` from before the name took its
capital A. The pipeline moves files into the lowercase folder of a subfolder and
never makes a second one beside it. The folder check adds one note that asks a
person to rename the folder. The note is not a review reason.

**All of it is logged**, at the moment it happens rather than at the end of the
run: the file is already changed on disk by then, and a run that dies before its
summary must not lose the note about it. The log records the conversion, the
folder creation and each move. In `doc_log.md` a converted-then-archived file is
ONE row, `codes.doc -> codes.docx, the original is in Doc/Technical/Archive`,
because two
rows for one file read as two files.
