# Merge investigation playbook

This playbook tells the harmonization-prep agent, and any person, how to
investigate a merge nobody has settled yet. The rule behind every step: a
merge verdict comes from a measurement. A guess from value shapes or file
names is not a verdict.

The agent measures with the Python tools. They are free and local, they
return counts, column types and names and never a data value, and they ask
the person nothing. The agent has no free-form Stata. Stata runs in one
place only: `test_assembly_do`, at the end, on the finished assembly.do.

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

`set_assembly_step` runs the changed plan in Python before it asks the
person. It measures the matched rows, the rows on one side only, and the
cardinality of every step, and it refuses a change that makes a join m:m.
Propose the change first. Call `set_assembly_step` only when the person
asked for it, and read the measured result back to them.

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

### 7. Test assembly.do in Stata, once, at the end

When the plan is final, `write_assembly_do` has written assembly.do from
it, and `run_assembly` has saved the Python assembled dataset, offer
`test_assembly_do`. It runs that assembly.do once in Stata, behind one
typed yes, and compares Stata's dataset with the Python one: the rows,
the columns, and the values of each shared column. It answers "match",
or it names the columns that differ and how many rows differ in each, or
it gives Stata's error code and the log lines that name the error. A
difference means the do-file and the Python run do not do the same
thing. Read the step that makes the named columns.

## The within-file study

Some investigations have one member, not a pair. The padded hierarchical
id case is one: the question is what the padding means, not how two
files join. Measure it with `measure_key` on the padded key and with
`compare_columns` for the leading zeros. The conclusion is the finding
you record.

## What the investigation never does

- It never runs free-form Stata. The Python tools measure the data, and
  Stata runs only through `test_assembly_do`.
- It never writes into the raw Data folders. `test_assembly_do` sets them
  read-only for its run, and it writes one scratch dataset under Work.
- It never changes the static check's verdicts or issues. A verified
  merge the static check missed is presented as the finding it is.
- It never proposes a join without the evidence and the measurement.
