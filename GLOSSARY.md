# Glossary

The objects this pipeline works with, in plain words, from the largest
to the smallest. Every tool and every entry in
[CHANGELOG.md](CHANGELOG.md) uses these words in exactly this meaning.

## The survey and what is inside it

**Survey.** One folder from a statistics office, for one survey in one
year. Example: `THA_2003_LFS-Q1`. It contains data files, document
files, and program files.

**Folder alias.** A shorter name for the same folder. On Windows, prep
temporarily assigns an unused drive letter to its report folder so Python
and Stata can reach deeply nested reports. Files stay in the original folder.

**Dataset.** One data file inside the survey, in Stata format
(`.dta`). A survey often has several: a person file, a household file,
one file per quarter.

**Variable.** One column inside a dataset. Example: `age`.
A variable can carry two kinds of description:

- **Variable label.** One sentence saying what the column is.
  Example: "Age in completed years".
- **Value labels.** The meaning of each code. Example: 1 = Male,
  2 = Female. A variable whose codes are text ("M"/"F") cannot carry
  value labels in Stata; it must first be **encoded** (turned into
  numbers with labels).

**Document.** A file in the survey's `Doc` folder: a questionnaire, a
report, a codebook. The document check names and files these.

## Keys and how datasets connect

**Relationship classification.** A description of how named files relate,
with evidence and questions for a human. It does not select keys or execute
a dataset assembly. It can recommend a starting master and compare shared
values using documented identifiers. Default prep stops at this review.

- **Modular.** Files supply different parts of a questionnaire for the same
  population, or supporting lookup information such as industry-code conversions
  and geographic names. The report distinguishes these two kinds. This describes
  a merge-type relationship without deciding how to perform the merge.
- **Rotation panel.** Prep's repeat-interview category: documentation establishes
  that the same people are interviewed more than once. The report must say when
  an actual rotation schedule is unknown; repeated identifiers alone are not proof.
- **Pooled cross-section.** Files contain distinct-person samples, such as separate
  sex, age or interview-month samples. The split and its evidence must be stated;
  different months alone do not prove that respondents differ.
- **Combination.** More than one relationship type applies, with the member files
  and evidence stated for each component. This can describe both merge-type and
  append-type relationships without prescribing keys or an operation order.
- **Uncertain.** Evidence is missing or conflicting. The report records what a
  person needs to establish before deciding how to combine the files.

**Recommended master.** The proposed starting dataset and the reason it was
chosen: relevant content, comparable observation unit and population, then the
stated variable-count, observation-count or period criterion. It is advisory;
other samples and modules remain accounted for. Insufficient evidence means the
choice is deferred.

**Release flag.** A separate warning that a file may revise, duplicate or already
combine other files. A documented release relationship is different from a
measured check that all component records and variables were preserved. Neither
flag automatically removes a source dataset.

**Shared-variable comparison.** A local check of same-named columns after rows
are aligned using documented identifiers. The report contains counts, definition
conflicts and the scope of agreement, not individual values. Missing or ambiguous
identifiers, unsupported alignment or limits leave the comparison unverified.
Equal column names or labels alone do not establish agreement.

**Key.** A column used to connect rows across datasets.

- **Person id.** A key that is unique: one row per value. Example:
  `pid`.
- **Grouping key.** A key that repeats: one household id appears once
  per family member. Example: `hhid` in a person file.
- **Composite key.** Two columns that identify a row only TOGETHER.
  Example: household id plus line number.

**Link.** A measured connection between two datasets: a key whose
VALUES actually overlap. Every link carries its direction:

- **1:1** — one row here matches one row there.
- **m:1** — many rows here (people) match one row there (their
  household).

**Merge set.** A group of datasets connected by links. They join
side-by-side into one wider dataset.

**Append group.** Datasets contributing additional observations, such as separate
samples or interview periods. Their columns can differ. When assembly is requested,
they stack into one longer dataset with the source of each observation retained.

**Twin.** Two datasets with the same columns and the same people.
A twin can represent either of these situations; answers help detect duplication,
while survey documentation is needed to establish repeated interviews:

- **Duplicate.** A repeated delivery, flagged for review before deciding which to use.
- **Panel / second wave.** The same people interviewed again. Both are
  kept.

**Quasi-match.** A report-only warning that two datasets with no
shared id values may still hold the same people under new ids (a
renumbered panel). The evidence is who lives together: the ages and
the yes-no codes of a household's members, taken as one picture.
The warning never changes a verdict or a proposal. It adds one
sentence, and a person decides.

