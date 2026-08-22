# WS2 Read Path — Questions, assumptions, and deviations

Recorded per the build spec: where a detail was missing, a contract disagreed
with the instructions, or I had to make a call, it is written down here rather
than guessed silently. Nothing below changes the hard rules (read-only, no
network, no model, plain certainty, contracts as source of truth).

## 0. Pre-filled note (required by spec §7.5) — legacy numeric confidence is gone

`document_taxonomy.yaml` used to carry `confidence: 0` on the `unreadable`
escape hatch, and `readability_statuses.yaml` used to say "operational
confidence is forced to zero" for the unreadable statuses. Both are now
REMOVED from the contracts, not merely ignored. No numeric confidence and no
threshold exists anywhere in the contracts, the code, the prompt, or the
fixtures. Certainty is a plain three-value word: `sure`, `review`, or
`not_applicable`. An unreadable file is `certainty = not_applicable`,
`type_code = unreadable`, blocked from auto-filing.

## 1. Intake file count: the spec says "12" but the enumerated cases require 13

Section 4 lists cases 1–12, but case 7 explicitly needs **two** files
(`GEO_2024_LFS_isic_codes.pdf` and `..._v2.pdf`) to create the
`duplicate_proposed_filename` collision. Expanding the enumerated set therefore
yields **13** files directly in `Doc/`, not 12. The "12" appears to be a miscount
of the same list (the two case-7 files counted as one line item).

Decision: built all **13** files, because every enumerated case is required.
`test_intake.py` and the E2E test assert **13**. If the reviewer intended exactly
12, the fix is to drop one case-7 file — but then the duplicate-collision case
cannot be demonstrated, so 13 is the internally consistent choice.

## 2. Details-segment permitted characters: contract vs spec (the dot)

`gffs_folder_schema.yaml` sets `further_details_characters: "[A-Za-z0-9-]"`
(no dot). But the build spec §2.4 says the permitted characters in the details
segment are `[A-Za-z0-9.-]`, and the ISIC revision token `ISIC-R3.1-` legitimately
contains a dot (confirmed in `classification_versions.yaml`). These conflict.

Decision: followed the build spec and the classification contract — the
well-formed check in `assemble.py` permits `[A-Za-z0-9.-]` in the details
segment so that `GEO_2024_LFS_ISIC-R3.1-CodeList.pdf` validates. Flagging because
a strict reading of `gffs_folder_schema.yaml` alone would reject the dot.

## 3. `image_scan` routing has no dedicated path in the contracts

`image_scan` is NOT one of the four "unreadable" statuses (encrypted, corrupted,
unsupported, empty), so the 2.3 short-circuit does not fire for it, and there is
no `blocking_conditions.yaml` code specific to "scanned, no text layer". The spec
(case 3) says only: "treat as needs_human for v1 (a scan cannot be read as text)."

Decision: modelled the scanned file with a canned response of `type_code:
unknown`, `certainty: review`, and a model `classified_unknown` blocking flag —
so it routes to a human via an existing contract code. This is the honest v1
behaviour (no OCR), and it keeps the readability status truthful (`image_scan`)
while the routing reason is `classified_unknown`. If a dedicated
"image_scan → needs_human" rule is wanted later, add it in 2.3.

## 4. `render()` return shape and signature (spec §2.7 said `(text, audit_entries)`)

The spec asks the review table to be emitted as **both** Markdown and CSV, but
the stated signature returns a single `review_table_text`. To carry both, `render`
returns a small `RenderResult(markdown, csv, audit_entries)` dataclass instead of
a bare 2-tuple. Also added an optional `batch_stop=...` argument so the one
batch-stop audit entry (required by `audit_log.yaml`) can be produced. No
information was dropped; this is purely a richer return.

## 5. `build_name()` needs the extension and a language flag (spec §2.4 signature)

The spec signature is `build_name(survey_id, parts, contracts)`, but the pattern
it defines ends in `+ original_extension`, and the language suffix is applied
"when used". The extension is a property of the source file, not of the model
parts. Added two keyword args: `ext=...` (the source extension) and
`apply_language=False` (the batch-level decision to add a language suffix). In
the fixture flow no two otherwise-equal files differ by language, so no suffix is
applied and names match ground truth; `test_assemble.py` exercises the suffix
path directly.

## 6. Hooks intentionally left inert in WS2 (per spec)

- `master_harmonized_conflict` (block_batch): there is no copy/write step in WS2,
  so it cannot be computed without fabricating it. Left as a documented TODO in
  `blocking.py`; never fired.
- `readme_would_be_renamed` (block_batch): the mandatory ReadMe lives in
  `Doc/Technical`, never in the intake set, so it is never renamed here. The guard
  is present (fires only if a ReadMe-named file appears directly in `Doc/` and
  would be renamed) but does not fire on the fixture.

## 7. `destination_outside_allowed` is effectively unreachable from valid output

The classifier schema restricts `destination` to `Questionnaires`, `Technical`,
or `null`. A non-null value outside the two allowed folders cannot pass schema
validation, so this route_to_human condition cannot be triggered by a schema-valid
response. The check is implemented anyway (defence in depth: fires if a non-null,
non-allowed destination ever reaches the evaluator), but it does not fire on the
fixture.

## 8. Audit log on-disk format

`audit_log.yaml` fixes the entry **fields** and the file-**name** pattern
(`doc_actions_YYYYMMDD_HHMMSS.log`) but explicitly leaves the on-disk format "to
be confirmed". Decision: wrote the audit as a JSON array to
`doc_actions_<run_id>.log`, one object per entry, using the injected run_id in the
name for deterministic golden comparison. Easy to switch to JSON-lines later.

## 9. Batch-stop entry: which file is named as the trigger

`audit_log.yaml` says the batch-stop entry names the code and the triggering
file. When several `block_batch` codes fire, the entry lists all fired batch
codes and names the first triggering file that is an actual intake file (a
`duplicate_proposed_filename` "trigger" is the shared *final name*, which is not
an original filename, so the resolver falls through to the
`target_filename_exists` trigger, an actual file). One batch-stop entry is
emitted, per the "batch stop is itself recorded" rule.

## 10. `evidence_summary` wording is not fixed by any contract

`review_table.yaml` calls it "a brief human-readable summary … from the AI
evidence list and the review_reason". Format chosen: the evidence findings joined
by "; ", then " | " and the `review_reason` when present. Content only; wording is
not contract-fixed.
