# Merge investigation playbook

This playbook tells the harmonization-prep agent, and any person, how to
investigate a merge nobody has settled yet. The rule behind every step: a
merge verdict earned by RUNNING the merge replaces a verdict guessed from
value shapes or file names.

This file lives beside the frozen contracts, but it is not one of them.
`load_contracts` reads only its 11 named files, so this file joins no
contracts fingerprint and invalidates no answer cache. That was verified
against `Codes/docreview/contracts.py` before this file was created.

## When the loop starts

Start an investigation when a person asks how two of the survey's datasets
join, and the answer is not written down anywhere. A file the survey's
documents already describe as a duplicate or an extract is not
investigated.

## The steps, in order

### 1. Read what is already known

Read `merge_investigations.json`. An earlier session may have recorded the
same hypothesis and its outcome. Never repeat a documented dead end.

### 2. Describe first

Before you propose anything, learn the candidate key columns in both
files with `run_stata`: `describe`, `codebook` on the candidates, and
`duplicates report` on the candidate key. Every run needs its own typed
yes, so keep each run small and purposeful. Do not propose a merge from
memory of the file names.

### 3. Record the hypothesis, with evidence, BEFORE the run

Call `record_hypothesis` before any merge runs. The hypothesis names the
direction and the key, for example "merge m:1 on fsu segment hhno". The
evidence field is required, and it must be non-shape evidence: a
variable label, questionnaire text, or the shape of a lookup file. A
value-shape overlap alone is not evidence; it is what the static check
already measured and found insufficient.

### 4. Run the merge and measure it

Run the merge with `run_stata` and read the `_merge` tabulation:
matched, master-only, using-only. Load data with absolute `use` paths,
keep every `save` inside a `tempfile` macro, and never write into the
raw Data folders; the guard enforces this and refuses flagged lines.
The exit code is informational. Read the r() codes and the log.

### 5. Falsify a person-level merge

A person-level merge can match on a wrong key and still look clean in
`_merge`. So a person merge is verified only after a falsification
measurement: pick a column both files share that is NOT in the key, and
measure that it agrees across matched rows. Put the result in the
measurement field of `record_outcome`. Without it, the merge is not
verified.

### 6. Stay inside the bound

The bound is three hypotheses per pair. `record_hypothesis` refuses the
fourth. Only the person at the keyboard can lift the bound, by saying so
in the conversation; only then is `override=true` justified. Each run
also has its own typed yes, so the person paces the loop.

### 7. Document both outcomes

Close every hypothesis with `record_outcome`, whichever way it went:

- **Verified.** Record the measured counts and caveats, for example
  "merges m:1 on fsu+segment+hhno; 3% of person rows unmatched, all in
  one district". Then record the finding with `log_proposal`, caveats
  included. A person decides what to do with it.
- **Dead end.** Record what was tried and what the log said, so the next
  person does not repeat the hunt.

`merge_investigations.json` and its rendered `merge_investigations.md`
in the metadata folder are the record. An investigation with no recorded
outcome is unfinished work.

## The within-file study

Some investigations have one member, not a pair. The padded hierarchical
id case is one: the question is what the padding means, not how two
files join. Record it the same way, with the single file as the pair
name. The runs are `duplicates report` on the padded key and a distinct
count of the padded versus destrung values. The conclusion is the
documented outcome.

## What the loop never does

- It never writes into the raw Data folders. The guard sets them
  read-only for every run, and every file a run creates lands in the
  Work scratch, where the run log inventories it.
- It never changes the static check's verdicts or issues. A verified
  merge the static check missed is presented as the finding it is.
- It never runs a hypothesis that was not recorded first, and it never
  records a hypothesis without evidence.
