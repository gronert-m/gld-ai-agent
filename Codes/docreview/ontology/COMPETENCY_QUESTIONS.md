# Competency questions for ontology v0.1

Competency questions are practical questions the ontology must answer. They keep the model focused on `docreview` decisions rather than abstract completeness.

## Core questions

1. Which SurveyPackage did intake see, and was it resolved to a SurveyRound?
2. If the folder identifier was malformed, can the package and its Files still be recorded?
3. Which master or harmonized packages represent the same SurveyRound?
4. Which Files belong to a package?
5. What path, name, hash, and location role did each immutable ManifestEntry record at intake?
6. What is the File's current path, and how does it differ from the intake observation?
7. Which Documents are represented in a File, and where do they occur?
8. Is an occurrence primary, embedded, an attachment, or unknown?
9. Does one File contain more than one independently meaningful Document?
10. Does the same Document occur in more than one File, format, or package?
11. Are two Files distinct package entries even when their checksums match?
12. What genre, purposes, subjects, title, and descriptive label belong to a confirmed Document?
13. For a report, what is its reporting frequency?
14. For a classification code list, what are its domain, standard, and version?

## Assessment questions

15. Which classifier mode and configuration identity produced an assessment?
16. What readability assessment was made for a File, and why?
17. Was the handover representation `native_pdf`, `converted_text`, or `none`?
18. For a PDF, which pages or ranges were included out of the total pages?
19. For a workbook, which sheets and row or column ranges were included?
20. For text, which character count or range was included?
21. Was Coverage complete, partial, or unknown, and was content truncated?
22. What was the ClassificationAssessment's assessment outcome?
23. Which DocumentCandidates were proposed, with what disposition, certainty, completeness, locators, and evidence?
24. Can candidate certainty require review while completeness remains unknown?
25. Which confirmation created or reused a Document and created its DocumentOccurrence link?
26. Can the system distinguish "no additional document was found" from "unseen content was not assessed"?

## Decision and provenance questions

27. Which PolicyFindings were raised, at what scope, and from what evidence?
28. What FilingProposal or SplitProposal was considered?
29. What action was recommended, and what action was later approved or rejected?
30. Which assessments, PolicyFindings, and proposals support the ReviewDecision?
31. Which classifier mode, filing mode, and configuration identity governed the run?
32. Was a FilingActivity simulated or actual, and what was its result?
33. Was a split only proposed, or was an approved split actually attempted?
34. For a SplitActivity, which tool, source hash, outputs, output hashes, and verification result were recorded?

## Representative scenarios

### 1. Malformed package identifier

Intake receives a folder whose name cannot produce a survey identifier.

The ontology should still create a SurveyPackage, Files, an IntakeManifest, and immutable ManifestEntries. The package context may be `unknown`, its SurveyRound link is empty, and a PolicyFinding supports `needs_human` or `block_batch`. No invented SurveyRound is created.

### 2. Report containing a questionnaire

`report_with_questionnaire_inside.pdf` contains an annual report and a complete questionnaire on pages 45-50.

ClassificationAssessment should contain a primary report candidate and an embedded questionnaire candidate. The questionnaire locator is pages 45-50; its title comes from those pages when stated, otherwise its title remains empty and it receives a descriptive label. Candidate certainty may be `review`, and completeness may be `unknown`.

A `file_bundles_multiple_documents` PolicyFinding supports the recommendation `needs_human`. A reviewer may record `approve_split` or `reject_split`. A SplitProposal may exist before approval, but SplitActivity exists only if an approved split is actually attempted. Report and questionnaire locators may overlap because the questionnaire is also an appendix.

### 3. Methodology chapter within a report

An annual report includes a chapter called "Survey methodology," but the chapter has no independent cover, identity, or expected use.

The ontology should represent one Document, not two. Its genre is `report`; its purposes can include `publish results` and `explain methodology`; and its subjects can include `methodology`. The chapter heading is evidence, not a second DocumentOccurrence.

A complete, separately titled methodology paper reproduced as an appendix may instead become a second DocumentCandidate requiring review.

