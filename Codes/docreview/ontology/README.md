# Docreview ontology

This folder defines the shared language for reviewing survey documentation.
The canonical source is `ontology.yaml`; this guide only explains the model.

## Model

```mermaid
flowchart LR
    SR["SurveyRound"] --> SP["SurveyPackage"]
    SP --> F["File"]
    F --> RC["DocumentReviewCase"]
    RC --> DC["DocumentCandidate"]
    DC -. "confirm" .-> D["Document"]
    DC -. "confirm" .-> O["DocumentOccurrence"]
    F --> O
    O --> D
```

### Documentary objects

| Object | Meaning |
|---|---|
| `SurveyRound` | One survey for one reference period |
| `SurveyPackage` | The master or harmonized folder intake sees |
| `File` | One concrete digital file in that package |
| `Document` | One independently meaningful work |
| `DocumentOccurrence` | Where a Document appears inside a File |

The middle object matters: one File can contain several Documents, and the
same Document can appear in several Files. Page ranges, embedded status, and
completeness therefore belong to `DocumentOccurrence`.

Create a separate Document when content can be identified and used on its own.
A methodology chapter is normally part of its report. A complete questionnaire
reproduced on pages 45-50 is normally a separate Document with an embedded
occurrence. If no title is printed, leave `stated_title` empty and use a
descriptive label; do not invent a title.

### Operational objects

`DocumentReviewCase` is the operational center. It records what happened when
one File was reviewed: readability, classifier representation and coverage,
findings, recommended action, and any filing or split plan.

`DocumentCandidate` is a provisional claim about content found in that File.
It becomes documentary truth only through the `confirm_candidate` action,
which links or creates a Document and creates its DocumentOccurrence.

## Actions And Functions

Actions represent decisions or controlled changes: review a File, confirm or
reject a candidate, route a case to a person, approve filing, or approve and
execute a split. Functions provide the computation behind those actions:
readability assessment, representation preparation, classification, policy
findings, and filing validation.

A proposed split is state on the review case. It does not alter the source
File. `execute_split` creates derived Files only after approval and preserves
their link to the source.

## Provenance Boundary

Pipeline traces such as `DocReviewRun`, `IntakeManifest`, `HandoverPacket`,
model calls, decisions, and execution logs stay in audit data. They are not
primary ontology objects unless operators later need to search, link, or act
on them directly.

The current `payload_kind` is one such technical field. In the ontology it is
represented by `DocumentReviewCase.representation_kind`:

| Current value | Ontology value |
|---|---|
| `document` | `native_pdf` |
| `text` | `converted_text` |
| `none` | `none` |

Coverage records what the classifier actually received. Partial coverage may
support a candidate, but it cannot prove that unseen pages contain no other
Document.

## Current Integration

Version 0.2 is still a design contract. It does not change the current Python
pipeline or output files. Migration should proceed behind compatibility
adapters: preserve current `type_code`, review rows, and audit records while
the internal model moves toward review cases, candidates, actions, and links.
