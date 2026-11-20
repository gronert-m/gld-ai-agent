# Variable Tagging Conventions

Every harmonized variable in Sections 2-8 is wrapped in template tags. The
deterministic assembler copies those tags from the live template; section
subskills supply only tag-body code and never create, close, repair, or reorder
tags.

## Core Tags

- Open: `*<_var_>` where `var` is the harmonized variable name.
- Close: `*</_var_>`.
- For a variable already present in the raw data, include a short starred line
  naming the source when useful.

## Note Tags

When a variable needs explanation, add a note block whose tag is the variable tag
plus `_note`:

```stata
*<_lstatus_note_>
Text explaining the issue, the choices made, and why.
*</_lstatus_note_>
```

Notes are required when a variable is created in an uncommon way, categories are
compressed, a mapping deviates from the current manual, or a meaningful judgment
call remains.

## Example

```stata
*<_wage_no_compen_>
/*<_wage_no_compen_note_>
Explanation of the imputation logic, share imputed, or source limitation.
*</_wage_no_compen_note_>*/

    replace wage_no_compen = . if lstatus != 1 | empstat == 2
    label var wage_no_compen "Last wage payment primary job 7 day recall"
*</_wage_no_compen_>
```

## Rules

- One target variable per tag block. Missing, duplicate, mismatched, or unclosed
  tags are hard-stop errors, not repair instructions.
- Keep notes focused on why the mapping was chosen, not a paraphrase of code.
- Preserve current-template labels and cleanup conventions unless the current
  template changes.
