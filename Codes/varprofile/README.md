# Variable profile completeness check

A variable with no label is invisible to a harmonizer: the column exists,
holds values like 1, 2 and 9, and nothing on the machine says what they mean.
This check finds every such gap in a dataset, then tries to close it from the
survey's own material.

```
python3 completeness.py "C:\path\to\GEO_2024_LFS"
```

It also runs automatically inside the readiness pipeline, right after
data-check. It is free (no model calls), local, and report-only.

## Reading a pre-Unicode Stata file

Stata 13 and earlier stored strings in the code page of the machine that
wrote them, which on almost every one of them was Windows-1252. A file can
also declare UTF-8 in its header and still hold a byte that is not valid
UTF-8, which happens when such a file was upgraded or when something other
than Stata wrote it. `pyreadstat` raises `UnicodeDecodeError` on those, and
the check used to die on the file rather than report on it.

The rule, in `_read_with_fallback`:

1. Read with no encoding argument. `pyreadstat` uses what the file declares,
   which is right for every healthy file. Forcing an encoding here would
   corrupt the ones that are correct, including labels outside Windows-1252.
2. Only on `UnicodeDecodeError`, read again with `WINDOWS-1252`.

Nothing passes `errors="ignore"` or `errors="replace"`. A label that
silently loses a character is worse than one that fails loudly, because the
harmonizer carries the damaged text forward believing it.

## The order of trust

The whole design is that **exact beats inferred**, and the report always says
which source closed a gap.

1. **The dataset itself.** A label the dataset already carries is never
   overwritten by anything below.
2. **The survey's own command files and codebooks.** A `.do` that says
   `label variable income "Monthly income"`, or a `.dct` dictionary, states
   the meaning as a fact. The files are parsed as text; nothing is executed,
   commented-out lines are ignored, and the parser understands `///`
   continuations, `#delimit ;` blocks, compound double quotes, unquoted
   one-word labels, `quietly`/`capture` prefixes, `label drop`, the
   `replace`/`add`/`modify` options, and variable ranges and wildcards in
   `label values`. Labels on extended missing values (`.a`) are not
   carried: the sets map integers only. Two more exact sources join the
   same tier, each applied AFTER the do-files so a Stata statement wins
   any conflict: SPSS syntax (`.sps` with `VARIABLE LABELS` / `VALUE
   LABELS`, parsed conservatively, ranges skipped whole) and DDI
   codebook XML (the Nesstar/IHSN companion file, entity-guarded and
   size-capped, honoring its own per-dataset scoping). A refused file
   or statement is counted in the summary, never skipped silently.
3. **The source dataset it was converted from.** SPSS keeps variable and
   value labels; a conversion to `.dta` can silently drop them. When it does,
   the labels are not missing at all, they are sitting in the `.sav` next
   door. Candidates are ranked (`.sav` first) and a same-stem file that
   carries no labels at all is skipped, so an unlabelled twin never shadows
   the real source.
4. **Documents that might explain the rest.** Codebooks, data dictionaries,
   questionnaires. The check finds and ranks them but does not read them: a
   label inferred from a questionnaire is a proposal for a person, not a fact.
5. **Unresolved.** Nothing in the survey explains it. That is a real finding.

## What it reports

| Status | Meaning |
|---|---|
| `complete` | Labelled, and if categorical, every observed value is labelled |
| `no_variable_label` | The variable has no description |
| `no_value_labels` | It looks categorical but carries no value labels |
| `partial_value_labels` | Some observed values fall outside the label set |
| `string_coded` | A category stored as text ("M"/"F"); the remedy is ENCODING, and the report shows the mapping when a source states one |

The counts separate a gap **closed fully** by an exact source from one a
source only **helped with**: a partially recovered variable stays in the
unresolved list. Coverage is checked against every observed value; the
50-value cap in the reports is a display limit only.

### A label that repeats its own value is not a label

A category with the value `01` and the label `01` counts as MISSING, in the
count and in the categories `variable_profile` shows. The rule lives in
`category_labels.py` and both `completeness.py` and `python_profiles.py` use
it, so the count and the profile always agree. The comparison strips the
white space at both ends, ignores capitals, and reads both sides as numbers
when both sides are numbers, so the value `01` and the label `1` are equal
too. A real label, such as `Primary`,
still counts as present.

A string-coded variable used to read as fully labelled for this reason: the
profiler copied each string value into its own `value_label` cell. It no longer
does. A string category is labelled only when the file carries a real label for
it.

