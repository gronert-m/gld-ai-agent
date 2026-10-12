# Merge investigation playbook

This playbook tells the harmonization-prep agent, and any person, how to
investigate a merge nobody has settled yet. The rule behind every step: a
merge verdict comes from a measurement. A guess from value shapes or file
names is not a verdict.

The agent measures with the Python tools. They are free and local, they
return counts, column types and names and never a data value, and they ask
the person nothing. The agent has no free-form Stata. Python plans and
Stata merges: Stata runs in one place only, `run_assembly_do`, on
assembly.do. No tool appends, merges or saves a dataset in Python.

This file lives beside the frozen contracts, but it is not one of them.
`load_contracts` reads only its 11 named files, so this file joins no
contracts fingerprint and invalidates no answer cache. That was verified
against `Codes/docreview/contracts.py` before this file was created.

## When the investigation starts

Start an investigation when a person asks how two of the survey's datasets
join, and the answer is not written down anywhere. A file the survey's
documents already describe as a duplicate or an extract is not
investigated.

## The steps, in order

### 1. Read what is already known

Read the assembly plan with `read_assembly_plan` and the classification
with `read_classification`. An earlier chat may have left
`merge_investigations.json` in the metadata folder; read it with
`read_report` when it is there. Never repeat a documented dead end.

### 2. Measure the candidate key columns with Python

Before you propose anything, learn the candidate key columns in both
files with the Python tools:

- `describe_datasets` gives the columns, their labels and types, the
  level of each dataset and whether a key may use each column.
- `profile_dataset` gives a profile of one file.
- `measure_key` counts the rows, the distinct combinations and the
  duplicates of one candidate key.
- `explain_duplicates` says why a key leaves duplicates and which allowed
  column would split them.
- `compare_columns` says how one column looks on each side of a join:
  the types, the leading zeros, and how many values the two sides share.
- `read_pipeline_file` shows how a step of the pipeline works.

These tools ask nothing, so use them as often as the question needs. Do
not propose a merge from memory of the file names.

### 3. Give the evidence before the proposal

Say the proposed join, its direction and its key, for example "merge m:1
on fsu segment hhno". Give the evidence for it: a variable label,
questionnaire text, or the shape of a lookup file, together with the
counts you measured. A value-shape overlap alone is not evidence.

### 4. Measure the join before it enters the plan

`set_assembly_step` measures the changed plan with counts before it asks
the person. It measures the cardinality of every step and the _merge
counts `measure_link` expects, and it refuses a change that makes a join
m:m. Nothing is merged. Propose the change first. Call
`set_assembly_step` only when the person asked for it, and read the
measured result back to them.

### 5. Falsify a person-level merge

A person-level merge can match on a wrong key and still look clean. So a
person merge is verified only after a falsification measurement: pick a
column both files share that is NOT in the key, and measure with
`compare_columns` that the two sides agree. Without it, the merge is not
verified.

### 6. Say both outcomes

Say what was found, whichever way it went:

- **Verified.** Give the measured counts and caveats, for example
  "merges m:1 on fsu+segment+hhno; 3% of person rows unmatched, all in
  one district". Record the finding with `log_proposal`, caveats
  included. A person decides what to do with it.
- **Dead end.** Say what was tried and what the measurement showed, and
  record it with `log_proposal`, so the next person does not repeat the
  hunt.

### 7. Run assembly.do in Stata, and let the person choose what to keep

When the plan is final and `write_assembly_do` has written assembly.do
from it, offer `run_assembly_do`. It runs assembly.do in Stata, behind
one typed yes, and reads the log. It answers whether the run succeeded,
with the error code and Stata's own error line when it did not. For each
merge it gives the rows with `_merge == 1`, `_merge == 2` and
`_merge == 3` and the rows after it, and for each append the rows it
added. A 1:1 or m:1 merge whose key is not unique stops Stata with
r(459), and the answer names the step and the file: the merge is not
appropriate. The answer also says where Stata's counts differ from the
counts `measure_link` expected.

Then show the person the three counts of each merge and ask what to
keep: `3`, `1 3`, `2 3` or `1 2 3`. Give a suggestion, for example `1 3`
for an m:1 join to a lookup, which keeps every survey row. Never choose
for the person. `set_merge_keep` writes the typed rule into assembly.do
as `keep if inlist(_merge, ...)`, behind its own typed yes. When every
merge has a rule that was typed from Stata's counts, `run_assembly_do`
runs the final assembly.do, and Stata saves the assembled dataset in the
survey's durable Work folder. Ask for a rule only after a Stata run
counted its step. A rule set before any run never reaches a save: the
next `run_assembly_do` is a check run, and its answer says NOT COUNTED
for the step. Show those counts and ask for the rule again.

The counts of a merge depend on the keep rules of the merges before it.
A rule that drops rows changes what reaches the later merges. Ask about
the merges in order. After a rule that drops rows, run `run_assembly_do`
again before you ask about the next merge, so the person sees counts
that hold. While a rule waits for its counts, `run_assembly_do` runs a
check run with every rule applied and saves nothing. When its answer
says CHANGED for a step, show the new counts and ask again what to keep.

## The within-file study

Some investigations have one member, not a pair. The padded hierarchical
id case is one: the question is what the padding means, not how two
files join. Measure it with `measure_key` on the padded key and with
`compare_columns` for the leading zeros. The conclusion is the finding
you record.

## What the investigation never does

- It never runs free-form Stata. The Python tools measure the data, and
  Stata runs only through `run_assembly_do`.
- It never writes into the raw Data folders. `run_assembly_do` sets them
  read-only for its run. Stata writes its log in the scratch folder under
  Work and saves the assembled dataset in Work, and nowhere else.
- It never changes the static check's verdicts or issues. A verified
  merge the static check missed is presented as the finding it is.
- It never proposes a join without the evidence and the measurement.
