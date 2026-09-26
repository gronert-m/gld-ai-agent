"""Tests for the plan page of milestone 1 (plan_page.py).

The golden files in golden/ are the pages of c104cea for the fixture
surveys of plan_fixtures.py (make_golden.py wrote them). The page of
milestone 1 must match them line for line, in the plain form and in the
styled form. The owner changed four parts on 2026-09-26, and the
comparison takes them out first: the assembled dataset section, the
two lines about the plan agent in "what needs you", the line about the
typed answer in "what leaves this machine", and the prompt. Other tests
check each of the four.

The whole module runs under a refusing socket, and it checks that no
model module was imported. Every survey, file name and number in here
is invented.
"""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import harmonize  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402

GOLDEN = HERE / "golden"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
YELLOW_BILLABLE = "\x1b[33mbillable\x1b[0m"
PROMPT = plan_page.PROMPT.format(name=fx.SURVEY)

# The lines that the owner added on 2026-09-26, as a person reads them.
ADDED = (plan_page.AGENT_HEAD + " (billable).", plan_page.AGENT_TAIL,
         plan_page.ANSWER_LEAVES)

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a plan page test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def _theme_env() -> dict[str, str]:
    """The environment of a styled terminal with the Unicode glyphs."""
    held = {key: value for key, value in os.environ.items()
            if key not in ("GLD_PLAIN", "GLD_THEME",
                           "GLD_SKIPPED_QUESTIONNAIRES")}
    held["GLD_GLYPHS"] = "unicode"
    return held


def run_page(survey: Path, schema: Path, form: str,
             *answers: str | None) -> tuple[int, str]:
    """The screen of one run: the exit code and the text that the
    stream got, with each prompt and each typed answer. No answer is
    the end of input."""
    stream = fx.Capture(tty=form == "styled")
    with mock.patch.dict(os.environ, _theme_env(), clear=True):
        code = harmonize.run(survey, gld_schema=schema,
                             ask=fx.answering(stream, *answers),
                             stream=stream, plain=form == "plain",
                             clock=lambda: fx.CLOCK)
    return code, stream.getvalue()


def visible(line: str) -> str:
    """The words of one line: no color, no clock time, no indent."""
    text = ANSI.sub("", line)
    if text.startswith(fx.CLOCK + " "):
        text = text[len(fx.CLOCK) + 1:]
    return text.strip()


def without_assembled(lines: list[str]) -> list[str]:
    """The lines with the assembled dataset section taken out: the
    blank line and the rule before it, up to the next blank line."""
    for index, text in enumerate(lines):
        if plan_page.ASSEMBLED_RULE in ANSI.sub("", text):
            end = index + 1
            while end < len(lines) and lines[end] != "":
                end += 1
            return lines[:index - 1] + lines[end:]
    raise AssertionError("the page has no assembled dataset section")


def split_at_prompt(lines: list[str]) -> tuple[list[str], list[str]]:
    """The page before the blank line of the prompt, and the rest from
    the prompt line. A page with no prompt is all page."""
    for index, text in enumerate(lines):
        if "Type yes to " in text:
            return lines[:index - 1], lines[index:]
    return list(lines), []