A variable that carries value labels is treated as categorical, full stop.
Where it carries none, the check guesses from the name and the number of
distinct values, borrowing the distinct-value threshold, token lists, and
anchored token matching from the Stata profiler in this repo
(`gld_var_profile`). Edge classes the profiler names separately (constants,
labelled unique codes) can still classify differently. The check refuses to
guess on identifiers and on weights: an ID is an integer with many distinct
values, which is also a category's shape, and nobody value-labels a
sampling weight.

Run the check on one survey folder at a time: the command files are
harvested from the whole folder given, so a parent folder holding several
surveys would mix their label sets.

The harvest never reads a tool's own output back in as a source. It skips
`apply_labels_PROPOSED.do`, `apply_labels_FROM_DOCS_PROPOSED.do` (a model's
proposals), every `variable_completeness/` folder, and everything under
`Work/harmonization-prep`, where prep writes `labels/variable_labels.do` with
the labels a person accepted. A second run therefore does not turn an
accepted model proposal into an exact recovery.

A variable label that only repeats the variable name (`Q1.03` for `q1_03`) is
no label, by the rule of `category_labels.is_name_as_label`. The label list
of prep counts it as no label, so the check does the same: the variable needs a label,
the label proposals are asked for it, and the report names the file's text in
`label_repeats_name`. A source label that only repeats the name closes nothing.

## Outputs

Written to the report folder (the pipeline passes its prep folder; the
command line defaults to `variable_completeness/` inside the survey), and
never into `Data` or `Programs`:

- `variable_completeness.md` - the readable report
- `variable_completeness.csv` - one row per variable
- `variable_completeness.json` - the full record
- `apply_labels_PROPOSED.do` - **a proposal, not an action**

When one survey holds several datasets, each dataset gets its own report
folder, mirroring the dataset's path so same-named files never collide.

That last file is the payoff. It is a Stata do-file that reapplies every
exactly-recovered label, with a comment above each one naming the file it
came from. Nothing runs it, and it does not save the dataset: a person reads
it, and runs it if they agree. A proposed value-label set keeps every label
the dataset already carries and only adds the missing ones. Labels are
written as valid Stata strings (compound double quotes when the text itself
contains a quote), control characters are stripped so a hostile label cannot
break out of the string, backticks and dollar signs are removed because
Stata would expand them as macros, and a variable label longer than Stata's
80-character limit is truncated. Every such alteration is declared in a
comment above the statement it touches.

## Tests

```
python3 -m pytest tests/ -q
```

No model, no network. The tests build real `.sav`/`.dta` pairs to exercise
the label-loss recovery that motivates the whole check.

## What the label proposals send

`questionnaire_label_session.py` runs the current label path. It proposes
variable labels only. It is billable, and harmonization-prep runs it only
after the yes to the profile question or at the label question, or with
`--profile` or `--labels-live`. Each batch covers at most 20 source variables.
For each one the model receives the exact dataset and variable identity,
current label, storage and profile type, the labelled category codes for
context, and a count of the unlabelled codes. An unlabelled code is never
sent, because a column with two unlabelled numbers can hold data values.

The model gets no document in full. `label_fill_sources.py` lists the
documents of Doc/Questionnaires and Doc/Technical: PDFs, sheets (`.xls`,
`.xlsx`, `.xlsm`), `.csv`, `.txt` and `.docx` files. The list gives each
file's folder, kind, size, pages or sheets with row counts, and readability.
The model decides where to look. It searches, reads a sheet or a part of a
file, or reads PDF pages; a page read attaches exactly the pages it asks for.
Each batch may read at most 48 PDF pages (`MAX_PAGES_PER_BATCH`), and whole-file
reads keep the read budget of the file tool. A survey with codebooks and no
questionnaire gets a fill too. Code first takes every label that an exact
source gives (a DDI codebook, a `.do`, `.sps`, `.dct` or the sibling `.sav`),
and the model does not get those variables. A file of the GLD harmonized
folder (`*_V<n>_A_GLD`, outside its Doc folder) is not an exact source.

The list has a data guard. Code reads each table and text file with the
reader of the file tool and counts, for each sheet, the dataset's variable
names in a row, the names in one column, the rows of one width and the rows
that are mostly numbers. A file that looks like a data export with
respondent rows (rules R1 to R7 of the label fill spec) is flagged. Prep
names it with counts only and asks one question: "These files look like
data exports with respondent rows: <names>. Include them? (y/n)". A yes
lists the files. A no, or no person at the keyboard, leaves them out, and no
path sends them, the legacy proposer included. A file that does not read
stays listed with the reader's reason.

