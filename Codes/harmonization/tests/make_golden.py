"""Write the golden plan pages of c104cea for the fixture surveys.

    git archive c104cea Codes | tar -x -C <folder>
    python3 make_golden.py <folder> golden

The script runs the plan code of the harmonization branch at c104cea
(pilot.py) on each fixture survey of plan_fixtures.py, in the plain
form and in the styled form, and writes each page to the golden folder.
test_plan_page.py compares the page of milestone 1 with these files.

The page ends at the prompt line. The run of c104cea asked its three
machine checks before the plan; the script answers them as passed,
because milestone 1 has no such checks. c104cea showed the resume plan
for the "encoded" state, which milestone 1 leaves out, so the script
prints the fresh plan of c104cea for that state.

Run it only to make the golden files again. It needs no network and
makes no model call.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import plan_fixtures as fx  # noqa: E402


def _refuse(*_args, **_kwargs):
    raise AssertionError("the golden run started a step")


def page(pilot, survey: Path, schema: Path, form: str) -> str:
    stream = fx.Capture(tty=form == "styled")
    screen = pilot._Screen(stream=stream, plain=form == "plain",
                           clock=lambda: fx.CLOCK)
    run = pilot._Pilot(survey.resolve(), str(survey), schema.resolve(),
                       screen, _refuse, _refuse, headless=False,
                       consent_recorded=False)
    with run.environment():
        tasks = run.tasks()
        run.find_stale(tasks)
        tasks = run.tasks()
        run.reopen_view = run.preview_reopen(tasks)
        # Milestone 1 leaves the resume plan out: take the fresh form.
        run.plan_resume = run.plan_fresh
        run.plan(tasks)
        screen._ask = fx.answering(stream, "no")
        run.consent(tasks)
    lines = stream.getvalue().split("\n")
    for index, text in enumerate(lines):
        if "Type yes to " in text:
            return "\n".join(lines[:index + 1]) + "\n"
    # No prompt (no questionnaire, part 1 done): the page is all.
    return stream.getvalue()


def main(argv: list[str]) -> int:
    tree, out = Path(argv[0]).resolve(), Path(argv[1]).resolve()
    sys.path.insert(0, str(tree / "Codes" / "harmonization"))
    import pilot  # noqa: PLC0415 - the c104cea module

    pilot._team_name = lambda: "fixture-team"
    pilot._find_stata = lambda: "/fixture/stata"
    pilot._readiness_lines = lambda _work: None
    for name in ("GLD_PLAIN", "GLD_THEME", "GLD_SKIPPED_QUESTIONNAIRES",
                 "GLD_STALE"):
        os.environ.pop(name, None)
    os.environ["GLD_GLYPHS"] = "unicode"
    out.mkdir(parents=True, exist_ok=True)
    for state in fx.STATES:
        for form in ("plain", "styled"):
            with tempfile.TemporaryDirectory() as tmp:
                schema = fx.build_schema(Path(tmp))
                survey = fx.build_survey(Path(tmp), state)
                text = page(pilot, survey, schema, form)
            (out / f"{state}_{form}.txt").write_text(text,
                                                     encoding="utf-8")
            print(f"wrote {state}_{form}.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
