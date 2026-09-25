"""Tests for the autopilot of pilot.py.

Fixture surveys sit in temp folders at each chain stage, and a
scripted runner stands in for every subprocess: it records the exact
command and advances the survey folder the way the real step would.
No command really runs. The whole module runs under a refusing
socket and a refusing model adapter, which proves the pilot makes no
model call and no network call itself. Every survey, file name and
value in here is invented for the tests.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import socket
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card_fixtures as fx  # noqa: E402
import harmonize  # noqa: E402
import question_index  # noqa: E402
import revisions  # noqa: E402
import section_state  # noqa: E402
import simulate  # noqa: E402
import theme  # noqa: E402
from test_harmonize import build_survey, plant_prep  # noqa: E402

pilot = simulate._import_by_path("harmonization_pilot",
                                 HERE.parent / "pilot.py")

REPO = HERE.parents[2]

_HELD_SOCKET = None
_HELD_ADAPTER = None
_HELD_BUILD_ADAPTER = None


class _NoNetwork:
    """A socket constructor that refuses every call."""

    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a pilot test opened a network socket")


class _RefusingAdapterModule(types.ModuleType):
    """A model_adapter whose every attribute raises."""

    def __getattr__(self, name):
        raise AssertionError(f"a pilot test touched model_adapter.{name}")


def _no_adapter(*_args, **_kwargs):
    raise AssertionError("a pilot test built a model adapter")


def setUpModule() -> None:
    global _HELD_SOCKET, _HELD_ADAPTER, _HELD_BUILD_ADAPTER
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork
    _HELD_ADAPTER = sys.modules.get("model_adapter")
    sys.modules["model_adapter"] = _RefusingAdapterModule("model_adapter")
    _HELD_BUILD_ADAPTER = question_index.build_adapter
    question_index.build_adapter = _no_adapter


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET
    if _HELD_ADAPTER is None:
        sys.modules.pop("model_adapter", None)
    else:
        sys.modules["model_adapter"] = _HELD_ADAPTER
    question_index.build_adapter = _HELD_BUILD_ADAPTER


# ---------------------------------------------------------------------------
# the fixtures: a schema folder and a scripted runner
# ---------------------------------------------------------------------------

# The invented survey: the codes, the card section names, and the
# variables each section's candidates file names. A test picks the
# sections it needs through its codes.
LABELS = {"SUR": "survey", "DEM": "demography", "EDU": "education",
          "LAB": "labor"}
VARS = {"SUR": ["weight"], "DEM": ["age", "marital"],
        "EDU": ["educy", "literacy", "school"], "LAB": ["lstatus"]}


def build_schema(root: Path, codes: tuple[str, ...] = ("DEM",)) -> Path:
    schema = root / "GLD Schema"
    for code in codes:
        folder = schema / code
        folder.mkdir(parents=True)
        for variable in VARS[code]:
            (folder / f"VAR-{variable}.md").write_text(
                f"# {variable}\n", encoding="utf-8")
    return schema


def plant_card(cards_dir: Path, card: dict) -> None:
    attempt = revisions.begin(cards_dir, card["variable"],
                              {"input_revision": "pilot-test"})
    revisions.succeed(cards_dir, attempt, card)


def plant_gate(survey: Path, state: str, *, current: bool = True) -> None:
    """A real critical gate, published through section_state.

    The receipts are invented when section_state holds no source list of
    weight or lstatus. "needs_confirmation" has one finding for weight,
    and "resolved" adds a confirmation and a waiver. ``current`` binds
    the gate to the source lists that section_state holds now, as the
    real check does after a search (fix4: the pilot checks again a gate
    whose source lists changed).

    CHANGED (2026-09-25, fix4 round 3): ``current`` was False by
    default. The planted lists now have a section_state record, so a
    gate with invented receipts would look out of date to the pilot, and
    the tests mean a gate that is clear for the lists they plant.
    """
    receipts = {"weight": {"section": "SUR", "attempt_id": "t1"},
                "lstatus": {"section": "LAB", "attempt_id": "t2"}}
    if current:
        import section_agent
        try:
            _, held = section_agent._critical_candidate_receipts(survey)
        except ValueError:
            held = {}
        receipts = held or receipts
    revision = section_state.fingerprint(receipts)
    findings: list[dict] = []
    decisions: list[dict] = []
    if state in ("needs_confirmation", "resolved"):
        findings = [{"variable": "weight",
                     "sentence": "the variable weight is not "
                                 "available in the data"}]
    if state == "resolved":
        decisions = [
            {"variable": "weight", "action": "confirm_missing",
             "actor": "the tester", "note": "", "at_utc": "now",
             "candidate_revision": revision},
            {"variable": "weight", "action": "waive",
             "actor": "the tester", "note": "an invented waiver",
             "at_utc": "now", "candidate_revision": revision}]
    section_state.save_critical_gate(survey, receipts, findings,
                                     decisions=decisions, state=state)


def gate_is_open(survey: Path) -> bool:
    gate = section_state.load_critical_gate(survey, required=False)
    return gate is not None and gate["state"] in ("clear", "resolved")


def fresh_card(variable: str, section: str) -> dict:
    """A minimal pending card the fake variable step writes."""
    return {"variable": variable, "section": section, "numbers": {},
            "review": {"state": "pending", "history": [],
                       "approved_by": None, "approved_at": None}}


class ScriptedRunner:
    """Records each command and advances the survey like the step.

    ``fail`` maps a substring to a list of exit codes; a matching
    command pops and returns the next code instead of advancing. A
    failed variable step also records a failed attempt with a model
    session reason, as the real step does (``_fail_attempt``).

    The real candidates step publishes the critical gate once weight
    and lstatus were both assessed. Most fixture schemas hold no
    weight, so ``gate_after_candidates`` stands in for that refresh:
    when set, each candidates step publishes a gate in that state.
    ``gate_after_critical`` is the state the gate step leaves, or
    None for a gate step that publishes nothing. With
    ``enforce_gate`` the variable step refuses with exit 1 while the
    gate is not open, as the real preflight does. The scripted review
    approves each card of its section, but it skips the cards in
    ``review_skips`` and leaves the cards in ``review_leaves`` pending,
    as a person who stopped the review would.
    """

    def __init__(self, survey: Path,
                 fail: dict[str, list[int]] | None = None, *,
                 gate_after_candidates: str | None = None,
                 gate_after_critical: str | None = "clear",
                 enforce_gate: bool = False,
                 review_skips: tuple[str, ...] = (),
                 review_leaves: tuple[str, ...] = ()) -> None:
        self.survey = survey
        self.commands: list[str] = []
        self.fail = {key: list(codes)
                     for key, codes in (fail or {}).items()}
        self.gate_after_candidates = gate_after_candidates
        self.gate_after_critical = gate_after_critical
        self.enforce_gate = enforce_gate
        self.review_skips = set(review_skips)
        self.review_leaves = set(review_leaves)

    @property
    def work(self) -> Path:
        return self.survey / "Work" / "harmonization"

    @property
    def cards_dir(self) -> Path:
        return self.work / "cards"

    # The reason that a scripted variable failure records. A real model
    # session that fails records its guard reason on a failed attempt.
    SESSION_REASON = "the agent stopped calling tools"

    def __call__(self, command: str) -> int:
        self.commands.append(command)
        for key, codes in self.fail.items():
            if key in command and codes:
                code = codes.pop(0)
                self._fail_attempt(command, code)
                return code
        tokens = shlex.split(command)
        if (self.enforce_gate
                and Path(tokens[1]).name == "variable_agent.py"
                and not gate_is_open(self.survey)):
            return 1
        self._advance(tokens)
        return 0

    def _fail_attempt(self, command: str, code: int) -> None:
        """A failed variable session, as the real step leaves it: a new
        attempt that failed with a model-session reason. The pilot
        tells a model failure (a rerun) from a step that stopped before
        its first model call (no rerun) by these records.

        CHANGED (2026-09-25, the whole-run checker): before, a scripted
        failure left no record. The real step always begins an attempt
        before its first model call, so a failure with no attempt now
        means a refusal before a model call."""
        tokens = shlex.split(command)
        if (code == 0 or code in pilot.INTERRUPT_CODES
                or Path(tokens[1]).name != "variable_agent.py"):
            return
        variable = tokens[3]
        attempt = revisions.begin(self.cards_dir, variable)
        revisions.fail(self.cards_dir, attempt, {
            "variable": variable, "section": "setup",
            "review": {"state": "failed", "history": [],
                       "approved_by": None, "approved_at": None},
            "reason": self.SESSION_REASON})

    def _plant(self, name: str, payload: dict) -> None:
        self.work.mkdir(parents=True, exist_ok=True)
        (self.work / name).write_text(json.dumps(payload),
                                      encoding="utf-8")

    def _value(self, tokens: list[str], flag: str) -> str:
        return tokens[tokens.index(flag) + 1]

    def _advance(self, tokens: list[str]) -> None:
        module = Path(tokens[1]).name
        if module == "run_harmonization_prep.py":
            plant_prep(self.survey)
        elif module == "question_index.py":
            document = Path(self._value(tokens, "--document"))
            folder = self.work / "question_index"
            folder.mkdir(parents=True, exist_ok=True)
            slug = question_index.slugify(document.name)
            (folder / f"{slug}.json").write_text(json.dumps(
                {"document": str(document), "entries": [],
                 "language": "en"}), encoding="utf-8")
            (folder / "manifest.json").write_text("{}",
                                                  encoding="utf-8")
        elif module == "survey_context.py":
            self._plant("survey_context.json",
                        {"survey": self.survey.name, "country": "GEO",
                         "year": "2024", "datasets": {"D1": "a.dta"}})
        elif module == "crosswalk_inventory.py":
            self._plant("crosswalks.json", {"crosswalks": []})
        elif module == "benchmarks.py":
            self._plant("benchmarks.json",
                        {"survey": self.survey.name, "band": 1.5,
                         "sources": {}})
        elif module == "section_agent.py" and tokens[3] == "critical":
            # CHANGED (2026-09-25, fix4): the scripted check now binds its
            # gate to the source lists that section_state holds, as the
            # real check does (refresh_critical_gate). The pilot now checks
            # again a gate whose source lists changed, so a gate with only
            # invented receipts would stay out of date.
            if self.gate_after_critical is not None:
                plant_gate(self.survey, self.gate_after_critical,
                           current=True)
        elif module == "section_agent.py":
            code = self._value(tokens, "--section")
            # CHANGED (2026-09-25, fix4 round 3): the scripted search wrote
            # the file with no section_state record. It now saves through
            # section_state, as the real search does, because the pilot
            # searches again for a list with no record.
            save_list(self.survey, code,
                      {"section": code,
                       "entries": {v: {} for v in VARS[code]}})
            if self.gate_after_candidates is not None:
                plant_gate(self.survey, self.gate_after_candidates)
        elif module == "variable_agent.py":
            variable = tokens[3]
            code = Path(self._value(tokens, "--candidates")) \
                .stem.removeprefix("candidates-").upper()
            plant_card(self.cards_dir,
                       fresh_card(variable, LABELS[code]))
        elif module == "fidelity.py":
            label = self._value(tokens, "--section")
            for card in revisions.load_current(self.cards_dir):
                if str(card.get("section")) == label:
                    card.setdefault("numbers", {})["stata_agrees"] = True
                    plant_card(self.cards_dir, card)
        elif module == "review.py":
            label = self._value(tokens, "--section")
            for card in revisions.load_current(self.cards_dir):
                name = str(card.get("variable"))
                if (str(card.get("section")) != label
                        or name in self.review_leaves):
                    continue
                if name in self.review_skips:
                    card["review"] = {"state": "skipped",
                                      "approved_by": None,
                                      "approved_at": None}
                else:
                    card["review"] = {"state": "approved",
                                      "approved_by": "the tester",
                                      "approved_at": "now"}
                plant_card(self.cards_dir, card)


class Keyboard:
    def __init__(self, answers: list[str]) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


# CHANGED (2026-09-25): the section stop takes a key now, [Enter] go
# on and [q] stop (the owner's ruling 2), and the last section stops
# too. A person who runs the whole survey types yes at the typed
# prompts and presses Enter at each stop, so the default keyboard of
# a pilot run answers by the kind of prompt.
def is_stop_prompt(prompt: str) -> bool:
    """The plain stop prompt names the keys; the styled one is ▶."""
    bare = prompt.replace("\x1b[1m", "").replace("\x1b[0m", "")
    return bare.startswith("Press Enter") or bare.strip() in ("▶", "►")


class AutoKeys(Keyboard):
    """Types yes at a typed prompt and presses Enter at a section
    stop. ``stops`` are the keys for the stops, in order; after them
    each stop gets Enter."""

    def __init__(self, stops: list[str] | None = None) -> None:
        super().__init__([])
        self.stops = list(stops or [])

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if len(self.prompts) > 100:
            # A loop that asks again and again ends the input, so a
            # broken key never hangs the suite.
            raise EOFError
        if is_stop_prompt(prompt):
            return self.stops.pop(0) if self.stops else ""
        return "yes"


def theme_plain_stop(title: str) -> str:
    """The plain rule of a stop block, as theme.stop_rule draws it."""
    head = f"-- FAIL stopped: {title} "
    return head + "-" * max(4, 68 - len(head))


class WithPilot(unittest.TestCase):
    stage = "empty"
    codes: tuple[str, ...] = ("DEM",)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.survey = build_survey(root, self.stage)
        self.schema = build_schema(root, self.codes)
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        os.environ.pop("GLD_PLAIN", None)
        # The machine of the tests passes the checks before the plan
        # (the mock, screen 1): a team name for the model connection
        # and a Stata program that exists. The settings file of the
        # person who runs the tests stays out of it. The team name is
        # invented, and the Stata program is this Python, which the
        # scripted runner never starts as Stata.
        os.environ["GLD_READINESS_CONFIG"] = str(root / "no-config.json")
        os.environ["WB_TEAM_NAME"] = "the-test-team"
        os.environ["STATA_EXE"] = sys.executable

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    # The run consent, then one answer per questionnaire (the owner's
    # per-questionnaire rule, 2026-09-25), then Enter at each section
    # stop. ``answers`` None means that default person (AutoKeys).
    def pilot(self, *, answers=None, runner=None,
              sweep=None
              ) -> tuple[int, list[str], ScriptedRunner]:
        runner = runner if runner is not None \
            else ScriptedRunner(self.survey)
        lines: list[str] = []
        keys = AutoKeys() if answers is None else Keyboard(list(answers))
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=keys,
                         say=lines.append, spawn=runner,
                         sweep=sweep or (lambda *a, **k: {}))
        return code, lines, runner

    def modules(self, runner: ScriptedRunner) -> list[str]:
        return [Path(shlex.split(c)[1]).name for c in runner.commands]


# ---------------------------------------------------------------------------
# the chain stages: where the pilot starts
# ---------------------------------------------------------------------------


class TestEmptySurvey(WithPilot):
    stage = "empty"

    def test_the_whole_chain_runs_in_order_from_prep2(self):
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0)
        self.assertEqual(self.modules(runner), [
            "run_harmonization_prep.py",
            "question_index.py", "question_index.py",
            "survey_context.py", "crosswalk_inventory.py",
            "benchmarks.py",
            "section_agent.py", "section_agent.py",
            "variable_agent.py", "variable_agent.py",
            "fidelity.py",
            "review.py"])
        self.assertIn("critical", shlex.split(runner.commands[7]))
        # CHANGED (2026-09-25): the end box of the mock (screen 12)
        # says "The survey is complete." in place of "the chain is
        # complete.".
        self.assertIn("ok    The survey is complete.", lines)

    def test_the_variables_come_from_the_candidates_file(self):
        _, _, runner = self.pilot()
        held = [shlex.split(c)[3] for c in runner.commands
                if "variable_agent.py" in c]
        self.assertEqual(held, ["age", "marital"])

    def test_each_encoder_call_names_its_own_document(self):
        _, _, runner = self.pilot()
        held = [Path(shlex.split(c)[shlex.split(c).index("--document")
                                    + 1]).name
                for c in runner.commands if "question_index.py" in c]
        self.assertEqual(held, ["GEO_2024_Q_HH.pdf",
                                "GEO_2024_Q_IND.pdf"])


class TestEncodedSurvey(WithPilot):
    stage = "encoded"

    def test_the_first_command_is_the_section_candidates(self):
        _, _, runner = self.pilot()
        self.assertIn("section_agent.py", runner.commands[0])
        self.assertIn("candidates", runner.commands[0])
        self.assertIn("--section DEM", runner.commands[0])


class TestMidSection(WithPilot):
    stage = "candidates"

    def setUp(self):
        super().setUp()
        card = fx.age_card()
        plant_card(self.survey / "Work" / "harmonization" / "cards",
                   card)
        # A card exists only after the gate let variable coding
        # start, so the gate of the earlier run is on disk.
        plant_gate(self.survey, "clear")

    def test_the_run_resumes_at_the_right_variable(self):
        code, _, runner = self.pilot()
        self.assertEqual(code, 0)
        first = shlex.split(runner.commands[0])
        self.assertIn("variable_agent.py", first[1])
        self.assertEqual(first[3], "marital")
        self.assertNotIn("section_agent.py",
                         " ".join(runner.commands))
        held = [c for c in runner.commands if "variable_agent.py" in c]
        self.assertEqual(len(held), 1)


class TestAllCarded(WithPilot):
    stage = "cards"

    def setUp(self):
        super().setUp()
        # Cards exist only after the gate let variable coding start.
        plant_gate(self.survey, "clear")

    def test_the_run_goes_straight_to_the_section_review(self):
        code, _, runner = self.pilot()
        self.assertEqual(code, 0)
        self.assertEqual(len(runner.commands), 1)
        tokens = shlex.split(runner.commands[0])
        self.assertIn("review.py", tokens[1])
        self.assertIn("--section", tokens)
        self.assertIn("demography", tokens)


class TestCompleteChain(WithPilot):
    stage = "cards"

    def test_a_complete_chain_asks_nothing_and_runs_nothing(self):
        for card in revisions.load_current(
                self.survey / "Work" / "harmonization" / "cards"):
            card["review"] = {"state": "approved",
                              "approved_by": "x", "approved_at": "y"}
            plant_card(self.survey / "Work" / "harmonization"
                       / "cards", card)
        keys = Keyboard(["yes"])
        runner = ScriptedRunner(self.survey)
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=keys, say=lines.append, spawn=runner)
        self.assertEqual(code, 0)
        self.assertEqual(runner.commands, [])
        self.assertEqual(keys.prompts, [])
        # CHANGED (2026-09-25): the finished form of the mock (screen
        # 1) replaces "the chain is complete; there is nothing to
        # run.".
        self.assertIn("ok    The survey is complete.", lines)
        self.assertIn("The run has nothing to do. To see the status, run: "
                      + f'harmonization "{self.survey}" --status', lines)


# ---------------------------------------------------------------------------
# the one consent
# ---------------------------------------------------------------------------


class TestConsent(WithPilot):
    stage = "empty"

    def test_a_declined_yes_runs_nothing_and_exits_zero(self):
        code, lines, runner = self.pilot(answers=["n"])
        self.assertEqual(code, 0)
        self.assertEqual(runner.commands, [])
        # CHANGED (2026-09-25): the decline screen of the mock (screen
        # 13) prints one line that names the status command. It no
        # longer prints the whole chain status.
        self.assertEqual(lines[-1], "Nothing ran. To see the status, run: "
                                    f'harmonization "{self.survey}" '
                                    "--status")

    def test_eof_at_the_consent_declines(self):
        code, _, runner = self.pilot(answers=[])
        self.assertEqual(code, 0)
        self.assertEqual(runner.commands, [])

    # CHANGED (2026-09-25): the plan of the mock (screen 2) names the
    # four parts with the word billable, and the token sentence is
    # "The token numbers are estimates." (the old TOKEN_SCALE_SENTENCE
    # is gone). The source search is its own part (the owner's order).
    def test_the_plan_marks_the_billable_steps(self):
        _, lines, _ = self.pilot(answers=["n"])
        self.assertIn("1  prepare the data            free, with billable "
                      "steps that ask their own yes", lines)
        self.assertIn("2  encode 2 questionnaires     billable", lines)
        self.assertIn("3  find the sources            billable, 1 section, "
                      "one model session each", lines)
        # CHANGED (2026-09-25, fix4): row 4 ended with ", a second after
        # a failure". That row was 108 columns on the real survey and
        # wrapped (finding 5b), so the words moved to a dim line under
        # the row. The fact is still on the screen.
        self.assertIn("4  code 1 section              billable, 2 "
                      "variables, one model session each", lines)
        row = lines.index("4  code 1 section              billable, 2 "
                          "variables, one model session each")
        self.assertIn("       A variable that fails gets a second session.",
                      lines[row + 1:row + 4])
        self.assertIn(pilot.TOKEN_SENTENCE, lines)

    def test_the_plan_names_the_order_of_the_section_work(self):
        _, lines, _ = self.pilot(answers=["n"])
        search = next(i for i, line in enumerate(lines)
                      if line.startswith("3  find the sources"))
        code = next(i for i, line in enumerate(lines)
                    if line.startswith("4  code 1 section"))
        self.assertLess(search, code)

    def test_the_plan_counts_the_tasks_of_the_run(self):
        _, lines, _ = self.pilot(answers=["n"])
        tasks = pilot.progress.Tasks(self.survey, self.schema)
        self.assertIn(f"The run has {tasks.total()} tasks. The percentage "
                      "counts the finished tasks.", lines)
        self.assertIn("1 data preparation, 2 questionnaire calls, 1 "
                      "benchmark fetch, 1 source search", lines)
        self.assertIn("2 variables, 1 Stata check", lines)

    def test_the_disclosures_print_once_in_the_plan(self):
        _, lines, _ = self.pilot()
        text = "\n".join(lines)
        self.assertEqual(text.count("-- what leaves this machine"), 1)
        self.assertEqual(text.count("to the model on the World Bank "
                                    "gateway"), 1)
        self.assertEqual(text.count(pilot.TOKEN_SENTENCE), 1)

    def test_one_yes_appends_each_consent_flag(self):
        _, _, runner = self.pilot()
        by_module = {}
        for command in runner.commands:
            by_module.setdefault(
                Path(shlex.split(command)[1]).name, []).append(command)
        for command in by_module["question_index.py"]:
            self.assertIn(" --encode", command)
        for command in by_module["section_agent.py"]:
            if "critical" in shlex.split(command):
                continue
            self.assertIn(" --run", command)
        for command in by_module["variable_agent.py"]:
            self.assertIn(" --run", command)
        for command in by_module["fidelity.py"]:
            self.assertIn(" --yes", command)

    def test_the_interactive_commands_get_no_consent_flag(self):
        _, _, runner = self.pilot()
        for command in runner.commands:
            name = Path(shlex.split(command)[1]).name
            if name in ("run_harmonization_prep.py", "review.py"):
                for flag in (" --run", " --yes", " --encode"):
                    self.assertNotIn(flag, command)

    def test_the_consent_prompt_names_the_survey_and_the_gateway(self):
        keys = Keyboard(["n"])
        lines: list[str] = []
        pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                  say=lines.append, spawn=ScriptedRunner(self.survey))
        self.assertEqual(len(keys.prompts), 1)
        # CHANGED (2026-09-25): the prompt of the mock (screen 2) is
        # "Type yes to start <survey>:". The plan above it names the
        # World Bank gateway, so the prompt no longer repeats it.
        self.assertEqual(keys.prompts[0], "Type yes to start GEO_2024_LFS: ")
        self.assertIn("to the model on the World Bank gateway. The model "
                      "gets no data row, except", lines)


# ---------------------------------------------------------------------------
# the failure rule
# ---------------------------------------------------------------------------


class TestFailureRule(WithPilot):
    stage = "encoded"

    # CHANGED (2026-09-25): a failed step prints the stop block of the
    # mock (screen 14.1): the cyan rule with the red stop mark, the
    # reason, the front-door command that goes on, the dim line that
    # says where the next run starts, and the by-hand command in the
    # form that runs from any folder (an absolute module path).
    def test_a_failed_step_stops_with_the_command_printed(self):
        runner = ScriptedRunner(self.survey,
                                fail={"candidates": [2]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertEqual(len(runner.commands), 1)
        self.assertIn(theme_plain_stop("section 1 of 1, demography, "
                                       "source search"), lines)
        # CHANGED (2026-09-25, the whole-run checker): the exit code is
        # a developer detail. With no recorded reason (no request-log
        # record here), the block says that the search stopped with an
        # error, and the exit code follows in dim.
        self.assertIn("The source search of demography stopped with an "
                      "error.", lines)
        self.assertIn("exit code 2", lines)
        self.assertNotIn("(exit", "\n".join(lines))
        self.assertIn("By hand: "
                      + pilot.progress.by_hand(runner.commands[0]), lines)
        self.assertIn("The next run starts at this search.", lines)
        self.assertIn(f'To try again, run:  harmonization "{self.survey}"',
                      lines)

    def test_a_variable_failure_gets_one_rerun(self):
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        held = [c for c in runner.commands
                if "variable_agent.py" in c and " marital " in c]
        self.assertEqual(len(held), 2)
        # CHANGED (2026-09-25, the whole-run checker): the pilot prints
        # no permanent line for the rerun. Before, it printed "The run
        # tries marital once more.". Live line 2 of the child shows
        # "try 2" (the mock, 9.1), so the pilot's lines hold neither a
        # rerun line nor a failure line.
        text = "\n".join(lines)
        self.assertNotIn("once more", text)
        self.assertNotIn("has no card after 2 tries", text)

    def test_a_second_failure_moves_on_and_the_summary_counts_it(self):
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        # CHANGED (2026-09-25): the section stop of the mock (screen 9)
        # counts the failure and names the variable with no card.
        # CHANGED (2026-09-25, the whole-run checker): the pilot prints
        # no line of its own for the failure. Before, it printed
        # "marital has no card after 2 tries. The run goes on.", which
        # repeated the child's ✗ line. The mock (9.1 and 16) shows the
        # ✗ line and the reason only, and the child prints both.
        self.assertNotIn("The run goes on.", "\n".join(lines))
        self.assertNotIn("once more", "\n".join(lines))
        self.assertIn("FAIL  1 of 2 coded, 1 approved, 0 skipped, 1 failed, "
                      "0 flags", lines)
        self.assertIn("no card: marital", lines)
        self.assertIn("review.py", " ".join(runner.commands))

    def test_a_missing_survey_folder_answers_a_polite_sentence(self):
        lines: list[str] = []
        code = pilot.run(self.survey / "no-such-folder",
                         gld_schema=self.schema,
                         ask=Keyboard(["yes"]), say=lines.append,
                         spawn=ScriptedRunner(self.survey))
        self.assertEqual(code, 1)
        self.assertIn("does not exist", "\n".join(lines))


# ---------------------------------------------------------------------------
# the section rhythm
# ---------------------------------------------------------------------------


class TestSectionRhythm(WithPilot):
    stage = "encoded"
    codes = ("DEM", "LAB")

    def test_two_sections_run_one_after_the_other(self):
        swept: list[str] = []
        runner = ScriptedRunner(self.survey)

        def sweep(survey, schema, label, cards_dir):
            swept.append(label)
            runner.commands.append(f"SWEEP {label}")
            return {}

        code, _, _ = self.pilot(runner=runner, sweep=sweep)
        self.assertEqual(code, 0)
        expected = [
            ("section_agent.py", "--section DEM"),
            ("section_agent.py", "--section LAB"),
            ("section_agent.py", " critical "),
            ("variable_agent.py", " age "),
            ("variable_agent.py", " marital "),
            ("fidelity.py", "--section demography"),
            ("SWEEP demography", ""),
            ("review.py", "--section demography"),
            ("variable_agent.py", " lstatus "),
            ("fidelity.py", "--section labor"),
            ("SWEEP labor", ""),
            ("review.py", "--section labor"),
        ]
        self.assertEqual(len(runner.commands), len(expected))
        for command, (name, mark) in zip(runner.commands, expected):
            self.assertIn(name, command)
            if mark:
                self.assertIn(mark, command)
        self.assertEqual(swept, ["demography", "labor"])

    def test_the_sweep_runs_before_each_section_review(self):
        runner = ScriptedRunner(self.survey)

        def sweep(survey, schema, label, cards_dir):
            runner.commands.append(f"SWEEP {label}")
            return {}

        self.pilot(runner=runner, sweep=sweep)
        for label in ("demography", "labor"):
            sweep_at = runner.commands.index(f"SWEEP {label}")
            review_at = [i for i, c in enumerate(runner.commands)
                         if "review.py" in c
                         and f"--section {label}" in c][0]
            self.assertLess(sweep_at, review_at)

    def test_a_sweep_error_warns_and_never_blocks(self):
        def sweep(*_args, **_kwargs):
            raise ValueError("the cache is unreadable")

        code, lines, runner = self.pilot(sweep=sweep)
        self.assertEqual(code, 0)
        # CHANGED (2026-09-25): the warning of the mock (screen 14.6)
        # replaces "warning: the benchmark sweep failed: <error>".
        self.assertIn("flag  benchmarks: the comparison failed. The "
                      "demography cards keep the benchmark rows that they "
                      "had.", lines)
        self.assertIn("  The error: the cache is unreadable", lines)
        self.assertIn("review.py", " ".join(runner.commands))


class TestSectionOrder(unittest.TestCase):
    def test_the_codes_follow_the_review_loops_section_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            schema = Path(tmp) / "GLD Schema"
            for code in ("MIG", "LAB", "DEM", "SUR"):
                folder = schema / code
                folder.mkdir(parents=True)
                (folder / "VAR-x.md").write_text("# x",
                                                 encoding="utf-8")
            self.assertEqual(pilot.section_order(schema),
                             ["SUR", "DEM", "LAB", "MIG"])

    def test_a_folder_without_var_pages_is_left_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            schema = Path(tmp) / "GLD Schema"
            (schema / "DEM").mkdir(parents=True)
            (schema / "DEM" / "VAR-age.md").write_text("# age",
                                                       encoding="utf-8")
            (schema / "notes").mkdir()
            self.assertEqual(pilot.section_order(schema), ["DEM"])


# ---------------------------------------------------------------------------
# the harmonize.py front door
# ---------------------------------------------------------------------------


class TestHarmonizeFrontDoor(WithPilot):
    stage = "empty"

    def test_a_bare_invocation_calls_the_pilot(self):
        module = harmonize._pilot_module()
        with mock.patch.object(module, "run", return_value=0) as ran:
            with self.assertRaises(SystemExit) as held:
                harmonize.main([str(self.survey)])
        self.assertEqual(held.exception.code, 0)
        ran.assert_called_once()
        self.assertEqual(ran.call_args.args[0], self.survey)
        self.assertEqual(ran.call_args.kwargs["gld_schema"],
                         harmonize.ROOT / harmonize.GLD_SCHEMA)

    def test_the_gld_schema_flag_reaches_the_pilot(self):
        module = harmonize._pilot_module()
        with mock.patch.object(module, "run", return_value=0) as ran:
            with self.assertRaises(SystemExit):
                harmonize.main([str(self.survey), "--gld-schema",
                                str(self.schema)])
        self.assertEqual(ran.call_args.kwargs["gld_schema"],
                         self.schema)

    def test_status_prints_the_read_only_screen_and_no_pilot(self):
        module = harmonize._pilot_module()
        stream = io.StringIO()
        with mock.patch.object(module, "run") as ran:
            with contextlib.redirect_stdout(stream):
                with self.assertRaises(SystemExit) as held:
                    harmonize.main([str(self.survey), "--status",
                                    "--plain"])
        self.assertEqual(held.exception.code, 0)
        ran.assert_not_called()
        text = stream.getvalue()
        # CHANGED (2026-09-25, the checker's finding 3): the status is
        # screen 17 of the mock. The old words "discovery", "chain
        # status" and "prep-2 classification    pending" are gone. The
        # screen names the survey folder block, the run and the three
        # steps.
        self.assertIn(theme.plain_rule("what the survey folder holds"),
                      text)
        self.assertIn(theme.plain_rule("the run"), text)
        self.assertIn("  1  prepare the data            to do", text)


class TestLauncher(unittest.TestCase):
    def test_the_launcher_exists_and_names_the_entry_command(self):
        launcher = REPO / "bin" / "harmonization"
        self.assertTrue(launcher.is_file())
        self.assertTrue(os.access(launcher, os.X_OK))
        text = launcher.read_text(encoding="utf-8")
        self.assertIn("Codes/harmonization/harmonize.py", text)


class TestContextAndFetch(WithPilot):
    """The free context files and the optional fetch, by the pilot."""

    stage = "encoded"

    def _remove(self, *names: str) -> None:
        for name in names:
            path = (self.survey / "Work" / "harmonization" / name)
            if path.is_file():
                path.unlink()

    def test_missing_context_runs_the_free_steps_first(self):
        self._remove("survey_context.json", "crosswalks.json",
                     "benchmarks.json")
        code, _, runner = self.pilot()
        self.assertEqual(code, 0)
        self.assertEqual(self.modules(runner)[:3],
                         ["survey_context.py", "crosswalk_inventory.py",
                          "benchmarks.py"])

    def test_a_present_cache_skips_the_fetch(self):
        code, _, runner = self.pilot()
        self.assertEqual(code, 0)
        self.assertNotIn("benchmarks.py", self.modules(runner))

    def test_a_failed_fetch_warns_and_the_run_continues(self):
        self._remove("benchmarks.json")
        runner = ScriptedRunner(self.survey,
                                fail={"benchmarks.py": [1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        # CHANGED (2026-09-25): the warning of the mock (screen 14.6).
        self.assertIn("flag  benchmark rates: the fetch stopped with an "
                      "error. No rates are saved, so the cards show a "
                      "dash.", lines)
        self.assertIn("section_agent.py",
                      " ".join(runner.commands))

    def test_a_failed_context_step_halts(self):
        self._remove("survey_context.json")
        runner = ScriptedRunner(self.survey,
                                fail={"survey_context.py": [3]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        # CHANGED (2026-09-25): the stop block names the file that the
        # step could not write. CHANGED again (the whole-run checker):
        # the exit code leaves the sentence. The scripted step prints
        # nothing, so no reason is recorded, and the code is dim.
        self.assertIn("The run could not write the survey context.", lines)
        self.assertIn("exit code 3", lines)
        self.assertIn(theme_plain_stop("part 3 of 4, find the sources"),
                      lines)

    def test_a_new_context_prints_one_result_line(self):
        self._remove("survey_context.json", "crosswalks.json")
        code, lines, _ = self.pilot()
        self.assertEqual(code, 0)
        self.assertIn("ok    survey context ready: 1 dataset, 0 crosswalk "
                      "files", lines)



class TestWindowsLauncher(unittest.TestCase):
    """The Windows twin of the launcher exists and names harmonize.py."""

    def test_the_bat_exists_and_names_the_front_door(self):
        bat = REPO / "bin" / "harmonization.bat"
        self.assertTrue(bat.is_file())
        text = bat.read_bytes().decode("ascii")
        self.assertIn("harmonize.py", text)
        self.assertIn("%*", text)
        self.assertIn("\r\n", text)
        self.assertIn("%ERRORLEVEL%", text)


class TestHeadless(WithPilot):
    """The requested run: no keyboard, the request carries the
    consents (2026-09-25)."""

    stage = "encoded"

    def no_keyboard(self, prompt):
        raise AssertionError("a headless run asked a question: "
                             + prompt)

    def headless(self, *, consent: bool, stage_runner=None):
        runner = stage_runner or ScriptedRunner(
            self.survey, gate_after_candidates="clear")
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=self.no_keyboard, say=lines.append,
                         spawn=runner,
                         sweep=lambda *a, **k: {},
                         headless=True, consent_recorded=consent)
        return code, lines, runner

    def test_with_consent_no_question_and_no_review_spawn(self):
        code, lines, runner = self.headless(consent=True)
        self.assertEqual(code, 0)
        self.assertNotIn("review.py", self.modules(runner))

    # CHANGED (2026-09-25): the headless lines of the mock (screen 16).
    # The closing lines name the status command, which opens the
    # review with Enter, in place of the review.py command.
    def test_with_consent_the_pending_counts_and_the_instruction(self):
        code, lines, _ = self.headless(consent=True)
        self.assertEqual(code, 0)
        self.assertIn("demography: 2 cards wait for your review on the "
                      "laptop.", lines)
        self.assertIn("2 cards wait for your review.", lines)
        self.assertIn(f'Open them on the laptop: run harmonization '
                      f'"{self.survey}" --status, then press Enter.', lines)

    def test_without_consent_stops_at_the_first_billable_step(self):
        code, lines, runner = self.headless(consent=False)
        self.assertEqual(code, 0, "a clean stop, not a crash")
        self.assertIn("The run stopped before part 3. Part 3 is the first "
                      "billable step.", lines)
        self.assertIn("or send the request again with --allow-billable "
                      "harmonization.", lines)
        billable = {"section_agent.py", "variable_agent.py",
                    "question_index.py"}
        self.assertFalse(billable & set(self.modules(runner)))


class TestHeadlessEmptySurvey(WithPilot):
    stage = "empty"

    def test_without_consent_the_free_steps_run_then_the_stop(self):
        runner = ScriptedRunner(self.survey)
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=lambda p: self.fail("asked: " + p),
                         say=lines.append, spawn=runner,
                         sweep=lambda *a, **k: {},
                         headless=True, consent_recorded=False)
        self.assertEqual(code, 0)
        self.assertEqual(self.modules(runner), [
            "run_harmonization_prep.py",
            "survey_context.py", "crosswalk_inventory.py",
            "benchmarks.py"])
        # CHANGED (2026-09-25): the headless stop of the mock (screen
        # 16) names the part that the run stopped before.
        self.assertIn("The run stopped before part 2. Part 2 is the first "
                      "billable step.", lines)
        self.assertIn(theme.plain_rule("stopped: before part 2 of 4, the "
                                       "questionnaires"), lines)


class TestHeadlessFrontDoor(WithPilot):
    stage = "encoded"

    def test_the_headless_flags_reach_the_pilot(self):
        seen = {}

        def fake_run(survey_dir, **kwargs):
            seen.update(kwargs)
            seen["survey"] = survey_dir
            return 0

        module = types.SimpleNamespace(run=fake_run)
        with mock.patch.object(harmonize, "_pilot_module",
                               lambda: module), \
                self.assertRaises(SystemExit) as held:
            harmonize.main([str(self.survey), "--headless",
                            "--consent-recorded"])
        self.assertEqual(held.exception.code, 0)
        self.assertTrue(seen["headless"])
        self.assertTrue(seen["consent_recorded"])

    def test_the_plain_flag_reaches_the_pilot(self):
        seen = {}

        def fake_run(survey_dir, **kwargs):
            seen.update(kwargs)
            return 0

        module = types.SimpleNamespace(run=fake_run)
        with mock.patch.object(harmonize, "_pilot_module",
                               lambda: module), \
                self.assertRaises(SystemExit):
            harmonize.main([str(self.survey), "--plain"])
        self.assertTrue(seen["plain"])

    def test_without_the_flags_the_pilot_stays_interactive(self):
        seen = {}

        def fake_run(survey_dir, **kwargs):
            seen.update(kwargs)
            return 0

        module = types.SimpleNamespace(run=fake_run)
        with mock.patch.object(harmonize, "_pilot_module",
                               lambda: module), \
                self.assertRaises(SystemExit):
            harmonize.main([str(self.survey)])
        self.assertFalse(seen["headless"])
        self.assertFalse(seen["consent_recorded"])

class TestPerQuestionnaireChoice(WithPilot):
    """With several questionnaires, the person decides for each one."""

    stage = "prepped"

    def test_each_questionnaire_is_asked_by_name(self):
        keyboard_answers = ["yes", "yes", "yes"]
        code, _, runner = self.pilot(answers=keyboard_answers)
        self.assertEqual(code, 0)
        encoders = [c for c in runner.commands if "question_index.py" in c]
        self.assertEqual(len(encoders), 2)

    def test_a_no_skips_that_questionnaire_and_names_it(self):
        code, lines, runner = self.pilot(answers=["yes", "no", "yes"])
        self.assertEqual(code, 0)
        encoders = [c for c in runner.commands if "question_index.py" in c]
        self.assertEqual(len(encoders), 1)
        text = "\n".join(lines)
        self.assertIn("skipped", text)
        self.assertIn("The next run asks again.", text)

    def test_headless_encodes_every_questionnaire_without_asking(self):
        runner = ScriptedRunner(self.survey,
                                gate_after_candidates="clear")
        asked: list[str] = []

        def ask(prompt):
            asked.append(prompt)
            return "yes"
        code = pilot.run(self.survey, gld_schema=self.schema, ask=ask,
                         say=lambda *_: None, spawn=runner,
                         sweep=lambda *a, **k: {}, headless=True,
                         consent_recorded=True)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])
        encoders = [c for c in runner.commands if "question_index.py" in c]
        self.assertEqual(len(encoders), 2)


# ---------------------------------------------------------------------------
# the order of the section work (the owner's run, 2026-09-25)
# ---------------------------------------------------------------------------


def variables_of(runner: ScriptedRunner) -> list[str]:
    return [shlex.split(c)[3] for c in runner.commands
            if "variable_agent.py" in c]


def gate_commands(runner: ScriptedRunner) -> list[str]:
    return [c for c in runner.commands
            if "section_agent.py" in c and "critical" in shlex.split(c)]


class TestTheOrder(WithPilot):
    """Variable coding refuses until weight and lstatus were both
    assessed. So the candidates of every section and the critical gate
    come before the first variable."""

    stage = "encoded"
    codes = ("DEM", "LAB")

    def logged(self, runner: ScriptedRunner, answers=("yes", "", "")):
        """One run whose questions and sweeps land in the command log,
        so the log shows the whole order."""
        keys = Keyboard(list(answers))

        def ask(prompt):
            runner.commands.append("ASK " + prompt)
            return keys(prompt)

        def sweep(survey, schema, label, cards_dir):
            runner.commands.append(f"SWEEP {label}")
            return {}

        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema, ask=ask,
                         say=lines.append, spawn=runner, sweep=sweep)
        return code, lines

    def test_candidates_then_the_gate_then_each_section(self):
        runner = ScriptedRunner(self.survey)
        code, lines = self.logged(runner)
        self.assertEqual(code, 0, lines)
        # CHANGED (2026-09-25): the consent prompt and the section stop
        # take the mock's words, and the last section stops too
        # ("[Enter] show the summary"). The order of the steps is the
        # same.
        expected = [
            ("ASK Type yes to start GEO_2024_LFS: ", ""),
            ("section_agent.py", "--section DEM"),
            ("section_agent.py", "--section LAB"),
            ("section_agent.py", " critical "),
            ("variable_agent.py", " age "),
            ("variable_agent.py", " marital "),
            ("fidelity.py", "--section demography"),
            ("SWEEP demography", ""),
            ("review.py", "--section demography"),
            ("ASK Press Enter to go on, or type q to stop: ", ""),
            ("variable_agent.py", " lstatus "),
            ("fidelity.py", "--section labor"),
            ("SWEEP labor", ""),
            ("review.py", "--section labor"),
            ("ASK Press Enter to go on, or type q to stop: ", ""),
        ]
        self.assertEqual(len(runner.commands), len(expected),
                         runner.commands)
        for command, (name, mark) in zip(runner.commands, expected):
            self.assertIn(name, command)
            if mark:
                self.assertIn(mark, command)
        self.assertIn(theme.plain_rule("section 2 of 2 done: labor"), lines)
        self.assertIn("next: the summary of the run", lines)
        self.assertIn("ok    The survey is complete.", lines)


class TestTheGateRefusal(WithPilot):
    """The owner's real run: SUR comes first, and its variables were
    refused because LAB had no candidates yet. The fake variable step
    refuses as the real preflight does while the gate is not open."""

    stage = "encoded"
    codes = ("SUR", "DEM", "LAB")

    def test_no_variable_is_refused_by_the_gate(self):
        runner = ScriptedRunner(self.survey, enforce_gate=True)
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        # Each variable ran once: no refusal and no rerun.
        self.assertEqual(variables_of(runner),
                         ["weight", "age", "marital", "lstatus"])
        # CHANGED (2026-09-25): the section stop prints "0 failed", so
        # the check reads the rerun line and the failure line instead
        # of the bare word "failed".
        text = "\n".join(lines)
        self.assertNotIn("once more", text)
        self.assertNotIn("no card", text)
        lab = next(i for i, c in enumerate(runner.commands)
                   if "--section LAB" in c)
        gate = runner.commands.index(gate_commands(runner)[0])
        first = next(i for i, c in enumerate(runner.commands)
                     if "variable_agent.py" in c)
        self.assertLess(lab, gate)
        self.assertLess(gate, first)


class TestCriticalGate(WithPilot):
    stage = "encoded"

    def test_an_absent_gate_runs_the_gate_step_once(self):
        code, _, runner = self.pilot()
        self.assertEqual(code, 0)
        held = gate_commands(runner)
        self.assertEqual(len(held), 1)
        tokens = shlex.split(held[0])
        self.assertEqual(tokens[2:], [str(self.survey.resolve()),
                                      "critical", "--gld-schema",
                                      str(self.schema.resolve())])
        first = next(i for i, c in enumerate(runner.commands)
                     if "variable_agent.py" in c)
        self.assertLess(runner.commands.index(held[0]), first)

    def test_the_gate_step_is_interactive_and_parses_in_its_cli(self):
        import argparse  # noqa: PLC0415

        import section_agent  # noqa: PLC0415

        _, _, runner = self.pilot()
        tokens = shlex.split(gate_commands(runner)[0])
        for flag in ("--run", "--yes", "--encode"):
            self.assertNotIn(flag, tokens)
        held = {}

        class _Stop(Exception):
            pass

        def capture(parser, args=None, namespace=None):
            held["parser"] = parser
            raise _Stop

        with mock.patch.object(argparse.ArgumentParser, "parse_args",
                               capture):
            with self.assertRaises(_Stop):
                section_agent.main()
        args = held["parser"].parse_args(tokens[2:])
        self.assertEqual(args.command, "critical")
        self.assertEqual(args.gld_schema, self.schema.resolve())

    def test_a_clear_gate_skips_the_gate_step(self):
        plant_gate(self.survey, "clear")
        code, _, runner = self.pilot()
        self.assertEqual(code, 0)
        self.assertEqual(gate_commands(runner), [])
        self.assertEqual(variables_of(runner), ["age", "marital"])

    def test_a_resolved_gate_skips_the_gate_step(self):
        plant_gate(self.survey, "resolved")
        code, _, runner = self.pilot()
        self.assertEqual(code, 0)
        self.assertEqual(gate_commands(runner), [])
        self.assertEqual(variables_of(runner), ["age", "marital"])

    def test_a_gate_that_needs_a_decision_runs_the_gate_step(self):
        plant_gate(self.survey, "needs_confirmation")
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0)
        self.assertEqual(len(gate_commands(runner)), 1)
        self.assertEqual(variables_of(runner), ["age", "marital"])
        # The pilot names the state only, never the gate's evidence.
        text = "\n".join(lines)
        self.assertIn("a missing variable needs a person's decision",
                      text)
        self.assertNotIn("not available in the data", text)

    def test_a_gate_that_stays_unclear_stops_the_run(self):
        runner = ScriptedRunner(self.survey,
                                gate_after_critical="needs_confirmation")
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertEqual(variables_of(runner), [])
        text = "\n".join(lines)
        # CHANGED (2026-09-25): the stop block of the mock names the
        # check of weight and lstatus, prints the by-hand command in
        # its absolute form, and says where the next run starts.
        self.assertIn("The check of weight and lstatus is not clear yet (a "
                      "missing variable needs a person's decision).", lines)
        self.assertIn("By hand: "
                      + pilot.progress.by_hand(gate_commands(runner)[0]),
                      lines)
        self.assertIn("The next run starts at this check.", lines)
        self.assertNotIn("not available in the data", text)

    def test_a_failed_gate_step_that_leaves_no_gate_stops_the_run(self):
        runner = ScriptedRunner(self.survey, fail={" critical ": [1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertEqual(variables_of(runner), [])
        # CHANGED (2026-09-25, the whole-run checker): the block says
        # that the check stopped with an error, and the exit code of
        # the step is dim, because no record names a reason.
        self.assertIn("The check of weight and lstatus stopped with an "
                      "error.", lines)
        self.assertIn("exit code 1", lines)
        self.assertNotIn("(exit", "\n".join(lines))
        self.assertEqual(Path(shlex.split(runner.commands[-1])[1]).name,
                         "section_agent.py")


class TestUnfinishedReview(WithPilot):
    """review.py exits 0 also when the person stops in the middle of a
    section. The pilot reads the cards and stops cleanly."""

    stage = "encoded"
    codes = ("DEM", "LAB")

    def test_a_pending_card_stops_before_the_next_sections_paid_work(self):
        runner = ScriptedRunner(self.survey, review_leaves=("marital",))
        keys = Keyboard(["yes", "yes"])
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                         say=lines.append, spawn=runner,
                         sweep=lambda *a, **k: {})
        self.assertEqual(code, 0, "a clean stop, not a failure")
        # CHANGED (2026-09-25): the words of the mock for a review that
        # the person left.
        self.assertIn("The review of demography is not finished. 1 card "
                      "waits for your review.", lines)
        self.assertIn("The run saved each answer. To go on with the review, "
                      f'run:  harmonization "{self.survey}"', lines)
        self.assertEqual(variables_of(runner), ["age", "marital"])
        tokens = shlex.split(runner.commands[-1])
        self.assertEqual(Path(tokens[1]).name, "review.py")
        self.assertIn("demography", tokens)
        # Only the consent was asked: no section stop.
        self.assertEqual(len(keys.prompts), 1)
        self.assertNotIn("The survey is complete.", "\n".join(lines))

    def test_the_same_command_resumes_at_the_same_review(self):
        self.pilot(runner=ScriptedRunner(self.survey,
                                         review_leaves=("marital",)))
        # CHANGED (2026-09-25): Enter goes on at each section stop.
        code, lines, runner = self.pilot(answers=("yes", "", ""))
        self.assertEqual(code, 0, lines)
        tokens = shlex.split(runner.commands[0])
        self.assertEqual(Path(tokens[1]).name, "review.py")
        self.assertIn("demography", tokens)
        self.assertEqual(variables_of(runner), ["lstatus"])
        self.assertEqual(gate_commands(runner), [])

    def test_a_skipped_card_does_not_count_as_unfinished(self):
        runner = ScriptedRunner(self.survey, review_skips=("marital",))
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        self.assertNotIn("not finished", "\n".join(lines))
        self.assertIn("lstatus", variables_of(runner))


class TestSectionStop(WithPilot):
    stage = "encoded"
    codes = ("DEM", "LAB")

    def run_with(self, answers, runner=None):
        runner = runner or ScriptedRunner(self.survey)
        keys = Keyboard(list(answers))
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                         say=lines.append, spawn=runner,
                         sweep=lambda *a, **k: {})
        return code, lines, runner, keys

    # CHANGED (2026-09-25): the section stop of the mock (screen 7)
    # replaces "Continue to <next>? yes or no". It prints the counts,
    # the run line, the approved count and the next section, and it
    # waits for one key: [Enter] go on, [q] stop (the owner's ruling
    # 2). The last section stops too, with [Enter] show the summary.
    STOP = "Press Enter to go on, or type q to stop: "

    def test_the_stop_names_the_counts_and_the_next_section(self):
        runner = ScriptedRunner(self.survey, review_skips=("marital",))
        code, lines, _, keys = self.run_with(["yes", "", ""], runner)
        self.assertEqual(code, 0)
        self.assertIn(theme.plain_rule("section 1 of 2 done: demography"),
                      lines)
        self.assertIn("ok    2 of 2 coded, 1 approved, 1 skipped, 0 failed, "
                      "0 flags", lines)
        self.assertIn("approved 1 of 3 variables (33%)", lines)
        self.assertIn("skipped: marital", lines)
        self.assertIn("next: section 2 of 2, labor, 1 variable (billable)",
                      lines)
        self.assertIn("[Enter] go on   [q] stop here   [r] review marital",
                      lines)
        self.assertEqual(keys.prompts[1], "Press Enter to go on, type q to "
                                          "stop, or r to review: ")
        # The last section stops too, before the summary.
        self.assertEqual(len(keys.prompts), 3)
        self.assertEqual(keys.prompts[2], self.STOP)
        self.assertIn("next: the summary of the run", lines)

    def test_enter_continues_to_the_next_section(self):
        code, lines, runner, _ = self.run_with(["yes", "", ""])
        self.assertEqual(code, 0)
        self.assertEqual(variables_of(runner),
                         ["age", "marital", "lstatus"])
        self.assertIn("ok    The survey is complete.", lines)

    def test_q_stops_cleanly_before_the_next_section(self):
        code, lines, runner, _ = self.run_with(["yes", "q"])
        self.assertEqual(code, 0)
        self.assertIn("The run stopped after section 1, demography. The run "
                      "saved each approved card.", lines)
        self.assertIn("To go on at section 2, labor, run:  "
                      f'harmonization "{self.survey}"', lines)
        self.assertEqual(variables_of(runner), ["age", "marital"])
        self.assertEqual(Path(shlex.split(runner.commands[-1])[1]).name,
                         "review.py")
        self.assertNotIn("The survey is complete.", "\n".join(lines))

    def test_eof_at_the_section_stop_counts_as_q(self):
        code, lines, runner, _ = self.run_with(["yes"])
        self.assertEqual(code, 0)
        self.assertIn("The run stopped after section 1, demography. The run "
                      "saved each approved card.", lines)
        self.assertEqual(variables_of(runner), ["age", "marital"])

    def test_yes_is_not_a_key_of_the_stop(self):
        # Any other key prints one dim line and asks again.
        code, lines, runner, keys = self.run_with(["yes", "yes", "", ""])
        self.assertEqual(code, 0)
        self.assertIn("Press Enter to go on, or type q to stop.", lines)
        self.assertEqual(keys.prompts[1:3], [self.STOP, self.STOP])
        self.assertEqual(variables_of(runner),
                         ["age", "marital", "lstatus"])

    def test_q_at_the_last_section_names_the_status(self):
        code, lines, _, _ = self.run_with(["yes", "", "q"])
        self.assertEqual(code, 0)
        self.assertIn("The run stopped after section 2, labor. The run "
                      "saved each approved card.", lines)
        self.assertIn(f'To see the status, run:  harmonization '
                      f'"{self.survey}" --status', lines)
        self.assertNotIn("run finished", "\n".join(lines))

    def test_after_q_the_same_command_resumes_at_the_next_section(self):
        self.run_with(["yes", "q"])
        code, lines, runner, keys = self.run_with(["yes", ""])
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.modules(runner),
                         ["variable_agent.py", "fidelity.py", "review.py"])
        self.assertEqual(variables_of(runner), ["lstatus"])
        # The consent and the stop of labor: demography is done.
        self.assertEqual(len(keys.prompts), 2)

    def test_r_opens_the_review_of_the_skipped_card_again(self):
        runner = ScriptedRunner(self.survey, review_skips=("marital",))
        code, lines, runner, keys = self.run_with(["yes", "r"], runner)
        reviews = [c for c in runner.commands
                   if "review.py" in c and "demography" in c]
        self.assertEqual(len(reviews), 2)
        # The stop prints again after the review.
        self.assertEqual(sum(1 for line in lines if line == theme.plain_rule(
            "section 1 of 2 done: demography")), 2)

    def test_t_codes_the_failed_variable_one_more_time(self):
        runner = ScriptedRunner(self.survey, fail={" marital ": [1, 1]})
        code, lines, runner, _ = self.run_with(["yes", "t", "", ""], runner)
        self.assertEqual(code, 0, lines)
        self.assertEqual(variables_of(runner),
                         ["age", "marital", "marital", "marital",
                          "lstatus"])
        self.assertIn("[t] try marital again (billable)", lines)
        self.assertIn("ok    The survey is complete.", lines)

    def test_the_stop_shows_r_and_t_only_when_they_apply(self):
        code, lines, _, keys = self.run_with(["yes", "", ""])
        self.assertEqual(code, 0)
        self.assertEqual(keys.prompts[1], self.STOP)
        self.assertFalse(any(line.startswith("[Enter]") for line in lines),
                         "the plain stop with Enter and q prints no key row")


class TestOutageStop(WithPilot):
    """Four failed exits in a row across two variables stop the run."""

    stage = "encoded"
    codes = ("DEM", "EDU", "LAB")

    def test_two_variables_in_a_row_that_fail_twice_stop_the_run(self):
        runner = ScriptedRunner(self.survey,
                                fail={" age ": [1, 1],
                                      " marital ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        # CHANGED (2026-09-25): the outage stop keeps its behavior and
        # takes the stop block of the mock.
        self.assertIn(theme_plain_stop("section 1 of 3, demography"), lines)
        self.assertIn("Two variables in a row have no card after 2 tries: "
                      "age and marital.", lines)
        self.assertIn(pilot.OUTAGE_SENTENCE, lines)
        self.assertIn("The next run codes age and marital again "
                      "(billable).", lines)
        self.assertEqual(variables_of(runner),
                         ["age", "age", "marital", "marital"])
        self.assertEqual(self.modules(runner)[-1], "variable_agent.py")
        # CHANGED (2026-09-25, the whole-run checker): the pilot prints
        # no failure line of its own. Before, the test asserted the line
        # "age has no card after 2 tries. The run goes on.". The child
        # prints the ✗ line of each variable (the mock, 9.1).
        text = "\n".join(lines)
        self.assertNotIn("The run goes on.", text)

    def test_one_success_between_two_double_failures_keeps_moving_on(self):
        runner = ScriptedRunner(self.survey,
                                fail={" educy ": [1, 1],
                                      " school ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        # CHANGED (2026-09-25): the section stop counts the failures.
        self.assertIn("FAIL  1 of 3 coded, 1 approved, 0 skipped, 2 failed, "
                      "0 flags", lines)
        self.assertIn("no card: educy, school", lines)
        self.assertIn("lstatus", variables_of(runner))
        self.assertNotIn(pilot.OUTAGE_SENTENCE, lines)

    def test_a_rerun_that_passes_breaks_the_row(self):
        runner = ScriptedRunner(self.survey,
                                fail={" age ": [1, 1], " marital ": [1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, lines)
        self.assertIn("lstatus", variables_of(runner))

    def test_a_zero_exit_between_two_sections_breaks_the_row(self):
        # marital is the last variable of DEM and educy the first of
        # EDU. The fidelity run and the review exit 0 between them.
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1, 1],
                                      " educy ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, lines)
        self.assertIn("lstatus", variables_of(runner))


def save_list(survey: Path, code: str, artifact: dict) -> Path:
    """One source list saved through section_state, as the real search
    saves it, with inputs that stay current."""
    receipt = section_state.build_receipt(survey, code, "candidates", {})
    attempt = section_state.begin(survey, code, "candidates", receipt)
    return section_state.succeed(survey, code, "candidates", attempt,
                                 artifact)


def write_candidates(survey: Path, codes: tuple[str, ...]) -> None:
    """The candidates files the scripted candidates step writes.

    CHANGED (2026-09-25, fix4 round 3): the files were written with no
    section_state record. The pilot now searches again for a list with
    no record (such a list loops at the check of weight and lstatus), so
    a test that means "a current list" saves it through section_state,
    as the real search does. TestAListWithNoRecord covers a list with no
    record."""
    for code in codes:
        save_list(survey, code, {"section": code,
                                 "entries": {v: {} for v in VARS[code]}})


def done_card(variable: str, section: str) -> dict:
    """A card with its Stata stamp that the person approved."""
    card = fresh_card(variable, section)
    card["numbers"] = {"stata_agrees": True}
    card["review"] = {"state": "approved", "approved_by": "the tester",
                      "approved_at": "now"}
    return card


class TestOutageAcrossSections(WithPilot):
    """The row of failed variables runs across the sections. A section
    that ends with no cards, or with every card stamped and reviewed,
    spawns no step before the next section's first variable. So the
    four failed exits come in a row across two sections."""

    stage = "encoded"
    codes = ("SUR", "DEM", "LAB")

    def test_a_section_with_no_cards_keeps_the_row(self):
        # The checker's probe: SUR has one variable, and it fails
        # twice, so SUR ends with no cards and runs no fidelity or
        # review. age is the first variable of DEM.
        runner = ScriptedRunner(self.survey,
                                fail={" weight ": [1, 1],
                                      " age ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertIn(pilot.OUTAGE_SENTENCE, lines)
        self.assertEqual(variables_of(runner),
                         ["weight", "weight", "age", "age"])
        # CHANGED (2026-09-25): the words of the mock (screen 10) for a
        # section with no card, and for a variable with no card.
        self.assertIn("Stata check: not run. The section has no card.",
                      lines)
        self.assertNotIn("fidelity.py", self.modules(runner))
        self.assertNotIn("review.py", self.modules(runner))
        self.assertEqual(self.modules(runner)[-1], "variable_agent.py")
        # CHANGED (2026-09-25, the whole-run checker): the pilot prints
        # no failure line of its own. Before, the test asserted the line
        # "weight has no card after 2 tries. The run goes on.". The
        # child prints the ✗ line of each variable (the mock, 9.1).
        text = "\n".join(lines)
        self.assertNotIn("The run goes on.", text)

    def test_a_retry_with_one_leftover_per_section_stops(self):
        # A retry run during an outage: every section holds its done
        # cards and one leftover variable. DEM's done card is stamped
        # and approved, so DEM spawns nothing after marital fails.
        write_candidates(self.survey, self.codes)
        plant_gate(self.survey, "clear")
        cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant_card(cards_dir, done_card("weight", "survey"))
        plant_card(cards_dir, done_card("age", "demography"))
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1, 1],
                                      " lstatus ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertIn(pilot.OUTAGE_SENTENCE, lines)
        self.assertEqual(self.modules(runner), ["variable_agent.py"] * 4)
        self.assertEqual(variables_of(runner),
                         ["marital", "marital", "lstatus", "lstatus"])
        # CHANGED (2026-09-25): the section stop of DEM names the
        # variable with no card; the old line "every card is reviewed"
        # is gone. SUR has no work, so it prints no frame.
        self.assertIn("no card: marital", lines)
        self.assertNotIn(theme.plain_rule("section 1 of 3 done: survey"),
                         lines)

    def test_a_headless_fidelity_run_breaks_the_row(self):
        # A headless run spawns no review, so only the fidelity run of
        # DEM exits 0 between marital and lstatus.
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1, 1],
                                      " lstatus ": [1, 1]},
                                gate_after_candidates="clear")
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=lambda p: self.fail("asked: " + p),
                         say=lines.append, spawn=runner,
                         sweep=lambda *a, **k: {},
                         headless=True, consent_recorded=True)
        self.assertEqual(code, 0, lines)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, lines)
        self.assertEqual(variables_of(runner),
                         ["weight", "age", "marital", "marital",
                          "lstatus", "lstatus"])
        between = self.modules(runner)[-3]
        self.assertEqual(between, "fidelity.py")
        # CHANGED (2026-09-25, the whole-run checker): the pilot prints
        # no failure line of its own. Before, the test asserted the line
        # "lstatus has no card after 2 tries. The run goes on.". The
        # section stop names the variable with no card.
        self.assertNotIn("The run goes on.", "\n".join(lines))
        self.assertIn("no card: lstatus", lines)


class TestHeadlessSections(WithPilot):
    stage = "encoded"
    codes = ("DEM", "LAB")

    def headless(self, runner: ScriptedRunner):
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=lambda p: self.fail("asked: " + p),
                         say=lines.append, spawn=runner,
                         sweep=lambda *a, **k: {},
                         headless=True, consent_recorded=True)
        return code, lines

    def test_a_headless_run_never_asks_the_section_stop(self):
        runner = ScriptedRunner(self.survey, gate_after_candidates="clear")
        code, lines = self.headless(runner)
        self.assertEqual(code, 0, lines)
        self.assertEqual(variables_of(runner),
                         ["age", "marital", "lstatus"])
        self.assertNotIn("review.py", self.modules(runner))
        # CHANGED (2026-09-25): the words of the mock, with the plural
        # helper ("1 card waits").
        self.assertIn("demography: 2 cards wait for your review on the "
                      "laptop.", lines)
        self.assertIn("labor: 1 card waits for your review on the laptop.",
                      lines)
        # A headless run prints each section stop and goes on.
        self.assertIn(theme.plain_rule("section 1 of 2 done: demography"),
                      lines)

    def test_an_unclear_gate_stops_a_headless_run_cleanly(self):
        runner = ScriptedRunner(self.survey)
        code, lines = self.headless(runner)
        self.assertEqual(code, 0, "a clean stop, not a failure")
        self.assertEqual(gate_commands(runner), [])
        self.assertEqual(variables_of(runner), [])
        self.assertEqual(self.modules(runner),
                         ["section_agent.py", "section_agent.py"])
        text = "\n".join(lines)
        # CHANGED (2026-09-25): the words of the mock for the check of
        # weight and lstatus.
        self.assertIn("The run stops before it codes a variable.", text)
        self.assertIn("critical --gld-schema", text)

    def test_a_headless_gate_stop_shows_no_evidence_text(self):
        runner = ScriptedRunner(self.survey,
                                gate_after_candidates="needs_confirmation")
        code, lines = self.headless(runner)
        self.assertEqual(code, 0)
        text = "\n".join(lines)
        self.assertIn("a missing variable needs a person's decision",
                      text)
        self.assertNotIn("not available in the data", text)



class TestSectionWorkLeft(WithPilot):
    """The chain status counts variable coding as done once any card
    exists. The pilot also checks each section, so a resume after a
    no at the section stop reaches the next section."""

    stage = "cards"
    codes = ("DEM", "LAB")

    def setUp(self):
        super().setUp()
        plant_gate(self.survey, "clear")
        cards_dir = self.survey / "Work" / "harmonization" / "cards"
        for card in revisions.load_current(cards_dir):
            card["review"] = {"state": "approved",
                              "approved_by": "x", "approved_at": "y"}
            plant_card(cards_dir, card)

    def test_a_section_with_no_candidates_is_not_complete(self):
        chain = harmonize.chain_status(harmonize.discover(self.survey))
        self.assertIsNone(harmonize.next_step(chain),
                          "the fixture must look complete to the chain")
        code, lines, runner = self.pilot(answers=("yes",))
        self.assertEqual(code, 0, lines)
        # CHANGED (2026-09-25): the finished form has new words, so the
        # check looks for them.
        self.assertNotIn("The run has nothing to do.", "\n".join(lines))
        # CHANGED (2026-09-25, fix4 round 3): the scripted search of LAB
        # now saves its list through section_state, as the real search
        # does. The new list of lstatus makes the saved check of weight
        # and lstatus out of date, so the check runs again after the
        # search (the second section_agent.py), as in a real run.
        self.assertEqual(self.modules(runner),
                         ["section_agent.py", "section_agent.py",
                          "variable_agent.py", "fidelity.py", "review.py"])
        self.assertIn("--section LAB", runner.commands[0])
        self.assertIn(" critical ", runner.commands[1])


class TestTheEndSummary(WithPilot):
    stage = "encoded"

    def test_a_variable_with_no_card_is_not_a_complete_chain(self):
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1, 1]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        # CHANGED (2026-09-25): the end box of the mock (screen 12)
        # names the variable with no card and the next command.
        self.assertNotIn("The survey is complete.", "\n".join(lines))
        self.assertIn(theme.plain_box("GLD HARMONIZATION · GEO_2024_LFS · "
                                      "run finished"), lines)
        self.assertIn("FAIL  1 variable has no card: marital (demography)",
                      lines)
        self.assertIn(f'next: run harmonization "{self.survey}" again.',
                      lines)
        self.assertIn("It codes marital (billable).",
                      [line.strip() for line in lines])


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# the redesign of 2026-09-25: the environment, the forms and the stops
# ---------------------------------------------------------------------------

import re  # noqa: E402

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# One draw of a live block of two lines, up to the clear that erases it.
_LIVE_PAIR = re.compile(r"\r\x1b\[J[^\n]*\n[^\n]*?\x1b\[1A\r\x1b\[J")


class _Terminal(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:  # noqa: D102
        return True


class EnvRunner(ScriptedRunner):
    """Records the pilot's environment variables at each command."""

    KEYS = ("GLD_PILOT", "GLD_RUN_STARTED", "GLD_THEME", "GLD_GLYPHS",
            "GLD_PLAIN", "GLD_SCHEMA_DIR", "GLD_TRY",
            "GLD_SKIPPED_QUESTIONNAIRES", "GLD_STALE")

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.envs: list[dict] = []

    def __call__(self, command: str) -> int:
        self.envs.append({key: os.environ.get(key) for key in self.KEYS})
        return super().__call__(command)