The model must bind a source variable to one cited question or codebook
row. Each assigned source receives either a proposal or an explicit
unresolved answer. The local validator reads the exact text of every cited
PDF page or file and requires the quoted wording to occur there. The match
keeps vowel and tone marks (NFKC, casefold, and punctuation, symbols, spaces
and control characters removed). It also checks existing labels and review
decisions before it writes `labels/questionnaire-label-proposals.json`. A
page without extractable text is marked visual-only: high certainty is
downgraded to medium, and the batch must have read that page before it
cites it. An exact question-id binding stays high only when the cited file
holds the variable name and the label in one row (and no other sheet lists
the name without that label), or when the quoted wording starts at most 40
characters after a printed copy of the question id on the cited PDF page.
Otherwise the item drops to medium with a limitation, and
`--apply-proposed-labels` defers it.

Every published proposal adds one line to the append-only
`labels/questionnaire-reads.jsonl`: the document's sha256 and ref, the page,
the question id, the quoted wording and the source variable, with no
proposed label. Later batches of a run get the pages and files where earlier
batches found their questions, and later runs get the lines of the log whose
sha256 matches a listed document. A failed batch becomes one `batch_failed`
answer for each of its variables, and the other batches are kept. After 3
failed batches in a row, no further batch starts.

The proposal file is tied to the exact workbook, document list and
reviewed-label revisions and is still only a proposal. It remains while review
is pending and is retired after confirmed decisions change the workbook,
because its old input revision is then stale.

`propose_from_documents.py` remains the fallback when the document list names
no file. That older path proposes variable labels from bounded text
excerpts. Each call covers at most 25 variables and sends the name, status,
current label and up to 40 distinct observed values (`VALUE_SAMPLE`), plus at
most 80,000 characters from ranked survey documents. It does not propose
category labels, and it skips every file that the person left out.

The observed codes are aggregate profile values, not microdata rows. Numeric
categories must be finite integers. Digit-like strings may be offered.
Unlabelled nonnumeric strings remain withheld even when only two short values
occur, because cardinality alone cannot distinguish codes from free text. A
variable whose label only repeats its name still needs a label.

The owner decided on 2026-09-19 to keep the values in the call and to say
so. The profile question, the label question, the `--profile` and
`--labels-live` help, the mailbox consent `--allow-billable labels` and
`SECURITY.md` name them. `Codes/readiness/tests/test_profile_question_and_gate.py`
checks that the packet holds the values and that each of these texts names
them.

## Writing the labels into the harmonizer workbook

`workbook_labels.py` puts the proposals somewhere a person can use them,
without touching the data.

**The raw `.dta` files are never written to by anything in this folder.** The
generated do-file has its `save` line commented out, and this step does not go
near the datasets at all. Its target is the workbook the variable profiler
builds, `<survey>/…_A_GLD/Work/harmonization-prep/varprofile/output/<stub>_harmonizer_workbook.xlsx`,
and inside it
two sheets: `raw_variable_profile` and `categorical_values`.

### The rule every write obeys

**A label the NSO delivered is never overwritten. Only a BLANK cell is filled.**
A survey that already says what a variable means is the authority on it, and a
proposal that argued with it would destroy the only record of what was actually
delivered.

A variable label that only repeats the variable name says nothing, so it
counts as blank for filling. The profile builder marks such a cell `raw`,
because the text came with the dataset, and that mark does not lock it. Only a
proposal that is a real label fills it. A rebuild of the workbook keeps the
accepted label over such a cell, as it keeps one that filled a blank cell. A
real label that the source carries later wins, and the proposal goes to the
`review_archive` sheet. The builder holds a copy of the rule
(`label_repeats_name` in `build_harmonizer_workbook.py`), because its scripts
are copied into the survey and run there.

Because a proposal goes into the same cell a raw label would occupy, every row
gets a `label_source` column saying where its label came from:

| `label_source` | Means |
|---|---|
| `raw` | the label came with the dataset |
| `reviewed` | a person filled a missing label |
| `recovered (exact)` | a checked source explicitly supplies the label |
| `proposed (sure)` | a model read it out of the survey's own documents |
| `proposed (unsure)` | a model inferred it and said so |
| `missing` or (blank) | still unlabelled, and nothing was found |

