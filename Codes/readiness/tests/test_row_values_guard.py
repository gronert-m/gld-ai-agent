"""No model tool returns the content of a file of approved values (2026-11-12).

The harmonization run saves the approved values of each variable in
Work/harmonization/approved-values/<variable>.jsonl, one value for each row
of the survey. The file is a text file outside a Data folder, so the data
rule of inspect_file did not gate it, and the tool gave its content to the
model. The owner's rule: no respondent value goes to a model.

These tests plant a values file, with invented values, in an invented
survey. They call each tool family that reads, searches, copies or moves a
file: the readiness chat, the prep chat, the planning agent, the GLD audit
pack, the pipeline rules and wba. Each answer holds
row_values_guard.REASON and no value. Each family is also tested in the
other direction: a normal text file of Work still reads, and the list of
the folder still shows the name of the values file.

The planted file has the three lines that approved_values.save writes.
Codes/harmonization/tests/test_approved_values.py proves the rule on a file
that save() wrote, and it keeps the folder name the same in the two
modules.

Every survey, file and value in here is invented. No model call and no
network call happen.
"""
from __future__ import annotations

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
import pipeline_source  # noqa: E402
import readiness_chat as rc  # noqa: E402
import row_values_guard as guard  # noqa: E402
import survey_tools  # noqa: E402

REASON = guard.REASON
# The invented values of the planted file. No answer may hold one.
VALUES = ("VALUE_PLANTED_4471_A", "VALUE_PLANTED_4471_B", "930000000000000777")
FOLDER = "Work/harmonization/approved-values"
PLANTED = f"{FOLDER}/empstat.jsonl"
# A temporary file that a stopped write left in the folder.
TEMPORARY = f"{FOLDER}/.empstat.jsonl.k3x9.tmp"
# A copy of the values file with another name, outside the folder.
COPY = "Doc/Technical/q9.txt"
# A normal text file of Work with invented text. It must still read.
OTHER = "Work/harmonization/notes.txt"
OTHER_TEXT = "INVENTED_NOTE_ROW, an invented note of the run\n"
CONTENT_KEYS = survey_tools.INSPECT_CONTENT_KEYS


def values_text() -> str:
    """The three lines of a values file: the record, the kinds and the
    values, as approved_values.save writes them. All of it is invented."""
    record = {"schema_version": "1.0", "variable": "empstat",
              "attempt": "variables/empstat/attempts/one",
              "identity": {"survey_id": "ZZZ_2099_LFS", "result_revision": "c" * 64},
              "result_revision": "c" * 64, "code": "b" * 64,
              "inputs": {"pins": {}, "household_period": []},
              "rows": len(VALUES), "body_sha256": "a" * 64}
    return "\n".join([
        json.dumps(record, sort_keys=True, separators=(",", ":")),
        '{"kinds":["str"],"rows":null}',
        json.dumps(list(VALUES), separators=(",", ":"))]) + "\n"


def plant(survey: Path) -> None:
    """The values file, the temporary file, the copy and the normal file."""
    for name in (PLANTED, TEMPORARY, COPY):
        path = survey / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(values_text(), encoding="utf-8")
    (survey / OTHER).write_text(OTHER_TEXT, encoding="utf-8")


def file_calls(path: str) -> dict[str, dict]:
    """The survey tools that open a file, with the arguments that open
    ``path``. Each one answers before any question to the person."""
    return {
        "read_document": {"path": path},
        "search_document": {"path": path, "phrase": "PLANTED"},
        "describe_dataset": {"path": path},
        "value_shapes": {"path": path, "column": "empstat"},
        "profile_dataset": {"path": path},
        "compare_datasets": {"path_a": path, "path_b": OTHER},
        "tabulate_column": {"path": path, "column": "empstat"},
        "preview_rows": {"path": path},
        "file_hash": {"path": path},
        "variable_profile": {"path": path},
        "convert_document": {"path": path},
        "rename_file": {"path": path, "new_name": "values.txt"},
        "move_file": {"path": path, "destination": "Doc/Technical"},
        "copy_file": {"path": path, "destination": "Doc/Technical"},
    }


