"""The guard knows household-heads.csv by its header line too (2026-10-03).

Owner, 2026-10-03: "the household id should he stored somewhere but not in
the output bec its too long but if i pull it up i should be able to see the
hhid." test_household_guard.py plants the list by its name. Three verifier
rounds found three paths that gave the list another name before a read tool
returned its ids: the data check inventory, write_readme and
apply_proposed_action. So household_guard also refuses a file whose first
line is the header of the list, whatever its name or extension.

These tests plant renamed copies of the list (q1.txt, data.csv and
report.xml) in Doc, Doc/Questionnaires, Data/Original and the Work attempt
folder. Each read tool family refuses each copy: the readiness chat, the
prep chat, the planning agent, the GLD audit pack, the pipeline tools, the
prep tools, wba, the data check inventory, the doc check sweep, write_readme
and apply_proposed_action. The Stata conversion step plans no conversion of
a copy, and the legacy label proposer sends no copy to the model (verifier
round 1 of guard round 2). The harmonization agents' file tool is tested in
Codes/harmonization/tests/test_household_list.py. Each family is also tested
in the other direction: a file with another first line still reads, also a
roster whose first columns are hhid and pid. A file named
household-heads.csv is still refused.

Every survey, file, id and value in here is invented. No model call and no
network call happen.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import test_household_guard as base  # noqa: E402  (it sets the import path)
import assembly_fixtures as fixtures  # noqa: E402
import household_guard as guard  # noqa: E402
import pipeline_source  # noqa: E402
import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402

REFUSAL = guard.REFUSAL
IDS = base.IDS
LIST_TEXT = base.LIST_TEXT
M = fixtures.MASTER_FOLDER
# The renamed copies of the list: other names and extensions, the same bytes.
COPY_NAMES = ("q1.txt", "data.csv", "report.xml")
COPY_FOLDERS = (f"{M}/Doc", f"{M}/Doc/Questionnaires", f"{M}/Data/Original",
                base.ATTEMPT)
COPIES = tuple(f"{folder}/{name}" for folder in COPY_FOLDERS
               for name in COPY_NAMES)
# A file with another first line, in each folder. A roster whose first
# columns are hhid and pid is not the list, and it must still read.
ROSTER = "roster.csv"
ROSTER_TEXT = "hhid,pid,age,sex\nROSTER_ROW_INVENTED_1,PID_ROSTER_2,34,1\n"


def plant_copies(survey: Path) -> None:
    """The list by its name, the renamed copies and a roster in each folder."""
    base.plant(survey)
    for folder in COPY_FOLDERS:
        (survey / folder).mkdir(parents=True, exist_ok=True)
        (survey / folder / ROSTER).write_text(ROSTER_TEXT, encoding="utf-8")
    for rel in COPIES:
        (survey / rel).write_text(LIST_TEXT, encoding="utf-8")


def in_folder(test: unittest.TestCase, folder: Path) -> None:
    """Make ``folder`` the working folder until the end of ``test``."""
    before = os.getcwd()
    os.chdir(folder)
    test.addCleanup(os.chdir, before)


def environment(root: Path):
    return mock.patch.dict(os.environ, {
        "WB_TEAM_NAME": "gld-test",
        "GLD_READINESS_CONFIG": str(root / "no-settings.json"),
        "GLD_USAGE_LEDGER": str(root / "ledger.json")})


class _SpyHandle:
    """A file handle that keeps the size of each read."""

    def __init__(self, handle, sizes):
        self.handle = handle
        self.sizes = sizes

    def read(self, size=-1):
        self.sizes.append(size)
        return self.handle.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.handle.close()


class TheHeaderLineTests(unittest.TestCase):
    """household_guard.headed and refused on the header line, in both
    directions."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def write(self, name: str, data: bytes) -> Path:
        path = self.folder / name
        path.write_bytes(data)
        return path

    def test_the_header_line_counts_in_each_form(self):
        header = b"hhid,pid,before,after,reason"
        rows = b"HHID_PLANTED_5108_A,PID_PLANTED_7731_1,2,1,no head"
        forms = {
            "q1.txt": header + b"\n" + rows + b"\n",
            "data.csv": header + b"\r\n" + rows + b"\r\n",
            "report.xml": header + b"\r" + rows + b"\r",
            "bom.csv": b"\xef\xbb\xbf" + header + b"\r\n" + rows + b"\r\n",
            "header-only.dat": header,
            "header-only-line.txt": header + b"\n",
            "no-extension": header + b"\n" + rows + b"\n",
        }
        for name, data in forms.items():
            with self.subTest(name=name):
                path = self.write(name, data)
                self.assertTrue(guard.headed(path))
                self.assertTrue(guard.refused(path))
                with self.assertRaises(guard.Refused) as caught:
                    guard.check(path)
                self.assertEqual(REFUSAL, str(caught.exception))

    def test_another_first_line_is_not_the_list(self):
        others = {
            "roster.csv": ROSTER_TEXT.encode(),
            "more.csv": b"hhid,pid,before,after,reason,extra\n1,2,3,4,5,6\n",
            "fewer.csv": b"hhid,pid,before,after\n1,2,3,4\n",
            "space.csv": b" hhid,pid,before,after,reason\n",
            "second-line.csv": b"note\nhhid,pid,before,after,reason\n",
            "notes.txt": b"An invented note.\n",
            "empty.csv": b"",
            "binary.dta": bytes(range(256)),
        }
        for name, data in others.items():
            with self.subTest(name=name):
                path = self.write(name, data)
                self.assertFalse(guard.headed(path))
                self.assertFalse(guard.refused(path))
                guard.check(path)
        # A folder, a path that does not exist and a relative path are not
        # read, and they are not the list.
        self.assertFalse(guard.refused(self.folder))
        self.assertFalse(guard.refused(self.folder / "missing.csv"))
        self.write("q1.txt", LIST_TEXT.encode())
        self.assertFalse(guard.headed("q1.txt"))
        # The name still counts by itself, whatever the first line.
        named = self.write("household-heads.csv", b"another first line\n")
        self.assertTrue(guard.refused(named))

    def test_a_link_to_a_renamed_copy_is_refused(self):
        copy = self.write("q1.txt", LIST_TEXT.encode())
        link = self.folder / "link.pdf"
        try:
            link.symlink_to(copy)
        except (OSError, NotImplementedError):
            self.skipTest("this system makes no symbolic link")
        self.assertTrue(guard.refused(link))
        self.assertTrue(guard.refused("link.pdf", link))

    def test_a_file_that_does_not_read_is_refused_as_csv_or_txt_only(self):
        names = {"data.csv": True, "q1.txt": True, "Q1.TXT": True,
                 "data.csv.": True, "report.xml": False, "q1.pdf": False,
                 "roster.dta": False}
        for name, expected in names.items():
            path = self.write(name, ROSTER_TEXT.encode())
            with self.subTest(name=name), \
                    mock.patch.object(guard, "open", create=True,
                                      side_effect=PermissionError("locked")):
                self.assertEqual(expected, guard.headed(path))
                self.assertEqual(expected, guard.refused(path))

    def test_the_check_reads_the_first_line_only(self):
        big = self.write("big.csv", b"hhid,pid,age\n" + b"1,2,3\n" * 400_000)
        copy = self.write("q1.txt", LIST_TEXT.encode() * 1000)
        sizes: list = []
        real_open = open

        def spy(path, mode="r", *args, **kwargs):
            return _SpyHandle(real_open(path, mode, *args, **kwargs), sizes)

        with mock.patch.object(guard, "open", create=True, side_effect=spy):
            self.assertFalse(guard.refused(big, big))
            self.assertTrue(guard.refused(copy))
        # One read for each file, of FIRST_BYTES bytes.
        self.assertEqual([guard.FIRST_BYTES, guard.FIRST_BYTES], sizes)
        self.assertLess(guard.FIRST_BYTES, 64)

    def test_the_harmonization_run_and_the_guard_use_one_header(self):
        folder = str(base.CODES / "harmonization")
        sys.path.insert(0, folder)
        try:
            import checker_layer  # noqa: PLC0415
            import proposal_review  # noqa: PLC0415
        finally:
            sys.path.remove(folder)
        self.assertEqual(checker_layer.HOUSEHOLD_LIST_HEADER, guard.HEADER)
        # The bytes that the run writes start with the header line, with
        # rows and with no row.
        rows = [("HHID_PLANTED_5108_A", "PID_PLANTED_7731_1", "2", "1",
                 "no head")]
        for listed in (rows, []):
            data = proposal_review._household_list_bytes(listed)
            self.assertTrue(guard.starts_with_header(data))
            path = self.write("written.txt", data)
            self.assertTrue(guard.refused(path))


