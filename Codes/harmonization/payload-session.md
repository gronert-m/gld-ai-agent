# Payload and variable proposal sessions

This file describes the labor-status step of the harmonization run, the
first complete model-to-review path in harmonization-2. CHANGED (2026-09-30,
build B1): the default command runs the whole survey, the 10 agents of the
agent table in order (`survey_run.py`). Labor status is one step of the
labor-status agent (LS), between the cards of `minlaborage` and `icls_v`. The
step builds or resumes the trusted lstatus payload, gets one structured
labor-status proposal from the model when one is still needed, calculates the
proposed result with restricted local Python, runs deterministic checks, and
shows the proposal and result for a human decision. Then the run goes on to
the next card. No final harmonization do-file is built.

CHANGED (2026-10-05, option B): lstatus is a variable of the normal LS fill.
Owner: "move lstatus onto the normal LS fill with the coming routes". The
LS payload holds the tasks of minlaborage, lstatus and icls_v. With a
document, the questionnaire read of the LS payload gives the extract, and
code builds the LS find from it. With no document, the LS find is the model
find from the column index. One fill gives the three proposals. The lstatus
session, its prompt (lstatus-specialist.md), its automatic revision, its
page and its own payload (the LAB payload, `payloads/current.json`) are
gone; lstatus_pilot.py is gone, and its shared helpers are in
run_common.py. The local stages of lstatus (the labor-age rule, the
provided comparison, the checker, the routing-only approval and its free
copy) do not change. The paragraphs below that name the lstatus session
are history.

Run it through the existing plan page:

```console
harmonization "<survey-folder>"
```

The default plan page previews the whole harmonization run. Its `yes` both
confirms the assembled dataset and starts or resumes the run. That is the run
consent; there is no second yes before each payload or attempt artifact. Use
`--plan-only` to preview the planned run, confirm the dataset, and stop
without building a payload or starting a model session. `--section LS` runs
the labor-status agent alone.

CHANGED (2026-10-02, the fresh run): to start the run from scratch, type:

```console
harmonization "<survey-folder>" --fresh
```

Before anything paid, the command lists what it sets aside, per agent (the
approved cards, the saved finds, the saved fills and the lstatus attempts),
and the most requests of a first run. Then it asks: "Type yes to set the
saved run aside and start from scratch". A yes moves the folders `payloads`,
`sections` and `variables` of `Work/harmonization` to
`Work/harmonization/archive/<YYYYMMDD-HHMMSS>/`. Nothing is deleted. The
request log, `benchmarks.json` and `plan.json` stay. To undo it, move the
folders back before a new run writes new ones. Then the run is a first run:
the sign-in question, the plan page, and every find and fill paid again. Any
other answer stops the command, and nothing moves.

- `--section <code> --fresh` sets aside the saved work of that agent only:
  its payload pointer and revisions (LS also takes the LAB payload of
  lstatus that a run before 2026-10-05 saved), its finds, and the folders of its variables. The list names the
  approved cards of other agents that use its results. When the agent gets
  new approvals with other results, the next run checks these cards again
  (decision D4): a card whose result stays the same counts as stale, and any
  other card becomes unresolved.
- `--plan-only --fresh` shows the list and moves nothing.
- At the resume prompt ("Continue where you left off at <variable>?") and at
  the replay prompt, the answer `start fresh` shows the same list and asks
  the same typed yes. After the move, the page shows again as the page of a
  first run.

The approved results of the earlier agents feed this step (spec R5). The
lstatus payload itself never lists an approved dependency, so the saved
lstatus attempts stay valid. When `age` and `minlaborage` are approved, the
run gives their approved columns to the executor and the checker, and it
applies the labor-age rule in Python and in the Stata block. Without both
approvals, the lstatus card waits for them, and no paid session runs.

## Inputs

### Matching codebook entries to data columns

