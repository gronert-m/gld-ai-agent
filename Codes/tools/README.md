# Codes/tools - tool packs any agent can mount

Capabilities that are not tied to one agent. A pack binds a set of tools to a
workspace and registers them; an agent mounts the pack and the tools appear
in its tool list next to its own.

```
registry.py          the registry: name -> function -> schema, with a gate
packs.py             gld_pack, nesstar_pack and calc_pack
gld_folders.py       the GLD folder parser for these tools (CCC_YYYY_SURVEY,
                     _V##_M, _V##_M_V##_A_GLD), so the audit tools agree on
                     "which folder is this"
gld_audit.py         run_gld_audit (seven deterministic checks across survey
                     folders) and audit_gld_variable_coding (trace one variable
                     across harmonization do-files)
stata_analysis.py    static analysis of Stata do-files: how a variable is
                     built, GLD marker blocks, placeholders, hardcoded paths
classifications.py   analyze_gld_classification: the ISIC/ISCO code-shape
                     sweep against the official code lists
resources/           isic_codes.txt and isco_codes.txt, the GLD code lists
                     (see resources/README.md)
nesstar.py           convert_nesstar_to_dta: a .Nesstar container becomes one
                     validated .dta per dataset. The only tool here that
                     writes, so it is gated
conversion_records.py what a conversion leaves behind: a re-runnable script,
                     the report, and the two receipts the pipeline reads
safety.py            resolve_inside_workspace and is_inside_workspace, the
                     two confinement checks
calc.py              run_calculation: a short read-only Python calculation
                     on one dataset, with its check, its gate, its reply cap
                     and its log
calc_child.py        the child process of a calculation: the load, the audit
                     hook and the run
```

Three packs. `gld_pack` mounts the three read-only audits. `nesstar_pack`
mounts the one conversion tool. `calc_pack` mounts `run_calculation`.

## The calculation tool

`run_calculation` runs a short Python calculation on one dataset in a child
process and sends what the code prints, at most 6,000 UTF-8 bytes per call.
`df` holds the codes, `labels` the value labels and `varlabels` the
variable labels. The child stops after 360 seconds, and at most 5
calculations run in one turn. In the card conversation of the harmonization
run, a calculation has no time limit. Every 40 seconds that it still runs,
one line shows its last step, and code compares the processor time of the
child. The call returns at the result, an error, Escape or a stall: no
processor time in two checks in a row. The stall answer holds the last
stack dump of the child (code places only). Code that only reads asks nothing and shows
one dim line. Code with a **calculation flag** (a write, a read of another
file, another program, the network or native code) shows the red box and
asks for a typed yes; with no person it does not run. After a yes the code
can read the other files of the survey and write into the **calculation
scratch folder** only. The audit hook of the child blocks every other
write, a delete, another program, the network, native code and the
household list, also after a yes. The readers and writers that open a file
in C (PyTables and ReadStat, through pandas and pyreadstat, and
`read_html`) check their path by the same rule, because the hook sees no
open event of theirs. The child does not load pyarrow, lxml, h5py, polars
or duckdb at all, because they open files in C through many entry points.
So a calculation cannot write or read a parquet, feather or ORC file. In
a masked mount (the find, the fill and the [s] card conversation) the code
reads only the Python installation, and after a yes the survey. Each call
writes one line into
calc_log.jsonl. The pack is not gated, because code that only reads asks
nothing; the tool asks its own yes. `tests/test_calc.py` holds the correct
work and the blocks, and `tests/test_calc_windows.py` holds the checks for a
WB laptop. The guard stops model mistakes and plain injections. It is not a
sandbox: code that attacks the guard itself can get past it. So `calc.py`
compares the survey folder before and after each run, in the main program
where the code cannot reach (the calculation change check). Folders named
Work do not count, but the dataset file does. At a normal end or after a
Ctrl-C, the program kills a calculation that still runs and reads the files
once more. When a signal ends the program with no clean-up (a closed
terminal window, a kill), the child ends by itself because its stdin pipe
closes, and nothing reads the files once more. A run that has a time limit
also keeps a limit of its own for the child, `CHILD_GRACE_SECONDS` (10)
after the time limit. A calculation of the card talk has no time limit. With
a time limit, one long step in C code delays both ends until that limit.
For each file
it compares the size, the modification time, the mode, the inode and (on
macOS and Linux) the change time. A change shows a WARNING, goes into the
log, and turns the tool off for the session. In a harmonization run the
tool is off for the rest of the run (`calc.bind_run`). The check reports a
change also after a Ctrl-C and after a false status line, but a Ctrl-C in
the moment of the after scan can lose the report. It has limits: it
does not undo a change, it does not see a change outside the folder, above
`MAX_WATCHED` (100,000) entries it reads only the folder of the dataset, and
it does not see a change that a process left behind by the code makes after
the run. On Windows it does not see a rewrite with the same size that puts
the old modification time back.

