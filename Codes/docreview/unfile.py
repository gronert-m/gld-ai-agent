"""Step 2.0 - Unfile the documents that were mis-filed by hand.

Real survey folders arrive with files already sitting inside the two GFFS
destinations, Doc/Questionnaires and Doc/Technical, filed there by hand over
the years. A file whose name follows the GFFS standard is treated as filed
and left exactly where it is. A file whose name does not follow the standard
cannot be trusted as filed: it is moved OUT to the top of Doc, where intake
picks it up and the full doc-review classifies it and files it properly.

What counts as aligned with the GFFS standard, all judged by the same
contracts the pipeline enforces everywhere else:

  * the protected ReadMe, by its exact contract name - never touched;
  * ``{survey_id}_Other-##.ext`` - the numbered escape hatch;
  * ``{survey_id}_{prefix}{descriptor}.ext`` where the prefix is one of the
    taxonomy's filename prefixes and the whole name matches the GFFS shape.

Safety rules, same character as filing.py:

  * a move never overwrites: a top-level file with the same name means the
    mis-filed file is HELD in place and reported, not clobbered;
  * every move is recorded in unfiled_documents.json next to the other run
    records, from -> to, so the step is reviewable and reversible;
  * nothing outside Doc/Questionnaires and Doc/Technical is ever touched.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from assemble import WELL_FORMED_RE, _OTHER_NUMBER_RE
from contracts import load_contracts
from intake import QUESTIONNAIRES, TECHNICAL, parse_folder_name

RECORD_FILENAME = "unfiled_documents.json"


@dataclass
class UnfilePlan:
    survey_id: str
    moves: list[dict[str, Any]] = field(default_factory=list)   # will move
    aligned: list[str] = field(default_factory=list)            # stays, filed
    protected: list[str] = field(default_factory=list)          # stays, ReadMe
    held: list[dict[str, Any]] = field(default_factory=list)    # cannot move


def known_prefixes(contracts: Any) -> tuple[re.Pattern, ...]:
    """Every filename prefix the taxonomy declares, as patterns.

    The taxonomy writes prefixes as templates: ``ISIC-R#-`` means a real
    file says ``ISIC-R4-``, and ``ISCO-####-`` means ``ISCO-2008-``. Each
    ``#`` stands for one digit, so the prefixes compile to regexes rather
    than being compared with startswith.

    The classification tokens themselves are added as literal prefixes,
    because ``assemble._prefix_for`` builds those names from the token,
    not from the template. ``ISIC-R3.1-`` is the case the template
    misses: ``#`` stands for one digit, and ``3.1`` is not one digit, so
    without the tokens a correctly named R3.1 file would be judged
    unaligned.
    """
    taxonomy = contracts.raw.get("document_taxonomy", {})
    entries = list(taxonomy.get("types", []) or [])
    entries += list(taxonomy.get("escape_hatches", []) or [])
    patterns = []
    for entry in entries:
        prefix = entry.get("filename_prefix")
        if not prefix:
            continue
        escaped = re.escape(str(prefix)).replace(r"\#", r"\d")
        patterns.append(re.compile("^" + escaped))
    for token in sorted(contracts.classification_tokens()):
        patterns.append(re.compile("^" + re.escape(str(token))))
    return tuple(patterns)


def is_gffs_aligned(name: str, survey_id: str, contracts: Any) -> bool:
    """Does this filename follow the GFFS standard for THIS survey?"""
    if name == contracts.readme_filename():
        return True
    stem_start = f"{survey_id}_"
    if not name.startswith(stem_start):
        return False
    if _OTHER_NUMBER_RE.search(name):
        return True
    if not WELL_FORMED_RE.fullmatch(name):
        return False
    details = name[len(stem_start):]
    return any(pattern.match(details) for pattern in known_prefixes(contracts))


def plan_unfiling(doc_dir: Path, contracts: Any) -> UnfilePlan:
    """Decide, file by file, what stays and what gets pulled back out.

    Pure planning: nothing moves here, which is what makes the decision
    testable and printable before anything acts on it.
    """
    doc_dir = Path(doc_dir).resolve()
    survey_id, _ = parse_folder_name(doc_dir.parent.name)
    if survey_id is None:
        raise SystemExit(
            f"cannot judge GFFS alignment: the folder name "
            f"{doc_dir.parent.name!r} does not yield a survey id"
        )
    plan = UnfilePlan(survey_id=survey_id)
    readme = contracts.readme_filename()

    for rel in (QUESTIONNAIRES, TECHNICAL):
        sub = doc_dir.parent / rel
        if not sub.is_dir():
            continue
        for child in sorted(sub.iterdir()):
            if not child.is_file():
                continue
            shown = f"{rel}/{child.name}"
            if child.name == readme:
                plan.protected.append(shown)
                continue
            if is_gffs_aligned(child.name, survey_id, contracts):
                plan.aligned.append(shown)
                continue
            target = doc_dir / child.name
            if target.exists():
                plan.held.append({
                    "from": shown,
                    "reason": f"a file named {child.name!r} already sits at "
                              "the top of Doc; refusing to overwrite either",
                })
                continue
            plan.moves.append({"from": shown, "to": child.name,
                               "source": str(child), "target": str(target)})
    return plan


def apply_unfiling(plan: UnfilePlan, doc_dir: Path,
                   record_dir: Path | None = None) -> Path | None:
    """Perform the planned moves and write the record. Returns the record path."""
    doc_dir = Path(doc_dir).resolve()
    for move in plan.moves:
        source, target = Path(move["source"]), Path(move["target"])
        if target.exists():  # re-checked at act time, same rule as filing.py
            plan.held.append({"from": move["from"],
                              "reason": "target appeared before the move"})
            continue
        shutil.move(str(source), str(target))
        move["moved"] = True

    record_dir = Path(record_dir) if record_dir else doc_dir
    record_dir.mkdir(parents=True, exist_ok=True)
    record_path = record_dir / RECORD_FILENAME
    record = {
        "survey_id": plan.survey_id,
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "moved": [{"from": m["from"], "to": m["to"]}
                  for m in plan.moves if m.get("moved")],
        "held": plan.held,
        "left_aligned": plan.aligned,
        "left_protected": plan.protected,
        "note": ("files moved to the top of Doc did not follow the GFFS "
                 "naming standard and are awaiting doc-review; nothing was "
                 "overwritten and nothing was deleted"),
    }
    record_path.write_text(json.dumps(record, indent=2))
    return record_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doc-dir", required=True, type=Path,
                        help="the survey's Doc folder")
    parser.add_argument("--record-dir", type=Path, default=None,
                        help="where unfiled_documents.json goes "
                             "(default: the Doc folder itself)")
    parser.add_argument("--plan-only", action="store_true",
                        help="print the plan and move nothing")
    args = parser.parse_args()

    doc_dir = args.doc_dir.resolve()
    if not doc_dir.is_dir():
        sys.exit(f"not a folder: {doc_dir}")

    contracts = load_contracts()
    plan = plan_unfiling(doc_dir, contracts)

    print(f"Unfiling check for {plan.survey_id}:")
    print(f"  aligned with GFFS, left in place : {len(plan.aligned)}")
    print(f"  protected ReadMe, left in place  : {len(plan.protected)}")
    print(f"  mis-named, to unfile             : {len(plan.moves)}")
    for move in plan.moves:
        print(f"    {move['from']} -> Doc/{move['to']}")
    for held in plan.held:
        print(f"  HELD: {held['from']}: {held['reason']}")

    if args.plan_only:
        print("plan only; nothing moved.")
        return
    record = apply_unfiling(plan, doc_dir, args.record_dir)
    moved = sum(1 for m in plan.moves if m.get("moved"))
    print(f"moved {moved} file(s); record: {record}")


if __name__ == "__main__":
    main()
