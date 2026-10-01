"""Tests for progress.py: the tasks, the tokens, the bar and the live lines.

Fixture surveys sit in temp folders. The request-log records are
invented and value-free, as the removed request_log.py wrote them. The
whole module runs under a refusing socket and a refusing model
adapter, so no test makes a network call or a model call. Every
survey, file name and number in here is invented for the tests.

CHANGED (2026-09-25, harmonization-2): progress.py moved to
Codes/readiness, and the harmonization pipeline was removed. The task
model now counts 1 data preparation, the questionnaire calls and 1
benchmark fetch, so the task counts and the percentages below changed.
The tests of the sections, the source lists, the cards, the Stata
checks, the stale marks, the reason sentences, the front door,
duration_words and elapsed_calls left this file with the code they
tested. The LiveLine tests now drive LiveBlock(1) directly, because
LiveLine was only a wrapper for the removed pipeline. The fixture
survey is built here, because test_harmonize.build_survey was removed.
"""
from __future__ import annotations

import io
import json
import os
import re
import socket
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import progress  # noqa: E402
import question_index  # noqa: E402

_HELD_SOCKET = None
_HELD_ADAPTER = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a progress test opened a network socket")


class _RefusingAdapterModule(types.ModuleType):
    def __getattr__(self, name):
        raise AssertionError(f"a progress test touched model_adapter.{name}")


def setUpModule() -> None:
    global _HELD_SOCKET, _HELD_ADAPTER
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork
    _HELD_ADAPTER = sys.modules.get("model_adapter")
    sys.modules["model_adapter"] = _RefusingAdapterModule("model_adapter")


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET
    if _HELD_ADAPTER is None:
        sys.modules.pop("model_adapter", None)
    else:
        sys.modules["model_adapter"] = _HELD_ADAPTER


class _Terminal(io.StringIO):
    def isatty(self) -> bool:  # noqa: D102
        return True


PDF_NAMES = ("GEO_2024_Q_HH.pdf", "GEO_2024_Q_IND.pdf")


def plant_prep(survey: Path) -> Path:
    """The output of part 1: the dataset classification, the assembly
    plan that says "assembled", and the assembled dataset. The contents
    are invented."""
    prep = survey / "Work" / "harmonization-prep"
    prep.mkdir(parents=True, exist_ok=True)
    (prep / "dataset-classification.json").write_text(
        json.dumps({"status": "classified", "datasets": []}),
        encoding="utf-8")
    (prep / "assembly-plan.json").write_text(
        json.dumps({"survey": survey.name, "status": "assembled"}),
        encoding="utf-8")
    (prep / "assembly").mkdir(exist_ok=True)
    (prep / "assembly" / "assembled.dta").write_bytes(b"")
    return prep


def build_survey(root: Path, stage: str) -> Path:
    """One invented GEO-shaped survey at the named stage.

    The stages nest. "empty" has the raw files and the questionnaire
    PDFs in the master folder. "prepped" adds the output of part 1.
    "encoded" adds one complete index per questionnaire, the doc-review
    filed list and the saved benchmark rates. The helper follows the
    removed test_harmonize.build_survey for these stages.
    """
    survey = root / "GEO_2024_LFS"
    master = survey / "GEO_2024_LFS_V01_M"
    (master / "Data" / "Original").mkdir(parents=True)
    for name in ("GEO_LFS_2024_HH.sav", "GEO_LFS_2024_IND.sav"):
        (master / "Data" / "Original" / name).write_bytes(b"")
    (master / "Doc" / "Questionnaires").mkdir(parents=True)
    for name in PDF_NAMES:
        (master / "Doc" / "Questionnaires" / name).write_bytes(b"%PDF-1.4")
    if stage == "empty":
        return survey
    plant_prep(survey)
    if stage == "prepped":
        return survey
    harm_dir = survey / "Work" / "harmonization"
    index_dir = harm_dir / "question_index"
    index_dir.mkdir(parents=True)
    for name in PDF_NAMES:
        slug = question_index.slugify(name)
        document = master / "Doc" / "Questionnaires" / name
        (index_dir / f"{slug}.json").write_text(json.dumps(
            {"document": str(document), "entries": [],
             "language": "en"}), encoding="utf-8")
    (index_dir / "manifest.json").write_text(json.dumps({}),
                                             encoding="utf-8")
    docreview = survey / "Work" / "harmonization-readiness" / "docreview"
    docreview.mkdir(parents=True)
    (docreview / "review_table.csv").write_text(
        "type,proposed_filename,original_filename\n"
        + "".join(f"questionnaire,{name},{name}\n" for name in PDF_NAMES),
        encoding="utf-8")
    (harm_dir / "benchmarks.json").write_text(json.dumps(
        {"survey": "GEO_2024_LFS", "band": 1.5, "sources": {}}),
        encoding="utf-8")
    return survey


