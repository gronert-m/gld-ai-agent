# Ontology v0.1 migration map

## Purpose

This document maps the current file-oriented `docreview` records to ontology
v0.1 without changing current filing behavior. The ontology must keep five
different kinds of information separate:

1. **Core entities and relations** describe the survey materials themselves.
2. **Workflow/provenance records** describe what a review run observed,
   proposed, decided, or did.
3. **Controlled vocabulary values** come from versioned lists.
4. **Plain attributes** are literals that describe one entity or record.
5. **Derived views and policy outputs** are reproducible results, not canonical
   facts. Review rows, proposed names, destinations, and run summaries belong
   here.

The current pipeline assumes one classification per file. Ontology v0.1 must
instead support a file containing more than one independently meaningful
document, while preserving the existing one-row-per-file interface during the
migration.

## Ontology v0.1

### Core entities

| Entity | Meaning | Key relations and attributes |
| --- | --- | --- |
| `SurveyRound` | One resolved survey for one reference year | `survey_identifier`, country, year, and survey name |
| `SurveyPackage` | One concrete master or harmonized package presented to the workflow | `package_id`, root path, package role (`master` or `harmonized`), version context; optionally `represents SurveyRound` |
| `File` | One file occurrence in a SurveyPackage | `file_id`, current name and path, SHA-256, size, and media type/extension; `belongs_to SurveyPackage` |
| `Document` | One independently meaningful intellectual document | stated title, supplied label, language, stated year; relations to genre, purpose, subject, frequency, and standard |
| `DocumentOccurrence` | The presence of a Document in a File | `occurs_in File`, `realizes Document`, locator, order, and occurrence role such as `primary` or `embedded` |

The core identity chain is `SurveyRound <- SurveyPackage -> File`. A package
can exist without a resolved SurveyRound, which preserves malformed intake as
reviewable data instead of inventing survey identity. Master/harmonized is a
package attribute, not an attribute of the SurveyRound or File.

`File` and `Document` are deliberately different. A report with a
questionnaire on pages 45-50 is one file, two documents, and two occurrences.
The questionnaire's title belongs to the Document; pages 45-50 and `embedded`
belong to its DocumentOccurrence. A checksum is a content fingerprint, not a
file identifier: two deposited files may have the same bytes and still be two
File entities.

A confirmed `Document` has no classification state. Classification outcomes
belong to `ClassificationAssessment`, and the lifecycle of an unconfirmed
proposal belongs to `DocumentCandidate`. An accepted candidate may link to the
resulting Document and DocumentOccurrence; those links do not copy assessment
state onto the confirmed Document.

### Controlled vocabularies

Use stable codes for `DocumentGenre`, `DocumentPurpose`, `DocumentSubject`,
`OccurrenceRole`, `ReportingFrequency`, `ClassificationDomain`,
`ClassificationStandard`, `Language`, `ReadabilityStatus`,
`RepresentationKind`, `Certainty`, `FindingCode`, `FindingAction`,
`AssessmentOutcome`, `CandidateDisposition`, `CandidateCompleteness`,
`DecisionAction`, `ApprovalStatus`, `VerificationStatus`, and `LocationRole`.
The vocabulary terms are not new per-file objects.

The current `type_code` must be decomposed rather than copied into
`DocumentGenre`:

| Current `type_code` | Ontology v0.1 interpretation |
| --- | --- |
| `questionnaire`, `data_layout`, `methodology`, `sampling`, `manual`, `codebook` | Corresponding genre; add purpose and subject where evidence supports them |
| `questionnaire_support` | Legacy broad genre initially; later refine with purpose or a narrower support-material genre |
| `annual_report`, `quarterly_report`, `monthly_report` | genre `report` plus reporting frequency `annual`, `quarterly`, or `monthly` |
| `industry_classification_isic` | genre `classification_code_list`, domain `industry`, standard `ISIC` |
| `industry_classification_other` | genre `classification_code_list`, domain `industry`, standard unknown or national |
| `occupation_classification_isco` | genre `classification_code_list`, domain `occupation`, standard `ISCO` |
| `occupation_classification_other` | genre `classification_code_list`, domain `occupation`, standard unknown or national |
| `subnational_classification` | genre `classification_code_list`, domain `subnational_geography` |
| `other` | `assessment_outcome: unmapped`; it is not a genre |
| `unknown` | `assessment_outcome: unknown`; it is not a genre |
| `unreadable` | `assessment_outcome: not_assessed`; no genre assertion |

