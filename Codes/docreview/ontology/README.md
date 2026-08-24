# Docreview ontology v0.1

This ontology gives `docreview` a shared way to describe survey documentation. It separates the things in a survey package from the records created while reviewing them.

The model is deliberately small. Its main job is to represent files that contain several documents, documents that appear in several files, and the evidence and decisions that connect classification to filing.

## Two layers

### Core domain

The core domain describes what exists:

- a `SurveyRound` is a particular survey for a particular reference period;
- a `SurveyPackage` is one folder or package presented to intake;
- a `File` is one digital file in that package;
- a `Document` is one independently meaningful work;
- a `DocumentOccurrence` records where one Document appears in one File.

These are the only core objects in v0.1.

### Workflow and provenance

Workflow records describe what `docreview` observed, assessed, proposed, decided, or performed. They include manifests, immutable intake observations, readability assessments, handover coverage, classification candidates, policy findings, review decisions, and filing activities.

Keeping the two layers separate prevents a temporary model answer from becoming a fact about a confirmed Document.

## Core objects

### SurveyRound

A `SurveyRound` is one survey conducted for one reference period, for example the 2024 Georgia Labour Force Survey.

**Identity:** `survey_round_id` is a stable system ID. A survey identifier such as `GEO_2024_LFS` is a business identifier, not the system ID.

Typical attributes include country, reference year, survey name, and survey identifier.

**Cardinality:**

- one SurveyRound has zero or more SurveyPackages;
- one SurveyPackage resolves to zero or one SurveyRound.

### SurveyPackage

A `SurveyPackage` is the folder or package that intake actually sees. Master and harmonized copies are separate packages even when they represent the same SurveyRound.

**Identity:** `package_id` identifies the package independently of its folder name or path.

Typical attributes include observed root path, folder name, and package context (`master`, `harmonized`, or `unknown`). Package context belongs here, not on SurveyRound.

A malformed folder identifier does not prevent intake. The SurveyPackage still exists, but its SurveyRound link remains unresolved and a PolicyFinding can require review.

**Cardinality:**

- one SurveyPackage resolves to zero or one SurveyRound;
- one SurveyRound may have zero or more SurveyPackages;
- one SurveyPackage contains zero or more Files;
- each File belongs to exactly one SurveyPackage.

### File

A `File` is one digital file occurrence in a SurveyPackage. A file can be renamed or moved without becoming a new File.

**Identity:** `file_id` is assigned when the file is first recorded. Filename, path, and checksum are not its identity: names and paths can change, and two separate Files can contain identical bytes. A copy added as a new package entry receives a new `file_id`.

Typical current-state attributes include current name, current path, extension or media type, byte size, and SHA-256 checksum.

**Cardinality:**

- each File belongs to exactly one SurveyPackage;
- one File has zero or more DocumentOccurrences;
- an unreadable File may have no confirmed DocumentOccurrence.

### Document

A `Document` is an independently meaningful work, such as a household questionnaire, an annual report, or an ISIC code list. It is not the File that carries it.

**Identity:** `document_id` is assigned when the Document is confirmed. Title, filename, and genre are descriptive and do not define identity.

A Document may have a stated title and a separate descriptive label. When no title is printed, `title` remains empty and a label such as `Questionnaire embedded in Annual Report` may identify it for reviewers.

A confirmed Document contains no classification workflow state. Certainty, assessment outcome, candidate disposition, findings, and approval belong to workflow records.

**Cardinality:**

- one confirmed Document has one or more DocumentOccurrences;
- one Document may occur in several Files, including different formats or exact copies.

### DocumentOccurrence

A `DocumentOccurrence` connects exactly one Document to exactly one File and records where that Document appears in that File.

**Identity:** `occurrence_id` identifies this particular File-Document relationship.

Typical attributes include one or more page, sheet, or section locators; occurrence role; sequence; completeness; and boundary certainty. Multiple and overlapping locators are allowed. An embedded questionnaire can occupy pages that are also an appendix of the report.

**Cardinality:**

- each DocumentOccurrence belongs to exactly one File;
- each DocumentOccurrence represents exactly one Document;
- one File may carry zero or more DocumentOccurrences;
- one Document may have one or more DocumentOccurrences.

## Intake observations

An `IntakeManifest` is a workflow snapshot of one SurveyPackage. It contains zero or more immutable `ManifestEntry` child records.

