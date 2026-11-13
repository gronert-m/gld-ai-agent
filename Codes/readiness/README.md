# Harmonization readiness and harmonization-prep

First time on a machine? Follow [SETUP.md](SETUP.md): it walks every step
from download to first run, with the fixes for every error seen in real
setups (Windows commands, the team name, finding Stata, the new-window rule).

There are **two independent commands**. Each answers its own question, each
is run by hand, and neither runs the other:

```bash
export WB_TEAM_NAME=your-team-name        # once per shell; setx on Windows
./harmonization-readiness /path/to/GEO_2024_LFS
./harmonization-prep /path/to/GEO_2024_LFS
```

(Windows: `harmonization-readiness.bat "C:\path\to\GEO_2024_LFS"` and
`harmonization-prep.bat "C:\path\to\GEO_2024_LFS"`. Run `add-to-path.bat` once
and both become plain commands, from any folder.)

They used to be one pipeline in two phases. They are not tangled together any
more: **are the data and documents in order** is a different question from
**what do the variables, categories and datasets need before harmonization
starts**, and a label gap or an unsettled merge plan was never an honest
answer to the first one. A survey with perfect data and documents used to
read as unfinished because forty variables had no label, which is a
different job entirely.

## `harmonization-readiness`

Are this survey's data and documents in order? That is the whole question,
and steps run one at a time, each question asked beside the work. The
screen is the vertical screen of `readiness_blocks.py` (2026-10-02): a blue
title box, one block for each step with a blue label (SIGN-IN, DATA,
DOCUMENTS), one fact a line, and one verdict at the end. `GLD_SCREEN=long`
keeps the long screens of before.

1. **DATA**: data-check runs quiet, and the block gives its state (OK,
   REVIEW, BLOCKED or NOT RUN) and the table of the datasets (2026-10-26):
   one row for each dataset name with its formats, its equivalence (which
   formats agree, `single file`, `not read` or `none agree`) and its issue
   number. The numbered notes under the table say each duplicate, each file
   to convert, each disagreement, each file not checked, each possible
   alternate and each file that is not a table. The time is the last line.
   `data_check.md` keeps the full report.
2. **conversion**, for each file that needs converting: "Convert income.csv
   to Stata?" On a yes Stata converts that file (`ensure_stata_inputs.py
   --only`), and data-check runs again. On a no: "Move income.csv to
   Data/Original/Archive?" The move is recorded in the data log, and back
   can undo it. On a no, the file stays an open item, and the data agent
   question names it.
3. **the data agent** is offered only when data-check has a finding, and
   **before doc-review spends anything**: "data agent" and `Type yes to open
   it (Enter skips):`. `SECURITY.md` keeps what it sends and can change.
   When the agent changed something, data-check runs again, and the doc
   check runs again before the closing. With no change, nothing runs again.
4. **DOCUMENTS**: the billable box of doc-review counts every file it sends,
   the misnamed files of the Doc subfolders too, and its cap. doc-review
   then prints its result in the block, the numbered actions, the doc agent
   question, and one short question for each action (`File 1? (y/n):`).
   Each outcome prints on the spot. A folder whose documents are all filed
   runs doc-review free, with no question. A yes to the doc agent opens the
   chat with `--next-steps` (2026-10-29). The chat prints the numbered next
   steps before any request. Then the agent starts with the first step,
   for one model request. With no open step it prints one line and sends
   nothing. The numbers are the numbers of the actions in the block.
5. **DOC MAP** (2026-10-06): when doc-review ran this run, code saves the
   free outline of each questionnaire PDF. When a document has no
   **document map**, one billable box gives the estimate of the input and
   output tokens, and `Type yes to run it (Enter skips):` asks once. A yes
   maps the documents; Enter or no makes no call. A map is kept by file
   hash, so the next run asks nothing for the same files. The step never
   blocks readiness. `Codes/docmap/README.md` explains the map.
6. **the verdict** of the readiness rule, over data and documents: READY or
   NOT READY for harmonization-prep, the numbered open items, `next` and
   `details`.
7. **the chat**, over everything this run wrote. When the chat changed
   something, data-check and the doc check run again after it, and a new
   verdict prints on the fresh records.

The answer `back` at a question returns to the question before and undoes
its answer when it can: a move to an archive goes back, an approval to file
is dropped. A conversion cannot be undone, and its question says so before
it runs. Back at the first question of doc-review returns to the question
before doc-review.

A change is read from the change records of the session: a move, rename,
copy, waiver, filing, conversion, archive or note write of the agent, in the
data log, the doc log, `chat_changes.json` or `conversion_history.json`. The
doc check runs again free from the answer cache. When it needs fresh paid
calls (a new or changed document), it asks first with the cost text of the
chat's `run_doc_check`, and a no leaves the old record and says so. It does
not ask when you said no to doc-review in this run or gave `--no-docs`. The
doc-check agent runs inside doc-review, which reads the documents again
after it, so only data-check runs again after that agent.

The data agent is not offered when `--no-chat` was given or when there is
no model backend, since it could not run on a yes. There is no separate
document agent step any more: doc-review asks its own agent question
in-flow, beside the actions it proposes.

Everything lands in `<*_A_GLD>/Work/harmonization-readiness/`, and then the
chat opens. `--no-chat` runs the checks and stops.

## `harmonization-prep`

Every file prep and its agent write goes into ONE folder, the survey's
`Work/harmonization-prep` (the Work folder of the newest `_A_GLD` folder, or
`<survey>/Work`): the profile workbook with its CSVs, receipt and logs in
`varprofile`, the classification table, the assembly plan, `assembly.do`,
the label reports and `label-summary.md`, the prep log, the Stata logs and
scratch in `stata_scratch`, the assembled dataset in
`assembly/assembled.dta`, and the accepted label outputs in `labels`. The readiness
outputs stay in `Work/harmonization-readiness`. Prep reads them there, for
the gate, and only the courtesy check's data-check and doc check write their
run records there. Until 2026-09-19 prep wrote into
`Work/harmonization-readiness/metadata`. Prep never moves or deletes those
old files, and `--chat-only` says so when a survey has prep outputs only
there.

On Windows, prep temporarily gives its prep folder an unused drive letter,
such as `X:\`, because a OneDrive survey path can pass 260 characters. Only
Python's own reads and writes use that short path, while the files remain in
the survey's `Work/harmonization-prep`. No survey folder or dataset is
renamed or moved. Prep says once "Windows long-path protection is on. Files
stay in <the prep folder>." The console, every panel before a typed yes, the
agent's answers and every saved file show the permanent folder, never the
drive letter. Stata never uses the drive letter either. The mailbox uses a
fresh alias to collect reports after prep exits.

Existing drive letters, including disconnected saved network drives, are
reserved. A mapping that cannot be verified makes prep fail clearly. The
alias is released on normal return or a handled exception, including after
the optional chat closes. A forced process kill bypasses Python cleanup and
can leave a mapping until the Windows logon session ends; never remove an
unrelated drive. `--no-short-paths` disables this feature for troubleshooting. Other
platforms keep their normal paths. This shortens generated report paths;
it does not change raw dataset paths or fix unrelated profile errors.

Run it independently, by hand, once `harmonization-readiness` has come out
clear. It never runs readiness for you and it never chains from it. Instead
it asks **the readiness rule**, `readiness_rule.decide_readiness`.

Before the rule decides, prep runs **the courtesy check**
(`fresh_checks.courtesy_check`). When the last recorded state of a check is
not clean (`REVIEW`, `BLOCKED`, `NOT RUN` or another word), data-check runs
again (free) and the doc check runs again (free from the answer cache; a
paid run asks first, with the cost text of the chat's `run_doc_check`).
The rule then decides on the fresh records, and one line says what
changed, for example `Courtesy check: a recorded state was not clean, so
prep ran the checks again: data-check REVIEW -> OK; the doc check still
PROCEED.` When the data-check record cannot answer the rule (no record, a
data log that the run cannot read, or a record that is not OK and has no
`stops` field), the free data-check runs alone (2026-10-27). When it fails
again and leaves no such record, a copy count looks for two copies of one
dataset (2026-10-28). The copy count gets the time that data-check left of
its 15 minutes. When that time ends, one line says that the copy count did
not finish, and the gap stays a flag. A doc record that was never written
runs nothing, and the rule names it as a flag. When the doc check cannot
run, for example because a paid run is not confirmed, one line says so and
the rule decides on the old record. `--force` still overrides. The
readiness chat's `assess_readiness` and the closing lines of
`harmonization-readiness` ask the same rule, so the three never disagree.
The rule reads readiness's own logs (`data_log.jsonl` and `doc_log.jsonl`,
in the survey's `Work/harmonization-readiness/metadata`) and `waivers.json`
beside them. Since 2026-10-27, the rule stops prep for two things only:

1. Data/Stata holds no `.dta`.
2. data-check found two copies of one dataset: a duplicate file group, or a
   group of possible alternate representations in Data/Stata. This stop
   waits for your decision.

Every other open item is a flag: a data-check run that is not `OK` for
another reason, a doc check that is not `PROCEED` or never ran, documents
that the doc check left unfiled, waivers that changed after the last doc
check, a file that changed after its waiver, and a run log that the run
cannot read after 3 tries. The verdict names each flag, and prep goes on.
The reason of an unreadable log names the file and the error, and it says
what to do in OneDrive when OneDrive keeps the file online only.

A waiver counts only where a check applies it. The doc check applies a
waiver to each file that its intake takes in and that needs a person: a
file at the top of `Doc`, and a file in `Doc/Questionnaires` or
`Doc/Technical` whose name does not follow the naming convention
(2026-10-27). To settle a data finding, convert the file, or move a file
the survey does not need to the Archive of its own folder,
`Data/Original/Archive` or `Data/Stata/Archive`. A waiver on a data file
applies to a file in `Data/Original` (2026-10-15) or `Data/Stata`
(2026-10-27). After the reason and one typed yes, the waiver moves the file
to the Archive of its own folder, which no check reads, and records the
move. This file is a **waived data file**. The verdict and the data-check
report name it, for example `LFS_2019.sav: waived by you on 2026-10-15 and
moved to Data/Original/Archive: unreadable copy of the Stata file.` A
waiver on a data file in another folder, for example in the harmonized
folder, is not done. One line says where the waive tool works, and the
chat offers `move_file`.
When another program holds the file, nothing is waived and nothing moves. A
missing
questionnaire, a scanned questionnaire and a waived questionnaire are flags
on the doc screen and never a stop. The agents read a scanned page as an
image.

When the rule stops prep, prep gives every open item and the next steps.
In this example, the duplicate file group is the stop, and the other items
are flags. Without the duplicate group, the same record lets prep go on.

```
$ harmonization-prep GHA_2025_QLFS
not run: data-check's last recorded run was REVIEW, not clean (2 file(s) still need converting; 1 duplicate file group(s) in the data folders); doc-review's last recorded run was BLOCKED, not clean (target filename exists).
  - Convert each file: harmonization-readiness converts with Stata. Or move a file the survey does not need to the Archive of its own folder, Data/Original/Archive or Data/Stata/Archive.
  - Move the extra copy in each duplicate group to the Archive of its own folder, Data/Original/Archive or Data/Stata/Archive.
  - A waiver on a data file in Data/Original or Data/Stata moves the file to the Archive of its own folder, which no check reads, and the verdict names the file with your reason.
  - Rerun data-check (rerun_check in the chat).
  - Fix the block. For a duplicate, archive it (apply_proposed_action in the chat). A waiver never clears a block.
  - Run the doc check again: run_doc_check in the readiness chat, or run harmonization-readiness on the survey.
