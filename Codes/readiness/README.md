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
and steps run one at a time, each question asked beside the work:

1. **data-check** prints its table of datasets.
2. **conversion** shows the plan and waits for a typed yes. On a yes it runs
   Stata, then re-runs data-check, so the table you read last is the one
   that judged the new `.dta` files.
3. **the data agent** is offered once the datasets are settled and **before
   doc-review spends anything**, so you can work on the data without buying
   document classification first. Leaving it re-runs data-check, which is
   free, so anything you settle counts.
4. **doc-review** asks whether to spend on classifying, prints the doc-check
   screen with its proposed actions, offers the doc-check agent, and then
   asks one typed yes per action before anything moves. Each outcome prints
   on the spot, and the screen prints again at the end so the table shows
   the survey as it is now.
5. **the summary** prints the board and the readiness verdict, over data and
   documents only, followed by a line pointing at `harmonization-prep`.
6. **the chat**, over everything this run wrote.

The data agent is not offered when `--no-chat` was given or when there is
no model backend, since it could not run on a yes. There is no separate
document agent step any more: doc-review asks its own agent question
in-flow, beside the actions it proposes.

Everything lands in `<*_A_GLD>/Work/harmonization-readiness/`, and then the
chat opens. `--no-chat` runs the checks and stops.

## `harmonization-prep`