class ThePackWalkTests(unittest.TestCase):
    """The walks of the GLD audit pack and of the Nesstar converter pass
    over a renamed copy: safety.is_inside_workspace is False for it."""

    def test_the_walk_filter_leaves_each_copy_out(self):
        folder = str(base.CODES / "tools")
        sys.path.insert(0, folder)
        try:
            import safety  # noqa: PLC0415
        finally:
            sys.path.remove(folder)
        with tempfile.TemporaryDirectory() as tmp:
            survey = fixtures.build(Path(tmp))
            plant_copies(survey)
            workspace = survey.resolve()
            for rel in COPIES:
                with self.subTest(copy=rel):
                    self.assertFalse(safety.is_inside_workspace(
                        survey / rel, workspace))
                    with self.assertRaises(guard.Refused):
                        safety.resolve_inside_workspace(workspace, rel)
            # The other direction: the roster and its folder pass.
            for folder_rel in COPY_FOLDERS:
                with self.subTest(roster=folder_rel):
                    self.assertTrue(safety.is_inside_workspace(
                        survey / folder_rel / ROSTER, workspace))
                    self.assertTrue(safety.is_inside_workspace(
                        survey / folder_rel, workspace))


class _CopyChat(base._Chat):
    """The chat of one stage, with the renamed copies planted."""

    def setUp(self):
        super().setUp()
        plant_copies(self.survey)

    def check_each_tool_refuses_each_copy(self):
        checked = 0
        for rel in COPIES:
            for name, args in base.file_calls(rel).items():
                if name not in self.names:
                    continue
                with self.subTest(copy=rel, tool=name):
                    answer = self.dispatch(name, args)
                    self.assertEqual(REFUSAL, answer)
                    checked += 1
            with self.subTest(copy=rel, tool="the GLD audit pack"):
                answer = self.dispatch("analyze_gld_classification", {
                    "classification": "isic", "data_path": rel,
                    "variable": "hhid"})
                self.assert_refused(answer, rel)
                answer = self.dispatch("run_gld_audit", {"root": rel})
                self.assert_refused(answer, rel)
        self.assertGreaterEqual(checked, 12 * len(COPIES))
        # Each copy keeps its bytes, and no tool made another copy.
        for rel in COPIES:
            self.assertEqual(LIST_TEXT, (self.survey / rel).read_text())
        # The list by its name is still refused.
        self.assertEqual(REFUSAL, self.dispatch("read_document",
                                                {"path": base.PLANTED}))
        # The other direction: the roster in each folder still reads.
        for folder in COPY_FOLDERS:
            rel = f"{folder}/{ROSTER}"
            with self.subTest(roster=rel):
                answer = self.dispatch("read_document", {"path": rel})
                self.assertIn("ROSTER_ROW_INVENTED_1", answer)
                self.assertNotIn(REFUSAL, answer)
                answer = self.dispatch("file_hash", {"path": rel})
                self.assertNotIn(REFUSAL, answer)
        answer = self.dispatch("inspect_file", {
            "path": f"{M}/Doc/{ROSTER}", "mode": "text"})
        self.assertIn("ROSTER_ROW_INVENTED_1", answer)


