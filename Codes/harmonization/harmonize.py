"""The entry command of the harmonization block (harmonization-2).

    python3 Codes/harmonization/harmonize.py <survey folder>
    python3 Codes/harmonization/harmonize.py <survey folder> --plain

Milestone 1 follows the owner's rulings of 2026-09-26. The command
shows the plan page (plan_page.py) and asks the owner's prompt: "Type
yes to start <survey>, any other responses spawns an agent. ".

* Yes (in any case, with the spaces at its ends removed): the command
  exits 0 and prints nothing more. Nothing runs after the yes.
* An empty line: the prompt shows again. Nothing else happens.
* Any other text: plan_agent.respond gets the survey folder, the text
  and the screen. After the reply, the command reads the survey folder
  again. Then it shows the page and the prompt again, because the agent
  can change the plan choices (plan_choices.py, plan.json). One agent
  session lasts while the page is open (plan_agent.start_page).
* The end of input (a closed pipe): "Nothing ran.", and exit 0.
* Ctrl-C: "Nothing ran.", and exit 130 with no traceback.
* A survey folder that does not exist: the two lines of c104cea, and
  exit 1. A GLD Schema folder with no VAR page: the lines of c104cea,
  and exit 1. A damaged plan.json: one sentence that names the file,
  and exit 1.

--plain, GLD_PLAIN=1 and output to a pipe give the plain form. It has
the same words with no color and no box glyph, and the clock time
before each line.

This path stays Codes/harmonization/harmonize.py, because the launcher
on the laptop calls this file with the full Python path.

The command itself makes no model call and no network call, and it
writes no file. The plan agent is the one part that may call the
model, and only after a typed answer other than yes. The agent writes
plan.json, and only when the owner asks for a change. Each model
request also adds its token counts to the usage ledger in the home
folder (usage_ledger.py). Every model call of the readiness tooling
does the same. The ledger holds numbers only.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import plan_agent  # noqa: E402
import plan_choices  # noqa: E402
import plan_page  # noqa: E402

GLD_SCHEMA = plan_page.GLD_SCHEMA

# The exit code after a Ctrl-C (the shell rule).
INTERRUPTED = 130

NOTHING_RAN = "Nothing ran."
WINDOWS_HINT = ('If Windows asks "Terminate batch job (Y/N)?", type y. '
                "The run has already stopped.")


def _on_windows() -> bool:
    return os.name == "nt"


def missing_folder_text(survey: Path | str) -> tuple[str, str]:
    """The two lines for a survey folder that does not exist (the mock,
    screen 1)."""
    return (plan_page.durable(f"The survey folder {survey} does not "
                              "exist."),
            "Check the path and the quotes. Nothing ran.")


def on_yes(screen: plan_page.Screen, page: plan_page.PlanPage) -> int:
    """The answer was yes. Milestone 1 runs nothing after the yes and
    prints nothing more."""
    return 0


def nothing_ran(screen: plan_page.Screen, *, cut: bool) -> None:
    """Print "Nothing ran." (the end of input and Ctrl-C). ``cut`` means
    that the cursor is still after the prompt, so that line ends
    first."""
    if cut:
        screen.end_prompt_line()
    screen.asking = False
    screen.dim(NOTHING_RAN)


def ask_until_answer(screen: plan_page.Screen,
                     prompt: str) -> str | None:
    """One answer that is not an empty line, without its end spaces, or
    None at the end of input. An empty line shows the prompt again."""
    while True:
        answer = screen.ask(prompt)
        if answer is None:
            return None
        if answer.strip():
            return answer.strip()


def run(survey_dir: Path | str, *, gld_schema: Path | str | None = None,
        ask: Callable | None = None, say: Callable | None = None,
        plain: bool = False, stream: Any = None,
        clock: Callable[[], str] | None = None) -> int:
    """Show the plan page of one survey and ask the owner's prompt.

    ``ask`` reads one typed line (``input`` by default). ``say`` takes
    one plain line (the tests); without it the page goes to ``stream``,
    styled on a terminal and plain otherwise. ``clock`` gives the clock
    time of the plain form. The return value is the exit code.
    """
    screen = plan_page.Screen(say=say, ask=ask, stream=stream, plain=plain,
                              clock=clock)
    survey_argument = str(survey_dir)
    try:
        survey = Path(survey_dir)
        if not survey.is_dir():
            first, second = missing_folder_text(survey)
            screen.mark("fail", first, whole=True)
            screen.line(second, 4)
            return 1
        survey = survey.resolve()
        schema = (Path(gld_schema).resolve() if gld_schema
                  else plan_page.DEFAULT_SCHEMA)
        if not plan_page.section_codes(schema):
            screen.mark("fail", "The GLD Schema folder has no VAR page.",
                        whole=True)
            screen.dim(str(schema), 4)
            screen.line("The run reads the list of GLD variables from "
                        "these pages. Update the repository folder, then "
                        "run " + plan_page.front_door(survey_argument)
                        + " again. Nothing ran.", 4)
            return 1
        # One agent session for this page: a follow-up answer keeps the
        # context, and a new command starts a new session.
        plan_agent.start_page(survey, schema)
        while True:
            # The page reads the disk each time it shows: the agent can
            # change the plan.
            try:
                tasks = plan_page.PlanTasks(survey, schema)
            except plan_choices.PlanFileError as exc:
                screen.mark("fail", plan_page.durable(exc.sentence()),
                            whole=True)
                return 1
            page = plan_page.PlanPage(screen, tasks, survey.name)
            page.show()
            screen.blank()
            answer = ask_until_answer(screen, page.prompt())
            if answer is None:
                nothing_ran(screen, cut=True)
                return 0
            if answer.casefold() == "yes":
                return on_yes(screen, page)
            plan_agent.respond(survey, answer, screen)
    except KeyboardInterrupt:
        nothing_ran(screen, cut=screen.asking)
        if _on_windows():
            screen.dim(WINDOWS_HINT)
        return INTERRUPTED


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder the run works on")
    parser.add_argument("--plain", action="store_true",
                        help="show the plain screen: no color and no box "
                             "glyphs")
    parser.add_argument("--gld-schema", type=Path,
                        default=plan_page.DEFAULT_SCHEMA,
                        help="the GLD Schema folder with the VAR "
                             "pages (default: the repository's own)")
    args = parser.parse_args(argv)
    sys.exit(run(args.survey_dir, plain=args.plain,
                 gld_schema=args.gld_schema))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # A Ctrl-C outside the page (for example during the argument
        # parse) exits the same way, with no traceback.
        sys.exit(INTERRUPTED)
