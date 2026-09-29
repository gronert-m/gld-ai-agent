"""The entry command of the harmonization block (harmonization-2).

    python3 Codes/harmonization/harmonize.py <survey folder>
    python3 Codes/harmonization/harmonize.py <survey folder> --plain
    python3 Codes/harmonization/harmonize.py <survey folder> --lstatus-pilot

The entry page follows the owner's rulings of 2026-09-26. The command
shows the plan page (plan_page.py) and asks the owner's prompt: "Type
yes to start <survey>, any other responses spawns an agent. ".

* Yes (in any case, with the spaces at its ends removed): the command
  saves the assembled dataset that the page shows as the confirmed
  dataset, in <Work>/harmonization/plan.json (plan_choices.py). Then it
  normally exits 0 and prints nothing more. With ``--lstatus-pilot``,
  the same yes continues into one proposal-only labor-status model
  session; there is no second consent question. Every later
  harmonization step uses only that dataset
  (plan_choices.confirmed_dataset). Without an
  assembled dataset on the page, the command prints NO_DATASET, saves
  nothing and exits 1.
* An empty line: the prompt shows again. Nothing else happens.
* Any other text: the planning agent opens as a child process, and the
  command waits for it. The planning agent is the prep agent's program
  (readiness_chat.py) with the stage "plan": the prep tools, the prep
  prompt and a note on its role. Its first question is the page in the
  plain form, then the typed text. A Ctrl-C while it runs goes to the
  agent. When the agent ends, the command reads the survey folder
  again, and it shows the page and the prompt again.
* The end of input (a closed pipe): "Nothing ran.", and exit 0.
* Ctrl-C at the prompt: "Nothing ran.", and exit 130 with no traceback.
* A survey folder that does not exist: the two lines of c104cea, and
  exit 1. A GLD Schema folder with no VAR page: the lines of c104cea,
  and exit 1.

--plain, GLD_PLAIN=1 and output to a pipe give the plain form. It has
the same words with no color and no box glyph, and the clock time
before each line.

This path stays Codes/harmonization/harmonize.py, because the launcher
on the laptop calls this file with the full Python path.

Without ``--lstatus-pilot``, the entry command itself makes no model
call and no network call. It writes one file, plan.json, and only after
a yes. The planning agent may call the model after an answer other than
yes. The pilot may call the model after yes and stops after saving a
schema-valid proposal; it does not execute, check, or approve that
proposal.
"""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import prep_screen  # noqa: E402  (Codes/readiness, through plan_page)

GLD_SCHEMA = plan_page.GLD_SCHEMA

# The exit code after a Ctrl-C (the shell rule).
INTERRUPTED = 130

NOTHING_RAN = "Nothing ran."
WINDOWS_HINT = ('If Windows asks "Terminate batch job (Y/N)?", type y. '
                "The run has already stopped.")

# The line of a yes when the page shows no assembled dataset.
NO_DATASET = ("There is no assembled dataset to confirm, so nothing was "
              "saved.")

# The two lines before the planning agent opens: the lines of prep
# (prep_screen.part_done), with "planning agent".
AGENT_COST = prep_screen.AGENT_COST.replace("prep agent", "planning agent")
AGENT_CAN = prep_screen.AGENT_CAN


def _on_windows() -> bool:
    return os.name == "nt"


def missing_folder_text(survey: Path | str) -> tuple[str, str]:
    """The two lines for a survey folder that does not exist (the mock,
    screen 1)."""
    return (plan_page.durable(f"The survey folder {survey} does not "
                              "exist."),
            "Check the path and the quotes. Nothing ran.")


def on_yes(screen: plan_page.Screen, page: plan_page.PlanPage) -> int:
    """The answer was yes. Save the assembled dataset that the page
    showed as the confirmed dataset, and print nothing more. Without an
    assembled dataset, print NO_DATASET and save nothing."""
    facts = page.facts or {}
    dataset = Path(facts["path"]) if facts.get("state") == "assembled" \
        else None
    if dataset is None or not dataset.is_file():
        screen.line(NO_DATASET)
        return 1
    try:
        plan_choices.save_dataset(page.tasks.survey, dataset)
    except plan_choices.DatasetError as error:
        screen.line(str(error))
        return 1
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


# ---------------------------------------------------------------------------
# the planning agent
# ---------------------------------------------------------------------------


