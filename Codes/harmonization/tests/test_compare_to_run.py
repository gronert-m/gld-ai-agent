"""From harmonize-compare to the harmonization run (2026-10-27).

Added (2026-10-27, from the comparison to the run). Owner, 2026-10-26:
"running harmonized compare should give me like options to progress to
create a harmonization code for the target survey". His answers of that
day: the run page after the paid comparison asks one question, harmonization
-prep runs first in one go when the target has no assembled dataset, the
--local mode shows no run page, and the sign-in question comes at most once.

The parts:

* the run page after the paid comparison (harmonize_compare.run with
  to_run, and harmonize.begin_from_compare): yes, other text, Enter and the
  end of input; no page after --local, after Enter at the assessment
  question or after an error; the resume page of a saved run; the same
  reuse block on the page of the direct command;
* the target with no assembled dataset: the prep runs through its own entry
  point with the exact flags, under the one question, and the comparison
  goes on only when the assembled dataset exists;
* one sign-in question in the whole flow;
* the failed finds of a saved run, which run again with no question.

The surveys of compare_fixtures and run_fixtures are invented, and so is
every name, code, count and plan entry here. A scripted runner answers the
assessment, the prep is a mock of its entry point, and the run after the
yes is a mock. No model call and no network call happen. Each rule is
tested in both directions.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import compare_fixtures as fx  # noqa: E402
import gateway_sign_in  # noqa: E402
import harmonize  # noqa: E402
import harmonize_compare as hc  # noqa: E402
import plan_choices  # noqa: E402
import plan_fixtures  # noqa: E402
import plan_page  # noqa: E402
import reuse_cards  # noqa: E402
import run_fixtures as rf  # noqa: E402
import test_retry_question as retry  # noqa: E402
from test_reuse_command import ScriptedRunner  # noqa: E402
from test_reuse_cards import REFERENCE, REFERENCE_GLD, chain_entry  # noqa: E402

SCRATCH = os.environ.get("GLD_SAMPLE_DIR")
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
BEGIN = harmonize.BEGIN_PROMPT.split("{survey}")[0]
# The code copies of the invented plan of the run page: 12 names.
COPIES = ("age", "male", "marital", "relationharm", "subnatid1", "urban",
          "int_year", "int_month", "wave", "weight", "literacy", "school")


def _refuse(*_args, **_kwargs):
    raise OSError("network is closed in this test")


# The real subprocess.run: the mock of the prep entry point passes every
# other command (for example the git revision of compare_plan) to it.
REAL_RUN = subprocess.run


def is_prep(command) -> bool:
    return isinstance(command, list) and len(command) > 1 \
        and command[1] == str(hc.PREP_SCRIPT)


def confirmation() -> plan_choices.DatasetConfirmation:
    """An invented in-process dataset confirmation."""
    return plan_choices.DatasetConfirmation(
        path=Path("assembled.dta"), bytes=1, sha256="0" * 64,
        confirmed_at_utc="2026-10-27T00:00:00Z", stat_signature=(0, 0, 0, 0, 0))


class PairCase(unittest.TestCase):
    """The invented pair of compare_fixtures, with the network closed."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        patcher = mock.patch.object(socket, "socket", _refuse)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.pair = fx.make_pair(self.root)
        self.prompts: list[str] = []
        self.lines: list[str] = []

    def asker(self, *answers):
        held = list(answers)

        def ask(prompt):
            self.prompts.append(prompt)
            answer = held.pop(0) if held else None
            self.lines.append(prompt + ("" if answer is None else answer))
            return answer
        return ask

    def compare(self, *answers, local=False, to_run=True, runner=ScriptedRunner):
        argv = [str(self.pair.reference), str(self.pair.new)] + (["--local"] if local else [])
        return hc.run(argv, ask=self.asker(*answers), say=self.lines.append,
                      runner_factory=runner, to_run=to_run)