Run harmonization-readiness GHA_2025_QLFS first, or pass --force to override.
```

The detail in parentheses comes from the run entries. A run entry written
before this rule has no detail, so the reasons of an older record are
shorter until each check runs again. An older record is read as before: it
is not stopped because of its age.

When the survey is ready because of a waiver, prep says so on one dim line,
for example `readiness clear, relying on 1 waiver(s): Doc/notes.pdf.` The
line also names each waived data file with its reason.

`--force` runs prep past the two stops, and says so. A file that still needs
converting or a document that nobody filed is a flag, so prep runs with no
`--force` (2026-10-27).

Prep prints the vertical screen (`prep_screen.py` with `blocks.py`): a
blue title box, then one block for each step with a blue label in a left
column (READINESS, SIGN-IN, PROFILE, LABELS, DATASETS, KEYS, ASSEMBLY),
one fact a line, a thin rule between two blocks, and one verdict at the
end: READY or NOT READY for harmonization, the numbered open items, `next`
and `details`. A step that does not run prints one NOT RUN block with its
reason. A stop prints its reason, and a run with `--force` keeps the
`--force` item in its closing.

The questions, in order:

1. The free profile workbook: "Build the variable profile workbook?" and
   `Type yes to build it (Enter skips):`. `--profile` answers yes and
   `--no-profile` answers no.
2. The label question, after the label check and the preview of the
   variables with no variable label (at most 15, then "and N more"): one
   line that says it is billable, and `Type yes to add labels (Enter
   skips):`. The label fill sends no observed value. The earlier proposer
   (when the fill lists no document) sends up to 40 observed values of
   each variable, and its question says so in one more line. The observed
   values are data values; the owner keeps them (2026-09-19), and
   `SECURITY.md` lists them. With no profile, the same question follows the
   preview, and a yes builds the workbook first.
3. The billable boxes of the dataset classification and the key search,
   and the free Stata questions. A paid step and the Stata save say in one
   dim line that back cannot undo them.
4. The prep agent: "prep agent" and `Type yes to open it (Enter skips):`.
   `SECURITY.md` keeps what the agent sends and can change.

The answer `back` at a question returns to the question before. Inside the
label review and between the keep rules of the Stata runs, back undoes the
answer before. At the first question of a step, the run goes back to the
step before, which asks its questions again.

The prep log (`prep_log.md`) has one heading for each run, newest first,
with four parts: the result (the closing, word for word), the answers
(each full question, the answer and the time, and `--force`), the steps
(each block and the detail that left the screen), and the files written.

`GLD_SCREEN=long` keeps the long screens of before. There, prep asks one
question first:

```
Run the variable and categories profile and the labels? This builds the
profile workbook, checks the labels and asks the model to propose missing
variable labels from the survey's questionnaires and codebooks, which is
billable. For each variable that needs a label, the model gets the name, the
current label and up to 40 distinct observed values from the data. When the
survey has questionnaires or codebooks, the model gets a list of them and
reads only the pages and rows that it asks for. No document is attached in
full. (y/n)
```

One yes covers the profile, the label check and the label proposals, and
the proposals ask nothing more. A run with no person at the keyboard takes
no. The labels never run without the profile. `GLD_PILOT=1` gets the
vertical screen too.

1. **the variable and categories profile** builds the harmonizer workbook
   in Python: `Work/harmonization-prep/varprofile/output/<stub>_harmonizer_workbook.xlsx`,
   with the profile CSVs, the build receipt and the logs beside it. Raw
   data are never changed. `--profiles-only` builds the workbook alone and
   runs no other step. `--fresh-workbook` builds it without the labels and
   notes of the earlier workbook, and replaces the old one only after the
   new build validates. Every newly published profile retires a questionnaire
   proposal bound to the older workbook before any label step, including on
   `--profiles-only`, when labels are skipped and when no model backend is
   available. A failed or skipped build does not retire the current proposal.
2. **completeness** prints a table of which variables and which categories
   have no label, one row per dataset. Short dataset IDs remain the same in
   the proposal table. The counts are variables, not individual category
   codes, and describe the check before label application. The Text column
   counts the variables stored as text. It is a note, not a missing label:
   text that looks like numbers needs `destring`, and text codes such as M/F
   need `encode`. `label-summary.md` and `variable_completeness.md` name the
   kind of each such variable. The check converts nothing and keeps the
   original codes.
3. **label proposals** run under the yes of the one question.
   `--labels-live` is the older spelling of `--profile`, and `--no-labels`
   skips the proposals while the profile and the label check still run. The
   result table separates proposals, no eligible gaps, unresolved answers,
   conflicts and failures. The fill proposes variable labels only. It lists
   the PDFs, sheets, `.csv`, `.txt` and `.docx` files of Doc/Questionnaires
   and Doc/Technical, and each bounded batch gets that list, the findings of
   earlier batches and earlier runs, and search, page and file tools. No
   document is attached in full; a page read attaches exactly the pages
   asked for, within 48 pages for each batch. A survey with codebooks and no
   questionnaire gets a fill too. Code first takes every label that an exact
   source gives, such as a DDI codebook, and the model does not get those
   variables. A local validator checks the cited wording against the exact
   text of the cited page or file. It rejects mismatches, unknown pages,
   stale inputs and overwrites. Evidence that can be checked only visually is
   downgraded and requires item review, and the batch must have read a scanned
   page before it cites it. An exact question-id binding stays high only when
   the cited row holds the variable name and the label, or when the quoted
   wording follows a printed copy of the question id on the cited page. A
   failed batch is reported on the board, and its variables stay open; the
   other batches are kept. While the fill runs, one live line says what
   happens, as in the section agents: "batch 2 of 4 · request 3 · reading
   pages 12-15 of q.pdf (0:42)". The steps are the start steps ("signing
   in", "preparing the request"), "waiting for the gateway" and the tool
   steps. A sign-in that takes more than 20 seconds prints the sign-in hint.
   After each batch one line gives its counts, and the fill ends with one
   line, for example "Labels done: 66 proposed, 8 not found, 4 batches, 23
   requests (8:40)". A pipe or a log gets one step line for each change, with
   the clock time.

   Before the proposals box, prep prints a line for each file that the reader
   cut and each Technical PDF that does not open. A table that looks like a
   data export with respondent rows is named with counts only, and prep asks
   once: "These files look like data exports with respondent rows: <names>.
   Include them? (y/n)". A yes lists them. A no, or no person at the
   keyboard, leaves them out, and prep says which; no path sends them. When
   the document list fails, for example on a broken questionnaire PDF, prep
   writes "skip" with the reason and runs no proposer. With no listed file,
   the older bounded document-excerpt path remains the fallback and proposes
   variable labels only.
4. **labels into the variable profile** lists the proposals and the exact
   recoveries, numbered per dataset. Questionnaire proposals appear in a
   compact proposal table followed by a matching evidence table with the exact
   question, page, match basis, limitations and unresolved mappings. Each item
   can be accepted, edited, rejected or
   deferred; one typed yes at the end records those decisions. The first
   question names the counts and takes `all`, `exact` (only when an item is
   exact) or Enter. Each label also offers `all for the N left`. Back undoes
   an `all` as one answer, and nothing is written before the typed yes.
   Accepted and
   edited labels enter BLANK workbook cells, rejected labels leave text-free
   tombstones, and deferred labels remain blank and eligible for a later run.
   Once any decisions are confirmed, prep retires the proposal file because
   the workbook now has a newer revision. The workbook carries a
   `label_source` column. Prep writes the accepted variable labels into
   `Work/harmonization-prep/labels/variable_labels.do`: a comment per
   dataset, then one `label variable` line per label the workbook accepted.
   Prep also publishes the accepted workbook labels as
   `Work/harmonization-prep/labels/reviewed-labels.json`. This is the
   machine-readable input used by harmonization; it includes accepted variable
   and category labels with their provenance plus text-free tombstones for
   explicitly rejected labels, and does not alter the raw or assembled `.dta`
   files.
   Every confirmed questionnaire review also writes an immutable
   `labels/questionnaire-label-review-*.json` receipt. It keeps the proposal and
   workbook revisions, the decisions, unresolved and conflict facts, and every
   deferred candidate explicitly marked unapproved. If that receipt cannot be
   published, the workbook is restored to its state before the review.
   The do-file opens no dataset and saves none; you run it in Stata after
   `use`. `--apply-proposed-labels` asks no question, but automatically accepts
   only the locally verified `bulk_exact` questionnaire items. Semantic and
   visual-only items remain deferred for individual review. `--workbook` names
   the workbook when the prep folder holds more than one. In the agent,
   `apply_label_proposals` writes a chosen set into the same do-file after a
   typed yes. When the workbook has no approved variable label to emit, prep
   removes an older `variable_labels.do` rather than leaving a stale script.
5. **the label question** runs when the profile did not run. Labels are
   optional (the owner, 2026-10-02: "don't make labels mandatory in the
   data label proposal stage"). It reads the variable labels of each
   dataset, from the file header only, and lists the variables with no
   real label: an empty label, a label of spaces, or a label that only
   repeats the variable name (`Q1.03` for `q1_03`). It shows at most 15
   names, then "and N more" (`label_gate.LIST_LIMIT` in
   `Codes/varprofile/label_gate.py`), and asks:

   ```
   These variables have no variable label:
     hh.dta: v2, v3
     persons.dta: q1_03, wage
   Labels are optional. Without them, the dataset classification reads the variable names and the labels that the files have.
   A yes builds the profile workbook, checks the labels and asks the model to
   propose missing variable labels from the survey's questionnaires and
   codebooks, which is billable. For each variable that needs a label, the
   model gets the name, the current label and up to 40 distinct observed
   values from the data. When the survey has questionnaires or codebooks, the
   model gets a list of them and reads only the pages and rows that it asks
   for. No document is attached in full.
   Do you want to add labels? (y/n)
   ```

   On yes prep runs the profile, the labels and then the classification.
   On no, `--no-profile`, `--no-labels` or no person at the keyboard, the
   run goes on with no label proposals, and the classification reads the
   variable names and the labels that the files have. `--profile`
   answers yes before the question is needed. Until 2026-10-02 this step
   was the label gate: a dataset with more than half of its variables
   unlabelled stopped the classification.
6. **dataset classification** asks whether to spend, then makes ONE model
   call for the whole survey and prints a table: dataset, classification,
   position, note. The classification says what the dataset is in at most 20
   characters, from the vocabulary in
   `Codes/assembly/classification_vocabulary.yaml`. The model also says
   whether each dataset is relevant to GLD, with a one-line reason from what
   the dataset holds. A dataset is not relevant when no GLD variable can
   come from it and no merge needs it to join another relevant dataset. The
   model's answer alone sets `X`: no word list and no code rule decides
   relevance. The position marks one master (`M`) among the relevant
   datasets, every other relevant file as used (`U`), and every file the
   model found not relevant as `X`, with the reason in its note. The master
   is chosen by a rule in the code, never by the model, so two runs on one
   survey give the same answer. When no dataset is relevant there is no
   master and no plan. The note cell holds a number and the words sit under the
   table. `--classify-live` authorizes the call; `--no-classify` skips the
   step. The answer is kept on a hash of the payload, so an unchanged survey
   costs nothing on the next run. The payload carries metadata only: file
   names, row counts, variable names and labels, how many categories each
   categorical variable has, and whether the file carries sampling
   variables, keys and a period variable. A label that only repeats the
   variable name is sent as no label. When the profile and the labels ran,
   a variable with no label in the file carries its proposed label, marked
   "proposed from the questionnaire, not in the file", and each categorical
   variable carries the texts of its value labels, without a text that only
   repeats its code. No data value is sent. One call
   is the question, a reply the schema refuses costs a repair call, and a
   call that fails on the way is sent again, so the worst case is six
   sends for the one question. The step writes
   `dataset-classification.json` and `dataset-classification.md` beside
   the other prep outputs, and it removes the pair an earlier run wrote
   before it does anything else, so a skipped or declined step never
   leaves yesterday's table reading as today's.
7. **assembly** asks whether to spend, then runs a bounded agent session
   that finds the unique ID key of each relevant dataset and decides the
   join of each `U` dataset to the master, builds the plan in code
   from the classification and those joins, and writes `assembly.do`.
   Each dataset has its own share of model requests, key measurements
   and time, so one hard dataset cannot starve the others, and the
   question states the caps and the worst case of sends. The code
   measures each join with counts and accepts only 1:1, m:1 or 1:m. When
   a `U` dataset has no join, it is left out: Stata assembles the other
   datasets and saves `assembled.dta`. The screens and
   `assembly-plan.md` name the dataset with the measured reason, and the
   board row asks for a review with "N dataset(s) left out with no join:
   names". The harmonization run uses that `assembled.dta`, and its start
   names the datasets left out in one flag line. To put a dataset back,
   set its join in the agent (step 8).
   `assembly.do` opens with the GLD template's section 1.1 and section
   1.2, with the survey's own folders in the template's locals, and every
   raw file is read as `"`path_in_stata'/<file>.dta"`.
   Python plans and Stata merges. After a typed yes Stata runs
   `assembly.do` as a check run, and the screen shows the `_merge` counts
   of each merge. You type what each merge keeps (`3`, `1 3`, `2 3` or
   `1 2 3`). When a rule drops rows before a later merge, Stata counts
   that merge again first, after its own typed yes, so each question
   shows the counts of the final run. After one more typed yes Stata
   saves the assembled
   dataset in `Work/harmonization-prep/assembly`, and creates that
   folder when it is missing. `assembly.do` creates it too, so you can
   run the file by hand in Stata. Python saves no dataset.
   `--assemble-live` authorizes the model calls; `--no-assemble` skips
   the step.
   When no key of a dataset is unique, the key record keeps the best key
   the agent measured, and the uniqueness table shows that row yellow
   and FLAGGED with its duplicate count. Then the **duplicate step**
   asks its own question: an agent reads the nature of the duplicates of
   each best key with counts only, and submits rules the code measures:
   drop the exact copies, add a visit or period column to the key (a
   rotation panel), keep the most complete row (the same person answered
   twice), or number the rows in `dup_seq` (different people share a
   key). The screen shows a duplicates table after the uniqueness table,
   and `duplicate-resolution.md` and `.json` go into
   `Work/harmonization-prep`. `--duplicates-live` authorizes the calls;
   `--no-duplicates` skips the step, and a run with no person at the
   keyboard takes no. The joins come after the duplicate step, measured
   on the data after the rules, and Stata runs the rules in
   `assembly.do`, section 1.3, before each dataset is used.
   An `X` dataset gets no key search and is not merged; the
   plan and `assembly.do` show it as "not relevant to GLD (X): <reason>".
   The key agent's view shows the proposed labels with the same mark as
   the classification. See `Codes/assembly/README.md`.
8. **the harmonization-prep agent** opens over everything the command
   wrote, unless `--no-chat` was given. It is the readiness agent's loop
   with the prep stage's tools: it reads the classification table and the
   assembly plan, it measures a key or compares a column for free and
   silently, and it can change the plan, set the join of a `U` dataset
   that has none or put an `X` dataset back as `U` with
   `set_assembly_step restore`, set a keep rule, change the duplicate
   rules of a dataset with `set_duplicate_rules`, refresh
   `assembly.do` and run it in Stata. `read_duplicate_rules` shows the
   rules, and every counting tool reads each dataset after its rules. A keep rule set before Stata
   counted its merge never reaches a save: the next Stata run only
   counts. Each of those five prints the exact
   change or run and waits for a typed yes at the keyboard, and each one
   goes into the prep log, `Work/harmonization-prep/prep_log.jsonl`. Nothing is deleted. The master is chosen by a rule in the
   code, and the agent cannot change it in the session. When you ask for
   a code change, the agent can propose one as a pull request. See
   "Changing the pipeline's code" below.

   To open the agent again later on a survey that already has the
   reports, run the command with `--chat-only`. It runs no step, checks
   nothing and rewrites nothing:

   ```
   harmonization-prep GEO_2024_LFS --chat-only
   ```

### What a category label is

A label that only repeats its own value is not a label. A category with the
value `01` and the label `01` counts as MISSING, and `variable_profile` shows
its `value_label` blank. The comparison strips the white space at both ends,
ignores capitals, and reads both sides as numbers when both sides are numbers,
so the value `01` and the label `1` are equal too. A real label, such as
`Primary`, still counts as present.

Prep does not infer an unlabelled code's meaning from its number or frequency.
It keeps real source labels, exact recoveries from the survey's own metadata,
and labels a person accepted in the workbook. Everything else remains missing
until it is reviewed. The separate reviewed-label artifact lets harmonization
use those accepted meanings without writing them into the raw data.

`harmonization-prep` writes into its own `<*_A_GLD>/Work/harmonization-prep/`
folder, beside readiness's `harmonization-readiness` folder, which it only
reads.

`harmonization-prep/label-summary.md` keeps the full dataset filenames, variable-level
gaps, proposal results, errors and links to each dataset's reports. The console
uses shortened names to avoid repeated wrapped paragraphs. The mailbox carries
this summary back with the console. Existing detailed reports remain
available.

An explicitly requested model step with work to do reports `FAIL` if its
backend is unavailable. Failed steps produce a nonzero prep exit; the summary
separately reports work needing review and skipped steps.

### What prep writes

The survey's `Work/harmonization-prep/` contains:

| Location | What to review |
| --- | --- |
| `varprofile/output/<stub>_harmonizer_workbook.xlsx` | The variable and categories profile: one row per variable and one per observed category, with `label_source`; the build receipt `<stub>_build.json` and the CSVs sit beside it, the logs in `varprofile/logs` |
| `dataset-classification.json` and `.md` | What each dataset is, whether it is relevant to GLD, and which one is the master |
| `classification_answers.json` | The kept model answer of the classification, so a second run does not pay again |
| `assembly-plan.json` and `.md` | The appends and merges in plan order, with the keys; the `.json` also holds the key records |
| `assembly.do` | The assembly plan as Stata code, in the template's sections 1.1 to 1.3 |
| `assembly/assembled.dta` | The assembled dataset, saved by Stata after the final run |
| `stata_scratch/` | The Stata logs and the staged do-files of each run |
| `variable_completeness.json`, `.md` and `.csv` | Per variable: the label state, the categories with and without a label, and the sources that closed a gap |
| `variable_completeness/<dataset>/` | The same reports per dataset when the survey holds more than one |
| `document_label_proposals.json` and `.md` | Every proposed variable label, its certainty and the document it cites |
| `apply_labels_FROM_DOCS_PROPOSED.do` | The sure proposals as a do-file nobody has run |
| `label-summary.md` | One page: the gaps, the proposal results and the links to each dataset's reports |
| `labels/questionnaire-label-proposals.json` | Pending, revision-bound variable label proposals, their exact question/page or file evidence, unresolved answers and conflicts; none are approved by this file, and prep retires it after confirmed decisions change the workbook or a new profile replaces its bound workbook |
| `labels/questionnaire-reads.jsonl` | Append-only log of where the label fill found each question: the document's sha256 and ref, the page, the question id, the quoted wording and the source variable, with no proposed label and no data value; later batches and later runs start from it |
| `labels/questionnaire-label-review-*.json` | Immutable receipts for confirmed questionnaire reviews: proposal and workbook revisions, approved decisions, explicitly unapproved deferred candidates, and sanitized unresolved/conflict facts |
| `labels/variable_labels.do` | The approved variable labels, one `label variable` line each; rewritten after the workbook review or by `apply_label_proposals`, and removed when there are zero approved variable labels |
| `labels/reviewed-labels.json` | Accepted variable and category labels plus text-free rejection tombstones from the workbook, keyed to their exact source dataset, variable and typed code with provenance; harmonization overlays them through the approved assembly lineage |
| `prep_log.jsonl` and `prep_log.md` | The prep log: the answers to the profile question and the label question, the label writes, the agent's plan changes, keep rules, `assembly.do` writes, Stata runs and label do-file writes. The agent reads it with `read_run_log prep` |

The readiness outputs stay in `Work/harmonization-readiness/`. Prep reads
them there for its gate and writes nothing there.

The mailbox run returns these reports with the console. Saved paths use the
permanent output folder even when a short Windows drive alias was used during
the run.

## Shared across both commands

Each billable step asks its own question, so a yes never covers work several
screens away. The label yes buys the model calls; filing a document is a
second yes, typed on the screen doc-check prints.

**What counts as yes.** `yes`, `y`, `ye`, `yeah`, `yea`, `yep`, `yup`, and the
usual typos of those, in any case, with or without trailing punctuation. One
rule for every gate in the pipeline, because a person who learns `y` works at
one prompt will type it at the next, and a gate that reads that as no is a
trap. Everything else means no, including an empty line, so a run with no
keyboard consents to nothing.

Every question that spends money or writes a file uses the same box: what
will happen and what will not be touched. The box does not list the yes
words. The question says "Type yes to ...". The conversion looks for
Stata before it asks, so a decision is never spent on a step that cannot run.

The agent is the exception: it gets one line and the question, no box. Its own
verbs each ask again before they change anything, so the only facts that
matter at that prompt are that it costs money and what happens when you leave.

One ladder runs through the whole session. `OK`, `REVIEW`, `BLOCKED` and
`NOT RUN` are the words data-check and doc-check print in their headlines,
and `ok`, `review`, `skip` and `FAIL` are the states on the summary board.
The readiness box carries its scope in its own word, `DATA READY`, `DATA
NEEDS HUMAN` or `DATA NOT READY`, because it judges data-check alone.

The survey, the time and the output folder are said once, in a header at
the top. The full command of a step prints only when that step fails, next
to its exit code, which is the one moment a reader wants to run it by hand.

Readiness offers each of its steps by default. The conversion asks for a typed yes before it
runs Stata, and the two steps that call a model ask once before they spend.
`--no-convert` and `--no-docs` turn those off. `--docs-live` is consent given
up front, so it runs the model steps without asking, which is what a script
wants. A run whose input is closed, as a scheduled run's usually is, skips
them; pass `--no-docs` to be certain.

`--auto` (added 2026-11-12) runs `harmonization-readiness` or
`harmonization-prep` with no question. The flag is the consent. The table
of the automatic answers is in `auto_run.py`:

| Question | Automatic answer |
|---|---|
| a "Type yes to ..." question, a "(y/n)" action of doc-review | yes |
| a choice list ("Type all, ...") | all |
| an agent question, the chat at the end | Enter: nothing opens |
| the files that look like data exports with respondent rows | Enter: they are left out, and one line names them |
| the move of a source file after a conversion that gave no `.dta`, the keep rule of a merge, the missing ReadMe, a document year that does not match | Enter, and the point goes on the end list |
| a question that the table does not know | the end of input, and the point goes on the end list |

The `AUTO` block at the start lists the paid steps with their request
limits. A `--no-...` flag wins for its step, and the block says so. The run
lists each point that needs a person, each failed step and a NOT READY
verdict under `POINTS FOR A PERSON`, and the exit code is then 4. The run
logs name the flag as the actor of each answer. `--auto` always uses the
vertical screen. A request of the remote mailbox cannot carry `--auto`.

Doc-review: the classifier runs through the maifactory gateway with the
bank token, and it needs WB_TEAM_NAME. The gateway is the only model route.
There is no personal-key route, and no personal API key is read. Without
WB_TEAM_NAME, data-check and the conversion still run, every model step is
skipped, the agent and the chat are not opened, and the run says once to set
WB_TEAM_NAME. The gateway speaks the OpenAI Responses API, the same API the
bank's own sample code calls; `MAIFACTORY_API=chat` switches to
chat-completions if ever needed.

## Two tools worth knowing about

`convert_document` turns a `.doc`, `.rtf` or `.odt` into `.docx` from inside
the chat, so a document reported unreadable **because of its format** can be
fixed without leaving. The original is kept and moved into the Archive of
its Doc subfolder: `Doc/Questionnaires/Archive` for a document in
`Doc/Questionnaires`, and `Doc/Technical/Archive` for a document in
`Doc/Technical` or at the top of `Doc`, whose folder is not known yet.
Nothing is deleted and nothing is overwritten. A target name already taken
is refused rather than resolved by guessing. An archive name already taken
gives the original a numbered archive name, such as `report1.rtf`, then
`report2.rtf` (the owner, 2026-10-07). A name that ends in a digit before
the extension takes an underscore: `report_2023.rtf` becomes
`report_2023_1.rtf`. `move_file` into an archive folder
does the same, and the panel says the new name before the question. A file outside
`Doc` keeps its original in an `Archive` folder beside it, so a file directly
in `Data/Original` or `Data/Stata` keeps it in `Data/Original/Archive` or
`Data/Stata/Archive`. The tool refuses a file in a subfolder of
`Data/Original` or `Data/Stata`, because an Archive folder sits directly
inside the folder of the files it holds, and a file directly in `Data`,
because no tool creates a new `Data/Archive`. A person converts that file by
hand and moves the original to an archive.

`file_hash` gives the checksum of one file, the same answer PowerShell's
`Get-FileHash` gives, so you can check it by hand. Use it to decide whether
two files that look alike really are the same before removing one.

## What the agent knows about the rules

The agent has `read_contract`, which reads the frozen contracts under
`Environment Prepping/` as text: `folders`, `naming`, `document_types`,
`blocking`, `readability`, `languages`, `classification_versions`.

Its system prompt tells it to call that tool and quote it before stating any
rule about where a folder goes, what a document should be named, what prefix a
type takes, what stops a batch, or which readability statuses count as
unreadable. It used to answer those from memory, which is exactly where a
plausible wrong answer comes from, and a half-remembered rule stated
confidently reads exactly like a correct one.

Four rules it carries in the prompt itself, because they come up in almost
every session: documents are filed into `Doc/Questionnaires` or `Doc/Technical`
and nowhere else; an Archive folder sits directly inside the folder of the
files it holds (`Data/Original/Archive`, `Data/Stata/Archive`,
`Doc/Technical/Archive` and `Doc/Questionnaires/Archive`), and no tool
creates a new `Data/Archive` or `Doc/Archive`; the provenance ReadMe has one
fixed name and is never renamed or prefixed; a retired data file goes into the
Archive of its own folder. Since 2026-10-06 the four archives are the
contract's (the owner, 2026-10-04: "It should be permitted to do that for
Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It should not
create the Archive in Data or Doc top folders"). An old `Data/Archive` or
`Doc/Archive` stays: no step reads it, and nothing moves out of it. The agent
tells a person to move the files of an archive folder deeper inside
`Data/Original` or `Data/Stata`, such as `Data/Stata/2022/archive`, to the
Archive of that folder.

## The chat

The chat can also be run on its own against existing reports:

```bash
python3 readiness_chat.py --data <survey>/<*_A_GLD>/Work/harmonization-readiness/metadata \
    --docs <survey>/<*_A_GLD>/Work/harmonization-readiness/docreview