class TheRuleTests(unittest.TestCase):
    """row_values_guard, in both directions."""

    def test_the_folder_counts_in_each_form(self):
        for path in (PLANTED, TEMPORARY, "approved-values/x.jsonl",
                     "Work\\harmonization\\approved-values\\empstat.jsonl",
                     "Work/harmonization/APPROVED-VALUES/empstat.jsonl",
                     "Work/harmonization/approved-values./empstat.jsonl",
                     "Work/harmonization/approved-values /empstat.jsonl",
                     "Work/harmonization/ａｐｐｒｏｖｅｄ-ｖａｌｕｅｓ/empstat.jsonl",
                     "C:approved-values/empstat.jsonl",
                     "Work/harmonization/approved-values/deep/x.txt",
                     Path("Work") / "harmonization" / "approved-values" / "age.jsonl"):
            with self.subTest(path=path):
                self.assertTrue(guard.in_folder(path))
                self.assertTrue(guard.holds_row_values(path))
        # The other direction: the folder itself and the other places of
        # Work are no values file.
        for path in (FOLDER, FOLDER + "/", OTHER, "Work/harmonization",
                     "Work/harmonization/approved-values.txt",
                     "Work/harmonization/my-approved-values/x.jsonl",
                     "Work/harmonization/variables/empstat/current.json",
                     "", None):
            with self.subTest(path=path):
                self.assertFalse(guard.in_folder(path))
                self.assertFalse(guard.holds_row_values(path))

    def test_the_first_line_counts_for_a_copy_with_another_name(self):
        data = values_text().encode("utf-8")
        self.assertTrue(guard.starts_with_record(data))
        self.assertTrue(guard.starts_with_record(b"\xef\xbb\xbf" + data))
        self.assertTrue(guard.starts_with_record(data[:guard.FIRST_BYTES]))
        # The other direction: other JSON and other text are no values file.
        for other in (b"", b"{}", OTHER_TEXT.encode("utf-8"),
                      b'{"attempt":"variables/empstat/attempts/one"}',
                      b'{"attempt":"x","body_sha256":"short","code":"y"}',
                      b' {"attempt":"x","body_sha256":"' + b"a" * 64 + b'"',
                      b'{"schema_version":"1.0","variable":"empstat"}'):
            with self.subTest(other=other):
                self.assertFalse(guard.starts_with_record(other))

    def test_a_copy_and_a_link_are_values_files_and_a_note_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp).resolve() / "ZZZ_2099_LFS"
            survey.mkdir()
            plant(survey)
            self.assertTrue(guard.holds_row_values(survey / COPY))
            self.assertFalse(guard.holds_row_values(survey / OTHER))
            self.assertFalse(guard.holds_row_values(survey / FOLDER))
            # A relative path counts by its folder only.
            self.assertFalse(guard.holds_row_values(COPY))
            self.assertTrue(guard.holds_row_values(COPY, survey / COPY))
            with self.assertRaises(guard.Refused) as caught:
                guard.check(survey / COPY)
            self.assertEqual(REASON, str(caught.exception))
            guard.check(survey / OTHER)
            line = guard.exists_line(survey / PLANTED)
            self.assertIn("empstat.jsonl exists", line)
            self.assertIn(f"{(survey / PLANTED).stat().st_size:,} bytes", line)
            self.assertIn(REASON, line)
            try:
                (survey / "Work" / "values-link.txt").symlink_to(survey / PLANTED)
            except (OSError, NotImplementedError):
                self.skipTest("this system makes no symbolic link")
            self.assertTrue(guard.holds_row_values(survey / "Work" / "values-link.txt"))