Filename prefixes, destinations, `auto_file_risk`, and `auto_file: never` remain
versioned filing-policy rules keyed by legacy type or ontology concepts. They
are not intrinsic properties of a genre.

### Workflow and provenance records

| Record | Purpose |
| --- | --- |
| `DocReviewRun` | Identity, time, separate `classifier_mode` and `filing_mode`, configuration digest, contract bundle, inputs, outputs, and final status |
| `IntakeManifest` | Intake snapshot containing immutable ManifestEntries |
| `ManifestEntry` | Immutable original observation of one File: path, name, hash, size/format, and location role |
| `ReadabilityAssessment` | Time- and tool-specific readability judgment about a File |
| `HandoverPacket` | Temporary content representation with format-aware Coverage and preparation-policy identity |
| `Coverage` | Format-specific account of which pages, characters, sheets, rows, or columns were represented, with completeness and truncation state |
| `ClassificationAssessment` | Provider/schema process result with `assessment_outcome`, evidence, and alternatives |
| `DocumentCandidate` | Proposed documentary identity and occurrences, with candidate certainty, uncertain fields, completeness, and disposition |
| `FilingProposal` | Proposed name and destination produced under a named policy version |
| `PolicyFinding` | One occurrence of a finding code, with scope, trigger, action, evidence, and policy version |
| `ReviewDecision` | Recommendation and separate approval state, rationale, actor identity, time, and typed links to assessments, findings, and proposals |
| `FilingActivity` | Planned or attempted file operation with execution mode and verification status |
| `SplitProposal` | Proposed file split and candidate-to-output plan; no execution implied |
| `SplitActivity` | Actual approved split attempt with decision, tool/version, execution time, output hashes, and verification |
| `ModelInvocation` | Provider/model request, attempts, usage, cache provenance, and errors when detailed audit is retained |

Markdown, CSV, audit-log files, and response caches are generated artifacts.
Their content may serialize workflow records, but the serialization is not a
second source of canonical facts.

## Current-to-v0.1 map

### `intake.py`

**`FileRecord`** maps to an immutable `ManifestEntry`, not directly to mutable
File state. The entry links to a `File` and preserves exactly what intake first
observed: `observed_path`, `observed_name`, `observed_sha256`,
`observed_size_bytes`, `observed_extension`, and `location_role` (`doc_root`,
`questionnaires`, `technical`, or `other`). `is_readme` identifies the
provenance ReadMe independently of its location. Add a `file_id` that distinguishes duplicate file
occurrences; do not use SHA-256 alone as identity. Later renames and moves update
the File's current location without rewriting the ManifestEntry.

**`IntakeManifest`** remains a workflow snapshot owned by a `SurveyPackage`.
The package is created even when folder parsing fails. `survey_id` links that
package to a `SurveyRound` only when resolved; `survey_identifier_ok` is an
intake validation result that can derive a `survey_identifier_unparseable`
PolicyFinding. `folder_context` becomes the package's controlled `package_context`
(`master`, `harmonized`, or `unknown`). `files` is the current loose-file worklist projected
from ManifestEntries. `subfolder_files` remains a compatibility view, but v0.1
must create ManifestEntries for those files too instead of retaining names
only. `readme_present` is derived from entries and their location roles.

### `readability.py`

`rate()` should create a `ReadabilityAssessment` about a File. Its result
is a `ReadabilityStatus` value. `unreadable` is derived from the versioned
status contract, not stored as a permanent property of the file. Record the
assessor/tool version when reproducibility requires it. Keep the current status
codes unchanged in v0.1; separately resolve that `partial` is allowed by the
contract but is not currently emitted by the implementation.