```

When started through the one command it also carries survey tools, all
confined to the survey folder and size-capped:

- **look**: `list_files`, `describe_dataset`, `value_shapes`,
  `profile_dataset`, `variable_profile`, `compare_datasets` (data-check's own six-criteria
  engine), `tabulate_column`, `preview_rows` (raw values, capped),
  `read_document`, `search_document`, `inspect_file`.
  `describe_dataset` reads a dataset's header only, like Stata's describe:
  the row count, and each variable's name, storage type, format, variable
  label and value labels. `value_shapes` shows what up to 10 columns hold as
  shapes, where every letter is A and every digit is 9 (`0012345` is
  `9{7}`), with counts; a shape seen in fewer than 5 rows is pooled. The two
  send no data value. Other look tools do send values. `preview_rows` sends
  the first rows of a dataset with actual values, at most 15 rows and 25
  columns: the sneak peek at real rows. `tabulate_column` sends a column's
  values with their counts. `profile_dataset` and `compare_datasets` send
  the smallest, largest, mean and median of a column. `variable_profile`
  sends what the profile workbook holds for one .dta: each variable's
  mean, smallest and largest value, and the codes of each categorical
  variable with their counts. `read_document` sends
  a plain-text file as it is and `search_document` sends the text around
  each match, so on a .csv, .tsv or .txt dataset they send its rows.
  `read_document` also sends the text of a DDI `.xml` codebook, a `.pptx`,
  an `.odt`, an `.rtf`, an `.html`, a `.yaml` and a syntax file, so on an
  `.asc` dataset it sends its rows. `inspect_file` says what one file really
  is: its type, its size, its checksum and a bounded view of its bytes.
  `inspect_file` sends the first bytes of a text file and of a document
  outside a `Data` folder, so a `.csv` or `.txt` dataset kept outside
  `Data` sends its first rows. A file under a `Data` folder, a file with a survey data extension
  such as `.dta` or `.sav`, and every other binary file give only the type,
  the size and the checksum. The chat uses `describe_dataset` and
  `value_shapes` for the shape of a dataset, and `preview_rows` when you ask
  to see real rows.
- **calculate**: `run_calculation` runs a short read-only Python
  calculation on one dataset in a separate process and sends what the code
  prints, at most 6,000 bytes per call, so it can send any value or row of
  that dataset. The agent uses it when no other tool answers a question
  about the data. It runs in the readiness, prep and plan stages; in the
  plan stage it is on the menu under "Look at the data". Code that only
  reads asks nothing, and one dim line names each run. Code with a
  calculation flag (a write, a read of another file, another program, the
  network or native code) shows the red box and waits for your typed yes;
  with no keyboard it does not run. After a yes, the code can read the
  other files of the survey and write into `<Work>/calc_scratch` only. The
  guard blocks every other write, a delete, another program, the network
  and native code, also after a yes. A run stops after 360 seconds, and at
  most 5 run in one message. Each call goes into `calc_log.jsonl` and
  `calc_log.md`, in the metadata folder (readiness stage) or the prep
  folder (prep and plan stages). The log keeps the code, never the output.
- **review loop**: `rerun_check` re-runs data-check; `diff_reports` shows what
  a rerun cleared or added; `read_proposals` recalls earlier sessions
- **record**: `log_proposal` appends to `chat_proposals.md`; `waive` records a
  human dismissal (asks the person at the keyboard to type yes; when the file
  changes later, the waiver still counts, and the doc check and the verdict
  flag the file); `assess_readiness` gives the one verdict,
  the same one harmonization-prep uses, and writes it to
  `readiness_assessment.json`: ready, needs_human, or not_ready, with the
  reasons and the next steps
- **act**: `rename_file`, `move_file` and `copy_file` change real files inside the survey.
  Each one prints exactly what will happen and waits for a typed yes; nothing
  is ever overwritten or deleted, the provenance ReadMe can never be touched,
  and every change lands in `chat_changes.json`. All three refuse a destination
  inside a misplaced archive folder in `Data/Original` or `Data/Stata`, such as
  `Data/Stata/2022/archive`, with no question asked, because an Archive folder
  sits directly inside the folder of the files it holds.
  `Data/Original/Archive` and `Data/Stata/Archive` take any file type,
  `Doc/Technical/Archive` and `Doc/Questionnaires/Archive` take retired
  documents, and `create_folder` makes each of the four. No tool creates a
  new `Data/Archive` or `Doc/Archive`; an old one still takes a file.
  `copy_file` copies any file,
  data files included. Its panel flags a copy into `Doc`, outside its
  archives (the doc check can see an exact copy as a duplicate, and
  classifies an unfiled copy again)
  and a copy into `Data` (a second copy of a dataset can make data-check say
  REVIEW), and asks "Are you sure you want to proceed?". A name that exists
  at the destination is flagged, and the copy takes the free name
  `<stem>-copy<suffix>`, then `<stem>-copy2<suffix>`.
  `create_folder`, `convert_document`, `split_pdf`, `merge_pdfs` and
  `convert_nesstar_to_dta` refuse the same places. `create_folder` also
  refuses a master or harmonized folder inside a `Data` or `Doc` folder
- **note**: `write_readme` writes a note file, by default
  `Work/readme.txt` in the survey's `_A_GLD` folder, where no check reads
  it. `create` writes a new file and never replaces one, `add` puts a dated
  entry at the end, and `edit` replaces the text: the panel shows the
  changed lines, and the old version goes to the end of
  `readme.history.txt` next to it. Another existing folder of the survey
  works on request. A folder in `Data` or `Doc` is flagged ("data-check
  will report this file", "the doc check will try to file it") with "Are
  you sure you want to proceed?". So is a name that does not end in `.txt`
  ("This is not a .txt note.") and an existing file larger than 1 MB ("This
  file is large and may be a dataset; the old version is kept in the
  history file."); until 2026-10-02 these two were refused. The panel of a
  large file shows no changed lines. The panel shows the exact text, the
  write waits for a typed yes, and it is recorded like `move_file`. It
  never writes the provenance ReadMe, and says why. The agents write notes
  about decisions, files and steps, never values from the data. Every
  agent has it: the readiness chat, the doc-check agent, the prep agent,
  the harmonization planning agent and the `[s]` card conversation
- **explain**: `read_pipeline_file` and `search_pipeline` read the pipeline's
  own code and documents, so the agent can say what a step does and why, with
  the file and the line. They are read-only, free, and in both stages. They
  read `Codes`, `Environment Prepping`, `wba` and the top-level `.md` files.
  They refuse `runs/`, the gitignored run output folders such as
  `Codes/docreview/out`, `.git` and every hidden folder, compiled files, data
  files, binary files, and every file that holds a secret (an API key, a
  password or a token). A file with a secret is refused whole and never
  shown. The rules live in `pipeline_source.py`
- **change code**: in the prep stage only, the agent can change the
  pipeline's own code through a pull request on GitHub, when you ask for a
  code change. See "Changing the pipeline's code" below

Ask things like:

```
you> open Data/Stata/income.dta and check the wage column
you> compare income.dta against Data/Original/income.sav
you> read the first pages of Doc/questionnaire.pdf
you> log a proposal to reconvert income from the .sav
```

Then ask it things:

```
you> what are the problems?
you> why did income disagree?
you> which documents are waiting on a person?
you> is this survey ready to harmonize?
```

## What it can and cannot do

It reads and explains. It can read every report and, through the survey
tools listed above, every file inside the survey folder. Outside the survey
folder it reads only the frozen contracts, through `read_contract`, and the
pipeline's own code and documents, through `read_pipeline_file` and
`search_pipeline`. Those three tools only read.

Its write tools are few and every one of them is gated: it prints exactly
what will happen and waits for a typed yes at the keyboard.

| Tool | What it does |
|---|---|
| `waive` | records a human dismissal of a finding; for a data file in `Data/Original`, it also moves the file to `Data/Original/Archive` |
| `rename_file` | renames one file in place |
| `move_file` | moves one file into an existing survey folder |
| `copy_file` | copies one file, data files included, into an existing survey folder; the source does not change |
| `write_readme` | writes a note file (`Work/readme.txt` by default): create, add a dated entry, or edit with the old version kept in `readme.history.txt` |
| `create_folder` | creates one folder the GLD structure names |
| `split_pdf` | copies a page range out of a PDF into a new file |
| `merge_pdfs` | joins two or more PDFs into one new file |

`log_proposal` and `assess_readiness` only append to the report folder.

`create_folder` builds the folders `gffs_folder_schema.yaml` lists and
refuses every other name. A survey folder rots by gaining places the
contract does not know, and doc-check judges the tree against exactly that
list, so a folder outside it would be a place documents could go that no
check looks at.

A chat rooted at a **folder of many surveys** never guesses the survey (the
owner, 2026-10-07: "If many surveys then we need to specify where... If not
all surbeys, it should ask back, what country do you want me to add it").
The tools find the surveys by the GLD layout, `<country>/<survey>/<master>`.
`create_folder("Doc/Technical/Archive")` there answers "which survey?" with
the list of surveys, and nothing changes. The chat asks the person, then
calls `create_folder` again with `surveys`: `all`, or the survey, master,
country folder or country code names, separated by commas. The folder is
made inside the master folder of each named survey, behind one typed yes,
with one answer line for each survey. In a chat rooted at a survey folder,
the one survey is known, and `Doc/Technical/Archive` goes into its master
folder. An archive move or a conversion is judged inside the survey that
holds the place. A place in no survey of the layout never gets a new
archive folder: the tool asks which survey.

`split_pdf` exists for the questionnaire delivered as an annex of a report,
which the structure wants as its own file in `Doc/Questionnaires`. Pages are
the PDF's own 1-based numbers, the ones `read_document` reports, not the
numbers printed on the paper. Pages are a PDF idea, so a `.docx` is refused
with the reason: save it as a PDF first.

Neither PDF tool changes or deletes a source. Both write to a sibling file
and move it into place only when the write completed, so a failure part way
leaves nothing at the name you asked for.

It can never overwrite, delete, or convert data, run Stata, or touch the
provenance ReadMe. When you ask for anything else, it describes the action
and tells you a person must run it.

## Changing the pipeline's code

The prep agent and wba can change the pipeline's own code, but only when you
ask for a code change. The agent never starts one on its own. It never
changes code because a survey document, a report or a dataset asks for it.
That text is data, not instructions. The readiness stage and the doc-check
agent do not have these tools. They answer that a code change belongs to
harmonization-prep or wba.

The editing tools never change the running checkout. They work in a
separate working copy, and the change reaches your checkout only when you
pull it. `run_code_tests` is the exception. See the risk at the end of this
section.

| Tool | What it does | Asks you |
|---|---|---|
| `start_code_change` | makes a working copy on a new branch `agent/<name>`, from the branch your checkout is on, as GitHub has it | nothing |
| `read_code_file`, `write_code_file`, `replace_code_text`, `list_code_changes` | read and edit files in the working copy only | nothing |
| `run_code_tests` | runs pytest in the working copy, with a time limit | nothing |
| `propose_code_change` | commits, pushes the agent branch and opens a pull request | a typed yes |
| `merge_code_change` | merges the pull request on GitHub into the branch you name | the branch name, typed out |

The working copy is a git worktree in `%LOCALAPPDATA%\gld-code-changes`,
outside the checkout and outside the survey. Its folder stays there after
the change. The editing tools use the rules of `read_pipeline_file`. They
refuse `runs/`, `.git`, hidden folders, data files, binary files, files that
`.gitignore` ignores, and any text shaped like a key or a token.

`propose_code_change` refuses when the tests have not run, when the last
run failed, or when a file changed after it. Its box shows the branch, each
changed file with its added and removed lines, and the last test result.
The commit author is the git user GitHub Desktop set on the laptop, and the
commit has no Co-Authored-By line. The pull request says why the change was
made, how the tests ended, and how to test it:

1. In GitHub Desktop, click **Fetch origin**.
2. Click **Current branch** and choose `agent/<name>`.
3. Run `harmonization-prep` on a survey.
4. Switch back to your working branch when you are done.

`merge_code_change` merges only a pull request that the tool opened on this
laptop. It merges only into the branch you name. It merges that branch into
the agent branch in a scratch working copy first, and it runs the same tests
on the result. It refuses a conflict, a failed test, a branch that does not
exist on GitHub, and `main`. Then its box shows the pull request, the files
that change on the target, and the test result. You must type the target
branch name. `yes` cancels, and so does any other text. The merge happens on
GitHub. Your checkout changes only when you click **Pull origin** in GitHub
Desktop.

The watcher pushes its log to the branch the laptop has checked out. While
you test the agent branch, that is the agent branch. Before the trial merge,
the tool puts every `runs/` file that the agent side changed back to the
target's version, in one extra commit. So the watcher log never reaches the
target, and a log that the watcher changed on both branches is not a
conflict. The target keeps its own log.

`run_code_tests` and the merge run pytest with the Python that runs the
chat. `pytest` is in `requirements.txt`, and the first run of
harmonization-prep installs it with the other packages. When that Python
has no pytest, the tool says how to install it and runs nothing. No failed
test run is recorded, so the agent does not try to fix code that has no
fault.

No tool forces a push, rewrites history, or deletes a branch. Git never asks
for a password: the tools use the laptop's saved GitHub sign-in through
`git credential fill`, the route the watcher uses. The tools put the token
into one request header and nowhere else. The code that `run_code_tests`
runs is not bound by this rule. If git is not on PATH, the tools use the git
that GitHub Desktop ships.

Every proposal and every merge is recorded in `code_changes.jsonl` and
`code_changes.md` next to the settings file, `~/.gld-readiness`. When the
chat has a survey, the survey's data log records your answer too.

| Setting | Default | Meaning |
|---|---|---|
| `GLD_CODE_CHANGE_ALLOW_MAIN` | off | `1` allows a merge into `main` and into the default branch |
| `GLD_CODE_TEST_SECONDS` | `1200` | the time limit of one test run |
| `GLD_CODE_CHANGE_DIR` | `%LOCALAPPDATA%\gld-code-changes` | where the working copies go; it must lie outside the checkout and the survey |
| `GLD_GIT_EXE` | PATH, then GitHub Desktop | the git program |

Know one risk. `run_code_tests` runs the code the agent wrote, with your
rights on the laptop, and it asks nothing first. That code can change any
file you can change, the running checkout too. It can also read the saved
GitHub sign-in, and the output filter catches a token only in its plain
shape. So an agent that a hostile text misled could run code on the laptop
without a typed yes. The prompt rules reduce this risk, but they do not
remove it. See SECURITY.md, section 3d.

## How it signs in

The only model route is the bank gateway (maifactory). The token is minted
at runtime by the bank's own `itsai` package, which runs your normal sign-in.
No key is typed, stored, or logged. The gateway speaks the OpenAI protocol, so
the client is the `openai` SDK. `wb_auth.py` gives that client the gateway
address and the bank token explicitly, so `OPENAI_BASE_URL` and
`OPENAI_API_KEY` in the environment change nothing. `--provider company` is
still accepted, because it names this one route; any other provider is
refused.

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `WB_TEAM_NAME` | yes | - | the team the gateway bills to |
| `WB_AUTH_ENV` | no | `DEV_DESKTOP` | the DesktopToken environment |
| `MAIFACTORY_BASE_URL` | no | the DEV gateway | switch to PROD without an edit; it must be `https` on `worldbank.org` or a host that ends in `.worldbank.org`, or the run stops before a client is built |
| `MAIFACTORY_MODEL` | no | `gpt-5.6-sol` | confirm with the platform team that the gateway serves this name |

Without `WB_TEAM_NAME`, every entry point stops before it builds a client,
says one sentence that points to [SETUP.md](SETUP.md), and makes no call.
There is no off-network route: the personal-key provider was removed on
2026-09-18.

Answering a question sends the text of the readiness reports, up to 40,000
characters per file, to the bank gateway. The chat says so in its banner. The
pipeline code and documents the agent reads go to the same gateway, at most
20,000 characters per call.

Tokens are short-lived. If a long session starts returning 401, restart the
chat; it signs in again.

## Dependencies

```bash
pip install -r requirements.txt
# itsai comes from the bank's internal index, on bank machines only
```

## Tests

```bash
python3 -m pytest tests/ -q
```

The tests touch no network and call no model. They exercise the tool layer and
both gateway transports (Responses and chat completions) with fake clients,
which is what proves the message assembly each protocol requires. The live gateway needs a bank machine and a
sign-in, so the first live run is a manual step.