Without that column the workbook would claim the dataset carries a label it does
not carry. Both `sure` and `unsure` proposals are written, because the workbook
is a review artifact a person reads, not a script that runs, and an unsure lead
with its evidence is still worth having as long as it is labelled unsure.

### How the step behaves

It runs after the label proposals, before the dataset classification. It
runs only when the variable and categories profile ran, and the profile runs
only after the yes to prep's one question (`--profile` answers it). By
default, questionnaire proposals enter a compact table, followed by a matching
evidence table showing the exact question, page, match basis, limitations and
unresolved mappings. For each item the person can accept, edit, reject or defer,
followed by one final confirmation. The first question names the counts, for
example "66 labels are proposed: 12 exact, 54 from the documents (9 marked
unsure).", and takes `all`, `exact` (only when an item is exact) or Enter, which
reviews each label. Each label also offers `all for the N left`: it accepts
that label and every later label with no answer yet. A label is marked unsure
when its certainty is medium or low, or when its mark is `proposed (unsure)`;
the final confirmation counts the accepted ones. Back undoes an `all` as one
answer, and nothing is written before the typed yes. Accepted and edited labels
are written into the workbook;
rejection records a text-free tombstone, and defer changes nothing. The same
typed yes writes accepted variable labels into the workbook and into
`Work/harmonization-prep/labels/variable_labels.do` (see below). Only
variable labels enter that Stata do-file; accepted category labels live in the
workbook and reviewed-label JSON. For an unattended prep run,
`--profile --apply-proposed-labels` explicitly authorizes paid label
proposals and the workbook write. That unattended route accepts only
`bulk_exact` items: locally verified, high-certainty, exact-question bindings
that pass the bulk rule above, with no conflict or limitation. Semantic
matches and visual-only evidence, including translated evidence whose
original wording cannot be checked, remain deferred for item review. The spend
flag alone does not authorize the write. The questionnaire review writes no
category label; category labels that a person reviewed earlier and the exact
category labels of the NSO's own files stay.

Every confirmed review publishes an immutable, content-addressed
`labels/questionnaire-label-review-*.json` receipt. It fingerprints the proposal
and resulting workbook, records the decisions and the unresolved and conflict
facts, and keeps each deferred candidate inside an explicitly
`unapproved_deferred` object. Publishing the receipt and changing the workbook
are one transaction: if the receipt fails, the workbook is restored to its
pre-review bytes. If a newer edit appeared after the review write, rollback
stops rather than overwrite that edit.

Explicit application also loads exact recoveries from the current
`variable_completeness.json` reports, including variables already fully resolved
and therefore excluded from paid model calls. Only `resolution_kind: exact`
entries with source evidence are eligible for ordinary exact proposals.
String mappings in `string_value_labels` also qualify when their own
`string_labels_source` supplies evidence, independently of that resolution
field. They describe the literal string codes in the workbook without encoding
or changing raw data. Exact recoveries take precedence over model
proposals and retain `recovered (exact)` rather than a raw or human-review mark.
Model proposals retain their confidence marks. Literal category codes remain
unchanged until matched against the workbook's declared string or numeric type.
Dataset-basename collisions across either report type withhold both datasets;
conflicting exact recoveries are rejected.

The interactive question is only asked when there is something to write. Explicit
application reports how many exact, sure and unsure labels were written. No
eligible proposals or no matching empty cells is a reported zero-write result;
an unreadable report, missing required sheet or ambiguous workbook is a failure.

The workbook is the one the profile step just built in the prep folder,
`Work/harmonization-prep`. A workbook elsewhere, such as the readiness
folder of the layout before 2026-09-19, is not a target. The interactive path
skips a missing workbook; explicit application reports failure when eligible
labels exist but no workbook is available. More than one in the prep folder
is ambiguous, so none is chosen and `--workbook` names the one you mean. A
workbook named in its durable spelling is read and written through the
temporary drive alias of the run, and every path on the screen names the
durable folder.

The machine-readable `labels/reviewed-labels.json` snapshot is bound to the
profile receipt and its embedded workbook build marker. A workbook cell still
marked `raw` is reported as source data only when its text exactly matches the
label in that receipt's hash-bound profile CSV; changed text is reported as
human reviewed. An explicit label-specific rejection is retained as a
text-free tombstone for the exact source variable or typed category code, so
harmonization cannot restore the rejected meaning from assembled metadata.

