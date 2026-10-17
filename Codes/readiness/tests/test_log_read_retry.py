#!/usr/bin/env python3
"""Tests for a run log that the system does not let the run read.

The owner's report, 2026-10-17: on the work laptop, harmonization-readiness
stopped after the DOCUMENTS line "doc-review sends nothing to the model, so
it asks nothing." with only "GLD: [Errno 22] Invalid argument". The read of
data_log.jsonl in fresh_checks.log_marks failed (runlog.read_entries,
Path.read_text). The file was a OneDrive online-only file (attributes
4199968: recall on data access, offline, reparse point, sparse, archive)
that Windows could not download. The owner approved the plan: "Ok i
agree... I think that approach makes sense".

Each rule is tested in both directions. A read that fails on every try
gives an unknown mark, one flag line, and a run that goes on. A read that
works on a later try, and a log that reads at once, give the real count.
runlog.read_entries still raises after the last try, so the other callers
see a message that names the file. The OneDrive sentences show only for
the attribute "recall on data access" or "offline".

No model and no network. The survey ZZZ_2025_LFS, its log entries and the
file attributes are invented. The fault is a patched Path.read_text that
raises OSError(22, "Invalid argument"), as the work laptop did.
"""
from __future__ import annotations

import contextlib
import errno
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import fresh_checks  # noqa: E402
import readiness_blocks  # noqa: E402
import readiness_rule  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import screen_fixtures as sf  # noqa: E402

SID = "ZZZ_2025_LFS"
AGENT = fresh_checks.AGENT_ACTOR


@contextlib.contextmanager
def faulty_read(name: str, times: int | None = None
                ) -> Iterator[dict[str, int]]:
    """Path.read_text of the file ``name`` raises OSError(22) ``times``
    times (None: every time). Then it reads as usual."""
    real = Path.read_text
    state = {"tries": 0, "failed": 0}

    def read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        if self.name == name:
            state["tries"] += 1
            if times is None or state["failed"] < times:
                state["failed"] += 1
                raise OSError(errno.EINVAL, "Invalid argument")
        return real(self, *args, **kwargs)

    with mock.patch.object(Path, "read_text", read_text):
        yield state