Each ManifestEntry links to one File and preserves what intake observed: path, name, checksum, size, extension, and location role, such as `doc_root` (a loose file directly under `Doc`), `questionnaires`, or `technical`. These values do not change when the File is later renamed or moved. The File's current path may change; the ManifestEntry remains evidence of the intake state.

## The independent-document rule

Treat content as a separate Document when it has an identity and use of its own. Strong signs are that it:

- has its own title or clear beginning and end;
- can be cited, distributed, or used independently;
- serves a distinct documentary purpose;
- could be removed from the surrounding File and still make sense.

A methodology chapter inside a report is normally not a separate Document. The report can have both `publish results` and `explain methodology` as purposes.

A complete questionnaire reproduced in a report appendix normally is a separate Document. The File then carries a primary report occurrence and an embedded questionnaire occurrence. A short quotation or screenshot of a questionnaire is only part of the report.

When the boundary is uncertain, classification proposes a DocumentCandidate for review. It does not create a confirmed Document.

## Controlled concepts

Controlled concepts are agreed values used to describe core objects or workflow records. They are not additional core objects.

| Concept | What it describes | Example values |
|---|---|---|
| `genre` | What kind of Document it is | questionnaire, report, manual, methodology note, sampling note, codebook, data layout, questionnaire support, classification code list |
| `purpose` | What the Document is meant to do | collect responses, publish results, explain methodology, describe sampling, guide fieldwork, document variables, map questions to variables, define codes |
| `subject` | What the Document is about | sampling, weighting, industry, occupation, geography, fieldwork |
| `occurrence_role` | How a Document appears in a File | primary, embedded, attachment, unknown |
| `reporting_frequency` | The period represented by a report series | annual, quarterly, monthly |
| `classification_domain` | What a classification organizes | industry, occupation, subnational geography |
| `classification_standard` | Which classification system is used | ISIC, ISCO, national system, other |
| `classification_version` | Which edition of that standard is used | ISIC Rev. 4, ISCO-08 |
| `readability_status` | Result of assessing whether a File can be read | machine_readable, image_scan, partial, encrypted, corrupted, unsupported, empty |
| `representation_kind` | How File content was prepared for the classifier | native_pdf, converted_text, none |
| `certainty` | Confidence in an assessment or candidate | sure, review, not_applicable |
| `completeness` | Whether a candidate or occurrence appears complete | complete, incomplete, unknown |
| `destination_role` | Filing role proposed for a File | Questionnaires, Technical |
| `finding_code` | A standardized policy reason | file_unreadable, file_bundles_multiple_documents, target_filename_exists |
| `action` | A recommendation, approval, or workflow instruction | auto_file, needs_human, approve_filing, reject_filing, approve_split, reject_split, block_batch, no_action |

A Document can have more than one purpose or subject. Genre describes documentary form, while reporting frequency and classification details remain separate. Thus `annual_report` becomes genre `report` plus frequency `annual`; `industry_classification_isic` becomes genre `classification code list`, domain `industry`, standard `ISIC`, and a separate version.

Readability belongs to a ReadabilityAssessment of a File. It is not a genre. Likewise, `unknown`, `other`, and `unreadable` are outcomes or fallback values, not Document genres.

## Handover representation and coverage

The current `payload_kind` is not an object. It is an attribute of HandoverPacket, and its value `document` means a native PDF rather than a semantic Document. V0.1 recommends `representation_kind` with:

- `native_pdf`: PDF content is handed over as a PDF;
- `converted_text`: supported content is converted to bounded text;
- `none`: no content can be handed over.

Each HandoverPacket has a `Coverage` child record that says exactly what the classifier received:

- for PDFs: total pages and selected pages or page ranges;
- for workbooks: available and selected sheets, plus row and column ranges;
- for text: available and included character counts or ranges;
- for every representation: whether coverage is complete, partial, or unknown and whether content was truncated.

Coverage limits what classification may claim. Unseen content is not evidence that no additional Document exists.

## Classification and confirmation

A `ClassificationAssessment` records one classifier's result for a File or handover packet. Its `assessment_outcome` says whether classification succeeded, remained unknown, was not attempted, or failed validation.

