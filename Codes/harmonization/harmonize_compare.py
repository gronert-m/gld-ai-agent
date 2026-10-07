"""The command harmonize-compare: how much of an earlier harmonization a new
year can reuse.

    harmonize-compare "<survey 1 folder>" "<survey 2 folder>"

Added (2026-10-07, harmonize-compare, part A). Owner, 2026-10-06: "i also
want to create a command called harmonize-compare [survey 1] [survey 2]...
lets say we already have harmonization for 2023, and we need to compare the
variable profile, how much we can re-use the harmonization for 2023... the
goal here is to make ahrmonization more efficinet ... it only needs the one
that are not recyclable".

Survey 1 is the reference year: it has a GLD do-file. Survey 2 is the new
year. Each folder can be the survey container, the raw master or a GLD
folder. The command compares the raw variables of the two years
(compare_typology.py), reads the do-file of survey 1 (compare_logic.py) and
gives each GLD variable one class: reuse, reuse_renamed, review, redo or
built_by_code (compare_plan.py). It writes plan.json, comparison.json and
report.md into <Work>/harmonization/reuse of survey 2, and nothing anywhere
else.

The command makes no model call and no network call. It asks nothing. It
reads data rows only to count, and it writes aggregates only. It never
reads the do-file or the harmonized file of survey 2, any Data/Harmonized
file of survey 2, or any Archive subfolder.

A refusal is one line, exit 1, and nothing is written.

CHANGED (2026-10-07, harmonize-compare, part B): the plan names the code
cards (compare_plan._reuse_cards), and the harmonization run builds them
(reuse_cards.py). The fidelity gate reads one more file: the harmonized
file of survey 1, which is the reference result of its own do-file
(compare_gate.py). The page says how many cards code builds, and it names
each variable that the gate refused.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import compare_inventory as inventory  # noqa: E402
import compare_plan  # noqa: E402
import plan_page  # noqa: E402

USAGE = 'harmonize-compare "<survey 1 folder>" "<survey 2 folder>"'


def check(first: str, second: str) -> tuple[inventory.Survey, inventory.Survey]:
    """The two surveys, or a CompareError with the one-line refusal."""
    surveys = []
    for folder in (first, second):
        survey = inventory.resolve_survey(folder)
        if survey is None:
            raise inventory.CompareError(f"{folder} is not a GLD survey folder.")
        surveys.append(survey)
    reference, new = surveys
    if (reference.country, reference.survey.casefold()) != \
            (new.country, new.survey.casefold()):
        raise inventory.CompareError(
            f"{reference.kind} and {new.kind} are not the same survey. "
            "Compare two years of one survey.")
    if reference.year == new.year:
        raise inventory.CompareError(
            f"Both folders are {new.label}. Give two different years.")
    return reference, new


def _safe_folder(new: inventory.Survey) -> Path:
    folder = compare_plan.reuse_folder(new)
    try:
        folder.resolve(strict=False).relative_to(new.container.resolve())
    except ValueError:
        raise inventory.CompareError(
            f"The reuse folder of {new.label} is outside the survey folder."
        ) from None
    return folder


def page_reason(entry: dict[str, Any], new: inventory.Survey) -> str:
    """The first reason of a variable, for its page line. The dropped
    inputs of one variable share one line."""
    reasons = entry["reasons"]
    if not reasons:
        return ""
    dropped = [compare_plan.short(item["input"]) for item in reasons
               if item["code"] == "DR"]
    if reasons[0]["code"] == "DR" and len(dropped) > 1:
        shown = dropped[:3]
        rest = len(dropped) - len(shown)
        names = ", ".join(shown) + (f" and {rest} more" if rest else "")
        if not rest:
            names = ", ".join(shown[:-1]) + " and " + shown[-1]
        return f"{names} are not in {new.label}."
    return reasons[0]["text"]


def show(screen: plan_page.Screen, result: compare_plan.Result,
         folder: Path) -> None:
    ref, new = result.reference, result.new
    version = inventory.gld_version(result.gld)
    screen.box(f"HARMONIZE-COMPARE · {ref.label} ({version} do-file) and "
               f"{new.label}")
    screen.blank()
    if ref.year > new.year:
        screen.line(f"The reference year {ref.year} is later than the new "
                    f"year {new.year}.")
    for line in compare_plan.headline(result):
        screen.line(line)
    # CHANGED (2026-10-07, check round 1): a reuse_renamed variable gets a
    # flag line that names the rename. Owner, 2026-10-06: "If different
    # name we have to flag it".
    look = [entry for entry in result.variables
            if entry["class"] in ("redo", "review", "reuse_renamed")]
    if look:
        screen.blank()
        for kind, word in (("redo", "Redo"), ("review", "Review"),
                           ("reuse_renamed", "Renamed")):
            for entry in look:
                if entry["class"] != kind:
                    continue
                text = (compare_plan.rename_text(entry["renames"], new)
                        if kind == "reuse_renamed" else page_reason(entry, new))
                screen.mark("flag", f"{word:<7} {entry['variable']:<16} {text}")
    screen.blank()
    screen.line(compare_plan.LIMITS_TEXT[0])
    screen.line(compare_plan.raw_line(result))
    line = compare_plan.questionnaire_line(result)
    if line:
        screen.mark("flag", line)
    labels = sum(1 for record in result.comparison.records
                 if record.label_changed())
    if labels:
        screen.line(f"Notes: {labels} label{'s' if labels != 1 else ''} "
                    "changed their words. See the report.")
    for note in result.assembly:
        screen.mark("flag", note["text"])
    # CHANGED (2026-10-07, part B): the gate lines and the run line. The
    # line "The harmonization run does not read the plan yet." is gone.
    for line in compare_plan.gate_lines(result):
        screen.mark("flag", line)
    for entry in result.variables:
        if entry["variable"] in (result.gate or {}).get("refused", []):
            gate = entry["card"].get("gate") or {}
            screen.mark("flag", f"Gate    {entry['variable']:<16} "
                        f"{gate.get('text', '')}")
    screen.line(compare_plan.RUN_LINE)
    screen.blank()
    try:
        shown = folder.relative_to(new.container).as_posix()
    except ValueError:
        shown = str(folder)
    screen.mark("done", f"Wrote {shown}/plan.json, comparison.json and "
                "report.md.")


def run(argv: list[str], *, say: Callable[[str], Any] | None = None,
        stream: Any = None, plain: bool = False) -> int:
    """The command. The return value is the exit code."""
    plain = plain or os.environ.get("GLD_PLAIN") == "1"
    screen = plan_page.Screen(say=say, stream=stream, plain=plain)
    if len(argv) != 2 or any(item.startswith("-") for item in argv):
        screen.mark("fail", "Give two survey folders: " + USAGE, whole=True)
        return 1
    try:
        reference, new = check(argv[0], argv[1])
        folder = _safe_folder(new)
        result = compare_plan.run(reference, new)
    except inventory.CompareError as error:
        screen.mark("fail", str(error), whole=True)
        return 1
    compare_plan.write(result, folder)
    show(screen, result, folder)
    return 0


def main(argv: list[str] | None = None) -> None:
    try:
        code = run(list(sys.argv[1:] if argv is None else argv))
    except KeyboardInterrupt:
        print("harmonize-compare was interrupted. Nothing was written.")
        code = 130
    raise SystemExit(code)


if __name__ == "__main__":
    main()