The three GLD tools are read-only static audits. They were ported from the
Codex-like agent scaffold and adapted: flat imports, the folder parser pulled
out as a shared module, and every entry point resolving its own workspace.

### The probe of a calculation

If a calculation of the card talk gives no result on your computer, run
the free probe:

```
python Codes/tools/calc_probe.py "<path to assembled.dta>"
```

The probe first times a plain Python start with the same imports and the
same read, two times. One line has the full environment, and one line has
the small environment of the calculation process:
`plain python: imports 0.5 s, read 0.2 s (200,000 rows, 6 columns)`. These
numbers are an invented example.
Then it runs one small calculation through the real tool, with the
settings of the card talk. The calculation counts the rows and sums one
number column. The probe prints each step of the calculation process with
its seconds: started, numpy, pandas, pyreadstat, loaded, armed (the
calculation started) and finished. Every 40 seconds it prints the update
line of the card talk. If the process stalls, it prints the last stack
dump. A dump names the code place where each thread waits. The probe
ends itself after 10 minutes. It sends no request and prints counts and
seconds only, never a value of the data. Send the printed lines to the
owner of the code.

## Confinement

Two rules keep an audit inside the workspace it was bound to.

1. The `root` argument is resolved and refused when it lands outside. The
   refusal echoes the argument as given, never the resolved path.
2. Every file or folder the walks find under the root is kept only when its
   real location is under the workspace. A symlink that points outside is
   treated as absent: a symlinked survey child is skipped, a symlinked
   do-file is not read, and a symlinked `Data/Harmonized` is reported as
   missing. A symlink that stays inside the workspace is followed.

`tests/test_symlink_confinement.py` plants each kind of symlink and asserts
that no outside path and no outside line reaches the result.

## The folder name rule

`gld_folders.HARM_NAME` requires the full `_V##_M_V##_A_GLD` form. The
readiness pipeline is looser: `run_readiness.find_work_folder` and
`datacheck.infer_folders` accept any folder whose name ends in `_A_GLD`, and
`docreview/intake.py` has its own `FOLDER_RE`. Real GLD trees use the full
form and parse the same under every rule. A short-form child such as
`GEO_2024_LFS_V01_M_A_GLD` is reported by `run_gld_audit` as
`unrecognised_gld_child` and `missing_harmonized_folder`, so the mismatch is
named instead of silently dropped.

## Result size

The registry cuts a rendered result at 60,000 characters and appends a note.
`run_gld_audit` puts `summary` and `issues_found` before the lists so the
totals survive a cut, and `max_issues`, `max_reports`, and `max_surveys` cap
the lists. Ten clean surveys with the default checks exceed the cap. Narrow
the root or the checks when the note appears.

## Mounting

In wba:

```
wba.bat "C:\GLD" --pack gld --pack nesstar
```

In the readiness chat both packs mount automatically whenever a survey root
is given, bound to that survey. The chat refuses to start when `Codes/tools`
is present but broken, and prints one line when the folder is absent.

## Testing ISIC and ISCO codes

`analyze_gld_classification` tests how the codes of a column match the
official list of each version. It reports a match rate for each format and
each version. It never chooses the version. A person decides.