class TestTheChildEnvironment(WithPilot):
    stage = "encoded"

    def test_every_child_runs_quiet_with_the_run_start(self):
        runner = EnvRunner(self.survey)
        code, _, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        self.assertTrue(runner.envs)
        for env in runner.envs:
            self.assertEqual(env["GLD_PILOT"], "1")
            started = pilot.progress._parse_utc(env["GLD_RUN_STARTED"])
            self.assertIsNotNone(started)
            self.assertEqual(env["GLD_THEME"], "plain")
            self.assertEqual(env["GLD_GLYPHS"], "plain")
            self.assertEqual(env["GLD_PLAIN"], "1")
            self.assertEqual(env["GLD_SCHEMA_DIR"],
                             str(self.schema.resolve()))
            # The stale marks of the run (empty here) reach each child.
            self.assertEqual(json.loads(env["GLD_STALE"]),
                             {"sources": {}, "cards": {}})
        self.assertEqual(len({env["GLD_RUN_STARTED"]
                              for env in runner.envs}), 1)

    def test_the_try_of_a_variable_reaches_its_child(self):
        runner = EnvRunner(self.survey, fail={" marital ": [1]})
        self.pilot(runner=runner)
        tries = [(shlex.split(c)[3], env["GLD_TRY"])
                 for c, env in zip(runner.commands, runner.envs)
                 if "variable_agent.py" in c]
        self.assertEqual(tries, [("age", "1"), ("marital", "1"),
                                 ("marital", "2")])
        other = [env["GLD_TRY"] for c, env in zip(runner.commands,
                                                  runner.envs)
                 if "variable_agent.py" not in c]
        self.assertEqual(set(other), {None})

    def test_the_environment_is_restored_after_the_run(self):
        self.pilot()
        for key in EnvRunner.KEYS:
            self.assertNotIn(key, os.environ, key)

    def test_a_styled_run_passes_the_styled_theme(self):
        runner = EnvRunner(self.survey)
        pilot.run(self.survey, gld_schema=self.schema, ask=AutoKeys(),
                  stream=_Terminal(), spawn=runner,
                  sweep=lambda *a, **k: {})
        self.assertEqual({env["GLD_THEME"] for env in runner.envs},
                         {"styled"})
        self.assertEqual({env["GLD_GLYPHS"] for env in runner.envs},
                         {"unicode"})
        self.assertEqual({env["GLD_PLAIN"] for env in runner.envs}, {None})


