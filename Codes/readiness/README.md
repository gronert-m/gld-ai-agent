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

1. **the profiles** are built by Stata from the raw datasets: the variable
   profile and the categories profile, into a harmonizer workbook under the
   survey's own `Work` folder. Stata reads the datasets and writes nothing
   back to them.
2. **completeness** prints a table of which variables and which categories
   have no label, one row per dataset.
3. **label proposals** ask whether to spend, now that the table has said how
   many datasets have a gap, and then offer to write the proposals into the
   workbook. Its own flag is `--labels-live` / `--no-labels`, not `--docs-live`
   / `--no-docs`: this command sends no document to a model at all.
4. **dataset relationships** closes the run, free and local. Stage one
   proposes which datasets belong in the GLD at all: one GLD-shaped variable
   keeps a file, and shape (a weight's decimals, age's integers, a sex-like
   two-code split) speaks every language, so a Thai survey whose variables
   are called `A1` is judged exactly like an English one. A file whose id
   links into the considered set is kept as auxiliary; twins holding the
   same people yield to the fuller twin, with the reasoning stated. Stage
   two groups the considered files into merge sets and appends between
   them, from **measured** id-value overlap, never from names alone. Stage
   three names the keys and what stands in the way: a key spelled `pid2` in
   one file, a key text on one side and numeric on the other, ids that
   match nothing. It ends with `DatasetAssembly_PROPOSED.do`, a proposal
   whose save is commented out, like the label do-files.
5. **the agent**, over everything this run wrote, unless `--no-chat`.

`harmonization-prep` writes into the SAME `<*_A_GLD>/Work/harmonization-readiness/`
folder as readiness: one data log, one doc log, one metadata folder per
survey, whichever command you happen to run.

## Consulting other survey years

In the chat, ask for a comparison in ordinary language:

> Look at the previous two LFS years. Read how they coded education and
> compare that with this year's questionnaire and variables.

The agent finds other years with the same country code and survey name.
For a current folder such as `GEO_2023_LFS`, it looks under that folder's
parent country folder. Starting from a nested raw or harmonized version
uses the same country folder. Nearby years appear first; different survey
names and the current year are excluded. When several versions exist, the
results identify them so the agent can select the relevant files.

Reference access is read-only. The active survey, output folders, and
write tools keep their original scope. The agent cites the reference year
and file, with page numbers, script line numbers, document paragraphs, or
workbook cells. It compares previous coding with the current materials
before proposing reuse. Looking at references does not automatically
change current labels or run an older do-file.

The chat has seven tools for this work:

| Tool | What it returns |
|---|---|
| `find_related_surveys` | Matching years, reference IDs, and raw/harmonized folders |
| `list_reference_files` | Files under a discovered reference, two levels at a time |
| `read_reference_file` | Bounded text from PDFs, Word files, workbooks, reports, and `.do`/`.ado` scripts; supports search and pagination |
| `profile_reference_dataset` | `.dta`/`.sav` variable names and labels, category labels, storage types, and dataset dimensions; no observation rows |
| `compare_variable_profiles` | Variables only in either selected dataset, changed variable labels/types, category-code and label differences, and available profile statistics; complete counts with paged evidence |
| `assess_do_file_reuse` | A reference program's constructed variables, their raw dependencies, target-year input evidence, adaptation candidates, and unresolved code or documentation checks |
| `preview_do_file_renames` | Proposed before/after lines for explicit raw-name mappings at recognized input positions; never edits or executes a program |

To compare profiles, ask:

> Compare this year's person dataset with the previous LFS year's person
> dataset. Show which variables exist only in either year and how variable
> labels and category labels differ. Then compare the saved variable
> profiles for changes in missingness and summary statistics.

The comparison accepts `.dta`/`.sav` files, harmonizer workbooks
(`.xlsx`/`.xlsm`), and combined variable-profile CSVs. A workbook uses its
`raw_variable_profile` and `categorical_values` sheets. If it holds several
datasets, the agent must choose the exact `source_dataset` on each side;
it should compare equivalent modules and raw or harmonized versions.
Variable names match exactly. A variable found only in one selected file
is not proof that the whole survey added, removed, or renamed it.