### `handover.py`

The packet is a workflow artifact linked to the source File, ManifestEntry,
ReadabilityAssessment, run, and preparation policy. `current_file_name`,
`extension`, `file_path`, `file_hash`, and `file_size` are compatibility copies
of File/ManifestEntry attributes, not new facts. `survey_identifier`,
`survey_identifier_determined`, `folder_context`/`source_context`, and
`folder_year` reference or derive from SurveyPackage, its optional SurveyRound,
and intake state.

**`payload_kind` is not an entity and does not describe document genre.** Rename
the ontology-facing attribute to `representation_kind` with values:

| Legacy value | v0.1 value |
| --- | --- |
| `document` | `native_pdf` |
| `text` | `converted_text` |
| `none` | `none` |

Keep `payload_kind` as a compatibility alias at provider boundaries. `content`
is ephemeral packet content. `buildable` and `unbuildable_reason` are packet
outcomes. `digest` is a plain integrity/identity attribute of this prepared
representation.

**Page selection and truncation must be represented by format-aware
`Coverage`.** PDF coverage records total pages and selected pages; converted
text records source characters when known and emitted characters; workbook
coverage records total/selected sheets and the row/column bounds applied per
sheet. Every Coverage has `completeness: complete | partial | none | unknown`, a
`truncated` flag, and reasons/notes. Unknown source totals must produce
`unknown`, not a false claim of completeness.

The HandoverPacket also records its preparation-policy version. The run's
configuration digest identifies the effective page and converter settings.
`PagePolicy` and `ConverterSettings` supply those values but are not documentary entities.
Selected pages and converted-text limits do not alter the File or create a new
canonical Document. Classification assessments point to the exact packet and
Coverage used, because omitted content may hide an embedded document.

### `classify.py`

**`ClassifyResult`** becomes a `ClassificationAssessment` about a source File
and contains zero or more DocumentCandidates. The assessment records the call,
schema, and overall interpretability result in `assessment_outcome`; it does not
place classification state on a confirmed Document. Use at least
`classified`, `unmapped`, `unknown`, `not_assessed`, and `invalid` as
assessment outcomes.

Each DocumentCandidate carries its own `certainty`, `uncertain_fields`, and
`completeness: complete | incomplete | unknown`. It also has
`candidate_disposition: proposed | accepted | rejected`. An accepted candidate
can link to the resulting Document and DocumentOccurrence after review. Until
acceptance it remains a proposal only.
The current fields divide as follows:

| Field | v0.1 treatment |
| --- | --- |
| `file_name` | compatibility reference to File; replace internally with `file_id` |
| `readability_status`, `unreadable` | reference to/derivation from ReadabilityAssessment |
| `schema_valid` | assessment validation result; false maps to `assessment_outcome: invalid` |
| `survey_identifier`, `survey_identifier_determined` | optional SurveyRound reference and package/intake validation result |
| `type_code` | controlled legacy projection; decompose into candidate concepts and assessment outcome |
| `language`, `document_year_stated` | proposed attributes on each DocumentCandidate |
| `classification_version` | proposed candidate standard/version concept; preserve its formatted filename token separately |
| `certainty`, `uncertain_fields` | compatibility aliases for the sole candidate's values; candidate-level in v0.1 |
| `evidence` | Evidence records linked to candidate assertions and Coverage locators |
| `alternative_classification`, `review_reason` | assessment alternatives and rationale |
| `blocking_flags` | legacy FindingCode values; materialize each as a PolicyFinding later |
| `handover_skipped`, `handover_reason` | packet/provider outcome; normally `assessment_outcome: not_assessed` |

**`descriptor` and `destination` are proposals, not canonical Document facts.**
The descriptor is a naming component of a FilingProposal. Destination is a
policy output selecting a DestinationRole. A model may propose either, but assemble
and policy validation determine the effective value.