def opening(page: plan_page.PlanPage, answer: str) -> str:
    """The first question of the planning agent: the page in the plain
    form, then the typed text. The page prints no data value."""
    lines: list[str] = []
    plan_page.PlanPage(plan_page.Screen(say=lines.append), page.tasks,
                       page.survey_name,
                       proposal_only=page.proposal_only).show()
    shown = "\n".join(lines).strip("\n")
    return (f"The person sees this plan page:\n{shown}\n\n"
            f"The person typed:\n{answer}")


def agent_command(survey: Path, first: str) -> list[str]:
    """The command line of the planning agent: the prep agent's command
    (run_harmonization_prep.build_chat_command) with the stage "plan"
    and the durable prep folder, then --ask with the first question."""
    import prep_paths  # noqa: PLC0415
    import run_harmonization_prep as prep  # noqa: PLC0415

    prep_dir = prep_paths.prep_folder(survey)
    readiness = prep_dir.parent / prep.OUT_DIRNAME
    return prep.build_chat_command(readiness / "metadata",
                                   readiness / "docreview", survey,
                                   stage="plan", prep_dir=prep_dir) \
        + ["--ask", first]


def _agent_has_ctrl_c(signum: int, frame: Any) -> None:
    """The SIGINT handler while the planning agent runs: the Ctrl-C
    belongs to the agent, so the page does nothing."""


def run_agent(command: list[str]) -> int:
    """Run the planning agent and wait for its end. The return value is
    its exit code.

    A Ctrl-C while it runs stops the agent's turn or the agent, and the
    page stays. The handler is a function and not SIG_IGN, because a
    child keeps an ignored signal, and the agent needs its own Ctrl-C.
    """
    held = signal.signal(signal.SIGINT, _agent_has_ctrl_c)
    try:
        return subprocess.run(command).returncode
    finally:
        signal.signal(signal.SIGINT, held)


def open_agent(screen: plan_page.Screen, page: plan_page.PlanPage,
               answer: str) -> None:
    """The two lines of prep, then the planning agent with the page and
    the typed text."""
    screen.blank()
    screen.line(screen.c("y", AGENT_COST))
    screen.line(AGENT_CAN)
    run_agent(agent_command(page.tasks.survey, opening(page, answer)))


def run(survey_dir: Path | str, *, gld_schema: Path | str | None = None,
        ask: Callable | None = None, say: Callable | None = None,
        plain: bool = False, stream: Any = None,
        clock: Callable[[], str] | None = None,
        after_confirmation: Callable[[Path, plan_page.Screen], int]
        | None = None) -> int:
    """Show the plan page of one survey and ask the owner's prompt.

    ``ask`` reads one typed line (``input`` by default). ``say`` takes
    one plain line (the tests); without it the page goes to ``stream``,
    styled on a terminal and plain otherwise. ``clock`` gives the clock
    time of the plain form. ``after_confirmation`` is an optional next
    proposal-only stage called after the confirmed dataset is saved.
    The return value is the exit code.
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
        while True:
            # The page reads the disk each time it shows: the planning
            # agent can change the assembly.
            tasks = plan_page.PlanTasks(survey, schema)
            page = plan_page.PlanPage(
                screen, tasks, survey.name,
                proposal_only=after_confirmation is not None,
            )
            page.show()
            screen.blank()
            answer = ask_until_answer(screen, page.prompt())
            if answer is None:
                nothing_ran(screen, cut=True)
                return 0
            if answer.casefold() == "yes":
                status = on_yes(screen, page)
                if status or after_confirmation is None:
                    return status
                return int(after_confirmation(survey, screen))
            open_agent(screen, page, answer)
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
    parser.add_argument(
        "--lstatus-pilot", action="store_true",
        help=("after the plan-page yes, build the trusted payload and ask "
              "the lstatus specialist for a proposal only"),
    )
    args = parser.parse_args(argv)

    if args.lstatus_pilot \
            and args.gld_schema.resolve() != plan_page.DEFAULT_SCHEMA.resolve():
        parser.error(
            "--gld-schema cannot be combined with --lstatus-pilot; the pilot "
            "uses the repository's pinned GLD contracts and output schemas"
        )

    after_confirmation = None
    if args.lstatus_pilot:
        def after_confirmation(survey: Path,
                               screen: plan_page.Screen) -> int:
            import lstatus_pilot  # noqa: PLC0415

            return lstatus_pilot.run(survey, say=screen.line)

    sys.exit(run(args.survey_dir, plain=args.plain,
                 gld_schema=args.gld_schema,
                 after_confirmation=after_confirmation))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # A Ctrl-C outside the page (for example during the argument
        # parse) exits the same way, with no traceback.
        sys.exit(INTERRUPTED)
