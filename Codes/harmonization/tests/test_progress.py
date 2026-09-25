"""Tests for progress.py: the tasks, the tokens, the bar and the live lines.

Fixture surveys sit in temp folders. The request-log records are
invented and value-free, as request_log.py writes them. The whole
module runs under a refusing socket and a refusing model adapter, so
no test makes a network call or a model call. Every survey, file name
and number in here is invented for the tests.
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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card_fixtures as fx  # noqa: E402
import progress  # noqa: E402
import question_index  # noqa: E402
import revisions  # noqa: E402
from test_harmonize import build_survey  # noqa: E402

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


def build_schema(root: Path, sections: dict[str, list[str]]) -> Path:
    schema = root / "GLD Schema"
    for code, names in sections.items():
        folder = schema / code
        folder.mkdir(parents=True)
        for name in names:
            (folder / f"VAR-{name}.md").write_text(f"# {name}\n",
                                                   encoding="utf-8")
    return schema


def plant(cards_dir: Path, card: dict) -> None:
    attempt = revisions.begin(cards_dir, card["variable"],
                              {"input_revision": "progress-test"})
    revisions.succeed(cards_dir, attempt, card)


def card(variable: str, section: str, *, state: str = "pending",
         stamped: bool = True, agrees: bool = True) -> dict:
    numbers = {"stata_agrees": agrees} if stamped else {}
    return {"variable": variable, "section": section, "numbers": numbers,
            "review": {"state": state, "history": [],
                       "approved_by": None, "approved_at": None}}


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
    sections = {"DEM": ["age", "marital"], "LAB": ["lstatus"]}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.survey = build_survey(self.root, self.stage)
        self.schema = build_schema(self.root, self.sections)
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        for key in ("GLD_PLAIN", "GLD_THEME", "GLD_GLYPHS",
                    progress.ENV_SKIPPED, progress.ENV_RUN_STARTED,
                    progress.ENV_PILOT, progress.ENV_SCHEMA,
                    progress.ENV_STALE):
            os.environ.pop(key, None)

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    @property
    def work(self) -> Path:
        return self.survey / "Work" / "harmonization"

    def tasks(self, **kwargs) -> progress.Tasks:
        return progress.Tasks(self.survey, self.schema, **kwargs)


# ---------------------------------------------------------------------------
# the tasks
# ---------------------------------------------------------------------------


class TestTheTaskModel(WithSurvey):
    stage = "empty"

    def test_an_empty_survey_counts_every_kind_of_task(self):
        tasks = self.tasks()
        # 1 preparation, 2 questionnaires (the fake PDFs have no page
        # count, so 1 call each), 1 fetch, 2 searches, 3 variables,
        # 2 Stata checks.
        self.assertEqual(tasks.breakdown(), {
            "data preparation": 1, "questionnaire call": 2,
            "benchmark fetch": 1, "source search": 2, "variable": 3,
            "Stata check": 2})
        self.assertEqual(tasks.total(), 11)
        self.assertEqual(tasks.done(), 0)
        self.assertEqual(tasks.percent(), 0)
        self.assertEqual(tasks.approved(), (0, 3))
        self.assertTrue(tasks.work_left())

    def test_a_readable_pdf_counts_one_call_per_four_pages(self):
        master = self.survey / "GEO_2024_LFS_V01_M"
        write_pdf(master / "Doc" / "Questionnaires" / "GEO_2024_Q_HH.pdf", 9)
        tasks = self.tasks()
        held = {q.name: q for q in tasks.questionnaires()}
        self.assertEqual(held["GEO_2024_Q_HH.pdf"].pages, 9)
        self.assertEqual(held["GEO_2024_Q_HH.pdf"].calls, 3)
        self.assertEqual(tasks.breakdown()["questionnaire call"], 4)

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
        self.assertEqual(self.tasks().total(), 10)
        os.environ[progress.ENV_SKIPPED] = "not json"
        self.assertEqual(progress.skipped_questionnaires(), ())


class TestTheTaskStates(WithSurvey):
    stage = "encoded"

    def test_the_prepared_and_encoded_survey_is_finished_up_to_the_search(self):
        tasks = self.tasks()
        # preparation, 2 calls and the fetch (the fixture saves the
        # benchmark rates) are done.
        self.assertEqual(tasks.done(), 4)
        self.assertEqual(tasks.total(), 11)
        self.assertEqual(tasks.percent(), 36)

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

    def test_the_source_list_names_the_variables(self):
        (self.work / "candidates-dem.json").write_text(json.dumps(
            {"entries": {"age": {}, "marital": {}, "relationharm": {}}}),
            encoding="utf-8")
        tasks = self.tasks()
        dem = tasks.section("DEM")
        self.assertTrue(dem.has_sources)
        self.assertEqual(dem.targets, ["age", "marital", "relationharm"])
        self.assertEqual(tasks.approved(), (0, 4))

    def test_a_card_finishes_its_variable_and_a_failure_does_not(self):
        cards_dir = self.work / "cards"
        plant(cards_dir, card("age", "demography", stamped=False))
        attempt = revisions.begin(cards_dir, "marital", {})
        revisions.fail(cards_dir, attempt, {"variable": "marital",
                                            "reason": "invented"})
        dem = self.tasks().section("DEM")
        self.assertEqual(dem.coded, ["age"])
        self.assertEqual(dem.uncoded, ["marital"])
        self.assertFalse(dem.stata_done, "a card has no Stata result")

    def test_the_stata_check_needs_a_card_and_every_stamp(self):
        cards_dir = self.work / "cards"
        self.assertFalse(self.tasks().section("DEM").stata_done)
        plant(cards_dir, card("age", "demography"))
        self.assertTrue(self.tasks().section("DEM").stata_done)
        plant(cards_dir, card("marital", "demography", stamped=False))
        self.assertFalse(self.tasks().section("DEM").stata_done)

    def test_a_null_stamp_is_no_stata_result(self):
        # The engine writes "stata_agrees": None into each new card
        # (engine.py). The checker's finding 1: the old rule read the
        # key as a Stata result and counted the card as "Stata
        # differs", and the Stata task as done.
        cards_dir = self.work / "cards"
        held = card("age", "demography")
        held["numbers"] = {"engine": {}, "stata_agrees": None,
                           "prior_year": None, "benchmark": None}
        plant(cards_dir, held)
        plant(cards_dir, card("marital", "demography"))
        dem = self.tasks().section("DEM")
        self.assertEqual(dem.unstamped, ["age"])
        self.assertEqual(dem.differs, [])
        self.assertEqual(dem.agrees, ["marital"])
        self.assertFalse(dem.stata_done)
        stata = [done for kind, name, done in self.tasks().items()
                 if kind == "Stata check" and name == "DEM"]
        self.assertEqual(stata, [False])

    def test_true_agrees_and_false_differs(self):
        cards_dir = self.work / "cards"
        plant(cards_dir, card("age", "demography", agrees=True))
        plant(cards_dir, card("marital", "demography", agrees=False))
        dem = self.tasks().section("DEM")
        self.assertEqual(dem.agrees, ["age"])
        self.assertEqual(dem.differs, ["marital"])
        self.assertEqual(dem.unstamped, [])
        self.assertTrue(dem.stata_done)

    def test_the_counts_follow_the_cards_and_floor_the_percent(self):
        cards_dir = self.work / "cards"
        write = self.work / "candidates-dem.json"
        write.write_text(json.dumps({"entries": {"age": {}, "marital": {}}}),
                         encoding="utf-8")
        plant(cards_dir, card("age", "demography", state="approved"))
        plant(cards_dir, card("marital", "demography", state="skipped",
                              agrees=False))
        tasks = self.tasks()
        dem = tasks.section("DEM")
        self.assertEqual(dem.approved, ["age"])
        self.assertEqual(dem.skipped, ["marital"])
        self.assertEqual(dem.differs, ["marital"])
        self.assertEqual(tasks.approved(), (1, 3))
        # 4 before, plus the DEM search, 2 variables and its Stata
        # check: 8 of 11 is 72.7%, and the floor is 72.
        self.assertEqual(tasks.done(), 8)
        self.assertEqual(tasks.percent(), 72)

    def test_a_complete_survey_has_no_work_left(self):
        cards_dir = self.work / "cards"
        for code, names, section in (("dem", ["age", "marital"],
                                      "demography"),
                                     ("lab", ["lstatus"], "labor")):
            (self.work / f"candidates-{code}.json").write_text(json.dumps(
                {"entries": {n: {} for n in names}}), encoding="utf-8")
            for name in names:
                plant(cards_dir, card(name, section, state="approved"))
        tasks = self.tasks()
        self.assertEqual(tasks.done(), tasks.total())
        self.assertEqual(tasks.percent(), 100)
        self.assertFalse(tasks.work_left())

    def test_the_schema_folder_comes_from_the_environment(self):
        os.environ[progress.ENV_SCHEMA] = str(self.schema)
        self.assertEqual(progress.schema_folder(), self.schema)
        held = progress.Tasks(self.survey)
        self.assertEqual([s.code for s in held.sections()], ["DEM", "LAB"])


class TestSourceSummary(WithSurvey):
    stage = "encoded"

    def test_the_counts_of_a_source_list(self):
        path = self.work / "candidates-dem.json"
        path.write_text(json.dumps({"entries": {
            "age": {"not_found": False, "sure": True},
            "marital": {"not_found": True, "sure": False},
            "relationharm": {"not_found": False, "sure": False}}}),
            encoding="utf-8")
        self.assertEqual(progress.source_summary(path),
                         {"total": 3, "in_data": 2, "not_in_data": 1,
                          "unsure": 2})

    def test_an_unreadable_source_list_has_no_summary(self):
        path = self.work / "candidates-dem.json"
        path.write_text("{broken", encoding="utf-8")
        self.assertIsNone(progress.source_summary(path))
        self.assertIsNone(progress.source_summary(self.work / "none.json"))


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
        self.assertEqual(progress.elapsed_calls(self.work, since), 2)

    def test_a_session_end_line_is_not_a_request(self):
        self.write(record(self.start),
                   {"at": self.start.isoformat(timespec="seconds"),
                    "event": "session_end", "status": "failed",
                    "reason": "invented"})
        since = progress.utc_text(self.start)
        self.assertEqual(progress.elapsed_calls(self.work, since), 1)

    def test_no_record_answers_none(self):
        since = progress.utc_text(self.start)
        self.assertIsNone(progress.elapsed_tokens(self.work, since))
        self.assertIsNone(progress.elapsed_calls(self.work, since))
        self.write(record(self.start - timedelta(days=2)))
        self.assertIsNone(progress.elapsed_tokens(self.work, since))

    def test_records_with_no_token_number_answer_none(self):
        self.write(record(self.start, input_tokens=None,
                          output_tokens=None))
        since = progress.utc_text(self.start)
        self.assertIsNone(progress.elapsed_tokens(self.work, since))
        self.assertEqual(progress.elapsed_calls(self.work, since), 1)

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
        self.assertEqual(progress.duration_words(41), "41 s")
        self.assertEqual(progress.duration_words(2050), "34 min 10 s")
        self.assertEqual(progress.duration_words(13260), "3 h 41 min")

    def test_the_page_ranges(self):
        self.assertEqual(progress.page_ranges([1, 2, 3, 8, 10, 11]),
                         "1-3, 8, 10-11")

    def test_the_reason_sentences(self):
        self.assertEqual(progress.reason_sentence(
            "the section agent stopped calling tools"),
            "The model stopped working on the task. It made no tool call "
            "in two turns.")
        self.assertEqual(progress.reason_sentence(
            "the model call failed: APIStatusError (status 503)"),
            "The connection to the model failed. The World Bank gateway "
            "answered 503.")
        self.assertEqual(progress.reason_sentence(
            "the agent repeated the same call three times: run_stata"),
            "The model repeated the same step three times.")
        self.assertIsNone(progress.reason_sentence("an unknown reason"))
        self.assertIsNone(progress.reason_sentence(None))

    def test_the_front_door_and_the_by_hand_form(self):
        self.assertEqual(progress.front_door("GEO_2024_LFS"),
                         'harmonization "GEO_2024_LFS"')
        self.assertEqual(progress.front_door("GEO_2024_LFS", "--status"),
                         'harmonization "GEO_2024_LFS" --status')
        command = ("/usr/bin/python3 Codes/harmonization/fidelity.py "
                   "'/tmp/a survey' --section labor --yes")
        with mock.patch.object(progress, "_on_windows", lambda: False):
            shown = progress.by_hand(command)
        self.assertIn(str(progress.ROOT / "Codes/harmonization/fidelity.py"),
                      shown)
        self.assertIn("'/tmp/a survey'", shown)
        with mock.patch.object(progress, "_on_windows", lambda: True):
            shown = progress.by_hand(
                r"'C:\WBG\python.exe' 'C:\gld\x.py' 'C:\S V' --section LAB")
        self.assertEqual(shown, r"& 'C:\WBG\python.exe' 'C:\gld\x.py' "
                                r"'C:\S V' --section LAB")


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
    stage = "encoded"

    def test_the_plain_line_has_the_same_words_and_no_bar(self):
        tasks = self.tasks()
        line = progress.run_line(tasks, tokens=12345, plain=True)
        self.assertEqual(line, "run 36%, 4 of 11 tasks, 12,345 tokens")

    def test_the_styled_line_has_the_cyan_bar(self):
        tasks = self.tasks()
        line = progress.run_line(tasks, where="demography 1 of 2",
                                 started_utc=progress.now_utc(),
                                 plain=False)
        self.assertTrue(line.startswith("\x1b[36m[" + "█" * 7))
        self.assertIn("run 36%", line)
        self.assertIn("demography 1 of 2", line)
        self.assertIn("0:00:0", line)

    def test_a_missing_token_count_is_left_out(self):
        line = progress.run_line(self.tasks(), tokens=None, plain=True)
        self.assertNotIn("token", line)


# ---------------------------------------------------------------------------
# the live lines
# ---------------------------------------------------------------------------


class TestTheStaleMarks(WithSurvey):
    """The stale marks of the pilot (the mock, screen 3): a saved
    result whose inputs changed is open work again, and a new search or
    a new coding closes it."""

    stage = "encoded"

    def source_list(self) -> Path:
        path = self.work / "candidates-dem.json"
        path.write_text(json.dumps({"entries": {"age": {}, "marital": {}}}),
                        encoding="utf-8")
        return path

    def test_a_stale_source_list_counts_as_no_source_list(self):
        path = self.source_list()
        marks = {"sources": {"DEM": progress.file_mark(path)}, "cards": {}}
        dem = self.tasks(stale=marks).section("DEM")
        self.assertFalse(dem.has_sources)
        self.assertTrue(dem.stale_source)
        self.assertEqual(dem.targets, ["age", "marital"])
        # A new search writes a new file, and the mark stops matching.
        path.write_text(json.dumps({"entries": {"age": {}, "marital": {},
                                                "relationharm": {}}}),
                        encoding="utf-8")
        dem = self.tasks(stale=marks).section("DEM")
        self.assertTrue(dem.has_sources)
        self.assertFalse(dem.stale_source)

    def test_a_stale_card_counts_as_no_card(self):
        self.source_list()
        cards_dir = self.work / "cards"
        held = card("age", "demography", state="approved")
        plant(cards_dir, held)
        plant(cards_dir, card("marital", "demography"))
        marks = {"sources": {}, "cards": {"age": progress.card_mark(held)}}
        tasks = self.tasks(stale=marks)
        dem = tasks.section("DEM")
        self.assertEqual(dem.redo, ["age"])
        self.assertEqual(dem.coded, ["marital"])
        self.assertEqual(dem.uncoded, ["age"])
        self.assertEqual(dem.approved, [])
        self.assertEqual(tasks.approved(), (0, 3))
        # A review stamp or a Stata result keeps the mark.
        stamped = dict(held, review={"state": "approved", "history": [],
                                     "approved_by": "x", "approved_at": "y"})
        self.assertEqual(progress.card_mark(stamped), marks["cards"]["age"])
        # A new coding changes the card, and the mark stops matching.
        plant(cards_dir, dict(card("age", "demography"),
                              logic={"stata_block": "gen age = 1"}))
        dem = self.tasks(stale=marks).section("DEM")
        self.assertEqual(dem.redo, [])
        self.assertEqual(dem.coded, ["age", "marital"])

    def test_the_marks_come_from_the_environment(self):
        path = self.source_list()
        os.environ[progress.ENV_STALE] = json.dumps(
            {"sources": {"DEM": progress.file_mark(path)}, "cards": {}})
        self.assertFalse(self.tasks().section("DEM").has_sources)
        os.environ[progress.ENV_STALE] = "not json"
        self.assertEqual(progress.stale_marks(),
                         {"sources": {}, "cards": {}})
        self.assertTrue(self.tasks().section("DEM").has_sources)


class TestLiveLine(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        for key in ("GLD_PLAIN", "GLD_THEME"):
            os.environ.pop(key, None)

    def tearDown(self):
        self._env.stop()

    def test_a_terminal_rewrites_the_line_in_place(self):
        stream = _Terminal()
        line = progress.LiveLine(width=80).start(stream)
        self.assertTrue(line.vt)
        line.update("step 1")
        line.update("step 2")
        line.finish("done")
        out = stream.getvalue()
        self.assertEqual(out, "\r\x1b[Jstep 1" + "\r\x1b[J" + "\r\x1b[Jstep 2"
                         + "\r\x1b[J" + "done\n")

    def test_a_pipe_prints_only_the_result(self):
        stream = io.StringIO()
        line = progress.LiveLine().start(stream)
        self.assertFalse(line.vt)
        for number in range(50):
            line.update(f"call {number}")
        line.note("one event")
        line.finish("the result")
        self.assertEqual(stream.getvalue(), "one event\nthe result\n")

    def test_gld_plain_on_a_terminal_prints_no_redraw(self):
        os.environ["GLD_PLAIN"] = "1"
        stream = _Terminal()
        line = progress.LiveLine().start(stream)
        line.update("a redraw")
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
        line = progress.LiveLine(width=80).start(stream)
        line.update("live")
        line.note("a refused answer")
        line.finish("result")
        out = stream.getvalue()
        self.assertIn("\r\x1b[Ja refused answer\n\r\x1b[Jlive", out)
        self.assertTrue(out.endswith("result\n"))

    def test_a_long_line_is_cut_to_the_width(self):
        stream = _Terminal()
        line = progress.LiveLine(width=10).start(stream)
        line.update("\x1b[36m" + "x" * 30 + "\x1b[0m")
        line.finish(None)
        drawn = stream.getvalue().split("\r\x1b[J")[1]
        self.assertEqual(progress.visible_length(drawn), 10)

    def test_the_clock_redraws_until_the_finish(self):
        stream = _Terminal()
        ticks: list[int] = []

        def tick():
            ticks.append(1)
            return f"tick {len(ticks)}"

        line = progress.LiveLine(width=80).start(stream, tick=tick,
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
        with progress.LiveLine(width=80).start(stream) as line:
            line.update("inside")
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
    """GLD_STOP_FILE: a child writes its stop reason, and the pilot
    reads it."""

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
        self.assertEqual(progress.read_stop(target), [
            "Stata stopped with error r(198) in the block of whours.",
            ("dim", "invalid syntax")])

    def test_no_file_is_written_by_hand(self):
        self.assertFalse(progress.record_stop(["a reason"]))

    def test_an_empty_or_broken_file_reads_as_no_reason(self):
        target = Path(self._tmp.name) / "stop.json"
        self.assertIsNone(progress.read_stop(target))
        target.write_text("", encoding="utf-8")
        self.assertIsNone(progress.read_stop(target))
        target.write_text(json.dumps({"lines": [["red", "x"], 3]}),
                          encoding="utf-8")
        self.assertIsNone(progress.read_stop(target))
        self.assertIsNone(progress.read_stop(None))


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


if __name__ == "__main__":
    unittest.main()