**Verdict.** What the legacy relationship scan proposes for each dataset.
These are not the default classification categories:

- **CONSIDER** — real survey content; keep it.
- **SUPERSEDED** — a duplicate of a fuller file; set it aside.
- **DISMISS** — not survey content (a code list, an extract).
- **UNREADABLE** — the file could not be opened.

**The GFFS.** The GLD Folder and File System, the naming convention
every filed document follows: SURVEY_Prefix-Descriptor.extension
(example: THA_2003_LFS-Q1_Q-Household.pdf). A file whose name already
follows the GFFS for its classified type keeps its own name; the
screen says "no need; the name follows the GFFS". The versioned
prefixes ISIC-R#- and ISCO-####- are reserved for the international
standards themselves; a national classification takes Ind-Class- or
Occ-Class-.

**Session recap.** The two blocks at the end of a doc-check sitting:
"Done this session" (every change, with names) and "Still pending"
(every open matter, with its reason). Built from the session's own
records, never from comparing screens.

## Proposals and consent

**Proposal.** Everything the pipeline suggests. A proposal never
changes anything by itself; a person reads it and agrees or not.

- **Proposed action.** One numbered suggestion on the document check
  screen ("Convert X", "Rename Y", "Move the ReadMe"). The list is
  saved as `proposed_actions.json`, so "do proposed action 2" always
  means the same thing to the person and to the agent.
- **The do-file proposal.** A Stata script the pipeline writes
  (`DatasetAssembly_PROPOSED.do`, `apply_labels_PROPOSED.do`). The
  saving line is switched off; a person runs it only after reading.

**Label choice.** The proposed workbook labels are offered as one
numbered list, grouped per dataset. For each group a person types
`all`, some numbers (like `1-3,7`), or Enter to skip. The one typed
yes at the end covers exactly the chosen labels. A skipped label
stays a proposal, and a later run offers it again. Every skip is
recorded in the data log as a decline.

**Typed yes.** Nothing changes files without a person typing yes at
the keyboard, one yes per action. Silence, a closed window, or an
empty line always means no.

**Waiver.** A person's recorded decision that a finding is acceptable,
with the reason. The file then shows `WA` on the screen. A waiver is
tied to the file's exact content: change the file and the waiver dies
by itself. A person can also revoke a waiver in the chat, behind a
typed yes: the entry is removed from the store, the removal is
recorded in the run log with the original reason, and the finding
returns on the next run.

**Year mismatch.** A document that states its own year, and that year
is not the survey folder's year. It never blocks the batch; it asks a
person. The doc check now asks the question directly, file by file:
waive it, open the agent, or leave it.

**Action codes on the document screen.**

- **AF** — file it automatically (after a yes).
- **HR** — a person must decide.
- **WA** — a person decided already: waived, with a reason.
- **BL** — blocks the whole batch until settled.

## The record of what happened

**Review archive.** The `review_archive` sheet in a refreshed harmonizer
workbook. It retains previous rows that disappeared or whose source
metadata changed, including their review decisions and notes. A changed
variable is marked `needs_review` in the current profile; the earlier
decision remains readable in the archive.

**Run log.** The survey's memory: one line per decision and per
change, kept in two files that are never rewritten, only added to.

- **Data log** (`data_log.jsonl`) — everything about the datasets:
  checks, conversions, refusals.
- **Document log** (`doc_log.jsonl`) — everything about the
  documents: filings, conversions, declines, waivers, agent actions.

A decline is recorded like an action, because a survey where somebody
said "no" must not look like a survey nobody opened.

**Metadata folder.** The one place the shared records live: the two
run logs, the waivers, the reports. Both commands and the chat agent
read and write the same folder, so nothing they know can drift apart.

**Survey board.** One table with one row per survey: the recorded
check states, the pending document actions, the unresolved labels,
the waivers, and the newest activity. The board only reads the logs
and reports that already exist. It writes nothing into any survey,
and it shows every state word exactly as the check recorded it. A
survey with no log entry reads "never run". Built by
`survey_board.py`, by the chat's survey_board tool, or through a
run request rooted at a contributor folder.

**The gate.** `harmonization-prep` refuses to run until the logs say
the data check and the document check both ended clean. `--force`
overrides it, on the person's responsibility.

## The label sources, in order of trust

When a variable lacks a label, the check fills it from the survey's
own files, in this order. An earlier source always wins; a later
source only fills what is still empty.

