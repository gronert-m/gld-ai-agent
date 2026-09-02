# Codes/tools - tool packs any agent can mount

Capabilities that are not tied to one agent. A pack binds a set of tools to a
workspace and registers them; an agent mounts the pack and the tools appear
in its tool list next to its own.

```
registry.py          the registry: name -> function -> schema, with a gate
packs.py             gld_pack(registry, workspace)
gld_folders.py       the GLD folder parser for these tools (CCC_YYYY_SURVEY,
                     _V##_M, _V##_M_V##_A_GLD), so the audit tools agree on
                     "which folder is this"
gld_audit.py         run_gld_audit (seven deterministic checks across survey
                     folders) and audit_gld_variable_coding (trace one variable
                     across harmonization do-files)
stata_analysis.py    static analysis of Stata do-files: how a variable is
                     built, GLD marker blocks, placeholders, hardcoded paths
classifications.py   analyze_gld_classification: the ISIC/ISCO code-shape
                     sweep against the helper code lists
safety.py            resolve_inside_workspace and is_inside_workspace, the
                     two confinement checks
```

The three GLD tools are read-only static audits. They were ported from the
Codex-like agent scaffold and adapted: flat imports, the folder parser pulled
out as a shared module, and every entry point resolving its own workspace.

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
wba.bat "C:\GLD" --pack gld
```

In the readiness chat the pack mounts automatically whenever a survey root is
given, bound to that survey. The chat refuses to start when `Codes/tools` is
present but broken, and prints one line when the folder is absent.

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
