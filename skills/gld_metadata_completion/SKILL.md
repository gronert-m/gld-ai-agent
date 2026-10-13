---
name: gld_metadata_completion
description: Use when reviewing or completing GLD metadata in the do-file preamble and survey-ID blocks, especially ICLS/ISCED/ISCO/ISIC fields, national classification notes, and Version Control hygiene.
---

# GLD Metadata Completion

Use this skill when the main risk is not the coding logic itself but unfinished metadata and template fields.

## Core rule

Preamble metadata and in-file metadata variables should agree.

At minimum, review:

- preamble entries such as ICLS, ISCED, ISCO, ISIC, national classifications
- `icls_v`
- `isced_version`
- `isco_version`
- `isic_version`
- Version Control section

## Review checklist

### Preamble

Check for:

- unresolved placeholders
- empty lines where a value should exist
- wording inconsistent with the actual coding

### In-file metadata variables

Check whether the harmonized data actually carry:

- `icls_v`
- `isced_version`
- `isco_version`
- `isic_version`

If the preamble is filled but the variable is blank in the data, that is a real consistency issue.

### Version Control

For a normal first-pass `V01` harmonization:

- leave Version Control structurally present
- do not add Version Control bullets unless this is a later revision

For later revisions:

- describe only what changed relative to the prior harmonized version

If the task is mainly to draft or review the Version Control bullets themselves, use `gld_preamble_version_control`.

Do not leave template placeholder entries in a file that is otherwise treated as finished.

## Education metadata

If `educat_isced` cannot be coded:

- make that explicit
- do not leave `isced_version` blank without explanation

If ISCED can be identified conceptually but not implemented, say so in the note or preamble.