1. **The dataset itself.** A label the statistics office delivered is
   never overwritten by anything.
2. **Stata program files** (`.do`, `.dct`). Commands that state labels
   as facts.
3. **The source data file** (`.sav`). The file the dataset was
   converted from; conversion sometimes drops labels the source still
   holds.
4. **SPSS syntax** (`.sps`). Label commands in SPSS's own language.
5. **The DDI codebook** (`.xml`). The machine-readable codebook that
   shipped with a Nesstar delivery.

**Completeness status.** What the label check says about one variable:

- `complete` — labelled, and every observed code has a meaning.
- `no_variable_label` — the one-sentence description is missing.
- `partial_value_labels` — some observed codes have no meaning.
- `no_value_labels` — it looks like a category and no code has a
  meaning.
- `string_coded` — the codes are text ("M"/"F"); the fix is to encode.

## Remote runs

**Run request.** A file under `runs/requests/` asking another machine
to run one allowlisted command on one survey. Written by
`request_run.py`, delivered by git.

**Watcher.** The small program on the running machine that pulls,
runs pending requests with no keyboard attached, and pushes the
results back. Started by the operating system's scheduler, not by a
person.

**Run result.** The folder under `runs/results/<id>/` a finished
request produces: the full console output, a small status file (exit
code, machine, times), copies of the run's own reports, and the
watcher log for that request (`watcher.log`).

**Progress snapshot.** A saved observation of a run that has not
finished: its last reported stage, when the watcher checked it, when
console output last changed, and the output saved so far. The Mac
sees it after a pull. An old snapshot does not establish whether the
other laptop is still working or has stopped.

**Brief.** The one-page summary (`brief.md`) the watcher writes into
each run result before it is pushed: the verdict, the state words
from the console, the headline numbers, and each carried-back file
labelled "this run", "from an earlier run", or "dates rewritten".
The headline numbers come only from files the run itself wrote.

**Mailbox status.** A report built from local files only
(`mailbox_status.py`): the pending requests with their age, the
arrived results with each brief's verdict line, the last lines of
each machine log, and the watcher's heartbeat. Everything is true as
of the last pull; the other machine may hold newer entries.

**Heartbeat.** One small file on the running machine
(`runs/.last_tick.txt`) that the watcher rewrites at every tick it
owns: started, finished, crashed, or stopped by a failed pull. It
stays local and is never pushed. It answers "is the robot alive?" at
a glance. A tick that leaves because another tick is still running
does not touch it; the running tick owns it.

**Watcher log.** The watcher's own record of its work. It is a
different record from the pipeline output. The running machine keeps
every watcher line, and every line that git prints for the watcher,
in `runs/watcher.log`, with a time stamp. That file stays local. Each
run result also holds a `watcher.log`: the start of the tick, the
pull, and the watcher lines for that request. It never holds the
pipeline output, because `console.log` holds that. Under
`--status-only` the result file is `watcher.local.log` and stays
local. The watcher removes passwords and GitHub tokens from every
line before it writes the line.

**Machine log.** The file `runs/watcher/<machine>.log` that the
watcher commits and pushes, so that its watcher log reaches the other
machine. `<machine>` is the computer name with only letters, digits,
dots, underscores, and hyphens. The file holds the lines of every
tick that did something, for example a run, a failed pull, or a
failed push. A quiet tick (a clean pull and nothing to run) is not
copied. The file keeps the newest 2000 lines, and it arrives only
with a push.

## Conversion

**Upgrade.** Turning a file the pipeline cannot read into one it can:
old Word files into `.docx`, a broken `.xls` into `.xlsx`, slides into
a PDF, a Nesstar container into Stata datasets. The original is always
kept (moved into `Doc/archive`), nothing is ever overwritten, and
document macros are switched off during the conversion.

## Stata in the loop

**Guarded Stata run.** A Stata batch run started from the chat
(`run_stata`) behind one typed yes. Five parts protect the delivered
data: the raw data files are made read-only by the operating system
for the run; the code is screened as text and shell escapes, saves
into real folders, and do-file chains are refused; the run is
confined to a scratch folder under `Work`; the whole survey tree is
inventoried before and after; and the log records everything.

**Verification pass (legacy).** The earlier free step after the static
relationship check: a twin do-file (`DatasetAssembly_VERIFY.do`) runs the proposed
merges against the real data with all saves off and prints one
`VERIFY` line per step. The pass reads those lines back and reports
"verified: N matched, M master-only, K using-only", or the exact
Stata error. Recorded in `assembly_verification.json`.