def write_pdf(path: Path, pages: int) -> None:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)


class WithSurvey(unittest.TestCase):
    stage = "empty"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.survey = build_survey(self.root, self.stage)
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        for key in ("GLD_PLAIN", "GLD_THEME", "GLD_GLYPHS",
                    progress.ENV_SKIPPED, progress.ENV_RUN_STARTED,
                    progress.ENV_PILOT):
            os.environ.pop(key, None)

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    @property
    def work(self) -> Path:
        return self.survey / "Work" / "harmonization"

    def tasks(self, **kwargs) -> progress.Tasks:
        return progress.Tasks(self.survey, **kwargs)


# ---------------------------------------------------------------------------
# the tasks
# ---------------------------------------------------------------------------


class TestTheTaskModel(WithSurvey):
    stage = "empty"

    def test_an_empty_survey_counts_every_kind_of_task(self):
        tasks = self.tasks()
        # 1 preparation, 2 questionnaires (the fake PDFs have no page
        # count, so 1 call each) and 1 fetch.
        self.assertEqual(tasks.breakdown(), {
            "data preparation": 1, "questionnaire call": 2,
            "benchmark fetch": 1})
        self.assertEqual(tasks.total(), 4)
        self.assertEqual(tasks.done(), 0)
        self.assertEqual(tasks.percent(), 0)
        self.assertTrue(tasks.work_left())
        self.assertFalse(tasks.filed_by_doc_review)

    def test_a_readable_pdf_counts_one_call_per_four_pages(self):
        master = self.survey / "GEO_2024_LFS_V01_M"
        write_pdf(master / "Doc" / "Questionnaires" / "GEO_2024_Q_HH.pdf", 9)
        tasks = self.tasks()
        held = {q.name: q for q in tasks.questionnaires()}
        self.assertEqual(held["GEO_2024_Q_HH.pdf"].pages, 9)
        self.assertEqual(held["GEO_2024_Q_HH.pdf"].calls, 3)
        self.assertEqual(tasks.breakdown()["questionnaire call"], 4)

    def test_a_copy_in_the_harmonized_folder_counts_once(self):
        master = self.survey / "GEO_2024_LFS_V01_M"
        derived = self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD"
        (derived / "Doc" / "Questionnaires").mkdir(parents=True)
        for name in PDF_NAMES:
            (derived / "Doc" / "Questionnaires" / name).write_bytes(
                (master / "Doc" / "Questionnaires" / name).read_bytes())
        self.assertEqual(self.tasks().breakdown()["questionnaire call"], 2)

    def test_a_skipped_questionnaire_leaves_the_total(self):
        full = self.tasks().total()
        held = self.tasks(skipped=["GEO_2024_Q_HH.pdf"])
        self.assertEqual(held.total(), full - 1)
        self.assertEqual(len(held.questionnaires()), 1)
        self.assertEqual(len(held.questionnaires(with_skipped=True)), 2)

    def test_the_skipped_list_comes_from_the_environment(self):
        os.environ[progress.ENV_SKIPPED] = json.dumps(["GEO_2024_Q_IND.pdf"])
        self.assertEqual(progress.skipped_questionnaires(),
                         ("GEO_2024_Q_IND.pdf",))
        self.assertEqual(self.tasks().total(), 3)
        os.environ[progress.ENV_SKIPPED] = "not json"
        self.assertEqual(progress.skipped_questionnaires(), ())


