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

| File | Lines | What it does |
|---|---|---|
| `data_check.py` | 2,364 | The main program. Sorts every dataset name into a bucket, compares versions, writes the review table |
| `dataset_profile.py` | 903 | Reduces one dataset to a small profile, and compares two profiles. Reads no files itself, so every comparison rule is testable by hand |
| `ensure_stata_inputs.py` | 869 | Requires something in `Data/Stata`, and drives conversion when it is missing |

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

Converting produces three things: the new `.dta` files, the conversion script
saved in `_M/Programs` so the work can be repeated or checked, and a log.

## When two versions count as the same

All of these must hold:

- the same number of rows
- the same number of columns
- the same set of variable names, in any order
- for text columns, the same spread of entry lengths, summarized at the 25th,
  50th and 75th percentiles
- for number columns, the same mean, median, minimum and maximum
- the same count of missing values, for any column type

## Three outcomes, not two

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
- **Renamed columns.** When Stata shortens a name that is too long or contains
  an illegal character, it renames it (`household_income_2019` becomes `_v1`).
  The check reproduces that rename and matches the two names, instead of
  reporting one as missing.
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
with `--metadata-dir`. Nothing is written into the raw `_M` folder.

| File | Holds |
|---|---|
| `data_check.md` | the review table, one row per dataset name, with the full reasons and the notes |
| `data_check.csv` | the same table with the reasons cell capped |
| `data_check.json` | the machine record: rows, counts, per-name detail, duplicate groups |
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

85 tests, all passing as committed.
