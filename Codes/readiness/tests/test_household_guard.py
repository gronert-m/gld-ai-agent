"""No tool that the model can call reads household-heads.csv (2026-10-03).

Owner, 2026-10-03: "the household id should he stored somewhere but not in
the output bec its too long but if i pull it up i should be able to see the
hhid." The harmonization run writes household-heads.csv with the hhid and
the pid. The file stays on this machine. These tests plant the file, with
invented ids, in an invented survey, and call each tool family that reads a
file: the readiness chat, the prep chat, the planning agent (the plan
stage), the GLD audit pack, the pipeline and code-change rules, wba, the
doc check intake and the note tool write_readme (in the three chats and in
the card conversation of the harmonization agents). Each answer is
household_guard.REFUSAL, or holds it, and holds no id. The data check
leaves the file out of its inventory, so its
reports hold no id. Each family is also tested in the other direction: a
file with another name still reads. The harmonization agents' file and
document tools are tested in
Codes/harmonization/tests/test_household_list.py.

Every survey, file, id and value in here is invented. No model call and no
network call happen.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent
CODES = READINESS.parent
REPO = CODES.parent
for _folder in (READINESS, CODES / "assembly", CODES / "assembly" / "tests",
                CODES / "docreview", REPO / "wba"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import assembly_fixtures as fixtures  # noqa: E402
import household_guard as guard  # noqa: E402
import pipeline_source  # noqa: E402
import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402

REFUSAL = guard.REFUSAL
# The invented ids of the planted household list. No answer may hold one.
IDS = ("HHID_PLANTED_5108_A", "PID_PLANTED_7731_1", "930000000000000101")
LIST_TEXT = ("hhid,pid,before,after,reason\n"
             "HHID_PLANTED_5108_A,PID_PLANTED_7731_1,2,1,no head\n"
             "930000000000000101,PID_PLANTED_7731_1,1,5,two or more heads\n")
ATTEMPT = "Work/harmonization/variables/relationharm/attempts/x-1"
PLANTED = f"{ATTEMPT}/household-heads.csv"
# A file with another name and invented text. It must still read.
OTHER = "Work/notes.csv"
OTHER_TEXT = "name,note\nINVENTED_NOTE_ROW,an invented note\n"


def plant(survey: Path) -> None:
    """The household list and the other file, in the invented survey."""
    path = survey / PLANTED
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(LIST_TEXT, encoding="utf-8")
    (survey / OTHER).write_text(OTHER_TEXT, encoding="utf-8")


def file_calls(path: str) -> dict[str, dict]:
    """The survey tools that open a file, with the arguments that open
    ``path``. Each one answers before any question to the person."""
    return {
        "read_document": {"path": path},
        "search_document": {"path": path, "phrase": "PLANTED"},
        "inspect_file": {"path": path, "mode": "text"},
        "describe_dataset": {"path": path},
        "value_shapes": {"path": path, "column": "hhid"},
        "profile_dataset": {"path": path},
        "compare_datasets": {"path_a": path, "path_b": OTHER},
        "tabulate_column": {"path": path, "column": "hhid"},
        "preview_rows": {"path": path},
        "file_hash": {"path": path},
        "variable_profile": {"path": path},
        "convert_document": {"path": path},
        "rename_file": {"path": path, "new_name": "heads.csv"},
        "move_file": {"path": path, "destination": "Work"},
        "copy_file": {"path": path, "destination": "Work"},
    }


class TheGuardTests(unittest.TestCase):
    """household_guard.named and refused, in both directions."""

    def test_the_name_counts_in_each_form(self):
        for path in ("household-heads.csv", "HOUSEHOLD-HEADS.CSV",
                     "Work/x/household-heads.csv", "Work\\x\\household-heads.csv",
                     "household-heads.csv.", "household-heads.csv ",
                     "C:household-heads.csv", "household-heads.csv::$DATA",
                     Path("a") / "Household-Heads.csv"):
            with self.subTest(path=path):
                self.assertTrue(guard.named(path))
        # The other direction: another name is not the household list.
        for path in ("household-heads.csv.bak", "my-household-heads.csv",
                     "household-heads.tsv", "heads.csv", "", None,
                     "Work/household-heads.csv/notes.txt"):
            with self.subTest(path=path):
                self.assertFalse(guard.named(path))

    def test_a_link_with_another_name_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "household-heads.csv").write_text(LIST_TEXT, encoding="utf-8")
            (folder / "notes.csv").write_text(OTHER_TEXT, encoding="utf-8")
            try:
                (folder / "heads-link.csv").symlink_to(folder / "household-heads.csv")
            except (OSError, NotImplementedError):
                self.skipTest("this system makes no symbolic link")
            self.assertTrue(guard.refused(folder / "heads-link.csv"))
            self.assertFalse(guard.refused(folder / "notes.csv"))
            with self.assertRaises(guard.Refused) as caught:
                guard.check(folder / "heads-link.csv")
            self.assertEqual(REFUSAL, str(caught.exception))
            guard.check(folder / "notes.csv")

    def test_the_harmonization_run_and_the_guard_use_one_name(self):
        sys.path.insert(0, str(CODES / "harmonization"))
        try:
            import proposal_review  # noqa: PLC0415
        finally:
            sys.path.remove(str(CODES / "harmonization"))
        self.assertEqual(proposal_review.HOUSEHOLD_LIST, guard.NAME)


class _Chat(unittest.TestCase):
    """An invented survey with .dta datasets, the planted household list,
    and the tools of one chat stage."""

    STAGE = "readiness"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.survey = fixtures.build(self.root)
        plant(self.survey)
        self.prep = self.root / "prep"
        self.prep.mkdir()
        environment = mock.patch.dict(os.environ, {
            "WB_TEAM_NAME": "gld-test",
            "GLD_READINESS_CONFIG": str(self.root / "no-settings.json"),
            "GLD_USAGE_LEDGER": str(self.root / "ledger.json")})
        environment.start()
        self.addCleanup(environment.stop)
        # A gated tool must answer before it asks. A question fails the test.
        asked = mock.patch("builtins.input", side_effect=AssertionError(
            "a tool asked the person before it refused"))
        asked.start()
        self.addCleanup(asked.stop)
        self.schemas, self.dispatch = rc.build_tools(
            None, None, survey_root=self.survey, stage=self.STAGE,
            code_changes=self.STAGE != "readiness", prep_dir=self.prep)
        self.names = {schema["name"] for schema in self.schemas}

    def assert_refused(self, answer, where):
        text = answer if isinstance(answer, str) else json.dumps(answer, default=str)
        self.assertIn(REFUSAL, text, where)
        for value in IDS:
            self.assertNotIn(value, text, where)

    def check_survey_tools(self):
        """Each file tool of the survey refuses the household list with the
        one plain line, and reads the other file."""
        checked = 0
        for name, args in file_calls(PLANTED).items():
            if name not in self.names:
                continue
            with self.subTest(tool=name):
                answer = self.dispatch(name, args)
                self.assertEqual(REFUSAL, answer)
                self.assert_refused(answer, name)
                checked += 1
        self.assertGreaterEqual(checked, 12)
        # The list of the folder names the file and holds no id.
        listing = self.dispatch("list_files", {"subfolder": ATTEMPT})
        self.assertIn("household-heads.csv", listing)
        for value in IDS:
            self.assertNotIn(value, listing)
        # The other direction: a file with another name still reads.
        self.assertIn("INVENTED_NOTE_ROW",
                      self.dispatch("read_document", {"path": OTHER}))
        self.assertIn("INVENTED_NOTE_ROW",
                      self.dispatch("search_document",
                                    {"path": OTHER, "phrase": "INVENTED"}))
        self.assertIn("INVENTED_NOTE_ROW",
                      self.dispatch("inspect_file", {"path": OTHER, "mode": "text"}))

    def check_pack(self):
        """The GLD audit pack refuses the household list as its data file."""
        self.assertIn("analyze_gld_classification", self.names)
        answer = self.dispatch("analyze_gld_classification", {
            "classification": "isic", "data_path": PLANTED, "variable": "hhid"})
        self.assert_refused(answer, "analyze_gld_classification")
        self.assertEqual("Refused", json.loads(answer)["error_type"])
        answer = self.dispatch("run_gld_audit", {"root": PLANTED})
        self.assert_refused(answer, "run_gld_audit")
        # The other direction: another csv is read (its column is not there).
        answer = json.loads(self.dispatch("analyze_gld_classification", {
            "classification": "isic", "data_path": OTHER, "variable": "nocolumn"}))
        self.assertNotIn(REFUSAL, json.dumps(answer))

    def check_pipeline_tools(self):
        """The pipeline tools refuse the name in the repository too."""
        answer = self.dispatch("read_pipeline_file",
                               {"path": "Codes/household-heads.csv"})
        self.assertIn(REFUSAL, answer)


class TheReadinessChatTests(_Chat):
    STAGE = "readiness"

    def test_each_file_tool_refuses_the_household_list(self):
        self.check_survey_tools()
        self.check_pack()
        self.check_pipeline_tools()


class ThePrepChatTests(_Chat):
    STAGE = "prep"

    def test_each_file_tool_refuses_the_household_list(self):
        self.check_survey_tools()
        self.check_pack()
        self.check_pipeline_tools()

    def test_the_prep_tools_refuse_the_household_list_as_a_dataset(self):
        name = "household-heads.csv"
        calls = {
            "describe_datasets": {"dataset": name},
            "measure_key": {"dataset": name, "columns": ["hhid"]},
            "explain_duplicates": {"dataset": name, "key": ["hhid"]},
            "compare_columns": {"file_a": name, "file_b": "hh.dta",
                                "column": "hhid"},
            "measure_link": {"file_a": name, "columns_a": ["hhid"],
                             "file_b": "hh.dta", "columns_b": ["hhid"]},
        }
        for tool, args in calls.items():
            with self.subTest(tool=tool):
                self.assertIn(tool, self.names)
                self.assertEqual(REFUSAL, self.dispatch(tool, args))
        # The other direction: a dataset of Data/Stata still reads.
        answer = self.dispatch("describe_datasets", {"dataset": "hh.dta"})
        self.assertNotIn(REFUSAL, answer)
        self.assertIn("hhid", answer)


class ThePlanningAgentTests(_Chat):
    """The plan stage is the planning agent. It has the tools of prep."""

    STAGE = "plan"

    def test_each_file_tool_refuses_the_household_list(self):
        self.check_survey_tools()
        self.check_pack()
        self.check_pipeline_tools()
        self.assertEqual(REFUSAL, self.dispatch(
            "describe_datasets", {"dataset": "household-heads.csv"}))


class TheDirectCallTests(unittest.TestCase):
    """A direct call of a survey tool raises Refused with the line, and a
    link with another name is refused too."""

    def test_a_direct_call_and_a_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "ZZZ_2099_LFS"
            survey.mkdir()
            plant(survey)
            tools = survey_tools.SurveyTools(survey)
            with self.assertRaises(guard.Refused) as caught:
                tools.read_document(PLANTED)
            self.assertEqual(REFUSAL, str(caught.exception))
            self.assertEqual(REFUSAL, tools.inspect_file(PLANTED))
            rows = survey_tools.document_rows(survey / PLANTED)
            self.assertEqual(((), REFUSAL), (rows.rows, rows.problem))
            try:
                (survey / "Work" / "heads-link.csv").symlink_to(survey / PLANTED)
            except (OSError, NotImplementedError):
                self.skipTest("this system makes no symbolic link")
            with self.assertRaises(guard.Refused):
                tools.read_document("Work/heads-link.csv")
            self.assertEqual(REFUSAL, tools.inspect_file("Work/heads-link.csv"))
            rows = survey_tools.document_rows(survey / "Work" / "heads-link.csv")
            self.assertEqual(REFUSAL, rows.problem)
            # The other direction: the file with another name gives rows.
            rows = survey_tools.document_rows(survey / OTHER)
            self.assertIsNone(rows.problem)
            self.assertIn("INVENTED_NOTE_ROW",
                          "\n".join(row.line() for row in rows.rows))


# An invented note for the note tool.
NOTE = "An invented note about the head rule."


class _Screen:
    """The screen of a card conversation. It keeps each line and each
    question, and it answers each question with ``answer``."""

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.lines: list[str] = []
        self.asked: list[str] = []
        self.colors: list = []

    def blank(self) -> None:
        self.lines.append("")

    def line(self, text, indent=0) -> None:  # noqa: ARG002
        self.lines.append(str(text))

    def ask(self, prompt, color=None):
        # CHANGED (2026-10-15, reply style): ``color`` is new. The card
        # conversation now passes the question color of theme.py, as
        # plan_page.Screen.ask takes it. The fake keeps it in ``colors``.
        self.asked.append(prompt)
        self.colors.append(color)
        return self.answer

    def end_prompt_line(self) -> None:
        pass


def load_card_conversation():
    folder = str(CODES / "harmonization")
    sys.path.insert(0, folder)
    try:
        import card_conversation  # noqa: PLC0415
    finally:
        sys.path.remove(folder)
    return card_conversation


class TheNoteToolTests(unittest.TestCase):
    """write_readme refuses household-heads.csv before any read.

    The note tool is in the readiness chat, the prep chat, the planning
    agent and the card conversation of the harmonization agents. Before the
    guard, an edit after a typed yes wrote the ids to
    household-heads.history.txt, and read_document, inspect_file and
    search_document gave that file to the model. Each mode (create, add,
    edit) gets the exact name, another case, a trailing dot and a link with
    another name. The answer is REFUSAL, nothing is asked, no history file
    exists, no file other than the list holds an id, and the list keeps its
    bytes. The other direction: readme.txt next to the list still writes in
    each mode."""

    MODES = ("create", "add", "edit")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.survey = fixtures.build(self.root)
        plant(self.survey)
        self.attempt = self.survey / ATTEMPT
        self.heads = self.survey / PLANTED
        self.list_bytes = self.heads.read_bytes()
        # The readiness metadata folder, where the card conversation finds
        # it. The change records of a write go there.
        self.meta = self.survey / "Work" / "harmonization-readiness" / "metadata"
        self.meta.mkdir(parents=True)
        self.prep = self.root / "prep"
        self.prep.mkdir()
        self.names = ["household-heads.csv", "Household-Heads.CSV",
                      "household-heads.csv."]
        self.link = self.attempt / "heads-note.txt"
        try:
            self.link.symlink_to(self.heads)
            self.names.append(self.link.name)
        except (OSError, NotImplementedError):
            pass
        self.before = sorted(path.name for path in self.attempt.iterdir())
        environment = mock.patch.dict(os.environ, {
            "WB_TEAM_NAME": "gld-test",
            "GLD_READINESS_CONFIG": str(self.root / "no-settings.json"),
            "GLD_USAGE_LEDGER": str(self.root / "ledger.json")})
        environment.start()
        self.addCleanup(environment.stop)

    def calls(self):
        """Each mode with each form of the name, in the attempt folder."""
        return [(mode, name) for mode in self.MODES for name in self.names]

    def assert_refused_and_untouched(self, answer, where):
        self.assertEqual(REFUSAL, answer, where)
        self.assertEqual([], sorted(path.name for path in
                                    self.attempt.glob("*.history.txt")), where)
        self.assertEqual(self.before,
                         sorted(path.name for path in self.attempt.iterdir()),
                         where)
        self.assertEqual(self.list_bytes, self.heads.read_bytes(), where)
        self.assert_no_copy(where)

    def assert_no_copy(self, where):
        """No file of the survey, other than the list, holds an id. The
        change records in the metadata folder are files of the survey."""
        for path in self.survey.rglob("*"):
            if path == self.heads or path.is_symlink() or not path.is_file():
                continue
            data = path.read_bytes()
            for value in IDS:
                self.assertNotIn(value.encode(), data, f"{where}: {path}")

    def assert_readme_writes(self, write, where):
        """readme.txt next to the list writes in each mode, and the list
        keeps its bytes. ``write`` takes the mode and the text."""
        first = write("create", NOTE)
        self.assertTrue(first.startswith("wrote"), f"{where}: {first}")
        added = write("add", "An invented second note.")
        self.assertTrue(added.startswith("wrote"), f"{where}: {added}")
        edited = write("edit", "An invented new note.")
        self.assertTrue(edited.startswith("wrote"), f"{where}: {edited}")
        self.assertIn("readme.history.txt", edited, where)
        self.assertEqual("An invented new note.\n",
                         (self.attempt / "readme.txt").read_text(), where)
        self.assertIn("An invented second note.",
                      (self.attempt / "readme.history.txt").read_text(), where)
        self.assertEqual(self.list_bytes, self.heads.read_bytes(), where)
        self.assert_no_copy(where)
        for name in ("readme.txt", "readme.history.txt"):
            (self.attempt / name).unlink()

    def test_a_direct_call_refuses_each_form_in_each_mode(self):
        tools = survey_tools.SurveyTools(self.survey, metadata_dir=self.meta)
        asked = []

        def confirm(prompt):
            asked.append(prompt)
            return "yes"

        def panel(title, lines):  # noqa: ARG001
            asked.append(title)

        for mode, name in self.calls():
            with self.subTest(mode=mode, name=name):
                answer = tools.write_readme(NOTE, mode, ATTEMPT, name,
                                            confirm=confirm, panel=panel)
                self.assert_refused_and_untouched(answer, f"{mode} {name}")
        # The name is refused in the default folder (Work) too.
        self.assertEqual(REFUSAL, tools.write_readme(
            NOTE, "create", "", "household-heads.csv", confirm=confirm,
            panel=panel))
        self.assertFalse((self.survey / "Work" / "household-heads.csv").exists())
        self.assertEqual([], asked)
        # The other direction: readme.txt next to the list still writes.
        self.assert_readme_writes(
            lambda mode, text: tools.write_readme(
                text, mode, ATTEMPT, "readme.txt",
                confirm=lambda prompt: "yes", panel=lambda title, lines: None),
            "direct")

    def test_each_chat_refuses_each_form_in_each_mode(self):
        for stage in ("readiness", "prep", "plan"):
            schemas, dispatch = rc.build_tools(
                self.meta, None, survey_root=self.survey, stage=stage,
                code_changes=stage != "readiness", prep_dir=self.prep)
            self.assertIn("write_readme", {schema["name"] for schema in schemas})
            # A panel or a question before the refusal fails the call.
            with mock.patch.object(survey_tools.ui, "confirm_panel",
                                   side_effect=AssertionError(
                                       "a panel before the refusal")), \
                    mock.patch("sys.stdin", io.StringIO("")):
                for mode, name in self.calls():
                    with self.subTest(stage=stage, mode=mode, name=name):
                        answer = dispatch("write_readme", {
                            "text": NOTE, "mode": mode, "folder": ATTEMPT,
                            "name": name})
                        self.assert_refused_and_untouched(
                            answer, f"{stage} {mode} {name}")

            # The other direction: readme.txt writes after a typed yes.
            def write(mode, text, dispatch=dispatch):
                with mock.patch.object(survey_tools.ui, "confirm_panel"), \
                        mock.patch("sys.stdin", io.StringIO("yes\n")), \
                        mock.patch("sys.stdout", io.StringIO()):
                    return dispatch("write_readme", {
                        "text": text, "mode": mode, "folder": ATTEMPT,
                        "name": "readme.txt"})

            self.assert_readme_writes(write, stage)

    def test_the_card_conversation_refuses_each_form_in_each_mode(self):
        card_conversation = load_card_conversation()
        screen = _Screen("yes")
        write = card_conversation.readme_tool(self.survey, screen)
        self.assertIsNotNone(write)
        for mode, name in self.calls():
            with self.subTest(mode=mode, name=name):
                answer = write({"text": NOTE, "mode": mode, "folder": ATTEMPT,
                                "name": name})
                self.assert_refused_and_untouched(answer, f"card {mode} {name}")
        self.assertEqual(([], []), (screen.asked, screen.lines))
        # The other direction: readme.txt writes after the typed yes.
        self.assert_readme_writes(
            lambda mode, text: write({"text": text, "mode": mode,
                                      "folder": ATTEMPT,
                                      "name": "readme.txt"}),
            "card")
        self.assertEqual(3, len(screen.asked))


class ThePipelineRuleTests(unittest.TestCase):
    """The rules of read_pipeline_file, search_pipeline and the code-change
    tools (they read through pipeline_source._locate) refuse the name."""

    def test_the_rules_refuse_the_household_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = pipeline_source._root(Path(tmp))
            (repo / "Codes" / "x").mkdir(parents=True)
            (repo / "Codes" / "x" / "household-heads.csv").write_text(
                LIST_TEXT, encoding="utf-8")
            (repo / "Codes" / "x" / "notes.txt").write_text(
                "PLANTED nowhere, an invented note\n", encoding="utf-8")
            self.assertEqual(REFUSAL, pipeline_source.rule_refusal(
                ("Codes", "x", "household-heads.csv"), False))
            with self.assertRaises(pipeline_source.Refused) as caught:
                pipeline_source._locate("Codes/x/household-heads.csv", repo)
            self.assertEqual(REFUSAL, str(caught.exception))
            answer = pipeline_source.read_pipeline_file(
                "Codes/x/household-heads.csv", limit=20_000, root=repo)
            self.assertIn(REFUSAL, answer)
            answer = pipeline_source.search_pipeline("PLANTED", limit=20_000,
                                                     root=repo)
            for value in IDS:
                self.assertNotIn(value, answer)
            # The other direction: the note is found and read.
            self.assertIn("Codes/x/notes.txt", answer)
            self.assertIsNone(pipeline_source.rule_refusal(
                ("Codes", "x", "notes.txt"), False))


class TheWbaTests(unittest.TestCase):
    """wba's own file tools and the tools it borrows."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = fixtures.build(Path(tmp.name))
        plant(self.survey)
        import wba  # noqa: PLC0415

        self.wba = wba
        self.tools = wba.WorkspaceTools(self.survey)
        self.dispatch = wba.build_dispatch(self.tools,
                                           wba.mount_packs(["gld"], self.survey))
        asked = mock.patch("builtins.input", side_effect=AssertionError(
            "a tool asked the person before it refused"))
        asked.start()
        self.addCleanup(asked.stop)

    def test_each_file_tool_refuses_the_household_list(self):
        calls = {
            "read_file": {"path": PLANTED},
            "write_file": {"path": PLANTED, "content": "x"},
            "move_file": {"path": PLANTED, "destination": "Work"},
            "copy_file": {"path": PLANTED, "destination": "Work"},
            "read_document": {"path": PLANTED},
            "search_document": {"path": PLANTED, "phrase": "PLANTED"},
            "describe_dataset": {"path": PLANTED},
            "preview_rows": {"path": PLANTED},
            "tabulate_column": {"path": PLANTED, "column": "hhid"},
            "file_hash": {"path": PLANTED},
        }
        for name, args in calls.items():
            with self.subTest(tool=name):
                self.assertEqual(REFUSAL, self.dispatch(name, args))
        answer = self.dispatch("analyze_gld_classification", {
            "classification": "isic", "data_path": PLANTED, "variable": "hhid"})
        self.assertIn(REFUSAL, answer)
        # A text search never reads the file, so a match tells no id. The
        # other csv still matches.
        found = self.dispatch("search_files", {"pattern": "*.csv",
                                               "text": "PLANTED_5108"})
        self.assertEqual("no matches.", found)
        found = self.dispatch("search_files", {"pattern": "*.csv",
                                               "text": "INVENTED_NOTE"})
        self.assertIn("notes.csv", found)
        # The other direction: read_file reads the other file.
        self.assertIn("INVENTED_NOTE_ROW",
                      self.dispatch("read_file", {"path": OTHER}))

    def test_open_file_opens_the_list_for_the_person(self):
        # open_file shows the file to the person in its own application. The
        # model gets one line and no byte of the file. Owner, 2026-10-03:
        # "if i pull it up i should be able to see the hhid."
        with mock.patch.object(self.wba.subprocess, "run") as run, \
                mock.patch.object(self.wba.sys, "platform", "darwin"):
            answer = self.dispatch("open_file", {"path": PLANTED})
        self.assertEqual("opened household-heads.csv with its default application.",
                         answer)
        self.assertEqual("open", run.call_args.args[0][0])