class TestTheTaskStates(WithSurvey):
    stage = "encoded"

    def test_the_prepared_and_encoded_survey_has_no_work_left(self):
        tasks = self.tasks()
        # The preparation, 2 calls and the fetch (the fixture saves the
        # benchmark rates) are done.
        # CHANGED (2026-09-29, lstatus MVP): the files in Doc/Questionnaires
        # are the list. The doc-review table no longer decides it, so the
        # flag is always False.
        self.assertFalse(tasks.filed_by_doc_review)
        self.assertEqual(tasks.done(), 4)
        self.assertEqual(tasks.total(), 4)
        self.assertEqual(tasks.percent(), 100)
        self.assertFalse(tasks.work_left())

    def test_a_partial_questionnaire_counts_its_read_calls(self):
        index = self.work / "question_index" / "geo-2024-q-hh.json"
        held = json.loads(index.read_text(encoding="utf-8"))
        held.update({"pages": 19, "unread_pages": list(range(9, 20))})
        index.write_text(json.dumps(held), encoding="utf-8")
        tasks = self.tasks()
        q = {q.name: q for q in tasks.questionnaires()}["GEO_2024_Q_HH.pdf"]
        self.assertTrue(q.partial)
        self.assertFalse(q.encoded)
        self.assertEqual((q.calls, q.calls_done), (5, 2))
        self.assertTrue(tasks.work_left())

    def test_the_counts_floor_the_percent(self):
        (self.work / "benchmarks.json").unlink()
        tasks = self.tasks()
        # 3 of 4 is 75%. A partial questionnaire of 3 calls with 2
        # read makes 4 of 6, 66.7%, and the floor is 66.
        self.assertEqual(tasks.percent(), 75)
        index = self.work / "question_index" / "geo-2024-q-hh.json"
        held = json.loads(index.read_text(encoding="utf-8"))
        held.update({"pages": 12, "unread_pages": list(range(9, 13))})
        index.write_text(json.dumps(held), encoding="utf-8")
        tasks = self.tasks()
        self.assertEqual((tasks.done(), tasks.total()), (4, 6))
        self.assertEqual(tasks.percent(), 66)


# ---------------------------------------------------------------------------
# the request log
# ---------------------------------------------------------------------------


def record(at: datetime, **fields) -> dict:
    base = {"at": at.isoformat(timespec="seconds"), "request_no": 1,
            "status": "completed", "input_tokens": 100,
            "output_tokens": 10, "step": "variable", "section": "DEM",
            "variable": "age", "attempt_id": "a1"}
    base.update(fields)
    return base