Legacy `other` maps to `assessment_outcome: unmapped`, not a Document genre or
Document classification state. It may still carry a candidate whose genre is
unset and whose filing details are proposed under legacy policy. Legacy
`unknown` maps to `unknown`; `unreadable` maps to `not_assessed`. During
compatibility, retain all three in `legacy_type_code` and reconstruct the
existing `ClassifyResult` view.

### `assemble.py`

`build_name()`, language suffix application, `Other-##` assignment,
`resolve_destination()`, and the final-name maps produce a `FilingProposal`.
The proposed filename, descriptor, destination, prefix, language suffix, and
Other sequence are derived policy outputs with the policy version recorded.

`CheckResult` is a validation record attached to the proposal.
`well_formed`, `ext_preserved`, `destination_allowed`, `all_pass`, collision
groups, and existing-target comparisons are derived checks, not attributes of
the Document or File.

### `blocking.py`

Each blocking code and action is a controlled vocabulary term. Each time a
condition fires, create a `PolicyFinding` with subject, scope (`file` or
`batch`), trigger, code, resolved action, detector, and contract version.

**`BlockingResult`** remains an aggregate workflow view. `per_file`, `batch`,
and `batch_triggers` project PolicyFindings into the current interface. `halt`
is derived from the findings' contract-controlled actions. Model-returned
`blocking_flags` are proposed findings; deterministic checks confirm or add
findings without changing the meaning of the code.

### `decide.py`

`decide()` should create a `ReviewDecision` with separate fields for
`recommendation` and `approval_status`. `auto_file` and `needs_human` are
recommendation values; they do not mean a human approved the operation. The
current automated path records `approval_status: not_required` only where
policy explicitly authorizes automatic filing, otherwise `pending`. A later
human action records `approved`, `rejected`, or `modified` without overwriting
the original recommendation.

The decision carries typed links such as `assessment_ids`, `finding_ids`, and
`proposal_ids`, plus actor identity (`actor_type`, stable `actor_id` or system
component), rationale, policy version, and decision time. It is derived from
proposal validation, PolicyFindings, candidate certainty, and versioned risk
policy; it is not a property of a Document. `batch_status` is a derived run
view.

Preserve the distinction between a per-file recommendation and a batch halt:
an otherwise clean file can still have `auto_file` as its recommendation while
the run-level filing activity is prevented.

### `review.py`

**Review rows are derived views.** They flatten File,
ClassificationAssessment, FilingProposal, PolicyFindings, and ReviewDecision
into the existing one-row-per-file contract. They must remain reproducible but
must not become canonical records. In particular, `type`, `destination`,
`certainty`, `blocking_conditions`, and `recommended_action` retain their
different sources.

`RenderResult.markdown` and `.csv` are serializations. `audit_entries` are
provisional provenance events: preserve their append-only semantics and link
them to `DocReviewRun`, File, decision, proposal, and contract bundle.
The batch-stop entry is a run-scoped event rather than a synthetic Document.

### `filing.py`

**`FilingReport`** is an aggregate workflow view. Each item in `records` should
be a `FilingActivity` linked to its ReviewDecision and FilingProposal.
`from`/`to`, names, and execution mode are activity attributes. Use
`verification_status: not_performed | passed | failed`; source and target hashes
are optional. This represents current dry-run records honestly: mode is
`dry_run`, verification is `not_performed`, hashes are absent, and no File state
changes. In live mode, only a passed verification updates the File's current
location/name. Keep `verified: true | false | null` as a compatibility
projection. `failed` describes a failed activity, `not_attempted` derives from
planned work skipped after failure, and `halted` is a run-level policy result.

Unperformed split work is always a `SplitProposal`. Create a `SplitActivity`
only when an approved attempt actually starts. It must link the approving
ReviewDecision and source File, identify the tool and version, record execution
time, link each output File with its hash, and record verification status and
failure details. A successful verified activity may then link accepted
candidates to the resulting Documents and DocumentOccurrences. Proposal alone
never implies execution or new Files.

### `run_read_path.py` and `run_full.py`

