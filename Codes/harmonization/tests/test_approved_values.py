"""The saved values of the approved result columns (approved_values.py).

Added (2026-11-12, saved approved values). Owner, 2026-11-12, about the skip
of the replay of an unchanged variable in the export: "Yes, i tink #1 is an
important thing to do", and then choice "C": the approval saves the values
in the Work folder, and the export loads them.

The tests prove both directions. With saved values, the export computes no
unchanged variable again, and its files are the files of an export that
computes everything. And each case that makes the saved values wrong for
the approval of today gives the replay of before, with the same files.

Every value here is invented. The survey is the invented survey of the
export tests (test_export_do.py). No model call and no network call happen.
"""
from __future__ import annotations

import ast
from datetime import date
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import approved_columns  # noqa: E402
import approved_values  # noqa: E402
import assembly  # noqa: E402
import export_do  # noqa: E402
import export_run  # noqa: E402
import export_verify  # noqa: E402
import fresh_run  # noqa: E402
import payload_builder  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import questionnaire_log  # noqa: E402
import row_values_guard  # noqa: E402  (Codes/readiness)
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
from test_automatic_run import AutomaticRunCase  # noqa: E402

# Invented values of every kind that a result column can hold: numbers with
# decimals, large integers, the missing values of a Stata column (a blank
# number is NaN after the read), blank and non-ASCII text, and the numpy
# types of a raw column.
INVENTED = [
    1, 1.0, 2.5, 0.1 + 0.2, -7, 0, 0.0, -0.0, True, False,
    123456789012345678, 2 ** 70 + 1, 1e20, 1.7976931348623157e308, 5e-324,
    None, float("nan"), np.float64("nan"), np.float32("nan"), pd.NA, pd.NaT,
    "", " ", "   ", "text", "é ñ ü", "日本語", "line\nbreak", 'quote " and \\',
    np.float64(3.0), np.float64(3.25), np.float64(-0.0), np.float32(1.1),
    np.int8(-3), np.int16(300), np.int32(70000), np.int64(2 ** 60 + 1),
    np.uint8(255), np.uint64(2 ** 63 + 5), np.str_("numpy text"), np.str_(" "),
]


def exact(left, right) -> bool:
    """True when the two values have the same type and the same value. NaN
    equals NaN, and 0.0 differs from -0.0."""
    if type(left) is not type(right):
        return False
    if left is right:
        return True
    try:
        if left != left and right != right:
            return True
    except TypeError:
        pass
    if isinstance(left, (float, np.floating)) and left == 0:
        return right == 0 and math.copysign(1, left) == math.copysign(1, right)
    return bool(left == right)


def exact_columns(left, right) -> bool:
    return len(left) == len(right) and all(exact(a, b) for a, b in zip(left, right))


def values_write_fails():
    """A patch: the write of a values file fails. Every other file write of
    the run works."""
    real = approved_values.file_retry.replace

    def replace(source, target):
        if Path(target).parent.name == approved_values.FOLDER:
            raise OSError("invented failure")
        return real(source, target)

    return mock.patch.object(approved_values.file_retry, "replace", side_effect=replace)


def identity_of(values, variable="invented", dataset="a" * 64):
    return {"survey_id": "TST_2024_LFS",
            "input_revision": {"assembled_dataset": {"sha256": dataset, "size": 1}},
            "shared_payload_sha256": "b" * 64,
            "result_revision": proposal_executor._result_revision(values, variable),
            "approval_scope": "complete"}


