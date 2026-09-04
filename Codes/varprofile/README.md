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
2. **The survey's own command files.** A `.do` that says
   `label variable income "Monthly income"`, or a `.dct` dictionary, states
   the meaning as a fact. The files are parsed as text; nothing is executed,
   commented-out lines are ignored, and the parser understands `///`
   continuations, `#delimit ;` blocks, compound double quotes, unquoted
   one-word labels, `quietly`/`capture` prefixes, `label drop`, the
   `replace`/`add`/`modify` options, and variable ranges and wildcards in
   `label values`. Labels on extended missing values (`.a`) are not
   carried: the sets map integers only.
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

The counts separate a gap **closed fully** by an exact source from one a
source only **helped with**: a partially recovered variable stays in the
unresolved list. Coverage is checked against every observed value; the
50-value cap in the reports is a display limit only.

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
