# Workplan: AI-Assisted Review, Classification, Renaming, and Placement of Survey Documentation

## 1. Purpose

Develop an AI-assisted process for reviewing documentation deposited into a survey's `Doc` folder, classifying each file, proposing a standardized filename and destination, and either:

- automatically renaming and placing the files when confidence and validation requirements are met; or
- producing a review table and alerting a human when intervention is required.

The process must comply with the existing **GLD Folder and File System — Structure and Naming Convention** and the associated rules for the `Doc` folder.

---

## 2. Expected Outcome

For every unassigned file placed directly in a survey's `Doc` folder, the process should return a table with at least the following columns:

| Column | Description |
|---|---|
| `current_file_name` | Name of the file as deposited |
| `proposed_file_name` | Standardized filename proposed by the process |
| `destination_folder` | `Doc/Questionnaires` or `Doc/Technical` |
| `confidence_score` | Confidence that the proposed classification, name, and destination are correct |

The internal AI output should contain additional structured fields and evidence so that the final decision is auditable and can be validated programmatically.

---

## 3. Existing GFFS Rules to Treat as Fixed

The delegated work should build on the current GFFS specification rather than redesign it.

### 3.1 Survey folder structure

Each survey has a top-level survey folder:

```text
CCC_YYYY_SurveyName
```

Example:

```text
ARM_2014_LFS
```

Inside the survey folder, there is one master data folder and one or more harmonized data folders.

### 3.2 Master folder

The master folder follows:

```text
CCC_YYYY_SurveyName_V##_M
```

and contains:

```text
Data/
  Original/
  Stata/
Doc/
  Questionnaires/
  Technical/
Programs/
```

### 3.3 Harmonized folder

The harmonized folder follows:

```text
CCC_YYYY_SurveyName_V##_M_V##_A_GLD
```

and contains:

```text
Data/
  Harmonized/
  Additional Data/
Doc/
  Questionnaires/
  Technical/
Programs/
Work/
```

### 3.4 Relationship between master and harmonized `Doc`

The `Doc/Questionnaires` and `Doc/Technical` folders in a harmonized folder are copies of the corresponding folders in the master folder.

The process must therefore:

- apply the same naming and validation rules to both;
- identify whether it is operating on a master or harmonized folder;
- flag when the corresponding `Doc` copy is out of sync; and
- define how approved changes are propagated between the master and harmonized copies.

The master `Doc` should normally be treated as the authoritative source unless a different rule is explicitly agreed.

### 3.5 Location of unassigned files

Unassigned documentation files are deposited directly into:

```text
Doc/
```

They are not placed in a separate staging folder.

The process should scan only files located directly in `Doc` and should not reclassify files already located inside:

```text
Doc/Questionnaires/
Doc/Technical/
```

unless it is running a separate validation mode.

### 3.6 Survey identifier

The survey identifier must be taken from the survey folder one level above the master or harmonized version folder.

The identifier is:

```text
CCC_YYYY_SurveyName
```

The process must not infer this identifier independently from each document.

### 3.7 General document filename

All documentation files, except the fixed ReadMe, follow:

```text
CCC_YYYY_SurveyName_Further-Details.ext
```

The original extension must be preserved.

### 3.8 Destination rules

A file belongs in `Questionnaires` when it:

- is an actual questionnaire;
- directly describes questionnaire design or survey flow;
- documents skip logic;
- maps questions or questionnaire concepts to variables; or
- is necessary to understand how the questionnaire relates to the data.

A file belongs in `Technical` when it:

- presents survey results;
- describes methodology, sampling, fieldwork, or implementation;
- provides classifications used by the survey;
- supports general understanding of the survey but not question or variable flow; or
- falls into the controlled `Other` category.

### 3.9 Mandatory ReadMe

Every `Doc/Technical` folder must contain exactly one file named:

```text
Where is this data from - ReadMe.txt
```

The process must:

- verify that it exists;
- flag it if it is missing;
- never rename it;
- never add the normal survey prefix to it; and
- check the equivalent master or harmonized copy for consistency.

---

# 4. Scope of Delegated Work

The work should produce the following six components:

1. document classification taxonomy;
2. descriptor and filename-generation rules;
3. structured AI output schema;
4. classification prompt or agent instructions;
5. deterministic validation and file-operation workflow; and
6. tests using representative survey documentation.

Implementation should begin only after the taxonomy, naming rules, and output schema have been reviewed.

---

# Workstream 1: Build the Document Taxonomy

## 5. Objective

Create a controlled taxonomy covering approximately 90 percent of the documentation normally received with a survey.

The taxonomy should be deliberately small and operational. It should not attempt to encode every possible document subtype.

Documents outside the standard taxonomy should be handled through a controlled `Other` category.

## 6. Taxonomy structure

Create a taxonomy table with these fields:

| Field | Purpose |
|---|---|
| `type_code` | Stable machine-readable identifier |
| `filename_prefix` | Controlled prefix used in the filename |
| `destination` | `Questionnaires` or `Technical` |
| `definition` | Precise description of the document type |
| `include_when` | Positive evidence supporting the classification |
| `exclude_when` | Evidence indicating another type |
| `possible_differentiators` | Attributes that may distinguish files of the same type |
| `multilingual_aliases` | Common titles and terms in relevant languages |
| `valid_examples` | Examples of documents that belong to the type |
| `invalid_examples` | Examples that appear similar but should not be assigned |
| `filename_examples` | Valid filenames produced from the type |

## 7. Initial taxonomy

The following should be used as the first draft.

### 7.1 `Questionnaires`

| Type code | Filename prefix | Definition |
|---|---|---|
| `questionnaire` | `Q-` | Actual survey instrument containing respondent questions, response options, interviewer wording, or routing |
| `data_layout` | `DataLayout-` | Document showing how questionnaire concepts or items map to data records or variables |
| `skip_logic` | `SkipLogic-` | Document primarily describing questionnaire routing, skip patterns, or flow |
| `variable_map` | `VariableMap-` | Mapping between questions, concepts, variables, labels, or values |
| `questionnaire_support` | `QSupport-` or another agreed prefix | Other file directly necessary to understand questionnaire design or variable flow |

The work should test whether `data_layout` and `variable_map` are reliably distinguishable. If not, merge them.

### 7.2 `Technical`

| Type code | Filename prefix | Definition |
|---|---|---|
| `annual_report` | `AR-` | Annual analytical or statistical report |
| `quarterly_report` | `QR-` | Quarterly analytical or statistical report |
| `monthly_report` | `MR-` | Monthly analytical or statistical report |
| `report` | `Report-` | Report with no clear annual, quarterly, or monthly frequency |
| `methodology` | `Methodology-` | General survey methodology or design documentation |
| `sampling` | `Sampling-` | Sampling frame, sample design, weighting, stratification, or related documentation |
| `manual` | `Manual-` | Enumerator, interviewer, supervisor, fieldwork, editing, or processing manual |
| `codebook` | `Codebook-` | Variable descriptions, labels, formats, universes, and metadata not primarily organized as question-to-variable flow |
| `isic_classification` | `ISIC-R#-` | ISIC-based industry classification |
| `industry_classification` | `Ind-Class-` | Non-ISIC industry classification |
| `isco_classification` | `ISCO-YYYY-` | ISCO-based occupation classification |
| `occupation_classification` | `Occ-Class-` | Non-ISCO occupation classification |
| `subnational_classification` | `Subnat-Class-` | Geographic or administrative classification |
| `other` | `Other-` | Readable and understood survey documentation outside the standard taxonomy |

## 8. Classification boundaries

For every taxonomy type, document how it differs from neighboring types.

At minimum, resolve:

- questionnaire versus interviewer or enumerator manual;
- questionnaire support versus technical documentation;
- data layout versus codebook;
- variable map versus codebook;
- methodology versus sampling documentation;
- methodology report versus analytical findings report;
- generic report versus annual, quarterly, or monthly report;
- ISIC versus non-ISIC industry classification;
- ISCO versus non-ISCO occupation classification;
- `Other` versus `Unknown`;
- `Unknown` versus `Unreadable`.

The aim is to make the classification reproducible across different users, countries, surveys, and languages.

## 9. `Other`, `Unknown`, and `Unreadable`

These must be separate outcomes.

### 9.1 `Other`

Use when:

- the file is readable;
- its purpose is understood;
- it is relevant survey documentation; and
- it does not match any standard taxonomy type.

Files should be numbered deterministically:

```text
ETH_2022_LFS_Other-01.pdf
ETH_2022_LFS_Other-02.xlsx
```

`Other` can have a high confidence score.

### 9.2 `Unknown`

Use when:

- the file is readable or partly readable;
- its purpose cannot be determined reliably; or
- two or more classifications remain similarly plausible.

`Unknown` must always require human review.

It must not be automatically renamed or moved.

### 9.3 `Unreadable`

Use when:

- the file is corrupted;
- the file is encrypted and cannot be opened;
- the format is unsupported;
- the file is empty; or
- no meaningful content can be extracted or interpreted.

`Unreadable` must receive an operational confidence score of zero.

## 10. Deliverables for Workstream 1

Produce:

```text
Document_Classification_Taxonomy.md
document_taxonomy.yaml
```

The Markdown file is for review. The YAML file is the machine-readable source used by the agent.

---

# Workstream 2: Define Descriptor and Filename Rules

## 11. Objective

Convert the free-form `[Further-Details]` segment into a constrained and reproducible process.

The AI should classify the file and return structured components. Deterministic code should construct the final filename.

## 12. Filename construction

The final filename should be assembled as:

```text
survey_identifier + "_" + filename_prefix + descriptor + extension
```

Example:

```text
ETH_2022_LFS_Q-Household.pdf
```

The AI should not be allowed to return an unrestricted final filename without also returning the structured components used to construct it.

## 13. Descriptor rules

Apply the following hierarchy:

1. Use the controlled taxonomy prefix.
2. Use a descriptor only when required by the naming convention or needed to distinguish files.
3. Prefer a descriptor explicitly stated in the document title.
4. Remove words already represented by the type prefix.
5. Use controlled English labels for common concepts.
6. Do not include every module or topic appearing in a document.
7. Do not add detail merely because it is available.
8. Avoid abbreviations unless they are official survey terms.
9. Normalize spaces and punctuation consistently.
10. Keep descriptors concise.
11. Add language only when otherwise equivalent files differ by language.
12. Use numbering only where no meaningful semantic distinction is available.

## 14. Questionnaire naming

### 14.1 One questionnaire

When there is one actual questionnaire in the batch, use:

```text
CCC_YYYY_SurveyName_Q-Main.ext
```

Example:

```text
ETH_2022_LFS_Q-Main.pdf
```

### 14.2 Multiple questionnaires

When more than one questionnaire exists, use the narrowest useful distinction:

```text
ETH_2022_LFS_Q-Household.pdf
ETH_2022_LFS_Q-Individual.pdf
```

or:

```text
ETH_2022_LFS_Q-Employment.pdf
ETH_2022_LFS_Q-Income.pdf
```

Do not enumerate all modules contained in a single questionnaire.

### 14.3 Language

Add a language differentiator only when otherwise equivalent versions exist in more than one language:

```text
ETH_2022_LFS_Q-Household-EN.pdf
ETH_2022_LFS_Q-Household-AM.pdf
```

Language is not included when there is only one version.

## 15. Technical-document naming

Use the taxonomy prefix and a concise descriptor:

```text
ETH_2022_LFS_AR-MainFindings.pdf
ETH_2022_LFS_Methodology-Main.pdf
ETH_2022_LFS_Manual-Enumerator.pdf
ETH_2022_LFS_Sampling-Design.pdf
ETH_2022_LFS_Codebook-Main.xlsx
```

Where the technical prefix already fully identifies the document and there is only one such file, define a consistent default descriptor such as `Main`.

This default should be agreed separately for each type or replaced by a rule allowing the prefix to stand alone.

## 16. Collision-resolution hierarchy

Final filenames must be unique within their destination folder.

When two files would receive the same name, apply this hierarchy:

1. document subtype or respondent scope;
2. subject or module, when genuinely distinct;
3. explicit document title distinction;
4. language;
5. edition or part number explicitly stated in the document;
6. sequential numbering.

Sequential numbering should use zero-padded values:

```text
Other-01
Other-02
```

Numbering must be assigned after sorting the original filenames consistently so that repeated runs produce the same result.

## 17. Character validation

Resolve and document the inconsistency between:

```text
[A-Za-z0-9-]
```

and ISIC revision identifiers containing a decimal point, such as:

```text
ISIC-R3.1-
```

Recommended rule:

- permit periods only within recognized classification version identifiers; and
- retain `[A-Za-z0-9-]` elsewhere in `[Further-Details]`.

## 18. Deliverables for Workstream 2

Produce:

```text
Filename_Construction_Rules.md
filename_rules.yaml
```

---

# Workstream 3: Define the Structured AI Output

## 19. Objective

Create a machine-readable output that separates classification from filename construction and retains evidence for review.

## 20. Required internal fields

For each file, return at least:

```json
{
  "current_file_name": "original_name.pdf",
  "readability_status": "readable",
  "survey_identifier": "ETH_2022_LFS",
  "source_context": "master",
  "destination": "Questionnaires",
  "document_type": "questionnaire",
  "filename_prefix": "Q-",
  "descriptor_candidate": "Household",
  "language": "en",
  "is_language_suffix_required": false,
  "confidence": {
    "readability": 1.0,
    "destination": 0.99,
    "document_type": 0.98,
    "descriptor": 0.94,
    "language": 0.99
  },
  "evidence": [
    {
      "location": "page 1",
      "finding": "The title identifies the document as the household questionnaire."
    },
    {
      "location": "pages 2-40",
      "finding": "The document contains numbered respondent questions, response options, and skip instructions."
    }
  ],
  "alternative_classification": null,
  "review_reason": null
}
```

## 21. Batch-level output

The AI output must be generated for the full batch rather than independently finalizing each file.

The batch output should include:

```json
{
  "batch": {
    "survey_identifier": "ETH_2022_LFS",
    "version_folder": "ETH_2022_LFS_V01_M",
    "folder_context": "master",
    "counterpart_doc_path": "path-to-harmonized-copy-if-applicable",
    "mandatory_readme_present": true
  },
  "files": []
}
```

## 22. User-facing review table

After deterministic filename construction and validation, produce:

| Current file name | Proposed file name | Destination folder | Confidence | Status | Review reason |
|---|---|---|---:|---|---|

The first four columns are mandatory. The last two are strongly recommended.

## 23. Confidence calculation

The operational confidence should be the minimum confidence among fields that affect the actual file operation:

```text
minimum(
  destination confidence,
  document type confidence,
  descriptor confidence if used,
  language confidence if used
)
```

Do not use a simple average, because a high score in one field must not conceal uncertainty in another field that changes the filename or destination.

## 24. Deliverables for Workstream 3

Produce:

```text
ai_classification_output.schema.json
AI_Output_Specification.md
```

The JSON Schema should reject missing required fields and invalid enum values.

---

# Workstream 4: Write the Agent Instructions

## 25. Objective

Write a prompt or agent specification that instructs the AI to apply the taxonomy consistently and to return only schema-valid structured output.

## 26. Required agent behavior

The agent must:

1. use the survey identifier supplied from folder context;
2. never change the supplied survey identifier;
3. read the full file where technically possible;
4. identify whether the file is readable;
5. classify the destination before assigning a document type;
6. use only document types defined in the taxonomy;
7. use `Other`, `Unknown`, and `Unreadable` according to their definitions;
8. return evidence supporting its classification;
9. identify plausible alternatives where ambiguity remains;
10. avoid inventing details not supported by the file;
11. detect document language;
12. avoid adding language to the filename unless batch comparison requires it;
13. avoid finalizing differentiators until the full batch has been considered;
14. preserve the original extension;
15. never rename the mandatory ReadMe;
16. flag a missing mandatory ReadMe;
17. identify whether the process is operating in a master or harmonized folder; and
18. flag counterpart `Doc` folders that require synchronization.

## 27. Multilingual handling

The taxonomy should use canonical English output labels, while classification should support documents in different languages.

For each recurring type, maintain:

- known translated titles;
- common synonyms;
- positive semantic signals;
- negative signals; and
- examples from representative surveys.

The agent must classify by document function, not solely by recognizing an English title.

## 28. Deliverables for Workstream 4

Produce:

```text
Doc_Classification_Agent_Instructions.md
```

and, where relevant:

```text
doc_classification_prompt.txt
```

---

# Workstream 5: Build the Deterministic Workflow

## 29. Objective

Implement the non-AI logic needed to inventory files, extract context, construct filenames, validate results, move files, and maintain synchronization.

## 30. Processing sequence

The workflow should follow this order:

1. identify the current `Doc` folder;
2. determine whether it belongs to a master or harmonized folder;
3. locate the survey folder and extract `CCC_YYYY_SurveyName`;
4. inventory files located directly inside `Doc`;
5. ignore the `Questionnaires` and `Technical` subfolders during classification mode;
6. verify the mandatory ReadMe in `Technical`;
7. extract content from each unassigned file;
8. assign readability status;
9. send the full batch and taxonomy to the AI;
10. validate the AI output against the JSON Schema;
11. group files by proposed destination and document type;
12. determine whether descriptors are required;
13. determine whether language suffixes are required;
14. resolve filename collisions;
15. construct final filenames deterministically;
16. calculate operational confidence;
17. run all blocking validations;
18. produce the review table;
19. automatically process files only when all rules pass;
20. copy or move files to the target folder;
21. update or flag the counterpart master or harmonized `Doc`;
22. save an audit log.

## 31. File-reading support

The process should support, at minimum:

- PDF;
- DOC and DOCX;
- XLS and XLSX;
- XML;
- TXT;
- CSV; and
- common image-based scans.

For each file, record whether it is:

- machine-readable;
- readable as an image or scan;
- partially readable;
- encrypted;
- corrupted;
- unsupported; or
- empty.

Image interpretation or OCR should be used only where ordinary text extraction is unavailable.

## 32. Automatic-processing rule

Automatic renaming and placement should occur only when:

- every unassigned file is readable;
- every file has a valid destination;
- every file has a valid taxonomy type;
- every filename-affecting field meets the agreed confidence threshold;
- every proposed filename passes validation;
- no proposed filenames collide;
- no target file would be overwritten;
- the survey identifier was parsed successfully;
- the mandatory ReadMe is present;
- no file is classified as `Unknown`;
- no file has unresolved competing classifications; and
- the master/harmonized synchronization action is valid.

The initial proposed threshold is:

```text
0.90
```

The threshold should be configurable.

## 33. Blocking conditions

Block automatic processing regardless of confidence when:

- a file is unreadable;
- a file is classified as `Unknown`;
- the survey identifier cannot be parsed;
- the AI output fails schema validation;
- two files receive the same proposed filename;
- a target filename already exists;
- the proposed destination is outside `Questionnaires` or `Technical`;
- the mandatory ReadMe would be renamed;
- the mandatory ReadMe is missing;
- a file appears unrelated to the survey;
- a file contains several distinct documents that may need splitting;
- a required descriptor cannot be determined;
- master and harmonized versions conflict in a way that could overwrite a valid file.