class TheReadinessChatCopyTests(_CopyChat):
    STAGE = "readiness"

    def test_each_file_tool_refuses_each_renamed_copy(self):
        self.check_each_tool_refuses_each_copy()


class ThePrepChatCopyTests(_CopyChat):
    STAGE = "prep"

    def test_each_file_tool_refuses_each_renamed_copy(self):
        self.check_each_tool_refuses_each_copy()

    def test_the_prep_tools_refuse_a_dataset_that_is_the_list(self):
        # A copy of the list in Data/Stata with the extension of a dataset.
        stata = self.survey / M / "Data" / "Stata"
        (stata / "copy.dta").write_text(LIST_TEXT, encoding="utf-8")
        name = "copy.dta"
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
                self.assertEqual(REFUSAL, self.dispatch(tool, args))
        # The other direction: the datasets of Data/Stata still read, and
        # the description of all of them leaves the copy out.
        answer = self.dispatch("describe_datasets", {})
        self.assertNotIn(REFUSAL, answer)
        self.assertIn("hh.dta", answer)
        self.assertNotIn("copy.dta", answer)
        for value in IDS:
            self.assertNotIn(value, answer)


class ThePlanningAgentCopyTests(_CopyChat):
    STAGE = "plan"

    def test_each_file_tool_refuses_each_renamed_copy(self):
        self.check_each_tool_refuses_each_copy()


