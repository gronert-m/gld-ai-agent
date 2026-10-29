"""Step 2.6 - Decision gate.

Number-free and threshold-free. The gate weighs two things: the model's plain
three-value certainty (``sure``, ``review``, ``not_applicable``) and what a
wrong choice COSTS for that document type. The cost is the taxonomy's
``auto_file_risk``, read through ``contracts``, never written down here.

Why it is not one blanket rule: a person's time is the expensive part, so
bouncing every ``review`` to a human is itself a cost. Some mistakes are cheap
(a rename inside the same folder) and some are not (a misfiled instrument goes
invisible, a wrong ISIC or ISCO token quietly corrupts industry and occupation
variables). So the bar rises with the cost.

The rule, in order:

  1. No deterministic check result, or a check that did not pass -> needs_human.
     Code could not build a name it trusts, so nothing else matters.
  2. Any blocking code fired for this file -> needs_human. A hard stop is a hard
     stop: it overrides the certainty value whatever it is, and it overrides the
     type's risk level too.
  3. certainty ``not_applicable`` -> needs_human, at any risk level. It means we
     could not judge the file at all, so there is nothing to weigh.
  4. The type is one the taxonomy marks ``auto_file: never`` (the unknown and
     unreadable hatches) -> needs_human. No risk level makes filing those safe.
  5. Otherwise the type's risk decides:
       * risk ``high`` -> auto_file only on certainty ``sure``.
       * risk ``low``  -> auto_file on ``sure`` AND on ``review``, because the
         worst case is a cheap rename in the same folder.
  6. Anything the contracts do not describe - a type with no risk level, a
     certainty value this module does not know - -> needs_human. Unrecognised
     never means filed.

The per-file decision is INDEPENDENT of the batch halt. A clean file stays
``auto_file`` in its row even when the batch as a whole halts, so a later
false-auto-file metric can still score it; the halt stops the filing step, not
the row.
"""
from __future__ import annotations

from typing import Any

from assemble import CheckResult
from contracts import Contracts, ContractError


SURE = "sure"
REVIEW = "review"
NOT_APPLICABLE = "not_applicable"

# Which certainty values clear each risk level. The tiers themselves live in
# document_taxonomy.yaml; this only says what each tier demands.
_AUTO_FILE_CERTAINTY: dict[str, frozenset[str]] = {
    "high": frozenset({SURE}),
    "low": frozenset({SURE, REVIEW}),
}


def decide(
    check_result: CheckResult | None,
    per_file_blocking: list[str],
    certainty: str,
    type_code: str | None,
    contracts: Contracts,
) -> str:
    """Return "auto_file" or "needs_human" for one file."""
    if check_result is None:
        return "needs_human"
    if not check_result.all_pass:
        return "needs_human"
    if per_file_blocking:
        return "needs_human"
    if certainty == NOT_APPLICABLE:
        return "needs_human"
    if type_code is None or contracts.never_auto_file(type_code):
        return "needs_human"
    try:
        risk = contracts.auto_file_risk(type_code)
    except ContractError:
        # A type the taxonomy does not price is a type we do not file.
        return "needs_human"
    allowed = _AUTO_FILE_CERTAINTY.get(risk)
    if allowed is None or certainty not in allowed:
        return "needs_human"
    return "auto_file"


def batch_status(blocking: Any) -> str:
    """Return "halt" iff any block_batch code fired anywhere, else "continue"."""
    return "halt" if getattr(blocking, "halt", False) else "continue"


# The blocking codes a waiver can clear. Exactly the findings the doc-check
# screen can waive; today that is one. A waived row that also carries any
# OTHER code stays with a person, because removing only these codes leaves
# the rest for decide() to see.
WAIVER_CLEARABLE_CODES = frozenset({"document_year_mismatch"})


def apply_waiver_coverage(result: Any, waivers: dict[str, str],
                          contracts: Contracts) -> Any:
    """Re-judge the waived rows of one read, after the waivers are known.

    ``result`` is a ``run_read_path.ReadPathResult`` (duck-typed: ``rows``,
    ``summary``, ``render.audit_entries``). ``waivers`` maps the name of a
    file that the intake takes in (at the top of Doc, in Doc/Questionnaires
    or in Doc/Technical) to its waiver reason (``doc_check.load_waivers``).
    CHANGED (2026-10-28, stale texts): this said "a file name at the top of
    Doc". A waiver counts in the two subfolders since 2026-10-27. The
    caller runs this immediately after EVERY ``run_read_path`` return,
    before any plan, screen, summary, or audit is derived from it.

    Per waived row, ``decide()`` re-runs with the waiver-clearable codes
    removed, on the check result the row carries. The row flips ONLY when
    the decision returns auto_file; a row with any other blocking code, a
    failed check, or short certainty stays with a person. A flipped row
    gains ``waiver_cleared: True``, the summary auto_file/needs_human
    counts are recomputed, and the row's audit entry is patched to
    ``filed`` with ``decided_by: "waiver-cleared"``.

    ``result`` is changed in place and returned.
    """
    rows = getattr(result, "rows", None) or []
    if not waivers:
        return result
    audit_entries = getattr(getattr(result, "render", None), "audit_entries", None) or []
    changed = False
    for row in rows:
        name = row.get("original_filename")
        if name not in waivers:
            continue
        if row.get("recommended_action") == "auto_file":
            continue
        codes = [c for c in (row.get("blocking_conditions") or []) if c]
        if not any(c in WAIVER_CLEARABLE_CODES for c in codes):
            # Nothing the waiver can clear fired, so the decision would not
            # move. The row stays exactly as decided.
            continue
        remaining = [c for c in codes if c not in WAIVER_CLEARABLE_CODES]
        action = decide(
            row.get("check_result"),
            remaining,
            row.get("certainty"),
            row.get("type"),
            contracts,
        )
        if action != "auto_file":
            continue
        row["recommended_action"] = "auto_file"
        row["waiver_cleared"] = True
        changed = True
        for entry in audit_entries:
            if entry.get("file") == name and entry.get("action") == "routed_to_human":
                entry["action"] = "filed"
                entry["decided_by"] = "waiver-cleared"
                break
    if changed:
        summary = getattr(result, "summary", None)
        if isinstance(summary, dict):
            summary["auto_file"] = sum(
                1 for r in rows if r.get("recommended_action") == "auto_file"
            )
            summary["needs_human"] = sum(
                1 for r in rows if r.get("recommended_action") == "needs_human"
            )
    return result
