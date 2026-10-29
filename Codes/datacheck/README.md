# Data check: is the survey data ready, and do the copies agree?

This runs before any harmonization. It answers two questions about a survey's
data folders:

1. Is there something in `Data/Stata` to work with, and if not, can we make it?
2. Where the same dataset exists in more than one format, do the copies actually
   hold the same data?

The second question is the reason this exists. A survey often arrives with the
same dataset saved twice, for example `income.sav` in `Data/Original` and
`income.dta` in `Data/Stata`. A bad conversion between them is silent: the file
opens, the variables are there, and one column is quietly empty. Harmonizing on
top of that produces a clean-looking dataset built on missing data.

## Where this came from

These modules were written in the GLaDA harmonization build at
`~/Downloads/GLD-Harmonization/app/scripts/`, which is not under version
control. They are committed here so the work has a history and a backup. The
copies here are byte-identical to the originals as of 2026-08-24.

If you change either copy, they will drift. Decide which one is the source of
truth before editing.

## The files

| File | What it does |
|---|---|
| `data_check.py` | Sorts dataset names into groups, compares versions and writes the review table |
| `dataset_profile.py` | Reads datasets into small summaries and compares their verified corresponding columns |
| `ensure_stata_inputs.py` | Requires something in `Data/Stata` and drives conversion when it is missing |
| `name_lineage.py` | Records and verifies original-to-Stata column names for the exact source and output files |

## How it decides

First it works out which situation the survey is in: data only in `Data/Stata`,
only in `Data/Original`, or in both.

If data sits in both folders, it builds one list of every file in both, matching
names without regard to capital letters, so `Income.dta` and `income.csv` count
as the same name. Each name then falls into a bucket:

- **A** — the name exists only as `.dta`. Nothing to do, it is already in
  Stata's format.
- **B** — the name exists as `.dta` plus at least one other format. Compare the
  versions.
- **C** — the name is not `.dta` and has no `.dta` twin. Convert it.
- **D** — several non-`.dta` files share a name with no `.dta` at all.

Converting produces the new `.dta` files, the conversion script saved in
`_M/Programs` so the work can be repeated or checked, and a log. Supported
whole-table imports also write `<filename>.dta.names.json`: a complete ordered
record of original headers and the actual names reopened from the saved DTA.
This record includes unchanged names, the importer/version/options, the selected
sheet or dataset, and SHA-256 fingerprints of both files. It is not a prediction
of Stata's renaming rules. `pyreadstat` is required to reopen the saved inventory.

The generated conversion keeps the existing Stata version setting. Older text
importers that do not report their selected encoding can establish a record for
ASCII input; non-ASCII input remains unverified when its actual decoding cannot
be established. This does not force a different encoding or importer version.

A text file is read with one rule (`name_lineage.text_delimiter`, 2026-10-26),
in the check, in the conversion and in the chat tools. A `.csv` whose header
splits into columns at a comma reads with a comma, as before. Else a header
that splits at a semicolon reads with a semicolon, and else the file reads with
a tab. A `.txt` reads with the one of comma and tab that splits its header, as
before, and with a semicolon when neither does. A semicolon file whose first
1,000 data rows hold numbers such as `1,5` and none such as `1.5` reads its
numbers with the decimal comma, and the conversion adds `decimalseparator(,)`.
When the rows hold both, the columns with `1,5` read as text, and the review
table flags them. A file whose header splits at none of these is not a table,
and its note says so in words.

## When two versions count as the same

All of these must hold:

- the same number of rows
- the same number of columns
- verified corresponding columns, or globally unique exact variable names
- for text columns, the same spread of entry lengths, summarized at the 25th,
  50th and 75th percentiles
- for number columns, the same mean, median, minimum and maximum
- the same count of missing values, for any column type

## Three outcomes, not two

Agreement here means that the measured summaries agree. It is not proof that
every cell is identical. Name verification and value comparison are separate
checks; a verified name record alone never establishes that values agree.

Excel comparison uses the first worksheet, matching the converter's selection.
A cover sheet is not silently skipped in favor of a later data sheet. Imports
whose layout cannot be established remain unchecked until an explicit selection
can be supplied. Existing DTA files are not reconverted just to invent a record.

