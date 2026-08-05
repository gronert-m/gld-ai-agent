---
name: gld-harmonization-stata-review
description: >-
  Step 3 Stata code-review gate. Run after all section block payloads are
  complete and before code-format-review assembles the production file.
  Reviews the assembled block code as a Stata engineer would, watching for
  Stata-specific inattentive coding and silent unexpected behaviours that
  general-purpose training data underrepresents.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Harmonization — Stata Code Review

Adopt the mindset of an experienced Stata engineer and read every block in the assembled candidate do-file with that eye, before the format-review gate runs.

## Why this exists

Stata is a paid, comparatively niche product. Public code, documentation, and discussion of it are far scarcer than for R or Python, so general-purpose coding assistance is measurably weaker here: fluent-looking Stata can hide command-specific behaviours (silent value retention, implicit type coercion, locale- or version-dependent syntax, quiet no-ops) that would be caught immediately in a more common language. This review exists to compensate for that gap.

## What to do

Read each block on its own terms — what is it trying to accomplish, and does the Stata code actually accomplish it, command by command? Do not check against a fixed list of known failure modes. Instead, for each command used, ask whether you are confident you know its exact behaviour on unmatched, missing, out-of-range, or edge-case input, or whether you are pattern-matching on how the syntax "looks like it should work" in another language. Treat the latter as a signal to slow down and verify (from the Stata documentation or
help files, not from memory) before trusting the block.

Pay particular attention to:

- Commands whose default behaviour on unhandled cases is a quiet no-op, a value carried through unchanged, or an assumption that mirrors R/Python/SQL but differs in Stata.
- Precision, storage type, and rounding behaviour, since Stata's defaults differ from other common languages.
- Anything that seems idiomatic but that you cannot fully justify command by command.

This is a language-behaviour review, not a GLD content review — the survey logic and target coding were already validated by the section subskills.

## When to run

After the block payload for all sections is complete, before `subskills/code-format-review` assembles the production file.

## Output

For anything flagged, report: the block tag, the command(s) of concern, the specific Stata behaviour you were unsure of or verified, and a corrected snippet. Apply auto-correctable fixes directly to the block payload. If a finding cannot be resolved from the block payload alone, add it to the mapping JSON `user_review_items` instead of guessing.
