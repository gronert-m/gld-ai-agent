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

## Writing the accepted labels into a do-file

The owner removed the harmonizer workbook on 2026-09-18: "No we dont need it.
Just give the agent a tool to do this". No agent read the workbook, and its
only other use was the target of the accepted labels. `build_profiles.py`,
`workbook_labels.py` and `workbook_metadata.py` are gone with it.

`label_dofile.py` now puts the accepted labels somewhere a person can use
them, without touching the data. The agent's `apply_label_proposals` tool
calls it. The tool lists the proposals as one numbered list: the model's
proposals (`proposed (sure)` and `proposed (unsure)`) and the exact
recoveries of the label check (`recovered (exact)`). A person names the
numbers, and after one typed yes the tool writes the chosen labels into

```
<*_A_GLD>/Work/harmonization-readiness/labels/variable_labels.do
```

in the survey's durable Work folder, never on prep's short drive alias. The
file has a comment that names each dataset, then one `label variable` line
per accepted label, with a comment that says where the label came from. The
labels are quoted by the same rule as `apply_labels_PROPOSED.do`: compound
double quotes when a label holds a double quote, backticks and dollar signs
removed, and the 80-character limit. A name that is not a Stata name is held
back and named.

### The rules every write obeys

- **The tool opens no dataset and the file saves none.** A person opens the
  dataset in Stata with `use` and runs its lines. Stata changes the data, and
  Python saves no dataset.
- **Only a variable with no label is offered.** A model proposal is offered
  only when the label check report beside it names the variable as having no
  label. An exact recovery exists only for such a variable. So a stale
  proposal, or a proposal for a variable the dataset does not hold, is never
  offered.
- **Only VARIABLE labels are written.** A category label is counted and
  reported, never proposed and never written.
- **Exact beats inferred.** An exact recovery takes precedence over a model
  proposal for the same variable. Two datasets with one file name in
  different folders hold both back, and conflicting exact recoveries are
  refused.
- **A second write replaces the file**, and the question and the answer both
  say so. A typed no writes nothing and is recorded in the data log.

## The variable profile, on demand

`python_profiles.py` still profiles each variable. Its rows were the two
sheets of the old workbook (`raw_variable_profile` and `categorical_values`).
The agent's `variable_profile` tool, in the readiness chat, the prep chat and
wba, returns them for one `.dta` on demand: per variable the storage type,
the variable label, the display format, the value-label set, `total_obs`,
`nonmissing`, `missing`, `distinct_nonmissing`, `mean`, `min`, `max`,
`rule_based_type`, `classification_reason` and `review_flag`, and for a
categorical variable the codes that occur with their counts and value
labels. The mean, min and max pass through the same 16-digit rendering the
workbook's CSV used, so the numbers are the workbook's numbers. The tool
sends values: the mean, the smallest and the largest value, and the codes.

Raw datasets are read only. Their exact variable names, labels, display
formats and storage types remain available. Category values are text with an
explicit `value_kind` (`string` or `numeric`): string `01` stays different
from string `1`, literal `NA` stays text, and numeric values use
round-trip-safe text. Dataset names and category values are not shortened or
cleaned. Statistical classification keeps the historical rules.

When a raw DTA has a conversion name record (`<filename>.dta.names.json`), the
profile includes `original_source_file`, `original_variable_name`,
`original_column_ordinal` and `name_mapping_status`. The `variable` field always
contains the actual Stata name. Original names are populated only after verifying
the current DTA and its original file under the sibling `Data/Original` folder.
Stale, invalid or unavailable evidence leaves the original name blank and reports
the mapping status. Neither a manifest path nor a guessed Stata rename can choose
an unrelated file.

Two frozen references in `tests/fixtures/golden/` pin the numbers:
the Stata-built workbook of 2026-09-13 and `workbook_at_2537883.json`, the two
sheets of the Python-built workbook at commit 2537883, both from fixture
survey A. `Codes/readiness/tests/test_variable_profile.py` compares the tool
with both.

`Codes/Summarized Data` still holds the Stata profiler and its workbook
scripts. Nothing in this pipeline calls them now.