A comparison can say the versions **agree**, **disagree**, or **could not be
checked**. The third one matters. A file the tool cannot open, such as a
Nesstar package or a spreadsheet that is really a saved error page, is recorded
as unchecked and is never counted as a difference. A difference that was never
measured is not a difference, and recording it as one would make the whole table
less trustworthy.

## Differences that look real but are not

The check knows about several harmless differences and records them as notes
rather than failures:

- **Storage type.** It compares what a column holds, not how it is stored, so
  the same number saved as a small whole number on one side and a wide decimal
  on the other is equal.
- **Renamed columns.** A verified conversion record establishes which original
  column became each actual Stata variable. It takes precedence even when an
  imported name coincides with a different original name. Without that record,
  case changes, whitespace changes and names such as `_v1` are suggestions only;
  an unresolved correspondence is reported as not checked. Changed source or
  target files invalidate the record. Duplicate headers are rejected before a
  table reader can silently rename them.
- **An identifier deliberately turned from a number into text.** The column is
  still checked, by comparing the entry lengths both sides share, so a real
  change still fails while the intended one passes.

## The one difference that is always real

A column that holds values on one side and is entirely empty on the other is
always a failure, in every pairing of formats. No format quirk is allowed to
excuse it. That is the exact problem this check exists to catch.

## Two shortcuts and two extra searches

**The fingerprint shortcut.** If two files are the same size and produce the
same fingerprint, a short code computed from the whole file, they are the same
file and the slow column-by-column comparison is skipped. Both files are still
read to compute the fingerprint; only the parsing is skipped.

**Already converted under a different name.** A source file may have been saved
as a `.dta` with a name no rule could connect, for example
`LFS_Demographics.sav` saved as `add_1.dta`. Before concluding a file still
needs converting, the check opens the `.dta` files nothing else has claimed and
compares their contents. If exactly one matches, it links the pair and reports
it as already converted. If two match, it does not guess, it flags the case for
a person.

**The same dataset stored twice.** It also looks for the opposite problem, one
dataset sitting in the folder under two names, and lists those so a person can
decide which copy to keep.

## Possible alternate representations of one dataset

One dataset can arrive in several representations. One file holds the raw
category codes. A second file holds text labels in place of the codes. A third
file holds the codes with Stata value labels. The strict comparison rejects
each pair, and that is correct. But harmonization-prep must not merge or append
them.

**Strict equivalence and a possible alternate representation are two claims.**
`compare_profiles` decides strict equivalence with the six criteria above. Its
`agrees` result still means that all six passed. `compare_possible_variants`
asks a weaker question: can the two files be one dataset stored in two ways?
Its result has `is_possible_variant`, `evidence` and `differences`. It never
says `agrees`, and it never names an authoritative file.

A pair is a possible alternate representation only when all of these hold:

- the same number of rows
- the same number of columns
- at least 95% of the columns have a unique correspondence after the safe name
  normalization
- at least five aligned numeric columns can be compared
- at least 80% of those agree on the mean, median, minimum, maximum and missing
  count, with the tolerances of the strict comparison

The safe name normalization removes case differences, surrounding whitespace
and a leading U+FEFF. It also removes the visible UTF-8 byte order mark
artifact (`ï»¿`) at the start of the first variable name. A lone `ï` there is
removed only when the rest of the name then matches exactly one name in the
other file. There is no fuzzy matching. A name that maps to two columns is
unmatched.

**Matching dimensions alone are not enough.** Two unrelated datasets can have
the same row and column counts. The name rule and the numeric rule stop that
pair.

The differences name the variable and the kind of difference, with counts where
counts exist. These are the kinds:

- category storage: codes in one file, text labels in the other
- numeric and text storage: numbers in one file, text in the other
- variable names without a unique match
- missing counts, with the two counts
- numeric summaries, with the names of the statistics that differ
- distinct counts, with the two counts
- text lengths

No difference holds a data value: no mean, median, minimum or maximum, no text
value and no label text.

