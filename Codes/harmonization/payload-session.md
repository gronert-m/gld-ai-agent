# Payload and variable proposal sessions

This is the first complete model path in harmonization-2. The current command
runs the labor-status pilot, while the same session boundary now supports any
variable task present in the trusted payload. It stops after a valid proposal
is saved. It does not execute the proposal, check the resulting data, or ask a
person to approve it.

Run it through the existing plan page:

```powershell
python Codes\harmonization\harmonize.py <survey-folder> --lstatus-pilot
```

The plan-page `yes` both confirms the assembled dataset and starts the pilot.
There is no second confirmation question.

## Inputs

The payload builder accepts only the dataset recorded in
`Work/harmonization/plan.json`, and only when it is the successful
`Work/harmonization-prep/assembly/assembled.dta` for the current assembly plan.
It verifies the plan fingerprint, saved-run status, row count, column count,
row unit, and unique nonmissing row key.

It profiles that assembled dataset once with `python_profiles.py`. The shared
payload contains column names, labels, storage types, counts, and numeric
summaries. A separate categorical artifact contains at most 40 integer codes,
digit-like string codes, or codes with explicit source value labels. Unlabelled
text values are withheld. Approved row-key columns keep only non-value metadata:
their category values, minimum, maximum, and mean are withheld.

Reviewed labels are kept separately from both the statistical profile and the
assembled dataset. Harmonization-prep publishes the accepted workbook labels as:

```text
Work/harmonization-prep/labels/reviewed-labels.json
```

The artifact contains only a source dataset, source variable, accepted label,
typed category code when applicable, provenance, and exact rejection tombstones.
A tombstone carries no rejected label text. It identifies the source variable or
typed category code whose label a person rejected, so the same inherited label
cannot become effective again. The artifact does not contain review notes,
examples, formulas, absolute computer paths, or statistics. Its allowed
provenance values are `source_data`, `exact_recovery`, `human_reviewed`,
`model_proposal_sure`, and `model_proposal_unsure`.

The payload builder maps these raw labels to assembled columns through the
approved assembly lineage. It never matches a label by variable name alone. A
real label already stored in `assembled.dta` wins when contributor evidence is
not rejected, conflicting, or incomplete. For a column with multiple raw
contributors, a conflict or incomplete reviewed-label coverage leaves the
effective variable or value label blank. This also applies when no review
workbook exists: because no profile receipt binds current raw headers to the
assembled revision, every input in a multi-dataset plan is conservatively
treated as a possible contributor. A master-inherited label is therefore not
treated as global evidence. The assembled label
remains visible only as source evidence; it is not reported as the effective
label or its source. When the assembled column has no real label, every raw
contributor must agree on the meaning before the reviewed label is used. Any
disagreement remains unresolved and is reported, regardless of which source has
stronger provenance. When contributors agree, the reported provenance is
selected in this order: source data, exact recovery, human review, sure model
proposal, then unsure model proposal. The shared column and category records
expose the original, reviewed, and effective label separately, together with the
selected source and any conflict or rejection flags.

Reviewed category labels do not make raw strings safe to enumerate. The privacy
gate independently permits only integer numeric codes, digit-like strings, or
string keys with real source value labels. A reviewed label is overlaid only
after that gate has already admitted the categorical profile.

Before payload publication, harmonization-prep may run a separate questionnaire
label specialist. It receives safe aggregate profile codes and the verified
questionnaire PDFs, then produces revision-bound proposals. Before a proposal
is kept, a local validator checks its cited question, option text and printed
codes, and any crosswalk quote, against the exact extracted text of the cited
PDF page. A category proposal is accepted only when its stored code matches the
printed questionnaire code or an explicit documented crosswalk, and category
label text is limited to 32,000 characters. Visual-only evidence, including
translated evidence whose original wording cannot be checked against the
extracted page text, is downgraded and requires item review.

A person then accepts, edits, rejects or defers each proposed label. Unattended
application accepts only `bulk_exact` items; semantic and visual-only candidates
remain deferred. Each confirmed review creates an immutable receipt bound to
the proposal and workbook revisions. It retains deferred candidates as
explicitly unapproved and preserves unresolved and conflict facts; if receipt
publication fails, the workbook write is rolled back. Only accepted or edited
labels enter the workbook and `reviewed-labels.json`; unresolved, conflicting
and deferred meanings remain blank. Rejections become text-free tombstones.
A newly published profile workbook retires a proposal bound to its predecessor,
even when labels are skipped, no model backend is available, or only profiles
were requested. An older `variable_labels.do` is also retired when there are no
approved variable labels to emit. Neither this step nor payload publication
edits raw or assembled data.

