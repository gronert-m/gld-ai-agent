"""Write the survey context file from prep-2's outputs. No model.

The survey context is block 3 of every variable agent's brief: the
survey's identity, the dataset legend and the currency. Everything
here comes from files prep-2 already wrote, so the pass is free.

* The survey identity is parsed the way template_locals parses it:
  the folder name CCC_YYYY_SURV gives the country, the year and the
  acronym. A folder that does not fit keeps its name and gets a note.
* The dataset legend gives every dataset of the assembly plan a
  handle, D1 for the master and D2 onward in step order. The section
  screens and the SOURCE tables use the handles.
* The currency is not in prep-2's outputs, so it is null with a note
  that says where to get it.

The output is Work/harmonization/survey_context.json.

    python3 survey_context.py <survey_dir> [--plan PATH] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

CONTEXT_NAME = "survey_context.json"
HARMONIZATION_DIRNAME = "harmonization"

CURRENCY_NOTE = ("the currency is not in prep-2's outputs. Fill it from "
                 "the survey documents before the wage variables run.")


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


def parse_survey_name(name: str) -> dict[str, Any]:
    """The survey identity, split as template_locals splits it."""
    _on_path("assembly")
    import template_locals  # noqa: PLC0415

    split = template_locals._NAME.fullmatch(name)
    if split:
        country, year, acronym = split.groups()
        return {"survey": name, "country": country, "year": year,
                "acronym": acronym}
    return {"survey": name, "country": None, "year": None, "acronym": None,
            "name_note": (f"the folder name {name} does not split into "
                          "CCC_YYYY_SURV, so country, year and acronym "
                          "stay null")}


def dataset_legend(plan: dict) -> tuple[dict[str, str], list[str]]:
    """(the legend, the datasets with no join).

    The legend maps D1 to the master and D2 onward to each step's
    input, in step order. A dataset the plan could not join is listed
    apart and still gets a handle, so a card can cite it.
    """
    ordered: list[str] = []
    master = str(plan.get("master") or "")
    if master:
        ordered.append(master)
    steps = sorted(plan.get("steps") or [],
                   key=lambda step: int(step.get("n") or 0))
    for step in steps:
        name = str(step.get("input") or "")
        if name and name not in ordered:
            ordered.append(name)
    no_join = []
    for gone in plan.get("no_join") or []:
        name = str(gone.get("dataset") or "") if isinstance(gone, dict) \
            else str(gone)
        if name and name not in ordered:
            ordered.append(name)
            no_join.append(name)
    legend = {f"D{number}": name
              for number, name in enumerate(ordered, 1)}
    return legend, no_join


def build_context(survey_dir: Path | str, plan: dict) -> dict[str, Any]:
    """The survey context object, from the folder name and the plan."""
    context = parse_survey_name(Path(survey_dir).name)
    legend, no_join = dataset_legend(plan)
    context["datasets"] = legend
    if no_join:
        context["no_join"] = no_join
    context["currency"] = None
    context["currency_note"] = CURRENCY_NOTE
    return context


def write_context(context: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_durable(json.dumps(context, indent=2, default=str)),
                    encoding="utf-8")
    return path


def default_plan_path(survey_dir: Path | str) -> Path:
    _on_path("readiness")
    import prep_paths  # noqa: PLC0415

    return prep_paths.prep_folder(survey_dir) / "assembly-plan.json"


def default_out_path(survey_dir: Path | str) -> Path:
    _on_path("readiness")
    import prep_paths  # noqa: PLC0415

    return (prep_paths.work_folder(survey_dir) / HARMONIZATION_DIRNAME
            / CONTEXT_NAME)


def run(survey_dir: Path | str, plan_path: Path | str | None = None,
        out_path: Path | str | None = None) -> dict[str, Any]:
    """The whole pass: read the plan, build the context, write it."""
    plan_path = Path(plan_path) if plan_path \
        else default_plan_path(survey_dir)
    if not plan_path.is_file():
        return {"status": "no_plan", "sentence": (
            f"The assembly plan does not exist: {_durable(str(plan_path))}. "
            "Run harmonization-prep first. Nothing was written.")}
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return {"status": "bad_plan", "sentence": (
            f"The assembly plan cannot be read: {_durable(str(plan_path))}: "
            f"{exc}. Nothing was written.")}
    context = build_context(survey_dir, plan)
    out = write_context(context, Path(out_path) if out_path
                        else default_out_path(survey_dir))
    count = len(context["datasets"])
    return {"status": "written", "context": context, "path": out,
            "count": count,
            "sentence": _durable(
                f"The survey context of {context['survey']} is ready: "
                f"{count} dataset{'' if count == 1 else 's'} in the legend. "
                f"The file is here: {out}")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path)
    parser.add_argument("--plan", type=Path, default=None,
                        help="the assembly-plan.json to read; the default "
                             "is the survey's prep folder")
    parser.add_argument("--out", type=Path, default=None,
                        help="the file to write; the default is the "
                             "survey's Work/harmonization folder")
    args = parser.parse_args()
    result = run(args.survey_dir, plan_path=args.plan, out_path=args.out)
    _on_path("harmonization")
    import child_screen  # noqa: PLC0415

    # The pilot runs this step with its output captured and prints its
    # own line, and it shows the last line of a failure. So the lines
    # carry no clock time, and a failure ends with its sentence.
    screen = child_screen.Screen(stamp=False)
    if result["status"] == "written":
        count = result["count"]
        screen.mark("done", f"survey context ready: {count} "
                            f"dataset{'' if count == 1 else 's'} in the "
                            "legend")
        screen.dim("The file is here: " + child_screen.display_path(
            _durable(str(result["path"]))))
        return
    screen.mark("fail", "survey context: nothing was written", whole=True)
    screen.line(result["sentence"])
    sys.exit(1)


if __name__ == "__main__":
    main()
