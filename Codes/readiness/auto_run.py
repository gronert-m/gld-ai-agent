"""The automatic answers of a run with --auto.

Added (2026-11-12). The owner, 2026-11-12: "can we add a feature where we
have harmonization-readiness --auto that it just auto runs the conversion
etc... requires no more human approval same with harmonization-prep".

harmonization-readiness --auto and harmonization-prep --auto ask no person.
The command line is the consent. Each question of the vertical screen
still prints, and this module gives its answer:

* a "Type yes to ..." question and a "(y/n)" question get yes;
* a choice list ("Type all, ...") gets all;
* an agent question gets Enter, so no agent and no chat opens;
* the question about the files that look like data exports gets Enter,
  so no respondent row goes to the model;
* a question that needs a real choice gets Enter, and the point goes on
  the list that the run prints at its end (``points``). These are the
  move of a source file after a conversion that gave no .dta file, the
  keep rule of a merge, the missing ReadMe and a document year that does
  not match the survey;
* a question that this table does not know gets the end of input, as a
  run with no keyboard does, and it goes on the list too.

The run sets GLD_AUTO=1 (``start``), so doc-review and each other child
process answers in the same way. The keyboard is closed for the process,
so a question that does not come through the vertical screen gets the
end of input and never waits. A run with no --auto never calls ``start``,
and ``on`` is then False everywhere.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Any, Callable, Iterable

ENV = "GLD_AUTO"
ENV_POINTS = "GLD_AUTO_POINTS"
# The exit code of a run with --auto that ends with a point for a person.
EXIT_NEEDS_PERSON = 4
HEADING = "POINTS FOR A PERSON"
# What the screen shows after the prompt.
SHOWN_ENTER = "(--auto: no answer)"
# The same question this many times in a row gets the end of input, so a
# question that asks again and again cannot keep the run.
MAX_SAME = 200

_LAST = {"prompt": "", "count": 0}


def on() -> bool:
    """True in a run with --auto, and in each child process of it."""
    return os.environ.get(ENV, "").strip() == "1"


def start() -> None:
    """Start the automatic run in this process: the mark for the child
    processes, the file of the points, and no keyboard."""
    os.environ[ENV] = "1"
    if not os.environ.get(ENV_POINTS):
        handle, name = tempfile.mkstemp(prefix="gld-auto-", suffix=".jsonl")
        os.close(handle)
        os.environ[ENV_POINTS] = name
    close_keyboard()


def close_keyboard() -> None:
    """Give the end of input to each read of this process."""
    sys.stdin = open(os.devnull, encoding="utf-8")  # noqa: SIM115


def point(text: str) -> None:
    """Add one point that needs a person. The same text counts one time."""
    text = " ".join(str(text).split())
    name = os.environ.get(ENV_POINTS)
    if not text or not name:
        return
    try:
        with open(name, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(text) + "\n")
    except OSError:
        pass


def points() -> list[str]:
    """The points of this run, in the order that the run found them."""
    name = os.environ.get(ENV_POINTS)
    found: list[str] = []
    try:
        lines = Path(name).read_text(encoding="utf-8").splitlines() \
            if name else []
    except OSError:
        lines = []
    for line in lines:
        try:
            text = str(json.loads(line))
        except ValueError:
            continue
        if text and text not in found:
            found.append(text)
    return found


def finish() -> None:
    """Remove the file of the points at the end of the run."""
    name = os.environ.pop(ENV_POINTS, None)
    if name:
        try:
            os.unlink(name)
        except OSError:
            pass


def decide(prompt: str, question: str = "") -> tuple[str | None, str]:
    """(the automatic answer, the point for a person or "").

    The answer None is the end of input. ``question`` is the line that
    the screen showed before the prompt.
    """
    said = " ".join(str(prompt).split())
    low = said.casefold()
    about = " ".join(str(question).split())
    if low.startswith("waive it, open the agent, or leave it"):
        return "", ("The year of a document does not match the survey. A "
                    "person decides: waive it, archive it or leave it.")
    if "open it" in low or "agent?" in low or "open the agent" in low:
        return "", ""
    if "include them" in low:
        # The files that look like data exports. The pipeline names them.
        return "", ""
    if low.startswith("type a or d"):
        return "", ""
    if low.startswith("type yes to move it"):
        return "", (f"{about} The run did not move it: the conversion gave "
                    "no .dta file for it, and a person decides what "
                    "happens to the source file.")
    if low.startswith("type what to keep"):
        return "", ("The assembly needs the keep rule of a merge, and a "
                    "person types it. Run harmonization-prep without "
                    "--auto.")
    if low.startswith("write the readme now"):
        return "", ("The ReadMe is missing in Doc/Technical. Its "
                    "classification and its data access need a person.")
    if low.startswith("type all") or (
            low.startswith("or enter to review")
            and about.casefold().startswith("type all")):
        # The first question of the label review. A wide prompt shows in
        # two lines, and its last part is then the prompt.
        return "all", ""
    if low.startswith("type yes to "):
        return "yes", ""
    if "[a]ccept" in low or (low.startswith("or enter to defer")
                             and "[a]ccept" in about.casefold()):
        return "a", ""
    if low.endswith("(y/n):") or low == "type y or n:":
        return "yes", ""
    return None, ("A question has no automatic answer: "
                  + " ".join(part for part in (about, said) if part))


def answer(prompt: str, question: str = "") -> tuple[str | None, str]:
    """(the automatic answer, the text for the screen), with the point
    recorded. The same prompt MAX_SAME times in a row gets the end of
    input, and that is a point."""
    said = " ".join(f"{question} {prompt}".split())
    if said == _LAST["prompt"]:
        _LAST["count"] += 1
    else:
        _LAST.update(prompt=said, count=1)
    given, needs = decide(prompt, question)
    if given is not None and _LAST["count"] >= MAX_SAME:
        given, needs = None, f"A question came again and again: {said}"
    if needs:
        point(needs)
    return given, (f"{given} (--auto)" if given else SHOWN_ENTER)


def typed(prompt: str) -> str:
    """One answer for a caller that reads with input(): the prompt and
    the answer print on one line. The end of input raises EOFError."""
    given, shown = answer(prompt)
    print(f"{prompt}{shown}", flush=True)
    if given is None:
        raise EOFError
    return given


def start_block(b: Any, paid: Iterable[str], notes: Iterable[str] = ()
                ) -> None:
    """The AUTO block before the first step, on the vertical screen ``b``
    (blocks.Blocks): --auto is the consent, each paid step that this run
    can start with its request limit, then ``notes`` (a --no flag that
    wins, a missing model connection). No question follows it."""
    paid = [text for text in paid if text]
    b.label("AUTO", "--auto is the consent for each step of this run.")
    b.line("No question waits for an answer. No agent and no chat opens.")
    if paid:
        b.line("The paid steps that this run can start:")
        for text in paid:
            b.line(f"- {text}", hang=2)
    else:
        b.line("This run can start no paid step.")
    for text in notes:
        if text:
            b.line(text)


def show_end(emit: Callable[[str], None], extra: Iterable[str] = ()) -> int:
    """Print the points of the run under HEADING, then ``extra`` (the
    steps that failed). Returns EXIT_NEEDS_PERSON when the list has a
    point, else 0. The file of the points goes away."""
    found = points()
    for text in extra:
        text = " ".join(str(text).split())
        if text and text not in found:
            found.append(text)
    finish()
    emit("")
    if not found:
        emit("  --auto: no point needs a person.")
        return 0
    emit(HEADING)
    for number, text in enumerate(found, 1):
        parts = textwrap.wrap(text, 92, break_long_words=False,
                              break_on_hyphens=False) or [""]
        emit(f"  {number:<3}{parts[0]}")
        for part in parts[1:]:
            emit("     " + part)
    emit(f"  The exit code is {EXIT_NEEDS_PERSON}.")
    return EXIT_NEEDS_PERSON