class ValuesFileTests(unittest.TestCase):
    """One values file in an invented Work/harmonization folder."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        patch = mock.patch.object(approved_values.run_common, "_harmonization_root",
                                  return_value=self.root)
        patch.start()
        self.addCleanup(patch.stop)
        self.survey = self.root.parent
        self.attempt = self.root / "variables" / "invented" / "attempts" / "one"
        self.inputs = approved_values.inputs({"age": "c" * 64})
        self.identity = identity_of(INVENTED)
        self.path = self.root / approved_values.FOLDER / "invented.jsonl"

    def save(self, values=None, **changes):
        options = {"attempt": self.attempt, "identity": self.identity,
                   "inputs": self.inputs, **changes}
        rewrite = options.pop("rewrite", True)
        return approved_values.save(
            self.survey, "invented", options["attempt"],
            INVENTED if values is None else values, options["identity"],
            options["inputs"], rewrite=rewrite)

    def load(self, **changes):
        options = {"attempt": self.attempt, "identity": self.identity,
                   "inputs": self.inputs, **changes}
        return approved_values.load(self.survey, "invented", options["attempt"],
                                    options["identity"], options["inputs"])

    def test_each_value_comes_back_with_its_type_and_its_value(self):
        self.assertEqual("", self.save())
        loaded = self.load()
        self.assertIsNotNone(loaded)
        for index, (before, after) in enumerate(zip(INVENTED, loaded)):
            with self.subTest(index=index, kind=type(before).__name__):
                self.assertTrue(exact(before, after))
        self.assertEqual(len(INVENTED), len(loaded))
        # The test of the test: the comparison sees a changed type, a
        # changed sign of zero and a changed digit.
        self.assertFalse(exact(1, 1.0))
        self.assertFalse(exact(0.0, -0.0))
        self.assertFalse(exact(np.float32(1.1), 1.1))
        self.assertFalse(exact(123456789012345678, 123456789012345679))
        self.assertFalse(exact("", " "))

    def test_columns_of_one_kind_and_an_empty_column_come_back(self):
        for values in ([], [1, 2, 3], [0.5, 1.5], ["a", "é"], [None, None],
                       [np.float64(1.0), np.float64(2.5)], [float("nan")] * 3):
            with self.subTest(values=repr(values)):
                identity = identity_of(values)
                self.assertEqual("", self.save(values, identity=identity))
                self.assertTrue(exact_columns(values, self.load(identity=identity)))

    def test_the_values_line_gives_the_result_revision_of_the_executor(self):
        _kinds, values = approved_values._encode(INVENTED, "invented")
        self.assertEqual(proposal_executor._result_revision(INVENTED, "invented"),
                         approved_values._revision(values, "invented"))
        self.assertEqual("", self.save())
        record = json.loads(self.path.read_bytes().split(b"\n")[0])
        self.assertEqual(self.identity["result_revision"], record["result_revision"])

    def test_the_record_has_the_approval_and_no_value(self):
        self.assertEqual("", self.save())
        lines = self.path.read_bytes().split(b"\n")
        self.assertEqual(4, len(lines))
        self.assertEqual(b"", lines[3])
        record = json.loads(lines[0])
        self.assertEqual({"schema_version", "variable", "attempt", "identity",
                          "result_revision", "code", "inputs", "rows", "body_sha256"},
                         set(record))
        self.assertEqual("invented", record["variable"])
        self.assertEqual("variables/invented/attempts/one", record["attempt"])
        self.assertEqual(self.identity, record["identity"])
        self.assertEqual(approved_values.code_fingerprint(), record["code"])
        self.assertEqual({"pins": {"age": "c" * 64}, "household_period": []},
                         record["inputs"])
        self.assertEqual(len(INVENTED), record["rows"])

    def test_values_that_are_not_the_approval_of_today_do_not_load(self):
        self.assertEqual("", self.save())
        self.assertIsNotNone(self.load())
        other_data = identity_of(INVENTED, dataset="d" * 64)
        cases = {
            "another attempt": {"attempt": self.attempt.with_name("two")},
            "another assembled.dta": {"identity": other_data},
            "another payload": {"identity": {**self.identity,
                                             "shared_payload_sha256": "e" * 64}},
            "another result of a parent": {
                "inputs": approved_values.inputs({"age": "f" * 64})},
            "one more approved input": {
                "inputs": approved_values.inputs({"age": "c" * 64, "ed_mod_age": "c" * 64})},
            "other time parts of a rotation panel": {
                "inputs": approved_values.inputs({"age": "c" * 64}, [("quarter", 1)])},
        }
        for name, changes in cases.items():
            with self.subTest(case=name):
                self.assertIsNone(self.load(**changes))
        with self.subTest(case="another code"), \
                mock.patch.object(approved_values, "code_fingerprint",
                                  return_value="0" * 64):
            self.assertIsNone(self.load())
        self.assertIsNotNone(self.load())

    def test_a_missing_or_damaged_file_does_not_load_and_gives_no_error(self):
        self.assertIsNone(self.load())
        self.assertEqual("", self.save())
        good = self.path.read_bytes()
        head, kinds, values, _end = good.split(b"\n")
        damaged = {
            "an empty file": b"",
            "half of the file": good[:len(good) // 2],
            "no JSON": b"not json\n" * 3,
            "a changed value": head + b"\n" + kinds + b"\n"
            + values.replace(b"2.5", b"2.6", 1) + b"\n",
            "a changed kind": head + b"\n" + kinds.replace(b'"float"', b'"int"', 1)
            + b"\n" + values + b"\n",
            "a record with no code": head.replace(b'"code"', b'"c0de"', 1) + b"\n"
            + kinds + b"\n" + values + b"\n",
        }
        for name, content in damaged.items():
            with self.subTest(case=name):
                self.path.write_bytes(content)
                self.assertIsNone(self.load())
        self.path.write_bytes(good)
        self.assertIsNotNone(self.load())

    def test_values_of_another_result_do_not_load_also_with_a_true_checksum(self):
        # A whole file of other values, with the record of this approval.
        other = [*INVENTED[:-1], "another value"]
        kinds, values = approved_values._encode(other, "invented")
        self.assertEqual("", self.save())
        record = json.loads(self.path.read_bytes().split(b"\n")[0])
        record["body_sha256"] = hashlib.sha256(kinds + b"\n" + values).hexdigest()
        self.path.write_bytes(json.dumps(record).encode() + b"\n" + kinds + b"\n"
                              + values + b"\n")
        self.assertIsNone(self.load())
        # save() refuses values that are not the approved result.
        self.path.unlink()
        self.assertEqual("", self.save(other))
        self.assertFalse(self.path.exists())

    def test_a_value_that_the_file_cannot_keep_gets_no_file_and_no_error(self):
        class Text(str):
            pass

        for values in ([1, date(2024, 1, 1)], [Text("a")], [float("inf")], [b"bytes"]):
            with self.subTest(values=repr(values)):
                self.assertEqual("", self.save(values, identity={
                    **self.identity, "result_revision": "0" * 64}))
                self.assertFalse(self.path.exists())

    def test_a_write_that_fails_gives_one_line_and_leaves_no_file(self):
        with values_write_fails():
            line = self.save()
        self.assertEqual(approved_values.NOT_SAVED.format(
            variable="invented", reason="OSError"), line)
        self.assertEqual([], list((self.root / approved_values.FOLDER).iterdir()))
        # The line has no value of the column and no path.
        self.assertNotIn("text", line)
        self.assertNotIn(str(self.root), line)

    def test_a_new_approval_replaces_the_file_and_the_same_record_stays(self):
        self.assertEqual("", self.save())
        first = self.path.read_bytes()
        os.utime(self.path, (1, 1))
        self.assertEqual("", self.save(rewrite=False))
        self.assertEqual(1, self.path.stat().st_mtime)
        # A new approval: another attempt with another result.
        values = [1, 2, 3]
        identity = identity_of(values)
        new = self.attempt.with_name("two")
        self.assertEqual("", self.save(values, attempt=new, identity=identity,
                                       rewrite=False))
        self.assertNotEqual(first, self.path.read_bytes())
        self.assertEqual(values, self.load(attempt=new, identity=identity))
        self.assertIsNone(self.load())
        self.assertEqual([self.path.name],
                         [path.name for path in self.path.parent.iterdir()])

    def test_the_code_fingerprint_follows_the_files_and_the_release(self):
        repo = self.root / "repo"
        code = repo / "Codes" / "harmonization"
        code.mkdir(parents=True)
        (code / "proposal_executor.py").write_text("one\n")
        first = approved_values._fingerprint(repo)
        self.assertEqual(first, approved_values._fingerprint(repo))
        (code / "proposal_executor.py").write_text("two\n")
        second = approved_values._fingerprint(repo)
        self.assertNotEqual(first, second)
        (repo / "release.json").write_text('{"version": "1"}')
        third = approved_values._fingerprint(repo)
        self.assertNotIn(third, {first, second})
        (repo / "release.json").write_text('{"version": "2"}')
        self.assertNotEqual(third, approved_values._fingerprint(repo))
        # The fingerprint of this tree is read one time.
        self.assertEqual(approved_values.code_fingerprint(),
                         approved_values.code_fingerprint())
        self.assertRegex(approved_values.code_fingerprint(), r"\A[0-9a-f]{64}\Z")

    def test_hsize_and_relationharm_get_no_file_at_the_approval(self):
        values = [1, 2]
        for variable in ("hsize", "relationharm"):
            with self.subTest(variable=variable):
                approved_columns._save_values(
                    self.survey, variable, self.attempt, values,
                    identity_of(values, variable), {}, None)
                self.assertFalse((self.root / approved_values.FOLDER).exists())
        notes = []
        approved_columns._save_values(self.survey, "invented", self.attempt, values,
                                      identity_of(values), {}, notes.append)
        self.assertEqual([], notes)
        self.assertTrue(self.path.is_file())

    def test_the_count_line(self):
        self.assertEqual("Approved results: 11 variables used saved values, "
                         "1 variable computed again.", approved_values.count_line(11, 1))
        self.assertEqual("Approved results: 1 variable used saved values, "
                         "0 variables computed again.", approved_values.count_line(1, 0))

    # -- the guard of the model tools and the cleanup (2026-11-12) ---------

    def test_the_tool_guard_knows_a_file_that_save_wrote(self):
        """row_values_guard is the one rule of the model tools. It knows the
        file by the folder, a copy by its first line, and the temporary
        file of a write. The tools are tested in
        Codes/readiness/tests/test_row_values_guard.py."""
        self.assertEqual(approved_values.FOLDER, row_values_guard.FOLDER)
        temporary: list[Path] = []
        real = approved_values.file_retry.replace

        def replace(source, target):
            temporary.append(Path(source))
            return real(source, target)

        with mock.patch.object(approved_values.file_retry, "replace", replace):
            self.assertEqual("", self.save())
        self.assertTrue(row_values_guard.holds_row_values(self.path))
        self.assertTrue(row_values_guard.starts_with_record(self.path.read_bytes()))
        # The temporary file of the write is in the folder, with the name
        # that _remove_old_temporary looks for.
        self.assertEqual(1, len(temporary))
        self.assertTrue(row_values_guard.in_folder(temporary[0]))
        self.assertTrue(temporary[0].match(".*" + approved_values.SUFFIX + ".*.tmp"))
        # A copy with another name in another folder, with every value.
        copy = self.root / "notes.txt"
        shutil.copyfile(self.path, copy)
        self.assertTrue(row_values_guard.holds_row_values(copy))
        with self.assertRaises(row_values_guard.Refused):
            row_values_guard.check(copy)
        # The file tool of the harmonization agents reads a codebook through
        # ddi_rows. A values file gives no row there.
        rows = questionnaire_log.ddi_rows(self.path)
        self.assertEqual(((), row_values_guard.REASON), (rows.rows, rows.problem))
        # The other direction: the folder and a normal file of Work.
        other = self.root / "run-notes.txt"
        other.write_text("an invented note\n", encoding="utf-8")
        self.assertFalse(row_values_guard.holds_row_values(other))
        self.assertFalse(row_values_guard.holds_row_values(self.path.parent))
        row_values_guard.check(other)

    def test_forget_removes_the_file_of_the_variable_of_an_attempt(self):
        self.assertEqual("", self.save())
        # The other direction: another variable, and a path with another
        # shape, remove nothing.
        approved_values.forget(self.root / "variables" / "other" / "attempts" / "one")
        approved_values.forget(self.root / "invented")
        approved_values.forget(self.root / "sections" / "invented" / "attempts" / "one")
        approved_values.forget_variable(self.survey, "other")
        self.assertTrue(self.path.is_file())
        # A newer attempt of the variable got a decision with no result.
        approved_values.forget(self.attempt.with_name("two"))
        self.assertFalse(self.path.exists())
        approved_values.forget(self.attempt)  # no file: no error
        self.assertEqual("", self.save())
        approved_values.forget_variable(self.survey, "invented")
        self.assertFalse(self.path.exists())

    def decision_patches(self):
        """The patches that let save_skip and save_missing run on an attempt
        folder with no records. Only the write of the decision and the
        cleanup after it run for real."""
        written: list[Path] = []
        names = {"_attempt_root": lambda path: Path(path),
                 "_read_decision": lambda root: None,
                 "_read_local_failure": lambda root: None,
                 "_display_records": lambda root: None,
                 "_decision_pointers": lambda root: {},
                 "_notes_at_decision": lambda root: None,
                 "_with_notes": lambda record, notes: record,
                 "_attempt_variable": lambda root: "invented",
                 "_missing_rows": lambda root: 2,
                 "_missing_identity": lambda root, rows: {},
                 "_artifact_path": lambda root, name: Path(root) / name,
                 "_write_json_immutable": lambda path, record: written.append(path)}
        for name, fake in names.items():
            patch = mock.patch.object(proposal_review, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        return written

    def test_a_skip_and_a_set_to_missing_remove_the_values_file(self):
        written = self.decision_patches()
        new = self.attempt.with_name("two")
        for save_decision, record in ((proposal_review.save_skip, "skip.json"),
                                      (proposal_review.save_missing, "missing.json")):
            with self.subTest(record=record):
                self.assertEqual("", self.save())
                self.assertTrue(self.path.is_file())
                save_decision(new)
                self.assertEqual(new / record, written[-1])
                self.assertFalse(self.path.exists())
                # The values of another variable stay.
                other = self.path.with_name("other.jsonl")
                other.write_bytes(b"{}")
                save_decision(new)
                self.assertTrue(other.is_file())

    def test_save_removes_an_old_temporary_file_of_the_folder(self):
        folder = self.path.parent
        folder.mkdir(parents=True)
        old = folder / ".other.jsonl.k3x9.tmp"
        new = folder / ".other.jsonl.p7w2.tmp"
        kept = folder / "other.jsonl"
        for path in (old, new, kept):
            path.write_bytes(b'["an invented value"]')
        age = time.time() - approved_values.OLD_TEMPORARY_SECONDS - 60
        os.utime(old, (age, age))
        os.utime(kept, (age, age))
        self.assertEqual("", self.save())
        # The old temporary file goes. A temporary file of a write that can
        # run now stays, and an old values file of another variable stays.
        self.assertEqual([".other.jsonl.p7w2.tmp", "invented.jsonl", "other.jsonl"],
                         sorted(path.name for path in folder.iterdir()))
        self.assertTrue(exact_columns(INVENTED, self.load()))

    def test_a_fresh_run_moves_the_values_files_that_it_sets_aside(self):
        folder = self.path.parent
        variable = schema_catalog.AGENTS[0].variables[0]
        code = schema_catalog.AGENTS[0].code
        names = ("invented.jsonl", variable + ".jsonl", ".invented.jsonl.k3x9.tmp")
        content = b'["an invented value"]'

        def plant(stamp):
            folder.mkdir(parents=True, exist_ok=True)
            for name in names:
                (folder / name).write_bytes(content)
            archive = self.root / "archive" / stamp
            archive.mkdir(parents=True)
            return archive

        def held(place):
            return sorted(path.name for path in place.iterdir()) \
                if place.is_dir() else []

        # One agent: the files of its variables move, and the others stay.
        archive = plant("one")
        fresh_run._set_values_aside(
            types.SimpleNamespace(work=self.root, section=code), archive)
        self.assertEqual([".invented.jsonl.k3x9.tmp", "invented.jsonl"], held(folder))
        self.assertEqual([variable + ".jsonl"],
                         held(archive / approved_values.FOLDER))
        # The whole run: every file of the folder moves, also a temporary
        # file. Nothing is deleted, and the tool guard knows the moved files.
        archive = plant("two")
        fresh_run._set_values_aside(
            types.SimpleNamespace(work=self.root, section=None), archive)
        self.assertEqual([], held(folder))
        self.assertEqual(sorted(names), held(archive / approved_values.FOLDER))
        for name in names:
            moved = archive / approved_values.FOLDER / name
            self.assertEqual(content, moved.read_bytes())
            self.assertTrue(row_values_guard.holds_row_values(moved))
        # The other direction: a file of Work outside the folder stays, and
        # a run with no values folder makes no folder in the archive.
        archive = plant("three")
        other = self.root / "benchmarks.json"
        other.write_text("{}", encoding="utf-8")
        approved_values.set_aside(self.root, archive)
        self.assertTrue(other.is_file())
        empty = self.root / "archive" / "four"
        empty.mkdir()
        approved_values.set_aside(self.root / "no-such-folder", empty)
        self.assertEqual([], held(empty))

    def test_each_adopt_call_of_the_run_passes_the_note(self):
        """A values file that code could not write gives one dim line at
        each place where the run adopts an approved column."""
        tree = ast.parse(Path(section_run.__file__).read_text(encoding="utf-8"))
        calls = [node for node in ast.walk(tree)
                 if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute)
                 and node.func.attr == "adopt"
                 and isinstance(node.func.value, ast.Name)
                 and node.func.value.id == "approved_columns"]
        self.assertEqual(4, len(calls))
        for call in calls:
            with self.subTest(line=call.lineno):
                self.assertIn("note", [keyword.arg for keyword in call.keywords])


def fix_plan(case):
    """The plan of the invented survey with no merge step, as in
    test_export_do.ExportTests: persons.dta holds the assembled rows."""
    plan_path = case.prep / "assembly-plan.json"
    plan = json.loads(plan_path.read_text())
    plan["steps"] = []
    plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
    plan_path.write_text(json.dumps(plan, indent=2) + "\n")


class ExportCase(unittest.TestCase):
    """The helpers of the export tests of this file."""

    survey: Path
    work: Path

    def folder(self) -> Path:
        return self.work / approved_values.FOLDER

    def files(self) -> dict[str, bytes]:
        folder = self.folder()
        return {path.name: path.read_bytes() for path in sorted(folder.iterdir())} \
            if folder.is_dir() else {}

    def keep_files(self):
        """Put the values files back after the test."""
        before = self.files()

        def restore():
            shutil.rmtree(self.folder(), ignore_errors=True)
            self.folder().mkdir()
            for name, content in before.items():
                (self.folder() / name).write_bytes(content)

        self.addCleanup(restore)
        return before

    def export(self, forced=False):
        """(the result, the variables that the draft step computed again,
        the values of the replay of the Stata check, the variables that this
        replay computed again). ``forced`` is the export of before this
        change: no values file is read or written."""
        calls: list[str] = []
        real = export_do._replay_record

        def counted(survey, record, store, columns):
            calls.append(record.variable)
            return real(survey, record, store, columns)

        patches = [mock.patch.object(export_do, "_replay_record", counted)]
        if forced:
            patches += [mock.patch.object(approved_values, "load", return_value=None),
                        mock.patch.object(approved_values, "save", return_value="")]
        for patch in patches:
            patch.start()
        try:
            result = export_do.export_survey(self.survey)
            draft = list(calls)
            calls.clear()
            values = export_do.replay_export(result)
            return result, draft, values, list(calls)
        finally:
            for patch in patches:
                patch.stop()

    def outputs(self, result):
        """What the draft step gives: the do-file, export.json, report.md,
        and the fields of the result that the Stata check reads."""
        return {
            "do-file": result.path.read_bytes(),
            "export.json": result.manifest_path.read_bytes(),
            "report.md": result.report_path.read_bytes(),
            "included": result.included,
            "pending": dict(result.pending),
            "status": result.status,
            "stale": dict(result.stale),
            "blocks": [(record.variable, record.result_revision, record.inputs,
                        record.form, record.do_file_block())
                       for record in result.records],
        }

    def assert_same_export(self, got, forced):
        """``got`` and ``forced`` are tuples of export()."""
        self.assertEqual(self.outputs(forced[0]), self.outputs(got[0]))
        self.assertEqual(set(forced[2]), set(got[2]))
        for name, column in forced[2].items():
            self.assertTrue(exact_columns(column, got[2][name]), name)


class SavedValuesExportTests(ExportCase):
    """The export of the invented survey after a whole run with 11 approved
    variables."""

    @classmethod
    def setUpClass(cls):
        from test_export_do import ExportTests  # noqa: PLC0415 - not collected here

        cls.source = ExportTests
        ExportTests.setUpClass()
        cls.survey = ExportTests.fixture.survey
        cls.work = ExportTests.fixture.work
        cls.result = ExportTests.result
        cls.names = list(cls.result.included)
        cls.forced = cls.export(cls, forced=True)

    @classmethod
    def tearDownClass(cls):
        cls.source.tearDownClass()

    def record_of(self, variable):
        return next(r for r in self.result.records if r.variable == variable)

    def test_the_run_saved_the_values_of_each_approved_variable(self):
        self.assertEqual(11, len(self.names))
        self.assertEqual(sorted(name + ".jsonl" for name in self.names),
                         sorted(self.files()))
        self.assertEqual(self.work / "approved-values", self.folder())
        for name in self.names:
            with self.subTest(variable=name):
                record = self.record_of(name)
                saved = json.loads(self.files()[name + ".jsonl"].split(b"\n")[0])
                self.assertEqual(name, saved["variable"])
                self.assertEqual(record.attempt.relative_to(self.work).as_posix(),
                                 saved["attempt"])
                self.assertEqual(record.result_revision, saved["result_revision"])
                self.assertEqual(record.identity, saved["identity"])
                self.assertEqual(approved_values.code_fingerprint(), saved["code"])
                self.assertEqual(dict(proposal_review.approved_inputs(record.attempt)),
                                 saved["inputs"]["pins"])

    def test_saved_values_give_no_replay_and_the_files_of_a_full_replay(self):
        before = self.files()
        got = self.export()
        result, draft, _values, check = got
        self.assertEqual([], draft)
        self.assertEqual([], check)
        self.assertEqual(tuple(self.names), result.values_used)
        self.assertEqual((), result.values_computed)
        self.assertEqual((), result.values_notes)
        # The export of before computes each of the 11 variables two times.
        self.assertEqual(self.names, self.forced[1])
        self.assertEqual(self.names, self.forced[3])
        self.assertEqual((), self.forced[0].values_used)
        self.assertEqual("ready_for_verification", self.forced[0].status)
        self.assert_same_export(got, self.forced)
        # An export with good files writes no values file.
        self.assertEqual(before, self.files())

    @unittest.skipUnless(os.environ.get("GLD_STATA_EXE"),
                         "Set GLD_STATA_EXE for the Stata check")
    def test_the_stata_check_gives_the_same_report(self):
        exe = os.environ["GLD_STATA_EXE"]
        # The paths, the logs and the times of one check are its own.
        own = {"path", "runs", "inputs", "assembly_path", "final_path"}
        calls: list[str] = []
        real = export_do._replay_record

        def counted(survey, record, store, columns):
            calls.append(record.variable)
            return real(survey, record, store, columns)

        with mock.patch.object(export_do, "_replay_record", counted):
            with_values = export_verify.verify_export(
                export_do.export_survey(self.survey), stata_exe=exe)
            self.assertEqual([], calls)
            with mock.patch.object(approved_values, "load", return_value=None), \
                    mock.patch.object(approved_values, "save", return_value=""):
                computed = export_verify.verify_export(
                    export_do.export_survey(self.survey), stata_exe=exe)
            self.assertEqual(self.names * 2, calls)
        self.assertEqual("passed", computed["status"], computed.get("reason"))
        self.assertEqual(11, computed["variables_compared"])
        self.assertEqual({key: value for key, value in computed.items() if key not in own},
                         {key: value for key, value in with_values.items()
                          if key not in own})

    def change_record(self, variable, change):
        """Write the values file of ``variable`` with a changed record."""
        path = self.folder() / (variable + ".jsonl")
        head, rest = path.read_bytes().split(b"\n", 1)
        record = json.loads(head)
        change(record)
        path.write_bytes(json.dumps(record, sort_keys=True).encode() + b"\n" + rest)

    def other_values(self, variable):
        """A whole values file of another column, with a true checksum and
        the record of the approval."""
        path = self.folder() / (variable + ".jsonl")
        head, kinds, values, _end = path.read_bytes().split(b"\n")
        column = approved_values._decode(kinds, values)
        column[0] = "another value" if isinstance(column[0], str) else column[0] + 1
        kinds, values = approved_values._encode(column, variable)
        record = json.loads(head)
        record["body_sha256"] = hashlib.sha256(kinds + b"\n" + values).hexdigest()
        path.write_bytes(json.dumps(record, sort_keys=True).encode() + b"\n" + kinds
                         + b"\n" + values + b"\n")

    def test_each_unusable_file_gives_the_replay_and_the_same_files(self):
        good = self.keep_files()
        path = self.folder() / "age.jsonl"

        def other_data(record):
            record["identity"]["input_revision"]["assembled_dataset"]["sha256"] = "0" * 64

        def other_parent(record):
            self.assertIn("age", record["inputs"]["pins"])
            record["inputs"]["pins"]["age"] = "0" * 64

        cases = [
            ("a missing file", "age", path.unlink),
            ("a damaged file", "age",
             lambda: path.write_bytes(good["age.jsonl"][:-40])),
            ("values that do not give the approved revision", "age",
             lambda: self.other_values("age")),
            ("values of another assembled.dta", "age",
             lambda: self.change_record("age", other_data)),
            ("values of another payload", "age",
             lambda: self.change_record("age", lambda record: record["identity"].update(
                 shared_payload_sha256="0" * 64))),
            ("values of another attempt", "age",
             lambda: self.change_record("age", lambda record: record.update(
                 attempt=record["attempt"] + "-old"))),
            ("values of another code", "age",
             lambda: self.change_record("age", lambda record: record.update(
                 code="0" * 64))),
            ("values that used another result of a parent", "lstatus",
             lambda: self.change_record("lstatus", other_parent)),
        ]
        self.assertIn("age", self.record_of("lstatus").inputs)
        for name, variable, damage in cases:
            with self.subTest(case=name):
                damage()
                got = self.export()
                # Only that variable is computed again: in the draft step,
                # which saves its values, and not in the Stata check.
                self.assertEqual([variable], got[1])
                self.assertEqual([], got[3])
                self.assertEqual((variable,), got[0].values_computed)
                self.assertEqual(10, len(got[0].values_used))
                self.assert_same_export(got, self.forced)
                # The replay gave the approved result, so the file is good
                # again, and the next export computes nothing.
                self.assertEqual(good, self.files())
                self.assertEqual([], self.export()[1])

    def test_an_unusable_file_gives_the_replay_in_the_stata_check_too(self):
        self.keep_files()
        result = export_do.export_survey(self.survey)
        (self.folder() / "age.jsonl").unlink()
        calls: list[str] = []
        real = export_do._replay_record

        def counted(survey, record, store, columns):
            calls.append(record.variable)
            return real(survey, record, store, columns)

        with mock.patch.object(export_do, "_replay_record", counted):
            values = export_do.replay_export(result)
        self.assertEqual(["age"], calls)
        self.assertTrue(exact_columns(self.forced[2]["age"], values["age"]))
        # The replay of the Stata check writes no file.
        self.assertFalse((self.folder() / "age.jsonl").exists())

    def test_a_changed_code_fingerprint_computes_every_variable_again(self):
        good = self.keep_files()
        with mock.patch.object(approved_values, "code_fingerprint",
                               return_value="0" * 64):
            got = self.export()
            self.assertEqual(self.names, got[1])
            self.assert_same_export(got, self.forced)
            # The files have the new fingerprint now, so the next export
            # with that code computes nothing.
            self.assertNotEqual(good, self.files())
            self.assertEqual([], self.export()[1])
        # With the code of today, the files of the other code are not used.
        self.assertEqual(self.names, self.export()[1])

    def test_approvals_of_before_this_change_get_their_files_at_the_first_export(self):
        good = self.keep_files()
        shutil.rmtree(self.folder())
        got = self.export()
        self.assertEqual(self.names, got[1])
        self.assertEqual((), got[0].values_used)
        self.assertEqual(tuple(self.names), got[0].values_computed)
        self.assert_same_export(got, self.forced)
        self.assertEqual(good, self.files())
        second = self.export()
        self.assertEqual([], second[1])
        self.assertEqual([], second[3])
        self.assert_same_export(second, self.forced)

    def test_a_stale_approval_is_computed_again_at_each_export(self):
        # The approval of lstatus gets an invented old pin of age, as in
        # test_export_do.stale_pair. The replay decides, as before.
        good = self.keep_files()
        attempt = self.record_of("lstatus").attempt
        real = proposal_review.approved_inputs

        def pinned(found):
            pins = dict(real(found))
            if Path(found) == attempt:
                pins["age"] = "f" * 64
            return pins

        with mock.patch.object(export_do.proposal_review, "approved_inputs",
                               side_effect=pinned):
            got = self.export()
            forced = self.export(forced=True)
        self.assertEqual(["lstatus"], got[1])
        self.assertEqual(["lstatus"], got[3])
        self.assertEqual({"lstatus": ("age",)}, dict(got[0].stale))
        self.assert_same_export(got, forced)
        self.assertEqual(good, self.files())

    def test_a_damaged_payload_file_stops_the_export_as_before(self):
        # Added (2026-11-12, fix round 1). The replay reads the payload
        # files through questionnaire_extract._verified_find_inputs, and a
        # changed categorical profile file stops the export there. The
        # export with saved values must stop with the same error, and it
        # must compute nothing. The extra key is invented.
        good = self.keep_files()
        payload = next(record.payload for record in self.result.records
                       if record.payload is not None)
        target = Path(payload.root) / payload_builder.CATEGORIES_NAME
        before = target.read_bytes()
        self.addCleanup(target.write_bytes, before)
        changed = json.loads(before)
        changed["invented_extra_key"] = 1
        target.write_text(json.dumps(changed), encoding="utf-8")
        errors = []
        for forced in (True, False):
            with self.assertRaises(section_session.SectionSessionError) as caught:
                self.export(forced=forced)
            errors.append(str(caught.exception))
        self.assertEqual("The categorical profile cache does not match the "
                         "shared payload", errors[0])
        self.assertEqual(errors[0], errors[1])
        self.assertEqual(good, self.files())
        # With the payload file of before, the saved values are used again.
        target.write_bytes(before)
        got = self.export()
        self.assertEqual([], got[1])
        self.assert_same_export(got, self.forced)

    def test_a_replay_with_another_result_keeps_the_block_out_as_before(self):
        # The file of age is gone, and the replay of age gives another
        # result. age stays out, and lstatus, which needs age, stays out
        # too. No values file of the other result is written.
        self.keep_files()
        (self.folder() / "age.jsonl").unlink()
        real = export_do._replay_record

        def other(survey, record, store, columns):
            values, revision = real(survey, record, store, columns)
            return values, ("0" * 64 if record.variable == "age" else revision)

        outcomes = []
        for forced in (False, True):
            patches = [mock.patch.object(export_do, "_replay_record", side_effect=other)]
            if forced:
                patches += [mock.patch.object(approved_values, "load", return_value=None),
                            mock.patch.object(approved_values, "save", return_value="")]
            for patch in patches:
                patch.start()
            try:
                outcomes.append(export_do.export_survey(self.survey))
            finally:
                for patch in patches:
                    patch.stop()
        got, forced = outcomes
        self.assertNotIn("age", got.included)
        self.assertNotIn("lstatus", got.included)
        self.assertIn("The approved result changed on replay.", got.pending["age"])
        self.assertEqual(self.outputs(forced), self.outputs(got))
        self.assertFalse((self.folder() / "age.jsonl").exists())

    def test_a_changed_assembled_dta_uses_no_saved_values(self):
        # A changed assembled.dta gives another input revision, so no
        # approval of the old data is usable. The export of today stops or
        # keeps every block out, and the saved values change nothing there.
        good = self.keep_files()
        dataset = self.result.dataset_path
        original = dataset.read_bytes()
        times = dataset.stat()

        def restore():
            dataset.write_bytes(original)
            os.utime(dataset, ns=(times.st_atime_ns, times.st_mtime_ns))

        self.addCleanup(restore)
        frame = pd.read_stata(dataset, convert_categoricals=False)
        frame.loc[0, "age"] = frame.loc[0, "age"] + 1
        frame.to_stata(dataset, write_index=False, version=118)
        outcomes = []
        for forced in (False, True):
            patches = [mock.patch.object(approved_values, "load", return_value=None),
                       mock.patch.object(approved_values, "save", return_value="")] \
                if forced else []
            for patch in patches:
                patch.start()
            try:
                result = export_do.export_survey(self.survey)
                outcomes.append((result.included, result.values_used,
                                 {name: reason.split(":")[0]
                                  for name, reason in result.pending.items()}))
            except export_do.ExportError as error:
                outcomes.append(("stopped", (), type(error).__name__))
            finally:
                for patch in patches:
                    patch.stop()
        self.assertEqual(outcomes[1], outcomes[0])
        self.assertEqual((), outcomes[0][1])
        self.assertNotIn("age", outcomes[0][0])
        self.assertEqual(good, self.files())

    def test_a_values_file_that_cannot_be_written_gives_one_line_and_the_same_files(self):
        self.keep_files()
        (self.folder() / "age.jsonl").unlink()
        with values_write_fails():
            got = self.export()
        self.assertEqual((approved_values.NOT_SAVED.format(
            variable="age", reason="OSError"),), got[0].values_notes)
        self.assertEqual(["age"], got[1])
        self.assert_same_export(got, self.forced)
        self.assertEqual(sorted(name + ".jsonl" for name in self.names if name != "age"),
                         sorted(self.files()))

    def test_the_export_shows_one_dim_line_with_the_two_counts(self):
        self.keep_files()
        (self.folder() / "age.jsonl").unlink()
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append, plain=True)
        report = {"status": "failed", "reason": "an invented stop", "repairable": False}
        with mock.patch.object(export_run.export_verify, "verify_export",
                               return_value=report), \
                values_write_fails():
            code = export_run.run(self.survey, screen, repair=False)
        self.assertEqual(2, code)
        text = "\n".join(lines)
        count = approved_values.count_line(10, 1)
        self.assertEqual("Approved results: 10 variables used saved values, "
                         "1 variable computed again.", count)
        self.assertEqual(1, text.count(count))
        self.assertEqual(1, text.count("The values of age were not saved (OSError)."))
        # No line of the screen holds a path of a values file.
        self.assertNotIn(approved_values.FOLDER, text)

    def test_a_replay_of_the_saved_run_passes_the_line_of_a_failed_write(self):
        """replay_saved and replay_earlier gave no dim line for a values
        file that code could not write. Now they pass it to ``note``."""
        self.keep_files()
        last = schema_catalog.AGENT_CODES[-1]
        replays = {
            "replay_saved": lambda notes: section_run.replay_saved(
                self.survey, state=section_run.RunState(), note=notes.append),
            "replay_earlier": lambda notes: section_run.replay_earlier(
                self.survey, last, state=section_run.RunState(), note=notes.append),
        }
        for name, replay in replays.items():
            with self.subTest(replay=name):
                shutil.rmtree(self.folder())
                notes: list[str] = []
                with values_write_fails():
                    replay(notes)
                self.assertIn(approved_values.NOT_SAVED.format(
                    variable="age", reason="OSError"), notes)
                self.assertEqual({}, self.files())
                # The other direction: a write that works gives no line.
                notes.clear()
                replay(notes)
                self.assertEqual([], notes)
                self.assertIn("age.jsonl", self.files())

    def test_a_fresh_run_moves_the_values_files_to_its_archive(self):
        """The fresh run of a copy of the invented survey: the saved run
        moves to the archive, and the values files move with it. The folder
        of the run holds no values file after it, and nothing is deleted."""
        base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, base, True)
        survey = base / self.survey.name
        shutil.copytree(self.survey, survey)
        work = fresh_run.work_folder(survey)
        folder = work / approved_values.FOLDER
        self.assertEqual(sorted(self.files()),
                         sorted(path.name for path in folder.iterdir()))
        archive = fresh_run.move(fresh_run.scan(survey))
        self.assertTrue(archive.is_dir())
        self.assertEqual([], list(folder.iterdir()))
        moved = archive / approved_values.FOLDER
        self.assertEqual(self.files(), {path.name: path.read_bytes()
                                        for path in sorted(moved.iterdir())})
        # Every values file below Work/harmonization is in that one folder
        # of the archive, and the tool guard knows each of them.
        found = [path for path in work.rglob("*")
                 if path.is_file() and row_values_guard.holds_row_values(path)]
        self.assertEqual(sorted(moved.iterdir()), sorted(found))
        self.assertEqual(11, len(found))
        # The survey of the other tests keeps its files.
        self.assertEqual(11, len(self.files()))

    def test_no_export_file_and_no_record_names_the_values_folder(self):
        result = self.export()[0]
        for path in (result.path, result.manifest_path, result.report_path):
            self.assertNotIn(approved_values.FOLDER, path.read_text(encoding="utf-8"))
        self.assertNotIn(self.folder(), result.control_paths)


class AutomaticValuesTests(AutomaticRunCase, ExportCase):
    """educat7 with its automatic variables educat5 and educat4."""

    NAMES = ["educat7", "educat5", "educat4"]

    def setUp(self):
        super().setUp()
        fix_plan(self.case)

    def record(self, variable):
        return json.loads(self.files()[variable + ".jsonl"].split(b"\n")[0])

    def test_an_automatic_approval_saves_its_values_and_the_export_uses_them(self):
        self.educat7()
        code, lines = self.edu("k", "a", "a", "a", "k", "k", "k")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(sorted(name + ".jsonl" for name in self.NAMES),
                         sorted(self.files()))
        for name in ("educat5", "educat4"):
            saved = self.record(name)
            self.assertIn(f"variables/{name}/", saved["attempt"])
            self.assertEqual({"educat7": self.record("educat7")["result_revision"]},
                             saved["inputs"]["pins"])
        first = self.files()
        got = self.export()
        forced = self.export(forced=True)
        self.assertTrue(set(self.NAMES) <= set(got[0].included), got[0].pending)
        self.assertEqual([], got[1])
        self.assertEqual([], got[3])
        self.assertEqual(set(self.NAMES), set(forced[1]))
        self.assert_same_export(got, forced)
        self.assertEqual(first, self.files())

        # A new educat7 result with no decision on its automatic cards: the
        # old values of educat5 and educat4 are not used, and the two
        # variables stay out, as before.
        self.educat7(shift=1)
        code, lines = self.edu("a", "k", "k")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotEqual(first["educat7.jsonl"], self.files()["educat7.jsonl"])
        # CHANGED (2026-11-12, guard of the values files). The test asserted
        # that the old values file of educat5 stays on the disk after the
        # skip of its card. A skip is a decision with no result, and the
        # values of the approval of before must not stay in Work. So the
        # skip now removes the files of educat5 and educat4, and the test
        # asserts that. The test then puts the two old files back by hand,
        # so the export still meets them, as it did before this change. The
        # assertions after it did not change: the export does not use them.
        self.assertEqual(["educat7.jsonl"], sorted(self.files()))
        for name in ("educat5", "educat4"):
            (self.folder() / (name + ".jsonl")).write_bytes(first[name + ".jsonl"])
        self.assertEqual(first["educat5.jsonl"], self.files()["educat5.jsonl"])
        got = self.export()
        forced = self.export(forced=True)
        self.assertIn("educat7", got[0].included)
        self.assertNotIn("educat5", got[0].included)
        self.assertNotIn("educat5", got[0].values_used)
        self.assertEqual([], got[1])
        self.assert_same_export(got, forced)

    def test_an_automatic_approval_of_before_gets_its_file_at_the_first_export(self):
        self.educat7()
        code, lines = self.edu("k", "a", "a", "a", "k", "k", "k")
        self.assertEqual(0, code, "\n".join(lines))
        good = self.files()
        shutil.rmtree(self.folder())
        got = self.export()
        self.assertEqual(set(self.NAMES), set(got[1]))
        self.assertEqual([], got[3])
        self.assertEqual(good, self.files())
        self.assertEqual([], self.export()[1])

    def test_a_values_file_that_cannot_be_written_does_not_stop_the_approval(self):
        self.educat7()
        with values_write_fails():
            code, lines = self.edu("k", "a", "a", "a", "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual({}, self.files())
        for name in self.NAMES:
            self.assertEqual(1, text.count(f"The values of {name} were not saved (OSError)."))
            self.assertIn(f"{name} approved", text)
        self.assertIn("EDU: 3 approved, 0 skipped, 4 unresolved, 0 open", text)


if __name__ == "__main__":
    unittest.main()