Find keeps each relevant codebook or data-layout entry in `layout_variables`.
Its `name`, label, codes, document, page and sheet are copied from the source.
The printed identifier need not equal the assembled dataset's column name.
Find may add `column_matches`, a list of `{ "column": "...", "reason": "..." }`
objects identifying candidate data columns and explaining the evidence for
each link. These are model suggestions, not verified quotations or label
approvals. Code checks that named columns exist, not that their names resemble
the printed identifier.

Fill receives all relevant entries selected by the section find or reader,
including entries linked to columns outside its shortlist and entries whose
matches remain unresolved. Suggested matches never filter the evidence.
Older saved extracts without `column_matches`
remain readable and their entries are passed through. The labor-status reader
has no column inventory and leaves the matches out; its fill receives the
entries together with the full column index. Thus a missing or different name
does not silently remove codebook evidence.

The agent evaluates the wording, labels, response codes, module, universe and
routing. It records the final connection using the existing proposal
`questions` and `bindings`: the printed entry identifier stays in `printed_id`,
the actual column goes in `source_ids`, the reason goes in `explanation`, and
`code_map` connects stored codes to printed response codes. Printed and stored
codes can differ when evidence supports the translation. Uncertain links are
reported; similarity alone does not authorize a label. The source-label quote
checks and the card's document/page or sheet citations still apply.

This changes the evidence available to future fills. It does not rerun paid
sessions or replace proposals that were already saved. An existing card can
be reconsidered through its agent conversation.

### Assembled dataset and profiles

The payload builder accepts only the dataset recorded in
`Work/harmonization/plan.json`, and only when it is the successful
`Work/harmonization-prep/assembly/assembled.dta` for the current assembly plan.
It verifies the plan fingerprint, saved-run status, row count, column count,
row unit, and unique nonmissing row key.

The connected front door retains the `DatasetConfirmation` produced while the
yes is saved and passes it directly into payload construction. A direct resume
uses `confirmed_dataset_confirmation` to obtain the same verified object. The
object carries the assembly identity and file-stat observations, so the large
assembled dataset is fully hashed once on the normal run path rather than once
at every stage. If OneDrive or another filesystem changes only its metadata,
the next guarded read performs one defensive content recheck, accepts identical
bytes, and carries the refreshed metadata forward. Changed bytes are refused.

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

The payload builder maps reviewed raw labels to assembled columns through the
approved assembly lineage. It never matches a reviewed label by variable name
alone. The lineage takes the columns of each assembly input from the label
workbook. The payload never opens a raw input file, so a moved, missing or
changed raw file does not stop the run. A real label already stored in `assembled.dta` is trusted as metadata of
the confirmed final dataset and remains the effective source label when no
verified review overlay is available. If the review workbook or its derivative
is absent, locked, stale, malformed, or inconsistent with the assembly, the
builder discards the entire overlay for that payload, warns the user, and
continues. It never substitutes an older reviewed label. When a verified
overlay is available and an assembled column has no real label, every raw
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