### 4. Duplicate realizations across packages

Master and harmonized SurveyPackages for the same SurveyRound contain the same household questionnaire as PDF and Word Files.

The ontology should represent two packages, two Files, one confirmed Document, and two DocumentOccurrences. If two package entries have identical bytes, they remain separate Files. Matching SHA-256 values support duplicate detection but do not replace File identity or prove Document identity alone.

### 5. Unreadable file

`encrypted.pdf` is present but cannot be opened.

The File and its ManifestEntry still exist. ReadabilityAssessment has status `encrypted`; HandoverPacket has representation kind `none`; ClassificationAssessment records an unreadable or not-attempted outcome; no content-based candidate is confirmed; and a `file_unreadable` PolicyFinding supports `needs_human`. Unreadable is not a Document genre.

### 6. Partial PDF coverage

A 100-page PDF is handed to the classifier using pages 1-5 and 100.

Coverage records 100 total pages, selected ranges 1-5 and 100, `partial`, and whether truncation occurred. Classification can propose candidates supported by those pages, but it cannot assert that pages 6-99 contain no embedded Documents. Certainty and candidate completeness may remain `unknown`, and the recommendation can be `needs_human`.

### 7. Partial workbook and text coverage

A workbook handover includes two of ten sheets and bounded row and column ranges. A text handover includes 40,000 of 90,000 characters.

Each HandoverPacket records its own Coverage using the correct unit. Neither packet may claim complete-file review. The assessment preserves the limitation instead of treating selected sheets or characters as the whole File.

### 8. Classification code list

`GEO_2024_LFS_isic_codes.pdf` contains an ISIC Revision 4 industry code list.

The confirmed Document has genre `classification code list`, purpose `define codes`, domain and subject `industry`, standard `ISIC`, and version `Revision 4`. It does not require the combined genre `industry_classification_isic`. Technical destination and filename prefix belong to FilingProposal and policy, not Document identity.

### 9. Candidate confirmation

A classifier proposes one questionnaire candidate with sufficient evidence.

ClassificationAssessment records the assessment outcome. DocumentCandidate records its disposition, certainty, completeness, and evidence. Confirmation preserves those workflow records, creates or reuses the confirmed Document, and creates a DocumentOccurrence linking that Document to the File. The confirmed Document does not inherit certainty, assessment outcome, or candidate disposition.

### 10. Recommendation, approval, and simulation

Policy recommends `auto_file`, and a reviewer or approval rule records `approve_filing`. ReviewDecision preserves both the recommendation and approval and links the assessment, PolicyFindings, and FilingProposal.

If the run's filing mode is simulated, FilingActivity records a simulation and no File current path changes. If filing is live, the activity records the attempted move and verification. Classifier mode is recorded separately and cannot be inferred from filing mode.

### 11. Split proposal versus SplitActivity

A reviewer approves separating a report and embedded questionnaire.

SplitProposal records boundaries, proposed outputs, and rationale. ReviewDecision records recommendation `needs_human` and approval `approve_split`. SplitActivity is created only when the approved operation is actually attempted, and records the tool, source hash, output Files and hashes, and verification or failure. A simulated preview remains a proposal and does not create SplitActivity.

### 12. File moved after intake

Intake records a loose File under `Doc/`. A later approved filing moves it to `Technical`.

The File's current path and location role change after the actual FilingActivity. The original ManifestEntry remains unchanged, preserving the name, path, hash, and `doc_root` location role observed at intake.

## Acceptance check

A future schema passes v0.1 when it can answer every question above while preserving these distinctions:

- SurveyRound is not SurveyPackage;
- package resolution may remain unknown;
- File current state is not the immutable intake observation;
- File is not Document;
- DocumentOccurrence is not Document;
- DocumentCandidate is not confirmed Document;
- confirmed Document has no classification workflow state;
- representation kind is not documentary meaning;
- recommendation is not approval;
- simulated filing is not an actual move;
- SplitProposal is not SplitActivity;
- partial Coverage is not evidence that unseen content is absent.