class TestElapsedTokens(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.work = Path(self._tmp.name) / "Work" / "harmonization"
        self.folder = self.work / "request-log"
        self.folder.mkdir(parents=True)
        self.start = datetime(2026, 9, 25, 10, 0, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, *records: dict) -> None:
        for held in records:
            day = held["at"][:10]
            with (self.folder / f"{day}.jsonl").open("a",
                                                     encoding="utf-8") as f:
                f.write(json.dumps(held) + "\n")

    def test_the_sum_counts_the_records_since_the_start(self):
        self.write(record(self.start - timedelta(seconds=1)),
                   record(self.start),
                   record(self.start + timedelta(hours=20),
                          input_tokens=1000, output_tokens=50))
        since = progress.utc_text(self.start)
        self.assertEqual(progress.elapsed_tokens(self.work, since),
                         110 + 1050)
        self.assertEqual(len(progress.request_records(self.work, since)), 2)

    def test_a_session_end_line_is_not_a_request(self):
        self.write(record(self.start),
                   {"at": self.start.isoformat(timespec="seconds"),
                    "event": "session_end", "status": "failed",
                    "reason": "invented"})
        since = progress.utc_text(self.start)
        self.assertEqual(len(progress.request_records(self.work, since)), 1)

    def test_no_record_answers_none(self):
        since = progress.utc_text(self.start)
        self.assertIsNone(progress.elapsed_tokens(self.work, since))
        self.assertEqual(progress.request_records(self.work, since), [])
        self.write(record(self.start - timedelta(days=2)))
        self.assertIsNone(progress.elapsed_tokens(self.work, since))

    def test_records_with_no_token_number_answer_none(self):
        self.write(record(self.start, input_tokens=None,
                          output_tokens=None))
        since = progress.utc_text(self.start)
        self.assertIsNone(progress.elapsed_tokens(self.work, since))
        self.assertEqual(len(progress.request_records(self.work, since)), 1)

    def test_a_filter_keeps_one_session(self):
        self.write(record(self.start, variable="age"),
                   record(self.start, variable="marital",
                          input_tokens=7, output_tokens=3))
        since = progress.utc_text(self.start)
        self.assertEqual(progress.elapsed_tokens(self.work, since,
                                                 variable="marital"), 10)
        self.assertEqual(progress.elapsed_tokens(
            self.work, since, until_utc=progress.utc_text(
                self.start + timedelta(seconds=1)), variable="age"), 110)

    def test_the_work_folder_also_works(self):
        self.write(record(self.start))
        since = progress.utc_text(self.start)
        self.assertEqual(progress.elapsed_tokens(self.work.parent, since),
                         110)

    def test_a_broken_line_is_left_out(self):
        self.write(record(self.start))
        with (self.folder / "2026-09-25.jsonl").open("a",
                                                     encoding="utf-8") as f:
            f.write("{broken\n")
        since = progress.utc_text(self.start)
        self.assertEqual(progress.elapsed_tokens(self.work, since), 110)


# ---------------------------------------------------------------------------
# the environment of a child
# ---------------------------------------------------------------------------


class TestTheChildEnvironment(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ)
        self._env.start()

    def tearDown(self):
        self._env.stop()

    def test_quiet_reads_gld_pilot(self):
        os.environ.pop(progress.ENV_PILOT, None)
        self.assertFalse(progress.quiet())
        os.environ[progress.ENV_PILOT] = "1"
        self.assertTrue(progress.quiet())
        os.environ[progress.ENV_PILOT] = "0"
        self.assertFalse(progress.quiet())

    def test_the_run_start_comes_from_the_pilot(self):
        os.environ[progress.ENV_RUN_STARTED] = "2026-09-25T10:00:00Z"
        self.assertEqual(progress.run_started_utc(),
                         "2026-09-25T10:00:00+00:00")

    def test_a_child_by_hand_uses_its_own_start(self):
        os.environ.pop(progress.ENV_RUN_STARTED, None)
        first = progress.run_started_utc()
        time.sleep(0.01)
        self.assertEqual(progress.run_started_utc(), first)
        os.environ[progress.ENV_RUN_STARTED] = "not a time"
        self.assertEqual(progress.run_started_utc(), first)


# ---------------------------------------------------------------------------
# the words, the bar and the run line
# ---------------------------------------------------------------------------


class TestTheWords(unittest.TestCase):
    def test_the_plural_helper(self):
        self.assertEqual(progress.count(1, "model call"), "1 model call")
        self.assertEqual(progress.count(1912, "model call"),
                         "1,912 model calls")
        self.assertEqual(progress.count(2, "source search",
                                        "source searches"),
                         "2 source searches")

    def test_the_clocks(self):
        self.assertEqual(progress.run_clock(1450), "0:24:10")
        self.assertEqual(progress.task_clock(182), "3:02")
        self.assertEqual(progress.task_clock(3725), "1:02:05")

    def test_the_page_ranges(self):
        self.assertEqual(progress.page_ranges([1, 2, 3, 8, 10, 11]),
                         "1-3, 8, 10-11")


class TestTheBar(unittest.TestCase):
    def test_the_bar_fills_with_floor(self):
        self.assertEqual(progress.bar(1, 3, 22, plain=True),
                         "[#######" + "." * 15 + "]")
        self.assertEqual(progress.bar(198, 199, 22, plain=False),
                         "[" + "█" * 21 + "░" + "]")
        self.assertEqual(progress.bar(0, 199, plain=False),
                         "[" + "░" * 22 + "]")

    def test_the_bar_clamps_and_survives_a_zero_total(self):
        self.assertEqual(progress.bar(5, 3, 4, plain=True), "[####]")
        self.assertEqual(progress.bar(0, 0, 4, plain=True), "[....]")

    def test_the_plain_decision_follows_the_theme(self):
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "1"}):
            self.assertIn("#", progress.bar(1, 1, 2))


class TestTheRunLine(WithSurvey):
    stage = "prepped"

    def test_the_plain_line_has_the_same_words_and_no_bar(self):
        tasks = self.tasks()
        line = progress.run_line(tasks, tokens=12345, plain=True)
        self.assertEqual(line, "run 25%, 1 of 4 tasks, 12,345 tokens")

    def test_the_styled_line_has_the_cyan_bar(self):
        tasks = self.tasks()
        line = progress.run_line(tasks, where="survey 1 of 2",
                                 started_utc=progress.now_utc(),
                                 plain=False)
        self.assertTrue(line.startswith("\x1b[36m[" + "█" * 5 + "░"))
        self.assertIn("run 25%", line)
        self.assertIn("survey 1 of 2", line)
        self.assertIn("0:00:0", line)

    def test_a_missing_token_count_is_left_out(self):
        line = progress.run_line(self.tasks(), tokens=None, plain=True)
        self.assertNotIn("token", line)


