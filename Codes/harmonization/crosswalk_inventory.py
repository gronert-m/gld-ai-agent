"""Write the crosswalk inventory from prep-2's outputs. No model.

The inventory lists the datasets prep-2's classification marked as
structure tables: lookups, crosswalks and aggregates. A variable
agent that owes a lookup transform reads it to name the crosswalk
file, and the checker verifies the file against it.

Everything comes from two files prep-2 already wrote:

* dataset-classification.json says what each dataset is. A dataset
  belongs in the inventory when its classification carries a word
  from the vocabulary's structures list, read with the same
  word_kind function the classification step uses.
* assembly-plan.json carries the key records. Each inventory entry
  copies its dataset's key columns and the measured key status, read
  with the key agent's own key_status and effective_record.

The output is Work/harmonization/crosswalks.json.

    python3 crosswalk_inventory.py <survey_dir> [--classification PATH]
                                   [--plan PATH] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

INVENTORY_NAME = "crosswalks.json"
HARMONIZATION_DIRNAME = "harmonization"

NONE_SENTENCE = ("no dataset is classified as a lookup, a crosswalk or an "
                 "aggregate table")


def _on_path(folder: str) -> None:
    path = str(CODES / folder)
    if path not in sys.path:
        sys.path.insert(0, path)


def _durable(text: str) -> str:
    _on_path("readiness")
    try:
        from short_paths import durable_text  # noqa: PLC0415
    except ImportError:
        return text
    return durable_text(text)


def structure_words(text: str, vocabulary: dict) -> list[str]:
    """The structure words inside one classification text."""
    _on_path("assembly")
    import dataset_classification as dc  # noqa: PLC0415

    join = str(vocabulary.get("join") or " & ")
    words = str(text or "").replace(join, " ").split()
    return [word.lower() for word in words
            if dc.word_kind(word, vocabulary) == "structures"]


def build_inventory(classification: dict, plan: dict,
                    vocabulary: dict | None = None) -> dict[str, Any]:
    """The inventory object, from the two prep-2 reports."""
    _on_path("assembly")
    import dataset_classification as dc  # noqa: PLC0415
    import key_agent  # noqa: PLC0415

    vocabulary = vocabulary or dc.load_vocabulary()
    by_dataset = {str(record.get("dataset")): record
                  for record in plan.get("keys") or []}
    crosswalks = []
    for row in classification.get("rows") or []:
        words = structure_words(row.get("classification"), vocabulary)
        if not words:
            continue
        record = by_dataset.get(str(row.get("dataset")))
        effective = key_agent.effective_record(record) if record else {}
        crosswalks.append({
            "dataset": row.get("dataset"),
            "classification": row.get("classification"),
            "kinds": words,
            "key": [str(column) for column in effective.get("key") or []],
            "key_status": key_agent.key_status(record),
            "duplicate_rows": (int(effective.get("duplicates") or 0)
                               if record else None),
        })
    out: dict[str, Any] = {
        "survey": classification.get("survey") or plan.get("survey"),
        "crosswalks": crosswalks,
    }
    if not crosswalks:
        out["note"] = NONE_SENTENCE
    return out


def write_inventory(inventory: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_durable(json.dumps(inventory, indent=2, default=str)),
                    encoding="utf-8")
    return path


def default_paths(survey_dir: Path | str) -> dict[str, Path]:
    _on_path("readiness")
    import prep_paths  # noqa: PLC0415

    prep = prep_paths.prep_folder(survey_dir)
    return {
        "classification": prep / "dataset-classification.json",
        "plan": prep / "assembly-plan.json",
        "out": (prep_paths.work_folder(survey_dir) / HARMONIZATION_DIRNAME
                / INVENTORY_NAME),
    }


def run(survey_dir: Path | str, classification_path=None, plan_path=None,
        out_path=None) -> dict[str, Any]:
    """The whole pass: read the two reports, build, write.

    The default paths come from the survey's own folders, so they are
    read only for the paths the caller does not name.
    """
    defaults = (default_paths(survey_dir)
                if not (classification_path and plan_path and out_path)
                else {})
    classification_path = Path(classification_path) if classification_path \
        else defaults["classification"]
    plan_path = Path(plan_path) if plan_path else defaults["plan"]
    for what, path in (("classification", classification_path),
                       ("assembly plan", plan_path)):
        if not path.is_file():
            return {"status": "no_input", "sentence": (
                f"The {what} does not exist: {_durable(str(path))}. Run "
                "harmonization-prep first. Nothing was written.")}
    try:
        classification = json.loads(
            classification_path.read_text(encoding="utf-8"))
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return {"status": "bad_input", "sentence": (
            f"A report of the data preparation cannot be read: {exc}. "
            "Nothing was written.")}
    inventory = build_inventory(classification, plan)
    out = write_inventory(inventory, Path(out_path) if out_path
                          else defaults["out"])
    count = len(inventory["crosswalks"])
    return {"status": "written", "inventory": inventory, "path": out,
            "count": count,
            "sentence": _durable(
                f"The list of crosswalk files of {inventory.get('survey')} "
                f"is ready: {count} crosswalk or lookup "
                f"dataset{'' if count == 1 else 's'}. The file is here: "
                f"{out}")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path)
    parser.add_argument("--classification", type=Path, default=None)
    parser.add_argument("--plan", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    result = run(args.survey_dir, classification_path=args.classification,
                 plan_path=args.plan, out_path=args.out)
    _on_path("harmonization")
    import child_screen  # noqa: PLC0415

    # The pilot runs this step with its output captured and prints its
    # own line, and it shows the last line of a failure. So the lines
    # carry no clock time, and a failure ends with its sentence.
    screen = child_screen.Screen(stamp=False)
    if result["status"] == "written":
        count = result["count"]
        screen.mark("done", f"crosswalk files: {count} crosswalk or lookup "
                            f"dataset{'' if count == 1 else 's'}")
        screen.dim("The file is here: " + child_screen.display_path(
            _durable(str(result["path"]))))
        return
    screen.mark("fail", "crosswalk files: nothing was written", whole=True)
    screen.line(result["sentence"])
    sys.exit(1)


if __name__ == "__main__":
    main()