class TestCtrlC(WithPilot):
    stage = "encoded"

    def test_a_child_stopped_by_ctrl_c_stops_the_run(self):
        runner = ScriptedRunner(self.survey, fail={" marital ": [130]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 130)
        head = "-- FAIL stopped by you (Ctrl-C) "
        self.assertIn(head + "-" * (68 - len(head)), lines)
        self.assertIn("You stopped the run while it coded marital.", lines)
        self.assertIn("marital has no card yet. The next run codes it "
                      "again.", lines)
        self.assertIn(f'To go on, run:  harmonization "{self.survey}"',
                      lines)
        self.assertNotIn(pilot.WINDOWS_HINT, lines)
        # No rerun after a Ctrl-C.
        self.assertEqual(variables_of(runner), ["age", "marital"])

    def test_windows_gets_the_batch_hint(self):
        runner = ScriptedRunner(self.survey, fail={" age ": [3221225786]})
        with mock.patch.object(pilot, "_on_windows", lambda: True):
            code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 130)
        self.assertEqual(lines[-1], pilot.WINDOWS_HINT)

    def test_ctrl_c_at_a_question_stops_the_run(self):
        def ask(prompt):
            raise KeyboardInterrupt

        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema, ask=ask,
                         say=lines.append,
                         spawn=ScriptedRunner(self.survey))
        self.assertEqual(code, 130)
        self.assertIn("You stopped the run at a question.", lines)

    def test_the_default_spawn_returns_the_exit_code(self):
        command = " ".join(shlex.quote(part) for part in (
            sys.executable, "-c", "import sys; sys.exit(3)"))
        self.assertEqual(pilot._default_spawn(command), 3)


