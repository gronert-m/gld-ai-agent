"""Tests for the plan page of milestone 1 (plan_page.py).

The golden files in golden/ are the expected screens for the fixture
surveys of plan_fixtures.py, in the plain form and in the styled form.
Each screen is one run that answers yes: the page, the prompt and the
yes. The page must match its file line for line. The temporary folder
of the test shows as <root> in the files.

CHANGED (2026-09-26, planning agent): a yes now saves the assembled
dataset in plan.json. A state with no assembled dataset ("fresh" and
"none") prints one more line after the yes and exits 1. The golden
files of these two states hold that line, and the tests expect exit 1
there. The other golden files did not change.

CHANGED (2026-09-26, no encode): the golden files were the pages of
c104cea (make_golden.py wrote them from the c104cea code). The test
took the owner's additions out of the page before it compared them.
The owner stopped the questionnaire encoding, so the page is no longer
the c104cea page. The new files hold the whole expected screen, the
additions too. The check is stronger: it compares every line.

CHANGED (2026-10-15, reply style): the six styled golden files changed in
one place each. The prompt "Type yes to start ..." starts with "\x1b[36m"
(cyan) in place of "\x1b[1m" (bold), because every question has the
question color of theme.py. Owner, 2026-10-15: "they should be all
consistent, when asking spawn agent, there is a color right?... make sure
we do that". A diff of the old and the new files holds only that code.
The plain files did not change.

The whole module runs under a refusing socket, and it checks that no
model module was imported. Every survey, file name and number in here
is invented.
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import harmonize  # noqa: E402
import plan_choices  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402

GOLDEN = HERE / "golden"
# The temporary folder of a test, as the golden files show it.
ROOT_MARK = "<root>"
# A path under the temporary folder after rooted(): ROOT_MARK and the
# characters up to the first space, quote or escape code.
ROOT_PATH = re.compile(re.escape(ROOT_MARK) + r"[^\s'\"\x1b]*")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
YELLOW_BILLABLE = "\x1b[33mbillable\x1b[0m"
PROMPT = plan_page.PROMPT.format(name=fx.SURVEY)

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
    with mock.patch.dict(os.environ, _theme_env(), clear=True), \
            fx.no_process():
        code = harmonize.run(survey, gld_schema=schema,
                             ask=fx.answering(stream, *answers),
                             stream=stream, plain=form == "plain",
                             clock=lambda: fx.CLOCK)
    return code, stream.getvalue()


def rooted(text: str, root: Path) -> str:
    """The screen with the temporary folder replaced by ROOT_MARK, and '/'
    between the parts of each path under it.

    CHANGED (2026-10-10, kb-c7-win3): the helper also turns each backslash
    into '/' in a path that starts at ROOT_MARK (ROOT_PATH). In K4 run 8 on
    the owner's Windows laptop, the screen showed the assembled dataset as
    <root>\\GEO_2024_LFS\\...\\assembled.dta, and the golden files hold
    <root>/GEO_2024_LFS/.../assembled.dta. The page is correct: a Windows
    person sees a Windows path. A backslash outside such a path stays."""
    for form in (str(Path(root).resolve()), str(root)):
        text = text.replace(form, ROOT_MARK)
    return ROOT_PATH.sub(lambda found: found.group(0).replace("\\", "/"),
                         text)


def yes_code(state: str) -> int:
    """The exit code of a yes: 0 when the state has an assembled dataset
    to save, 1 otherwise."""
    return 0 if state in fx.ASSEMBLED_STATES else 1


def golden_screen(root: Path, survey: Path, schema: Path, state: str,
                  form: str, case: unittest.TestCase) -> None:
    """Check the screen of one run that answers yes against its golden
    file."""
    golden = (GOLDEN / f"{state}_{form}.txt").read_text(encoding="utf-8")
    code, text = run_page(survey, schema, form, "yes")
    # CHANGED (2026-09-26, planning agent): the code was 0 in each state.
    case.assertEqual(yes_code(state), code)
    case.assertEqual(golden, rooted(text, root),
                     f"{state} {form}: the screen differs from the golden "
                     "file")


class _Survey(unittest.TestCase):
    """A temp folder with the fixture schema."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)

    def survey(self, state: str) -> Path:
        return fx.build_survey(self.root, state)

    def plain_lines(self, survey: Path, code: int = 0,
                    last: str | None = None) -> list[str]:
        """The plain lines of one run, with the prompt line and the
        typed answer "yes". The yes must end the command with ``code``.

        CHANGED (2026-09-26, planning agent): the code was always 0. A
        yes with no assembled dataset now exits 1 with NO_DATASET as the
        last line, and the helper checks that line too.
        CHANGED (2026-10-18, dataset record): ``last`` gives another last
        line of an exit 1 (MISSING_DATASET for a missing file). The
        default stays NO_DATASET."""
        held: list[str] = []

        def ask(shown: str) -> str:
            held.append(shown + "yes")
            return "yes"

        with fx.no_process():
            exit_code = harmonize.run(survey, gld_schema=self.schema,
                                      ask=fx.limited(ask, 1),
                                      say=held.append)
        self.assertEqual(code, exit_code)
        if code:
            self.assertEqual(last or harmonize.NO_DATASET, held[-1])
        return held