### Two properties worth knowing

**It is idempotent.** A second run finds the cell already filled, leaves it
alone, and does not re-mark a row an earlier run decided. That last part matters:
a naive rule would see the non-blank cell on run two and call it `raw`, losing
the fact that a model wrote it.

**A person's own words win.** `apply` recomputes the plan against the file as it
is at that moment, so a label somebody typed into the workbook between the
question and the answer is kept. When its prior mark was `missing`, the filled
cell is marked `reviewed`.

## Building the profiles

`build_profiles.py` builds profiles in Python. Both the default and `auto`
select Python, including on machines with Stata installed. Prep does not retry
failed profiles in Stata. Prep builds the profile after the yes to its one
question, "Run the variable and categories profile and the labels?", or after
a yes to the label question, "Do you want to add labels? (y/n)".
`harmonization-prep SURVEY --profiles-only` refreshes just the profiles and
the workbook, without a model call, a label write or the chat.

Every successfully published profile workbook retires a questionnaire proposal
bound to the older workbook before the label stage starts. This also happens
when labels are skipped, no model backend is available, or `--profiles-only`
was requested. A failed or skipped profile build leaves the still-current
proposal alone.

The owner removed the workbook on 2026-09-18 and brought it back on
2026-09-19, with every output under `Work/harmonization-prep`.

Add `--fresh-workbook` to explicitly discard the previous workbook's labels,
notes, approvals and custom sheets and rebuild from the raw datasets. The Python
APIs expose the same choice as `fresh_workbook=True`; the default remains review
preservation. Fresh mode still leaves the old final workbook in place until the
new build and its receipt validate, and refuses publication if someone edits the
old workbook during the run. The console, return metadata and receipt identify
the selected mode. It does not reuse failed-stage CSVs or write to raw datasets.
The legacy Stata profile engine is disabled because it cannot publish the
verified receipt and embedded workbook build marker required by reviewed-label
lineage. Callers must use the Python engine.

Raw datasets are read only. Their exact variable names, labels, display formats
and storage types remain available. Category values are stored as text with an
explicit `value_kind` (`string` or `numeric`): string `01` stays different from
string `1`, literal `NA` stays text, and numeric values use round-trip-safe text.
Dataset names and category values are not shortened or cleaned. Statistical
classification retains the historical rules, and an empty category sheet is a
valid result. Text `strL` values are supported when the reader exposes text.

The helper scripts are copied per survey under
`<*_A_GLD>/Work/harmonization-prep/varprofile/`. The current workbook remains
in `output/<stub>_harmonizer_workbook.xlsx`. Each invocation stages its CSVs and
candidate files separately under `output/builds/<build_id>/`; failed stages
remain available for diagnosis and never replace the previous workbook.

`output/<stub>_build.json` records a successful build: its invocation ID, schema
version, exact input fingerprints, artifact paths and output fingerprints. The
caller verifies this receipt and every artifact; an existing workbook or a
changed timestamp alone cannot establish success. Receipt hashes describe the
workbook at publication; subsequent human review edits are expected and are
preserved on the next refresh. Source changes detected during the build prevent
publication. An OS-owned lock serializes Python builds, and a final fingerprint
check protects review edits made during refresh.

Every new table is validated before publication, including first builds. Review
notes, approvals and custom sheets survive unchanged identities; changed source
information retains history and marks affected variables for review. Ambiguous
legacy string codes that Excel previously stored as numbers are rejected during
review-preserving refreshes rather than guessed. An explicitly requested fresh
workbook bypasses those old review identities. Text beyond Excel's
32,767-character cell limit is also rejected,
with the complete generated CSV retained and the previous workbook intact.

A failed profile step returns failure, reports its actual error and log, and
blocks label writes to the old workbook. A full prep run can still perform
independent checks that read raw datasets directly. Its overall status remains
failed if the requested profile refresh failed.

The historical Stata fixture remains a statistical reference. Tests compare
classification, observation counts and summary statistics against it; they no
longer require reproducing its truncated strings or inferred Excel code types.
Lossless identities are tested through real DTA-to-CSV-to-workbook refreshes.

