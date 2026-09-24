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

# The invented two-section survey: the codes, the card section
# names, and the variables each section's candidates file names.
LABELS = {"DEM": "demography", "LAB": "labor"}
VARS = {"DEM": ["age", "marital"], "LAB": ["lstatus"]}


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


def fresh_card(variable: str, section: str) -> dict:
    """A minimal pending card the fake variable step writes."""
    return {"variable": variable, "section": section, "numbers": {},
            "review": {"state": "pending", "history": [],
                       "approved_by": None, "approved_at": None}}


class ScriptedRunner:
    """Records each command and advances the survey like the step.

    ``fail`` maps a substring to a list of exit codes; a matching
    command pops and returns the next code instead of advancing.
    """

    def __init__(self, survey: Path,
                 fail: dict[str, list[int]] | None = None) -> None:
        self.survey = survey
        self.commands: list[str] = []
        self.fail = {key: list(codes)
                     for key, codes in (fail or {}).items()}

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
        self._advance(shlex.split(command))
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
        elif module == "section_agent.py":
            code = self._value(tokens, "--section")
            self.work.mkdir(parents=True, exist_ok=True)
            (self.work / f"candidates-{code.casefold()}.json") \
                .write_text(json.dumps(
                    {"section": code,
                     "entries": {v: {} for v in VARS[code]}}),
                    encoding="utf-8")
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
                if str(card.get("section")) == label:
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
            "section_agent.py",
            "variable_agent.py", "variable_agent.py",
            "fidelity.py",
            "review.py"])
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

    def test_one_yes_appends_each_consent_flag(self):
        _, _, runner = self.pilot()
        by_module = {}
        for command in runner.commands:
            by_module.setdefault(
                Path(shlex.split(command)[1]).name, []).append(command)
        for command in by_module["question_index.py"]:
            self.assertIn(" --encode", command)
        for command in by_module["section_agent.py"]:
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
            ("variable_agent.py", " age "),
            ("variable_agent.py", " marital "),
            ("fidelity.py", "--section demography"),
            ("SWEEP demography", ""),
            ("review.py", "--section demography"),
            ("section_agent.py", "--section LAB"),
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


if __name__ == "__main__":
    unittest.main()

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
        runner = stage_runner or ScriptedRunner(self.survey)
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
        runner = ScriptedRunner(self.survey)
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

