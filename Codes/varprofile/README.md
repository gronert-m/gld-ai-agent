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

## The order of trust

The whole design is that **exact beats inferred**, and the report always says
which one closed a gap.

1. **The source dataset it was converted from.** SPSS keeps variable and
   value labels; a conversion to `.dta` can silently drop them. When it does,
   the labels are not missing at all, they are sitting in the `.sav` next
   door. This is the most common cause of an unlabelled GLD dataset and the
   easiest to fix exactly.
2. **The survey's own command files.** A `.do` that says
   `label variable income "Monthly income"`, or a `.dct` dictionary, states
   the meaning as a fact. Parsed as text; nothing is executed, and
   commented-out lines are ignored.
3. **Documents that might explain the rest.** Codebooks, data dictionaries,
   questionnaires. The check finds and ranks them but does not read them: a
   label inferred from a questionnaire is a proposal for a person, not a fact.
4. **Unresolved.** Nothing in the survey explains it. That is a real finding.

## What it reports

| Status | Meaning |
|---|---|
| `complete` | Labelled, and if categorical, every observed value is labelled |
| `no_variable_label` | The variable has no description |
| `no_value_labels` | It looks categorical but carries no value labels |
| `partial_value_labels` | Some observed values fall outside the label set |

A variable that carries value labels is treated as categorical, full stop.
Where it carries none, the check guesses from the name and the number of
distinct values, and refuses to guess on identifiers: an ID is an integer
with many distinct values, which is also a category's shape.

## Outputs

Written to the run's metadata folder, never into `Data`:

- `variable_completeness.md` - the readable report
- `variable_completeness.csv` - one row per variable
- `variable_completeness.json` - the full record
- `apply_labels_PROPOSED.do` - **a proposal, not an action**

That last file is the payoff. It is a Stata do-file that reapplies every
exactly-recovered label, with a comment above each one naming the file it
came from. Nothing runs it, and it does not save the dataset: a person reads
it, and runs it if they agree. Labels are quoted for Stata (quotes doubled)
and control characters are stripped, so a hostile label cannot break out of
the string.

## Tests

```
python3 -m pytest tests/ -q
```

No model, no network. The tests build real `.sav`/`.dta` pairs to exercise
the label-loss recovery that motivates the whole check.