class _Survey(unittest.TestCase):
    """A temp folder with the fixture schema."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)

    def survey(self, state: str) -> Path:
        return fx.build_survey(self.root, state)

    def plain_lines(self, survey: Path) -> list[str]:
        """The plain lines of one run, with the prompt line and the
        typed answer "yes"."""
        held: list[str] = []

        def ask(shown: str) -> str:
            held.append(shown + "yes")
            return "yes"

        code = harmonize.run(survey, gld_schema=self.schema, ask=ask,
                             say=held.append)
        self.assertEqual(0, code)
        return held


# ---------------------------------------------------------------------------
# the page of c104cea, line for line
# ---------------------------------------------------------------------------


class GoldenPageTests(_Survey):

    def check(self, state: str, form: str) -> None:
        golden = (GOLDEN / f"{state}_{form}.txt").read_text(
            encoding="utf-8").split("\n")[:-1]
        code, text = run_page(self.survey(state), self.schema, form)
        self.assertEqual(0, code)
        lines = [line for line in without_assembled(text.split("\n"))
                 if visible(line) not in ADDED]
        page, rest = split_at_prompt(lines)
        old_page, old_rest = split_at_prompt(golden)
        self.assertEqual(old_page, page,
                         f"{state} {form}: the page differs from c104cea")
        # The owner's prompt replaces the prompts of c104cea. c104cea
        # asked no question when no questionnaire exists and part 1 is
        # done; the owner's prompt shows in every state.
        self.assertEqual(PROMPT, visible(rest[0]) + " ")
        self.assertEqual(["Nothing ran.", ""],
                         [visible(line) for line in rest[1:]])
        if state == "none_prepped":
            self.assertEqual([], old_rest)
        else:
            self.assertTrue(visible(old_rest[0]).startswith("Type yes to "))

    def test_every_state_in_the_plain_form(self):
        for state in fx.STATES:
            with self.subTest(state=state):
                self.setUp()
                self.check(state, "plain")

    def test_every_state_in_the_styled_form(self):
        for state in fx.STATES:
            with self.subTest(state=state):
                self.setUp()
                self.check(state, "styled")

    def test_the_golden_prepped_page_is_the_geo_capture(self):
        """The prepped fixture has the numbers of the GEO capture
        (dec/screen.txt): 23 pages, 7 model calls, 199 tasks."""
        text = (GOLDEN / "prepped_plain.txt").read_text(encoding="utf-8")
        self.assertIn("2  encode 3 questionnaires     billable, 23 pages, "
                      "7 model calls, about 90,000 tokens", text)
        self.assertIn("The run has 199 tasks.", text)
        self.assertIn("country code GEO and the year 2024", text)


# ---------------------------------------------------------------------------
# the owner's additions of 2026-09-26
# ---------------------------------------------------------------------------


class AdditionTests(_Survey):

    def test_the_prompt_is_the_owners_words(self):
        self.assertEqual("Type yes to start GEO_2024_LFS, any other "
                         "responses spawns an agent. ", PROMPT)
        _, text = run_page(self.survey("prepped"), self.schema, "styled")
        self.assertIn("\x1b[1m" + PROMPT + "\x1b[0m", text)

    def test_the_agent_lines_follow_the_stop_line(self):
        lines = self.plain_lines(self.survey("prepped"))
        stop = lines.index("The run stops after each section. Press Enter "
                           "to go on, or type q to stop.")
        self.assertEqual([plan_page.AGENT_HEAD + " (billable).",
                          plan_page.AGENT_TAIL], lines[stop + 1:stop + 3])

    def test_billable_in_the_agent_line_is_yellow(self):
        _, text = run_page(self.survey("prepped"), self.schema, "styled")
        self.assertIn(plan_page.AGENT_HEAD + " \x1b[33m(billable)\x1b[0m.",
                      text)

    def test_the_typed_answer_line_ends_what_leaves_this_machine(self):
        for state in ("prepped", "encoded"):
            with self.subTest(state=state):
                self.setUp()
                lines = self.plain_lines(self.survey(state))
                needs = next(index for index, line in enumerate(lines)
                             if "what needs you" in line)
                self.assertEqual([plan_page.ANSWER_LEAVES, ""],
                                 lines[needs - 2:needs])

    def test_the_new_lines_stay_within_99_columns(self):
        for text in ADDED:
            self.assertLessEqual(2 + len(text), 99, text)


# ---------------------------------------------------------------------------
# the facts and the colors
# ---------------------------------------------------------------------------


class FactTests(_Survey):

    def test_the_styled_page_keeps_the_yellow_billable_marks(self):
        _, text = run_page(self.survey("prepped"), self.schema, "styled")
        self.assertEqual(3, text.count(YELLOW_BILLABLE))
        self.assertIn("\x1b[32m✓ done\x1b[0m", text)
        self.assertIn("\x1b[36m╔", text)

    def test_the_plain_page_has_no_color_and_no_box(self):
        _, text = run_page(self.survey("prepped"), self.schema, "plain")
        self.assertNotIn("\x1b", text)
        self.assertNotIn("╔", text)
        self.assertIn(f"{fx.CLOCK} GLD HARMONIZATION - GEO_2024_LFS - plan",
                      text)

    def test_an_encoded_questionnaire_shows_as_done(self):
        """The state of THA: each questionnaire is encoded, so row 2 is
        done and has no billable mark."""
        lines = self.plain_lines(self.survey("encoded"))
        row = [line for line in lines if line.startswith("2  ")]
        self.assertEqual(["2  encode the questionnaires   done"], row)
        self.assertNotIn(plan_page.TOKEN_SENTENCE, lines)
        self.assertIn("You review each section.", lines)

    def test_the_saved_benchmark_rates_remove_the_fetch_lines(self):
        lines = self.plain_lines(self.survey("encoded"))
        self.assertFalse(any("benchmark fetch sends" in line
                             for line in lines))

    def test_the_sections_come_in_the_template_order(self):
        extra = self.schema / "ZZZ"
        extra.mkdir()
        (extra / "VAR-extra.md").write_text("# extra\n", encoding="utf-8")
        self.assertEqual(["SUR", "GEO", "DEM", "EDU", "TRN", "LAB", "MIG",
                          "ZZZ"], plan_page.section_codes(self.schema))

    def test_the_task_count_reads_the_schema_pages(self):
        tasks = plan_page.PlanTasks(self.survey("prepped"), self.schema)
        self.assertEqual({"data preparation": 1, "questionnaire call": 7,
                          "benchmark fetch": 1, "source search": 7,
                          "variable": 176, "Stata check": 7},
                         tasks.breakdown())
        self.assertEqual(199, tasks.total())
        self.assertEqual(1, tasks.done())

    def test_the_page_imports_no_model_module(self):
        # CHANGED (2026-09-26, milestone 1): the test takes the model
        # modules out of sys.modules first, and puts them back after.
        # The plan agent tests in the same process import wb_auth, and
        # this test checks the page alone. The check is the same.
        names = ("model_adapter", "openai", "wb_auth")
        held = {name: sys.modules.pop(name) for name in names
                if name in sys.modules}
        try:
            self.plain_lines(self.survey("prepped"))
            for name in names:
                self.assertNotIn(name, sys.modules)
        finally:
            sys.modules.update(held)


# ---------------------------------------------------------------------------
# the assembled dataset section
# ---------------------------------------------------------------------------


class AssembledDatasetTests(_Survey):

    def section(self, survey: Path) -> list[str]:
        """The plain lines of the section, from its rule up to the
        blank line before the prompt."""
        lines = self.plain_lines(survey)
        start = next(index for index, text in enumerate(lines)
                     if plan_page.ASSEMBLED_RULE in text)
        end = start + 1
        while lines[end] != "":
            end += 1
        # The section sits directly above the prompt: one blank line
        # comes between them.
        self.assertTrue(lines[end + 1].startswith("Type yes to "),
                        lines[end + 1])
        return lines[start:end]

    def replan(self, survey: Path, **changes) -> None:
        prep = fx.work_folder(survey) / "harmonization-prep"
        (prep / "assembly-plan.json").write_text(
            json.dumps(fx.assembly_plan(**changes)), encoding="utf-8")

    def test_the_assembled_case(self):
        survey = self.survey("prepped")
        path = (fx.work_folder(survey.resolve()) / "harmonization-prep"
                / "assembly" / "assembled.dta")
        self.assertEqual([
            "-- the assembled dataset " + "-" * 43,
            "The harmonization uses this assembled dataset:",
            str(path),
            "70,816 rows, 141 columns, one row per person",
            "master    LFS_Persons_2024.dta",
            "merged    LFS_Work_2024.dta, 1:1 on HouseholdID LineNo Quarter",
            "Prep assembled it on 2026-09-24."], self.section(survey))

    def test_the_styled_section_has_a_cyan_rule_and_a_dim_path(self):
        survey = self.survey("prepped")
        _, text = run_page(survey, self.schema, "styled")
        path = str(fx.work_folder(survey.resolve()) / "harmonization-prep"
                   / "assembly" / "assembled.dta")
        self.assertIn("\x1b[36m── the assembled dataset ─", text)
        self.assertIn(f"  \x1b[2m{path}\x1b[0m\n", text)
        self.assertIn("70,816 rows \x1b[2m·\x1b[0m 141 columns "
                      "\x1b[2m·\x1b[0m one row per person", text)

    def test_no_assembly_yet(self):
        self.assertEqual(["-- the assembled dataset " + "-" * 43,
                          plan_page.NO_ASSEMBLY],
                         self.section(self.survey("fresh")))

    def test_a_plan_that_is_not_assembled(self):
        survey = self.survey("prepped")
        self.replan(survey, status="incomplete", no_join=[
            {"dataset": "LFS_Travel_2024.dta", "status": "no_join",
             "reason": "invented"}])
        self.assertEqual(["-- the assembled dataset " + "-" * 43,
                          plan_page.NOT_ASSEMBLED,
                          "left out  LFS_Travel_2024.dta, no join"],
                         self.section(survey))

    def test_a_missing_dataset_file(self):
        survey = self.survey("prepped")
        (fx.work_folder(survey) / "harmonization-prep" / "assembly"
         / "assembled.dta").unlink()
        self.assertEqual(["-- the assembled dataset " + "-" * 43,
                          plan_page.DATASET_MISSING],
                         self.section(survey))

    def test_a_left_out_dataset(self):
        survey = self.survey("prepped")
        self.replan(survey, left_out=[
            {"dataset": "LFS_Old_2023.dta", "status": "not_relevant",
             "reason": "invented"}])
        lines = self.section(survey)
        self.assertIn("left out  LFS_Old_2023.dta, not relevant", lines)
        self.assertEqual("Prep assembled it on 2026-09-24.", lines[-1])

    def test_an_appended_dataset(self):
        survey = self.survey("prepped")
        self.replan(survey, steps=[
            {"n": 1, "operation": "append", "input": "LFS_Q2_2024.dta",
             "key": list(fx.KEY), "expected": "rows add"},
            {"n": 2, "operation": "merge", "input": "LFS_Work_2024.dta",
             "key": list(fx.KEY), "expected": "m:1"}])
        lines = self.section(survey)
        self.assertIn("appended  LFS_Q2_2024.dta, key HouseholdID LineNo "
                      "Quarter", lines)
        self.assertIn("merged    LFS_Work_2024.dta, m:1 on HouseholdID "
                      "LineNo Quarter", lines)

    def test_a_long_key_stays_within_99_columns(self):
        survey = self.survey("prepped")
        key = [f"IdentifierColumn{number:02d}" for number in range(12)]
        self.replan(survey, steps=[
            {"n": 1, "operation": "merge", "input": "LFS_Work_2024.dta",
             "key": key, "expected": "1:1"}])
        _, text = run_page(survey, self.schema, "styled", "yes")
        path = str(fx.work_folder(survey.resolve()) / "harmonization-prep"
                   / "assembly" / "assembled.dta")
        section = text.split("the assembled dataset", 1)[1]
        section = section.split("Type yes to ", 1)[0]
        for line in ANSI.sub("", section).split("\n"):
            if line.strip() != path:
                self.assertLessEqual(len(line), 99, line)
        self.assertIn("IdentifierColumn11", section)

    def test_the_counts_come_from_the_header_when_the_plan_lacks_them(self):
        import pandas  # noqa: PLC0415
        import pyreadstat  # noqa: PLC0415

        survey = self.survey("prepped")
        self.replan(survey, stata={"status": "saved"})
        dataset = (fx.work_folder(survey) / "harmonization-prep"
                   / "assembly" / "assembled.dta")
        pandas.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}).to_stata(
            dataset, write_index=False)
        calls: list[dict] = []
        real = pyreadstat.read_dta

        def spy(*args, **kwargs):
            calls.append(kwargs)
            return real(*args, **kwargs)

        with mock.patch.object(pyreadstat, "read_dta", spy):
            lines = self.section(survey)
        self.assertIn("3 rows, 2 columns, one row per person", lines)
        self.assertEqual([{"metadataonly": True}], calls)

    def test_an_unreadable_header_leaves_the_counts_out(self):
        survey = self.survey("prepped")
        self.replan(survey, stata={"status": "saved"})
        lines = self.section(survey)
        self.assertIn("one row per person", lines)


if __name__ == "__main__":
    unittest.main()