`ReadPathResult` and the dictionary returned by `run_full()` are application
return bundles. `rows`, `summary`, counts, banner values, `batch_stop`, and
output paths are derived views or run metrics. Canonical references should use
`file_id`; filename-keyed maps remain compatibility indexes.

Create one `DocReviewRun` for the orchestration. Record `classifier_mode`
(`fixture` or `live`) and `filing_mode` (`dry_run` or `live`) separately, as the
code already does, plus a deterministic `configuration_digest` even when
defaults rather than a config file are used. Link the run to its SurveyPackage,
manifest, assessments, packets/Coverage, proposals, findings, decisions,
rendered artifacts, model telemetry, and filing/split activities.
`build_audit()` should serialize final events instead of making patched
dictionaries the source of truth; until then its current patching behavior
stays unchanged.

### `model_adapter.py` and `response_provider.py`

`Usage`, `Attempt`, `CallOutcome`, `AdapterResult`, call-budget state, provider
telemetry, model ID, prompt version, latency, errors, and truncation are
workflow/provenance for a `ModelInvocation`. They are not properties of a
Document. The unparseable sentinel and schema-repair outcomes are validation
results. Provider identity may be recorded as an agent or controlled mode.

Fixture/live providers are execution strategies. `_CacheEntry`, response-cache
keys, cache hits, circuit-breaker state, and prefetch maps are operational
records or metrics, never canonical classification. A cached answer must retain
the packet/policy/model/prompt identity needed to establish which evidence it
was based on.

### `classifier_config.py` and `contracts.py`

`ClassifierConfig` and its nested settings are a versioned configuration
artifact referenced by DocReviewRun and ModelInvocation. Page settings also
identify the HandoverPacket preparation policy. Config paths and hashes are
plain provenance attributes. Canonically serialize effective defaults and
overrides to produce the DocReviewRun `configuration_digest`; a missing config
file must not mean a missing digest.

`Contracts` is an implementation wrapper, not an ontology entity. The 11 files
it loads define controlled vocabularies, validation schemas, rendering
contracts, or operational policies. Record their individual versions plus a
bundle hash on each run. Do not copy filing policy such as destination, filename
prefix, or risk into canonical Document data.

## Compatibility and contract versions

1. Preserve all current Python result shapes and review/audit output during the
   first migration stages. Build them from ontology records through adapters.
2. Support aliases at boundaries: `payload_kind` -> `representation_kind`,
   `current_file_name`/`file_name` -> `file_id` plus `original_name`,
   `folder_context`/`source_context` -> SurveyPackage `package_context`,
   `type_code` -> `legacy_type_code`, and review `type` -> the legacy
   projection. `FileRecord` remains the public projection of a loose-file
   ManifestEntry until callers migrate.
3. Preserve the exact legacy payload mapping (`document`, `text`, `none`) when
   calling existing provider code. Do not silently change packet digests or
   response-cache keys; introduce a representation-schema version into new
   keys and allow old cache entries to expire or be explicitly migrated. Build
   format-aware Coverage from current `total_pages`, `page_selection`, content
   sizes, converter limits, and notes; never infer complete coverage where the
   source total is unknown.
4. Keep `ai_classifier_output.schema.json` v1 for the current one-object-per-file
   provider contract. Introduce a separately identified v2 schema for a list of
   DocumentCandidates and occurrences. Do not broaden v1 because
   `additionalProperties: false` is an intentional safety boundary.
5. Publish a versioned legacy-to-dimensional taxonomy mapping. Keep current
   `type_code`, filename prefix, destination, and risk rules until the filing
   policy can consume dimensions directly. A v2 classifier result must still
   derive a legacy type for naming; ambiguous or multi-document files route to
   human review. Explicitly map `other` to assessment outcome `unmapped`,
   `unknown` to `unknown`, and `unreadable` to `not_assessed`.
6. Version any changed `document_taxonomy`, classifier schema, review table,
   audit log, extraction-segment, and blocking contracts independently. Add
   `ontology_version`, classifier schema version, representation schema version,
   readability-status version, configuration digest, and a contract-bundle hash
   to the next audit contract. Old audit entries remain immutable and
   interpreted under v1.