On Windows, prep temporarily gives its report folder an unused drive letter,
such as `Z:\`. Python and Stata use that short path while the files remain
in the survey's original `Work/harmonization-readiness` folder. No survey
folder or dataset is renamed or moved. Prep uses the same Work folder as
readiness and creates the report folders when needed. The console, workbook
links, saved profile logs and profile configuration show the permanent Work
location; the drive shortcut is used internally for file access. The mailbox
uses a fresh alias to collect reports after prep exits.

Existing drive letters, including disconnected saved network drives, are
reserved. A mapping that cannot be verified makes prep fail clearly. The
alias is released on normal return or a handled exception, including after
the optional chat closes. A forced process kill bypasses Python cleanup and
can leave a mapping until the Windows logon session ends; never remove an
unrelated drive. `--no-short-paths` disables this feature for troubleshooting. Other
platforms keep their normal paths. This shortens generated report paths;
it does not change raw dataset paths or fix unrelated profile errors.

Run it independently, by hand, once `harmonization-readiness` has come out
clear. It never runs readiness for you and it never chains from it; instead
it **reads readiness's own logs** (`data_log.jsonl` and `doc_log.jsonl`, in
the same survey's metadata folder) for the last recorded state of data-check
and doc-review. Both must read clean, `OK` and `PROCEED`, or it refuses and
names which one is not:

```
$ harmonization-prep GEO_2024_LFS
not run: doc-review's last recorded run was REVIEW, not clean.
Run harmonization-readiness GEO_2024_LFS first, or pass --force to override.
```

There is no point profiling variables in a dataset that is still going to be
converted, or labelling a survey whose documents nobody has filed. `--force`
runs it anyway, and says so.

1. **the profiles** are built in Python from the raw datasets: the variable
   profile and the categories profile, into a harmonizer workbook under the
   survey's own `Work` folder. Raw datasets are read only; there is no automatic
   retry through Stata. Refreshes preserve existing review work by default.
2. **completeness** prints a table of which variables and which categories
   have no label, one row per dataset. Short dataset IDs remain the same in
   the proposal table. The counts are variables, not individual category
   codes, and describe the check before label application. Text-coded
   variables are listed separately for review; this does not require
   converting them or changing their original codes.
3. **label proposals** ask whether to spend, now that the table has said how
   many datasets have a gap, and then offer to write the proposals into the
   workbook. `--labels-live` authorizes the model calls; writing labels is a
   separate choice. Exact source recoveries and model proposals are applied
   before the relationship stages when `--apply-proposed-labels` is given.
   The result table separates proposals, no eligible gaps, nothing found,
   unreadable documents and failures. Sure/unsure counts are variable
   proposals; the later workbook write reports individual label cells.
4. **classify dataset relationships** first presents each file's contents, role,
   population, period and measured row/variable counts. It then gives an overall
   relationship judgment, flags revised or combined releases, recommends a
   starting master with its selection criterion, and reports shared-variable
   issues, using workbook labels and available documentation.
   `--classify-live` authorizes this paid classification step; `--no-classify`
   skips it. Without either flag, an interactive run asks and an unattended
   run skips. Legacy `--interpret-live` and `--no-interpret` are aliases on
   this default path. The master is advisory: it does not remove other samples
   or modules. Classification does not search for merge keys, build datasets,
   or match GLD variables. Unknown relationships remain visible
   so a person can decide the solution.
5. **chat** explains the current classification and evidence in a read-only
   session, unless `--no-chat` was given.

Questionnaire modules contain different questions about respondents; supporting
lookup files describe codes or other reference information. Rotation panels need
documentation evidence: repeated identifiers alone do not establish repeated
people. Distinct-person cross sections can be split by sex, age or month. A
combination of relationships must state the basis for each component. The report
distinguishes evidence, inference and unknowns. Documentation-based panel
classification is part of this step; detailed rotation schedules and the human
decision about assembly remain later work.

Master recommendations use the earlier agreed criteria among comparable respondent
files: most variables for modules, most observations for pooled samples, or the
earliest documented period for time-separated files. Employment content and population
coverage are explicitly reviewed; comparable observation units constrain eligibility,
and lookups cannot become the person master. Ties use a stable filename order. If the evidence does not support a
choice, the report defers it instead of inventing one.

Revised, duplicate and already combined files are flagged separately from survey
design. A filename hint remains unverified. Documentation may establish that a
combined release exists, but does not prove it preserves every original record or
GLD-relevant variable; it does not authorize discarding the component files.

Shared columns are listed even when their values have not been compared. A bounded,
read-only local comparison is available only with identifiers supported by retrieved
documentation. It reports alignment and missingness counts, value differences and
metadata conflicts, including weights. Equal labels do not imply equal values.
The report recommends retaining the master's shared column only when the measured
comparison supports it; differences require review, and missing or ambiguous
identifiers leave the comparison unverified. No respondent values leave the local
comparison, and no raw data or weights are overwritten.

Assembly is a separate, explicit `--assemble-live` opt-in. It retains these stages:

1. **understand and group datasets** proposes an ordered plan with file roles,
   named groups, keys and evidence, then tests the complete plan locally.
2. **build dataset assembly** tests the complete plan locally, creates its
   final datasets in Python, and reads them back to check values, labels,
   formats, names and row counts. Raw files stay unchanged. An unresolved
   file, unsafe join or conflicting category definitions blocks publication
   and is reported for review. Separate valid groups can remain separate
   outputs; the agent does not force an unsupported join between them.
3. **reproduce assembly in Stata** writes a do-file. With `--verify-assembly`,
   it runs Stata and compares every output value and its metadata.
4. **find GLD variables in assembled data** searches each successfully built
   output independently for fields such as age, sex and wages. Matching one
   output never closes the search in another. Suggestions go into a separate
   assembled-data workbook, with a record of every contributing raw file and
   column. They remain suggestions for review. `--applicability-live`
   authorizes this paid step; `--no-applicability` skips it.
5. **chat** can explain the current plan, assembly checks and variable matches,
   unless `--no-chat` was given.

The assembly agent can read survey documents and receives profile metadata
and aggregate test results. Respondent rows are processed locally. The session
checks its 30-minute and 40-request budgets between turns and has bounded
retries; an active model request or local operation can finish after a budget.
Full-plan previews are limited to three. GLD matching allows one request per
output, plus any retries; matching saved answers may avoid a new request.

Every assembled output must have one row per person, or person per period for a panel.
Activity records are reshaped into wide columns while retaining all activities.
The complete declared population is reconciled against the output, including
employed and non-employed respondents. Combined-file shortcuts require a measured
coverage check for every component. Weights are preserved and pooling is flagged.

An explicit assembly run also writes `assembly/DatasetAssembly.do`, using folder macros and temporary
intermediates. `--verify-assembly` runs it in Stata and compares actual outputs with
the Python assembly. `assembly-stata.json` distinguishes a generated script from
successful verification. A requested verification failure blocks GLD matching.

GLD matching uses output labels plus the raw profile workbook through source-column
history. Original, reviewed, proposed and uncertain labels remain distinct. Conflicts
or uncertain proposals make the GLD suggestion uncertain. No workbook labels are
written into raw or assembled DTA files. A changed or ambiguous workbook blocks the
step; `--workbook` selects an explicit raw profile workbook.

The [assembly contracts and tools](../relationships/README.md) describe the schemas,
local checks, prompts and output fields. Detailed rotation schedules and assembly
design remain later work.

`--applicability-live`, `--verify-assembly` and `--write-assembly` require
`--assemble-live`. Classification and assembly run separately; `--classify-live`
cannot be combined with `--assemble-live`. Assembly permission does not authorize
paid classification. A default classification run does not run the earlier static
assembly scan or present old assembly and matching reports as current results.
An attempted but blocked assembly plan never falls back to heuristic file selection.

`harmonization-prep` writes into the SAME `<*_A_GLD>/Work/harmonization-readiness/`
folder as readiness: one data log, one doc log, one metadata folder per
survey, whichever command you happen to run.

`metadata/label-summary.md` keeps the full dataset filenames, variable-level
gaps, proposal results, errors and links to each dataset's reports. The console
uses shortened names to avoid repeated wrapped paragraphs. The mailbox carries
this summary back with the console. Existing detailed reports and workbook
review fields remain available.

### Explicit rebuild and label application

To discard the previous workbook's labels, notes, approvals and custom sheets,
rebuild both profiles from the existing raw datasets, then run the remaining prep
steps without keyboard prompts:

```sh
harmonization-prep /path/to/GEO_2024_LFS --fresh-workbook --labels-live \
  --apply-proposed-labels --classify-live --no-chat
