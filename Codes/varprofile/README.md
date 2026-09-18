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
count and in the workbook. The rule lives in `category_labels.py` and both
`completeness.py` and `python_profiles.py` use it, so the count and the sheet
always agree. The comparison strips the white space at both ends, ignores
capitals, and reads both sides as numbers when both sides are numbers, so the
value `01` and the label `1` are equal too. A real label, such as `Primary`,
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

## Outputs

Written to the report folder (the pipeline passes its metadata folder; the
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

## Writing the labels into the harmonizer workbook

`workbook_labels.py` puts the proposals somewhere a person can use them,
without touching the data.

**The raw `.dta` files are never written to by anything in this folder.** The
generated do-file has its `save` line commented out, and this step does not go
near the datasets at all. Its target is the workbook the variable profiler
builds, `<survey>/…_A_GLD/Work/…/<stub>_harmonizer_workbook.xlsx`, and inside it
two sheets: `raw_variable_profile` and `categorical_values`.

### The rule every write obeys

**A label the NSO delivered is never overwritten. Only a BLANK cell is filled.**
A survey that already says what a variable means is the authority on it, and a
proposal that argued with it would destroy the only record of what was actually
delivered.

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

It runs after the label proposals, and it is the last step of prep. By
default, the person chooses proposals and confirms the write. Only VARIABLE
labels are written. A category label is counted and reported, never proposed
and never filled in. For an unattended
prep run, `--labels-live --apply-proposed-labels` explicitly authorizes paid label
proposals and applying eligible results to empty workbook cells. The spend flag
alone does not authorize the write.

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

The workbook is found by searching the survey's `Work` folder, because the
profiler writes into its own project folder under `Work`. The interactive path
skips a missing workbook; explicit application reports failure when eligible
labels exist but no workbook is available. More than one found is ambiguous, so
none is chosen and `--workbook` names the one you mean.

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
failed profiles in Stata.
`harmonization-prep SURVEY --profiles-only` refreshes just the profiles and
the workbook, without a model call, a label write or the chat.

Add `--fresh-workbook` to explicitly discard the previous workbook's labels,
notes, approvals and custom sheets and rebuild from the raw datasets. The Python
APIs expose the same choice as `fresh_workbook=True`; the default remains review
preservation. Fresh mode still leaves the old final workbook in place until the
new build and its receipt validate, and refuses publication if someone edits the
old workbook during the run. The console, return metadata and receipt identify
the selected mode. It does not reuse failed-stage CSVs or write to raw datasets.
The legacy Stata profile engine does not support fresh mode.

Raw datasets are read only. Their exact variable names, labels, display formats
and storage types remain available. Category values are stored as text with an
explicit `value_kind` (`string` or `numeric`): string `01` stays different from
string `1`, literal `NA` stays text, and numeric values use round-trip-safe text.
Dataset names and category values are not shortened or cleaned. Statistical
classification retains the historical rules, and an empty category sheet is a
valid result. Text `strL` values are supported when the reader exposes text.

The helper scripts are copied per survey under
`<*_A_GLD>/Work/harmonization-readiness/varprofile/`. The current workbook remains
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
