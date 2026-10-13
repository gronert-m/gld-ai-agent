---
name: gld_preamble_version_control
description: Use when adding, reviewing, or rewriting the Version Control section in a GLD harmonization do-file preamble, especially after a later harmonized revision that changes coding logic, variable construction, or survey assembly.
---

# GLD Preamble Version Control

Use this skill when the task is specifically about what to write in the preamble `Version Control` section of a GLD do-file.

This is not a general changelog.
This is a short record of what changed relative to the previous harmonized version.

## Core rule

Version Control notes should explain:

- what changed
- at a high level
- in plain English
- relative to the previous harmonized version

Do not narrate code edits line by line.
Do not dump internal QC chatter into the preamble.

## When to add a Version Control note

Add a note when:

- `_A_GLD` is being incremented
- a harmonized variable definition changed
- a construction bug was fixed
- a new approximation or recovery method was introduced
- a raw-versus-questionnaire inconsistency changed the harmonization approach
- the assembly logic changed in a way that affects output data

Examples:

- `lstatus` updated to include future starters using a derived raw variable
- `ocusec` redefined from state-owned to public versus private/non-state
- `wage_no_compen` imputation changed
- `hhid`, `pid`, or weights were rebuilt
- 2024 months or records were added because an assembly problem was fixed

## When not to add a Version Control note

Do not add a note just because:

- formatting changed
- spacing changed
- comments changed
- labels changed only stylistically
- paths changed from local to PR-ready
- folders were moved without affecting output data

If the harmonized data meaning did not change, it usually does not belong in Version Control.

## Format

Use one flat bullet per meaningful change:

```text
* Date: YYYY-MM-DD - variable or topic updated, concise description
```

Keep each line to one decision.
If two unrelated things changed, use two bullets.
Keep the wording concise.

## Writing style

Write like this:

- short
- concrete
- outcome-oriented
- readable by a human reviewer who did not watch the whole debugging process

Good verbs:

- `Update`
- `Revise`
- `Recode`
- `Align`
- `Rebuild`
- `Retain`
- `Recover`
- `Correct`
- `Code`

## Good examples

```text
* Date: 2026-04-07 - Update lstatus to use raw Unemployed and retain inferred future starters
* Date: 2026-05-01 - Update ocusec to treat raw state-owned/public code as public sector and codes 3 and 4 as private/non-state
* Date: 2026-05-01 - Code ocusec_2 from Second_Sector_ownership and align ocusec with public versus private/non-state ownership
* Date: 2025-03-26 - Update data assembly, hhid, pid and weight variables
* Date: 2025-06-06 - Update industrycat_nace2 so code 99 is treated as other services rather than household services
```

## Bad examples

Do not write vague blurbs like:

```text
* Date: 2026-05-01 - Minor fixes
* Date: 2026-05-01 - Updated code
* Date: 2026-05-01 - Revised variables
* Date: 2026-05-01 - Cleaned do-file
```

Do not write code-level narration like:

```text
* Date: 2026-05-01 - Changed recode ocusec (1=3) to (2 3 4=2)
```

That is too literal.
Instead say what that change means:

```text
* Date: 2026-05-01 - Update ocusec to treat raw state-owned/public code as public sector and codes 3 and 4 as private/non-state
```

## Special rules for V01 harmonizations

If this is the first harmonized version for a raw data version:

- keep the `Version Control` block structurally present
- do not add Version Control bullets just because work was done during first-pass harmonization
- do not invent a historical note
- Version Control is mainly for later harmonized versions such as `V02_A_GLD`, `V03_A_GLD`, and beyond

So for a clean first-pass `V01_A_GLD`, an empty Version Control block is acceptable.

## Special rules for later harmonized versions

If this is `V02_A_GLD`, `V03_A_GLD`, or later:

- there should usually be at least one Version Control note
- the note should explain why this later harmonized version exists

This is especially important when the version bump is caused by:

- a logic correction
- a reconstruction change
- a sector/classification reinterpretation
- a wage/imputation fix
- a labor-status correction

## Relationship to folder versioning

Use this skill together with `gld_versioning_system`:

- `gld_versioning_system` decides whether `_A_GLD` or `_M` should change
- this skill decides what the preamble should say about that change

## One-line test

If a reviewer reads only the Version Control bullets, they should understand why this harmonized version differs from the previous one.