7. During dual-read, accept v1 classifier output and normalize it to one
   DocumentCandidate when a usable legacy type exists. Copy top-level certainty
   and uncertain fields to that candidate and set completeness from evidence or
   `unknown`, never from file type alone. Use an entire-file locator only when
   Coverage is complete; otherwise use the supported/unknown locator. Emit the
   existing v1 review row and audit fields from normalized v1 or native v2 data.
8. Project `ReviewDecision.recommendation` to current `recommended_action` and
   audit `action`; approval remains separate. Project FilingActivity
   `verification_status` to legacy `verified`/`verification`, including
   `not_performed` -> null/empty for dry runs.

## Incremental implementation order

1. **Pin current behavior.** Keep all existing tests and fixture outputs as the
   compatibility baseline. Add mapping tests before changing orchestration.
2. **Add internal identities and records.** Introduce `DocReviewRun`,
   `SurveyPackage`, optional `SurveyRound`, `File`, immutable ManifestEntry,
   IntakeManifest mapping, and ReadabilityAssessment behind the current
   dataclasses. Record classifier mode, filing mode, and effective configuration
   digest. Continue keying public views by filename.
3. **Normalize handover provenance.** Add `representation_kind`, explicit
   format-aware Coverage and preparation-policy identity while emitting legacy
   packet keys unchanged. Test PDF, text, workbook, digest, and cache
   compatibility, including unknown source totals.
4. **Normalize current classifications.** Convert v1 `ClassifyResult` into a
   ClassificationAssessment with `assessment_outcome` and, where applicable,
   one DocumentCandidate carrying certainty, uncertain fields, completeness,
   and disposition. Decompose `type_code`, but retain `legacy_type_code` for
   naming and existing tests. Do not create confirmed Documents yet.
5. **Normalize policy records.** Represent assemble results as FilingProposals,
   blocking codes as PolicyFindings, and decide results as ReviewDecisions with
   separate recommendation/approval and typed links. Represent dry-run and live
   filing records as FilingActivities with verification status. Generate the
   unchanged review rows, audit entries, and FilingReport through compatibility
   projections.
6. **Introduce classifier contract v2.** Add candidate arrays, titles/labels,
   genre-purpose-subject dimensions, occurrence roles, locators, and
   candidate certainty, uncertain fields, completeness, disposition, and
   boundary certainty. Support v1 fixtures and v2 responses in parallel. Route
   multiple candidates, uncertain boundaries, and incomplete Coverage to human
   review.
7. **Change the review experience before writes.** Show multiple candidates and
   SplitProposals while keeping the original File untouched. Record candidate
   acceptance/rejection and link accepted candidates to resulting Documents and
   DocumentOccurrences.
8. **Add approved split execution.** Only after approval, provenance tests,
   naming rules, rollback behavior, output hashes, and verification are defined,
   implement SplitActivity as the record of an actual attempt. Never create a
   SplitActivity for merely proposed work.
9. **Make provenance authoritative.** Persist normalized run/events and render
   Markdown, CSV, and legacy audit JSON from them. Retire compatibility aliases
   only in a declared major contract version.

## Principal migration risks

- Treating SHA-256 or filename as file identity will collapse duplicate files
  or lose identity after a rename.
- Treating every section as a Document will over-split files; treating every
  file as one Document will miss independently usable appendices.
- A page subset or truncated conversion can hide an embedded document. Absence
  of a candidate is not evidence of absence unless coverage is complete.
- Decomposing `type_code` can change filenames, destination, and risk unless the
  legacy filing-policy projection remains pinned.
- One-row-per-file views cannot express several document candidates without a
  deliberate display rule; they must route to review during compatibility.
- Changing packet fields, page policy, prompt/schema, or taxonomy without cache
  versioning can serve an answer produced from different evidence.
- Rewriting old audit entries under the new model would break append-only
  provenance. Migrate readers, not historical events.
- Splitting or moving files changes paths and may affect master/harmonized
  synchronization. Keep split proposal and execution as separate activities.