**Merge investigation.** The bounded hunt for a connection the static
check could not see. Each idea (a hypothesis) is written into
`merge_investigations.json` BEFORE it runs, with evidence that is not
a value shape: a variable label, questionnaire text, or a lookup
file's shape. Every outcome is recorded, working or dead end, so the
next person does not repeat the hunt. At most three hypotheses per
pair without an explicit human override.

**Playbook.** The written procedure the chat follows for a merge
investigation (`Environment Prepping/merge_investigation_playbook.md`):
when to start, what to measure first, how to record a hypothesis, and
when to stop.


## Dataset interpretation

**Interpretation step (legacy).** One billable model call per survey: the
model reads the survey's documents and the datasets' metadata (never
a data value) and proposes what each dataset is and how the datasets
relate. Recorded in `dataset_interpretation.json` and `.md`. Default prep now
uses relationship classification instead; `--interpret-live` is a compatibility
alias for that new step.

**Hypothesis measurement.** The code's check of a proposed key: it
reads only the named key columns, canonicalizes them, and applies
the same bars as the shape check (overlap, uniqueness, measured
cardinality). A proposal that fails creates no merge and leaves one
honest line. The measured cardinality always wins over the model's
expectation.

**Provenance.** Every relationship edge names how it was found:
`shapes` (the value-shape check), `suffix_stems` (the free pass over
per-file suffixed names), or `interpretation` (proposed by the model,
confirmed by measurement). The do-file comments carry the same words.

## Dataset assembly and GLD variable matching

**Relationship agent (assembly).** The separately requested model session that identifies each dataset's module,
observation unit, population and period, then proposes how the files fit
together. It can inspect profiles and documents and request local tests. It
receives descriptions and aggregate results rather than respondent rows. Its
plan and issues are recorded in `relationship-plan.json` and `.md`, and its
session outcome is in `relationship-agent.json`.

**Named group.** In classification, related files with a descriptive name,
relationship type and evidence. In an explicit assembly plan, a named group is
a merge, append or activity-reshape step. Its inputs
can be raw files or earlier groups, so a plan can merge the modules for each
month before appending the monthly results.

**Assembly plan.** The ordered list of groups, source decisions and final
outputs. A ready preview means the plan passed local checks; it is not proof
that files were saved. The executor rechecks the plan and writes actual
assembled datasets under Work, leaving raw data unchanged.

**Assembly manifest.** `assembly-manifest.json` records publication status,
output locations, rows and columns, merge counts, content hashes and source
history. Only `assembled` means this run published checked outputs. A hash is
a content fingerprint used to detect changes between reading and publication.

**Source lineage.** The record of which raw files and columns contributed to
an assembled column. An appended column can have several contributors; a
renamed column retains its original name in this record.

**Applicability pass.** The GLD variable search after assembly. Each output
gets an independent search using its actual names, labels, category definitions
and profile summaries, with completed workbook labels linked through source history. The proposals are recorded under
`metadata/assembled-applicability/` and in a separate workbook for review.
`assembled-applicability.md` summarizes all outputs. A match in one output does
not end the search in another output or decide which raw datasets to retain.

**Journal.** `relationship-agent-journal.json` records tool calls as they
finish, preserving the investigation if planning stops. The agent must preview
a complete plan successfully before submitting the unchanged plan. Unresolved
or blocked plans remain visible and cannot feed GLD matching.

The earlier `assembly_agent.json`, `assembly_agent_journal.json` and top-level
`variable_applicability.json` belong to the legacy workflow. Default classification
retires previous assembly success and excludes those reports from the current
mailbox result and chat. It preserves existing assembled datasets and the
assembly do-file; it does not run a fallback assembly scan.


**Person-period identity.** The person identifier together with the actual month,
wave or interview period needed to distinguish repeat observations of that person.

**Population reconciliation.** A local check that the assembled identities match
the union of the declared raw population sources, with no missing or extra people.

**Activity reshape.** Putting multiple activity/job records into separate columns
within each person or person-period, preserving the activity identifiers and values.

**Combined-file coverage check.** Comparing each component's identities and required
nonmissing values with a proposed combined export before replacing the component.

**Workbook metadata overlay.** Using workbook labels, source and review status to
interpret columns without writing those labels into the underlying datasets.

**Stata reproduction receipt.** `assembly-stata.json` records whether the do-file
was generated, actually verified against Python outputs, failed, or is no longer
current. Generation alone is not verification.