Every format except `raw` pads the code on the left with zeros to its full
width first. The width comes from the documentation, for example 4 for a
four-digit NACE Rev.2 or ISCO-08 code. Give it as `width` (2 to 6).

| Format | Rule | Tested when |
|---|---|---|
| `raw` | The code as stored | Always |
| `padded` | Pad to the width | Always |
| `two_digit` | Pad, then the first two digits and `00` | Always |
| `first4` | Pad, then the first four digits | The width is 5 or 6 |
| `group_plus_0` | Pad to 3, then add `0` | The width is 3 |

The pad comes first because a stored number loses its leading zero. The
code 0111 (cereals, division 01) is stored as 111. The first two digits of
111 give 1100 (beverages, division 11), and 1100 is also a valid code, so
a match rate of 100% hides the error. Padded to width 4, 111 is 0111, and
the two-digit rule gives 0100. `two_digit` is the owner's rule for now,
until the crosswalk step exists.

Without `width`, the tool uses the length of the longest observed code
and reports `width_source: "inferred"`. When the codes have mixed lengths,
the `pad_direction_warning` counts the codes whose division (the first two
digits) changes when the tool pads them to the width, with their cases and
at most 20 example codes. The text is "the pad direction decides the
division for N codes (M cases): use the documented width". With `width`,
`width_source` is `"documented"` and the warning does not show.

Without `helper_path`, the tool reads the one `isic_codes.txt` or
`isco_codes.txt` in the workspace. When the workspace has none, it reads
its own copy in `resources/`. It never downloads a list.

A code or a case count is a data value. The result sends the codes that
match no list, with their counts, and the example codes of the warning.

## Converting a Nesstar container

Some statistical offices deliver a survey as one `.Nesstar` container, which
Stata cannot open. `convert_nesstar_to_dta` writes each dataset inside it to
its own `.dta`.

It needs a package the pipeline does not install by default. Pin the version:
the wrapper reads a report shape the parser is not contractually obliged to
keep, so an unpinned upgrade could change it silently.

```
pip install "nesstar-converter>=1.0.7,<2" pyreadstat
```

The parser brings pandas and pyarrow with it; `pyreadstat` verifies the names
and row count in each saved Stata file before its name record is published.

Put the container and its companion DDI XML in the raw master folder:

```
COUNTRY_YEAR_SURVEY_V01_M/Data/Original/survey.Nesstar
COUNTRY_YEAR_SURVEY_V01_M/Data/Original/ddi.xml
```

The tool then infers `Data/Stata` as the destination. Name
`output_directory` yourself for any other layout, and `ddi_path` when the
folder holds more than one candidate XML file.

What it guarantees:

- The container is read, never modified.
- The DDI must describe the datasets, or the conversion stops.
- Work happens in a temporary folder inside the destination. Nothing is
  published until every dataset converts, validates, and reopens.
- An existing `.dta` is never replaced unless the caller passes
  `overwrite`. With it off the tool refuses and names every file that would
  have gone. A replaced file is moved into `.replaced/` beside it, never
  destroyed, and the report says where it went.
- The confirmation box shows the call and its arguments. It cannot list the
  files that would be replaced, because the gate runs before the tool looks
  at the folder.
- Two datasets that would land on one filename are refused before anything
  moves, and so is a `.replaced` folder that is not a plain directory inside
  the workspace.
- The person at the keyboard types yes before any of it runs.

### What it leaves behind

A conversion that leaves no trace is a survey holding `.dta` files nobody can
explain. The Stata side of the pipeline writes a do-file into `Programs/` and
a run summary into the metadata folder, so this writes the same kind of
record, plus one complete column-name record per dataset:

```
<master>/Programs/<master>_nesstar_to_stata.py   run the conversion again
<metadata>/nesstar_conversion.json               the report, and the record
<metadata>/nesstar_conversion.md                 the report, for a person
<metadata>/conversion_history.json               one appended run entry
<metadata>/manual_conversions.json               one entry per output file
<master>/Data/Stata/<dataset>.dta.names.json      original and actual column names
```