When a raw DTA has a conversion name record (`<filename>.dta.names.json`), the
variable profile can include `original_source_file`, `original_variable_name`,
`original_column_ordinal` and `name_mapping_status`. The `variable` field always
contains the actual Stata name. Original names are populated only after verifying
the current DTA and its original file under the sibling `Data/Original` folder.
Stale, invalid or unavailable evidence leaves the original name blank and reports
the mapping status. Neither a manifest path nor a guessed Stata rename can choose
an unrelated file. Changed original-name evidence keeps review history and marks
the affected variable for review.

The producer reads each DTA once for both profiles and prints progress for each
dataset. It checks inputs, name records and the review workbook again before
publication so a concurrent change cannot silently enter the published build.

## The accepted labels in a do-file

`label_dofile.py` writes the accepted labels into

```
<*_A_GLD>/Work/harmonization-prep/labels/variable_labels.do
```

Prep writes it after the workbook write, under the same typed yes: every label
the workbook carries as `recovered (exact)`, `proposed (sure)` or `proposed
(unsure)`, the ones an earlier run wrote included, so the do-file and the
workbook agree. The agent's `apply_label_proposals` tool writes a chosen set
into the same file after its own typed yes. The file has a comment that names
each dataset, then one `label variable` line per accepted label, with a
comment that says where the label came from. The labels are quoted by the
same rule as `apply_labels_PROPOSED.do`: compound double quotes when a label
holds a double quote, backticks and dollar signs removed, and the
80-character limit. A name that is not a Stata name is held back and named.

- **The do-file opens no dataset and saves none.** A person opens the dataset
  in Stata with `use` and runs its lines. Stata changes the data, and Python
  saves no dataset.
- **Only a variable with no label is offered.** A model proposal is offered
  only when the label check report beside it names the variable as having no
  label.
- **A write replaces the file.** The prep write and the tool both say so.
- **Zero accepted variable labels retires the file.** If the workbook has no
  approved variable labels to emit, prep removes an older `variable_labels.do`
  so a stale script cannot look current beside an empty reviewed-label artifact.

## The label list

`label_gate.py` reads the variable labels of each dataset, from the file
header only, and returns counts and the names of the variables with no real
label. harmonization-prep runs it before the dataset classification when the
profile did not run. It lists at most `LIST_LIMIT` (15) names, then "and N
more", and asks "Do you want to add labels? (y/n)". Labels are optional (the
owner, 2026-10-02: "don't make labels mandatory in the data label proposal
stage"), so a no goes on to the classification. A label is not real when it
is empty, when it holds only spaces, or when it only repeats the variable
name: `category_labels.is_name_as_label` compares the two after case folding
and after removing every character that is not a letter or a digit, so
`Q1.03` repeats `q1_03`. Until 2026-10-02 this was the label gate: a dataset
with more than half of its variables unlabelled stopped the run.

## Variables stored as text

The label check (`completeness.py`) marks a variable whose values are stored
as text with the status `string_coded` and the field `text_kind`. It is a
note about the storage, not a missing label. `numbers_as_text` means the
values look like numbers ("1", "02"): destring it, and check for leading
zeroes first. `text_codes` means codes such as M/F: encode it, after a review
of the mapping. `variable_completeness.md` says the kind on the row of each
such variable, and prep's `label-summary.md` lists the variables of each
kind.

The classification payload and the key agent's view apply the same name rule
and the value rule of `category_labels.is_value_as_label`, so a label that
repeats the name and a category `1 = 1` show as no label. When the profile and
the labels ran, both show each proposed label marked
`category_labels.PROPOSED_MARK`, "proposed from the questionnaire, not in the
file" (`label_dofile.proposed_labels`). A proposed label that only repeats
the name is no label either, and the variable shows no label and no mark.

## The variable profile, on demand

The agent's `variable_profile` tool, in the readiness chat, the prep chat and
wba, returns the rows of the two workbook sheets for one `.dta` on demand: per
variable the storage type, the variable label, the display format, the
value-label set, `total_obs`, `nonmissing`, `missing`, `distinct_nonmissing`,
`mean`, `min`, `max`, `rule_based_type`, `classification_reason` and
`review_flag`, and for a categorical variable the codes that occur with their
counts and value labels. The tool sends values: the mean, the smallest and the
largest value, and the codes. Two frozen references in `tests/fixtures/golden/`
pin the numbers: the Stata-built workbook of 2026-09-13 and
`workbook_at_2537883.json`, the two sheets of the Python-built workbook at
commit 2537883. `Codes/readiness/tests/test_variable_profile.py` compares the
tool with both.