## 34. Safe file operations

The implementation must:

- never overwrite an existing file automatically;
- preserve the original extension;
- preserve the original file until the operation completes successfully;
- use a reversible operation where possible;
- create an action manifest before moving or copying files;
- stop the batch if a file operation fails;
- record every attempted and completed action.

A dry-run mode must be available.

## 35. Master and harmonized synchronization

Define and implement an explicit synchronization policy.

Recommended approach:

1. treat the master `Doc` as authoritative;
2. classify and approve new files in the master folder;
3. copy approved results to each corresponding harmonized `Doc`;
4. compare hashes or equivalent file signatures;
5. flag differences instead of overwriting non-identical existing files;
6. never delete counterpart files automatically;
7. report harmonized folders that could not be updated.

The delegated worker should confirm that this policy is operationally appropriate before implementation.

## 36. Audit outputs

Every run should create:

```text
doc_review_YYYYMMDD_HHMMSS.csv
doc_review_YYYYMMDD_HHMMSS.json
doc_actions_YYYYMMDD_HHMMSS.log
```

The audit record should include:

- source path;
- original filename;
- file hash;
- readability status;
- assigned destination;
- assigned document type;
- descriptor;
- language;
- proposed filename;
- component confidence scores;
- operational confidence;
- supporting evidence;
- alternative classification;
- review reason;
- action taken;
- final path;
- synchronization status;
- errors or warnings.

## 37. Deliverables for Workstream 5

Produce implementation code for:

- folder-context parser;
- file inventory;
- content extraction;
- AI request assembly;
- schema validation;
- filename construction;
- confidence calculation;
- duplicate detection;
- ReadMe validation;
- dry-run reporting;
- file operations;
- master/harmonized synchronization;
- audit logging.

The language and runtime should follow the technical environment of the wider GLD AI agent project.

---

# Workstream 6: Testing and Validation

## 38. Objective

Test the workflow on representative documents before enabling automatic file operations.

## 39. Test dataset

Create a controlled test set containing:

- one survey with one questionnaire;
- one survey with several questionnaire instruments;
- equivalent questionnaires in multiple languages;
- a data layout;
- a variable map;
- a skip-logic document;
- annual, quarterly, and generic reports;
- methodology and sampling documents;
- enumerator and supervisor manuals;
- codebooks;
- ISIC and national industry classifications;
- ISCO and national occupation classifications;
- subnational classifications;
- several `Other` files;
- an ambiguous file;
- an unreadable or corrupted file;
- a duplicate-name scenario;
- a missing-ReadMe scenario;
- conflicting master and harmonized copies.

Representative examples should include multiple countries and languages.

## 40. Unit tests

At minimum, test:

- parsing `CCC_YYYY_SurveyName`;
- identifying master versus harmonized folder;
- extracting the survey identifier from both structures;
- preserving file extensions;
- controlled prefix generation;
- descriptor normalization;
- language suffix logic;
- deterministic `Other` numbering;
- duplicate detection;
- existing-file protection;
- mandatory ReadMe handling;
- confidence aggregation;
- schema validation;
- synchronization rules.

## 41. Evaluation measures

Report:

- destination accuracy;
- document-type accuracy;
- filename accuracy;
- proportion auto-approved;
- proportion sent to review;
- false auto-approval rate;
- unreadable-file detection rate;
- duplicate detection rate;
- consistency across repeated runs;
- consistency across languages;
- synchronization success rate.

The most important metric is the false auto-approval rate. The process should prefer review over confidently performing an incorrect file operation.

## 42. Acceptance criteria

The first production-ready version should meet these conditions:

1. all outputs validate against the agreed schema;
2. repeated runs on the same batch produce identical proposed filenames;
3. no test overwrites an existing file;
4. all unreadable and ambiguous files are routed to review;
5. all missing ReadMe cases are detected;
6. all duplicate filename cases are blocked;
7. all approved filenames comply with the GFFS convention;
8. language suffixes appear only when needed for differentiation;
9. `Other` numbering is deterministic;
10. master and harmonized copy differences are reported;
11. every automatic action has a complete audit trail;
12. human reviewers can understand why each classification was proposed.

---

# 43. Proposed Order of Work

## Phase 1 — Policy

1. review the existing GFFS naming convention;
2. build the initial taxonomy;
3. resolve classification boundaries;
4. agree the additional prefixes;
5. define descriptor rules;
6. define `Other`, `Unknown`, and `Unreadable`;
7. agree master/harmonized synchronization policy.

## Phase 2 — Schemas and Instructions

1. create the machine-readable taxonomy;
2. create filename rules;
3. create the AI output JSON Schema;
4. write the agent instructions;
5. prepare example inputs and expected outputs.

## Phase 3 — Prototype

1. build folder parsing and inventory;
2. build document extraction;
3. connect the AI classification step;
4. build batch-level filename resolution;
5. generate dry-run review tables;
6. implement validation and logging.

## Phase 4 — Testing

1. assemble representative test files;
2. run manual ground-truth classification;
3. compare AI outputs with ground truth;
4. revise taxonomy and instructions;
5. test master/harmonized synchronization;
6. confirm deterministic behavior.

## Phase 5 — Controlled Deployment

1. run in dry-run mode only;
2. require human approval for every batch;
3. review errors and taxonomy gaps;
4. enable automatic processing only after acceptance criteria are met;
5. retain a configuration option to disable automatic file operations.

---

# 44. Questions the Delegate Should Resolve

The delegated worker should return recommendations on the following points before final implementation:

1. Should `DataLayout` and `VariableMap` remain separate types?
2. What prefix should be used for questionnaire-support documents not covered by the initial list?
3. Should technical prefixes such as `Methodology-`, `Sampling-`, `Manual-`, `Codebook-`, and `Report-` be added formally to the GFFS convention?
4. Can a technical prefix stand alone, or must it always be followed by a descriptor such as `Main`?
5. Should decimal points be permitted only in recognized version identifiers such as `ISIC-R3.1-`?
6. Is the master `Doc` always authoritative?
7. Should approved files be copied automatically to all harmonized folders, or merely flagged for synchronization?
8. What should happen when an unassigned file is deposited in a harmonized `Doc` rather than the master `Doc`?
9. Should a compound PDF containing several distinct documents always require review?
10. Which languages should be represented in the first multilingual alias set?

---

# 45. Final Deliverables

The completed delegated package should include:

```text
Document_Classification_Taxonomy.md
document_taxonomy.yaml

Filename_Construction_Rules.md
filename_rules.yaml

AI_Output_Specification.md
ai_classification_output.schema.json

Doc_Classification_Agent_Instructions.md
doc_classification_prompt.txt

Implementation source code
Unit tests
Test fixtures
Dry-run example outputs
Evaluation report
README.md
```

The `README.md` should explain:

- prerequisites;
- configuration;
- supported file types;
- how to run in dry-run mode;
- how to review results;
- how to enable automatic processing;
- how synchronization works;
- where audit logs are stored;
- known limitations.

---

# 46. Definition of Done

The work is complete when a user can deposit unassigned documentation files directly into a valid GFFS `Doc` folder and run one command that:

1. identifies the survey and folder context;
2. reads and classifies every unassigned file;
3. verifies the mandatory ReadMe;
4. proposes valid, unique filenames;
5. produces a review table with confidence and evidence;
6. blocks unsafe or ambiguous operations;
7. renames and places files when authorized;
8. synchronizes or flags the corresponding master or harmonized `Doc`;
9. preserves the original files safely; and
10. creates a complete audit record.