```

`--fresh-workbook` replaces the old workbook only after the new build validates.
A failed build or a concurrent workbook edit keeps the old file. This option
does not convert, rename or overwrite raw data, and cannot be combined with
`--workbook`. For just the rebuild, use `--profiles-only --fresh-workbook`;
profile-only mode excludes paid steps, label application, verification and chat.

`--apply-proposed-labels` requires `--labels-live`. It fills eligible blank cells
from the current completeness checks and model reports, without changing labels
already present. Exact recoveries require source evidence and carry
`recovered (exact)`; model results retain `proposed (sure)` or
`proposed (unsure)`. None of these marks means a person approved the label.
An exact recovery takes precedence over a model proposal for the same code.
Ambiguous dataset names or conflicting exact recoveries prevent the write.
Without this explicit write flag, the interactive selection and confirmation
remain in place; authorizing model calls alone does not authorize workbook edits.

An explicitly requested model step with work to do reports `FAIL` if its backend
is unavailable. Requested assembly verification reports `FAIL` when Stata or
its guarded runner is unavailable, or the remaining mailbox time budget cannot
accommodate verification. Failed steps produce a nonzero prep exit; the summary
separately reports work needing review and skipped steps.

### Assembly checks and outputs

A plan can say “merge January's persons and household modules, merge February's
modules, then append both monthly outputs.” A period column distinguishes
repeated person IDs. Equally, it can append separate men's and women's samples
with different columns, then merge the combined roster with another module.
Missing columns remain missing for the relevant sample. Shared household or
lookup files can be reused across branches when the plan explicitly documents
that use; respondent rows cannot be repeated across append branches merely by
adding different tags.

Merges use the declared keys and measured `1:1`, `m:1` or `1:m` uniqueness.
Full outer joins retain unmatched records, and the report gives matched and
unmatched counts. Many-to-many joins, missing keys, implicit string/numeric
conversion, conflicting shared values and overwriting renames are refused.
Appends require a unique observation key, including period/sample tags where
needed, and compatible storage types and category definitions. Differing
variable labels are flagged, with all source descriptions retained for review.
An exclusion needs evidence; declaring a file a duplicate additionally requires
identical bytes and the same population, period and observation unit.

Plans are validated again when executed. Source hashes must stay unchanged
through reading and publication. Each output is staged and read back before the
completion manifest is written. A failed or skipped rerun retires the previous
completion marker and mapping reports. Existing workbook reviews and paid-answer
caches are preserved. The executor refuses Stata extended missing values
(`.a`–`.z`) until it has a lossless policy; it never quietly converts them to
ordinary missing. Configured row, cell and input-size limits also produce an
explicit blocker.

The survey's `Work/harmonization-readiness/` contains:

| Location | What to review |
| --- | --- |
| `metadata/relationship-classification.json` and `.md` | Default prep: dataset roles, relationship descriptions, evidence and uncertainty |
| `metadata/relationship-classification-journal.json` | Classification tool/request record |
| `metadata/relationship-plan.md` | File roles, named groups, operations, evidence and unresolved issues |
| `metadata/relationship-agent.json` | Planning outcome and request count |
| `assembly/assembly-plan.json` | The explicit ordered plan |
| `assembly/assembly-manifest.json` | Publication status, join counts, source/output hashes and column history |
| `assembly/datasets/` | Actual assembled `.dta` files |
| `assembly/DatasetAssembly.do` | Reproducible Stata merge/append/reshape steps |
| `assembly/assembly-stata.json` and `.md` | Generated versus verified status and output comparison |
| `metadata/assembled-applicability.md` | GLD matching results for each output |
| `metadata/assembled-applicability/` | Per-output profiles, proposed mappings and source-column history |
| `assembled-varprofile/` | Separate workbook for reviewing assembled-variable suggestions |

The default mailbox run returns classification reports and its journal, excluding
earlier assembly and matching reports. Explicit assembly runs return the plan,
manifest and matching reports, but never the assembled datasets. Saved paths use the permanent output folder even when a
short Windows drive alias was used during the run.

## Shared across both commands

Each billable step asks its own question, so a yes never covers work several
screens away. The classifying yes buys the model calls; filing a document is
a second yes, typed on the screen doc-check prints.

**What counts as yes.** `yes`, `y`, `ye`, `yeah`, `yea`, `yep`, `yup`, and the
usual typos of those, in any case, with or without trailing punctuation. One
rule for every gate in the pipeline, because a person who learns `y` works at
one prompt will type it at the next, and a gate that reads that as no is a
trap. Everything else means no, including an empty line, so a run with no
keyboard consents to nothing.

Every question that spends money or writes a file uses the same box: what
will happen, what will not be touched, and the sentence "Yes, y or yeah all
mean yes. Anything else means no, including Enter." The conversion looks for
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

Doc-review: on a bank machine (WB_TEAM_NAME set) the classifier runs
through the maifactory gateway with the bank token, and off the bank network
it falls back to the Anthropic API when ANTHROPIC_API_KEY is set. The company
provider speaks the OpenAI Responses API, the same API the bank's own sample
code calls; `MAIFACTORY_API=chat` switches to chat-completions if ever needed.

## Two tools worth knowing about

`convert_document` turns a `.doc`, `.rtf` or `.odt` into `.docx` from inside
the chat, so a document reported unreadable **because of its format** can be
fixed without leaving. The original is kept and moved into `Doc/archive`.
Nothing is deleted, nothing is overwritten, and a target or archive name
already taken is refused rather than resolved by guessing.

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

Three rules it carries in the prompt itself, because they come up in almost
every session: documents are filed into `Doc/Questionnaires` or `Doc/Technical`
and nowhere else; `Doc/archive` is a real folder that holds the originals of
converted documents and is never a filing destination; the provenance ReadMe
has one fixed name and is never renamed or prefixed.

## The chat

The chat can also be run on its own against existing reports:

```bash
python3 readiness_chat.py --data <survey>/<*_A_GLD>/Work/harmonization-readiness/metadata \
    --docs <survey>/<*_A_GLD>/Work/harmonization-readiness/docreview