class _Chat(unittest.TestCase):
    """An invented survey with .dta datasets, the planted values file, and
    the tools of one chat stage."""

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

    def assert_no_value(self, answer, where):
        text = answer if isinstance(answer, str) else json.dumps(answer, default=str)
        for value in VALUES:
            self.assertNotIn(value, text, where)
        return text

    def check_survey_tools(self):
        """Each file tool of the survey gives the one plain line and no
        value, for the values file, the temporary file and the copy."""
        for path in (PLANTED, TEMPORARY, COPY):
            checked = 0
            for name, args in file_calls(path).items():
                if name not in self.names:
                    continue
                with self.subTest(tool=name, path=path):
                    answer = self.dispatch(name, args)
                    self.assertEqual(REASON, answer)
                    checked += 1
            self.assertGreaterEqual(checked, 12)
        # No tool moved, copied or renamed a values file.
        self.assertEqual(values_text(),
                         (self.survey / PLANTED).read_text(encoding="utf-8"))
        self.assertEqual(["q9.txt"], sorted(
            path.name for path in (self.survey / "Doc" / "Technical").iterdir()
            if path.name in ("q9.txt", "empstat.jsonl", "values.txt")))

    def check_inspect_file(self):
        """inspect_file says that the file exists, with its size and the
        reason, in each mode. It returns no content."""
        for path in (PLANTED, TEMPORARY, COPY,
                     str(self.survey.resolve() / PLANTED)):
            size = (self.survey / PLANTED).stat().st_size
            for mode in ("auto", "text", "hex", "strings", "metadata"):
                with self.subTest(path=path, mode=mode):
                    answer = self.dispatch("inspect_file",
                                           {"path": path, "mode": mode})
                    text = self.assert_no_value(answer, mode)
                    blob = json.loads(text)
                    self.assertEqual(size, blob["size_bytes"])
                    self.assertEqual("metadata", blob["mode"])
                    self.assertEqual(mode, blob["mode_requested"])
                    self.assertIn(REASON, " ".join(blob["notes"]))
                    for key in CONTENT_KEYS:
                        self.assertNotIn(key, blob)

    def check_the_other_direction(self):
        """The list of the folder shows the name and the size of the values
        file, and a normal text file of Work still reads."""
        listing = self.dispatch("list_files", {"subfolder": FOLDER})
        size = (self.survey / PLANTED).stat().st_size
        self.assertIn(f"empstat.jsonl  ({size:,} bytes)", listing)
        self.assert_no_value(listing, "list_files")
        self.assertIn("approved-values/empstat.jsonl",
                      self.dispatch("list_files", {"subfolder": "Work/harmonization"}))
        self.assertIn("INVENTED_NOTE_ROW",
                      self.dispatch("read_document", {"path": OTHER}))
        self.assertIn("INVENTED_NOTE_ROW",
                      self.dispatch("search_document",
                                    {"path": OTHER, "phrase": "INVENTED"}))
        self.assertIn("INVENTED_NOTE_ROW",
                      self.dispatch("inspect_file", {"path": OTHER, "mode": "text"}))
        self.assertNotIn(REASON, self.dispatch("file_hash", {"path": OTHER}))

    def check_pack(self):
        """The GLD audit pack refuses the values file as its data file."""
        self.assertIn("analyze_gld_classification", self.names)
        for path in (PLANTED, COPY):
            answer = self.dispatch("analyze_gld_classification", {
                "classification": "isic", "data_path": path,
                "variable": "empstat"})
            self.assertIn(REASON, self.assert_no_value(answer, path))
        # The other direction: a normal file is read (it has no such column).
        answer = self.dispatch("analyze_gld_classification", {
            "classification": "isic", "data_path": OTHER, "variable": "nocolumn"})
        self.assertNotIn(REASON, answer)

    def check_all(self):
        self.check_survey_tools()
        self.check_inspect_file()
        self.check_the_other_direction()
        self.check_pack()


class TheReadinessChatTests(_Chat):
    STAGE = "readiness"

    def test_no_file_tool_returns_a_value_of_a_values_file(self):
        self.check_all()


class ThePrepChatTests(_Chat):
    STAGE = "prep"

    def test_no_file_tool_returns_a_value_of_a_values_file(self):
        self.check_all()


class ThePlanningAgentTests(_Chat):
    STAGE = "plan"

    def test_no_file_tool_returns_a_value_of_a_values_file(self):
        self.check_all()


