"""The autopilot of the harmonization block: one command, one yes.

    python3 Codes/harmonization/harmonize.py <survey folder>

The pilot drives the chain to completion. It computes the chain
status the same way the entry command does, shows the plan, and asks
for one typed yes. That yes is the run consent (see GLOSSARY.md): it
covers the run's billable steps. After the yes, the pilot launches
each step's proven CLI as a subprocess with the consent flag that
step accepts (--encode, --run, or --yes). The critical gate, the
prep-2 keep rules, and the review keys stay interactive: the child
process inherits stdin and stdout, so its prompts reach the person.
The pilot never answers a step's question itself.

After the survey-wide steps, the sections run one at a time, in the
review loop's section order: the candidates, then every variable the
candidates file names, then the Stata fidelity run, then the
benchmark sweep, then that section's review. Only then the next
section starts.

The failure rule: a step that exits nonzero stops the pilot. The
stop names the step and prints the same command for a by-hand retry,
and the next pilot run resumes there. A variable step gets one
rerun. A second failure moves on, and the section summary reports it
by exception: "N of M variables carded, K failed".

The pilot imports no model adapter and fetches nothing. It only
launches the proven CLIs and reads the files they write. Everything
it prints is a plain sentence; the step's own screens carry the
detail.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import harmonize  # noqa: E402
import revisions  # noqa: E402

ROOT = harmonize.ROOT

# The schema section codes and the section names the review loop
# orders by. A code outside this map sorts after these, by name,
# the same rule the review loop applies.
SECTION_NAMES = {"SUR": "survey", "GEO": "geography",
                 "DEM": "demography", "EDU": "education",
                 "TRN": "training", "LAB": "labor", "MIG": "migration"}

# The chain steps the survey-wide loop runs before the sections.
GLOBAL_STEPS = ("prep-2 classification", "prep-2 assembly",
                "encode questionnaires")

CONSENT_PROMPT = ("run {name} end to end? The billable steps call "
                  "the gateway. Type yes to run: ")

TOKEN_SCALE_SENTENCE = ("Token numbers are a scale, not a bill. Each "
                        "billable step prints its own estimate before "
                        "it runs.")

# What a headless stop calls each billable step. The sentence names
# the step a person would recognize, not the module file.
BILLABLE_NOUNS = {"encode questionnaires": "the encoder",
                  "section candidates": "the candidates step",
                  "variable coding": "the variable coder"}

# The review states that still wait for the person, as review.py
# defines them, plus the skipped state the review re-offers.
_WAITING_STATES = {"pending", "pending_review", "skipped"}


def _default_spawn(command: str) -> int:
    """Run one printed command from the repository root. The child
    inherits stdin and stdout, so its screens and prompts reach the
    person."""
    done = subprocess.run(shlex.split(command), cwd=str(ROOT),
                          check=False)
    return int(done.returncode)


def _default_sweep(survey: Path, gld_schema: Path, section: str,
                   cards_dir: Path) -> dict[str, Any]:
    import benchmarks  # noqa: PLC0415

    return benchmarks.sweep_section(survey, gld_schema, section,
                                    cards_dir=cards_dir)


def section_order(gld_schema: Path | str) -> list[str]:
    """The schema's section codes in the review loop's section order.

    The order comes from the review module's own section ranking, so
    the pilot and the review walk the sections the same way.
    """
    review = harmonize._review_module()
    root = Path(gld_schema)
    codes = []
    try:
        for path in sorted(root.iterdir()):
            if path.is_dir() and not path.name.startswith(".") \
                    and any(path.glob("VAR-*.md")):
                codes.append(path.name)
    except OSError:
        return []

    def rank(code: str):
        name = SECTION_NAMES.get(code.upper(), code.casefold())
        return review._section_rank(name)

    return sorted(codes, key=rank)


def plan_lines(steps: list[dict], survey_name: str) -> list[str]:
    """The plan the person reads before the one typed yes."""
    lines = [f"the plan for {survey_name}: the pending steps, "
             "in order."]
    n = 0
    for step in steps:
        if step["done"] or step["optional"]:
            continue
        n += 1
        if step["name"].startswith("prep-2"):
            word = "free entry; the step asks its own consents"
        elif step["billable"]:
            word = "billable"
        else:
            word = "free"
        lines.append(f"  {n}. {step['name']} ({word})")
    lines.append("sections run one at a time: candidates, every "
                 "variable, Stata fidelity, then the review.")
    lines.append(TOKEN_SCALE_SENTENCE)
    return lines


class _Halt(Exception):
    """One stop of the pilot, with the sentences the person reads."""

    def __init__(self, lines: list[str]) -> None:
        super().__init__(lines[0] if lines else "the pilot stopped")
        self.lines = lines


class _CleanStop(_Halt):
    """A headless stop that is not a failure. The run exits 0."""


def _billable_stop(step_name: str) -> _CleanStop:
    noun = BILLABLE_NOUNS.get(step_name, "the step " + step_name)
    return _CleanStop([
        f"the request recorded no billable consent; {noun} is "
        "billable. Nothing billable was run."])


def _failure(name: str, command: str, code: int) -> _Halt:
    return _Halt([
        f"the step {name} failed (exit {code}). The pilot stops here.",
        "retry it by hand:",
        "  " + command,
        "the next pilot run resumes at this step.",
    ])


def _no_progress(name: str, command: str) -> _Halt:
    return _Halt([
        f"the step {name} ran but the chain did not advance. "
        "The pilot stops here.",
        "run it by hand and read its screen:",
        "  " + command,
    ])


# ---------------------------------------------------------------------------
# the section rhythm
# ---------------------------------------------------------------------------


def _card_state(card: dict) -> str:
    return str((card.get("review") or {}).get("state") or "pending")


def _current_cards(cards_dir: Path) -> dict[str, dict]:
    if not Path(cards_dir).is_dir():
        return {}
    try:
        return {str(card.get("variable")): card
                for card in revisions.load_current(cards_dir)}
    except (OSError, ValueError) as exc:
        raise _Halt([f"the cards under {cards_dir} could not be "
                     f"read: {exc}. The pilot stops here."]) from None


def _targets(candidates: Path) -> list[str]:
    try:
        artifact = json.loads(candidates.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise _Halt([f"the candidates file {candidates} could not be "
                     f"read: {exc}. The pilot stops here."]) from None
    entries = artifact.get("entries")
    if not isinstance(entries, dict):
        raise _Halt([f"the candidates file {candidates} names no "
                     "entries. The pilot stops here."])
    return sorted(entries)


def _run_section(code: str, *, survey: Path, schema: Path, work: Path,
                 cards_dir: Path, say: Callable, spawn: Callable,
                 sweep: Callable, headless: bool = False,
                 consent_recorded: bool = False) -> None:
    """One section, start to review. Raises _Halt on a stop."""
    candidates = work / f"candidates-{code.casefold()}.json"

    # 1. the candidates.
    if not candidates.is_file():
        if headless and not consent_recorded:
            raise _billable_stop("section candidates")
        command = harmonize._command(
            harmonize.SECTION_MODULE, survey, "candidates",
            "--section", code, "--gld-schema", schema) + " --run"
        say(f"section {code}: candidates")
        held = spawn(command)
        if held != 0:
            raise _failure(f"section {code} candidates", command, held)
        if not candidates.is_file():
            raise _no_progress(f"section {code} candidates", command)

    targets = _targets(candidates)
    if not targets:
        say(f"section {code}: the candidates file names no "
            "variables; nothing to code.")
        return

    # 2. every variable of the section, one rerun each.
    failed: list[str] = []
    for variable in targets:
        if variable in _current_cards(cards_dir):
            continue
        if headless and not consent_recorded:
            raise _billable_stop("variable coding")
        command = harmonize._command(
            harmonize.VARIABLE_MODULE, survey, variable,
            "--gld-schema", schema, "--candidates", candidates) \
            + " --run"
        say(f"section {code}: {variable}")
        held = spawn(command)
        if held != 0:
            say(f"section {code}: {variable} failed (exit {held}); "
                "one rerun.")
            held = spawn(command)
        if held != 0:
            say(f"section {code}: {variable} failed twice; the run "
                "moves on.")
            failed.append(variable)

    cards = _current_cards(cards_dir)
    section_cards = [cards[v] for v in targets if v in cards]
    if failed:
        say(f"section {code}: {len(section_cards)} of {len(targets)} "
            f"variables carded, {len(failed)} failed "
            f"({', '.join(failed)}).")
    if not section_cards:
        say(f"section {code}: no cards; the review has nothing "
            "to show.")
        return
    label = str(section_cards[0].get("section") or code)

    # 3. the Stata fidelity run, when a card lacks its stamp.
    unstamped = [c for c in section_cards
                 if "stata_agrees" not in (c.get("numbers") or {})]
    if unstamped:
        command = harmonize._command(
            harmonize.FIDELITY_MODULE, survey, "--section", label) \
            + " --yes"
        say(f"section {code}: Stata fidelity ({label})")
        held = spawn(command)
        if held != 0:
            raise _failure(f"section {code} Stata fidelity", command,
                           held)

    # 4. the benchmark sweep, so the cards are complete before the
    # review. A sweep problem prints one warning and never blocks.
    try:
        report = sweep(survey, schema, label, cards_dir) or {}
        attached = len(report.get("attached") or [])
        refreshed = len(report.get("refreshed") or [])
        if attached or refreshed:
            say(f"section {code}: benchmarks: {attached} attached, "
                f"{refreshed} refreshed")
    except _Halt:
        raise
    except Exception as exc:  # noqa: BLE001 - the run continues
        say(f"warning: the benchmark sweep failed: {exc}")

    # 5. the per-section review, interactive, with no consent flag.
    waiting = [c for c in section_cards
               if _card_state(c) in _WAITING_STATES]
    if not waiting:
        say(f"section {code}: every card is reviewed.")
        return
    if headless:
        # A headless run has no keyboard. The review keys are a
        # person's act, so the cards wait on the laptop.
        say(f"section {code}: {len(waiting)} cards pending review")
        return
    command = harmonize._command(harmonize.REVIEW_MODULE, survey,
                                 "--section", label)
    say(f"section {code}: review ({label})")
    held = spawn(command)
    if held != 0:
        raise _failure(f"section {code} review", command, held)


# ---------------------------------------------------------------------------
# the pilot
# ---------------------------------------------------------------------------


def run(survey_dir: Path | str, *, gld_schema: Path | str | None = None,
        ask: Callable | None = None, say: Callable | None = None,
        spawn: Callable | None = None,
        sweep: Callable | None = None,
        headless: bool = False,
        consent_recorded: bool = False) -> int:
    """Drive the chain of one survey to completion behind one yes.

    ``ask`` reads the one consent line, ``say`` prints one sentence,
    ``spawn`` runs one printed command and returns its exit code, and
    ``sweep`` runs the benchmark sweep. The tests inject all four.
    The return value is the exit code.

    ``headless`` means a requested run with no keyboard. The plan
    prints and no question is asked. With ``consent_recorded`` True
    the run proceeds as after a typed yes, but the per-section review
    is skipped: the cards wait, and the closing lines print the exact
    review command for the laptop. With ``consent_recorded`` False
    only the free steps run, and the run stops before the first
    billable step with a clean exit 0.
    """
    ask = ask or input
    say = say or print
    spawn = spawn or _default_spawn
    sweep = sweep or _default_sweep
    survey = Path(survey_dir)
    if not survey.is_dir():
        say(f"the survey folder {survey} does not exist. Check the "
            "path; nothing was run.")
        return 1
    survey = survey.resolve()
    schema = (Path(gld_schema).resolve() if gld_schema
              else ROOT / harmonize.GLD_SCHEMA)

    found = harmonize.discover(survey)
    steps = harmonize.chain_status(found, survey_argument=str(survey))
    if harmonize.next_step(steps) is None:
        say("the chain is complete; there is nothing to run.")
        return 0

    # The plan and the one typed yes: the run consent. A headless
    # run has no keyboard; the request file carries the consent.
    for line in plan_lines(steps, survey.name):
        say(line)
    if headless:
        say("headless run: the request file carries the consents; "
            "no question is asked.")
    else:
        try:
            answer = str(ask(CONSENT_PROMPT.format(name=survey.name))
                         or "")
        except EOFError:
            answer = ""
        if answer.strip().casefold() != "yes":
            say("not confirmed. Nothing was run. The chain status:")
            say(harmonize.render(found, steps))
            return 0

    try:
        found = _run_global(survey, say, spawn, headless=headless,
                            consent_recorded=consent_recorded, ask=ask)
        _run_sections(survey, schema, found, say, spawn, sweep,
                      headless=headless,
                      consent_recorded=consent_recorded)
    except _CleanStop as stop:
        for line in stop.lines:
            say(line)
        return 0
    except _Halt as halt:
        for line in halt.lines:
            say(line)
        return 1

    found = harmonize.discover(survey)
    steps = harmonize.chain_status(found, survey_argument=str(survey))
    held = harmonize.next_step(steps)
    if held is None:
        say("the chain is complete.")
    else:
        say(f"the run ended with the step {held['name']} still "
            "pending.")
        if held["command"]:
            say("  " + held["command"])
    if headless:
        waiting = [c for c in found["cards"]
                   if _card_state(c) in _WAITING_STATES]
        if waiting:
            say(f"{len(waiting)} cards wait for review. Review them "
                "on the laptop:")
            say("  " + harmonize._command(harmonize.REVIEW_MODULE,
                                          survey))
    return 0


def _run_global(survey: Path, say: Callable, spawn: Callable, *,
                headless: bool = False,
                consent_recorded: bool = False,
                ask: Callable | None = None) -> dict:
    """The survey-wide steps before the sections: prep-2 and the
    questionnaire encoding. Returns the last discovery."""
    last: tuple[str, str] | None = None
    while True:
        found = harmonize.discover(survey)
        steps = harmonize.chain_status(found,
                                       survey_argument=str(survey))
        step = harmonize.next_step(steps)
        if step is None or step["name"] not in GLOBAL_STEPS:
            _ensure_context(survey, found, say, spawn)
            _offer_benchmark_fetch(survey, found, say, spawn)
            return harmonize.discover(survey)
        if headless and not consent_recorded and step["billable"]:
            # The free context CLIs and the fetch still run, so the
            # result carries everything a free run can give.
            _ensure_context(survey, found, say, spawn)
            _offer_benchmark_fetch(survey, found, say, spawn)
            raise _billable_stop(step["name"])
        if step["command"] is None:
            raise _Halt([f"the step {step['name']} has no command: "
                         f"{step['detail']}. The pilot stops here."])
        if step["name"] == "encode questionnaires" and not headless:
            # The owner's rule (2026-09-25): with several questionnaires,
            # the person decides for each one. A no skips that document
            # for this run; the next run asks again.
            _encode_by_choice(survey, found, say, spawn, ask)
            _ensure_context(survey, found, say, spawn)
            _offer_benchmark_fetch(survey, found, say, spawn)
            return harmonize.discover(survey)
        command = step["command"]
        if step["name"] == "encode questionnaires":
            command += " --encode"
        key = (step["name"], command)
        if key == last:
            raise _no_progress(step["name"], command)
        last = key
        say(f"step: {step['name']}")
        held = spawn(command)
        if held != 0:
            raise _failure(step["name"], command, held)


def _encode_by_choice(survey: Path, found: dict, say: Callable,
                      spawn: Callable, ask: Callable | None) -> None:
    """Ask once per unencoded questionnaire, and encode the yes ones."""
    ask = ask or input
    pending = [row for row in found["encode"] if not row["encoded"]]
    module = Path(__file__).resolve().parent / "question_index.py"
    skipped: list[str] = []
    for position, row in enumerate(pending, 1):
        try:
            answer = str(ask(f'Encode questionnaire {position} of '
                             f'{len(pending)}, "{row["name"]}"? '
                             "yes or no: ") or "")
        except EOFError:
            answer = ""
        if answer.strip().casefold() not in ("yes", "y"):
            skipped.append(row["name"])
            say(f'skipped "{row["name"]}" for this run.')
            continue
        command = (f'"{sys.executable}" "{module}" "{survey}" '
                   f'--document "{row["path"]}" --encode')
        held = spawn(command)
        if held != 0:
            raise _failure("encode questionnaires", command, held)
    if skipped:
        say(f"{len(skipped)} questionnaire(s) skipped: "
            + ", ".join(skipped) + ". The next run asks again.")


def _ensure_context(survey: Path, found: dict, say: Callable,
                    spawn: Callable) -> None:
    """The two free context files the section steps need.

    survey_context.json and crosswalks.json come from free, instant
    CLIs, and the candidates preflight refuses without them. The GEO
    2024 run proved a person had to run both by hand; the pilot runs
    them itself. A failure halts, because candidates cannot follow.
    """
    work = Path(found["cards_dir"]).parent
    here = Path(__file__).resolve().parent
    for name, module in (("survey_context.json", "survey_context.py"),
                         ("crosswalks.json", "crosswalk_inventory.py")):
        if (work / name).is_file():
            continue
        command = (f'"{sys.executable}" "{here / module}" '
                   f'"{survey}"')
        say(f"step: {module} (free)")
        held = spawn(command)
        if held != 0:
            raise _failure(module, command, held)


def _offer_benchmark_fetch(survey: Path, found: dict, say: Callable,
                           spawn: Callable) -> None:
    """The optional free web fetch of the benchmark cache.

    It runs once, after the survey-wide steps, when the survey
    context exists and the cache does not. The step is optional, so
    a failure warns and the run continues; the sections then sweep
    with whatever cache exists.
    """
    if found.get("benchmarks_fetched"):
        return
    context = Path(found["cards_dir"]).parent / "survey_context.json"
    if not context.is_file():
        return
    module = Path(__file__).resolve().parent / "benchmarks.py"
    command = (f'"{sys.executable}" "{module}" "{survey}" --yes')
    say("step: fetch benchmarks (free web fetch)")
    held = spawn(command)
    if held != 0:
        say("warning: the benchmark fetch failed; the sections sweep "
            "with whatever cache exists.")


def _run_sections(survey: Path, schema: Path, found: dict,
                  say: Callable, spawn: Callable,
                  sweep: Callable, *, headless: bool = False,
                  consent_recorded: bool = False) -> None:
    cards_dir = Path(found["cards_dir"])
    work = cards_dir.parent
    codes = section_order(schema)
    if not codes:
        raise _Halt([f"the GLD schema folder {schema} has no section "
                     "folders with VAR pages. The pilot stops here."])
    for code in codes:
        _run_section(code, survey=survey, schema=schema, work=work,
                     cards_dir=cards_dir, say=say, spawn=spawn,
                     sweep=sweep, headless=headless,
                     consent_recorded=consent_recorded)