Dataset files are read in metadata-only mode: they supply labels and
defined category codes, not observed values or missingness statistics.
Workbooks are saved snapshots and may predate the datasets. Their category
rows describe exported observed codes, and their `label_source` values
distinguish raw labels from proposals and missing labels. Profile CSVs
provide variable fields and statistics but no category comparison. The
tool reports unavailable comparisons explicitly, including comparisons
between observed category rows and defined label maps. Counts cover the
complete selected inventories before search, status filters, or pagination;
continue at `next_offset` to inspect the remaining evidence.

### Assessing how much of a do-file can be reused

Ask for a reuse assessment with the reference harmonization program and
both years' raw datasets:

> Assess how much of the 2022 harmonization do-file I can reuse for 2023.
> For each constructed variable, show whether the inputs and logic appear
> reusable, raw names need substitution, codes or questions changed, or a
> derived variable in the new raw data could replace the old construction.
> Read both questionnaires, cite the evidence, and show proposed code edits.

The agent first traces recognized Stata constructions through intermediate
variables and conditions. It compares those raw dependencies with the target
inventory, then checks questionnaire wording, universes, routing, periods,
units, category meanings, and derived-variable definitions. Its reuse matrix
names the output, reference inputs, target inputs, recommended action, code
change, source evidence, and unresolved checks. Metadata matches alone do
not establish that the same logic applies.

| Tool finding | What the agent needs to resolve |
|---|---|
| `reuse_candidate` | Inputs have compatible metadata; confirm the questions and construction before reusing the block |
| `rename_candidate` | Check the proposed source-to-target name mapping and distinguish it from similarly labelled variables |
| `recode_review` | Inspect changed codes, labels, types, provenance, constants, or output-name conflicts |
| `derived_candidate` | Verify that an existing variable in target raw data represents the full intended construction |
| `input_gap` | Check other raw modules and possible derived alternatives; absence from one file is not absence of the concept |
| `unresolved` | Supply missing evidence or review unsupported code, ambiguous alternatives, or placeholder constructions |

Raw `.dta`/`.sav` metadata is preferred for availability checks. Saved raw
workbook/CSV profiles remain snapshots to verify against the actual data;
known harmonized output paths are rejected as evidence of raw availability.
An explicit `mappings` object can propose raw-name substitutions, such as
`{"q12": "educ_level"}`. An explicit `derived` object can propose an
alternative construction, such as `{"lstatus": "activity_status"}`. Neither
choice is applied or taken as proof of conceptual equivalence.

After reviewing a name mapping, `preview_do_file_renames` shows the affected
input references with original line numbers and before/after code. It
preserves constructed output names, quoted labels, and comments. Known raw
mutations and name collisions require manual block edits; previews of
partially understood programs remain explicitly incomplete. A preview is
not a runnable adapted do-file.

The analyzer reads UTF-8 do-files, handles common Stata constructions, and reports unsupported
syntax, macros, dataset switches, and code chains with line references.
Counts describe recognized outputs, with unknown operations reported
separately; they are not a certified percentage of the whole program that
can be reused. Identifiers, weights, labor routes, and distribution checks
still need actual diagnostics. In particular, missing labor-route questions
require target-year reconstruction before substituting a summary activity
variable. `recode ..., gen(...)` can carry unlisted values through unchanged;
the assessment asks the agent to check their resulting meanings and labels.

Paged listings and excerpts return continuation positions. Other limits,
including omitted worksheet columns or category labels, are identified
explicitly. A scanned PDF without extractable text is reported as such.
Searches are bounded; an incomplete search is not evidence that a term is
absent.

For an archive in another location, provide its directory at launch:

```bash
./harmonization-prep /path/to/GEO/GEO_2023_LFS --reference-root "/path/to/GEO archive"
```

`--reference-root` is also accepted by `harmonization-readiness`, the
standalone readiness chat, and document-review chat launches. It changes
only where the chat looks for related years. The root must exist, and the
active folder must use the `CCC_YYYY_SURVEY` name, optionally with GLD
version suffixes. Discovery stays within the chosen root, skips symlinks,
and reports scan limits. With `--no-chat`, no reference browsing occurs.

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

Every step is on by default. The conversion asks for a typed yes before it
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