# ---------------------------------------------------------------------------
# the expected screen, line for line
# ---------------------------------------------------------------------------


class ScreenInputTests(unittest.TestCase):

    def test_callback_none_is_end_of_input(self):
        screen = plan_page.Screen(say=lambda _line: None,
                                  ask=lambda _prompt: None)
        self.assertIsNone(screen.ask("prompt"))
        self.assertFalse(screen.asking)


class NoProcessTests(unittest.TestCase):
    """Added (2026-10-10, kb-c7-win2): the message of fx.no_process names
    each refused start with its command and its frames. In K4 run 7 on the
    owner's Windows laptop the message was "subprocess.Popen,
    subprocess.Popen" only. A refused start starts no process, because the
    refusal comes before the start. Only the last test starts one process,
    after its block.

    CHANGED (2026-10-10, kb-c7-win2 round 1): the tests looked for the
    quoted list items, for example "'-c'". On Windows, subprocess makes
    one command line from the list (list2cmdline) before the audit event,
    so the message holds 'C:\\...\\python.exe -c pass' and no "'-c'".
    The tests now look for each word with a quote or a space on each side
    (_word). This fits the list form and the command line form."""

    @staticmethod
    def _word(word: str) -> str:
        """A regex for one word of the command in the message: '-c' in
        the list form (macOS, Linux), or -c in the command line (Windows)."""
        return rf"[' ]{re.escape(word)}[' ]"

    def test_a_start_fails_the_block_and_names_the_command_and_the_line(self):
        with self.assertRaises(AssertionError) as caught:
            with fx.no_process():
                line = sys._getframe().f_lineno + 2
                with self.assertRaisesRegex(AssertionError, self._word("-c")):
                    subprocess.run([sys.executable, "-c", "pass"], check=False)
        message = str(caught.exception)
        self.assertTrue(message.startswith("the command started a process:"),
                        message)
        self.assertIn("subprocess.Popen", message)
        self.assertRegex(message, self._word("-c"))
        self.assertRegex(message, self._word("pass"))
        self.assertIn("repository frame Codes/harmonization/tests/"
                      f"test_plan_page.py:{line};", message)
        # The innermost frame outside the repository is the start itself.
        self.assertRegex(message, r"outside frames .*subprocess\.py:\d+$")

    def test_a_caught_start_still_fails_the_block(self):
        with self.assertRaises(AssertionError) as caught:
            with fx.no_process():
                try:
                    os.system("invented-command --invented-flag")
                except AssertionError:
                    pass
        message = str(caught.exception)
        self.assertIn("os.system 'invented-command --invented-flag'", message)
        self.assertIn("test_plan_page.py:", message)

    def test_each_start_has_its_own_line(self):
        with self.assertRaises(AssertionError) as caught:
            with fx.no_process():
                for flag in ("-c", "-V"):
                    try:
                        subprocess.run([sys.executable, flag, "pass"],
                                       check=False)
                    except AssertionError:
                        pass
        lines = str(caught.exception).split("\n")
        self.assertEqual(3, len(lines))
        self.assertRegex(lines[1], self._word("-c"))
        self.assertRegex(lines[2], self._word("-V"))

    def test_a_block_with_no_start_passes(self):
        with fx.no_process():
            self.assertEqual(3, len("abc"))
        # After the block, a start is not refused.
        done = subprocess.run([sys.executable, "-c", "pass"], check=False)
        self.assertEqual(0, done.returncode)