The conversion history and manual-conversions files are records the rest of the
pipeline already reads. Each `.names.json` includes unchanged names, every
renamed column, input/output fingerprints, dataset selection and importer
settings. Actual target names are reopened from the saved file. Duplicate
original names are refused before any label or column correspondence can be lost.
`conversion_history.json` is the receipt `run_readiness` uses to stop asking
a question that is already answered, and the entry carries
`converter: nesstar` so a reader can tell which tool wrote it.
`manual_conversions.json` is the only provenance record `data_check` reads:
it binds the claim to the container's sha256, so a corrected delivery voids
the record by itself instead of vouching for data nobody checked. An entry a
person wrote by hand is never replaced.

The metadata folder is bound when the pack is mounted, not named by the
model. The readiness chat passes its own reports folder. In wba it is
inferred from the survey layout, and a layout that does not match means no
receipts rather than receipts somewhere surprising. The report always says
what was written and what was skipped, and why.

**The script is the part worth reading.** It repeats the conversion, and with
`--verify-only` it checks the files against what the conversion measured
without touching them:

```
python3 GEO_2024_LFS_V01_M/Programs/GEO_2024_LFS_V01_M_nesstar_to_stata.py --verify-only
```

It reports whether each file is still there, still has its recorded rows and
columns, still carries its DDI labels, and whether it has changed since the
conversion. It also re-hashes the container: if the office shipped a
corrected one, that is the first thing you want to know, so it fails.

Two things it does that the Stata do-file cannot. Its paths are relative to
the survey folder, so it still works after the folder moves to another
machine or another drive letter, while the do-file writes absolute paths. And
a re-run compares the new counts against the recorded ones and fails when
they differ, instead of quietly producing different data.

It is a generated file. Every conversion of that container rewrites it, so
nothing hand-written should live in it. Anything already at that path that
this tool did not write is moved into `.replaced/` first.

Two rules follow from where the record lives. Because the script sits on a
shared drive and anybody with write access can edit it, `--verify-only`
never trusts the record: a dataset path that resolves outside the survey is
refused rather than read, and a record that is not the shape this tool
writes says so instead of failing obscurely. And because dataset names come
from inside the container, no name reaches executable code or a report
table's structure; the exact name is kept in the JSON record, as data.

Two limits worth stating to a harmonizer:

- **Every value is written as text.** A code such as `0100` keeps its
  leading zero, which is the error the classification checks exist to
  catch. The harmonization do-file has to destring what it needs as
  numbers.
- **Value labels are not written yet.** Variable labels come across from
  the DDI; category labels do not.

### What is not proven here

The parser is not installed in this repo, so no test has run against a real
container, and three things the wrapper assumes are unverified:

1. The call. It passes three positional arguments plus `formats`, `year`, and
   `verbose`. The package README documents only the first four.
2. The report shape. It reads `errors`, `blocks`, and per block `fid`,
   `rows`, `columns`, `validation.passed`, `files.parquet.path`. `fid`
   matters most: it is the key the DDI labels are looked up by, so a
   different name there means every label is quietly dropped.
3. The version. The wrapper was written against 1.0.7.

The generated script inherits all three assumptions, because it calls the
same function.

The package can also write `.dta` itself. This tool asks it for parquet and
writes the Stata file here on purpose, because only that path casts values to
text, attaches the DDI labels, and checks the row count.

Validate the first real survey against an official Nesstar export before
using this in bulk. Open one output in Stata and confirm `describe` shows
variable labels, confirm a known code keeps its leading zeros, and compare
one block's row count against the official export.

## The gate

A tool registered with `gated=True` runs only after the registry's gate
returns True. The agents pass a gate that draws the same red confirmation box
their own write tools use. The GLD tools are ungated because they change
nothing; the mechanism is there for the first pack that does.

## Adding a pack

Write `def my_pack(registry, workspace)` in `packs.py` that calls
`registry.register(...)` once per tool, with the neutral schema shape
`{"type": "object", "properties": ..., "required": ...}`. Mark anything that
writes with `gated=True`. Add it to `mount_packs` in `wba.py`. Tests go in
`tests/`, offline, no model.

## Tests

```
python -m pytest tests/ -q
```