class TheDirectCallCopyTests(unittest.TestCase):
    """A direct call of a survey tool and document_rows refuse a renamed
    copy, with a path relative to the survey and an absolute path."""

    def test_a_direct_call_refuses_a_renamed_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = fixtures.build(Path(tmp))
            plant_copies(survey)
            tools = survey_tools.SurveyTools(survey)
            for rel in COPIES:
                with self.subTest(copy=rel):
                    with self.assertRaises(guard.Refused):
                        tools.read_document(rel)
                    self.assertEqual(REFUSAL, tools.inspect_file(rel))
                    rows = survey_tools.document_rows(survey / rel)
                    self.assertEqual(((), REFUSAL), (rows.rows, rows.problem))
            # A path relative to the working folder is checked too.
            in_folder(self, survey)
            for rel in COPIES:
                rows = survey_tools.document_rows(Path(rel))
                self.assertEqual(((), REFUSAL), (rows.rows, rows.problem))
            # The other direction: the roster gives rows.
            for path in (survey / f"{M}/Doc/{ROSTER}", Path(f"{M}/Doc/{ROSTER}")):
                rows = survey_tools.document_rows(path)
                self.assertIsNone(rows.problem)
                self.assertIn("ROSTER_ROW_INVENTED_1",
                              "\n".join(row.line() for row in rows.rows))


class TheNoteToolCopyTests(base.TheNoteToolTests):
    """write_readme refuses a renamed copy of the list in each mode, by a
    direct call, in the three chats and in the card conversation. Each test
    of TheNoteToolTests runs here with the names q1.txt, data.csv and
    report.xml, each a copy of the list in the attempt folder."""

    def setUp(self):
        super().setUp()
        self.copies = []
        for name in COPY_NAMES:
            path = self.attempt / name
            path.write_bytes(self.list_bytes)
            self.copies.append(path)
        self.names = list(COPY_NAMES)
        self.before = sorted(path.name for path in self.attempt.iterdir())

    def assert_refused_and_untouched(self, answer, where):
        super().assert_refused_and_untouched(answer, where)
        for path in self.copies:
            self.assertEqual(self.list_bytes, path.read_bytes(), where)

    def assert_no_copy(self, where):
        """No file of the survey, other than the planted list and its
        planted copies, holds an id."""
        planted = {self.heads, *self.copies}
        for path in self.survey.rglob("*"):
            if path in planted or path.is_symlink() or not path.is_file():
                continue
            data = path.read_bytes()
            for value in IDS:
                self.assertNotIn(value.encode(), data, f"{where}: {path}")


class ThePipelineCopyTests(unittest.TestCase):
    """read_pipeline_file and search_pipeline refuse a renamed copy of the
    list in the repository."""

    def test_the_pipeline_tools_refuse_a_renamed_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = pipeline_source._root(Path(tmp))
            folder = repo / "Codes" / "x"
            folder.mkdir(parents=True)
            for name in COPY_NAMES:
                (folder / name).write_text(LIST_TEXT, encoding="utf-8")
            (folder / "notes.txt").write_text(
                "PLANTED nowhere, an invented note\n", encoding="utf-8")
            for name in COPY_NAMES:
                with self.subTest(name=name):
                    answer = pipeline_source.read_pipeline_file(
                        f"Codes/x/{name}", limit=20_000, root=repo)
                    # The rules refuse a .csv as a data format first. A
                    # .txt gets the line of the guard.
                    self.assertTrue(answer.startswith("refused"), answer)
                    if name == "q1.txt":
                        self.assertIn(REFUSAL, answer)
                    for value in IDS:
                        self.assertNotIn(value, answer)
                    with self.assertRaises(pipeline_source.Refused) as caught:
                        pipeline_source._load_text(folder / name)
                    self.assertEqual(REFUSAL, str(caught.exception))
            answer = pipeline_source.search_pipeline("PLANTED", limit=20_000,
                                                     root=repo)
            for value in IDS:
                self.assertNotIn(value, answer)
            # The other direction: the note is found and read.
            self.assertIn("Codes/x/notes.txt", answer)
            self.assertIn("an invented note", pipeline_source.read_pipeline_file(
                "Codes/x/notes.txt", limit=20_000, root=repo))