class TheRunPageAfterTheComparisonTests(PairCase):
    """When the run page shows, and when it does not."""

    def setUp(self):
        super().setUp()
        self.begin = mock.Mock(return_value=0)
        for target, name, value in ((harmonize, "begin_from_compare", self.begin),
                                    (hc, "has_dataset", lambda _survey: True)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_run_page_follows_the_paid_page(self):
        code = self.compare("yes")
        text = "\n".join(self.lines)
        self.assertEqual(0, code, text)
        self.begin.assert_called_once()
        survey, screen = self.begin.call_args.args
        self.assertEqual(self.pair.new.resolve(), Path(survey).resolve())
        self.assertIsInstance(screen, plan_page.Screen)
        # The page replaces the line "Next:", and the saved line stays.
        self.assertNotIn("Next: harmonization", text)
        self.assertIn("Assessment and reuse plan saved in", text)
        self.assertEqual(["Type yes to assess reuse (Enter stops): "], self.prompts)

    def test_the_comparison_alone_keeps_its_last_line(self):
        # The other direction: a call with no to_run (the comparison alone)
        # shows no run page and keeps the line "Next:".
        code = self.compare("yes", to_run=False)
        self.assertEqual(0, code, self.lines)
        self.begin.assert_not_called()
        self.assertIn("Next: harmonization", "\n".join(self.lines))

    def test_no_page_after_local(self):
        code = self.compare(local=True)
        self.assertEqual(0, code, self.lines)
        self.begin.assert_not_called()
        self.assertEqual([], self.prompts)

    def test_no_page_after_enter_at_the_assessment_question(self):
        runner = mock.Mock(side_effect=AssertionError("no runner"))
        code = self.compare("", runner=runner)
        self.assertEqual(0, code, self.lines)
        self.begin.assert_not_called()
        runner.assert_not_called()
        self.assertIn("Reuse assessment not started. Existing saved work was kept.",
                      self.lines)

    def test_no_page_after_an_error(self):
        runner = mock.Mock(side_effect=TimeoutError("invented failure"))
        code = self.compare("yes", runner=runner)
        self.assertEqual(1, code, self.lines)
        self.begin.assert_not_called()
        self.assertTrue(any("Reuse assessment stopped" in line for line in self.lines))

    def test_main_goes_on_to_the_run(self):
        with mock.patch.object(hc, "run", return_value=0) as run, \
                self.assertRaises(SystemExit) as stop:
            hc.main(["a", "b"])
        self.assertEqual(0, stop.exception.code)
        self.assertIs(True, run.call_args.kwargs["to_run"])


class TheNoDatasetTests(PairCase):
    """A target with no assembled dataset in the paid mode and in --local."""

    def setUp(self):
        super().setUp()
        self.begin = mock.Mock(return_value=0)
        patcher = mock.patch.object(harmonize, "begin_from_compare", self.begin)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls: list[list[str]] = []

    def prep(self, code=0, *, made=True):
        """The mock of the prep entry point: it records the command, and
        with ``made`` the assembled dataset exists after it."""
        def run(command, *args, **kwargs):
            if not is_prep(command):
                return REAL_RUN(command, *args, **kwargs)
            self.calls.append(list(command))
            if made:
                self.dataset[0] = True
            return subprocess.CompletedProcess(command, code)
        self.dataset = [False]
        return mock.patch.object(subprocess, "run", side_effect=run)

    def has_dataset(self):
        return mock.patch.object(hc, "has_dataset", side_effect=lambda _survey: self.dataset[0])

    def test_the_prep_runs_in_one_go_then_the_comparison_goes_on(self):
        with self.prep(), self.has_dataset():
            code = self.compare("yes")
        text = "\n".join(self.lines)
        self.assertEqual(0, code, text)
        # One question covers the prep and the assessment.
        self.assertEqual([hc.PREP_QUESTION], self.prompts)
        # CHANGED (2026-11-20, the one harmonization-prep): the child run also
        # gets --no-docs, --no-convert and --force, so it starts no doc prep,
        # asks no conversion question and moves no file. The six flags of
        # before stay, in the same order.
        self.assertEqual([[sys.executable, str(hc.PREP_SCRIPT), str(self.pair.new.resolve()),
                           "--profile", "--apply-proposed-labels", "--classify-live",
                           "--assemble-live", "--duplicates-live", "--no-chat",
                           "--no-docs", "--no-convert", "--force"]],
                         self.calls)
        self.assertTrue(hc.PREP_SCRIPT.name == "run_harmonization_prep.py"
                        and hc.PREP_SCRIPT.is_file())
        self.assertIn("flag  " + hc.NO_DATASET.format(label="XYZ 2031"), self.lines)
        self.assertIn("The model proposes no category label.", text)
        self.assertLess(text.index(hc.PREP_QUESTION),
                        text.index("Comparing the raw columns and the previous construction"))
        self.begin.assert_called_once()

    def test_the_question_says_which_data_values_the_label_step_sends(self):
        # The flag --profile is the consent of prep to its label proposals,
        # so the screen before the one yes says what the earlier proposer
        # sends: the name, the label and up to 40 observed values.
        with self.prep(), self.has_dataset():
            code = self.compare("yes")
        text = "\n".join(self.lines)
        self.assertEqual(0, code, text)
        flat = " ".join(text.split())
        # CHANGED (2026-10-27, prep consent): the point named one condition
        # for the values. Prep also sends them when its label fill is not
        # ready, so the point copies the facts of PROPOSALS_SEND with no
        # condition.
        point = ("For each variable that needs a label, the model gets the name, "
                 "the current label and up to 40 distinct observed values of the "
                 "variable from the data.")
        self.assertIn(point, flat)
        self.assertEqual(point, hc.PREP_POINTS[2])
        self.assertLess(flat.index(point), flat.index(hc.PREP_QUESTION))
        # The number is the number of the consent text of prep and of its
        # flag --profile. The source is read as text, so no prep module is
        # imported.
        source = (hc.PREP_SCRIPT).read_text(encoding="utf-8")
        flat_source = " ".join(source.replace('"', " ").split())
        numbers = set(re.findall(r"up to (\d+) distinct observed values", flat_source))
        self.assertEqual({str(hc.PREP_VALUES_SENT)}, numbers)
        self.assertIn("--profile", hc.PREP_FLAGS)

    def test_no_values_point_without_the_prep(self):
        # A target with an assembled dataset runs no prep, and --local runs
        # no prep: neither shows the point about the observed values.
        for local in (False, True):
            with self.subTest(local=local):
                self.lines.clear()
                self.prompts.clear()
                with self.prep(), mock.patch.object(hc, "has_dataset",
                                                    return_value=not local):
                    code = self.compare(*(() if local else ("yes",)), local=local)
                text = " ".join("\n".join(self.lines).split())
                self.assertEqual(0, code, text)
                self.assertNotIn("observed values of the variable", text)
                self.assertNotIn(hc.PREP_QUESTION, self.prompts)
                self.assertEqual([], self.calls)

    def test_no_assembled_dataset_after_the_prep_stops_the_run(self):
        for code, expected in ((0, 1), (3, 3)):
            with self.subTest(code=code):
                self.lines.clear()
                self.prompts.clear()
                self.calls.clear()
                runner = mock.Mock(side_effect=AssertionError("no runner"))
                with self.prep(code, made=False), self.has_dataset():
                    result = self.compare("yes", runner=runner)
                text = "\n".join(self.lines)
                self.assertEqual(expected, result, text)
                self.assertEqual(1, len(self.calls))
                self.assertIn("FAIL  " + hc.PREP_NO_DATASET, self.lines)
                self.assertNotIn("Comparing the raw columns", text)
                runner.assert_not_called()
                self.begin.assert_not_called()

    def test_enter_at_the_question_runs_no_prep(self):
        with self.prep(), self.has_dataset():
            code = self.compare("")
        self.assertEqual(0, code, self.lines)
        self.assertEqual([], self.calls)
        self.assertIn(hc.PREP_NOT_STARTED, self.lines)
        self.begin.assert_not_called()

    def test_local_names_the_prep_command_and_runs_no_prep(self):
        with self.prep(), self.has_dataset():
            code = self.compare(local=True)
        self.assertEqual(0, code, self.lines)
        self.assertEqual([], self.calls)
        self.assertEqual([], self.prompts)
        # One flag line, wrapped at words: the path stays whole, and the
        # second line starts under the first letter of the text.
        at = next(index for index, line in enumerate(self.lines)
                  if line.startswith("flag  XYZ 2031 has no assembled dataset."))
        shown = " ".join(line.strip() for line in self.lines[at:at + 2])
        self.assertEqual("flag " + hc.LOCAL_NO_DATASET.format(
            label="XYZ 2031", survey=self.pair.new.resolve()), " ".join(shown.split()))
        follow = self.lines[at + 1]
        self.assertEqual(6, len(follow) - len(follow.lstrip()), follow)
        self.begin.assert_not_called()

    def test_a_target_with_a_dataset_runs_no_prep(self):
        with self.prep(), mock.patch.object(hc, "has_dataset", return_value=True):
            code = self.compare("yes")
        self.assertEqual(0, code, self.lines)
        self.assertEqual([], self.calls)
        self.assertEqual(["Type yes to assess reuse (Enter stops): "], self.prompts)
        self.assertNotIn(hc.PREP_QUESTION, self.prompts)

    def test_the_real_check_of_the_dataset(self):
        # has_dataset reads the records of prep: none here, then an
        # assembled plan with its file.
        self.assertFalse(hc.has_dataset(self.pair.new))
        import prep_paths
        import progress

        prep = prep_paths.prep_folder(self.pair.new)
        dataset = prep.joinpath(*progress.ASSEMBLED_PATH)
        dataset.parent.mkdir(parents=True, exist_ok=True)
        dataset.write_bytes(b"invented")
        (prep / progress.ASSEMBLY_PLAN_NAME).write_text(
            json.dumps({"status": "assembled"}), encoding="utf-8")
        self.assertTrue(hc.has_dataset(self.pair.new))

    def test_the_screen_of_the_no_dataset_path(self):
        """The styled and the plain screen of the no-dataset path with the
        prep mocked. They go to GLD_SAMPLE_DIR when it is set."""
        argv = [str(self.pair.reference), str(self.pair.new)]
        env = {key: value for key, value in os.environ.items()
               if key not in ("GLD_PLAIN", "GLD_THEME")}
        env["GLD_GLYPHS"] = "unicode"
        with mock.patch.dict(os.environ, env, clear=True), self.prep(), self.has_dataset():
            stream = plan_fixtures.Capture(tty=True)

            def echo(prompt):
                # The prompt and the typed answer go on the screen, as a
                # terminal shows them.
                stream.write(prompt + "yes\n")
                return "yes"
            code = hc.run(argv, stream=stream, ask=echo,
                          runner_factory=ScriptedRunner, to_run=True)
        styled = stream.getvalue()
        self.assertEqual(0, code, styled)
        self.assertIn("\x1b[", styled)
        # A second pair, so the plain screen shows a new assessment too.
        other = fx.make_pair(self.root / "plain")
        with self.prep(), self.has_dataset():
            plain_lines: list[str] = []

            def typed(prompt):
                plain_lines.append(prompt + "yes")
                return "yes"
            code = hc.run([str(other.reference), str(other.new)], say=plain_lines.append,
                          ask=typed, runner_factory=ScriptedRunner, to_run=True)
        plain = "\n".join(plain_lines)
        self.assertEqual(0, code, plain)
        self.assertNotIn("\x1b", plain)
        # The same words in the two forms, and the same layout: the flag
        # line, then one bullet for each prep step, then the question.
        bare = ESCAPE.sub("", styled)
        for text in (hc.NO_DATASET.format(label="XYZ 2031"), hc.PREP_POINTS[1],
                     hc.PREP_QUESTION + "yes"):
            self.assertIn(text, bare)
            self.assertIn(text, plain)
        at = plain_lines.index("flag  " + hc.NO_DATASET.format(label="XYZ 2031"))
        self.assertEqual("  * Prep runs in one go: the profile with the variable labels, "
                         "the classification, the", plain_lines[at + 1])
        self.assertEqual("    duplicates, the ID key and the assembly.", plain_lines[at + 2])
        self.assertIn("  • Prep runs in one go:", bare)
        # The point about the observed values is a bullet in both forms, and
        # its wrapped lines start under its first letter.
        for form in (bare, plain):
            self.assertIn(hc.PREP_POINTS[2], " ".join(form.split()))
        start = next(index for index, line in enumerate(plain_lines)
                     if line.startswith("  * For each variable that needs a label"))
        self.assertGreater(start, at)
        follow = plain_lines[start + 1]
        self.assertTrue(follow.startswith("    ") and follow[4] != " ", follow)
        # One blank line goes between two points when one of the two takes
        # more than one line, and never two blank lines in a row.
        self.assertEqual("", plain_lines[at + 3])
        self.assertTrue(plain_lines[at + 4].startswith("  * Each step is billable."))
        self.assertEqual("", plain_lines[at + 5])
        self.assertEqual(at + 6, start)
        # CHANGED (2026-10-27, prep consent): the point is shorter, so it
        # wraps on fewer lines. The blank line now comes after its last
        # wrapped line, wherever that is, and not at a fixed line.
        end = plain_lines.index("", start)
        self.assertGreater(end, start + 1)
        for line in plain_lines[start + 1:end]:
            self.assertTrue(line.startswith("    ") and line[4] != " ", line)
        self.assertTrue(plain_lines[end + 1].startswith("  * Prep can still ask"))
        for form in (plain, bare):
            self.assertNotIn("\n\n\n", form)
        if SCRATCH:
            Path(SCRATCH, "no-dataset-styled.txt").write_text(styled, encoding="utf-8")
            Path(SCRATCH, "no-dataset-plain.txt").write_text(plain + "\n", encoding="utf-8")


class TheOneSignInTests(PairCase):
    """The sign-in question comes at most once in the whole flow."""

    def setUp(self):
        super().setUp()
        env = dict(os.environ)
        env.pop("GLD_GATEWAY_SIGN_IN", None)
        for patcher in (mock.patch.dict(os.environ, env, clear=True),
                        mock.patch.object(gateway_sign_in, "model_route", return_value=True),
                        mock.patch.object(gateway_sign_in, "has_keyboard", return_value=True),
                        mock.patch.object(harmonize, "on_yes", return_value=harmonize
                                          .ConfirmationStatus(0, confirmation())),
                        mock.patch.object(harmonize, "agent_command", return_value=["agent"]),
                        mock.patch.object(harmonize, "run_agent", return_value=0)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.run_mock = mock.Mock(return_value=0)
        patcher = mock.patch.object(harmonize, "continue_with_run", self.run_mock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def questions(self) -> int:
        return sum(line == gateway_sign_in.QUESTION for line in self.lines)

    def test_prep_the_assessment_and_the_run_ask_it_once(self):
        seen: list[str | None] = []
        state = [False]

        def prep(command, *args, **kwargs):
            if not is_prep(command):
                return REAL_RUN(command, *args, **kwargs)
            # The prep child reads the answer of this process, so it asks
            # nothing.
            seen.append(os.environ.get("GLD_GATEWAY_SIGN_IN"))
            state[0] = True
            return subprocess.CompletedProcess(command, 0)

        with mock.patch.object(subprocess, "run", side_effect=prep), \
                mock.patch.object(hc, "has_dataset", side_effect=lambda _s: state[0]):
            code = self.compare("yes", "d", "planning question", "yes")
        text = "\n".join(self.lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, self.questions(), text)
        self.assertEqual(["desktop"], seen)
        # The question came after the one yes and before the prep.
        self.assertEqual(hc.PREP_QUESTION, self.prompts[0])
        self.assertTrue(self.prompts[1].startswith("Type a or d."), self.prompts)
        self.assertLess(text.index(gateway_sign_in.QUESTION),
                        text.index("Comparing the raw columns"))
        # The planning agent and the run reused it.
        harmonize.run_agent.assert_called_once()
        self.run_mock.assert_called_once()
        self.assertEqual(2, sum(prompt.startswith(BEGIN) for prompt in self.prompts))

    def test_a_saved_assessment_asks_it_at_the_yes_of_the_run_page(self):
        # A first command makes the assessment (one question), and a second
        # command loads it free: the sign-in comes once, at the yes of the
        # run page.
        with mock.patch.object(hc, "has_dataset", return_value=True):
            self.assertEqual(0, self.compare("yes", "d", ""), self.lines)
            self.assertEqual(1, self.questions(), self.lines)
            os.environ.pop("GLD_GATEWAY_SIGN_IN", None)
            self.lines.clear()
            self.prompts.clear()
            code = self.compare("yes", "d")
        text = "\n".join(self.lines)
        self.assertEqual(0, code, text)
        self.assertIn("Loaded the saved reuse assessment. No model call needed.", text)
        self.assertEqual(1, self.questions(), text)
        self.assertTrue(self.prompts[0].startswith(BEGIN), self.prompts)
        self.run_mock.assert_called_once()

    def test_the_comparison_alone_asks_nothing(self):
        # The other direction: a call with no to_run asks no sign-in.
        with mock.patch.object(hc, "has_dataset", return_value=True):
            code = self.compare("yes", to_run=False)
        self.assertEqual(0, code, self.lines)
        self.assertEqual(0, self.questions())


def page_plan(case) -> Path:
    """An invented assessed reuse plan of the run_fixtures survey with every
    group of the reuse block: 12 code copies, 2 Fill only, 2 Find and Fill,
    2 new sources, 2 with no source and 2 that code builds."""
    root = case.survey.parent
    do_file = root / REFERENCE / REFERENCE_GLD / "Programs" / f"{REFERENCE_GLD}_ALL.do"
    do_file.parent.mkdir(parents=True, exist_ok=True)
    do_file.write_text("*<_urban_>\n\tgen urban = .\n*</_urban_>\n", encoding="utf-8")
    raw = (case.case.stata / "persons.dta").resolve()

    def sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def assessed(variable, route, execution, **extra):
        return {"variable": variable, "class": "review", "card": {"source": "agent",
                                                                  "draft": None},
                "assessment": {"variable": variable, "route": route,
                               "reason": "An invented reason.", "source_alignments": [],
                               "adjustments": [], "evidence": [], "gaps": []},
                "execution_route": execution, "entry_sha256": "e" * 64, **extra}

    entries = []
    for name in COPIES:
        entry = chain_entry(name, "Urban_Rural", [([1], 1), ([2], 0)])
        entry["card"]["gate"] = {"status": "pass", "rows": 4, "agree": 4, "share": 1.0,
                                 "text": "4 of 4 rows agree."}
        entries.append(entry)
    entries += [assessed("empstat", "fill", "fill"), assessed("ocusec", "reuse", "fill"),
                assessed("lstatus", "find_fill", "find_fill"),
                assessed("whours", "find_fill", "find_fill"),
                assessed("contract", "unavailable", "fill", new_source=True),
                assessed("underemployment", "unresolved", "fill", new_source=True),
                assessed("firmsize_l", "unavailable", "unavailable"),
                assessed("firmsize_u", "unresolved", "unresolved"),
                {"variable": "year", "class": "built_by_code",
                 "card": {"source": "built_by_code", "draft": None}},
                {"variable": "hhid", "class": "built_by_code",
                 "card": {"source": "built_by_code", "draft": None}}]
    plan = {
        "schema": "gld-reuse-plan/1", "made": "2026-10-26T21:00:00Z",
        "reference": {"survey": REFERENCE, "logic": "gld_do_file",
                      "path": do_file.relative_to(root).as_posix(),
                      "sha256": sha(do_file), "version": "V02"},
        "new": {"survey": case.survey.name, "prep": None,
                "raw_files": [{"path": raw.relative_to(root).as_posix(),
                               "sha256": sha(raw), "rows": 4}]},
        "variables": entries,
        "assessment": {"schema": "gld-reuse-assessment/1"},
        "target_source_inventory": {raw.relative_to(root).as_posix():
                                    ["Region", "Urban_Rural"]},
    }
    path = case.work / "reuse" / "plan.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan), encoding="utf-8")
    return path


class TheRunPageTests(rf.RunCase):
    """The run page of harmonize.begin_from_compare on the invented survey
    of run_fixtures, with a reuse plan."""

    def setUp(self):
        super().setUp()
        page_plan(self)
        self.run_mock = mock.Mock(return_value=0)
        for patcher in (mock.patch.object(harmonize, "continue_with_run", self.run_mock),
                        mock.patch.object(harmonize, "agent_command", return_value=["agent"]),
                        mock.patch.object(harmonize, "run_agent", return_value=0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def begin(self, *answers):
        ask, lines, held = self.answers(*answers)
        prompts: list[str] = []

        def asked(prompt):
            prompts.append(prompt)
            return ask(prompt)

        screen = plan_page.Screen(say=lines.append, ask=asked)
        code = harmonize.begin_from_compare(self.survey, screen)
        return code, lines, prompts

    def block(self, lines) -> list[str]:
        """The lines of the reuse block, from its rule to the line before
        the next rule."""
        start = next(index for index, line in enumerate(lines)
                     if line.startswith("-- the reuse plan from"))
        end = next(index for index in range(start + 1, len(lines))
                   if lines[index].startswith("-- "))
        return lines[start:end]

    def test_yes_starts_the_whole_run(self):
        code, lines, prompts = self.begin("yes")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([harmonize.BEGIN_PROMPT.format(survey=self.survey.name)], prompts)
        self.run_mock.assert_called_once()
        survey, screen, confirmed = self.run_mock.call_args.args
        self.assertEqual(self.survey, Path(survey))
        self.assertIsInstance(confirmed, plan_choices.DatasetConfirmation)
        harmonize.run_agent.assert_not_called()

    def test_other_text_opens_the_planning_agent_and_the_page_shows_again(self):
        code, lines, prompts = self.begin("What does the plan do?", "")
        self.assertEqual(0, code, "\n".join(lines))
        harmonize.run_agent.assert_called_once()
        self.assertEqual(2, len(prompts))
        self.assertEqual(2, sum(line.startswith("-- the reuse plan from") for line in lines))
        self.run_mock.assert_not_called()
        self.assertEqual(harmonize.NOT_STARTED.format(target=self.survey),
                         self.stop_line(lines))

    def stop_line(self, lines) -> str:
        """The stop line, which wraps at words: its pieces from the line
        that starts it to the end."""
        at = max(index for index, line in enumerate(lines)
                 if line.startswith("Harmonization did not start."))
        return " ".join(line.strip() for line in lines[at:])

    def test_enter_and_the_end_of_input_stop(self):
        for answers in (("",), ("   ",), ()):
            with self.subTest(answers=answers):
                code, lines, prompts = self.begin(*answers)
                self.assertEqual(0, code, "\n".join(lines))
                self.assertEqual(1, len(prompts))
                self.assertEqual(f'Harmonization did not start. To start it later, run '
                                 f'harmonization "{self.survey}".', self.stop_line(lines))
                self.run_mock.assert_not_called()
                harmonize.run_agent.assert_not_called()

    def test_the_reuse_block(self):
        _code, lines, _prompts = self.begin("")
        block = self.block(lines)
        text = "\n".join(block)
        self.assertTrue(block[0].startswith("-- the reuse plan from TST 2023 V02 "
                                            "(harmonize-compare, 2026-10-26) --"), block[0])
        for head in ("* code copies 12", "* Fill only 2", "* Find and Fill 2",
                     "* new source 2", "* no source 2", "* code builds 2"):
            self.assertEqual(1, sum(line.startswith(head) for line in block), head)
        self.assertIn("They make no request. Code approves them at the end of the run,", text)
        # Every name of the code copies shows once, and no line is cut.
        names = " ".join(line.strip() for line in block
                         if line.startswith(" ") and "," in line)
        for name in COPIES:
            self.assertEqual(1, len(re.findall(rf"\b{name}\b", names)), name)
        self.assertNotIn("...", text)
        self.assertNotIn("…", text)
        self.assertIn("Fill gets a new source column for contract and underemployment.",
                      " ".join(" ".join(block).split()))
        # A wrapped line starts under the first letter of its text.
        column = block[1].index("They make")
        follow = block[2]
        self.assertEqual(column, len(follow) - len(follow.lstrip()))
        self.assertTrue(block[3].lstrip().startswith("- age, male"), block[3])
        # REQUESTS and ASKS LATER. The plan names 22 of the 47 agent
        # variables; a variable that it does not name counts a find and a
        # fill of its agent, as the run of before sends it. So GEO counts
        # nothing, JOB counts one find and its fill of 20, LS counts its read
        # and its find, and every other agent one find and one fill: 270.
        words = " ".join(" ".join(lines).split())
        # CHANGED (2026-10-28, second look): the ceiling is the maximum of a
        # first run (session_limits.max_requests), 418 with the user lens and
        # the second look after each fill. It asserted "The ceiling is 300".
        # CHANGED (2026-10-28, second look follow-up): the expected count
        # holds the user lens and the second look after each of the 8 fills
        # too (session_limits.after_fill_requests): 2 + 10 for 7 agents and
        # 2 + 20 for JOB, so 270 + 7 x 12 + 22 = 376. The sentence names
        # them. The test asserted "at most 270 requests" with the reason
        # "because code can refuse a card or a source at run time."
        # CHANGED (2026-11-12, section 10): the plan expects 418 and the
        # ceiling is 460. They were 376 and 418. The reuse plan holds no
        # second-job variable, so the agent Secondary activity runs its find
        # (20), its fill (10), the user lens (2) and one second look (10):
        # 42 more in each number.
        self.assertEqual(418, 270 + 7 * (2 + 10) + (2 + 20) + (20 + 10 + 2 + 10))
        self.assertIn("REQUESTS The plan expects at most 418 requests, with the user lens "
                      "and the second look after each fill. The ceiling is 460, because "
                      "code can refuse a card or a source at run time, and then a find "
                      "or a fill can run for it.", words)
        self.assertIn("ASKS LATER * The questionnaire question comes, because 2 files go "
                      "to every find.", words)
        self.assertIn(plan_page.ASK_FETCH, words)
        self.assertIn(plan_page.ASK_RETRY, words)

    def test_the_sign_in_line_of_asks_later(self):
        # The line comes only when a model call is possible (a team name)
        # and this process has no answer yet.
        import gld_settings

        def settings(team):
            return mock.patch.object(gld_settings, "get", side_effect=lambda name, default="":
                                     team if name == "WB_TEAM_NAME" else default)

        env = {key: value for key, value in os.environ.items()
               if key != "GLD_GATEWAY_SIGN_IN"}
        for team, answer, shown in (("TEAM", None, True), ("TEAM", "desktop", False),
                                    ("", None, False)):
            with self.subTest(team=team, answer=answer):
                held = dict(env, **({"GLD_GATEWAY_SIGN_IN": answer} if answer else {}))
                with mock.patch.dict(os.environ, held, clear=True), settings(team):
                    _code, lines, _prompts = self.begin("")
                words = " ".join(" ".join(lines).split())
                self.assertEqual(shown, plan_page.ASK_SIGN_IN in words)
        self.assertNotIn(run_retry_prompt(), words)

    def test_no_reuse_block_without_a_plan(self):
        (self.work / "reuse" / "plan.json").unlink()
        _code, lines, _prompts = self.begin("")
        self.assertFalse(any(line.startswith("-- the reuse plan from") for line in lines))
        self.assertNotIn("ASKS LATER", "\n".join(lines))

    def test_the_direct_command_shows_the_same_reuse_block(self):
        _code, lines, _prompts = self.begin("")
        ask, direct, _held = self.answers()
        code = harmonize.run(self.survey, ask=ask, say=direct.append,
                             after_confirmation=harmonize.continue_with_run,
                             proposal_only=True, whole_run=True)
        self.assertEqual(0, code, "\n".join(direct))
        self.assertEqual(self.block(lines), self.block(direct))
        # The direct command keeps its prompt.
        self.assertNotIn(BEGIN, "\n".join(direct))
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("Type yes to run the 10 agents in order", "\n".join(direct))

    def test_a_saved_run_shows_the_resume_page(self):
        rf.approve_age(self)
        code, lines, prompts = self.begin()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("-- the saved run", text)
        self.assertEqual(1, len(prompts))
        self.assertFalse(prompts[0].startswith(BEGIN), prompts)
        self.assertTrue(prompts[0].startswith("Continue where you left off at"), prompts)
        self.assertIn(harmonize.NOTHING_RAN, text)
        self.assertNotIn("-- the reuse plan from", text)

    def test_the_page_imports_no_model_module(self):
        names = ("model_adapter", "openai", "wb_auth", "readiness_chat",
                 "section_session", "survey_run")
        held = {name: sys.modules.pop(name) for name in names if name in sys.modules}
        try:
            screen = plan_page.Screen(say=[].append)
            tasks = plan_page.PlanTasks(self.survey, plan_page.DEFAULT_SCHEMA)
            plan_page.PlanPage(screen, tasks, self.survey.name, proposal_only=True,
                               whole_run=True).show()
            for name in names:
                self.assertNotIn(name, sys.modules)
        finally:
            sys.modules.update(held)

    def test_the_samples_of_the_run_page(self):
        """The styled and the plain run page. They go to GLD_SAMPLE_DIR
        when it is set (the screen samples of the build)."""
        env = {key: value for key, value in os.environ.items()
               if key not in ("GLD_PLAIN", "GLD_THEME")}
        env["GLD_GLYPHS"] = "unicode"
        with mock.patch.dict(os.environ, env, clear=True):
            stream = plan_fixtures.Capture(tty=True)
            # The prompt and an empty answer go on the screen, as a
            # terminal shows them.
            screen = plan_page.Screen(stream=stream, ask=lambda prompt: (
                stream.write(prompt + "\n"), "")[1])
            self.assertTrue(screen.styled)
            self.assertEqual(0, harmonize.begin_from_compare(self.survey, screen))
        styled = stream.getvalue()
        self.assertIn("\x1b[36m•\x1b[0m code copies 12", styled)
        _code, plain, _prompts = self.begin("")
        self.assertNotIn("\x1b", "\n".join(plain))
        if SCRATCH:
            Path(SCRATCH, "run-page-styled.txt").write_text(styled, encoding="utf-8")
            Path(SCRATCH, "run-page-plain.txt").write_text("\n".join(plain) + "\n",
                                                           encoding="utf-8")


def run_retry_prompt() -> str:
    import run_start

    return run_start.RETRY_PROMPT.strip()


class TheSavedRunRetryTests(retry.RetryCase):
    """The page of a saved run says that a failed find runs again with no
    question (the yes covers it)."""

    def page(self):
        ask, lines, _held = self.answers()
        code = harmonize.run(self.survey, ask=ask, say=lines.append,
                             proposal_only=True, whole_run=True)
        self.assertEqual(0, code, "\n".join(lines))
        return lines

    def test_a_failed_find_is_named_with_the_line_of_the_yes(self):
        self.first_run("GEO")
        lines = self.page()
        lead = lines.index("flag  " + "The find of 1 agent failed, and no result was saved:")
        self.assertEqual(retry.GEO_LINE, lines[lead + 1])
        self.assertEqual(plan_page.RESUME_RETRY, lines[lead + 2])

    def test_no_failed_find_shows_no_line(self):
        self.first_run("GEO", fail=False)
        lines = self.page()
        self.assertNotIn(plan_page.RESUME_RETRY, lines)


if __name__ == "__main__":
    unittest.main()