class TheDocCheckIntakeTests(unittest.TestCase):
    """The doc check never takes the household list into its intake set, so
    it never sends its text to the classifier."""

    def test_the_intake_leaves_the_household_list_out(self):
        import intake  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "ZZZ_2099_LFS_V01_M" / "Doc"
            doc.mkdir(parents=True)
            (doc / "household-heads.csv").write_text(LIST_TEXT, encoding="utf-8")
            (doc / "ZZZ_2099_LFS_notes.csv").write_text(OTHER_TEXT,
                                                        encoding="utf-8")
            names = [record.name for record in
                     intake.scan(doc, "ReadMe.txt").files]
        self.assertEqual(["ZZZ_2099_LFS_notes.csv"], names)


# The household list with numeric ids, for the data check. The data check
# gives the min, the max and the mean of a numeric column, so numeric ids
# show a leak that text ids do not show.
NUMERIC_IDS = ("731845529", "731845530", "554417", "554418")
NUMERIC_LIST_TEXT = ("hhid,pid,before,after,reason\n"
                     "731845529,554417,2,1,no head\n"
                     "731845530,554418,1,5,two or more heads\n")
# A csv with another name and invented numbers. The data check profiles it.
VISITS_TEXT = "code,visits\n861200417,3\n861200418,4\n"