The payload also lists the exact questionnaire files (the files of
Doc/Technical are listed when a session opens, outside the payload; see the
model session). The questionnaire list is every file in Doc/Questionnaires: a person filed and accepted each one, so
no stage judges again whether it fits the survey. The list skips an Office
owner file ("~$<name>"), and it lists each copy once: a file with the same
bytes under another name, or a PDF with the same page count and the same text
(questionnaire_set.py). The PDFs are in `documents`. A sheet, a Word file or
a text file is in the optional `files` list, and a proposal cites it as page
1. The payload lists no crosswalk dataset until build D: the key
`crosswalk_candidates` is an empty list (B4a, owner 2026-10-01: "yes lets
remove that"). Every variable task contains its contract knowledge, complete
output schema, structured approved-dependency identities, questionnaire-use
requirements, and the small submission-tool schema. All variable output
schemas carry `questions` and `bindings` arrays. Only `ed_mod_age`, `school`,
`literacy`, `educat7`, `educat_orig`, `lstatus`, `wage_no_compen`, and
`unitwage` may use a `question_id` as an executable condition; for every other
variable, selected questions are supporting evidence only.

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
questionnaire files, and the pinned contract and output schema. A load reads
no crosswalk file. A saved payload that lists a crosswalk candidate was built
before B4a, so it no longer loads and is built again.
A payload that used a verified reviewed-label overlay also rechecks that
artifact and its source workbook. A payload with an empty overlay remains
usable when the external workbook is unreadable; if a valid reviewed workbook
later becomes available, the payload is rebuilt to include it.

Shared payload and task schema 1.4 use two identities at the model boundary:
the confirmed assembly identity from `plan.json`, and the exact hash of the
immutable `shared-section.json` supplied to the agent. A variable task embeds
the exact output schema used to validate its proposal. Runtime source files and
unrelated contracts are not part of proposal identity, so a comment or an edit
to code the current session does not execute cannot invalidate an accepted
proposal.
Dependency approvals retain the originating survey, assembly, shared-payload,
approved-result identity, and required `approval_scope`. The scope is either
`complete` or `routing_only`; payload construction accepts only `complete` for
a downstream dependency.

Payload publication refuses any path that leaves the survey's canonical
`Work/harmonization` folder or traverses a symlink or junction.

## Model session

One attempt opens one model session and gives the variable specialist the shared
payload and one task once. The questionnaire PDFs of the **attach rule** are
attached in full: every Doc/Questionnaires PDF when these PDFs total 25 pages
or fewer (`GLD_ATTACH_MAX_PAGES` changes the number), and none otherwise. A
fill attaches none. That one session may make multiple requests while the
model does the following:

1. read cached profiles for named assembled columns;
2. search questionnaire text;
3. retrieve and attach exact questionnaire pages, or read a listed non-PDF
   file with `read_questionnaire_file`: by a search (the matching rows with 3
   rows around each), or by one part of at most 20,000 characters of whole
   rows. Each part is read once per session, and the whole-file reads of a
   session stop after the read budget of about 60,000 characters (build
   B4a);
4. count the rows of 2 to 4 categorical columns with `cross_tabulate_columns`
   (the labor-status run only; the privacy gate of the categorical profiles
   decides which columns are admitted, and a table has at most 200 cells);
5. summarize one column of numbers, such as an age, for each group of one
   such categorical column with `summarize_by` (added 2026-10-04; each
   group with a number gets its statistics, also a group of 1, and the SD
   needs 2 numbers);
6. make a temporary variable with `make_variable` (added 2026-10-04): the
   bands of a column of numbers or the groups of the codes of a column, for
   example age 0-14, 15-19 and 20 and over. It lives only in the memory of
   the session, and the cross-tab and `summarize_by` accept it. The
   cross-tab also takes the bands or groups of a column in the same call;
7. count the rows that meet a condition with `count_where` (added
   2026-10-04): the condition language of a scope, on assembled columns,
   temporary variables and the approved GLD results of the run, with
   "among" and "by"; the answer gives counts, percents and the unknown rows;
8. check the households with `household_check` (added 2026-10-04): a
   column that must be constant in each household, the household sizes,
   and the heads, spouses, children and parents, by the approved `hhid` or
   the prep key; the answer gives counts only;
9. run a short read-only Python calculation on the confirmed assembled
   dataset with `run_calculation` (added 2026-10-07; also in the find and
   the card conversation): the row keys and the identifiers hold the
   numbers 1 to N, the dataset must still match the size and the sha256 of
   the payload, and the answer is what the code prints, at most 6,000
   bytes. The fill and the find have no person, so code with a calculation
   flag does not run. At most 5 calculations run in one session (one
   message in the card conversation), and a calculation never changes the
   closed set of operations of a proposal;
10. submit one complete proposal for its assigned variable; and
11. if local validation rejects that draft, make restricted JSON Patch
    repairs or a new submission. One answer lists every schema error and
    every reference fault with its place and their count. CHANGED
    (2026-10-27, check audit): the budget of up to two repairs is gone. A
    failed submission or repair is progress only when it leaves fewer
    errors, or errors at other places, and three requests in a row with no
    progress stop the session.

CHANGED (2026-10-02, document access): the document list lives outside the
payload revision. document_access.document_set adds the files of
Doc/Technical (label_fill_sources.fill_sources, with its data guard) and each
DDI `.xml` codebook to the questionnaires of the payload, and the tools, the
validators and the quote check read that list (document_access.holder). The
payload, its schema and every saved file do not change, so a new Technical
file makes no payload stale. A changed Technical file gets a new id, and a
saved find that cites the old id stops before a request and names the
reason. A page read in the form "once" sends the text of a page with good
text, and also the page image when the text is missing or incomplete; the
page reads share the read budget of the file tool, and a repeated page is
refused. A lost conversation clears the reads.

If the payload has no questionnaire PDF, the session omits the questionnaire
tools and attachments. The specialist must use a supported provided-source
fallback or return a partial or unresolved proposal that records the evidence
gap.

Before 2026-10-05 (option B), after the local check, the labor-status run
started one revision when the checker failed or the proposal was partial.
The LS fill has no automatic revision. A result that only needs review gets no revision. The revision is a new attempt
whose `task.json` names the earlier attempt in `revision_of`. Its first message
holds the earlier proposal, the aggregate result, the route counts and the
checker findings, and no respondent value. A revision gets no second revision.
When it gives no valid proposal, the earlier attempt goes to review.

The variable prompt and the fill prompt say that a limitation does not by
itself justify an unresolved proposal (since 2026-10-05; it was both
specialist prompts). The specialist first constructs every independently
supported route and quantifies the unresolved remainder. A `partial` proposal
compiles to its supported routes. Only the rows that no supported route
classifies stay missing. The all-missing placeholder remains only for an
`unresolved` proposal, whose construction is null.

The runtime fills the assigned variable, survey, assembled row unit, assembly
revision and the task's exact shared-payload hash from the task. The model does
not copy them, and a patch that changes them gets the trusted value back. The
runtime checks the available columns and the embedded output schema. It does
not check the questionnaire citations against the document/page manifest. A
citation changes no number, and the quote check shows a bad citation as missing
evidence. Every GLD dependency is reduced from its structured
identity to the exact approved-result revision only after its survey, assembly,
and shared-payload identities match. CHANGED (2026-09-30, build B1): the
payload of a later agent lists the complete approvals of the earlier agents,
and the runtime fills `dependency_revisions` of the declared dependencies from
them, so the model does not copy the pins. A dependency without an approved
result is a repairable error: the message asks the specialist to use only the
approved results of the task, or to remove the GLD variable from the
conditions and from `dependencies`. A
semantic rule error gives the rule text, the ids of the items at fault and the
exact locations to repair. An id is shown only in a short safe form, and no data
value is shown. A source of kind `derived_source` that `dependencies` does not
list gets the location of its kind and two repairs: change the kind to
`raw_answer`, or list the source in `dependencies`. A
second complete submission is refused. A repair is
allowed only for the first invalid draft, with at most 128 operations and 64 KiB.
The value of `base_revision` is ignored, because an attempt has one draft. The
operations are applied in order, so two of them may touch one path. A value
field on `remove` is ignored.
It may change any part of the draft, because the complete draft is validated
again after the patch. A failed repair ends the
attempt, unless it left fewer errors and it was the first repair. A failed
attempt records a plain reason in `failure.json`. Every attempt also has an absolute ceiling of ten billable model
requests (build B4b, item 26: one limit of 10 for every model session). Three consecutive no-progress responses stop it sooner:
refused submissions, failed repair, malformed or cut-off tool calls, and
transport failures count; a successful profile or questionnaire read and a
repair-required response reset the count. The session stops immediately when
no valid submission or repair path remains.

The runner must expose the per-request limit hook; a custom runner without it
is refused before a model request. The controller also rejects a runner that
reports more than ten requests after the turn.

Invalid drafts and repair patches remain in memory. The instant a submit or
repair passes local validation, the session atomically saves the proposal under:

```text
Work/harmonization/variables/lstatus/attempts/<attempt-id>/proposal.json
```

It then saves a matching `acceptance.json` receipt containing the proposal hash
and authoritative validation result. Each attempt also has a `task.json`; a
replacement attempt includes the person's retry instructions and any safe local
validation feedback sent back to the model. The note typed after the `s` key is
saved verbatim and may contain arbitrary content, so users must not put
respondent-level values in it. A
later logging, transport, or interruption failure adds a value-free
`failure.json`; it does not remove the accepted
proposal or its receipt. Attempt directories and their named artifacts are
create-once. Request logs
contain only the agent, section, variable, attempt, request status, tool names,
token counts, timing, and error class.

CHANGED (2026-10-01, B4b items 27 and 28): a request log line of a session
that submits proposals (a fill, an [s] fill, a card conversation and,
before 2026-10-05, the lstatus session) also has `variables`: the names of the variables that the
request submitted or repaired, in call order, each once, from the submit
and repair calls that reached a variable of the session. A request with no
such call has `[]`.
The field `variable` keeps the batch code. Owner, 2026-10-01: "why dont we
specify which variable was proposed? rather than variable: IND". The line
of the last allowed request that carried the last-request notice has
`"last_request_notice": true`, and the acceptance receipt of a proposal
from that request has the same key. Names only, never a value.

If an interruption leaves `proposal.json` without `acceptance.json`, resume
validates the proposal from its exact saved bytes and recreates the receipt
before reading the assembled data or cited questionnaire pages. The receipt
keeps that original byte fingerprint, so a concurrently replaced proposal
cannot inherit another proposal's validation.

The command builds and validates the payload before the billable session. It
does not routinely re-hash the large assembled dataset after acceptance; a
defensive rehash occurs only when the cheap metadata signature has drifted.
Immediately before local execution it rechecks the small shared/task artifacts
and the questionnaire bytes used for quote evidence against their saved
manifest identities. The saved proposal remains bound to the immutable task
and shared-payload hashes recorded in `task.json`.

The Stata template adapter cannot write every labor-status route, for example
a range test on a numeric question. The labor-status run then continues. The
saved block is one Stata comment with the reason, `result.json` saves the reason
as `render_note`, and the card shows it as one `Stata:` line in NOTES. The
numbers come from the Python executor. Every other caller still stops with the
failure receipt.

Attempt and request-log writers apply the same output-path confinement as the
payload publisher.

## Local calculation and checking

After a proposal is accepted by the local schema and reference checks, the
runtime renders the corresponding GLD template block. A restricted local Python
interpreter applies the proposal's supported operations to read-only in-memory
column views from the confirmed assembly. It never runs model-written Python or Stata, and it
does not change the confirmed assembly.

The deterministic checker then compares the result with the proposal, the
variable contract, the input revision, row keys, any approved dependencies, and
the cited questionnaire evidence available locally. The attempt saves the
rendered block, an aggregate result summary, and the checker report. The saved
summary contains counts and percentages for employed, unemployed, outside the
labor force, and missing, plus a count of unexpected values. Respondent-level
input and output rows remain in memory and are not written to the review
artifacts.

## Console review

The console shows:

1. proposal status, source-column roles and declared missing codes;
2. selected questionnaire items, response options, printed routing, and the
   executable condition that determines when each question applies;
3. question-to-column/code bindings, construction strategy, and every ordered
   labor-status route;
4. the own-use production treatment;
5. the comparison with the provided variables, limitations, and evidence;
6. the generated template block (under `c`), the aggregate distribution and
   the route table: one row for each route with its number, its label and its
   people, then the people outside the universe, the people that no route fits
   and, above zero, the people for whom a route could not be decided; and
7. the deterministic checker status and findings.

A `partial` proposal also shows the rows that stay missing without a supported
route.

The official template also contains the labor-age rule. CHANGED (2026-09-30,
build B1): when `age` and `minlaborage` are approved, the run applies the rule
(decision D1). Without them, for example in an old attempt, the screen labels
the distribution as preliminary and says that approval covers the routing
proposal only. A later run then copies that saved proposal into a new attempt
for free and applies and checks the age rule.
The checker compares every provided classification with the result by code.
When a provided classification has no code alignment, `checker.json` records
that the comparison needs one. Since build B4b, the card has no CHECKER block,
and it shows a check line only for a check that fails or is blocked.

The person then presses one of these keys and Enter at the `lstatus ▶` prompt:

- `a` (or `approve`) saves an approval when the checker status is `pass` or `review`.
  Since build B4b, a `review` result is approved at once, with no `reviewed`
  prompt, and its findings stay in `checker.json`;
- `s` (spawn agent, billable) opens the card conversation (since
  2026-10-04, the lstatus fix): the agent answers a question in text, and a
  change gives a revised card with no automatic revision. Before, `s` asked
  "What should the agent change?", saved that note and started a new,
  separate billable model session in a new attempt;
- `k` (or `skip`) records that this result was left unapproved for now; or
- `c` (or `code`) prints the rendered Stata block, in color on a styled
  terminal, then shows the keys again.

`a` (or `approve`) is shown only when the result can be approved. Any other
answer, and an empty line, asks again.

A `blocked` or `fail` result cannot be approved. It can be sent back to the
agent or skipped.

## Resume and terminal result

Each model attempt has a create-once directory and create-once named artifacts;
`variables/lstatus/current.json` identifies the current attempt for the current
payload. If the command is interrupted or closed after a valid proposal was
saved, running the same command again resumes the unfinished local calculation
or review when possible. It does not repeat a model call merely to recreate a
proposal already accepted for the same payload. An `s` (spawn agent)
decision deliberately creates a new attempt and another billable model session.
The initial plan-page yes remains the run consent; the review decision is not a
second yes.

A result without the labor-age rule has the detailed top-level
`approval_scope` `lstatus_routing_pending_labor_age_rule`; the nested
dependency identity uses `approval_scope: routing_only`. CHANGED (2026-09-30,
build B1): a result with the rule, which the run makes after `age` and
`minlaborage` are approved, has the top-level `complete_lstatus_result` and the
nested `approval_scope: complete`, and later agents can use it.
Downstream payload, adapter, runtime, and checker boundaries require the nested
scope to be `complete` and reject `routing_only` as a dependency.

Inside the harmonization run, the labor-status step prints no end text of
its own. CHANGED (2026-09-30, build B1): an approval or a skip is a decision,
and the run goes on to the `icls_v` card. A skipped card is not shown again,
for every variable, labor status included (spec R3, one rule). The summary
line of the run counts the decision. The old labor-status page (`pilot()`)
and its end texts stay for the lstatus tests only, for example:

```text
Labor-status routing review finished; the labor-age rule remains pending. No other GLD variable ran.
```

End-of-input at the review prompt saves no decision, leaves the attempt ready
to resume, exits 2, and the run prints the summary line.
A failure exits nonzero and never prints a completion claim. At the initial
plan prompt, end-of-input or Ctrl-C says only `Nothing ran.` when no agent has
started. After a planning-agent conversation, the ending says the
harmonization run did not start and completed planning work was kept. After yes, Ctrl-C exits 130 and
says that completed harmonization work was kept. The final do-file is a later
milestone.