class TheWbaCopyTests(unittest.TestCase):
    """wba's own file tools, its text search and the tools it borrows
    refuse each renamed copy."""

    def test_each_file_tool_refuses_each_renamed_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = fixtures.build(Path(tmp))
            plant_copies(survey)
            import wba  # noqa: PLC0415

            tools = wba.WorkspaceTools(survey)
            dispatch = wba.build_dispatch(tools,
                                          wba.mount_packs(["gld"], survey))
            with mock.patch("builtins.input", side_effect=AssertionError(
                    "a tool asked the person before it refused")):
                for rel in COPIES:
                    calls = {
                        "read_file": {"path": rel},
                        "write_file": {"path": rel, "content": "x"},
                        "move_file": {"path": rel, "destination": "Work"},
                        "copy_file": {"path": rel, "destination": "Work"},
                        "read_document": {"path": rel},
                        "search_document": {"path": rel, "phrase": "PLANTED"},
                        "describe_dataset": {"path": rel},
                        "preview_rows": {"path": rel},
                        "tabulate_column": {"path": rel, "column": "hhid"},
                        "file_hash": {"path": rel},
                    }
                    for name, args in calls.items():
                        with self.subTest(copy=rel, tool=name):
                            self.assertEqual(REFUSAL, dispatch(name, args))
                    answer = dispatch("analyze_gld_classification", {
                        "classification": "isic", "data_path": rel,
                        "variable": "hhid"})
                    self.assertIn(REFUSAL, answer)
                # A text search never reads a copy. The roster still
                # matches.
                for pattern in ("*.csv", "*.txt", "*.xml", "*"):
                    with self.subTest(pattern=pattern):
                        self.assertEqual("no matches.", dispatch(
                            "search_files",
                            {"pattern": pattern, "text": "PLANTED_5108"}))
                found = dispatch("search_files", {"pattern": "*.csv",
                                                  "text": "ROSTER_ROW"})
                self.assertIn(ROSTER, found)
                self.assertIn("ROSTER_ROW_INVENTED_1", dispatch(
                    "read_file", {"path": f"{M}/Doc/{ROSTER}"}))
            for rel in COPIES:
                self.assertEqual(LIST_TEXT, (survey / rel).read_text())
            self.assertFalse((survey / wba.WBA_DIRNAME / "backups").exists())


class TheDocCheckSweepCopyTests(unittest.TestCase):
    """The doc check takes no renamed copy into its intake set, at the top
    of Doc and in the subfolder sweep, so it never sends its text to the
    classifier."""

    def test_the_intake_and_the_sweep_leave_each_copy_out(self):
        import contracts  # noqa: PLC0415
        import intake  # noqa: PLC0415

        rules = contracts.load_contracts()
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "ZZZ_2099_LFS_V01_M" / "Doc"
            for folder in (doc, doc / "Questionnaires", doc / "Technical"):
                folder.mkdir(parents=True, exist_ok=True)
                for name in COPY_NAMES:
                    (folder / name).write_text(LIST_TEXT, encoding="utf-8")
            (doc / ROSTER).write_text(ROSTER_TEXT, encoding="utf-8")
            (doc / "Questionnaires" / "sheet.csv").write_text(
                ROSTER_TEXT, encoding="utf-8")
            manifests = [intake.scan(doc, rules.readme_filename(), rules)]
            plain = intake.scan(doc, rules.readme_filename())
            # A Doc path relative to the working folder is checked too.
            in_folder(self, doc.parent.parent)
            manifests.append(intake.scan(Path(doc.parent.name) / "Doc",
                                         rules.readme_filename(), rules))
        for manifest in manifests:
            found = sorted((record.name, record.location)
                           for record in manifest.files)
            # The other direction: the roster at the top and the sheet in
            # the subfolder are taken in.
            self.assertEqual([(ROSTER, "Doc"),
                              ("sheet.csv", "Doc/Questionnaires")], found)
        self.assertEqual([ROSTER], [record.name for record in plain.files])

    def test_the_conversion_offer_leaves_each_copy_out(self):
        # A copy named q1.doc converts to q1.docx, whose first bytes are
        # not the header line. So the doc check never offers it.
        import doc_check  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "ZZZ_2099_LFS_V01_M" / "Doc"
            doc.mkdir(parents=True)
            for name in ("q1.doc", "q2.rtf", "q3.odt"):
                (doc / name).write_text(LIST_TEXT, encoding="utf-8")
            (doc / "minutes.doc").write_text("An invented note.\n",
                                             encoding="utf-8")
            offered = [source.name for source, _target
                       in doc_check.convertible_documents(doc)]
        # The other direction: the .doc with another first line is offered.
        self.assertEqual(["minutes.doc"], offered)