def normalized(text: str) -> list[str]:
    """The words of a screen, the same for the styled and the plain
    form: no color, no glyph, no box, no bar, no clock and no
    separator. The key row and the erased live lines are left out."""
    # CHANGED (2026-09-25): the pilot's own live region has two lines
    # now (the run line and the task line), and a live block of two
    # lines ends with a move up and a clear. That erased pair is left
    # out here, as the erased single live line always was.
    text = _LIVE_PAIR.sub("", text)
    out = []
    for raw in text.split("\n"):
        line = _ANSI.sub("", raw.split("\r")[-1])
        line = re.sub(r"^\d\d:\d\d:\d\d ", "", line)
        line = re.sub(r"\[[█░#.]+\]", " ", line)
        line = re.sub(r"\d+:\d\d:\d\d|\b\d+ (s|min|h)\b", "T", line)
        line = line.replace("·", " ").replace(",", " ")
        line = line.replace(" - ", " ")
        line = re.sub(r"[╔╗╚╝║═─✓✗⚑▶]", " ", line)
        line = re.sub(r"^\s*-{2,}\s", " ", line)
        line = re.sub(r"\s-{2,}\s*$", " ", line)
        tokens = line.split()
        if tokens and tokens[0] in ("ok", "FAIL", "flag"):
            tokens = tokens[1:]
        if not tokens or tokens[0] == "[Enter]":
            continue
        out.append(" ".join(tokens))
    return out


class TestTheTwoForms(WithPilot):
    """The plain form prints the same words as the styled form."""

    stage = "encoded"
    codes = ("DEM", "LAB")

    def fresh(self) -> None:
        import shutil  # noqa: PLC0415

        shutil.rmtree(self.survey)
        build_survey(self.survey.parent, self.stage)

    def run_in(self, stream, runner=None):
        runner = runner or ScriptedRunner(self.survey,
                                          review_skips=("marital",))
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=AutoKeys(), stream=stream, spawn=runner,
                         sweep=lambda *a, **k: {},
                         clock=lambda: "12:00:00")
        return code, stream.getvalue()

    def test_the_styled_and_the_plain_form_hold_the_same_words(self):
        code, plain = self.run_in(io.StringIO())
        self.assertEqual(code, 0)
        self.fresh()
        code, styled = self.run_in(_Terminal())
        self.assertEqual(code, 0)
        self.assertEqual(normalized(styled), normalized(plain))

    def test_the_plain_form_has_no_color_no_glyph_and_a_clock(self):
        _, plain = self.run_in(io.StringIO())
        self.assertNotIn("\x1b", plain)
        for glyph in "╔█░✓✗⚑▶─":
            self.assertNotIn(glyph, plain)
        for line in plain.split("\n"):
            if line.strip() and not line.startswith("--"):
                self.assertTrue(line.startswith("12:00:00 "), line)

    def test_the_styled_form_has_the_box_the_rules_and_the_colors(self):
        _, styled = self.run_in(_Terminal())
        self.assertIn("╔", styled)
        self.assertIn("\x1b[36m── part 3 of 4: find the sources", styled)
        # The resume plan marks each billable row in yellow.
        self.assertIn(theme.paint("y", "(billable)"), styled)
        self.assertIn("\x1b[1m[Enter]\x1b[0m go on", styled)
        # The benchmark comparison draws one live line and erases it.
        self.assertIn("\r\x1b[J", styled)

    def test_a_stop_rule_is_cyan_and_its_mark_is_red(self):
        runner = ScriptedRunner(self.survey, fail={"candidates": [2]})
        code, styled = self.run_in(_Terminal(), runner)
        self.assertEqual(code, 1)
        self.assertIn(theme.stop_rule("section 1 of 2, demography, source "
                                      "search", glyph_set_name="unicode"),
                      styled)


