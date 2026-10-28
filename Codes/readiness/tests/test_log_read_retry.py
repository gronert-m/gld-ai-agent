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
gives an unknown mark, one flag line, and a run that goes on. A log that
stays unreadable up to the verdict gives NOT READY with a reason that
names the file, and a clean log still gives READY. A read that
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
# readiness_rule.decide_readiness with a log that the run cannot read
# ---------------------------------------------------------------------------


class TestTheVerdictOfAnUnreadableLog(Case):
    """Added 2026-10-17: the verdict reads both run logs. A log that stays
    unreadable gives NOT READY with a reason that names the file. Before,
    the LogReadError stopped the run before its verdict. CHANGED
    (2026-10-27, check audit): the reason is a flag now. Only an unreadable
    data log with no .dta in Data/Stata gives NOT READY."""

    def decide(self) -> readiness_rule.Readiness:
        return readiness_rule.decide_readiness(self.meta, self.meta.parent)

    def test_clean_logs_give_ready_as_before(self):
        self.logs()
        result = self.decide()
        self.assertEqual(readiness_rule.READY, result.verdict, result.reasons)
        self.assertEqual(("OK", "PROCEED"),
                         (result.data_state, result.doc_state))
        self.assertNotIn(readiness_rule.STEP_READ_LOG, result.next_steps)
        self.assertEqual([], result.unreadable)
        self.sleep.assert_not_called()

    def test_a_read_that_works_on_the_third_try_gives_the_real_verdict(self):
        self.logs()
        with faulty_read("data_log.jsonl", times=2):
            result = self.decide()
        self.assertEqual(readiness_rule.READY, result.verdict, result.reasons)
        self.assertEqual("OK", result.data_state)

    # CHANGED (2026-10-27, check audit): an unreadable data log gave
    # not_ready on every survey. It is a flag now, and the rule looks for a
    # .dta in Data/Stata by its name. This survey has no Data folder, so no
    # .dta stops it, as before, and the step of a .dta joins the steps. The
    # next test shows the flag. The owner: "checks flag, never block".
    def test_an_unreadable_data_log_gives_not_ready_and_names_the_file(self):
        self.logs()
        path = self.meta / "data_log.jsonl"
        with faulty_read(path.name):
            result = self.decide()
        self.assertEqual(readiness_rule.NOT_READY, result.verdict)
        self.assertIsNone(result.data_state)
        self.assertEqual("PROCEED", result.doc_state)
        self.assertEqual(
            [f"data-check's last recorded run is unknown. The run could "
             f"not read {path} after 3 tries: Invalid argument."],
            result.reasons)
        self.assertEqual(result.reasons, result.unreadable)
        self.assertEqual(["data"], result.unclean)
        self.assertIn(str(path), result.details["data"])
        self.assertEqual([readiness_rule.STEP_READ_LOG,
                          readiness_rule.STEP_NO_DTA], result.next_steps)
        self.assertEqual([result.reasons[0] + " Data/Stata holds no .dta."],
                         result.stops)
        self.assertNotIn("OneDrive", " ".join(result.reasons))

    # Added 2026-10-27 (check audit): with a .dta in Data/Stata, an
    # unreadable data log is a flag that names the file, and the verdict
    # is ready.
    def test_an_unreadable_data_log_with_a_dta_is_a_flag(self):
        self.logs()
        stata = self.meta.parent / "Data" / "Stata"
        stata.mkdir(parents=True)
        (stata / "hh.dta").write_bytes(b"invented")
        path = self.meta / "data_log.jsonl"
        with faulty_read(path.name):
            result = self.decide()
        self.assertEqual(readiness_rule.READY, result.verdict)
        self.assertEqual([], result.stops)
        self.assertEqual(result.reasons, result.flags)
        self.assertIn(str(path), result.flags[0])
        self.assertIn(readiness_rule.STEP_READ_LOG, result.next_steps)

    # CHANGED (2026-10-27, check audit): an unreadable doc log gave
    # not_ready. It is a flag now, and the doc check should run again.
    def test_an_unreadable_doc_log_gives_not_ready_and_names_the_file(self):
        self.logs()
        path = self.meta / "doc_log.jsonl"
        with faulty_read(path.name):
            result = self.decide()
        self.assertEqual(readiness_rule.READY, result.verdict)
        self.assertTrue(result.rerun_doc)
        self.assertEqual("OK", result.data_state)
        self.assertIsNone(result.doc_state)
        self.assertEqual(1, len(result.reasons), result.reasons)
        self.assertTrue(result.reasons[0].startswith(
            "doc-review's last recorded run is unknown. The run could not "
            f"read {path} after 3 tries"), result.reasons[0])
        self.assertEqual(result.reasons, result.flags)
        self.assertIn(readiness_rule.STEP_READ_LOG, result.next_steps)

    def test_an_online_only_log_names_onedrive_in_the_reason(self):
        self.logs()
        path = self.meta / "data_log.jsonl"
        note = runlog.online_only_note  # the words, from one place
        with faulty_read(path.name), \
                file_attributes(path.name, TestTheOneDriveNote.LAPTOP):
            words = note(path)
            result = self.decide()
        self.assertIn("OneDrive keeps this file online only", words)
        self.assertIn(f"right-click the folder {self.meta} ", words)
        self.assertEqual(readiness_rule.NOT_READY, result.verdict)
        self.assertTrue(result.reasons[0].endswith(words), result.reasons[0])
        self.assertTrue(result.details["data"].endswith(words))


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

    def lasting_fault_run(self, answers: list[str]
                          ) -> tuple[Any, str, dict[str, int]]:
        """The owner's case (added 2026-10-17): the online-only data log
        stays unreadable from the doc review step to the end of the run,
        with the attributes of the work laptop's file. (exit code, the
        screen, the fault)."""
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = sf.clean_survey(root)
        real = readiness_blocks._doc_review
        stays = contextlib.ExitStack()
        self.addCleanup(stays.close)
        faults: list[dict[str, int]] = []

        def doc_review(run: Any, doc_dir: Path, **kwargs: Any) -> int:
            if not faults:
                faults.append(stays.enter_context(
                    faulty_read("data_log.jsonl")))
                stays.enter_context(file_attributes(
                    "data_log.jsonl", TestTheOneDriveNote.LAPTOP))
            return real(run, doc_dir, **kwargs)

        with sf.readiness_run(answers, responses={}, root=root,
                              backend="wb_gateway") as (out, _script), \
                mock.patch.object(readiness_blocks, "_doc_review",
                                  side_effect=doc_review), \
                mock.patch.object(runlog, "sleep"):
            sys.argv = ["run_readiness.py", str(survey), "--no-chat",
                        "--sign-in", "desktop"]
            try:
                run_readiness.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
            stays.close()
        screen = sf.visible(out.getvalue())
        self.assertIn(code, (0, None), screen)
        self.assertNotIn("Traceback", screen)
        self.assertNotIn("LogReadError", screen)
        self.assertEqual(1, len(faults))
        # Every read of the data log failed, at the doc review step and at
        # the verdict: 3 tries each.
        self.assertEqual(faults[0]["tries"], faults[0]["failed"])
        self.assertGreaterEqual(faults[0]["failed"], 6)
        joined = " ".join(screen.split())
        self.assertEqual(1, joined.count("data_log.jsonl could not be read"))
        self.assertIn("The run goes on. OneDrive keeps this file online "
                      "only", joined)
        self.assertIn("The changes in data_log.jsonl are unknown, because "
                      "the run could not read it. data-check runs again.",
                      joined)
        # CHANGED (2026-10-27, check audit): the verdict was NOT READY. The
        # unreadable data log is a flag now, the survey has its .dta, and
        # the verdict is READY with the flag as an item. The owner: "checks
        # flag, never block".
        self.assertIn("READY for harmonization-prep", screen)
        self.assertNotIn("NOT READY for harmonization-prep", screen)
        return code, joined, faults[0]

    # CHANGED (2026-10-27, check audit): the test was
    # test_a_lasting_fault_gives_not_ready_with_the_file_and_onedrive. The
    # flag of the verdict names the file and OneDrive, as the reason did.
    def test_a_lasting_fault_gives_a_flag_with_the_file_and_onedrive(self):
        # The Doc copy is accepted, so the rule's flags are the items.
        _code, joined, _fault = self.lasting_fault_run(["yes"])
        verdict = joined[joined.index("READY for harmonization-prep"):]
        self.assertIn("Data-check's last recorded run is unknown. The run "
                      "could not read ", verdict)
        self.assertIn("data_log.jsonl after 3 tries: Invalid argument. "
                      "OneDrive keeps this file online only, and Windows "
                      "could not download it.", verdict)
        self.assertIn("choose Always keep on this device, then run again.",
                      verdict)

    # CHANGED (2026-10-27, check audit): the test was
    # test_a_lasting_fault_with_another_open_item_still_ends_not_ready. The
    # verdict is READY now, with the open item and the flag.
    def test_a_lasting_fault_with_another_open_item_lists_both(self):
        # The Doc copy is declined, so the verdict lists that open item.
        # The flag line of the doc review step named the file (above).
        _code, joined, _fault = self.lasting_fault_run([""])
        verdict = joined[joined.index("READY for harmonization-prep"):]
        self.assertIn("Copy the settled Doc into the _A_GLD folder.", verdict)
        self.assertIn("Data-check's last recorded run is unknown.", verdict)

if __name__ == "__main__":
    unittest.main()