A `DocumentCandidate` is a provisional claim within an assessment. It can propose a title, label, genre, purposes, subjects, locators, and occurrence role. Its workflow fields include `candidate_disposition`, certainty, completeness, and evidence. Uncertain candidates use certainty `review`; completeness may be `unknown`.

A candidate is not a confirmed Document. Confirmation preserves the candidate, links it to a new or existing Document, and creates the corresponding DocumentOccurrence link to the File. Rejection changes candidate disposition without creating either confirmed link.

## Workflow records

| Record | Role |
|---|---|
| `DocReviewRun` | Groups one execution and records separate classifier mode, filing mode, and configuration identity |
| `IntakeManifest` | Snapshots one SurveyPackage through immutable ManifestEntries |
| `ReadabilityAssessment` | Records a File's readability status and reason |
| `HandoverPacket` | Carries a representation of File content and a Coverage record |
| `ClassificationAssessment` | Records assessment outcome and zero or more DocumentCandidates |
| `FilingProposal` | Proposes a filename and destination role without moving a File |
| `SplitProposal` | Proposes boundaries and derived outputs without splitting a File |
| `PolicyFinding` | Records a policy condition, scope, finding code, and evidence |
| `ReviewDecision` | Separates a recommendation from an approval and links assessments, PolicyFindings, and proposals |
| `FilingActivity` | Records a simulated or actual filing attempt and its result |
| `SplitActivity` | Records an actual approved split attempt, including tool, hashes, outputs, and verification |

`DocReviewRun.classifier_mode` identifies how classification ran, such as fixture or live. `DocReviewRun.filing_mode` separately identifies whether filing was simulated or live. Configuration identity should include a stable configuration ID or digest and the relevant contract, prompt, and policy versions.

A FilingActivity may be simulated and must say so. A SplitActivity is created only when an approved split is actually attempted; a dry-run idea remains a SplitProposal. An attempted SplitActivity may succeed or fail, but it records the tool, source and output hashes, output Files, and verification result.

## Pipeline map

```mermaid
flowchart TD
    SR["SurveyRound"] -->|"0..* packages"| SP["SurveyPackage"]
    SP -->|"0..* files; each File has 1 package"| F["File"]
    F -->|"0..* occurrences"| O["DocumentOccurrence"]
    O -->|"exactly 1"| D["Confirmed Document"]

    RUN["DocReviewRun: classifier mode, filing mode, configuration"] --> M["intake.py: IntakeManifest"]
    M --> ME["immutable ManifestEntry"]
    ME -. "observed state of" .-> F
    F --> R["readability.py: ReadabilityAssessment"]
    R --> H["handover.py: HandoverPacket"]
    H --> CV["Coverage"]
    H --> C["classify.py: ClassificationAssessment"]
    C --> DC["DocumentCandidate"]
    DC -. "confirmation creates links" .-> O
    DC -. "confirmation creates or reuses" .-> D
    C --> A["assemble.py: FilingProposal or SplitProposal"]
    A --> P["blocking.py: PolicyFinding"]
    P --> X["decide.py / reviewer: ReviewDecision"]
    X --> V["review.py: review and audit views"]
    X --> G["filing.py: FilingActivity"]
    X --> S["approved actual attempt: SplitActivity"]
```

At a high level:

1. `intake.py` records a SurveyPackage and an IntakeManifest, even when SurveyRound resolution fails.
2. `readability.py` assesses each File.
3. `handover.py` prepares a bounded representation and records Coverage.
4. `classify.py` records an assessment outcome and zero or more DocumentCandidates.
5. `assemble.py` creates FilingProposals and, in future, SplitProposals.
6. `blocking.py` records PolicyFindings.
7. `decide.py` records a recommendation; a reviewer or policy process records approval or rejection.
8. `review.py` renders views; views are not core objects.
9. `filing.py` records simulated or actual filing. A future split executor creates SplitActivity only for an approved attempt.

## Non-goals for v0.1

V0.1 does not:

- define RDF, OWL, SHACL, database tables, or Python classes;
- replace current contracts or change pipeline behavior;
- finalize every controlled value or policy code;
- automatically decide every Document boundary;
- perform splitting or prescribe a splitting tool;
- identify Documents globally across unrelated survey rounds;
- treat a checksum match alone as proof of Document identity;
- make rendered review tables part of the core domain.

The competency questions in `COMPETENCY_QUESTIONS.md` are acceptance tests for this model.