def load_data_check():
    folder = str(CODES / "datacheck")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import data_check  # noqa: PLC0415

    return data_check


class TheDataCheckTests(unittest.TestCase):
    """The data check leaves the household list out of its inventory when a
    person copies it into Data/Original or Data/Stata. So rerun_check,
    list_problems and read_report (dataset_profiles.json, data_check.json,
    data_check.md) give no id of it."""

    def test_the_check_leaves_the_household_list_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            survey = fixtures.build(root)
            master = survey / fixtures.MASTER_FOLDER
            (survey / f"{fixtures.MASTER_FOLDER}_V01_A_GLD"
             / "Programs").mkdir(parents=True)
            original = master / "Data" / "Original"
            original.mkdir(parents=True)
            (original / "household-heads.csv").write_text(
                NUMERIC_LIST_TEXT, encoding="utf-8")
            (original / "visits.csv").write_text(VISITS_TEXT,
                                                 encoding="utf-8")
            # The name counts in any case of the letters.
            (master / "Data" / "Stata" / "Household-Heads.CSV").write_text(
                NUMERIC_LIST_TEXT, encoding="utf-8")
            meta = root / "meta"
            meta.mkdir()
            with mock.patch.dict(os.environ, {
                    "WB_TEAM_NAME": "gld-test",
                    "GLD_READINESS_CONFIG": str(root / "no-settings.json"),
                    "GLD_USAGE_LEDGER": str(root / "ledger.json")}):
                _schemas, dispatch = rc.build_tools(
                    meta, None, survey_root=master, stage="readiness")
                answers = {"rerun_check": dispatch("rerun_check", {}),
                           "list_problems": dispatch("list_problems", {})}
                for report in ("dataset_profiles.json", "data_check.json",
                               "data_check.md"):
                    answers[report] = dispatch("read_report",
                                               {"name": report})
            files = {str(path.relative_to(meta)):
                     path.read_text(encoding="utf-8", errors="replace")
                     for path in meta.rglob("*") if path.is_file()}
        self.assertIn("data-check reran", answers["rerun_check"])
        for name in ("dataset_profiles.json", "data_check.json",
                     "data_check.md"):
            self.assertIn(name, files)
        for where, text in {**answers, **files}.items():
            for value in NUMERIC_IDS:
                self.assertNotIn(value, text, where)
        # The other direction: a csv with another name is profiled, and
        # the model reads its numbers.
        self.assertIn("861200417", answers["dataset_profiles.json"])
        self.assertIn("visits", answers["data_check.md"])

    def test_the_inventory_leaves_out_the_list_and_a_link_to_it(self):
        data_check = load_data_check()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Original"
            folder.mkdir()
            heads = Path(tmp) / "household-heads.csv"
            heads.write_text(NUMERIC_LIST_TEXT, encoding="utf-8")
            (folder / "household-heads.csv.").write_text(
                NUMERIC_LIST_TEXT, encoding="utf-8")
            (folder / "heads_link.csv").symlink_to(heads)
            (folder / "visits.csv").write_text(VISITS_TEXT,
                                               encoding="utf-8")
            listed = [path.name for path in data_check.list_top_level(folder)]
            records = data_check.inventory(folder, Path(tmp) / "Stata")
        self.assertEqual(["visits.csv"], listed)
        self.assertEqual(["visits"], sorted(records))


if __name__ == "__main__":
    unittest.main()