class GoldenPageTests(_Survey):

    def check(self, state: str, form: str) -> None:
        golden_screen(self.root, self.survey(state), self.schema, state,
                      form, self)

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
        """The prepped fixture has the sections and the country of the
        GEO capture (dec/screen.txt)."""
        # CHANGED (2026-09-26, no encode): the test asserted the encode
        # row (23 pages, 7 model calls) and 199 tasks. The owner stopped
        # the encoding, so the row and its 7 tasks are gone.
        text = (GOLDEN / "prepped_plain.txt").read_text(encoding="utf-8")
        self.assertIn("2  find the sources            billable, 7 sections, "
                      "one model session each", text)
        self.assertIn("3  code 7 sections             billable, 176 "
                      "variables, one model session each", text)
        self.assertIn("The run has 192 tasks.", text)
        # CHANGED (2026-09-26, short intro): the test also asserted the
        # line "country code GEO and the year 2024". That line was in
        # "what leaves this machine", and the owner removed the section.


def windows_screen(text: str, root: Path) -> str:
    """The screen of the Mac as Windows prints it: each path under the
    temporary folder has a backslash between its parts after the folder.
    The folder itself stays, so rooted() still finds it.

    CHANGED (2026-10-10, kb-c7-win3 round 1): the path after the folder
    started only with '/'. On Windows the screen already has a backslash
    there, so the helper did not find the path. It now finds a path that
    starts with '/' or a backslash, and gives a Windows screen unchanged."""
    for form in (str(Path(root).resolve()), str(root)):
        path = re.compile(re.escape(form) + r"([/\\][^\s'\"\x1b]*)")
        if path.search(text):
            return path.sub(
                lambda found: form + found.group(1).replace("/", "\\"), text)
    return text


