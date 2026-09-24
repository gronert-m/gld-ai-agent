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
from test_harmonize import build_survey  # noqa: E402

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


def plant_gate(survey: Path, state: str) -> None:
    """A real critical gate, published through section_state.

    The receipts are invented. "needs_confirmation" has one finding
    for weight, and "resolved" adds a confirmation and a waiver.
    """
    receipts = {"weight": {"section": "SUR", "attempt_id": "t1"},
                "lstatus": {"section": "LAB", "attempt_id": "t2"}}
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
    command pops and returns the next code instead of advancing.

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

    def __call__(self, command: str) -> int:
        self.commands.append(command)
        for key, codes in self.fail.items():
            if key in command and codes:
                return codes.pop(0)
        tokens = shlex.split(command)
        if (self.enforce_gate
                and Path(tokens[1]).name == "variable_agent.py"
                and not gate_is_open(self.survey)):
            return 1
        self._advance(tokens)
        return 0

    def _plant(self, name: str, payload: dict) -> None:
        self.work.mkdir(parents=True, exist_ok=True)
        (self.work / name).write_text(json.dumps(payload),
                                      encoding="utf-8")

    def _value(self, tokens: list[str], flag: str) -> str:
        return tokens[tokens.index(flag) + 1]

    def _advance(self, tokens: list[str]) -> None:
        module = Path(tokens[1]).name
        if module == "run_harmonization_prep.py":
            prep = self.survey / "Work" / "harmonization-prep"
            prep.mkdir(parents=True, exist_ok=True)
            (prep / "dataset-classification.json").write_text(
                json.dumps({"datasets": []}), encoding="utf-8")
            (prep / "assembly-plan.json").write_text(
                json.dumps({"survey": self.survey.name}),
                encoding="utf-8")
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
            if self.gate_after_critical is not None:
                plant_gate(self.survey, self.gate_after_critical)
        elif module == "section_agent.py":
            code = self._value(tokens, "--section")
            self.work.mkdir(parents=True, exist_ok=True)
            (self.work / f"candidates-{code.casefold()}.json") \
                .write_text(json.dumps(
                    {"section": code,
                     "entries": {v: {} for v in VARS[code]}}),
                    encoding="utf-8")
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

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    # The run consent, then one answer per questionnaire (the owner's
    # per-questionnaire rule, 2026-09-25). The fixture has two.
    def pilot(self, *, answers=("yes", "yes", "yes"), runner=None,
              sweep=None
              ) -> tuple[int, list[str], ScriptedRunner]:
        runner = runner if runner is not None \
            else ScriptedRunner(self.survey)
        lines: list[str] = []
        code = pilot.run(self.survey, gld_schema=self.schema,
                         ask=Keyboard(list(answers)),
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
        self.assertIn("the chain is complete.", lines)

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
        self.assertIn("the chain is complete; there is nothing to "
                      "run.", lines)


# ---------------------------------------------------------------------------
# the one consent
# ---------------------------------------------------------------------------


class TestConsent(WithPilot):
    stage = "empty"

    def test_a_declined_yes_runs_nothing_and_exits_zero(self):
        code, lines, runner = self.pilot(answers=["n"])
        self.assertEqual(code, 0)
        self.assertEqual(runner.commands, [])
        text = "\n".join(lines)
        self.assertIn("not confirmed. Nothing was run.", text)
        self.assertIn("chain status", text)

    def test_eof_at_the_consent_declines(self):
        code, _, runner = self.pilot(answers=[])
        self.assertEqual(code, 0)
        self.assertEqual(runner.commands, [])

    def test_the_plan_marks_the_billable_steps(self):
        _, lines, _ = self.pilot(answers=["n"])
        text = "\n".join(lines)
        self.assertIn("encode questionnaires (billable)", text)
        self.assertIn("section candidates (billable)", text)
        self.assertIn("review (free)", text)
        self.assertIn(pilot.TOKEN_SCALE_SENTENCE, text)

    def test_the_plan_names_the_order_of_the_section_work(self):
        _, lines, _ = self.pilot(answers=["n"])
        self.assertIn("the candidates of every section run first, "
                      "then the critical gate for weight and lstatus.",
                      lines)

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
        self.assertIn("run GEO_2024_LFS end to end?", keys.prompts[0])
        self.assertIn("Type yes to run", keys.prompts[0])


# ---------------------------------------------------------------------------
# the failure rule
# ---------------------------------------------------------------------------


class TestFailureRule(WithPilot):
    stage = "encoded"

    def test_a_failed_step_stops_with_the_command_printed(self):
        runner = ScriptedRunner(self.survey,
                                fail={"candidates": [2]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertEqual(len(runner.commands), 1)
        text = "\n".join(lines)
        self.assertIn("failed (exit 2)", text)
        self.assertIn(runner.commands[0], text)
        self.assertIn("resumes at this step", text)

    def test_a_variable_failure_gets_one_rerun(self):
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        held = [c for c in runner.commands
                if "variable_agent.py" in c and " marital " in c]
        self.assertEqual(len(held), 2)
        self.assertNotIn("failed twice", "\n".join(lines))

    def test_a_second_failure_moves_on_and_the_summary_counts_it(self):
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        text = "\n".join(lines)
        self.assertIn("marital failed twice; the run moves on.", text)
        self.assertIn("1 of 2 variables carded, 1 failed (marital).",
                      text)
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
        self.assertIn("warning: the benchmark sweep failed: the "
                      "cache is unreadable", "\n".join(lines))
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
        self.assertIn("discovery", text)
        self.assertIn("chain status", text)
        self.assertIn("prep-2 classification    pending", text)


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
        text = "\n".join(lines)
        self.assertIn("the benchmark fetch failed", text)
        self.assertIn("section_agent.py",
                      " ".join(runner.commands))

    def test_a_failed_context_step_halts(self):
        self._remove("survey_context.json")
        runner = ScriptedRunner(self.survey,
                                fail={"survey_context.py": [3]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertIn("failed (exit 3)", "\n".join(lines))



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

    def test_with_consent_the_pending_counts_and_the_instruction(self):
        code, lines, _ = self.headless(consent=True)
        self.assertEqual(code, 0)
        self.assertIn("section DEM: 2 cards pending review", lines)
        self.assertIn("2 cards wait for review. Review them on the "
                      "laptop:", lines)
        review = [line for line in lines if "review.py" in line]
        self.assertTrue(review, "the closing lines must print the "
                                "review command")

    def test_without_consent_stops_at_the_first_billable_step(self):
        code, lines, runner = self.headless(consent=False)
        self.assertEqual(code, 0, "a clean stop, not a crash")
        self.assertIn("the request recorded no billable consent; "
                      "the candidates step is billable. "
                      "Nothing billable was run.", lines)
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
        self.assertIn("the request recorded no billable consent; "
                      "the encoder is billable. "
                      "Nothing billable was run.", lines)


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

    def logged(self, runner: ScriptedRunner, answers=("yes", "yes")):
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
        expected = [
            ("ASK run GEO_2024_LFS end to end?", ""),
            ("section_agent.py", "--section DEM"),
            ("section_agent.py", "--section LAB"),
            ("section_agent.py", " critical "),
            ("variable_agent.py", " age "),
            ("variable_agent.py", " marital "),
            ("fidelity.py", "--section demography"),
            ("SWEEP demography", ""),
            ("review.py", "--section demography"),
            ("ASK Demography is done: 2 approved, 0 skipped. Continue "
             "to labor? yes or no: ", ""),
            ("variable_agent.py", " lstatus "),
            ("fidelity.py", "--section labor"),
            ("SWEEP labor", ""),
            ("review.py", "--section labor"),
        ]
        self.assertEqual(len(runner.commands), len(expected),
                         runner.commands)
        for command, (name, mark) in zip(runner.commands, expected):
            self.assertIn(name, command)
            if mark:
                self.assertIn(mark, command)
        self.assertIn("Labor is done: 1 approved, 0 skipped.", lines)
        self.assertIn("the chain is complete.", lines)


class TestTheGateRefusal(WithPilot):
    """The owner's real run: SUR comes first, and its variables were
    refused because LAB had no candidates yet. The fake variable step
    refuses as the real preflight does while the gate is not open."""

    stage = "encoded"
    codes = ("SUR", "DEM", "LAB")

    def test_no_variable_is_refused_by_the_gate(self):
        runner = ScriptedRunner(self.survey, enforce_gate=True)
        code, lines, runner = self.pilot(runner=runner,
                                         answers=("yes", "yes", "yes"))
        self.assertEqual(code, 0, lines)
        # Each variable ran once: no refusal and no rerun.
        self.assertEqual(variables_of(runner),
                         ["weight", "age", "marital", "lstatus"])
        self.assertNotIn("failed", "\n".join(lines))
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
        self.assertIn("the critical gate for weight and lstatus is still "
                      "not clear after the gate step (exit 0)", text)
        self.assertIn(gate_commands(runner)[0], text)
        self.assertIn("resumes at this step", text)
        self.assertNotIn("not available in the data", text)

    def test_a_failed_gate_step_that_leaves_no_gate_stops_the_run(self):
        runner = ScriptedRunner(self.survey, fail={" critical ": [1]})
        code, lines, runner = self.pilot(runner=runner)
        self.assertEqual(code, 1)
        self.assertEqual(variables_of(runner), [])
        self.assertIn("(exit 1)", "\n".join(lines))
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
        self.assertIn("the review of demography is not finished; run "
                      "the same command to continue.", lines)
        self.assertEqual(variables_of(runner), ["age", "marital"])
        tokens = shlex.split(runner.commands[-1])
        self.assertEqual(Path(tokens[1]).name, "review.py")
        self.assertIn("demography", tokens)
        # Only the consent was asked: no section stop.
        self.assertEqual(len(keys.prompts), 1)
        self.assertNotIn("the chain is complete.", lines)

    def test_the_same_command_resumes_at_the_same_review(self):
        self.pilot(runner=ScriptedRunner(self.survey,
                                         review_leaves=("marital",)))
        code, lines, runner = self.pilot(answers=("yes", "yes"))
        self.assertEqual(code, 0, lines)
        tokens = shlex.split(runner.commands[0])
        self.assertEqual(Path(tokens[1]).name, "review.py")
        self.assertIn("demography", tokens)
        self.assertEqual(variables_of(runner), ["lstatus"])
        self.assertEqual(gate_commands(runner), [])

    def test_a_skipped_card_does_not_count_as_unfinished(self):
        runner = ScriptedRunner(self.survey, review_skips=("marital",))
        code, lines, runner = self.pilot(runner=runner,
                                         answers=("yes", "yes"))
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

    def test_the_question_names_the_counts_and_the_next_section(self):
        runner = ScriptedRunner(self.survey, review_skips=("marital",))
        code, lines, _, keys = self.run_with(["yes", "yes"], runner)
        self.assertEqual(code, 0)
        self.assertEqual(keys.prompts[1],
                         "Demography is done: 1 approved, 1 skipped. "
                         "Continue to labor? yes or no: ")
        # The last section asks nothing and prints the summary.
        self.assertEqual(len(keys.prompts), 2)
        self.assertIn("Labor is done: 1 approved, 0 skipped.", lines)

    def test_yes_continues_to_the_next_section(self):
        code, lines, runner, _ = self.run_with(["yes", "yes"])
        self.assertEqual(code, 0)
        self.assertEqual(variables_of(runner),
                         ["age", "marital", "lstatus"])
        self.assertIn("the chain is complete.", lines)

    def test_no_stops_cleanly_before_the_next_section(self):
        code, lines, runner, _ = self.run_with(["yes", "no"])
        self.assertEqual(code, 0)
        self.assertIn("the run stops before labor. Run the same command "
                      "to continue.", lines)
        self.assertEqual(variables_of(runner), ["age", "marital"])
        self.assertEqual(Path(shlex.split(runner.commands[-1])[1]).name,
                         "review.py")
        self.assertNotIn("the chain is complete.", lines)

    def test_eof_at_the_section_stop_stops_cleanly(self):
        code, lines, runner, _ = self.run_with(["yes"])
        self.assertEqual(code, 0)
        self.assertIn("the run stops before labor. Run the same command "
                      "to continue.", lines)
        self.assertEqual(variables_of(runner), ["age", "marital"])

    def test_after_a_no_the_same_command_resumes_at_the_next_section(self):
        self.run_with(["yes", "no"])
        code, lines, runner, keys = self.run_with(["yes"])
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.modules(runner),
                         ["variable_agent.py", "fidelity.py", "review.py"])
        self.assertEqual(variables_of(runner), ["lstatus"])
        # Only the consent: demography is done, and labor is last.
        self.assertEqual(len(keys.prompts), 1)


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
        self.assertIn("two variables in a row failed twice. This often "
                      "means the connection to the gateway is down. "
                      "Check the internet, then run the same command "
                      "to resume.", lines)
        self.assertEqual(variables_of(runner),
                         ["age", "age", "marital", "marital"])
        self.assertEqual(self.modules(runner)[-1], "variable_agent.py")
        text = "\n".join(lines)
        self.assertIn("age failed twice; the run moves on.", text)
        self.assertNotIn("marital failed twice; the run moves on.", text)

    def test_one_success_between_two_double_failures_keeps_moving_on(self):
        runner = ScriptedRunner(self.survey,
                                fail={" educy ": [1, 1],
                                      " school ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner,
                                         answers=("yes", "yes", "yes"))
        self.assertEqual(code, 0, lines)
        self.assertIn("section EDU: 1 of 3 variables carded, 2 failed "
                      "(educy, school).", lines)
        self.assertIn("lstatus", variables_of(runner))
        self.assertNotIn(pilot.OUTAGE_SENTENCE, lines)

    def test_a_rerun_that_passes_breaks_the_row(self):
        runner = ScriptedRunner(self.survey,
                                fail={" age ": [1, 1], " marital ": [1]})
        code, lines, runner = self.pilot(runner=runner,
                                         answers=("yes", "yes", "yes"))
        self.assertEqual(code, 0, lines)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, lines)
        self.assertIn("lstatus", variables_of(runner))

    def test_a_zero_exit_between_two_sections_breaks_the_row(self):
        # marital is the last variable of DEM and educy the first of
        # EDU. The fidelity run and the review exit 0 between them.
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1, 1],
                                      " educy ": [1, 1]})
        code, lines, runner = self.pilot(runner=runner,
                                         answers=("yes", "yes", "yes"))
        self.assertEqual(code, 0, lines)
        self.assertNotIn(pilot.OUTAGE_SENTENCE, lines)
        self.assertIn("lstatus", variables_of(runner))


def write_candidates(survey: Path, codes: tuple[str, ...]) -> None:
    """The candidates files the scripted candidates step writes."""
    work = survey / "Work" / "harmonization"
    work.mkdir(parents=True, exist_ok=True)
    for code in codes:
        (work / f"candidates-{code.casefold()}.json").write_text(
            json.dumps({"section": code,
                        "entries": {v: {} for v in VARS[code]}}),
            encoding="utf-8")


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
        self.assertIn("section SUR: no cards; the review has nothing "
                      "to show.", lines)
        self.assertNotIn("fidelity.py", self.modules(runner))
        self.assertNotIn("review.py", self.modules(runner))
        self.assertEqual(self.modules(runner)[-1], "variable_agent.py")
        text = "\n".join(lines)
        self.assertIn("weight failed twice; the run moves on.", text)
        self.assertNotIn("age failed twice; the run moves on.", text)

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
        self.assertIn("section DEM: every card is reviewed.", lines)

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
        self.assertIn("lstatus failed twice; the run moves on.",
                      "\n".join(lines))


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
        self.assertIn("section DEM: 2 cards pending review", lines)
        self.assertIn("section LAB: 1 cards pending review", lines)

    def test_an_unclear_gate_stops_a_headless_run_cleanly(self):
        runner = ScriptedRunner(self.survey)
        code, lines = self.headless(runner)
        self.assertEqual(code, 0, "a clean stop, not a failure")
        self.assertEqual(gate_commands(runner), [])
        self.assertEqual(variables_of(runner), [])
        self.assertEqual(self.modules(runner),
                         ["section_agent.py", "section_agent.py"])
        text = "\n".join(lines)
        self.assertIn("It needs a person, so the run stops before "
                      "variable coding.", text)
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
        self.assertNotIn("the chain is complete; there is nothing to "
                         "run.", lines)
        self.assertEqual(self.modules(runner),
                         ["section_agent.py", "variable_agent.py",
                          "fidelity.py", "review.py"])
        self.assertIn("--section LAB", runner.commands[0])


class TestTheEndSummary(WithPilot):
    stage = "encoded"

    def test_a_variable_with_no_card_is_not_a_complete_chain(self):
        runner = ScriptedRunner(self.survey,
                                fail={" marital ": [1, 1]})
        code, lines, _ = self.pilot(runner=runner)
        self.assertEqual(code, 0)
        self.assertNotIn("the chain is complete.", lines)
        self.assertIn("the run ended with section work still pending. "
                      "Run the same command to continue.", lines)


if __name__ == "__main__":
    unittest.main()