The payload also lists the exact questionnaire PDFs and any crosswalk datasets
that prep already classified as lookup material. Filenames alone do not make a
file a crosswalk. Every variable task contains its contract knowledge, complete
output schema, structured approved-dependency identities, questionnaire-use
requirements, and the small submission-tool schema. All variable output
schemas carry `questions` and `bindings` arrays. Only `ed_mod_age`, `school`,
`literacy`, `educat7`, `educat_orig`, `lstatus`, `wage_no_compen`, and
`unitwage` may use a `question_id` as an executable condition; for every other
variable, selected questions are supporting evidence only.

Every variable proposal also carries `label_review_requests`. An agent may use
this array to identify a missing or conflicting variable/category label that
needs later human review. Each request
names an exact assembled column, affected stored values observed through the
profile tool, and any verified question ids. This is an advisory report for
later human review, not an operational queue: it cannot edit the workbook,
reviewed labels, assembled data, or the proposal being reviewed.

## Stored payload

One immutable, content-addressed revision is written under:

```text
Work/harmonization/payloads/<revision>/
    shared-section.json
    categorical-profiles.json
    reviewed-labels.json
    tasks/lstatus.json
    manifest.json
```

`payloads/current.json` moves only after every artifact validates and is on
disk. Loading a revision rechecks every artifact hash, all links between the
shared payload and tasks, the confirmed dataset recorded in `plan.json`, the
questionnaire and crosswalk files, the reviewed-label artifact and its source
workbook, and the pinned contract and output schema.

Shared payload and task schema 1.3 use two identities at the model boundary:
the confirmed assembly identity from `plan.json`, and the exact hash of the
immutable `shared-section.json` supplied to the agent. A variable task embeds
the exact output schema used to validate its proposal. Runtime source files and
unrelated contracts are not part of proposal identity, so a comment or an edit
to code the pilot does not execute cannot invalidate an accepted proposal.
Dependency approvals retain the originating survey, assembly, shared-payload,
and approved-result identities.

Payload publication refuses any path that leaves the survey's canonical
`Work/harmonization` folder or traverses a symlink or junction.

## Model session

The variable specialist receives the shared payload and one task once. Every
manifest-listed questionnaire PDF is attached in full. The model can then:

1. read cached profiles for named assembled columns;
2. search questionnaire text;
3. retrieve and attach exact questionnaire pages;
4. submit one complete proposal for its assigned variable; and
5. if local validation rejects that draft, make one restricted JSON Patch
   repair.

If the payload has no questionnaire PDF, the session omits the questionnaire
tools and attachments. The specialist must use a supported provided-source
fallback or return a partial or unresolved proposal that records the evidence
gap.

The runtime binds the proposal to the assigned variable, survey, assembled row
unit, assembly revision, available columns, and questionnaire document/page
manifest. It also binds the proposal to the task's exact shared-payload hash and
embedded output schema. Every GLD dependency is reduced from its structured
identity to the exact approved-result revision only after its survey, assembly,
and shared-payload identities match. A second complete submission is refused. A repair is
allowed only for the first invalid draft, only at the reported invalid JSON
locations, with at most 128 operations and 64 KiB. A failed repair ends the
attempt. Three consecutive no-progress responses also stop the session:
refused submissions, failed repair, malformed or cut-off tool calls, and
transport failures count; a successful profile or questionnaire read and a
repair-required response reset the count. The session stops immediately when
no valid submission or repair path remains.

Invalid drafts and repair patches remain in memory. The instant a submit or
repair passes local validation, the session atomically saves the proposal under:

```text
Work/harmonization/variables/lstatus/attempts/<attempt-id>/proposal.json
```

It then saves a matching `acceptance.json` receipt containing the proposal hash
and authoritative validation result. Each attempt also has a value-free
`task.json`. A later logging, transport, or interruption failure adds a
value-free `failure.json`; it does not remove the accepted
proposal or its receipt. Attempt directories are never reused. Request logs
contain only the agent, section, variable, attempt, request status, tool names,
token counts, timing, and error class.

The pilot builds and validates the payload before the billable session. It does
not re-hash the dataset or revalidate mutable source files after acceptance.
The saved proposal remains bound to the immutable task and shared-payload hashes
recorded in `task.json`.

Attempt and request-log writers apply the same output-path confinement as the
payload publisher.

## Terminal result

Success exits 0 and prints:

```text
Proposal saved; it has not been executed, checked, or approved.
```

A failure exits nonzero and never prints a completion claim. Ctrl-C exits 130.
Execution, deterministic checks, the human review screen, approval records,
and the remaining variables are later milestones.