class TheDirectCallTests(unittest.TestCase):
    """A direct call of a survey tool, the document rows, the note tool and
    a link with another name."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = Path(tmp.name).resolve() / "ZZZ_2099_LFS"
        self.survey.mkdir()
        plant(self.survey)
        self.tools = survey_tools.SurveyTools(self.survey)

    def test_a_direct_call_raises_the_reason(self):
        for path in (PLANTED, TEMPORARY, COPY):
            with self.subTest(path=path):
                with self.assertRaises(guard.Refused) as caught:
                    self.tools.read_document(path)
                self.assertEqual(REASON, str(caught.exception))
        # The other direction.
        self.assertIn("INVENTED_NOTE_ROW", self.tools.read_document(OTHER))

    def test_the_document_rows_give_no_row_of_a_values_file(self):
        for path in (PLANTED, COPY):
            with self.subTest(path=path):
                rows = survey_tools.document_rows(self.survey / path)
                self.assertEqual(((), REASON), (rows.rows, rows.problem))
        rows = survey_tools.document_rows(self.survey / OTHER)
        self.assertIsNone(rows.problem)
        self.assertIn("INVENTED_NOTE_ROW",
                      "\n".join(row.line() for row in rows.rows))

    def test_a_link_with_another_name_gives_no_value(self):
        link = self.survey / "Work" / "values-link.txt"
        try:
            link.symlink_to(self.survey / PLANTED)
        except (OSError, NotImplementedError):
            self.skipTest("this system makes no symbolic link")
        with self.assertRaises(guard.Refused):
            self.tools.read_document("Work/values-link.txt")
        answer = self.tools.inspect_file("Work/values-link.txt", mode="text")
        for value in VALUES:
            self.assertNotIn(value, answer)
        self.assertIn(REASON, answer)
        blob = json.loads(answer)
        self.assertEqual("metadata", blob["mode"])
        for key in CONTENT_KEYS:
            self.assertNotIn(key, blob)
        self.assertEqual(REASON, survey_tools.document_rows(link).problem)

    def test_the_note_tool_does_not_edit_a_values_file(self):
        def never(_prompt=""):
            raise AssertionError("the note tool asked before it refused")

        answer = self.tools.write_readme(
            "An invented note.", "add", FOLDER, "empstat.jsonl",
            confirm=never, panel=lambda *_: None)
        self.assertEqual(REASON, answer)
        self.assertEqual(values_text(),
                         (self.survey / PLANTED).read_text(encoding="utf-8"))


class ThePipelineRuleTests(unittest.TestCase):
    """The pipeline and code-change rules refuse the folder by its name and
    a copy by its first line."""

    def test_the_rules_refuse_the_folder_and_read_another_file(self):
        parts = ("Codes", "harmonization", "approved-values", "empstat.jsonl")
        self.assertEqual(REASON, pipeline_source.rule_refusal(parts, False))
        # The other direction: the folder itself, and a file of another
        # folder, get no refusal from this rule.
        self.assertIsNone(pipeline_source.rule_refusal(parts[:3], True))
        self.assertIsNone(pipeline_source.rule_refusal(("Codes", "readiness", "ui.py"), False))

    def test_a_copy_in_the_repository_is_refused_by_its_first_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "notes.md"
            copy.write_text(values_text(), encoding="utf-8")
            with self.assertRaises(pipeline_source.Refused) as caught:
                pipeline_source._load_text(copy)
            self.assertEqual(REASON, str(caught.exception))
            other = Path(tmp) / "other.md"
            other.write_text(OTHER_TEXT, encoding="utf-8")
            self.assertIn("INVENTED_NOTE_ROW", pipeline_source._load_text(other))


class TheWbaTests(unittest.TestCase):
    """wba: read_file, the text search and the dispatch."""

    def setUp(self):
        import wba  # noqa: PLC0415

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "workspace"
        self.root.mkdir()
        plant(self.root)
        self.tools = wba.WorkspaceTools(self.root)
        self.dispatch = wba.build_dispatch(self.tools)

    def test_read_file_gives_the_reason_and_no_value(self):
        for path in (PLANTED, TEMPORARY, COPY):
            with self.subTest(path=path):
                answer = self.dispatch("read_file", {"path": path})
                self.assertEqual(REASON, answer)
        self.assertIn("INVENTED_NOTE_ROW",
                      self.dispatch("read_file", {"path": OTHER}))

    def test_a_text_search_reads_no_values_file(self):
        answer = self.tools.search_files("*", "VALUE_PLANTED")
        self.assertEqual("no matches.", answer)
        # The other direction: a search by name still shows the file, and a
        # text search still finds the normal file.
        self.assertIn("empstat.jsonl", self.tools.search_files("*.jsonl"))
        self.assertIn("notes.txt", self.tools.search_files("*", "INVENTED_NOTE_ROW"))


if __name__ == "__main__":
    unittest.main()
