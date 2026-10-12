# Export the harmonization do-file

After you finish reviewing a survey, the whole-survey run offers to export
the do-file. You can also export saved work later:

```powershell
harmonization "C:\Surveys\GEO_2024_LFS" --export-do
```

This command uses saved approvals and runs local Stata checks. It does not
sign in to the gateway or call a model. It does not need another paid
harmonization run. The resulting do-file runs in Stata without Python.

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

Export reproduces saved decisions. It does not reread a changed
questionnaire or ask a model to reconsider an approved mapping. Use the
normal harmonization review when new evidence changes a decision.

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

If Stata is unavailable, an approval is stale, a comparison fails, or a
stable row identity is unavailable, the candidate remains in Work. The
command reports the reason. You can supply Stata explicitly when needed:

```powershell
harmonization "C:\Surveys\GEO_2024_LFS" --export-do --stata-exe "C:\Program Files\Stata19\StataMP-64.exe"
```

Use the path to your own Stata installation.

## Where the outputs go

Each attempt creates a separate folder under `Work/harmonization/export`.
It contains the candidate do-file, an export manifest, a readable report
and the verification result. Saved proposals and approvals remain in
their original folders.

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

Version `0.1.0-rc1` predates this exporter. These instructions describe the
source implementation until a later release includes it.