class TheDataCheckCopyTests(unittest.TestCase):
    """The data check leaves each renamed copy out of its inventory, so
    rerun_check, list_problems and read_report give no id of it."""

    def test_the_inventory_leaves_each_copy_out(self):
        data_check = base.load_data_check()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Original"
            folder.mkdir()
            for name in COPY_NAMES:
                (folder / name).write_text(base.NUMERIC_LIST_TEXT,
                                           encoding="utf-8")
            (folder / "visits.csv").write_text(base.VISITS_TEXT,
                                               encoding="utf-8")
            listed = [path.name for path in data_check.list_top_level(folder)]
            records = data_check.inventory(folder, Path(tmp) / "Stata")
            # A folder relative to the working folder is checked too.
            in_folder(self, Path(tmp))
            relative = [path.name for path in
                        data_check.list_top_level(Path("Original"))]
        self.assertEqual(["visits.csv"], listed)
        self.assertEqual(["visits.csv"], relative)
        self.assertEqual(["visits"], sorted(records))

    def test_the_check_leaves_each_copy_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            survey = fixtures.build(root)
            master = survey / M
            (survey / f"{M}_V01_A_GLD" / "Programs").mkdir(parents=True)
            original = master / "Data" / "Original"
            original.mkdir(parents=True)
            for name in COPY_NAMES:
                (original / name).write_text(base.NUMERIC_LIST_TEXT,
                                             encoding="utf-8")
            (original / "visits.csv").write_text(base.VISITS_TEXT,
                                                 encoding="utf-8")
            (master / "Data" / "Stata" / "copy.csv").write_text(
                base.NUMERIC_LIST_TEXT, encoding="utf-8")
            meta = root / "meta"
            meta.mkdir()
            with environment(root):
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
        for where, text in {**answers, **files}.items():
            for value in base.NUMERIC_IDS:
                self.assertNotIn(value, text, where)
        # The other direction: the csv with another first line is profiled.
        self.assertIn("861200417", answers["dataset_profiles.json"])
        self.assertIn("visits", answers["data_check.md"])


