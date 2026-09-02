# Codes/tools - tool packs any agent can mount

Capabilities that are not tied to one agent. A pack binds a set of tools to a
workspace and registers them; an agent mounts the pack and the tools appear
in its tool list next to its own.

```
registry.py          the registry: name -> function -> schema, with a gate
packs.py             gld_pack(registry, workspace)
gld_folders.py       the canonical GLD folder parser (CCC_YYYY_SURVEY, _V##_M,
                     _V##_M_V##_A_GLD), shared so every tool agrees on
                     "which folder is this"
gld_audit.py         run_gld_audit (seven deterministic checks across survey
                     folders) and audit_gld_variable_coding (trace one variable
                     across harmonization do-files)
stata_analysis.py    static analysis of Stata do-files: how a variable is
                     built, GLD marker blocks, placeholders, hardcoded paths
classifications.py   analyze_gld_classification: the ISIC/ISCO code-shape
                     sweep against the helper code lists
safety.py            resolve_inside_workspace, the confinement check
```

The three GLD tools are read-only static audits. They were ported from the
Codex-like agent scaffold and adapted: flat imports, the folder parser pulled
out as a shared module, and every entry point resolving its own workspace so
a symlinked path cannot break the confinement check.

## Mounting

In wba:

```
wba.bat "C:\GLD" --pack gld
```

In the readiness chat the pack mounts automatically whenever a survey root is
given, bound to that survey.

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