```

When started through the one command it also carries survey tools, all
confined to the survey folder and size-capped:

- **look**: `list_files`, `profile_dataset`, `compare_datasets` (data-check's
  own six-criteria engine), `tabulate_column`, `preview_rows` (raw values,
  capped), `read_document`, `search_document`
- **review loop**: `rerun_check` re-runs data-check; `diff_reports` shows what
  a rerun cleared or added; `read_proposals` recalls earlier sessions
- **record**: `log_proposal` appends to `chat_proposals.md`; `waive` records a
  human dismissal (asks the person at the keyboard to type yes, and voids
  itself if the file changes); `assess_readiness` writes the one verdict,
  `readiness_assessment.json`: ready, needs_human, or not_ready
- **act**: `rename_file` and `move_file` change real files inside the survey.
  Each one prints exactly what will happen and waits for a typed yes; nothing
  is ever overwritten or deleted, the provenance ReadMe can never be touched,
  and every change lands in `chat_changes.json`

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
tools listed above, every file inside the survey folder, and nothing outside
it.

Its write tools are few and every one of them is gated: it prints exactly
what will happen and waits for a typed yes at the keyboard.

| Tool | What it does |
|---|---|
| `waive` | records a human dismissal of a finding |
| `rename_file` | renames one file in place |
| `move_file` | moves one file into an existing survey folder |
| `create_folder` | creates one folder the GLD structure names |
| `split_pdf` | copies a page range out of a PDF into a new file |
| `merge_pdfs` | joins two or more PDFs into one new file |

`log_proposal` and `assess_readiness` only append to the report folder.

`create_folder` builds the folders `gffs_folder_schema.yaml` lists and
refuses every other name. A survey folder rots by gaining places the
contract does not know, and doc-check judges the tree against exactly that
list, so a folder outside it would be a place documents could go that no
check looks at.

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

## How it signs in

The default provider is the bank gateway (maifactory). The token is minted at
runtime by the bank's own `itsai` package, which runs your normal sign-in. No
key is typed, stored, or logged. The gateway speaks the OpenAI protocol, so
the client is the `openai` SDK.

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `WB_TEAM_NAME` | yes | - | the team the gateway bills to |
| `WB_AUTH_ENV` | no | `DEV_DESKTOP` | the DesktopToken environment |
| `MAIFACTORY_BASE_URL` | no | the DEV gateway | switch to PROD without an edit |
| `MAIFACTORY_MODEL` | no | `gpt-5.6-sol` | confirm with the platform team that the gateway serves this name |

Off the bank network, `--provider anthropic` uses a personal Anthropic key
(`ANTHROPIC_API_KEY`, or an `ant auth login` profile) with `claude-opus-4-8`.
That path sends report content to Anthropic outside the bank network; confirm
that is allowed under bank data policy before using it.

Answering a question sends the text of the readiness reports, up to 40,000
characters per file, to whichever provider is selected. The chat says so in
its banner.

Tokens are short-lived. If a long session starts returning 401, restart the
chat; it signs in again.

## Dependencies

```bash
pip install -r requirements.txt
# itsai comes from the bank's internal index, on bank machines only
# anthropic only for --provider anthropic, off the bank network
```

## Tests

```bash
python3 -m pytest tests/ -q
```

The tests touch no network and call no model. They exercise the tool layer and
both provider loops with fake clients, which is what proves the message
assembly each protocol requires. The live gateway needs a bank machine and a
sign-in, so the first live run is a manual step.