class RootedTests(unittest.TestCase):
    """Added (2026-10-10, kb-c7-win3): rooted() gives each path under the
    temporary folder with '/' between its parts. In K4 run 8 on the
    owner's Windows laptop, the eight golden subtests of the assembled
    states failed. The screen showed the dataset path as
    <root>\\GEO_2024_LFS\\...\\assembled.dta, and the golden files hold
    <root>/GEO_2024_LFS/.../assembled.dta. A backslash outside such a
    path stays. The roots and the paths here are invented."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_a_windows_path_after_the_root_uses_slashes(self):
        text = f"11:23:45 {self.root}\\GEO_2024_LFS\\a.dta\n"
        self.assertEqual("11:23:45 <root>/GEO_2024_LFS/a.dta\n",
                         rooted(text, self.root))

    def test_a_styled_windows_path_keeps_its_escape_codes(self):
        text = f"  \x1b[2m{self.root}\\GEO_2024_LFS\\a.dta\x1b[0m\n"
        self.assertEqual("  \x1b[2m<root>/GEO_2024_LFS/a.dta\x1b[0m\n",
                         rooted(text, self.root))

    def test_a_backslash_outside_the_root_path_stays(self):
        text = (f'use "{self.root}\\GEO_2024_LFS\\a.dta", clear\n'
                'use "C:\\Data\\b.dta", clear\n'
                'keep if regexm(x, "^\\d+$")\n'
                f"{self.root}\\a.dta \\ b\n")
        self.assertEqual('use "<root>/GEO_2024_LFS/a.dta", clear\n'
                         'use "C:\\Data\\b.dta", clear\n'
                         'keep if regexm(x, "^\\d+$")\n'
                         "<root>/a.dta \\ b\n",
                         rooted(text, self.root))

    def test_a_mac_path_after_the_root_stays_the_same(self):
        text = f"{self.root}/GEO_2024_LFS/a.dta\n"
        self.assertEqual("<root>/GEO_2024_LFS/a.dta\n",
                         rooted(text, self.root))


class WindowsGoldenPageTests(_Survey):
    """Added (2026-10-10, kb-c7-win3): a screen as Windows prints it
    (windows_screen) matches the same golden file as the Mac screen, and a
    Windows screen with another file still differs."""

    def windows(self, state: str, form: str) -> tuple[str, str]:
        """The golden file and the Windows form of the screen."""
        golden = (GOLDEN / f"{state}_{form}.txt").read_text(encoding="utf-8")
        _code, text = run_page(self.survey(state), self.schema, form, "yes")
        shown = windows_screen(text, self.root)
        # CHANGED (2026-10-10, kb-c7-win3 round 1): the helper also asserted
        # that the Windows form differs from the screen. On Windows the
        # screen is already in the Windows form, so the two are equal, and
        # the assertion failed in each test of this class. The assertion
        # below still makes sure that the screen has a Windows path. On the
        # Mac the screen has no backslash path, so the forms still differ.
        self.assertIn("\\GEO_2024_LFS\\", shown)
        return golden, shown

    def test_a_windows_screen_of_each_assembled_state_is_its_golden(self):
        for state in fx.ASSEMBLED_STATES:
            for form in ("plain", "styled"):
                with self.subTest(state=state, form=form):
                    self.setUp()
                    golden, shown = self.windows(state, form)
                    self.assertEqual(golden, rooted(shown, self.root))

    def test_a_windows_screen_with_another_file_still_differs(self):
        golden, shown = self.windows("prepped", "plain")
        other = shown.replace("\\assembled.dta", "\\other.dta")
        self.assertNotEqual(shown, other)
        self.assertNotEqual(golden, rooted(other, self.root))
        self.assertIn("<root>/GEO_2024_LFS/", rooted(other, self.root))


# ---------------------------------------------------------------------------
# the owner's additions of 2026-09-26
# ---------------------------------------------------------------------------


class AdditionTests(_Survey):

    def test_the_prompt_is_the_owners_words(self):
        self.assertEqual("Type yes to start GEO_2024_LFS, any other "
                         "responses spawns an agent. ", PROMPT)
        _, text = run_page(self.survey("prepped"), self.schema, "styled")
        # CHANGED (2026-10-15, reply style): the prompt is cyan, the
        # question color of theme.py. It was bold ("\x1b[1m").
        self.assertIn("\x1b[36m" + PROMPT + "\x1b[0m", text)
        self.assertNotIn("\x1b[1m" + PROMPT, text)

    def test_no_state_shows_the_two_removed_sections(self):
        """The owner removed "what leaves this machine" and "what needs
        you" (2026-09-26). No state and no form shows their lines."""
        # CHANGED (2026-09-26, short intro): this test replaces
        # test_the_agent_lines_follow_the_stop_line,
        # test_billable_in_the_agent_line_is_yellow,
        # test_the_typed_answer_line_ends_what_leaves_this_machine and
        # test_the_new_lines_stay_within_99_columns. They checked lines
        # of the two sections, and the owner removed the sections.
        gone = ("what leaves this machine", "what needs you",
                "World Bank gateway", "benchmark fetch sends",
                "You review each section", "Press Enter to go on",
                "Ctrl-C stops", "no time limit", "(billable)")
        for state in fx.STATES:
            for form in ("plain", "styled"):
                with self.subTest(state=state, form=form):
                    self.setUp()
                    _, text = run_page(self.survey(state), self.schema,
                                       form, "yes")
                    for words in gone:
                        self.assertNotIn(words, text)


# ---------------------------------------------------------------------------
# the facts and the colors
# ---------------------------------------------------------------------------


