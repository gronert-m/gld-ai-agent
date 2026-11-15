# Export the harmonization do-file

After the last GLD variable, the whole-survey run automatically creates the
complete do-file, tests it in Stata and saves a verified file in Programs.
There is no separate export question. Section-only runs stop after their
variable cards. You can also finalize saved work later:

```powershell
harmonization "C:\Surveys\GEO_2024_LFS" --export-do
```

This command uses the same finalization flow as the whole-survey run.
It starts from saved approvals and runs local Stata checks without a model
call. If those checks fail, the run asks one question before billable code
repair. Only a typed yes starts the repair, and each other answer keeps the
draft in Work.
The whole-survey plan discloses this separate repair budget before you
start: at most 10 extra model requests and 3 repair drafts, stopping after
3 consecutive requests without progress. These limits do not change the
maximum for the harmonization sessions shown on the plan.

The status lines show the current step: “Creating the draft do-file…”,
“Running in Stata…”, “Updating harmonization code…” when repair is needed,
and “Saving in Programs folder…” after verification. The resulting do-file
runs in Stata without Python.

## What goes into the file

The exporter starts with the pinned GLD do-file template. It fills the
survey paths, adds the approved assembly in section 1.3, and puts approved
variable code in the corresponding template blocks. Standard labels,
ordering and final cleanup remain part of the template.

The assembly comes from the saved prep plan, using the same code generator
as prep. It keeps the commands that change the data: opening files,
preparing keys, resolving duplicates, appending, merging, handling shared
columns and applying approved row filters. Temporary files stay where a
merge needs them. Prep's progress displays, diagnostic counts and save of
the intermediate `assembled.dta` are omitted.

Each included variable must have a current, valid approval. Code-built
variables and approved automatic derivatives are included too. An old
approved attempt does not replace an unresolved current attempt. The
export report lists every variable's disposition.

Finalization reproduces saved decisions. Repair addresses the generated
program while retaining the approved constructions as the reference for
its values. It does not approve a new mapping. Use the normal
harmonization review when new evidence changes a decision.

A variable that you explicitly skipped, or that lies outside the current
run's scope, receives a correctly typed missing-value construction. Its
original source values are never silently treated as approved GLD values.
The template may drop entirely missing columns during final cleanup. An
unfinished, stale or unsupported construction keeps the export as a draft.

Source columns needed after a GLD variable replaces their original name
are preserved under separate names. Those preserved columns also survive
the final `keep`. For example, an original `lstatus` must not disappear
when the approved code creates a new `lstatus`.

## What the checks prove

The exporter runs the compact assembly and the full program in isolated
Stata runs under the survey's Work folder. The verification copies save
there, not to the production output directory. Raw datasets are inputs.

It compares the compact assembly with the confirmed `assembled.dta`,
including its columns, values and labels. A unique assembly key aligns
records, so an incidental change in tied row order is not mistaken for a
data change. It then compares each included GLD variable with a local
Python replay of its approved construction. This checks the values after
the template's final cleanup, not just whether Stata finished.

When a runnable candidate fails its checks, automatic repair can propose a
new draft and the checks run again. Publication still requires agreement
with the confirmed assembly and approved values. If Stata is unavailable,
an approval is stale, a stable row identity is unavailable, or repair does
not produce a verified result within its limits, the draft and reports
remain in Work. The command reports the reason and their location.
You can supply Stata explicitly when needed:

```powershell
harmonization "C:\Surveys\GEO_2024_LFS" --export-do --stata-exe "C:\Program Files\Stata19\StataMP-64.exe"
```

Use the path to your own Stata installation.

## Where the outputs go

Each finalization creates a separate folder under
`Work/harmonization/full-test-run/<run-id>`. Its `iteration-001` folder
contains the initial candidate, export manifest, readable report and
verification result. Each repair gets its own numbered iteration, keeping
the previous drafts and their evidence. Saved proposals and approvals
remain in their original folders.

Only a complete candidate that passes verification is copied to the
survey version's Programs folder. An existing file at the destination is
never overwritten. A deliberate skip can be part of a complete export;
a variable awaiting a decision cannot.

The command returns 0 after publication, 2 when a draft or unverified
candidate needs attention, and 1 when export cannot finish. The file's
verification applies to its exact contents and inputs. Editing the file
or changing an input requires another check.

## Development and installation

The pipeline and installer share `harmonization-2` as their development
source. A feature branch and PR carry changes there. The separate
`gld-stable` branch contains published installation packages, not ongoing
development. A source merge does not update an installed laptop; a new
release must be published, then the person runs `gld update`.

Version `0.1.0-rc1` predates this exporter and its automatic finalization
flow. These instructions describe the source implementation until a later
release includes it.