**Where the check runs.** The conversion step, `ensure_stata_inputs.py`, runs it
as a third guard, after the name match and the strict content match. A source
that may be an alternate representation of an unmatched `.dta` is held back
with the action `held_back_possible_dataset_variant`, and the note names every
candidate. The hold counts like the other held-back actions: in the plan JSON,
in `conversion_history.json`, in the printed plan and on the readiness screen.
Without pandas the guard cannot run, and the hold for an unreadable source
applies, as before.

The data check, `data_check.py`, looks for groups among the top-level `.dta`
files of `Data/Stata`. The row and column counts in the file header shortlist
the pairs. Then the normalized names of the two headers must correspond. Only a
pair that passes both is profiled and compared, and a profile in the cache is
not built again. Connected pairs form one group. A pair of identical bytes
stays a duplicate finding and is not also a group. Files in an archive and
in any subfolder are not read.

**Why the conversion is held and not skipped.** A skip says that the source is
already converted, which is a claim of equivalence the evidence does not
support. A conversion writes one more copy of the same records. A hold converts
nothing, claims nothing and asks a person.

**How a reviewer resolves a group.** Choose the authoritative current dataset.
Move the alternate or superseded representations to `Data/Stata/Archive`, then
rerun harmonization-readiness. A raw source in `Data/Original` that the kept `.dta`
represents is an alternate too. Move it as well, or its conversion stays held.
No tool chooses, moves, renames or deletes a file. There is no waiver and no
exclusion list, because the files that stay active are the decision.

**What a group changes.** `data_check.json` gets the field
`possible_variant_groups`, and `counts` gets a count of the same name. Both are
absent when there is no group, so the report of such a survey is unchanged. A
group makes the status `completed_with_findings`. The screen then says REVIEW,
and the data log records REVIEW. harmonization-prep reads that state and does
not start. `data_check.md` has one section per group, and the row of each file
carries a note.

## The run log

`data_log.jsonl` holds one line per decision or change, oldest first. A run
that reads forty files and changes nothing writes one line, not forty. What
was read belongs in the review table. What was DONE belongs here.

It is JSON Lines and not one JSON array. Appending a line is a single write,
so two sessions on the same survey cannot lose each other's entries. A damaged
line costs one entry instead of the file. `data_log.md` is REBUILT from it on
every append and is never edited by hand.

Four fields are deliberately absent, because a line nobody reads is worse than
no line: the survey id, which is on the header line; `actor`, when it is the
pipeline itself; `outcome`, when it is `done`; and the human sentence, which is
built at render time from the details it would otherwise duplicate.

The check READS the log for two things, and both are things the disk cannot
say. The first is a source file the converter has now refused more than once,
because "why was this one never converted" is the question that comes up months
later. The second is a `.dta` the log says was made and the disk does not have.

The rule for every read: **the disk is the truth, the log is the memory of
intent.** Where the two disagree the disk wins, and the screen says the log
expected otherwise. The log never stops the check from doing real work.

## What it produces

Everything lands in `<_A_GLD>/Work/ai_run/metadata/`, or in the folder given
with `--metadata-dir`. Nothing is written into the raw `_M` folder. With
`--metadata-dir`, a survey with no `*_A_GLD` folder is checked too, because
the check reads only the `_M` folder (2026-10-27). Without it, such a
survey stops with one line that asks for `--metadata-dir`.

| File | Holds |
|---|---|
| `data_check.md` | the review table, one row per dataset name, with the full reasons and the notes |
| `data_check.csv` | the same table with the reasons cell capped |
| `data_check.json` | the machine record: rows, counts, per-name detail, duplicate groups, and any possible-variant groups |
| `conversion_log.md` | one line per non-`.dta` file, converted yes or no |
| `dataset_profiles.json` | the profile of every file that was opened and read |
| `data_log.jsonl` | the append-only history: every run, every conversion, every refusal |
| `data_log.md` | the same history in words, rebuilt from the `.jsonl` on every append |

The first five files are rewritten on every run and describe the survey NOW.
`data_log.jsonl` is the only one that is appended to, and it is the only place
that still knows what an earlier run did. See "The run log" below.

The review table has five columns:

| Column | Holds |
|---|---|
| Filename | the dataset name |
| Extensions | the formats present, for example `.dta, .csv` |
| Equivalence | the formats that agree, for example `.dta, .sav` when those two match but `.csv` differs |
| Reasons | why a format did not agree, or why it was not checked |
| Method | how the answer was reached: `digest`, `profile`, `read_failed`, `not_read`, `read_not_compared` |

The screen shows the same findings as a table that never wraps: one line
per dataset name with the columns dataset, formats, equivalence and issue.
A row with something to act on, or with a measured difference that did not
fail, carries a number in the issue column. The numbered list under the
table gives the full sentence. The equivalence column uses short words on
the screen: `single file` for a name with nothing to compare, `not read`
when the file to compare could not be opened or read, `not compared` when
it was read but the comparison could not settle, and `.dta x2` when two
copies of one format agree. On a console narrower than the table,
the widest column is cut with an ellipsis and no row wraps. On a terminal
the table is drawn with rich and coloured. When the output is captured, or
`GLD_PLAIN` is set, the same words print plainly.

The report also says what it did not read. Each subfolder of `Data/Original`
or `Data/Stata` gets a "Not looked in" line with its file count. The data
archives are `Data/Original/Archive` and `Data/Stata/Archive`, each directly
inside its folder, with Archive in any capitals (the owner, 2026-10-04: "It
should be permitted to do that for Doc/Technical, Doc/Questionnaire,
Data/Original, Data/Stata. It should not create the Archive in Data or Doc top
folders"). An old `Data/Archive` that a survey already has stays an archive:
the check counts it and never reads it, but no tool creates a new one. An
archive directly
inside `Data/Original` or `Data/Stata` is not a skipped folder and gets no
"Not looked in" line. A folder named archive deeper down, such as
`Data/Stata/2022/archive`, is a misplaced archive. The skipped folder that
holds it names it on its line, for example "It holds the archive folder
2022/archive. An Archive folder sits directly inside the folder of the files
it holds: Data/Original/Archive or Data/Stata/Archive. Move the files of that
folder to Data/Stata/Archive." The instruction names the Archive of the folder
that holds the skipped folder. `data_check.json` lists such folders
under `archives_inside` in the entry of the skipped folder. The key is absent
when there is none. When a row carries one of these instructions, the table
introduction in `data_check.md` adds "Move the files of a folder named archive
to Data/Original/Archive or Data/Stata/Archive instead, whichever folder holds
it." A subfolder with no folder named archive in it, such
as `Archive_2022`, keeps the plain line. The chat refuses to put a file or a
folder into a misplaced archive with `rename_file`, `move_file`,
`create_folder`, `convert_document`, `split_pdf`, `merge_pdfs`, or
`convert_nesstar_to_dta`. Until the files move, the label steps treat it as an
ordinary folder and can read its files. One exception applies. The label steps
skip a `Data/Archive` inside a survey copy below those folders, because their
skip rule matches any `Archive` folder directly inside a folder named `Data`,
`Doc`, `Data/Original` or `Data/Stata`.

When the master folder has an archive, one line per archive gives its file
count and says that the check does not read those files, for example
"Data/Stata/Archive holds 5 archived file(s). This check does not read them."
A folder spelled with other capitals gets a rename note on the same line.
`data_check.json` records an old `Data/Archive` under `archived_data`, or null
when it is absent, and `Data/Original/Archive` and `Data/Stata/Archive` under
`folder_archives`, a list that is empty when there is none. None of these
lines changes the status or the counts.

## A decision still open

As written, the check does **not** stop and wait for a person when two versions
disagree. It records the disagreement in the table and continues. Whether a
disagreement should halt the run and require a human is a decision worth making
deliberately rather than inheriting.

## Running it

```bash
cd Codes/datacheck
python3 data_check.py --help
```

The comparison tests build every profile by hand, so the comparison rules
are testable without data files. The terminal-report tests copy the scenario
folders under `tests/fixtures/datacheck` into a temporary folder and run the
check on them:

```bash
cd Codes/datacheck
python3 -m pytest tests/ -q
```

Tests include real temporary CSV, Excel and Stata files alongside hand-built
profiles, including ambiguous names, stale records and changed source files.