class TestNoInternalWords(WithPilot):
    stage = "empty"
    codes = ("DEM", "LAB")

    BANNED = ("wb_gateway", "schema", "packet", "render", "candidates",
              "session frame", "engine subset", "template pass", "prep-2",
              "chain", "fidelity", "critical gate", "carded", "sweep")

    def test_no_screen_line_uses_an_internal_word(self):
        runner = ScriptedRunner(self.survey, review_skips=("marital",),
                                fail={" lstatus ": [1, 1]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        for line in lines:
            if line.startswith("By hand:") or str(self.survey) in line:
                continue
            for word in self.BANNED:
                self.assertNotRegex(line, rf"\b{re.escape(word)}\b", line)
            self.assertNotIn("—", line, "an em-dash on screen")


class TestTheQuestionnaireStops(WithPilot):
    stage = "prepped"

    def test_no_to_every_questionnaire_stops_after_part_2(self):
        code, lines, runner = self.pilot(answers=("yes", "no", "no"))
        self.assertEqual(code, 1)
        self.assertNotIn("question_index.py", self.modules(runner))
        self.assertIn(theme_plain_stop("part 2 of 4, the questionnaires"),
                      lines)
        self.assertIn("You said no to all 2 questionnaires. The source "
                      "search needs at least one.", lines)
        self.assertIn("The next run asks about each questionnaire again.",
                      lines)

    def test_a_skipped_questionnaire_leaves_the_task_total(self):
        full = pilot.progress.Tasks(self.survey, self.schema).total()
        code, lines, _ = self.pilot(answers=("yes", "yes", "no", "", ""))
        self.assertEqual(code, 0, lines)
        self.assertIn("The run skips GEO_2024_Q_IND.pdf this time. The next "
                      "run asks again.", lines)
        self.assertIn(f"The run now has {full - 1} tasks.", lines)
        self.assertIn("ok    1 of 2 questionnaires encoded, 0 questions, 0 "
                      "marked unsure", lines)

    def test_a_failed_encoding_names_the_saved_pages(self):
        folder = self.survey / "Work" / "harmonization" / "question_index"
        folder.mkdir(parents=True)
        document = (self.survey / "GEO_2024_LFS_V01_M" / "Doc"
                    / "Questionnaires" / "GEO_2024_Q_HH.pdf")
        (folder / "geo-2024-q-hh.json").write_text(json.dumps(
            {"document": str(document), "entries": [], "pages": 19,
             "unread_pages": list(range(9, 20))}), encoding="utf-8")
        runner = ScriptedRunner(self.survey,
                                fail={"GEO_2024_Q_HH.pdf": [1]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        # CHANGED (2026-09-25, the whole-run checker): the scripted step
        # writes no receipt, so no reason is recorded. The block says
        # that the encoding stopped, and the exit code is dim.
        self.assertIn('The encoding of "GEO_2024_Q_HH.pdf" stopped with an '
                      "error.", lines)
        self.assertIn("exit code 1", lines)
        self.assertIn("The run saved pages 1-8. The next run sends pages "
                      "9-19 only.", lines)
        self.assertIn("  1  GEO_2024_Q_HH.pdf" + " " * 16
                      + "11 of 19 left             3        18   about "
                        "42,000", [line for line in lines
                                   if "GEO_2024_Q_HH.pdf" in line])


class TestNoQuestionnaire(WithPilot):
    stage = "empty"

    def setUp(self):
        super().setUp()
        folder = (self.survey / "GEO_2024_LFS_V01_M" / "Doc"
                  / "Questionnaires")
        for path in folder.glob("*.pdf"):
            path.unlink()

    def test_the_plan_offers_part_1_only_and_the_run_stops_after_it(self):
        keys = Keyboard(["yes"])
        lines: list[str] = []
        runner = ScriptedRunner(self.survey)
        code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                         say=lines.append, spawn=runner)
        self.assertEqual(code, 1)
        # CHANGED (2026-09-25, the whole-run checker): part 1 ends with
        # the prep agent pause of the mock (4.1). With no questionnaire
        # the run offered part 1 only, so Enter ends the run. The end
        # of input at the pause goes on, and the run stops as before.
        self.assertEqual(keys.prompts, [
            pilot.PART_ONE_PROMPT,
            "Press Enter to end the run, or type a to open the prep agent "
            "first: "])
        self.assertIn("2  encode the questionnaires   flag none found",
                      lines)
        self.assertEqual(self.modules(runner),
                         ["run_harmonization_prep.py"])
        self.assertIn("The run found no questionnaire. doc-review filed "
                      "none, and " + os.path.join("Doc", "Questionnaires")
                      + " holds no PDF.", lines)


class TestTheGateLines(WithPilot):
    stage = "encoded"

    def test_a_waived_weight_prints_the_yellow_line(self):
        plant_gate(self.survey, "resolved")
        code, lines, _ = self.pilot()
        self.assertEqual(code, 0)
        self.assertIn('flag  You waived weight. Every card that shows a rate '
                      'says "unweighted".', lines)

    def test_a_clear_gate_prints_the_green_line(self):
        plant_gate(self.survey, "clear")
        _, lines, _ = self.pilot()
        self.assertIn("ok    weight and lstatus have a source in the data.",
                      lines)


class TestTheBenchmarkLines(WithPilot):
    stage = "encoded"

    def make(self, counts: dict):
        lines: list[str] = []
        screen = pilot._Screen(say=lines.append)
        held = pilot._Pilot(self.survey, str(self.survey),
                            self.schema.resolve(), screen,
                            ScriptedRunner(self.survey), lambda *a: {},
                            headless=False, consent_recorded=False)
        base = {"declared": 5, "compared": 5, "breaches": [], "over": [],
                "cache": True, "band": 1.5, "needs": []}
        base.update(counts)
        held.benchmark_counts = lambda code: base
        return held, lines

    def test_no_declared_rate(self):
        held, lines = self.make({"declared": 0})
        held.benchmark_line("DEM", stop=False)
        held.benchmark_line("DEM", stop=True)
        self.assertEqual(lines, [
            "benchmarks: no demography card declares a benchmark rate.",
            "benchmarks: none for this section"])

    def test_the_cards_that_need_other_cards(self):
        held, lines = self.make({"compared": 0,
                                 "needs": ["age", "male", "weight"]})
        held.benchmark_line("DEM", stop=False)
        self.assertEqual(lines, [
            "flag  benchmarks: 0 of 5 demography cards compared, 5 not "
            "compared yet: they need age, male and weight",
            "  age, male and weight have no card yet. The next run "
            "compares them after those cards exist."])

    def test_the_rates_far_from_the_benchmark(self):
        names = ["empstat", "industrycat10", "industrycat4", "lstatus",
                 "ocusec"]
        held, lines = self.make({"breaches": names, "over": names})
        held.benchmark_line("DEM", stop=False)
        held.benchmark_line("DEM", stop=True)
        self.assertEqual(lines, [
            "flag  benchmarks: 5 of 5 demography cards compared, 5 have a "
            "rate more than 1.5 points from the benchmark",
            "flag  benchmarks: 5 of 5 cards compared, 5 have a rate more "
            "than 1.5 points from the benchmark",
            "  You approved all 5 over the flag."])

    def test_the_rates_within_the_band(self):
        held, lines = self.make({})
        held.benchmark_line("DEM", stop=False)
        self.assertEqual(lines, [
            "ok    benchmarks: 5 of 5 demography cards compared, each rate "
            "is within 1.5 points of the benchmark"])

    def test_no_saved_rates(self):
        held, lines = self.make({"cache": False, "compared": 0})
        held.benchmark_line("DEM", stop=False)
        self.assertEqual(lines, ["flag  benchmarks: 0 of 5 demography cards "
                                 "compared, the run has no benchmark rates"])

    def test_the_comparison_reads_the_missing_columns(self):
        held, lines = self.make({"compared": 3})
        held.benchmark_counts = lambda code: {
            "declared": 5, "compared": 3, "breaches": [], "over": [],
            "cache": True, "band": 1.5,
            "needs": held.sweep_needs.get(code, [])}
        cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant_card(cards_dir, done_card("age", "demography"))
        held.sweep = lambda *a: {"skipped": {
            "empstat": "missing_columns: weight",
            "ocusec": "missing_columns: male, weight"}}
        held.compare("DEM")
        self.assertIn("flag  benchmarks: 3 of 5 demography cards compared, "
                      "2 not compared yet: they need male and weight", lines)


class TestTheScreensBeforeThePlan(WithPilot):
    stage = "encoded"

    def test_a_schema_folder_with_no_var_page_refuses(self):
        empty = self.schema.parent / "Empty Schema"
        empty.mkdir()
        keys = Keyboard(["yes"])
        lines: list[str] = []
        runner = ScriptedRunner(self.survey)
        code = pilot.run(self.survey, gld_schema=empty, ask=keys,
                         say=lines.append, spawn=runner)
        self.assertEqual(code, 1)
        self.assertEqual(keys.prompts, [])
        self.assertEqual(runner.commands, [])
        self.assertEqual(lines[0], "FAIL  The GLD Schema folder has no VAR "
                                   "page.")
        self.assertIn(f'The run reads the list of GLD variables from these '
                      f'pages. Update the repository folder, then run '
                      f'harmonization "{self.survey}" again. Nothing ran.',
                      [line.strip() for line in lines])


class TestTheResumePlan(WithPilot):
    stage = "cards"

    def setUp(self):
        super().setUp()
        plant_gate(self.survey, "clear")

    def test_review_work_only_asks_to_open_the_review(self):
        keys = Keyboard(["n"])
        lines: list[str] = []
        pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                  say=lines.append, spawn=ScriptedRunner(self.survey))
        self.assertIn(theme.plain_rule("what is left"), lines)
        self.assertIn("demography    2 cards to review (free)", lines)
        self.assertIn("approved 0 of 2 variables (0%)", lines)
        self.assertEqual(keys.prompts, [pilot.REVIEW_ONLY_PROMPT])
        self.assertNotIn(theme.plain_rule("what leaves this machine"), lines)


class TestTheReviewFlag(WithPilot):
    stage = "encoded"

    def test_the_review_gets_no_sweep_only_when_it_takes_the_flag(self):
        for takes in (True, False):
            with self.subTest(takes=takes):
                self.fresh_survey()
                with mock.patch.object(pilot, "_review_takes_no_sweep",
                                       lambda: takes):
                    _, _, runner = self.pilot()
                reviews = [c for c in runner.commands if "review.py" in c]
                self.assertTrue(reviews)
                for command in reviews:
                    self.assertEqual(command.endswith(" --no-sweep"), takes)

    def fresh_survey(self) -> None:
        import shutil  # noqa: PLC0415

        shutil.rmtree(self.survey)
        build_survey(self.survey.parent, self.stage)


class TestTheFailedSearchReason(WithPilot):
    stage = "encoded"

    def test_the_stop_block_prints_the_recorded_reason(self):
        root = (self.survey / "Work" / "harmonization" / "section-revisions"
                / "dem" / "candidates")
        (root / "a1").mkdir(parents=True)
        (root / "current.json").write_text(json.dumps(
            {"status": "failed", "attempt_id": "a1", "section": "DEM"}),
            encoding="utf-8")
        (root / "a1" / "failure.json").write_text(json.dumps(
            {"reason": "the section agent stopped calling tools"}),
            encoding="utf-8")
        runner = ScriptedRunner(self.survey, fail={"candidates": [1]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertIn("The model stopped working on the task. It made no "
                      "tool call in two turns.", lines)
        self.assertIn("The search saved nothing for demography. The run "
                      "saved each approved card.", lines)


class TestTheEndBox(WithPilot):
    stage = "encoded"

    def test_a_skipped_card_is_named_with_its_section(self):
        runner = ScriptedRunner(self.survey, review_skips=("marital",))
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        self.assertIn("ok    1 of 2 variables approved", lines)
        self.assertIn("flag  1 skipped: marital (demography)", lines)
        self.assertIn("opens the review of the cards that wait.",
                      [line.strip() for line in lines])


class TestTheFilesTheRunCannotRead(WithPilot):
    """A damaged saved file stops the run and changes nothing. A new
    search or a new coding would be billable (the mock, 14.5)."""

    stage = "encoded"

    def test_an_unreadable_source_list_stops_before_a_new_search(self):
        path = self.survey / "Work" / "harmonization" / "candidates-dem.json"
        path.write_text("{broken", encoding="utf-8")
        code, lines, runner = self.pilot()
        self.assertEqual(code, 1)
        self.assertEqual(runner.commands, [])
        self.assertIn("The run cannot read the source list of demography.",
                      lines)
        self.assertEqual(path.read_text(encoding="utf-8"), "{broken")
        self.assertTrue(any(line.startswith("To search the demography "
                                            "sources again, move this file")
                            for line in lines))

    def test_a_readable_source_list_goes_on(self):
        # CHANGED (2026-09-25, fix4 round 3): the list had no section_state
        # record. The pilot now searches again for such a list, so the
        # test saves the list through section_state to mean "current".
        save_list(self.survey, "DEM", {"entries": {"age": {}, "marital": {}}})
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertNotIn("--section DEM", " ".join(
            c for c in runner.commands if "candidates" in c))

    def test_unreadable_cards_stop_before_any_new_coding(self):
        cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant_card(cards_dir, done_card("age", "demography"))
        (cards_dir / "age.json").write_text(json.dumps(
            {"variable": "age", "changed": "outside its revision"}),
            encoding="utf-8")
        code, lines, runner = self.pilot()
        self.assertEqual(code, 1)
        self.assertEqual(runner.commands, [])
        self.assertTrue(any(line.startswith("The run cannot read the saved "
                                            "cards in ") for line in lines))
        self.assertIn(theme_plain_stop("the saved cards"), lines)


# ---------------------------------------------------------------------------
# the checker's findings of the whole run (2026-09-25)
# ---------------------------------------------------------------------------

import copy  # noqa: E402

import fidelity  # noqa: E402
import fidelity_fixtures  # noqa: E402
from test_harmonize import plant_readiness  # noqa: E402

# The numbers that engine.card_numbers writes into a new card. They
# carry "stata_agrees": None (engine.py), as every card of a real run
# does before the Stata check. The data is the invented frame of
# fidelity_fixtures.
ENGINE_NUMBERS = fidelity_fixtures.card_numbers()["age"]


class EngineRunner(ScriptedRunner):
    """The variable step writes the numbers of the engine, with
    "stata_agrees": None, exactly as engine.py writes a new card. At
    each Stata check the runner records whether the Stata task of the
    section was still open."""

    def __init__(self, survey: Path, schema: Path, **kwargs) -> None:
        super().__init__(survey, **kwargs)
        self.schema = schema
        self.stata_open: list[bool] = []

    def __call__(self, command: str) -> int:
        tokens = shlex.split(command)
        if Path(tokens[1]).name == "fidelity.py":
            tasks = pilot.progress.Tasks(self.survey, self.schema,
                                         skipped=(),
                                         stale={"sources": {}, "cards": {}})
            self.stata_open += [not done for kind, _, done in tasks.items()
                                if kind == "Stata check"]
        return super().__call__(command)

    def _advance(self, tokens: list[str]) -> None:
        if Path(tokens[1]).name == "variable_agent.py":
            variable = tokens[3]
            code = Path(self._value(tokens, "--candidates")) \
                .stem.removeprefix("candidates-").upper()
            card = fresh_card(variable, LABELS[code])
            card["numbers"] = copy.deepcopy(ENGINE_NUMBERS)
            plant_card(self.cards_dir, card)
            return
        super()._advance(tokens)


class TestTheNullStataStamp(WithPilot):
    """Finding 1: the engine writes "stata_agrees": None into each new
    card. Before the fix the pilot read the key as a Stata result: the
    Stata check never ran, the stop printed a false "Stata differs",
    and the Stata task counted as done."""

    stage = "encoded"

    def run_engine(self, **kwargs):
        runner = EngineRunner(self.survey, self.schema.resolve(), **kwargs)
        code, lines, runner = self.pilot(runner=runner)
        return code, lines, runner

    def test_the_stata_check_starts_and_nothing_differs(self):
        code, lines, runner = self.run_engine()
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.modules(runner).count("fidelity.py"), 1)
        text = "\n".join(lines)
        self.assertNotIn("Stata differs", text)
        self.assertIn("ok    Stata agrees on 2 of 2 cards, "
                      + pilot.progress.count(self.statistics(), "statistic"),
                      lines)

    def test_the_stata_task_stays_open_until_stata_stamps(self):
        code, lines, runner = self.run_engine()
        self.assertEqual(code, 0, lines)
        # At the start of the Stata check the task was open.
        self.assertEqual(runner.stata_open, [True])
        tasks = pilot.progress.Tasks(self.survey, self.schema.resolve(),
                                     skipped=(),
                                     stale={"sources": {}, "cards": {}})
        self.assertEqual(tasks.done(), tasks.total())

    def test_a_failed_stata_check_leaves_the_task_open(self):
        runner = EngineRunner(self.survey, self.schema.resolve(),
                              fail={"fidelity.py": [1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertNotIn("Stata differs", "\n".join(lines))
        # CHANGED (2026-09-25, the whole-run checker): the scripted
        # check writes no Stata log, so the block says that the check
        # stopped before Stata started, and the exit code is dim.
        self.assertIn("The Stata check of demography stopped before Stata "
                      "started.", lines)
        self.assertIn("exit code 1", lines)
        self.assertIn("Stata saved nothing, and the demography cards have "
                      "no Stata result yet.", lines)
        tasks = pilot.progress.Tasks(self.survey, self.schema.resolve(),
                                     skipped=(),
                                     stale={"sources": {}, "cards": {}})
        stata = [done for kind, _, done in tasks.items()
                 if kind == "Stata check"]
        self.assertEqual(stata, [False])
        section = tasks.section("DEM")
        self.assertEqual(section.unstamped, ["age", "marital"])
        self.assertEqual(section.differs, [])

    def statistics(self) -> int:
        cards = [card for card in revisions.load_current(
            self.survey / "Work" / "harmonization" / "cards")]
        return fidelity.statistics_count(cards)

    def test_the_start_line_counts_the_statistics(self):
        """Finding 5: the start line of the Stata check gives the count
        of statistics, from fidelity.statistics_count."""
        code, lines, _ = self.run_engine()
        self.assertEqual(code, 0, lines)
        planned = fidelity.statistics_count(
            [{"numbers": ENGINE_NUMBERS}] * 2)
        self.assertGreater(planned, 0)
        self.assertIn("Now running the Stata check for demography (2 cards, "
                      f"{planned} statistics, free)...", lines)

    def test_a_card_that_cannot_count_leaves_the_number_out(self):
        # The fixture cards of the scripted runner have no engine
        # numbers, so the count is missing. A missing number is left
        # out; it is never invented.
        code, lines, _ = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertIn("Now running the Stata check for demography (2 cards, "
                      "free)...", lines)


class TestTheChecksBeforeThePlan(WithPilot):
    """Finding 2: the three checks of the machine before the plan (the
    mock, screen 1). A failed check stops the run before the plan, and
    a clean machine goes on to the plan."""

    stage = "empty"

    def run_keys(self, answers=("n",)):
        keys = Keyboard(list(answers))
        runner = ScriptedRunner(self.survey)
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                         say=lines.append, spawn=runner)
        return code, lines, runner, keys

    def assert_stopped_before_the_plan(self, code, lines, runner, keys):
        self.assertEqual(code, 1)
        self.assertEqual(keys.prompts, [])
        self.assertEqual(runner.commands, [])
        self.assertNotIn(theme.plain_rule("what runs, in order"), lines)

    def again(self) -> str:
        return (f'  Then run harmonization "{self.survey}" again. Nothing '
                "ran.")

    def test_a_clean_machine_goes_on_to_the_plan(self):
        code, lines, _, keys = self.run_keys()
        self.assertEqual(code, 0)
        self.assertIn(theme.plain_rule("what runs, in order"), lines)
        self.assertEqual(keys.prompts, ["Type yes to start GEO_2024_LFS: "])
        self.assertFalse(any(line.startswith("FAIL") for line in lines))

    def test_no_team_name_stops_before_the_plan(self):
        os.environ["WB_TEAM_NAME"] = ""
        code, lines, runner, keys = self.run_keys()
        self.assert_stopped_before_the_plan(code, lines, runner, keys)
        self.assertEqual(lines, [
            "FAIL  The model connection is not set up on this machine.",
            "  WB_TEAM_NAME is empty. Run harmonization-readiness "
            "--configure.",
            self.again()])

    def test_the_team_name_of_the_settings_file_counts(self):
        # The model steps read the settings file too (gld_settings), so
        # the check does the same.
        os.environ["WB_TEAM_NAME"] = ""
        config = Path(self._tmp.name) / "config.json"
        config.write_text(json.dumps({"WB_TEAM_NAME": "the-file-team"}),
                          encoding="utf-8")
        os.environ["GLD_READINESS_CONFIG"] = str(config)
        code, lines, _, _ = self.run_keys()
        self.assertEqual(code, 0, lines)
        self.assertIn(theme.plain_rule("what runs, in order"), lines)

    def test_no_stata_stops_before_the_plan(self):
        with mock.patch.object(pilot, "_find_stata", lambda: ""):
            code, lines, runner, keys = self.run_keys()
        self.assert_stopped_before_the_plan(code, lines, runner, keys)
        self.assertEqual(lines, [
            "FAIL  Stata was not found on this machine.",
            "  The data preparation and the Stata checks need it.",
            "  Set STATA_EXE with harmonization-readiness --configure.",
            self.again()])

    def test_the_stata_finder_reads_stata_exe(self):
        # The real finder of the readiness tools: STATA_EXE names a
        # program that exists (this Python, in the tests).
        self.assertEqual(pilot._find_stata(), sys.executable)

    def test_readiness_never_run_stops_before_the_plan(self):
        import shutil  # noqa: PLC0415

        shutil.rmtree(self.survey / "Work" / "harmonization-readiness")
        code, lines, runner, keys = self.run_keys()
        self.assert_stopped_before_the_plan(code, lines, runner, keys)
        self.assertEqual(lines, [
            "FAIL  Readiness has not cleared GEO_2024_LFS.",
            "  data-check: never run, doc-review: never run",
            f'  Run harmonization-readiness "{self.survey}" first. Nothing '
            "ran.",
            "  harmonization-prep --force skips this check."])

    def test_readiness_that_did_not_pass_names_the_last_run(self):
        plant_readiness(self.survey, data=None, doc="REVIEW")
        code, lines, runner, keys = self.run_keys()
        self.assert_stopped_before_the_plan(code, lines, runner, keys)
        day = pilot.progress.now_utc()[:10]
        self.assertIn("  data-check: OK", lines)
        self.assertIn(f"  doc-review: the last run on {day} said REVIEW. It "
                      "must say PROCEED.", lines)

    def test_the_readiness_check_waits_for_part_1_only(self):
        import shutil  # noqa: PLC0415

        shutil.rmtree(self.survey)
        build_survey(self.survey.parent, "encoded")
        shutil.rmtree(self.survey / "Work" / "harmonization-readiness"
                      / "metadata")
        code, lines, _, _ = self.run_keys()
        self.assertEqual(code, 0, lines)
        self.assertNotIn("Readiness has not cleared", "\n".join(lines))


class TestTheChecksWaitForTheirWork(WithPilot):
    """A check runs only when its work waits: a survey whose cards
    wait only for the review needs no model and no Stata."""

    stage = "cards"

    def setUp(self):
        super().setUp()
        plant_gate(self.survey, "clear")

    def test_the_review_needs_no_model_and_no_stata(self):
        os.environ["WB_TEAM_NAME"] = ""
        keys = Keyboard(["n"])
        lines: list[str] = []
        with mock.patch.object(pilot, "_find_stata", lambda: ""):
            code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                             say=lines.append,
                             spawn=ScriptedRunner(self.survey))
        self.assertEqual(code, 0, lines)
        self.assertEqual(keys.prompts, [pilot.REVIEW_ONLY_PROMPT])


def plant_source_record(survey: Path, code: str, entries: dict) -> Path:
    """A source list saved through section_state, as the source search
    saves it, with the inputs it records. The prompt fingerprint is an
    old one, so the list is out of date after a code update."""
    inputs = {"prompt": {"sha256": "0" * 64, "size": 1}}
    receipt = section_state.build_receipt(survey, code, "candidates", inputs)
    attempt = section_state.begin(survey, code, "candidates", receipt)
    return section_state.succeed(survey, code, "candidates", attempt,
                                 {"section": code, "entries": entries})


def approved_card(variable: str, section: str, **extra) -> dict:
    card = fx.age_card() if variable == "age" else fx.marital_card()
    card["section"] = section
    card["review"] = {"state": "approved", "history": [],
                      "approved_by": "the tester",
                      "approved_at": "2026-09-20T10:00:00+00:00"}
    card.update(extra)
    return card


class TestTheResumePlanStates(WithPilot):
    """Finding 4: the resume plan gives the order in one line, shows the
    stale and the reopened states on the line of their section, and
    prints its run line with no clock (the mock, screen 3)."""

    stage = "encoded"

    def setUp(self):
        super().setUp()
        plant_gate(self.survey, "clear")
        self.cards = self.survey / "Work" / "harmonization" / "cards"

    def test_the_order_line_and_no_clock(self):
        code, lines, _ = self.pilot(answers=["n"])
        self.assertEqual(code, 0)
        self.assertIn("demography    2 variables to code (billable)", lines)
        self.assertIn("First the run finds the sources of 1 section. Then it "
                      "codes the sections, one at a time.", lines)
        tasks = pilot.progress.Tasks(self.survey, self.schema, skipped=())
        self.assertIn(f"run {tasks.percent()}%, {tasks.done()} of "
                      f"{tasks.total()} tasks", lines)
        plan = lines[:lines.index("Type yes to start GEO_2024_LFS: ")
                     if "Type yes to start GEO_2024_LFS: " in lines
                     else len(lines)]
        for line in plan:
            self.assertNotRegex(line, r"\d+:\d\d:\d\d", line)

    def test_a_found_source_list_says_so(self):
        write_candidates(self.survey, ("DEM",))
        plant_card(self.cards, done_card("age", "demography"))
        code, lines, _ = self.pilot(answers=["n"])
        self.assertEqual(code, 0)
        self.assertIn("demography    1 variable to code (billable), sources "
                      "found", lines)
        self.assertFalse(any(line.startswith("First the run finds")
                             for line in lines))

    def test_a_stale_source_list_is_searched_again(self):
        # marital has no card yet, so the run must code a variable of
        # demography, and the variable step refuses a stale source
        # list. The new search makes the card of age stale too.
        plant_source_record(self.survey, "DEM", {"age": {}, "marital": {}})
        plant_card(self.cards, approved_card("age", "demography"))
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertIn("demography    The source list is out of date after a "
                      "code update.", lines)
        self.assertIn("              The run searches again, then codes 2 "
                      "variables (billable).", lines)
        self.assertEqual(self.modules(runner), [
            "section_agent.py", "variable_agent.py", "variable_agent.py",
            "fidelity.py", "review.py"])
        self.assertIn("--section DEM", runner.commands[0])
        self.assertIn("ok    The survey is complete.", lines)

    def test_a_complete_section_keeps_its_source_list(self):
        # Every variable has an approved card with a Stata result, so
        # nothing reads the source list. A new search would make each
        # card stale, and each new coding is billable.
        plant_source_record(self.survey, "DEM", {"age": {}, "marital": {}})
        plant_card(self.cards, approved_card("age", "demography"))
        plant_card(self.cards, approved_card("marital", "demography"))
        keys = Keyboard(["yes"])
        runner = ScriptedRunner(self.survey)
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                         say=lines.append, spawn=runner)
        self.assertEqual(code, 0)
        self.assertEqual(runner.commands, [])
        self.assertEqual(keys.prompts, [])
        self.assertIn("ok    The survey is complete.", lines)

    def test_a_card_whose_source_list_changed_is_coded_again(self):
        write_candidates(self.survey, ("DEM",))
        candidates = self.survey / "Work" / "harmonization" \
            / "candidates-dem.json"
        payload = {"schema_version": 1,
                   "candidates": {"path": str(candidates),
                                  "sha256": "0" * 64, "size": 1}}
        receipt = {**payload,
                   "input_revision": revisions.fingerprint(payload)}
        plant_card(self.cards, approved_card(
            "age", "demography", provenance={"input_revision": receipt}))
        plant_card(self.cards, approved_card("marital", "demography"))
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        # CHANGED (2026-09-25, fix4): the reason was on the line of the
        # flag. That line was 104 columns on the real survey and wrapped
        # (finding 5c), so the reason prints on its own indented line.
        # The words are the same.
        self.assertIn("demography    1 card must be coded again.", lines)
        self.assertIn("              The questionnaire or the source list "
                      "changed after the run coded it.", lines)
        self.assertIn("              The run codes it again (billable).",
                      lines)
        self.assertIn("Now coding the 1 variable of demography that needs a "
                      "new card, one model session each...", lines)
        self.assertEqual(variables_of(runner), ["age"])
        self.assertEqual(self.modules(runner),
                         ["variable_agent.py", "fidelity.py", "review.py"])

    def test_an_approved_card_with_a_new_flag_comes_back_first(self):
        write_candidates(self.survey, ("DEM",))
        plant_card(self.cards, approved_card("marital", "demography"))
        card = approved_card("age", "demography")
        plant_card(self.cards, card)
        flagged = copy.deepcopy(card)
        flagged["checker"] = {"verdict": "flag", "flags": [
            {"kind": "benchmark", "text": "an invented rate far from the "
                                          "benchmark"}]}
        revisions.save_current(flagged, self.cards)
        seen: list[dict] = []
        cards = self.cards

        class Watch(ScriptedRunner):
            """Records the review of age when the review opens."""

            def __call__(self, command: str) -> int:
                if "review.py" in command:
                    held = {c["variable"]: c
                            for c in revisions.load_current(cards)}
                    seen.append(held["age"]["review"])
                return super().__call__(command)

        code, lines, runner = self.pilot(runner=Watch(self.survey))
        self.assertEqual(code, 0, lines)
        self.assertIn("demography    2 approved, 1 approved card has a new "
                      "benchmark flag", lines)
        self.assertIn("              It comes back first in the review of "
                      "demography (free).", lines)
        self.assertEqual(self.modules(runner), ["review.py"])
        # The run opened the card again before the review: it waits,
        # and the old approval stays in its history (decision 3).
        self.assertEqual(seen[0]["state"], "pending")
        self.assertTrue(any(entry.get("was") == "approved"
                            for entry in seen[0].get("history") or []),
                        seen)

    def test_nothing_stale_changes_nothing(self):
        write_candidates(self.survey, ("DEM",))
        plant_card(self.cards, approved_card("age", "demography"))
        plant_card(self.cards, approved_card("marital", "demography"))
        keys = Keyboard(["yes"])
        runner = ScriptedRunner(self.survey)
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                         say=lines.append, spawn=runner)
        self.assertEqual(code, 0)
        self.assertEqual(keys.prompts, [])
        self.assertEqual(runner.commands, [])
        self.assertIn("ok    The survey is complete.", lines)


class TestTheCriticalSourceLists(WithPilot):
    """Each variable step passes the check of weight and lstatus, and
    that check refuses a stale source list of their sections. So when
    the run codes any variable, a stale source list of survey is
    searched again, even when survey itself is complete."""

    stage = "encoded"
    codes = ("SUR", "DEM")

    def test_a_stale_survey_list_is_searched_when_demography_codes(self):
        plant_gate(self.survey, "clear")
        cards = self.survey / "Work" / "harmonization" / "cards"
        plant_source_record(self.survey, "SUR", {"weight": {}})
        plant_card(cards, done_card("weight", "survey"))
        write_candidates(self.survey, ("DEM",))
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertIn("survey        The source list is out of date after a "
                      "code update.", lines)
        self.assertIn("demography    2 variables to code (billable), sources "
                      "found", lines)
        self.assertIn("--section SUR", runner.commands[0])
        self.assertEqual(variables_of(runner), ["weight", "age", "marital"])

    def test_a_stale_survey_list_stays_when_nothing_codes(self):
        plant_gate(self.survey, "clear")
        cards = self.survey / "Work" / "harmonization" / "cards"
        plant_source_record(self.survey, "SUR", {"weight": {}})
        plant_card(cards, done_card("weight", "survey"))
        write_candidates(self.survey, ("DEM",))
        plant_card(cards, done_card("age", "demography"))
        plant_card(cards, done_card("marital", "demography"))
        code, lines, runner = self.pilot(answers=["yes"])
        self.assertEqual(code, 0, lines)
        self.assertEqual(runner.commands, [])
        self.assertIn("ok    The survey is complete.", lines)


# ---------------------------------------------------------------------------
# the whole-run checker, 2026-09-25: the reasons inside the stop blocks,
# the two live lines of the pilot, and the source line of a section stop
# ---------------------------------------------------------------------------

import stata_exec  # noqa: E402

# An invented Stata log of a Stata check that stopped in the block of
# marital. Only the marker lines and the error lines count.
R198_LOG = """\
. display "GLD_FIDELITY age BEGIN"
GLD_FIDELITY age BEGIN

. display "GLD_FIDELITY marital BEGIN"
GLD_FIDELITY marital BEGIN

. gen byte marital_check = 
invalid syntax
r(198);
"""

# An invented log that ended with no error and no number.
NO_NUMBER_LOG = """\
. display "GLD_FIDELITY age BEGIN"
GLD_FIDELITY age BEGIN

. display "GLD_FIDELITY marital BEGIN"
GLD_FIDELITY marital BEGIN
"""


class StataLogRunner(EngineRunner):
    """The Stata check writes one guarded log (invented text) into the
    scratch folder, as run_guarded does, and exits 1."""

    def __init__(self, survey: Path, schema: Path, log: str,
                 **kwargs) -> None:
        super().__init__(survey, schema, **kwargs)
        self.log = log

    def __call__(self, command: str) -> int:
        if Path(shlex.split(command)[1]).name == "fidelity.py":
            self.commands.append(command)
            scratch = stata_exec.scratch_folder(self.survey)
            scratch.mkdir(parents=True, exist_ok=True)
            (scratch / "guarded_20260925_101512_4821_0.log").write_text(
                self.log, encoding="utf-8")
            return 1
        return super().__call__(command)


class TestTheStataStopReasons(WithPilot):
    """The mock, 14.4: the stop block of a Stata check starts with the
    reason, read from the Stata log of the check. The exit code does
    not show when a reason is found."""

    stage = "encoded"

    def run_with(self, log: str) -> tuple[int, list[str]]:
        runner = StataLogRunner(self.survey, self.schema.resolve(), log)
        code, lines, runner = self.pilot(runner=runner)
        self.runner = runner
        return code, lines

    def test_an_error_in_a_block_names_the_code_and_the_variable(self):
        code, lines = self.run_with(R198_LOG)
        self.assertEqual(code, 1)
        log = str(Path("Work", "harmonization-prep", "stata_scratch",
                       "guarded_20260925_101512_4821_0.log"))
        stop = lines.index(theme_plain_stop(
            "section 1 of 1, demography, Stata check"))
        self.assertEqual(lines[stop + 1:stop + 9], [
            "Stata stopped with error r(198) in the block of marital.",
            "invalid syntax",
            "Stata saved nothing, and the demography cards have no Stata "
            "result yet.",
            "log: " + log,
            "",
            "The Stata code of the marital card must change before this "
            "check can pass.",
            "Keep the log for the fix. The next run starts at this Stata "
            "check.",
            "By hand: " + pilot.progress.by_hand(self.runner.commands[-1])])
        self.assertIn("fidelity.py", self.runner.commands[-1])
        text = "\n".join(lines)
        self.assertNotIn("exit code", text)
        self.assertNotIn("(exit", text)
        # The mock's block has no front-door line: the card must change.
        self.assertNotIn("To try again, run:", text)

    def test_a_log_with_no_result_names_the_variables(self):
        code, lines = self.run_with(NO_NUMBER_LOG)
        self.assertEqual(code, 1)
        self.assertIn("Stata ended, but its log has no result for age and "
                      "marital.", lines)
        self.assertIn("The run did not read the log.", lines)
        self.assertIn("The next run starts at this Stata check.", lines)
        self.assertNotIn("exit code 1", lines)

    def test_a_log_of_an_earlier_check_is_not_read(self):
        # A log that is older than the check is not its log. The block
        # then says that Stata did not start, and the code is dim.
        scratch = stata_exec.scratch_folder(self.survey)
        scratch.mkdir(parents=True, exist_ok=True)
        old = scratch / "guarded_20200101_000000_1_0.log"
        old.write_text(R198_LOG, encoding="utf-8")
        os.utime(old, (1_000_000_000, 1_000_000_000))
        runner = EngineRunner(self.survey, self.schema.resolve(),
                              fail={"fidelity.py": [1]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertIn("The Stata check of demography stopped before Stata "
                      "started.", lines)
        self.assertIn("exit code 1", lines)
        self.assertNotIn("r(198)", "\n".join(lines))


class StopFileRunner(EngineRunner):
    """The Stata check writes its reason with progress.record_stop, as
    a child inside the pilot can, and exits 1."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.stop_files: list[str | None] = []

    def __call__(self, command: str) -> int:
        self.stop_files.append(os.environ.get("GLD_STOP_FILE"))
        if Path(shlex.split(command)[1]).name == "fidelity.py":
            self.commands.append(command)
            self.wrote = pilot.progress.record_stop([
                "The safety check refused the Stata code before Stata "
                "started: a save command. Stata did not run.",
                ("dim", "an invented detail")])
            return 1
        return super().__call__(command)


class TestTheStopFile(WithPilot):
    """GLD_STOP_FILE: a child writes its reason, and the pilot prints
    it as the first lines of the stop block."""

    stage = "encoded"

    def test_the_recorded_reason_leads_the_block_and_the_file_goes(self):
        runner = StopFileRunner(self.survey, self.schema.resolve())
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertTrue(runner.wrote)
        stop = lines.index(theme_plain_stop(
            "section 1 of 1, demography, Stata check"))
        self.assertEqual(lines[stop + 1:stop + 3], [
            "The safety check refused the Stata code before Stata started: "
            "a save command. Stata did not run.",
            "an invented detail"])
        self.assertNotIn("exit code 1", lines)
        # Each child got its own file, outside the survey folder, and
        # the pilot removed each one.
        files = [name for name in runner.stop_files if name]
        self.assertEqual(len(files), len(runner.stop_files))
        for name in files:
            self.assertFalse(Path(name).exists(), name)
            self.assertNotIn(str(self.survey), name)
        self.assertNotIn("GLD_STOP_FILE", os.environ)


class TestTheEncoderStopReasons(WithPilot):
    """The mock, 5.2: the stop block of a questionnaire names the failed
    model call from its receipt, and the saved pages from the saved
    questionnaire file."""

    stage = "prepped"

    def plant(self, receipt: dict) -> Runner:
        folder = self.survey / "Work" / "harmonization" / "question_index"
        folder.mkdir(parents=True)
        document = (self.survey / "GEO_2024_LFS_V01_M" / "Doc"
                    / "Questionnaires" / "GEO_2024_Q_HH.pdf")
        (folder / "geo-2024-q-hh.json").write_text(json.dumps(
            {"document": str(document), "entries": [], "pages": 19,
             "unread_pages": list(range(9, 20))}), encoding="utf-8")
        receipts = (self.survey / "Work" / "harmonization" / "encode"
                    / "receipts.jsonl")

        class Receipt(ScriptedRunner):
            def __call__(inner, command: str) -> int:
                if "GEO_2024_Q_HH.pdf" in command:
                    inner.commands.append(command)
                    receipts.parent.mkdir(parents=True, exist_ok=True)
                    record = dict(receipt, when=pilot.progress.now_utc()
                                  .replace("+00:00", "Z"))
                    with receipts.open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps(record) + "\n")
                    return 1
                return super().__call__(command)

        return Receipt(self.survey)

    def test_a_transport_failure_names_the_pages_and_the_error(self):
        runner = self.plant({"call": 1, "pages_sent": [9, 10, 11, 12],
                             "error": "TimeoutError: the gateway answered "
                                      "503 Service Unavailable"})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        stop = lines.index(theme_plain_stop("part 2 of 4, the "
                                            "questionnaires"))
        self.assertEqual(lines[stop + 1:stop + 6], [
            'The model call for pages 9-12 of "GEO_2024_Q_HH.pdf" failed 3 '
            "times.",
            "The error: the gateway answered 503 Service Unavailable",
            "The run saved pages 1-8. The next run sends pages 9-19 only.",
            "",
            f'To go on, run:  harmonization "{self.survey}"'])
        self.assertNotIn("exit code", "\n".join(lines))

    def test_an_answer_in_the_wrong_form_says_so(self):
        runner = self.plant({"call": 1, "pages_sent": [9, 10, 11, 12],
                             "valid": False,
                             "errors": ["entries[0].page: not an integer"]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertIn('The model answered pages 9-12 of "GEO_2024_Q_HH.pdf" '
                      "twice in a form that the run cannot read.", lines)
        self.assertIn("The error: entries[0].page: not an integer", lines)


Runner = ScriptedRunner


class PrepRunner(ScriptedRunner):
    """The data preparation leaves the files of one cause and exits
    with ``code``. The contents are invented."""

    def __init__(self, survey: Path, plant, code: int = 0) -> None:
        super().__init__(survey)
        self.plant = plant
        self.code = code

    def __call__(self, command: str) -> int:
        if "run_harmonization_prep.py" in command:
            self.commands.append(command)
            prep = self.survey / "Work" / "harmonization-prep"
            prep.mkdir(parents=True, exist_ok=True)
            self.plant(prep)
            return self.code
        return super().__call__(command)


def _classified(prep: Path, **extra) -> None:
    (prep / "dataset-classification.json").write_text(json.dumps(
        {"status": "classified", "datasets": [], **extra}),
        encoding="utf-8")


def _plan(prep: Path, status: str, **extra) -> None:
    _classified(prep)
    (prep / "assembly-plan.json").write_text(json.dumps(
        {"status": status, **extra}), encoding="utf-8")


class TestThePrepStopReasons(WithPilot):
    """The mock, 4.3: part 1 stops when the sections cannot have the
    assembled dataset, and the block names the cause from the reports
    of the data preparation."""

    stage = "empty"

    def stop_lines(self, plant, code: int = 0) -> list[str]:
        runner = PrepRunner(self.survey, plant, code)
        held, lines, _ = self.pilot(runner=runner)
        self.assertEqual(held, 1, lines)
        self.assertEqual(self.modules(runner), ["run_harmonization_prep.py"])
        stop = lines.index(theme_plain_stop("part 1 of 4, prepare the data"))
        return lines[stop + 1:]

    def test_each_cause_has_its_first_lines(self):
        again = ("The next run starts part 1 again and asks each question "
                 "again.")
        front = f'To go on, run:  harmonization "{self.survey}"'
        cases = [
            (lambda prep: None, 0,
             ["You said no to the dataset classification. The sections "
              "need it."]),
            (lambda prep: _classified(prep), 0,
             ["You said no to the search for ID keys and joins.",
              "The sections need the assembled dataset, and the run cannot "
              "build it without the keys."]),
            (lambda prep: _plan(prep, "planned",
                                stata={"status": "declined"}), 0,
             ["You skipped the Stata check run of assembly.do, so the run "
              "has no assembled dataset.", "The sections need it."]),
            (lambda prep: _plan(prep, "keep_not_chosen",
                                stata={"status": "keep_not_chosen",
                                       "stopped_at_step": 1}), 0,
             ["You typed no valid keep rule for step 1. Stata did not save "
              "the assembled dataset."]),
            (lambda prep: _plan(prep, "keep_chosen",
                                stata={"status": "keep_chosen"}), 0,
             ["You skipped the final Stata run. Stata did not save the "
              "assembled dataset."]),
            (lambda prep: _plan(prep, "planned",
                                stata={"status": "no_stata"}), 0,
             ["Stata was not found on this machine. The run wrote "
              "assembly.do and did not run it.",
              "Set STATA_EXE with harmonization-readiness --configure."]),
            (lambda prep: _plan(prep, "stata_failed",
                                errors=["Stata stopped at step 1 with "
                                        "r(459)."]), 1,
             ["Stata stopped while it ran assembly.do. The run has no "
              "assembled dataset.",
              "Stata stopped at step 1 with r(459).",
              "The log is in " + str(Path("Work", "harmonization-prep",
                                          "stata_scratch")) + "."]),
            (lambda prep: _classified(prep, no_relevant_dataset=True), 0,
             ["The dataset classification found no dataset with GLD data, "
              "so the run has nothing to assemble.",
              "The key search did not run. Check the notes in "
              + str(Path("Work", "harmonization-prep",
                         "dataset-classification.md")) + "."]),
        ]
        for plant, code, first in cases:
            with self.subTest(first=first[0]):
                import shutil  # noqa: PLC0415

                shutil.rmtree(self.survey / "Work" / "harmonization-prep",
                              ignore_errors=True)
                lines = self.stop_lines(plant, code)
                self.assertEqual(lines[:len(first) + 3],
                                 first + ["", front, again])
                self.assertNotIn("exit code", "\n".join(lines))

    def test_a_no_at_the_label_gate_names_the_profile(self):
        def plant(prep: Path) -> None:
            (prep / "prep_log.jsonl").write_text(
                json.dumps({"log": "prep"}) + "\n" + json.dumps(
                    {"at": pilot.progress.now_utc().replace("+00:00", "Z"),
                     "kind": "consent", "outcome": "declined",
                     "question": "The variable and categories profile is "
                                 "necessary. A yes builds", "answer": "no",
                     "how": "not confirmed"}) + "\n", encoding="utf-8")

        lines = self.stop_lines(plant)
        self.assertEqual(lines[:5], [
            "A dataset has no variable labels, and you said no to the "
            "profile.",
            "The dataset classification and every later step need the "
            "profile.",
            "",
            f'To go on, run:  harmonization "{self.survey}"',
            "Then answer y to the profile workbook. It is free."])

    def test_a_failure_with_no_named_cause_shows_the_code_in_dim(self):
        lines = self.stop_lines(lambda prep: None, code=1)
        self.assertEqual(lines[:3], [
            "The data preparation stopped with an error, and the assembled "
            "dataset is missing.",
            "The lines above show the step that did not run.",
            "exit code 1"])
        self.assertIn(f'To try again, run:  harmonization "{self.survey}"',
                      lines)

    def test_the_assembled_dataset_lets_the_run_go_on(self):
        runner = PrepRunner(self.survey, lambda prep: plant_prep(
            self.survey), code=1)
        code, lines, _ = self.pilot(runner=runner)
        self.assertNotIn(theme_plain_stop("part 1 of 4, prepare the data"),
                         lines)
        self.assertIn("question_index.py", " ".join(runner.commands))


class TestThePilotLiveRegion(WithPilot):
    """The mock: where the screen shows only the task line, live line 1
    is the run line. The benchmark comparison runs in the pilot, so the
    pilot draws both lines."""

    stage = "encoded"

    def test_the_comparison_draws_the_run_line_above_the_task_line(self):
        stream = _Terminal()
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=AutoKeys(), stream=stream,
                         spawn=ScriptedRunner(self.survey),
                         sweep=lambda *a, **k: {})
        self.assertEqual(code, 0)
        pairs = _LIVE_PAIR.findall(stream.getvalue())
        self.assertTrue(pairs)
        first, second = _ANSI.sub("", pairs[0]).strip().split("\n")
        self.assertRegex(first, r"run \d+% · \d+ of \d+ tasks · 0:00:0\d")
        self.assertIn("comparing the demography cards with the benchmark "
                      "rates", second)
        for pair in pairs:
            for line in _ANSI.sub("", pair).split("\n"):
                self.assertLessEqual(len(line.strip("\r")),
                                     pilot.progress.LIVE_WIDTH)


class TestTheSourcesLineAtTheStop(WithPilot):
    """The mock, screens 8 and 11: the section stop repeats the counts
    of the source list in one dim line, after the Stata line."""

    stage = "encoded"

    def test_the_stop_names_the_sources(self):
        code, lines, _ = self.pilot()
        self.assertEqual(code, 0)
        stop = [number for number, line in enumerate(lines)
                if line.startswith("-- section 1 of 1 done: demography ")][0]
        self.assertEqual(lines[stop + 3],
                         "sources: 2 of 2 in the data, 0 not in the data, "
                         "0 unsure")
        self.assertTrue(lines[stop + 2].startswith("ok    Stata agrees"))


# ---------------------------------------------------------------------------
# the whole-run checker, second pass (2026-09-25)
# ---------------------------------------------------------------------------

import shutil  # noqa: E402

import request_log  # noqa: E402


def save_assembly_path(survey: Path) -> None:
    """The saved dataset that part 1 records in its assembly plan, as
    the real data preparation writes it: the absolute path in "saved"
    and in the final Stata run."""
    plan = survey / "Work" / "harmonization-prep" / "assembly-plan.json"
    report = json.loads(plan.read_text(encoding="utf-8"))
    saved = str(plan.parent / "assembly" / "assembled.dta")
    report["saved"] = saved
    report.setdefault("stata", {})["final_run"] = {"ok": True,
                                                   "saved": saved}
    plan.write_text(json.dumps(report), encoding="utf-8")


class TestAMovedSurveyFolder(WithPilot):
    """The checker copied a finished run state to another path. The
    plan then marked every card stale and offered billable work that
    could not succeed. The run now stops before the plan with the
    sentence of the mock (14.3) and marks no card."""

    stage = "encoded"
    codes = ("SUR", "DEM", "LAB")

    def setUp(self):
        super().setUp()
        save_assembly_path(self.survey)
        write_candidates(self.survey, self.codes)
        plant_gate(self.survey, "clear")
        cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant_card(cards_dir, done_card("weight", "survey"))
        plant_card(cards_dir, done_card("age", "demography"))

    def run_at(self, survey: Path):
        runner = ScriptedRunner(survey)
        keys = Keyboard([])
        lines: list[str] = []
        code = pilot.run(survey, gld_schema=self.schema, ask=keys,
                         say=lines.append, spawn=runner,
                         sweep=lambda *a, **k: {})
        return code, lines, runner, keys

    def test_a_copied_survey_stops_before_the_plan(self):
        moved = Path(self._tmp.name) / "moved" / self.survey.name
        shutil.copytree(self.survey, moved)
        code, lines, runner, keys = self.run_at(moved)
        self.assertEqual(code, 1, lines)
        self.assertEqual(runner.commands, [], "no child ran")
        self.assertEqual(keys.prompts, [], "the run asked nothing")
        self.assertEqual(lines, [
            "FAIL  The saved dataset is not the one that part 1 approved.",
            "  The survey folder moved, or its Work folder came from "
            "another copy of the survey.",
            "  Prepare the data again, or move the folder back. Nothing "
            "ran."])
        # No plan, and no card marked for coding again.
        text = "\n".join(lines)
        self.assertNotIn("plan", text)
        self.assertNotIn("coded again", text)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, text)

    def test_the_same_state_at_its_own_path_plans_normally(self):
        code, lines, runner, keys = self.run_at(self.survey)
        text = "\n".join(lines)
        self.assertNotIn("The saved dataset is not the one", text)
        self.assertIn("GLD HARMONIZATION - GEO_2024_LFS - plan", lines)
        self.assertEqual(keys.prompts[0], "Type yes to start GEO_2024_LFS: ")

    def test_a_plan_with_no_saved_path_is_not_a_move(self):
        # An older assembly plan names no saved dataset. The check
        # marks nothing, and the other checks name any problem.
        moved = Path(self._tmp.name) / "moved" / self.survey.name
        shutil.copytree(self.survey, moved)
        plan = (moved / "Work" / "harmonization-prep"
                / "assembly-plan.json")
        report = json.loads(plan.read_text(encoding="utf-8"))
        report.pop("saved")
        report["stata"].pop("final_run")
        plan.write_text(json.dumps(report), encoding="utf-8")
        code, lines, runner, keys = self.run_at(moved)
        self.assertNotIn("The saved dataset is not the one",
                         "\n".join(lines))
        self.assertIn("GLD HARMONIZATION - GEO_2024_LFS - plan", lines)


class RefusingRunner(ScriptedRunner):
    """A variable step that stops before its first model call, as the
    real step does when it refuses its inputs. It exits 1.

    ``refuse`` maps a variable to its record: None leaves no attempt
    (the step stopped in its checks, before the model session); a text
    leaves a failed attempt with that reason. ``calls`` names the
    variables whose attempt also has a model call in the request log.
    ``stop`` names the variables whose step writes a stop reason
    (progress.record_stop). The reasons are invented."""

    def __init__(self, survey: Path, refuse: dict[str, str | None], *,
                 calls: tuple[str, ...] = (), stop: tuple[str, ...] = (),
                 **kwargs) -> None:
        super().__init__(survey, **kwargs)
        self.refuse = dict(refuse)
        self.calls = set(calls)
        self.stop = set(stop)

    def __call__(self, command: str) -> int:
        tokens = shlex.split(command)
        variable = tokens[3] if len(tokens) > 3 else ""
        if (Path(tokens[1]).name != "variable_agent.py"
                or variable not in self.refuse):
            return super().__call__(command)
        self.commands.append(command)
        if variable in self.stop:
            pilot.progress.record_stop(["The step wrote its own reason."])
        reason = self.refuse[variable]
        if reason is not None:
            attempt = revisions.begin(self.cards_dir, variable)
            if variable in self.calls:
                request_log.RequestLog(
                    self.survey, step="variable", variable=variable,
                    attempt_id=attempt["attempt_id"]).write(
                    {"request_no": 1, "status": "error",
                     "error_type": "APIConnectionError"})
            revisions.fail(self.cards_dir, attempt, {
                "variable": variable, "section": "setup",
                "review": {"state": "failed", "history": [],
                           "approved_by": None, "approved_at": None},
                "reason": reason})
        return 1


MOVED_REASON = ("the variable run could not finish: ValueError: the "
                "approved assembly receipt names a different saved "
                "dataset")
SIGN_IN_REASON = ("the variable run could not finish: CompanyAuthError: "
                  "the sign-in failed")


class TestARefusalBeforeAModelCall(WithPilot):
    """The rule of the mock (19.2 item 8): never rerun a refusal that
    came before a model call. Such a refusal does not count toward the
    outage stop. The run stops with the reason, because each later
    variable would stop for the same reason."""

    stage = "encoded"

    def test_a_step_that_began_no_attempt_is_not_tried_again(self):
        runner = RefusingRunner(self.survey, {"age": None})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertEqual(variables_of(runner), ["age"])
        self.assertIn(theme_plain_stop("section 1 of 1, demography"),
                      lines)
        self.assertIn("age has no card. The step stopped before it called "
                      "the model.", lines)
        # The fixture's source list has no section-agent record, so the
        # pilot finds no sentence of 14.3 and says how to see the reason.
        self.assertIn("The run did not find the reason. Run the step of "
                      "age by hand to see it.", lines)
        self.assertIn("The run saved each approved card.", lines)
        self.assertIn(f'To go on, run:  harmonization "{self.survey}"',
                      lines)
        self.assertTrue(any(line.startswith("By hand: ")
                            and "variable_agent.py" in line
                            for line in lines))
        text = "\n".join(lines)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, text)
        self.assertNotIn("once more", text)

    def test_an_input_reason_with_no_model_call_stops_with_its_sentence(self):
        runner = RefusingRunner(self.survey, {"age": MOVED_REASON})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertEqual(variables_of(runner), ["age"])
        # CHANGED (2026-09-25, fix4 round 2): the three sentences were one
        # line of 177 columns. A stop line now fits 99 columns, so each
        # sentence prints on its own line. The words are the same.
        for sentence in pilot.MOVED_LINES:
            self.assertIn(sentence, lines)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, "\n".join(lines))

    def test_a_refusal_of_the_second_try_stops_too(self):
        # Try 1 reached the model and failed; try 2 refused its inputs.
        class Runner(RefusingRunner):
            def __call__(inner, command: str) -> int:
                if " age " in command and not inner.commands_of("age"):
                    inner.commands.append(command)
                    inner._fail_attempt(command, 1)
                    return 1
                return super().__call__(command)

            def commands_of(inner, variable: str) -> list[str]:
                return [c for c in inner.commands if f" {variable} " in c]

        runner = Runner(self.survey, {"age": MOVED_REASON})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertEqual(variables_of(runner), ["age", "age"])
        # CHANGED (2026-09-25, fix4 round 2): the three sentences were one
        # line of 177 columns. A stop line now fits 99 columns, so each
        # sentence prints on its own line. The words are the same.
        for sentence in pilot.MOVED_LINES:
            self.assertIn(sentence, lines)

    def test_an_input_reason_after_a_model_call_is_a_model_failure(self):
        # The request log holds a model call of the attempt, so the
        # step reached the model: the rerun applies.
        runner = RefusingRunner(self.survey, {"age": MOVED_REASON},
                                calls=("age",))
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        self.assertEqual(variables_of(runner), ["age", "age", "marital"])
        self.assertIn("no card: age", lines)

    def test_a_failed_sign_in_is_a_model_failure(self):
        # A failed sign-in at the World Bank gateway leaves an attempt
        # with no model call. Its reason is not an input reason, so the
        # rerun and the outage stop apply.
        runner = RefusingRunner(self.survey, {"age": SIGN_IN_REASON,
                                              "marital": SIGN_IN_REASON})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertEqual(variables_of(runner),
                         ["age", "age", "marital", "marital"])
        self.assertIn(pilot.OUTAGE_SENTENCE, lines)

    def test_a_stop_reason_that_the_step_wrote_stops_the_run(self):
        runner = RefusingRunner(self.survey, {"age": None}, stop=("age",))
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertEqual(variables_of(runner), ["age"])
        stop = lines.index(theme_plain_stop("section 1 of 1, demography"))
        self.assertEqual(lines[stop + 1], "The step wrote its own reason.")
        self.assertNotIn("The step stopped before it called the model",
                         "\n".join(lines))

    def test_the_t_key_does_not_retry_a_refusal(self):
        # marital fails twice with a model failure, and the person
        # types t at the section stop. The new try refuses before a
        # model call: the pilot runs it once and stops with the reason.
        class Runner(RefusingRunner):
            def __call__(inner, command: str) -> int:
                held = [c for c in inner.commands if " marital " in c]
                if " marital " in command and len(held) < 2:
                    inner.commands.append(command)
                    inner._fail_attempt(command, 1)
                    return 1
                return super().__call__(command)

        runner = Runner(self.survey, {"marital": MOVED_REASON})
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=AutoKeys(stops=["t"]), say=lines.append,
                         spawn=runner, sweep=lambda *a, **k: {})
        self.assertEqual(code, 1, lines)
        self.assertEqual(variables_of(runner),
                         ["age", "marital", "marital", "marital"])
        # CHANGED (2026-09-25, fix4 round 2): the three sentences were one
        # line of 177 columns. A stop line now fits 99 columns, so each
        # sentence prints on its own line. The words are the same.
        for sentence in pilot.MOVED_LINES:
            self.assertIn(sentence, lines)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, "\n".join(lines))


class TestTheTryStart(WithPilot):
    """The pilot sets GLD_TRY_STARTED before try 1 of a variable and
    keeps it for try 2, so the line of the last try gives the time of
    the whole variable, with the load of the survey data in try 1."""

    stage = "encoded"

    def test_both_tries_share_the_start_of_try_1(self):
        import child_screen  # noqa: PLC0415

        seen: list[tuple[str, str | None, float]] = []

        class Runner(ScriptedRunner):
            def __call__(inner, command: str) -> int:
                if "variable_agent.py" in command:
                    moment = time.time()
                    started = child_screen.try_started()
                    seen.append((shlex.split(command)[3],
                                 os.environ.get("GLD_TRY_STARTED"),
                                 moment - started.timestamp()
                                 if started else -1.0))
                    if " marital " in command and len(
                            [s for s in seen if s[0] == "marital"]) == 1:
                        # Try 1 takes a while, as the load of the survey
                        # data does.
                        time.sleep(1.2)
                else:
                    self.assertIsNone(
                        os.environ.get("GLD_TRY_STARTED"), command)
                return super().__call__(command)

        runner = Runner(self.survey, fail={" marital ": [1]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        marital = [row for row in seen if row[0] == "marital"]
        self.assertEqual(len(marital), 2)
        self.assertIsNotNone(marital[0][1])
        self.assertEqual(marital[0][1], marital[1][1],
                         "try 2 keeps the start of try 1")
        # At the start of try 2 the time of the variable already holds
        # the whole of try 1.
        self.assertGreaterEqual(marital[1][2], 1.2)
        self.assertNotIn("GLD_TRY_STARTED", os.environ)

    def test_each_variable_gets_a_start(self):
        starts: list[str | None] = []

        class Runner(ScriptedRunner):
            def __call__(inner, command: str) -> int:
                if "variable_agent.py" in command:
                    starts.append(os.environ.get("GLD_TRY_STARTED"))
                return super().__call__(command)

        code, lines, _ = self.pilot(runner=Runner(self.survey))
        self.assertEqual(code, 0, lines)
        self.assertEqual(len(starts), 2)
        self.assertTrue(all(starts))


class TestOneBlankLineBeforeTheStopRule(WithPilot):
    """The mock (15 and 16): one blank line comes before the stop rule.

    CHANGED (2026-09-25, the whole-run checker, second pass): before,
    the stop rule came after two blank lines."""

    stage = "encoded"

    def blank_lines_before(self, lines: list[str], rule: str) -> int:
        at = lines.index(rule)
        count = 0
        while at - count - 1 >= 0 and lines[at - count - 1] == "":
            count += 1
        return count

    def test_a_failed_step(self):
        runner = ScriptedRunner(self.survey, fail={"candidates": [2]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        rule = theme_plain_stop("section 1 of 1, demography, source search")
        self.assertEqual(self.blank_lines_before(lines, rule), 1)

    def test_a_ctrl_c(self):
        runner = ScriptedRunner(self.survey, fail={" marital ": [130]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 130)
        head = "-- FAIL stopped by you (Ctrl-C) "
        rule = head + "-" * (68 - len(head))
        self.assertEqual(self.blank_lines_before(lines, rule), 1)


class TestCtrlCKeepsTheLiveLines(WithPilot):
    """The mock (15): after a Ctrl-C the live lines stay on the screen,
    then one blank line, then the stop rule. The comparison with the
    benchmark rates runs in the pilot, so the pilot draws its lines."""

    stage = "encoded"

    def test_the_task_line_stays_after_a_ctrl_c(self):
        def sweep(*_args, **_kwargs):
            raise KeyboardInterrupt

        stream = _Terminal()
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=AutoKeys(), stream=stream,
                         spawn=ScriptedRunner(self.survey), sweep=sweep)
        self.assertEqual(code, 130)
        out = stream.getvalue()
        rule_at = out.index("stopped by you")
        before = out[:rule_at]
        # The last draw of the live lines is not erased: no move up and
        # no clear after it.
        last_draw = before.rindex("\r\x1b[J")
        tail = before[last_draw:]
        self.assertNotIn("\x1b[1A", tail)
        self.assertNotIn("\x1b[K", tail)
        shown = _ANSI.sub("", tail).split("\n")
        self.assertIn("comparing the demography cards with the benchmark "
                      "rates", shown[1])
        # The task line ends, one blank line follows, then the rule.
        self.assertEqual(shown[2], "", shown)
        self.assertTrue(shown[3].startswith("── "), shown)


class ChatRunner(ScriptedRunner):
    """Writes a marker line where the prep agent chat opens, so a test
    sees what the screen printed before the chat. ``chat_code`` is the
    exit code of the chat."""

    def __init__(self, survey: Path, lines: list[str],
                 chat_code: int = 0) -> None:
        super().__init__(survey)
        self.lines = lines
        self.chat_code = chat_code

    def __call__(self, command: str) -> int:
        if "--chat-only" in shlex.split(command):
            self.commands.append(command)
            self.lines.append("<the prep agent chat>")
            return self.chat_code
        return super().__call__(command)


class TestThePrepAgentPause(WithPilot):
    """The mock, 4.1 and decision 25: the data preparation runs with no
    chat. At the end of part 1 the run waits at [Enter] go on and [a]
    open the prep agent first. The agent opens only on a, after the two
    warnings and the instruction."""

    stage = "empty"

    WARNING = ("The prep agent is billable, and some of its answers send "
               "data values.")
    PROMPT = ("Press Enter to go on to the questionnaires, or type a to "
              "open the prep agent first: ")
    AFTER_A = [
        "Some answers send data values, for example a preview of rows. "
        "Each change asks for its own yes.",
        "Answers can send report text, up to 40,000 characters for each "
        "file.",
        "Ask about the datasets, the keys or the joins.",
        "Type exit to go on to the questionnaires."]

    def run_with(self, keys, chat_code: int = 0):
        lines: list[str] = []
        runner = ChatRunner(self.survey, lines, chat_code)
        code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                         say=lines.append, spawn=runner,
                         sweep=lambda *a, **k: {})
        return code, lines, runner

    def prep_commands(self, runner) -> list[list[str]]:
        return [shlex.split(c) for c in runner.commands
                if "run_harmonization_prep.py" in c]

    def test_the_data_preparation_runs_with_no_chat(self):
        code, lines, runner = self.run_with(AutoKeys())
        self.assertEqual(code, 0)
        first = self.prep_commands(runner)[0]
        self.assertIn("--no-chat", first)
        self.assertNotIn("--chat-only", first)

    def test_enter_goes_on_with_no_chat(self):
        keys = AutoKeys()
        code, lines, runner = self.run_with(keys)
        self.assertEqual(code, 0)
        self.assertIn(self.PROMPT, keys.prompts)
        at = lines.index(self.WARNING)
        self.assertEqual(lines[at + 1], "It can explain or change the keys "
                                        "and the joins.")
        self.assertNotIn("<the prep agent chat>", lines)
        self.assertEqual(len(self.prep_commands(runner)), 1)
        for text in self.AFTER_A:
            self.assertNotIn(text, lines)
        # The run went on to part 2 after the pause.
        self.assertIn("question_index.py", " ".join(runner.commands))
        self.assertGreater(
            lines.index(theme.plain_rule("part 2 of 4: the "
                                         "questionnaires")), at)

    def test_a_prints_the_warnings_then_opens_the_chat_then_goes_on(self):
        keys = AutoKeys(stops=["a"])
        code, lines, runner = self.run_with(keys)
        self.assertEqual(code, 0)
        chat = lines.index("<the prep agent chat>")
        self.assertEqual(lines[chat - len(self.AFTER_A):chat], self.AFTER_A)
        prep = self.prep_commands(runner)
        self.assertEqual(len(prep), 2)
        self.assertIn("--chat-only", prep[1])
        self.assertNotIn("--no-chat", prep[1])
        # After the chat the run goes on to part 2.
        modules = self.modules(runner)
        self.assertEqual(modules[:3], ["run_harmonization_prep.py",
                                       "run_harmonization_prep.py",
                                       "question_index.py"])
        self.assertIn("ok    The survey is complete.", lines)

    def test_the_end_of_input_goes_on_with_no_chat(self):
        # The consent, then the end of input at the pause.
        keys = Keyboard(["yes"])
        code, lines, runner = self.run_with(keys)
        self.assertIn(self.PROMPT, keys.prompts)
        self.assertNotIn("<the prep agent chat>", lines)
        self.assertEqual(len(self.prep_commands(runner)), 1)
        self.assertIn(theme.plain_rule("part 2 of 4: the questionnaires"),
                      lines)

    def test_another_key_names_the_keys_and_asks_again(self):
        keys = AutoKeys(stops=["x", ""])
        code, lines, runner = self.run_with(keys)
        self.assertEqual(code, 0)
        self.assertEqual(keys.prompts.count(self.PROMPT), 2)
        self.assertIn("Press Enter to go on to the questionnaires, or type "
                      "a to open the prep agent first.", lines)
        self.assertNotIn("<the prep agent chat>", lines)

    def test_a_chat_that_ends_with_an_error_lets_the_run_go_on(self):
        code, lines, runner = self.run_with(AutoKeys(stops=["a"]),
                                            chat_code=1)
        self.assertEqual(code, 0)
        self.assertIn("The prep agent ended with exit code 1.", lines)
        self.assertIn("question_index.py", " ".join(runner.commands))

    def test_ctrl_c_in_the_chat_stops_the_run(self):
        code, lines, runner = self.run_with(AutoKeys(stops=["a"]),
                                            chat_code=130)
        self.assertEqual(code, 130)
        self.assertIn("You stopped the run while it had the prep agent "
                      "open.", lines)
        self.assertIn("Part 1 is done. The next run starts after part 1.",
                      lines)
        self.assertNotIn("question_index.py", " ".join(runner.commands))

    def test_the_styled_pause_has_the_key_row_and_the_yellow_warning(self):
        stream = _Terminal()
        keys = AutoKeys(stops=["a"])
        runner = ChatRunner(self.survey, [])
        code = pilot.run(self.survey, gld_schema=self.schema, ask=keys,
                         stream=stream, spawn=runner,
                         sweep=lambda *a, **k: {})
        self.assertEqual(code, 0)
        out = stream.getvalue()
        self.assertIn(theme.paint("y", self.WARNING), out)
        self.assertIn("\x1b[1m[Enter]\x1b[0m go on to the questionnaires   "
                      "\x1b[1m[a]\x1b[0m open the prep agent first", out)
        self.assertIn(theme.paint("y", "Answers can send report text, up to "
                                       "40,000 characters for each file."),
                      out)
        self.assertTrue(any(is_stop_prompt(p) and "Press Enter" not in p
                            for p in keys.prompts), keys.prompts)


class TestNoPrepAgentPauseAfterPartOne(WithPilot):
    """A run that starts after part 1 does not pause for the prep
    agent: the pause belongs to the run that prepared the data."""

    stage = "prepped"

    def test_a_prepared_survey_has_no_pause(self):
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0)
        self.assertNotIn(TestThePrepAgentPause.WARNING, lines)
        self.assertNotIn("run_harmonization_prep.py",
                         " ".join(runner.commands))


# ---------------------------------------------------------------------------
# fix4 (2026-09-25): the stale paths of the last check
# ---------------------------------------------------------------------------


def card_receipt(candidates: Path) -> dict:
    """The input record of a card that read ``candidates`` now: the
    real fingerprint of the file, as the variable step records it."""
    import execution_context
    payload = {"schema_version": 1,
               "candidates": {"path": str(candidates),
                              **execution_context.file_fingerprint(
                                  candidates)}}
    return {**payload, "input_revision": revisions.fingerprint(payload)}


class TestASourceListSavedAgain(WithPilot):
    """Finding 1 of the last check: a source list that a person or a
    tool saved again with the same content does not make its cards
    stale. A real change of the content still does."""

    stage = "encoded"

    def setUp(self):
        super().setUp()
        plant_gate(self.survey, "clear")
        self.cards = self.survey / "Work" / "harmonization" / "cards"
        write_candidates(self.survey, ("DEM",))
        self.candidates = (self.survey / "Work" / "harmonization"
                           / "candidates-dem.json")
        receipt = card_receipt(self.candidates)
        for name in ("age", "marital"):
            card = approved_card(name, "demography",
                                 provenance={"input_revision": receipt})
            card.setdefault("numbers", {})["stata_agrees"] = True
            plant_card(self.cards, card)

    def resave(self, change: bool = False) -> None:
        held = json.loads(self.candidates.read_text(encoding="utf-8"))
        if change:
            held["entries"]["age"] = {"reason": "a new source"}
        self.candidates.write_text(json.dumps(held, indent=4,
                                              sort_keys=True),
                                   encoding="utf-8")

    def test_the_same_content_with_a_new_indent_keeps_the_cards(self):
        self.resave()
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        text = "\n".join(lines)
        self.assertNotIn("must be coded again", text)
        self.assertEqual(variables_of(runner), [])

    def test_a_changed_content_codes_the_cards_again(self):
        # CHANGED (2026-09-25, fix4 round 3): the content changed by a
        # write with no record. The planted list now has a record, so such
        # a write is a hand edit, and a hand edit stops before the plan
        # (TestASourceListChangedOutsideTheRun). A real change of the
        # content comes from a new search, so the test saves the new
        # content through section_state.
        held = json.loads(self.candidates.read_text(encoding="utf-8"))
        held["entries"]["age"] = {"reason": "a new source"}
        save_list(self.survey, "DEM", held)
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertIn("demography    2 cards must be coded again.", lines)
        self.assertEqual(variables_of(runner), ["age", "marital"])


class TestASourceListChangedOutsideTheRun(WithPilot):
    """Finding 1 and 4 of the last check: a source list that changed
    outside the run stops the run before the plan, with the block of
    the mock (14.5). Nothing runs."""

    stage = "encoded"

    def setUp(self):
        super().setUp()
        plant_gate(self.survey, "clear")
        self.path = plant_source_record(self.survey, "DEM",
                                        {"age": {}, "marital": {}})

    def test_a_hand_edit_stops_before_the_plan(self):
        held = json.loads(self.path.read_text(encoding="utf-8"))
        held["entries"]["age"] = {"reason": "a hand edit"}
        self.path.write_text(json.dumps(held), encoding="utf-8")
        code, lines, runner = self.pilot()
        self.assertEqual(code, 1, lines)
        self.assertEqual(runner.commands, [])
        self.assertFalse(any("· plan" in line or "- plan" in line
                             for line in lines), lines)
        stop = lines.index(theme_plain_stop("section 1 of 1, demography"))
        where = os.path.join("Work", "harmonization")
        self.assertEqual(lines[stop + 1:stop + 4], [
            "The source list of demography changed outside the run.",
            os.path.join(where, "candidates-dem.json"),
            "Nothing changed."])
        self.assertIn(f"To search the demography sources again, move this "
                      f"file out of {where}.", lines)
        self.assertIn(f'Then run:  harmonization "{self.survey}"', lines)
        self.assertIn("The new search is billable.", lines)
        text = "\n".join(lines)
        for word in ("section state", "artifact", "candidates artifact"):
            self.assertNotIn(word, text)

    def test_the_same_content_saved_again_does_not_stop(self):
        held = json.loads(self.path.read_text(encoding="utf-8"))
        self.path.write_text(json.dumps(held, indent=1), encoding="utf-8")
        code, lines, _ = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertNotIn("changed outside the run", "\n".join(lines))


class SavedThenFailedRunner(ScriptedRunner):
    """The source search of demography saves its list through
    section_state, as the real step does, and then exits 1, as the real
    step does when the check of weight and lstatus fails after the
    save. ``save`` False exits 1 with no save."""

    def __init__(self, survey: Path, *, save: bool = True, **kwargs):
        super().__init__(survey, **kwargs)
        self.save = save

    def __call__(self, command: str) -> int:
        tokens = shlex.split(command)
        if (Path(tokens[1]).name == "section_agent.py"
                and tokens[3] == "candidates"):
            self.commands.append(command)
            if self.save:
                plant_source_record(self.survey, "DEM",
                                    {v: {} for v in VARS["DEM"]})
            return 1
        return super().__call__(command)


class TestASearchThatSavedItsList(WithPilot):
    """Finding 3 of the last check: a search that saved its source list
    in this try is a finished search, even when the step exits 1 after
    the save. The run goes on, and it never says "saved nothing"."""

    stage = "encoded"

    def test_the_run_goes_on_after_a_saved_list(self):
        plant_gate(self.survey, "clear")
        runner = SavedThenFailedRunner(self.survey)
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        text = "\n".join(lines)
        self.assertNotIn("saved nothing", text)
        self.assertNotIn("exit code 1", text)
        self.assertEqual(variables_of(runner), ["age", "marital"])

    def test_a_search_that_saved_nothing_still_stops(self):
        plant_gate(self.survey, "clear")
        runner = SavedThenFailedRunner(self.survey, save=False)
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertIn("The search saved nothing for demography. The run "
                      "saved each approved card.", lines)
        self.assertEqual(variables_of(runner), [])


class TestTheStataCheckLine(WithPilot):
    """Finding 5a of the last check: one blank line comes before the
    start line of the Stata check (the mock, screen 7), and never two."""

    stage = "encoded"

    def setUp(self):
        super().setUp()
        plant_gate(self.survey, "clear")
        write_candidates(self.survey, ("DEM",))

    def start(self, lines: list[str]) -> int:
        return next(i for i, line in enumerate(lines)
                    if line.startswith("Now running the Stata check"))

    def test_a_blank_line_after_the_variables(self):
        code, lines, _ = self.pilot()
        self.assertEqual(code, 0, lines)
        at = self.start(lines)
        self.assertEqual("", lines[at - 1])
        self.assertNotEqual("", lines[at - 2])

    def test_one_blank_line_when_no_variable_was_coded(self):
        cards = self.survey / "Work" / "harmonization" / "cards"
        for name in VARS["DEM"]:
            plant_card(cards, fresh_card(name, "demography"))
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertEqual(variables_of(runner), [])
        at = self.start(lines)
        self.assertEqual("", lines[at - 1])
        self.assertNotEqual("", lines[at - 2])


class TestNoTokenCountWithNoRecord(WithPilot):
    """Finding 8 of the last check: a run with no request-log record
    prints no token count, on no run line and in no stop block."""

    stage = "encoded"

    def test_a_run_and_its_stop_show_no_tokens(self):
        plant_gate(self.survey, "clear")
        write_candidates(self.survey, ("DEM",))
        runner = RefusingRunner(self.survey, {"marital": None},
                                stop=("marital",))
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertFalse((self.survey / "Work" / "harmonization"
                          / "request-log").exists())
        run_lines = [line for line in lines if line.startswith("run ")]
        self.assertTrue(run_lines, lines)
        stop = lines.index(theme_plain_stop("section 1 of 1, demography"))
        self.assertIn("The step wrote its own reason.", lines[stop:])
        for line in run_lines + lines[stop:]:
            self.assertNotIn("tokens", line)


# ---------------------------------------------------------------------------
# fix4 round 2 (2026-09-25): a blocked workbook, a stop with a kept card,
# the width of the stop lines, and one gate line per run
# ---------------------------------------------------------------------------


EXCEL_LINES = ["The label workbook geo_2024_lfs_raw_harmonizer_workbook.xlsx "
               "could not be read. It may be open in Excel.",
               "Close it, then run the same command again."]


def save_current_list(survey: Path, code: str) -> Path:
    """A source list saved through section_state with inputs that stay
    current, as a real search leaves it."""
    receipt = section_state.build_receipt(survey, code, "candidates", {})
    attempt = section_state.begin(survey, code, "candidates", receipt)
    return section_state.succeed(survey, code, "candidates", attempt,
                                 {"section": code,
                                  "entries": {v: {} for v in VARS[code]}})


class LockedWorkbookRunner(ScriptedRunner):
    """The source search refuses in its preflight while ``locked`` holds
    its section code: the label workbook is open in Excel. The runner
    records the refusal with the real helper of section_agent, writes
    the Excel lines to the stop file and exits 1, as the real step does.
    Otherwise the search saves its list through section_state."""

    def __init__(self, survey: Path, locked: set[str], **kwargs):
        super().__init__(survey, **kwargs)
        self.locked = set(locked)

    def __call__(self, command: str) -> int:
        tokens = shlex.split(command)
        if (Path(tokens[1]).name == "section_agent.py"
                and tokens[3] == "candidates"):
            import section_agent
            self.commands.append(command)
            code = self._value(tokens, "--section")
            if code in self.locked:
                section_agent._retire_preflight_failure(
                    self.survey, code, "candidates",
                    "the candidates preflight failed: workbook label "
                    "metadata is blocked; resolve its reported issues. "
                    "Nothing was written.")
                pilot.progress.record_stop(EXCEL_LINES)
                return 1
            save_current_list(self.survey, code)
            return 0
        return super().__call__(command)


class TestABlockedWorkbookDuringANewSearch(WithPilot):
    """Round 2, blocking defect: a label workbook that is open in Excel
    during a new source search kept the run in a loop. The failed
    preflight now keeps the saved list current, and the next run
    searches again after the workbook is closed."""

    stage = "encoded"
    codes = ("SUR", "LAB")

    def setUp(self):
        super().setUp()
        # Saved lists whose inputs changed after the search (the old
        # prompt of plant_source_record stands in for the changed
        # questionnaire), and a check of weight and lstatus that was
        # clear for them.
        plant_source_record(self.survey, "SUR", {"weight": {}})
        plant_source_record(self.survey, "LAB", {"lstatus": {}})
        plant_gate(self.survey, "clear", current=True)

    def test_run_1_stops_with_excel_and_run_2_searches_again(self):
        runner = LockedWorkbookRunner(self.survey, {"SUR"})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        stop = lines.index(theme_plain_stop(
            "section 1 of 2, survey, source search"))
        block = lines[stop:]
        self.assertIn("It may be open in Excel.", block)
        self.assertIn("Close it, then run the same command again.", block)
        self.assertIn("The run keeps the source list of the earlier search "
                      "of survey.", block)
        # The saved list is still the current one.
        status = section_state.current_status(self.survey, "SUR",
                                              "candidates")
        self.assertEqual("succeeded", status["status"])
        self.assertIsNotNone(section_state.load_current(
            self.survey, "SUR", "candidates"))

        # Run 2: the workbook is closed. The run searches survey again,
        # passes the check of weight and lstatus and codes the variables.
        runner = LockedWorkbookRunner(self.survey, set())
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        text = "\n".join(lines)
        self.assertNotIn("found in an earlier run", text)
        self.assertNotIn("needs the source search of survey first", text)
        searched = [shlex.split(c)[shlex.split(c).index("--section") + 1]
                    for c in runner.commands if " candidates " in c]
        self.assertEqual(["SUR", "LAB"], searched)
        self.assertEqual(variables_of(runner), ["weight", "lstatus"])

    def test_a_list_whose_last_search_failed_is_searched_again(self):
        """The state that the old code left: the failed preflight retired
        the list. The run searches again and never says "found in an
        earlier run" for it."""
        save_current_list(self.survey, "SUR")
        save_current_list(self.survey, "LAB")
        receipt = section_state.build_receipt(
            self.survey, "SUR", "candidates",
            {"preflight_failure": {"reason": "an invented reason"}})
        attempt = section_state.begin(self.survey, "SUR", "candidates",
                                      receipt)
        section_state.fail(self.survey, "SUR", "candidates", attempt,
                           "an invented reason")
        runner = LockedWorkbookRunner(self.survey, set())
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        self.assertIn("survey        ⚑ The last source search did not "
                      "finish. The saved list is not current."
                      .replace("⚑ ", ""), lines)
        text = "\n".join(lines)
        self.assertNotIn("survey sources: 1 of 1 in the data, 0 not in the "
                         "data, 0 unsure, found in an earlier run", text)
        self.assertIn("labor sources: 1 of 1 in the data, 0 not in the "
                      "data, 0 unsure, found in an earlier run", text)
        searched = [c for c in runner.commands if " candidates " in c]
        self.assertEqual(1, len(searched))
        self.assertIn("--section SUR", searched[0])


class TestTheStopOfAKeptCard(WithPilot):
    """Round 2, item 2: a step that stops before its first model call
    keeps a current card, so the stop does not say "has no card"."""

    stage = "encoded"

    def test_a_current_card_is_named_as_kept(self):
        plant_gate(self.survey, "clear")
        write_candidates(self.survey, ("DEM",))
        cards = self.survey / "Work" / "harmonization" / "cards"
        plant_card(cards, done_card("age", "demography"))
        stale = {"schema_version": 1,
                 "candidates": {"path": str(self.survey / "x.json"),
                                "sha256": "0" * 64, "size": 1}}
        receipt = {**stale, "input_revision": revisions.fingerprint(stale)}
        card = done_card("marital", "demography")
        card["provenance"] = {"input_revision": receipt}
        plant_card(cards, card)
        runner = RefusingRunner(self.survey, {"marital": None})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertIn("The step of marital stopped before it called the "
                      "model. The saved card stays.", lines)
        self.assertNotIn("marital has no card.", "\n".join(lines))

    def test_a_variable_with_no_card_still_says_so(self):
        plant_gate(self.survey, "clear")
        write_candidates(self.survey, ("DEM",))
        runner = RefusingRunner(self.survey, {"age": None})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 1, lines)
        self.assertIn("age has no card. The step stopped before it called "
                      "the model.", lines)


class TestTheWidthOfTheStopLines(WithPilot):
    """Round 2, item 3: each line of a stop block fits 99 columns."""

    stage = "encoded"
    codes = ("SUR", "LAB")

    def test_the_excel_stop_fits_99_columns(self):
        plant_source_record(self.survey, "SUR", {"weight": {}})
        plant_source_record(self.survey, "LAB", {"lstatus": {}})
        plant_gate(self.survey, "clear", current=True)
        long_lines = [EXCEL_LINES[0].replace(
            "geo_2024_lfs_raw", "geo_2024_lfs_raw_with_a_longer_stub"),
            EXCEL_LINES[1]]

        class Runner(LockedWorkbookRunner):
            def __call__(inner, command):
                held = super().__call__(command)
                if held == 1:
                    pilot.progress.record_stop(long_lines)
                return held

        code, lines, _ = self.pilot(runner=Runner(self.survey, {"SUR"}))
        self.assertEqual(code, 1, lines)
        stop = next(i for i, line in enumerate(lines)
                    if "stopped: section 1 of 2" in line)
        block = [line for line in lines[stop + 1:]
                 if not line.startswith(("By hand:", "To try again, run:"))]
        for line in block:
            # The plain lines carry no indent; the styled form adds 2.
            self.assertLessEqual(len(line) + 2, 99, line)
        self.assertIn("It may be open in Excel.", block)


class TestOneGateLinePerRun(WithPilot):
    """Round 2, item 5: "The run checks weight and lstatus after the last
    source search." prints one time in a run."""

    stage = "encoded"
    codes = ("SUR", "DEM", "LAB")

    def test_the_line_prints_once(self):
        class Runner(SavedThenFailedRunner):
            def __call__(inner, command):
                tokens = shlex.split(command)
                if (Path(tokens[1]).name == "section_agent.py"
                        and tokens[3] == "candidates"):
                    inner.commands.append(command)
                    save_current_list(inner.survey,
                                      inner._value(tokens, "--section"))
                    return 1
                return ScriptedRunner.__call__(inner, command)

        code, lines, runner = self.pilot(runner=Runner(self.survey))
        self.assertEqual(code, 0, lines)
        self.assertEqual(1, lines.count("The run checks weight and lstatus "
                                        "after the last source search."))
        self.assertEqual(3, len([c for c in runner.commands
                                 if " candidates " in c]))


def fail_the_last_search(survey: Path, code: str) -> None:
    """The state that a failed search leaves: the current record of the
    section failed, and the old public list stays on the disk."""
    receipt = section_state.build_receipt(
        survey, code, "candidates",
        {"preflight_failure": {"reason": "an invented reason"}})
    attempt = section_state.begin(survey, code, "candidates", receipt)
    section_state.fail(survey, code, "candidates", attempt,
                       "an invented reason")


class TestANotCurrentListInADoneSection(WithPilot):
    """Round 2: a list whose last search failed is searched again, also
    in a section whose cards are all done, and the plan says so."""

    stage = "encoded"

    def test_the_section_is_searched_and_coded_again(self):
        plant_gate(self.survey, "clear")
        save_current_list(self.survey, "DEM")
        cards = self.survey / "Work" / "harmonization" / "cards"
        for name in VARS["DEM"]:
            plant_card(cards, done_card(name, "demography"))
        fail_the_last_search(self.survey, "DEM")
        runner = LockedWorkbookRunner(self.survey, set())
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0, lines)
        self.assertIn("demography    The last source search did not "
                      "finish. The saved list is not current.", lines)
        self.assertNotIn("found in an earlier run", "\n".join(lines))
        self.assertIn("--section DEM", runner.commands[0])
        self.assertEqual(variables_of(runner), ["age", "marital"])

    def test_the_search_step_never_calls_it_found(self):
        """The guard of source_search itself: a list that is not current
        gets a new search, even when no stale mark was set."""
        plant_gate(self.survey, "clear")
        save_current_list(self.survey, "DEM")
        fail_the_last_search(self.survey, "DEM")
        lines: list[str] = []
        runner = LockedWorkbookRunner(self.survey, set())
        run = pilot._Pilot(self.survey, str(self.survey), self.schema,
                           pilot._Screen(say=lines.append), runner,
                           lambda *a, **k: {}, headless=False,
                           consent_recorded=False)
        sp = run.tasks().section("DEM")
        self.assertTrue(sp.has_sources)
        run.source_search(1, 1, sp)
        self.assertEqual(1, len(runner.commands))
        self.assertNotIn("found in an earlier run", "\n".join(lines))
        self.assertEqual("current", run.source_record("DEM"))


# ---------------------------------------------------------------------------
# fix4 round 3 (2026-09-25): a source list with no section_state record
# ---------------------------------------------------------------------------


def write_raw_list(survey: Path, code: str) -> Path:
    """A source list with no section_state record, as a release before
    2026-09-22 (e09b698) or a copied Work folder leaves it."""
    work = survey / "Work" / "harmonization"
    work.mkdir(parents=True, exist_ok=True)
    path = work / f"candidates-{code.casefold()}.json"
    path.write_text(json.dumps({"section": code,
                                "entries": {v: {} for v in VARS[code]}}),
                    encoding="utf-8")
    return path


class TestAListWithNoRecord(WithPilot):
    """Round 3, blocking defect: a list with no record looped at the
    check of weight and lstatus. The run now searches again, and the
    plan says so before the yes."""

    stage = "encoded"
    codes = ("SUR", "DEM", "LAB")
    NO_RECORD = ("The run has no record of the search that saved this "
                 "source list.")

    def searched(self, runner) -> list[str]:
        return [shlex.split(c)[shlex.split(c).index("--section") + 1]
                for c in runner.commands if " candidates " in c]

    def test_lists_with_no_record_and_no_check_are_searched_again(self):
        for code in self.codes:
            write_raw_list(self.survey, code)
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        plan = lines[:next(i for i, line in enumerate(lines)
                           if line.startswith("-- part"))]
        for name in ("survey", "demography", "labor"):
            self.assertIn(f"{name:<14}{self.NO_RECORD}", plan)
        self.assertIn("              The run searches again, then codes 2 "
                      "variables (billable).", plan)
        text = "\n".join(lines)
        self.assertNotIn("found in an earlier run", text)
        self.assertNotIn("needs the source search", text)
        self.assertEqual(["SUR", "DEM", "LAB"], self.searched(runner))
        self.assertEqual(variables_of(runner),
                         ["weight", "age", "marital", "lstatus"])

    def test_one_list_with_no_record_is_searched_again(self):
        save_list(self.survey, "SUR", {"section": "SUR",
                                       "entries": {"weight": {}}})
        save_list(self.survey, "LAB", {"section": "LAB",
                                       "entries": {"lstatus": {}}})
        plant_gate(self.survey, "clear")
        write_raw_list(self.survey, "DEM")
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertIn(f"demography    {self.NO_RECORD}", lines)
        self.assertEqual(["DEM"], self.searched(runner))
        self.assertIn("ok    survey sources: 1 of 1 in the data, 0 not in "
                      "the data, 0 unsure, found in an earlier run", lines)
        self.assertEqual(variables_of(runner),
                         ["weight", "age", "marital", "lstatus"])
        self.assertNotIn("is absent", "\n".join(lines))

    def test_the_search_step_searches_a_list_with_no_record(self):
        """The guard of source_search itself, with no stale mark."""
        write_raw_list(self.survey, "DEM")
        lines: list[str] = []
        runner = LockedWorkbookRunner(self.survey, set())
        run = pilot._Pilot(self.survey, str(self.survey), self.schema,
                           pilot._Screen(say=lines.append), runner,
                           lambda *a, **k: {}, headless=False,
                           consent_recorded=False)
        self.assertEqual("none", run.source_record("DEM"))
        sp = run.tasks().section("DEM")
        self.assertTrue(sp.has_sources)
        self.assertFalse(run.sources_ready(run.tasks()))
        run.source_search(1, 3, sp)
        self.assertEqual(["DEM"], self.searched(runner))
        self.assertNotIn("found in an earlier run", "\n".join(lines))
        self.assertEqual("current", run.source_record("DEM"))

    def test_lists_with_a_record_are_used_with_no_new_search(self):
        write_candidates(self.survey, self.codes)
        plant_gate(self.survey, "clear")
        code, lines, runner = self.pilot()
        self.assertEqual(code, 0, lines)
        self.assertEqual([], self.searched(runner))
        self.assertNotIn(self.NO_RECORD, "\n".join(lines))
        self.assertEqual(variables_of(runner),
                         ["weight", "age", "marital", "lstatus"])


class TestTheLongSourceLine(WithPilot):
    """Round 3, item 3: the source line of a section fits 99 columns;
    "found in an earlier run" moves to a dim line when it would not."""

    stage = "encoded"

    def test_a_wide_line_puts_the_detail_under_it(self):
        entries = {f"v{number:03d}": {} for number in range(1000)}
        save_list(self.survey, "DEM", {"section": "DEM", "entries": entries})
        lines: list[str] = []
        run = pilot._Pilot(self.survey, str(self.survey), self.schema,
                           pilot._Screen(say=lines.append), ScriptedRunner(
                               self.survey), lambda *a, **k: {},
                           headless=False, consent_recorded=False)
        run.source_line(run.tasks().section("DEM"))
        self.assertEqual(["ok    demography sources: 1000 of 1000 in the "
                          "data, 0 not in the data, 0 unsure",
                          "  found in an earlier run"], lines)

    def test_a_short_line_keeps_the_detail(self):
        write_candidates(self.survey, ("DEM",))
        lines: list[str] = []
        run = pilot._Pilot(self.survey, str(self.survey), self.schema,
                           pilot._Screen(say=lines.append), ScriptedRunner(
                               self.survey), lambda *a, **k: {},
                           headless=False, consent_recorded=False)
        run.source_line(run.tasks().section("DEM"))
        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].endswith("found in an earlier run"))