# ---------------------------------------------------------------------------
# the live lines
# ---------------------------------------------------------------------------


class TestOneLiveLine(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        for key in ("GLD_PLAIN", "GLD_THEME"):
            os.environ.pop(key, None)

    def tearDown(self):
        self._env.stop()

    def test_a_terminal_rewrites_the_line_in_place(self):
        stream = _Terminal()
        line = progress.LiveBlock(1, width=80).start(stream)
        self.assertTrue(line.vt)
        line.update(0, "step 1")
        line.update(0, "step 2")
        line.finish("done")
        out = stream.getvalue()
        self.assertEqual(out, "\r\x1b[Jstep 1" + "\r\x1b[J" + "\r\x1b[Jstep 2"
                         + "\r\x1b[J" + "done\n")

    def test_a_pipe_prints_only_the_result(self):
        stream = io.StringIO()
        line = progress.LiveBlock(1).start(stream)
        self.assertFalse(line.vt)
        for number in range(50):
            line.update(0, f"call {number}")
        line.note("one event")
        line.finish("the result")
        self.assertEqual(stream.getvalue(), "one event\nthe result\n")

    def test_gld_plain_on_a_terminal_prints_no_redraw(self):
        os.environ["GLD_PLAIN"] = "1"
        stream = _Terminal()
        line = progress.LiveBlock(1).start(stream)
        line.update(0, "a redraw")
        line.finish("the result")
        self.assertEqual(stream.getvalue(), "the result\n")

    def test_two_lines_move_the_cursor_up_one_line(self):
        stream = _Terminal()
        block = progress.LiveBlock(2, width=80).start(stream)
        block.update(0, "run 4%")
        block.update(1, "task")
        block.finish(None)
        out = stream.getvalue()
        self.assertIn("run 4%\ntask", out)
        self.assertIn("\x1b[1A\r\x1b[J", out)
        self.assertFalse(out.endswith("\n"))

    def test_a_note_prints_above_the_live_line(self):
        stream = _Terminal()
        line = progress.LiveBlock(1, width=80).start(stream)
        line.update(0, "live")
        line.note("a refused answer")
        line.finish("result")
        out = stream.getvalue()
        self.assertIn("\r\x1b[Ja refused answer\n\r\x1b[Jlive", out)
        self.assertTrue(out.endswith("result\n"))

    def test_a_long_line_is_cut_to_the_width(self):
        stream = _Terminal()
        line = progress.LiveBlock(1, width=10).start(stream)
        line.update(0, "\x1b[36m" + "x" * 30 + "\x1b[0m")
        line.finish(None)
        drawn = stream.getvalue().split("\r\x1b[J")[1]
        self.assertEqual(progress.visible_length(drawn), 10)

    def test_the_clock_redraws_until_the_finish(self):
        stream = _Terminal()
        ticks: list[int] = []

        def tick():
            ticks.append(1)
            return [f"tick {len(ticks)}"]

        line = progress.LiveBlock(1, width=80).start(stream, tick=tick,
                                                   interval=0.01)
        time.sleep(0.1)
        line.finish("done")
        count = len(ticks)
        time.sleep(0.05)
        self.assertGreater(count, 1)
        self.assertEqual(len(ticks), count, "the clock stops at the finish")
        self.assertTrue(stream.getvalue().endswith("done\n"))

    def test_the_context_manager_finishes(self):
        stream = _Terminal()
        with progress.LiveBlock(1, width=80).start(stream) as line:
            line.update(0, "inside")
        self.assertTrue(stream.getvalue().endswith("\r\x1b[J"))

    # The checker's finding 6: after a real Ctrl-C the terminal can drop
    # the live lines that it did not show yet. A move up then cleared
    # the permanent line above them. The interrupt path never moves up.
    # CHANGED (2026-09-25, the whole-run checker, second pass): the
    # interrupt path also keeps the live lines (the mock, 15: live line
    # 2 stays, then "^C"). Before, it wrote "\r\x1b[K\n", which erased
    # the task line and left the run line frozen. Now it writes "\n"
    # only: it ends the last line and clears nothing.
    def drawn_block(self) -> tuple[_Terminal, progress.LiveBlock, int]:
        stream = _Terminal()
        stream.write("Now running the source search for geography...\n")
        block = progress.LiveBlock(2, width=80).start(stream)
        block.update(0, "run 4%")
        block.update(1, "reading questionnaire page 5")
        return stream, block, len(stream.getvalue())

    def test_the_interrupt_path_never_moves_the_cursor_up(self):
        stream, block, drawn = self.drawn_block()
        block.finish(None, interrupted=True)
        tail = stream.getvalue()[drawn:]
        self.assertEqual(tail, "\n")
        self.assertNotIn("\x1b[1A", tail)
        # Both live lines stay on the screen.
        self.assertTrue(stream.getvalue()[:drawn].endswith(
            "run 4%\nreading questionnaire page 5"))

    def test_a_handled_ctrl_c_takes_the_interrupt_path(self):
        stream, block, drawn = self.drawn_block()
        try:
            raise KeyboardInterrupt
        except KeyboardInterrupt:
            block.finish(None)
        self.assertEqual(stream.getvalue()[drawn:], "\n")

    def test_the_context_manager_takes_it_on_ctrl_c(self):
        stream = _Terminal()
        with self.assertRaises(KeyboardInterrupt):
            with progress.LiveBlock(2, width=80).start(stream) as block:
                block.update(0, "run 4%")
                block.update(1, "task")
                drawn = len(stream.getvalue())
                raise KeyboardInterrupt
        self.assertEqual(stream.getvalue()[drawn:], "\n")

    def test_the_normal_finish_still_moves_up_and_clears(self):
        stream, block, drawn = self.drawn_block()
        block.finish(None)
        self.assertEqual(stream.getvalue()[drawn:], "\x1b[1A\r\x1b[J")

    def test_a_block_that_drew_nothing_writes_nothing(self):
        stream = _Terminal()
        block = progress.LiveBlock(2, width=80).start(stream)
        block.finish(None, interrupted=True)
        self.assertEqual(stream.getvalue(), "")


# ---------------------------------------------------------------------------
# the whole-run checker, 2026-09-25
# ---------------------------------------------------------------------------


class _AtTheEnd:
    """A stand-in for Tasks at 100%, with a large task count."""

    def percent(self) -> int:
        return 100

    def done(self) -> int:
        return 1234

    def total(self) -> int:
        return 1234


class TestTheLiveRunLineWidth(unittest.TestCase):
    """Live line 1 keeps the full bar at one width (the mock, screen 7,
    and 19.2 item 19). Its budget is the window width minus 1, the
    width at which the live block cuts a line. When the whole line does
    not fit, the token count gives way and the bar stays.

    CHANGED (2026-09-25, the whole-run checker, second pass): before,
    the budget was a fixed 66 characters, and the bar gave way to the
    token count. In the themed run, live line 1 then had no bar in most
    draws, and the bar changed its width from 22 to 12, 11 and 10. The
    tests of the fixed budget are replaced by the tests below.
    """

    def setUp(self):
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        for key in ("GLD_PLAIN", "GLD_THEME", "GLD_GLYPHS"):
            os.environ.pop(key, None)
        # The mock assumes a window of 100 columns.
        os.environ["COLUMNS"] = "100"

    def tearDown(self):
        self._env.stop()

    def started(self, seconds: int) -> str:
        return progress.utc_text(datetime.now(timezone.utc)
                                 - timedelta(seconds=seconds))

    def live(self, tasks, **kwargs) -> str:
        return "  " + progress.run_line(tasks, plain=False, **kwargs)

    def bar_width(self, line: str) -> int:
        plain = progress._ANSI.sub("", line)
        found = re.search(r"\[([█░]+)\]", plain)
        return len(found.group(1)) if found else 0

    def test_the_longest_run_line_fits_a_window_of_100_columns(self):
        # The longest section name, a 3-digit position, a clock over 10
        # hours, and 7 and 8 digits of tokens.
        for where in ("demography 999 of 999", None):
            for tokens in (9_999_999, 99_999_999, 117_450, None):
                with self.subTest(where=where, tokens=tokens):
                    line = self.live(
                        _AtTheEnd(), where=where,
                        started_utc=self.started(10 * 3600 + 59),
                        tokens=tokens)
                    self.assertLessEqual(progress.visible_length(line), 99,
                                         line)
                    self.assertEqual(self.bar_width(line),
                                     progress.BAR_WIDTH, line)
                    if tokens is not None:
                        self.assertIn(f"{tokens:,} tokens", line)

    def test_the_checkers_line_keeps_the_bar_and_the_tokens(self):
        # The checker's themed run: "run 22% · geography 6 of 12 ·
        # 0:05:45 · 106,650 tokens" had no bar.
        tasks = types.SimpleNamespace(percent=lambda: 22, done=lambda: 44,
                                      total=lambda: 199)
        line = self.live(tasks, where="geography 6 of 12",
                         started_utc=self.started(5 * 60 + 45),
                         tokens=106_650)
        self.assertEqual(self.bar_width(line), progress.BAR_WIDTH)
        self.assertIn("106,650 tokens", line)
        self.assertLessEqual(progress.visible_length(line), 99)

    def test_the_bar_keeps_one_width_through_a_run(self):
        widths = set()
        for done in range(0, 200, 7):
            tasks = types.SimpleNamespace(percent=lambda d=done: d * 100 // 199,
                                          done=lambda d=done: d,
                                          total=lambda: 199)
            for where in ("survey 1 of 23", "labor 105 of 105", None):
                for tokens in (None, 4_050, 1_117_450, 99_999_999):
                    line = self.live(tasks, where=where,
                                     started_utc=self.started(3 * 3600),
                                     tokens=tokens)
                    widths.add(self.bar_width(line))
        self.assertEqual(widths, {progress.BAR_WIDTH})

    def test_in_a_narrow_window_the_token_count_gives_way(self):
        os.environ["COLUMNS"] = "80"
        line = self.live(_AtTheEnd(), where="geography 10 of 12",
                         started_utc=self.started(6 * 60 + 45),
                         tokens=1_117_450)
        self.assertEqual(self.bar_width(line), progress.BAR_WIDTH)
        self.assertNotIn("tokens", line)
        self.assertLessEqual(progress.visible_length(line), 79)

    def test_the_live_block_cuts_at_the_same_width(self):
        self.assertEqual(progress.live_columns(), 99)
        os.environ["COLUMNS"] = "80"
        self.assertEqual(progress.live_columns(), 79)
        stream = _Terminal()
        block = progress.LiveBlock(1).start(stream)
        block.update(0, "x" * 200)
        drawn = progress._ANSI.sub("", stream.getvalue()).strip("\r")
        self.assertEqual(len(drawn.rstrip()), 79)

    def test_the_full_bar_stays_while_it_fits(self):
        # The mock's line of section 1: run 4% · 9 of 199 tasks · 0:24:10.
        early = types.SimpleNamespace(percent=lambda: 4, done=lambda: 9,
                                      total=lambda: 199)
        line = "  " + progress.run_line(
            early, started_utc=self.started(24 * 60 + 10), plain=False)
        self.assertIn("[" + "░" * 22 + "]", line)
        self.assertEqual(progress.visible_length(line), 61)

    def test_a_line_that_stays_on_the_screen_keeps_the_full_bar(self):
        line = progress.run_line(_AtTheEnd(), started_utc=self.started(5),
                                 tokens=1_117_450, plain=False, limit=None)
        self.assertIn("[" + "█" * 22 + "]", line)
        self.assertIn("1,117,450 tokens", line)

    def test_the_plain_form_is_unchanged_by_the_limit(self):
        line = progress.run_line(_AtTheEnd(), where="geography 10 of 12",
                                 tokens=1_117_450, plain=True)
        self.assertEqual(line, "run 100%, geography 10 of 12, "
                               "1,117,450 tokens")


class TestPartOneIsDone(WithSurvey):
    """Part 1 is done only when the sections can use it: the
    classification classified the datasets and Stata saved the
    assembled dataset (the mock, 4.3)."""

    stage = "empty"

    def plant(self, *, classification: dict | None, plan: dict | None,
              dataset: bool) -> bool:
        prep = self.survey / "Work" / "harmonization-prep"
        prep.mkdir(parents=True, exist_ok=True)
        for name, held in (("dataset-classification.json", classification),
                           ("assembly-plan.json", plan)):
            path = prep / name
            if held is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(json.dumps(held), encoding="utf-8")
        target = prep / "assembly" / "assembled.dta"
        if dataset:
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(b"")
        else:
            target.unlink(missing_ok=True)
        return self.tasks().prep_done

    def test_only_a_saved_assembled_dataset_finishes_part_1(self):
        classified = {"status": "classified"}
        assembled = {"status": "assembled"}
        self.assertTrue(self.plant(classification=classified,
                                   plan=assembled, dataset=True))
        # An older classification names no status.
        self.assertTrue(self.plant(classification={"datasets": []},
                                   plan=assembled, dataset=True))
        for status in ("planned", "keep_chosen", "keep_not_chosen",
                       "stata_failed", "incomplete", "no_plan"):
            with self.subTest(status=status):
                self.assertFalse(self.plant(classification=classified,
                                            plan={"status": status},
                                            dataset=True))
        self.assertFalse(self.plant(classification=classified,
                                    plan=assembled, dataset=False))
        self.assertFalse(self.plant(classification={"status":
                                                    "model_call_failed"},
                                    plan=assembled, dataset=True))
        self.assertFalse(self.plant(classification=None, plan=assembled,
                                    dataset=True))
        self.assertFalse(self.plant(classification=classified, plan=None,
                                    dataset=True))


class TestTheStopRecord(unittest.TestCase):
    """GLD_STOP_FILE: a step writes its stop reason for its caller.

    CHANGED (2026-09-25, harmonization-2): the reader of the removed
    pilot (progress.read_stop) is gone, so the test reads the JSON file
    itself. The test of that reader left this file.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        os.environ.pop(progress.ENV_STOP_FILE, None)

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_the_lines_travel_with_their_colors(self):
        target = Path(self._tmp.name) / "stop.json"
        os.environ[progress.ENV_STOP_FILE] = str(target)
        self.assertTrue(progress.record_stop([
            "Stata stopped with error r(198) in the block of whours.",
            ("dim", "invalid syntax"), None]))
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")),
                         {"lines": [
                             "Stata stopped with error r(198) in the block "
                             "of whours.", ["dim", "invalid syntax"]]})

    def test_no_file_is_written_by_hand(self):
        self.assertFalse(progress.record_stop(["a reason"]))


class TestTheBlockShow(unittest.TestCase):
    def test_show_sets_both_lines_and_draws_once(self):
        stream = _Terminal()
        with mock.patch.dict(os.environ):
            for key in ("GLD_PLAIN", "GLD_THEME"):
                os.environ.pop(key, None)
            block = progress.LiveBlock(2, width=80).start(stream)
            block.show(["run 4%", "task"])
            block.finish(None)
        self.assertEqual(stream.getvalue(),
                         "\r\x1b[Jrun 4%\ntask\x1b[1A\r\x1b[J")


class TestOfficeOwnerFiles(WithSurvey):
    """B4a item 4: the questionnaire walk skips "~$..." files.

    Word and Excel write an owner file "~$<name>" while a file is open.
    It is not a document, and before B4a it changed the questionnaire
    manifest, so every saved payload stopped loading. The names and the
    bytes are invented.
    """

    stage = "empty"

    @property
    def folder(self) -> Path:
        return (self.survey / "GEO_2024_LFS_V01_M" / "Doc"
                / "Questionnaires")

    def test_an_owner_file_is_not_listed(self):
        (self.folder / "~$GEO_2024_Q_HH.docx").write_bytes(b"lock")
        paths, _ = progress.questionnaire_documents(self.survey)
        self.assertEqual([path.name for path in paths], list(PDF_NAMES))

    def test_a_real_document_with_the_same_suffix_is_listed(self):
        (self.folder / "GEO_2024_Q_HH.docx").write_bytes(b"some text")
        paths, _ = progress.questionnaire_documents(self.survey)
        self.assertIn("GEO_2024_Q_HH.docx", [path.name for path in paths])
        self.assertEqual(len(paths), 3)

    def test_the_folders_are_listed_in_root_order(self):
        self.assertEqual(progress.questionnaire_folders(self.survey),
                         [self.folder])
        derived = (self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Doc"
                   / "Questionnaires")
        derived.mkdir(parents=True)
        self.assertEqual(progress.questionnaire_folders(self.survey),
                         [self.folder, derived])
        self.assertEqual(progress.questionnaire_folders(str(self.survey)),
                         [self.folder, derived])

    def test_a_survey_with_no_questionnaire_folder_lists_none(self):
        empty = Path(self._tmp.name) / "THA_2020_LFS"
        empty.mkdir()
        self.assertEqual(progress.questionnaire_folders(empty), [])


if __name__ == "__main__":
    unittest.main()