class Case(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.meta = Path(holder.name) / "metadata"
        self.meta.mkdir()
        # The waits of the retry, so a test does not wait 1 second.
        patch = mock.patch.object(runlog, "sleep")
        self.sleep = patch.start()
        self.addCleanup(patch.stop)

    def logs(self, data: int = 2, doc: int = 1) -> None:
        """``data`` entries in the data log and ``doc`` in the doc log."""
        log = runlog.RunLog(self.meta, "data", SID)
        for index in range(data):
            log.record("run", check=readiness_rule.CHECK_NAME["data"],
                       state="OK", files=index)
        log = runlog.RunLog(self.meta, "doc", SID)
        for index in range(doc):
            log.record("run", check=readiness_rule.CHECK_NAME["doc"],
                       state="PROCEED", files=index)


# ---------------------------------------------------------------------------
# runlog.read_entries
# ---------------------------------------------------------------------------


class TestTheLogRead(Case):
    def test_a_read_that_fails_every_try_raises_an_error_that_names_it(self):
        self.logs()
        path = self.meta / "data_log.jsonl"
        with faulty_read(path.name) as state, \
                self.assertRaises(runlog.LogReadError) as caught:
            list(runlog.read_entries(path))
        error = caught.exception
        self.assertIsInstance(error, OSError)
        self.assertEqual(errno.EINVAL, error.errno)
        self.assertIn(str(path), str(error))
        self.assertIn("Invalid argument", str(error))
        self.assertIn("3 tries", str(error))
        self.assertEqual(3, state["tries"])
        self.assertEqual([mock.call(0.5), mock.call(0.5)],
                         self.sleep.call_args_list)

    def test_a_read_that_fails_twice_then_works_gives_every_entry(self):
        self.logs()
        path = self.meta / "data_log.jsonl"
        before = list(runlog.read_entries(path))
        with faulty_read(path.name, times=2) as state:
            after = list(runlog.read_entries(path))
        self.assertEqual(before, after)
        self.assertEqual(2, len(after))
        self.assertEqual(3, state["tries"])
        self.assertEqual(2, self.sleep.call_count)

    def test_a_readable_log_reads_at_once_as_before(self):
        self.logs()
        entries = list(runlog.read_entries(self.meta / "data_log.jsonl"))
        self.assertEqual(["run", "run"], [e["kind"] for e in entries])
        self.assertEqual([], list(runlog.read_entries(self.meta / "no.jsonl")))
        self.sleep.assert_not_called()

    def test_the_other_callers_still_see_the_error(self):
        # Other callers rely on the full history (survey_tools,
        # survey_board, code_change, kb_change), so read_entries does not
        # give an empty history in place of the error.
        self.logs()
        with faulty_read("data_log.jsonl"), \
                self.assertRaisesRegex(OSError, "data_log.jsonl"):
            readiness_rule.last_check_state(self.meta, "data")
        self.assertEqual("OK",
                         readiness_rule.last_check_state(self.meta, "data"))


# ---------------------------------------------------------------------------
# fresh_checks.log_marks
# ---------------------------------------------------------------------------


class TestTheMarks(Case):
    def test_an_unreadable_log_has_an_unknown_mark_and_one_flag_line(self):
        self.logs(data=2, doc=1)
        said: list[str] = []
        with faulty_read("data_log.jsonl"):
            marks = fresh_checks.log_marks(self.meta, say=said.append)
        self.assertIsNone(marks["data"])
        self.assertEqual(1, marks["doc"])
        self.assertEqual(1, len(said), said)
        self.assertTrue(said[0].startswith(
            "data_log.jsonl could not be read ("), said[0])
        self.assertIn("error 22", said[0])
        self.assertIn("Invalid argument", said[0])
        self.assertTrue(said[0].endswith(
            "so the run cannot tell what an agent session changes in it. "
            "The run goes on."), said[0])

    def test_a_read_that_works_on_the_third_try_gives_the_real_count(self):
        self.logs(data=2, doc=1)
        said: list[str] = []
        with faulty_read("data_log.jsonl", times=2):
            marks = fresh_checks.log_marks(self.meta, say=said.append)
        self.assertEqual(2, marks["data"])
        self.assertEqual([], said)

    def test_a_readable_log_gives_the_same_marks_as_before(self):
        self.logs(data=2, doc=1)
        said: list[str] = []
        marks = fresh_checks.log_marks(self.meta, say=said.append)
        self.assertEqual({"data": 2, "doc": 1, "receipt": 0,
                          "conversion": ""}, marks)
        self.assertEqual([], said)
        self.sleep.assert_not_called()

    def test_the_flag_line_shows_on_the_screen_without_a_say(self):
        self.logs()
        out = io.StringIO()
        with faulty_read("doc_log.jsonl"), contextlib.redirect_stdout(out), \
                mock.patch.dict("os.environ", {"GLD_SCREEN": "",
                                               "GLD_PLAIN": "1"}):
            marks = fresh_checks.log_marks(self.meta)
        self.assertIsNone(marks["doc"])
        shown = " ".join(out.getvalue().split())
        self.assertEqual(1, shown.count("doc_log.jsonl could not be read"))
        self.assertIn("The run goes on.", shown)
        # The vertical screen puts the line at the column of the block.
        self.assertTrue(out.getvalue().startswith(
            " " * 12 + "doc_log.jsonl could not be read"), out.getvalue())

    def test_the_long_screen_shows_the_same_flag_line(self):
        self.logs()
        out = io.StringIO()
        with faulty_read("data_log.jsonl"), contextlib.redirect_stdout(out), \
                mock.patch.dict("os.environ", {"GLD_SCREEN": "long",
                                               "GLD_PLAIN": "1"}):
            marks = fresh_checks.log_marks(self.meta)
        self.assertIsNone(marks["data"])
        self.assertEqual(1, len(out.getvalue().splitlines()), out.getvalue())
        self.assertRegex(out.getvalue(),
                         r"\A   data_log\.jsonl could not be read "
                         r"\((Windows )?error 22, Invalid argument\), so "
                         r"the run")


# ---------------------------------------------------------------------------
# the OneDrive sentences: only for an online-only file
# ---------------------------------------------------------------------------


class _Stat:
    """A stat result with invented Windows attributes. ``attributes``
    None: the result has no st_file_attributes, as on macOS and Linux."""

    def __init__(self, real: Any, attributes: int | None) -> None:
        self._real = real
        self._attributes = attributes

    def __getattr__(self, name: str) -> Any:
        if name == "st_file_attributes":
            if self._attributes is None:
                raise AttributeError(name)
            return self._attributes
        return getattr(self._real, name)


@contextlib.contextmanager
def file_attributes(name: str, attributes: int | None = None,
                    error: Exception | None = None) -> Iterator[None]:
    """os.stat of the file ``name`` gives ``attributes`` or raises
    ``error``. Other files stat as usual."""
    real = os.stat

    def stat(path: Any, *args: Any, **kwargs: Any) -> Any:
        if Path(path).name != name:
            return real(path, *args, **kwargs)
        if error is not None:
            raise error
        return _Stat(real(path, *args, **kwargs), attributes)

    with mock.patch.object(os, "stat", stat):
        yield


class TestTheOneDriveNote(Case):
    ONEDRIVE = "OneDrive keeps this file online only"
    # The attributes of the work laptop's file: recall on data access,
    # offline, reparse point, sparse file, archive.
    LAPTOP = 0x400000 | 0x1000 | 0x400 | 0x200 | 0x20

    def note_words(self) -> str:
        return (f"{self.ONEDRIVE}, and Windows could not download it. In "
                f"File Explorer, right-click the folder {self.meta} and "
                "choose Always keep on this device, then run again.")

    def read_error(self, attributes: int | None) -> runlog.LogReadError:
        path = self.meta / "data_log.jsonl"
        with faulty_read(path.name), \
                file_attributes(path.name, attributes), \
                self.assertRaises(runlog.LogReadError) as caught:
            list(runlog.read_entries(path))
        return caught.exception

    def test_an_online_only_file_names_onedrive_and_its_folder(self):
        self.logs()
        for attributes in (self.LAPTOP, 0x400000, 0x1000):
            with self.subTest(attributes=hex(attributes)):
                error = self.read_error(attributes)
                self.assertIn(self.note_words(), str(error))
                self.assertIn(str(self.meta / "data_log.jsonl"), str(error))
                self.assertEqual(self.note_words(), error.note)

    def test_the_flag_line_of_an_online_only_log_names_onedrive(self):
        self.logs()
        said: list[str] = []
        with faulty_read("data_log.jsonl"), \
                file_attributes("data_log.jsonl", self.LAPTOP):
            marks = fresh_checks.log_marks(self.meta, say=said.append)
        self.assertIsNone(marks["data"])
        self.assertEqual(1, len(said), said)
        self.assertIn("The run goes on. " + self.note_words(), said[0])

    def test_a_plain_file_does_not_name_onedrive(self):
        self.logs()
        error = self.read_error(0x20)
        self.assertNotIn("OneDrive", str(error))
        self.assertEqual("", error.note)
        said: list[str] = []
        with faulty_read("data_log.jsonl"), \
                file_attributes("data_log.jsonl", 0x20):
            fresh_checks.log_marks(self.meta, say=said.append)
        self.assertNotIn("OneDrive", said[0])
        self.assertTrue(said[0].endswith("The run goes on."), said[0])

    def test_no_file_attributes_do_not_name_onedrive(self):
        # macOS and Linux: os.stat gives no st_file_attributes.
        self.logs()
        error = self.read_error(None)
        self.assertNotIn("OneDrive", str(error))
        self.assertEqual("", runlog.online_only_note(
            self.meta / "data_log.jsonl"))

    def test_a_stat_that_fails_says_nothing_more_and_never_raises(self):
        self.logs()
        path = self.meta / "data_log.jsonl"
        for error in (OSError(errno.EINVAL, "Invalid argument"),
                      ValueError("embedded null byte")):
            with self.subTest(error=type(error).__name__), \
                    file_attributes(path.name, error=error):
                self.assertEqual("", runlog.online_only_note(path))
        self.assertEqual("", runlog.online_only_note(self.meta / "no.jsonl"))


# ---------------------------------------------------------------------------
# fresh_checks.changes_since with an unknown mark
# ---------------------------------------------------------------------------


class TestTheChangesOfAnUnknownMark(Case):
    UNKNOWN = ("The changes in data_log.jsonl are unknown, because the run "
               "could not read it.")

    def test_an_unknown_mark_says_the_changes_are_unknown(self):
        self.logs()
        marks = {"data": None, "doc": 1, "receipt": 0, "conversion": ""}
        items = fresh_checks.changes_since(self.meta, marks)
        # Not [], which every caller reads as "changed nothing".
        self.assertTrue(items)
        self.assertEqual(self.UNKNOWN, fresh_checks.changes_line(items))

    def test_an_unknown_mark_keeps_the_known_changes_of_the_other_log(self):
        self.logs()
        marks = {"data": None, "doc": 1, "receipt": 0, "conversion": ""}
        runlog.RunLog(self.meta, "doc", SID).record(
            "waived", actor=AGENT, file="Doc/notes.pdf", why="invented")
        items = fresh_checks.changes_since(self.meta, marks)
        line = fresh_checks.changes_line(items, "The chat")
        self.assertEqual("The chat made 1 change(s) (1 waived). "
                         + self.UNKNOWN, line)

    def test_a_log_that_cannot_be_read_after_the_session(self):
        self.logs()
        marks = fresh_checks.log_marks(self.meta)
        runlog.RunLog(self.meta, "data", SID).record(
            "moved", actor=AGENT, file="Data/Stata/hh.dta", to="Data/Archive")
        said: list[str] = []
        with faulty_read("data_log.jsonl"):
            items = fresh_checks.changes_since(self.meta, marks,
                                               say=said.append)
        self.assertEqual(self.UNKNOWN, fresh_checks.changes_line(items))
        self.assertEqual(1, len(said), said)
        self.assertTrue(said[0].startswith("data_log.jsonl could not be "
                                           "read ("))

    def test_known_marks_give_the_same_answer_as_before(self):
        self.logs()
        marks = fresh_checks.log_marks(self.meta)
        self.assertEqual([], fresh_checks.changes_since(self.meta, marks))
        runlog.RunLog(self.meta, "data", SID).record(
            "moved", actor=AGENT, file="Data/Stata/hh.dta", to="Data/Archive")
        items = fresh_checks.changes_since(self.meta, marks)
        self.assertEqual(["moved"], items)
        self.assertEqual("The agent made 1 change(s) (1 moved).",
                         fresh_checks.changes_line(items))


# ---------------------------------------------------------------------------
# the run goes on: the free doc review of harmonization-readiness
# ---------------------------------------------------------------------------


class TestTheRunGoesOn(unittest.TestCase):
    """The owner's run: a clean survey, every document filed, the free
    doc review. The data log cannot be read at the start of the doc
    review step, on each of the three tries."""

    def test_the_free_doc_review_goes_on_to_the_verdict(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = sf.clean_survey(root)
        real = readiness_blocks._doc_review
        faults: list[dict[str, int]] = []

        def doc_review(run: Any, doc_dir: Path, **kwargs: Any) -> int:
            with contextlib.ExitStack() as stack:
                faults.append(stack.enter_context(
                    faulty_read("data_log.jsonl", times=3)))
                return real(run, doc_dir, **kwargs)

        with sf.readiness_run([""], responses={}, root=root,
                              backend="wb_gateway") as (out, _script), \
                mock.patch.object(readiness_blocks, "_doc_review",
                                  side_effect=doc_review):
            sys.argv = ["run_readiness.py", str(survey), "--no-chat",
                        "--sign-in", "desktop"]
            try:
                run_readiness.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        screen = sf.visible(out.getvalue())
        self.assertIn(code, (0, None), screen)
        self.assertEqual(1, len(faults))
        self.assertEqual(3, faults[0]["failed"])
        joined = " ".join(screen.split())
        self.assertIn("doc-review sends nothing to the model, so it asks "
                      "nothing.", joined)
        self.assertEqual(1, joined.count("data_log.jsonl could not be read"))
        self.assertIn("so the run cannot tell what an agent session changes "
                      "in it. The run goes on.", joined)
        self.assertIn("The changes in data_log.jsonl are unknown, because "
                      "the run could not read it. data-check runs again.",
                      joined)
        self.assertIn("READY for harmonization-prep", screen)
        self.assertNotIn("NOT READY", screen)
        self.assertNotIn("Traceback", screen)


if __name__ == "__main__":
    unittest.main()