class TestTheTemplateLineOfStaleCards(WithPilot):
    """Round 3, item 2: the template holds the approved cards that must
    be coded again, and its line says how many."""

    stage = "encoded"

    def line(self, stale: bool) -> list[str]:
        write_candidates(self.survey, ("DEM",))
        cards = self.survey / "Work" / "harmonization" / "cards"
        for name in VARS["DEM"]:
            plant_card(cards, done_card(name, "demography"))
        (self.survey / "Work" / "harmonization"
         / f"{self.survey.name}_ALL.do").write_text("* cards: 2\n",
                                                   encoding="utf-8")
        lines: list[str] = []
        run = pilot._Pilot(self.survey, str(self.survey), self.schema,
                           pilot._Screen(say=lines.append),
                           ScriptedRunner(self.survey), lambda *a, **k: {},
                           headless=False, consent_recorded=False)
        if stale:
            age = run.tasks().cards["age"]
            run.stale = {"sources": {},
                         "cards": {"age": pilot.progress.card_mark(age)}}
        run.template_line(run.tasks(), dim=True)
        return lines

    def test_a_stale_card_is_named_on_the_template_line(self):
        where = os.path.join("Work", "harmonization", "GEO_2024_LFS_ALL.do")
        self.assertEqual([f"template: {where} (2 of 2 variables)",
                          "  1 of the 2 template cards must be coded again."],
                         self.line(True))

    def test_no_stale_card_keeps_the_short_line(self):
        where = os.path.join("Work", "harmonization", "GEO_2024_LFS_ALL.do")
        self.assertEqual([f"template: {where} (2 of 2 variables)"],
                         self.line(False))
