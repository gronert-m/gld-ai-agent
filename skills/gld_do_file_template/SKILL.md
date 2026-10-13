---
name: gld_do_file_template
description: Use when creating, updating, or reviewing GLD harmonization do-files. Preserves the standard GLD template structure, HTML-style marker blocks, and label scaffolding while filling survey-specific logic from raw data and questionnaires.
---

# GLD Do-File Template

Use this skill when the user asks to create a GLD `.do` file, pull up a template, fill a harmonization script from raw data, or revise an existing GLD do-file.

## Core Rule

Start from the canonical GLD template first, then rename it to the target survey do-file name before making any survey-specific edits.

The canonical template in this workspace is:

- `/Users/angelosantos/Downloads/AFG/AFG_2013_ALCS/AFG_2013_ALCS_V01_M_V01_A_GLD/Work/GLD_Harmonization_Template_updated.do`

The preferred formatting benchmark for how a completed GLD file should look is still:

- `/Users/angelosantos/Downloads/AFG/AFG_2016_ALCS/AFG_2016_ALCS_V01_M_V01_A_GLD/Programs/AFG_2016_ALCS_V01_M_V01_A_GLD_ALL.do`

Do not rewrite the file from scratch if a GLD template exists.

Preserve the GLD template scaffolding, including:

- comment header and metadata block
- section wrapper braces such as `{ ... }` around major modules
- subsection headers such as `*----------8.1: 7 day reference overall------------------------------*`
- section structure
- HTML-style marker blocks such as `*<_countrycode_>` and `*</_countrycode_>`
- note blocks such as `/* <_lstatus_note> ... </_lstatus_note> */`
- `label var` lines
- `label define` and `label values` lines when applicable
- cleanup blocks such as `*<_% Correction min age_>`
- final housekeeping blocks such as `keep`, `order`, `compress`, and `save`
- indentation style consistent with the template

Do not cut off or partially rewrite template sections. If a template block exists, preserve the full block shape unless there is a clear reason to replace it with the same structure intact.

Do not strip template markers just because a variable is not fully coded yet.

Do not place survey-specific coding outside the HTML-style marker blocks unless there is
a clear template-level reason to do so. If a variable is being changed, that change should
normally live inside its tagged GLD block.

Treat stray survey-specific edits outside marker blocks as suspicious during review,
especially:

- defensive recodes added after the block is closed
- label changes made outside the tagged block
- overwritten variables later in the file without a matching note
- metadata or save-path fixes inserted in arbitrary locations rather than in the template sections

## Standard GLD labels

Do not change standard GLD variable labels just because the survey wording, recall period,
or reporting unit differs from the literal label text. Many GLD labels are standardized
across countries and should be preserved for consistency.

If the task specifically involves categorical GLD label definitions and label values,
use `gld_label_protection`.

If the survey-specific concept needs clarification, document that in:

- the note block inside the variable section
- the CSD
- the issue log

Do not rewrite the standard `label var` text unless:

- the current label is clearly wrong within GLD practice, and
- there is a strong reason to depart from the standard.

## Version Control Section

Do not add or rewrite entries in the `Version Control` section for a standard first-pass harmonization such as `V01`.

Leave the template structure there, but do not populate it unless the user is working on a later revision and wants differences documented.

Use the `Version Control` section only when a revision such as `V02` is being prepared and the file needs a short record of what changed relative to `V01`.

In that case:

- add concise dated entries
- describe only the differences from the prior version
- do not use the section for routine first-pass notes that belong elsewhere in the do-file

## Template Preservation Rules

When filling a variable block:

1. Keep the opening marker line.
2. Keep the closing marker line.
3. Keep the standard `label var` line.
4. Keep `label define` and `label values` if the variable is categorical or the template expects them.
5. If the variable is not ready, leave a conservative placeholder rather than deleting the block.
6. Keep indentation consistent with the benchmark template. Commands inside blocks should look visually like the benchmark file.

Bad pattern:

- replacing a full GLD block with only a bare `gen` statement
- removing marker tags
- removing label lines because they feel redundant

Good pattern:

```stata
*<_urban_>
gen byte urban = .
replace urban = 1 if raw_urban == 1
replace urban = 0 if raw_urban == 2
label var urban "Location is urban"
label define lblurban 1 "Urban" 0 "Rural", replace
label values urban lblurban
*</_urban_>
```

## HTML-Style Markers

The GLD template uses marker tags that look like HTML.

Treat them as part of the template contract.

Do not remove:

- `*<_varname_>`
- `*</_varname_>`
- metadata tags in the preamble such as `<_Country_> ... </_Country_>`
- note tags embedded in comment blocks

These markers should remain even when the coding is partial.

## Working Pattern

1. Copy the canonical template file.
2. Rename that copied template to the survey-specific GLD do-file name.
3. Only after renaming, begin editing the copied template.
4. Use the AFG 2016 completed GLD file as the visual/structural benchmark when checking formatting fidelity.
5. Update paths and dataset assembly first.
6. Fill blocks incrementally, keeping the template structure intact.
7. Use the questionnaire and raw metadata to justify coding choices.
8. Add short note comments when a coding decision is conservative, approximate, or based on a structural property of the raw data.
9. If a block is uncertain, keep the template block and leave conservative missing values with a note.

## Decision Notes

When a harmonization decision is non-obvious, add a short GLD-style note block near the affected variable.

Typical cases:

- approximate crosswalks
- grouped classifications instead of exact detailed matches
- wage variables left missing because only intervals exist
- person IDs built from multiple raw variables to enforce uniqueness

Example pattern:

```stata
/* <_pid_note>
Explain why the raw person number is not unique and how the harmonized pid is built.
</_pid_note> */
```

Keep these notes short and specific.

## PID Uniqueness

GLD output should have a uniquely identifying person ID suitable for `isid`.

Workflow:

1. Test whether the raw person identifier is unique.
2. If not, build `pid` from the smallest raw key that uniquely identifies a person in the analytic file.
3. Place the explicit `isid` check immediately after the `gen pid = ...` line in the `*<_pid_>` block, before `label var pid`.

Common patterns:

- `isid pid`
- if the survey is a rotation panel or repeated-person file and `pid` alone cannot be made unique without losing the person concept, use:
  - `isid pid wave`
  - or `isid pid int_month`

Prefer a truly unique `pid` alone when the file structure supports it.

Document the choice in a short note block when `pid` is constructed.

Preferred pattern:

```stata
*<_pid_>
gen strL pid = ...
isid pid
label var pid "Individual ID"
*</_pid_>
```

If the survey is panel or rotation-based, put the appropriate composite `isid` directly in that same block instead of delaying the check until final housekeeping.

## When Coding Is Incomplete

If survey evidence is not enough to finish a block:

- keep the full block
- keep labels
- keep markers
- leave `.` or `""` as appropriate
- add a short note comment if useful

Do not delete blocks just because the first pass is incomplete.

## Validation Checklist

- The final do-file still looks like a GLD template, not a custom standalone script.
- The section rhythm should resemble the AFG 2016 GLD file: preamble, setup, module blocks, cleanup blocks, then housekeeping.
- Marker tags are preserved.
- Section braces and subsection headers are preserved where the template uses them.
- Indentation resembles the benchmark template.
- Template sections are not accidentally cut off or structurally altered.
- `label var` lines are preserved for coded variables.
- `label define` and `label values` remain where applicable.
- Non-obvious coding choices are justified with short note comments.
- `pid` uniqueness is validated with `isid` directly in the `pid` block.
- Survey-specific code is inserted inside the template blocks rather than replacing the structure.
- Paths, output filename, and program name match the survey folder.

## Structural Review Checklist

When reviewing an existing GLD do-file, explicitly check for:

- unresolved template placeholders in the preamble
- unresolved placeholder entries in `Version Control`
- edits outside HTML-style marker blocks
- missing or flattened label scaffolding
- broken indentation relative to the benchmark template
- tags that were removed or partially rewritten
- variable blocks that are coded in one place and overwritten later without explanation

If the file runs but fails these checks, treat that as a GLD compliance issue rather than
accepting the script as finished.