class TheProposedActionTests(unittest.TestCase):
    """A step of proposed_actions.json whose file, target or duplicate_of is
    the list, by its name or by its header line, is refused before the
    panel, in each chat. A rename of another file still files.

    The verifier of round 3 wrote the first form of this test: a rename
    step, written into proposed_actions.json, moved household-heads.csv to
    Doc/Technical/renamed.txt, and read_document then gave its ids."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.survey = fixtures.build(self.root)
        self.doc = self.survey / M / "Doc"
        for sub in ("Questionnaires", "Technical"):
            (self.doc / sub).mkdir(parents=True, exist_ok=True)
        self.docs = self.survey / "Work/harmonization-readiness/docreview"
        self.meta = self.survey / "Work/harmonization-readiness/metadata"
        self.docs.mkdir(parents=True)
        self.meta.mkdir(parents=True)
        env = environment(self.root)
        env.start()
        self.addCleanup(env.stop)

    def plan(self, step):
        (self.docs / "proposed_actions.json").write_text(json.dumps(
            {"actions": [{"n": 1, "sentence": "an invented action", **step}]}))

    def no_copy(self, where, planted):
        for path in self.survey.rglob("*"):
            if path.is_symlink() or not path.is_file() or path in planted:
                continue
            for value in IDS:
                self.assertNotIn(value.encode(), path.read_bytes(),
                                 f"{where}: {path}")

    def steps(self, name, location):
        """The steps that name ``name``, which sits in ``location``."""
        rename = {"kind": "rename", "file": name, "target": "renamed.txt",
                  "destination": "Technical"}
        if location:
            rename["location"] = location
        out = [rename]
        if not location:
            out += [
                {"kind": "archive_duplicate", "file": name,
                 "duplicate_of": f"Questionnaires/{name}"},
                {"kind": "convert", "file": name, "target": "renamed.xlsx"},
                # A step whose keep is the list and whose file is another.
                {"kind": "archive_duplicate", "file": "q1.pdf",
                 "duplicate_of": name},
            ]
        return out

    def test_a_step_that_names_the_list_or_a_copy_is_refused(self):
        (self.doc / "q1.pdf").write_bytes(b"%PDF-1.4 invented")
        for stage in ("readiness", "prep", "plan"):
            _schemas, dispatch = rc.build_tools(
                self.meta, self.docs, survey_root=self.survey, stage=stage,
                code_changes=stage != "readiness")
            for name in ("household-heads.csv", "Household-Heads.CSV",
                         *COPY_NAMES):
                for location in ("", "Doc/Questionnaires"):
                    places = [self.doc / (Path(location).name if location
                                          else ""),
                              self.doc / "Questionnaires"]
                    planted = set()
                    for place in places:
                        (place / name).write_text(LIST_TEXT)
                        planted.add(place / name)
                    for step in self.steps(name, location):
                        where = f"{stage} {name} {location or 'Doc'} {step}"
                        with self.subTest(where=where):
                            self.plan(step)
                            with mock.patch.object(
                                    survey_tools.ui, "confirm_panel",
                                    side_effect=AssertionError("a panel")), \
                                    mock.patch("sys.stdin",
                                               io.StringIO("yes\n")):
                                answer = dispatch("apply_proposed_action",
                                                  {"number": 1})
                            self.assertEqual(REFUSAL, answer)
                            for path in planted:
                                self.assertEqual(LIST_TEXT, path.read_text())
                            self.assertFalse(
                                (self.doc / "Technical/renamed.txt").exists())
                            self.assertFalse((self.doc / "renamed.xlsx").exists())
                            self.assertFalse((self.doc / "Archive").exists())
                            self.assertTrue((self.doc / "q1.pdf").is_file())
                            self.no_copy(where, planted)
                    for path in planted:
                        path.unlink()
            # A rename whose target is the name of the list is refused too.
            self.plan({"kind": "rename", "file": "q1.pdf",
                       "target": "household-heads.csv",
                       "destination": "Technical"})
            with mock.patch.object(survey_tools.ui, "confirm_panel",
                                   side_effect=AssertionError("a panel")):
                self.assertEqual(REFUSAL, dispatch("apply_proposed_action",
                                                   {"number": 1}))
            # A field with a path that names the list is refused before the
            # panel too, not only by the shape check after it.
            self.plan({"kind": "rename",
                       "file": "Questionnaires/household-heads.csv",
                       "target": "renamed.txt", "destination": "Technical"})
            with mock.patch.object(survey_tools.ui, "confirm_panel",
                                   side_effect=AssertionError("a panel")):
                self.assertEqual(REFUSAL, dispatch("apply_proposed_action",
                                                   {"number": 1}))
            # The other direction: a rename of the invented q1.pdf files.
            self.plan({"kind": "rename", "file": "q1.pdf",
                       "target": f"q1-{stage}.pdf",
                       "destination": "Questionnaires"})
            with mock.patch.object(survey_tools.ui, "confirm_panel"), \
                    mock.patch("sys.stdin", io.StringIO("yes\n")), \
                    mock.patch("sys.stdout", io.StringIO()):
                answer = dispatch("apply_proposed_action", {"number": 1})
            self.assertTrue(answer.startswith("filed"), answer)
            moved = self.doc / f"Questionnaires/q1-{stage}.pdf"
            self.assertTrue(moved.is_file())
            moved.rename(self.doc / "q1.pdf")

    def test_a_roster_with_another_first_line_still_files(self):
        (self.doc / ROSTER).write_text(ROSTER_TEXT, encoding="utf-8")
        _schemas, dispatch = rc.build_tools(
            self.meta, self.docs, survey_root=self.survey, stage="readiness")
        self.plan({"kind": "rename", "file": ROSTER, "target": "roster-1.csv",
                   "destination": "Technical"})
        with mock.patch.object(survey_tools.ui, "confirm_panel"), \
                mock.patch("sys.stdin", io.StringIO("yes\n")), \
                mock.patch("sys.stdout", io.StringIO()):
            answer = dispatch("apply_proposed_action", {"number": 1})
        self.assertTrue(answer.startswith("filed"), answer)
        self.assertEqual(ROSTER_TEXT,
                         (self.doc / "Technical/roster-1.csv").read_text())


class TheConversionPlanCopyTests(unittest.TestCase):
    """The Stata conversion step of the readiness run plans no conversion of
    the list in Data/Original, by its name or by its header line.

    Added (2026-10-03, guard round 2, verifier B1). Before this change, the
    step converted a copy named data.csv to Data/Stata/data.dta, and the
    read tools then returned its ids. The test reads the plan of the free
    dry run, so no Stata runs."""

    def test_the_plan_leaves_the_list_and_each_copy_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "TST_2020_LFS"
            original = survey / "TST_2020_LFS_V01_M" / "Data" / "Original"
            original.mkdir(parents=True)
            (survey / "TST_2020_LFS_V01_M_V01_A_GLD" / "Work").mkdir(
                parents=True)
            for name in (guard.NAME, *COPY_NAMES):
                (original / name).write_text(LIST_TEXT, encoding="utf-8")
            # The other direction: a roster whose first columns are hhid and
            # pid is still planned.
            (original / ROSTER).write_text(ROSTER_TEXT, encoding="utf-8")
            plan_path = Path(tmp) / "plan.json"
            run = subprocess.run(
                [sys.executable,
                 str(base.CODES / "datacheck" / "ensure_stata_inputs.py"),
                 str(survey), "--dry-run", "--metadata-dir",
                 str(Path(tmp) / "meta"), "--plan-json", str(plan_path)],
                capture_output=True, text=True, cwd=tmp)
            self.assertEqual(0, run.returncode, run.stdout + run.stderr)
            plan = plan_path.read_text(encoding="utf-8")
        planned = sorted(Path(path).name
                         for path in json.loads(plan).get("to_convert") or [])
        self.assertEqual([ROSTER], planned)
        for value in IDS:
            self.assertNotIn(value, plan + run.stdout + run.stderr)
        for name in (guard.NAME, *COPY_NAMES):
            self.assertNotIn(name, plan)


class TheLegacyLabelProposerCopyTests(unittest.TestCase):
    """The legacy label proposer of harmonization prep sends no document
    that is the list, by its name or by its header line. A codebook still
    goes.

    Added (2026-10-03, guard round 2, verifier B2). Before this change, a
    copy of the list with a hint word in its path (Doc/Questionnaires/
    q1.txt) was a candidate document, and the proposer sent its full text
    to the model."""

    def setUp(self):
        folder = str(base.CODES / "varprofile")
        if folder not in sys.path:
            sys.path.insert(0, folder)
            self.addCleanup(sys.path.remove, folder)
        import completeness  # noqa: PLC0415
        import propose_from_documents  # noqa: PLC0415

        self.completeness = completeness
        self.pfd = propose_from_documents
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = Path(tmp.name) / "GEO_2024_LFS_V01_M"
        self.copies = [f"Doc/Questionnaires/{name}"
                       for name in (guard.NAME, *COPY_NAMES,
                                    "codebook_copy.csv")]
        self.copies.append("Doc/codebook_list.txt")
        for rel in self.copies:
            (self.survey / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.survey / rel).write_text(LIST_TEXT, encoding="utf-8")
        (self.survey / "Doc" / "codebook.txt").write_text(
            "sex: Sex of respondent. 1 Male, 2 Female.\n", encoding="utf-8")

    def test_the_candidates_leave_the_list_and_each_copy_out(self):
        candidates = self.completeness.find_document_sources(self.survey)
        self.assertEqual(["Doc/codebook.txt"],
                         [Path(entry["file"]).as_posix()
                          for entry in candidates])
        used, _skipped = self.pfd.gather_documents(self.survey, candidates)
        sent = json.dumps(used)
        for value in IDS:
            self.assertNotIn(value, sent)
        # The other direction: the codebook goes.
        self.assertEqual(["Doc/codebook.txt"],
                         [Path(doc["file"]).as_posix() for doc in used])

    def test_an_old_candidate_list_that_names_a_copy_is_refused(self):
        # A completeness record from before this change can still name a
        # copy, so gather_documents checks each candidate again.
        candidates = [{"file": rel} for rel in
                      (*self.copies, "Doc/codebook.txt")]
        used, skipped = self.pfd.gather_documents(self.survey, candidates)
        sent = json.dumps(used)
        for value in IDS:
            self.assertNotIn(value, sent)
        self.assertEqual(["Doc/codebook.txt"],
                         [Path(doc["file"]).as_posix() for doc in used])
        self.assertEqual(sorted(self.copies),
                         sorted(entry["file"] for entry in skipped))
        self.assertEqual({REFUSAL}, {entry["note"] for entry in skipped})


if __name__ == "__main__":
    unittest.main()