class FactTests(_Survey):

    def test_the_styled_page_keeps_the_yellow_billable_marks(self):
        # CHANGED (2026-09-26, no encode): the count was 3. The encode
        # row had the third mark, and the owner removed the row.
        _, text = run_page(self.survey("prepped"), self.schema, "styled")
        self.assertEqual(2, text.count(YELLOW_BILLABLE))
        self.assertIn("\x1b[32m✓ done\x1b[0m", text)
        self.assertIn("\x1b[36m╔", text)

    def test_the_plain_page_has_no_color_and_no_box(self):
        _, text = run_page(self.survey("prepped"), self.schema, "plain")
        self.assertNotIn("\x1b", text)
        self.assertNotIn("╔", text)
        self.assertIn(f"{fx.CLOCK} GLD HARMONIZATION - GEO_2024_LFS - plan",
                      text)

    def test_no_state_shows_the_encoding(self):
        """The owner stopped the questionnaire encoding (2026-09-26).
        No state shows the encode row or a line that only the encoding
        had, and the rows are 1 to 3."""
        # CHANGED (2026-09-26, no encode): this test replaces
        # test_an_encoded_questionnaire_shows_as_done. That test checked
        # the encode row, which the owner removed.
        gone = ("encode", "questionnaire call", "doc-review",
                "The token numbers", "You answer yes or no")
        for state in fx.STATES:
            with self.subTest(state=state):
                self.setUp()
                lines = self.plain_lines(self.survey(state),
                                         yes_code(state))
                for words in gone:
                    self.assertFalse(any(words in line for line in lines),
                                     words)
                # CHANGED (2026-09-26, short intro): the test also
                # asserted the line "You review each section.". That
                # line was in "what needs you", and the owner removed
                # the section.
                self.assertEqual(["1", "2", "3"],
                                 [line[0] for line in lines
                                  if re.match(r"\d  \S", line)])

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
        # CHANGED (2026-09-26, no encode): the count had 7 questionnaire
        # calls and 199 tasks. The run encodes no questionnaire now.
        tasks = plan_page.PlanTasks(self.survey("prepped"), self.schema)
        self.assertEqual({"data preparation": 1, "benchmark fetch": 1,
                          "source search": 7, "variable": 176,
                          "Stata check": 7}, tasks.breakdown())
        self.assertEqual(192, tasks.total())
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

    def section(self, survey: Path, code: int = 0,
                last: str | None = None) -> list[str]:
        """The plain lines of the section, from its rule up to the
        blank line before the prompt. ``code`` and ``last`` are the exit
        code and the last line of the yes (see plain_lines)."""
        lines = self.plain_lines(survey, code, last)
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
                         self.section(self.survey("fresh"), 1))

    def test_a_plan_that_is_not_assembled(self):
        survey = self.survey("prepped")
        self.replan(survey, status="incomplete", no_join=[
            {"dataset": "LFS_Travel_2024.dta", "status": "no_join",
             "reason": "invented"}])
        # CHANGED (2026-10-30, assembled.dta only): with assembled.dta in
        # its place, the page shows the file and not NOT_ASSEMBLED. Before,
        # the page showed NOT_ASSEMBLED beside the file. NOT_ASSEMBLED stays
        # for a plan that is not assembled with no file. Owner, 2026-10-30: "The harmonization should only check assembled.dta".
        shown = self.section(survey, 0)
        self.assertNotIn(plan_page.NOT_ASSEMBLED, shown)
        self.assertIn("The harmonization uses this assembled dataset:", shown)
        (fx.work_folder(survey) / "harmonization-prep" / "assembly"
         / "assembled.dta").unlink()
        self.assertEqual(["-- the assembled dataset " + "-" * 43,
                          plan_page.NOT_ASSEMBLED,
                          "left out  LFS_Travel_2024.dta, no join"],
                         self.section(survey, 1))

    def test_a_missing_dataset_file(self):
        survey = self.survey("prepped")
        (fx.work_folder(survey) / "harmonization-prep" / "assembly"
         / "assembled.dta").unlink()
        # CHANGED (2026-10-18, dataset record): the yes ended with
        # NO_DATASET. It now ends with MISSING_DATASET, which names the
        # file and says to run harmonization-prep.
        last = plan_choices.MISSING_DATASET.format(path=plan_page.durable(
            str(plan_choices.canonical_dataset(survey.resolve()))))
        self.assertEqual(["-- the assembled dataset " + "-" * 43,
                          plan_page.DATASET_MISSING],
                         self.section(survey, 1, last))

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
