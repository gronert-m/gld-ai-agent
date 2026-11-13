"""The fresh run: set the saved run aside and start from scratch.

Added (2026-10-02, the fresh run). Owner, 2026-10-02: "is there an option to
start harminization from scratch? like repeat the full process maybe add
somethign like harmoniztaion {file} --override", and his go-ahead: "yes
--fresh would be good.. put that in the pipeline". The brief asks for tests
in both directions:

1. --fresh moves exactly the saved run and keeps the request log and
   benchmarks.json. A no moves nothing. CHANGED (2026-10-03, compare): the
   whole run also moves benchmarks.json, so the fresh run asks the fetch
   question; --section keeps it. Owner, 2026-10-03: "when i did the --fresh,
   the question of fetching the bencharm rates and population was not
   asked".
2. --section moves only that agent and names the approved cards of other
   agents that use its results. After its new approvals with other results,
   the dependency rule (decision D4) counts them as stale.
3. The answer "start fresh" at the resume prompt.
4. A run after --fresh starts as a first run, with no replay.
5. --plan-only moves nothing.
6. Moving the archive back restores the resume.

The fixtures are the whole-run fixture of run_fixtures (through
test_payload_rebuild) and the job fixture of test_approved_columns. Every
name, value and label is invented. No model call and no network call
happen: a scripted runner answers every session.
"""
from __future__ import annotations

import contextlib
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_values  # noqa: E402
import benchmark_tools  # noqa: E402
import card_conversation  # noqa: E402
import file_retry  # noqa: E402
import fresh_run  # noqa: E402
import harmonize  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_approved_columns as job  # noqa: E402
import test_payload_rebuild as rebuild  # noqa: E402

SURVEY = "TST_2024_LFS"
STAMP = "20261002-093015"


def now() -> datetime:
    """The invented clock of the archive name."""
    return datetime(2026, 10, 2, 9, 30, 15)


def tree(root: Path) -> dict[str, str]:
    """Every file below ``root``: its POSIX path and its SHA-256."""
    return {path.relative_to(root).as_posix():
            hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file()}


def trap(*_args, **_kwargs):
    raise AssertionError("a question was asked")


def first_answers() -> list[str]:
    """The card answers of the paused first run, up to subnatid1."""
    return rf.card_answers()[:rf.card_names().index("subnatid1")]


class FreshCase(rebuild.PausedRunCase):
    """The paused whole run of test_payload_rebuild: SUR and DEM are decided,
    GEO has its find and its fill, and the later agents never ran."""

    def screen(self, *answers):
        ask, lines, held = self.answers(*answers)
        return plan_page.Screen(say=lines.append, ask=ask), lines, held

    def confirm(self, *answers, section=None):
        screen, lines, held = self.screen(*answers)
        outcome = fresh_run.confirm(self.survey, screen, section=section, now=now)
        return outcome, lines, held

    def plant_kept_files(self) -> None:
        """benchmarks.json and a file of another tool. CHANGED (2026-10-03,
        compare): the file of another tool stays, and a fresh run of the
        whole run moves benchmarks.json."""
        (self.work / "benchmarks.json").write_text(
            json.dumps({"invented": True}), encoding="utf-8")
        other = self.work / "question_index"
        other.mkdir()
        (other / "manifest.json").write_text("{}", encoding="utf-8")

    def plain_run(self, *answers, script):
        """The whole run on a plain stream, so the live lines show."""
        stream = fx.Capture(tty=False)
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, stream=stream,
                plain=True, ask=fx.answering(stream, *answers),
                clock=lambda: fx.CLOCK,
                after_confirmation=harmonize.continue_with_run, whole_run=True)
        return code, stream.getvalue()


class TheListTests(FreshCase):
    """What the question shows before anything moves."""

    def test_the_list_names_the_saved_work_of_each_agent(self) -> None:
        self.first_run()
        outcome, lines, held = self.confirm("no")
        self.assertEqual(("kept", []), (outcome.status, held))
        stripped = [line.strip() for line in lines]
        self.assertIn("-- set aside for a fresh run", "\n".join(lines))
        self.assertIn(fresh_run.LEAD, stripped)
        self.assertIn("SUR   5 approved cards, 9 unresolved, 1 saved find", stripped)
        # CHANGED (2026-10-04, build D2a): DEM has 5 unresolved cards, with
        # hsize (it waits for hhid here). It had 4. Owner, 2026-10-04: "1 2 6
        # 7".
        self.assertIn("DEM   1 approved card, 5 unresolved, 1 saved find, 1 saved fill",
                      stripped)
        self.assertIn("GEO   0 approved cards, 1 saved find, 1 saved fill", stripped)
        # CHANGED (2026-10-26, cards at the end): the first run made the finds
        # and the fills of all 9 agents before its first card, so the list
        # names the saved work of the six later agents too (LS has its saved
        # extract and its saved find). The assertion was the line "No saved
        # work for EDU, LS, JOB, IND, OCC and WAGE." Owner, 2026-10-26: "all
        # the variable cards would just happen in the end".
        self.assertIn("LS    0 approved cards, 2 saved finds, 1 saved fill", stripped)
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        for code in ("EDU", "JOB", "IND", "OCC", "WAGE", "SEC"):
            self.assertIn(f"{code:<5} 0 approved cards, 1 saved find", stripped)
        self.assertNotIn("No saved work", "\n".join(lines))
        self.assertIn(fresh_run.FIRST_RUN.format(
            count=f"{session_limits.max_requests():,}"), "\n".join(lines))
        self.assertIn(fresh_run.PROMPT + "no", lines)
        self.assertIn(fresh_run.KEPT, "\n".join(lines))

    def test_a_card_set_to_missing_counts_with_the_decided_cards(self) -> None:
        """Added (2026-10-28, set to missing). A card that the person set to
        missing ([m]) is decided, so the row of its agent counts it."""
        self.first_run()
        # (W) The other direction first: no card set to missing, no words.
        self.assertNotIn("set to missing", fresh_run.agent_work(self.work, "DEM").row())
        unresolved = [name for name in fresh_run.agent_variables("DEM")
                      if fresh_run._outcome(self.work, name) == "unresolved"]
        self.assertTrue(unresolved)
        attempt = fresh_run.current_attempt(self.work, unresolved[0])
        review.save_missing(attempt)
        self.assertEqual("missing", fresh_run._outcome(self.work, unresolved[0]))
        work = fresh_run.agent_work(self.work, "DEM")
        # (C) The card counts once, as a card set to missing, and no longer
        # as unresolved.
        self.assertEqual((1, 1, len(unresolved) - 1),
                         (work.approved, work.missing, work.unresolved))
        outcome, lines, held = self.confirm("no")
        self.assertEqual(("kept", []), (outcome.status, held))
        self.assertIn(f"DEM   1 approved card, 1 set to missing, {len(unresolved) - 1} "
                      "unresolved, 1 saved find, 1 saved fill",
                      [line.strip() for line in lines])

    def test_with_no_saved_run_nothing_is_asked(self) -> None:
        screen = plan_page.Screen(say=(lines := []).append, ask=trap)
        outcome = fresh_run.confirm(self.survey, screen, now=now)
        self.assertEqual("nothing", outcome.status)
        self.assertTrue(outcome.goes_on)
        self.assertIn(fresh_run.NOTHING_SAVED, " ".join(lines))
        self.assertFalse((self.work / fresh_run.ARCHIVE_FOLDER).exists())


class TheMoveTests(FreshCase):
    """--fresh moves exactly the saved run; a no moves nothing."""

    def setUp(self) -> None:
        super().setUp()
        self.first_run()
        self.plant_kept_files()
        self.assertTrue((self.work / "request-log").is_dir())
        self.assertTrue((self.work / "plan.json").is_file())

    def test_yes_moves_exactly_the_saved_run_and_keeps_the_rest(self) -> None:
        before = tree(self.work)
        outcome, lines, held = self.confirm("yes")
        self.assertEqual(("moved", []), (outcome.status, held))
        archive = self.work / fresh_run.ARCHIVE_FOLDER / STAMP
        self.assertEqual(archive, outcome.archive)
        # CHANGED (2026-10-03, compare): benchmarks.json moves with the run
        # folders (fresh_run.FRESH_FILES); the test asserted that it stays.
        # Owner, 2026-10-03: "when i did the --fresh, the question of
        # fetching the bencharm rates and population was not asked".
        # The other files and the request log still stay.
        #
        # CHANGED (2026-11-12, saved approved values). The approval of a
        # variable now saves its values in approved-values, so the fixture
        # run has these files. A fresh run moves them to the archive with
        # the cards of their approvals (approved_values.set_aside), and it
        # deletes none. So the folder counts as a mover here. The assertion
        # that nothing is deleted and nothing else moves stays as it was.
        movers = (*fresh_run.RUN_FOLDERS, *fresh_run.FRESH_FILES, approved_values.FOLDER)
        self.assertTrue(any(name.startswith(approved_values.FOLDER + "/") for name in before))
        moved = {f"{fresh_run.ARCHIVE_FOLDER}/{STAMP}/{name}": digest
                 for name, digest in before.items()
                 if name.split("/")[0] in movers}
        kept = {name: digest for name, digest in before.items()
                if name.split("/")[0] not in movers}
        # Every file is in the archive or in its own place, unchanged:
        # nothing is deleted and nothing else moves.
        self.assertEqual({**kept, **moved}, tree(self.work))
        self.assertTrue(moved)
        self.assertIn(f"{fresh_run.ARCHIVE_FOLDER}/{STAMP}/benchmarks.json", moved)
        self.assertFalse((self.work / "benchmarks.json").exists())
        for name in ("plan.json", "question_index/manifest.json"):
            self.assertIn(name, kept)
        self.assertTrue(any(name.startswith("request-log/") for name in kept))
        for folder in fresh_run.RUN_FOLDERS:
            self.assertFalse((self.work / folder).exists(), folder)
            self.assertTrue((archive / folder).is_dir(), folder)
        text = "\n".join(lines)
        self.assertIn(fresh_run.MOVED, text)
        self.assertIn(str(archive), text)
        self.assertIn(fresh_run.UNDO, " ".join(line.strip() for line in lines))
        # Added (2026-10-03, compare): the list names the file.
        joined = " ".join(line.strip() for line in lines)
        self.assertIn(fresh_run.BENCHMARKS_LINE, joined)
        self.assertIn(fresh_run.WHERE, joined)

    def test_a_section_keeps_benchmarks_json(self) -> None:
        # Added (2026-10-03, compare): the other direction. Owner, 2026-10-03: "when i did the --fresh, the question of
        # fetching the bencharm rates and population was not asked".
        # A fresh run of one agent keeps benchmarks.json and does not name it.
        before = (self.work / "benchmarks.json").read_bytes()
        outcome, lines, _held = self.confirm("yes", section="DEM")
        self.assertEqual("moved", outcome.status)
        self.assertEqual(before, (self.work / "benchmarks.json").read_bytes())
        joined = " ".join(line.strip() for line in lines)
        self.assertNotIn(fresh_run.BENCHMARKS_LINE, joined)
        self.assertIn(fresh_run.WHERE_AGENT, joined)
        self.assertNotIn("benchmarks.json", fresh_run.scan(self.survey,
                                                           section="SUR").entries)

    def test_after_the_move_the_fetch_question_comes(self) -> None:
        # Added (2026-10-03, compare). Owner, 2026-10-03: "when i did the
        # --fresh, the question of fetching the bencharm rates and population
        # was not asked". (W) A benchmarks.json with the population asks no
        # fetch question; (C) after the fresh move it does.
        # CHANGED (2026-10-04, code compare): the planted cache also holds the
        # block of the stored series, as a fetch since 2026-10-04 writes it,
        # because a cache with no block asks the fetch question again. The
        # assertions do not change. Owner, 2026-10-04: "so it shoudl shortlist the relevant indicators
        # already in our series" and "yes, do that shortlist, include occupation".
        (self.work / "benchmarks.json").write_text(json.dumps({
            "year": 2024, "sources": {"wdi": {"values": {"SP.POP.TOTL": 3.0}}},
            "shortlist": {"series": {}}}), encoding="utf-8")
        self.assertFalse(benchmark_tools.needs_fetch(self.survey))
        outcome, _lines, _held = self.confirm("yes")
        self.assertEqual("moved", outcome.status)
        self.assertTrue(benchmark_tools.needs_fetch(self.survey))

    def test_yes_in_any_case_moves(self) -> None:
        outcome, _lines, _held = self.confirm("YES")
        self.assertEqual("moved", outcome.status)

    def test_every_yes_word_moves(self) -> None:
        # Added (2026-10-15, reply style): the fresh-run question takes the
        # one yes rule of ui.is_yes. Owner, 2026-10-15: "make sure that yes,
        # y, yeah, yup, etc. is recognized". The move is a fake here, so each
        # word finds the same saved run. test_yes_in_any_case_moves makes the
        # real move.
        folder = self.work / fresh_run.ARCHIVE_FOLDER / STAMP
        for word in ("y", "yeah", "yup", "sure", "ok", "Okay.", "yes please"):
            with self.subTest(word=word), \
                    mock.patch.object(fresh_run, "move",
                                      return_value=folder) as move:
                outcome, _lines, _held = self.confirm(word)
                self.assertEqual("moved", outcome.status)
                move.assert_called_once()

    def test_any_other_answer_moves_nothing(self) -> None:
        before = tree(self.work)
        # CHANGED (2026-10-15, reply style): "yes please" and "y" left this
        # list, because they are a yes now, by the one yes rule of ui.is_yes
        # (test_every_yes_word_moves). "nope" and "yes no" took their place.
        # Owner, 2026-10-15: "make sure that yes, y, yeah, yup, etc. is
        # recognized".
        for answers in (("no",), ("nope",), ("yes no",), (None,), ("", "no")):
            with self.subTest(answers=answers):
                outcome, lines, _held = self.confirm(*answers)
                self.assertEqual("kept", outcome.status)
                self.assertFalse(outcome.goes_on)
                self.assertIn(fresh_run.KEPT, "\n".join(lines))
                self.assertEqual(before, tree(self.work))
                self.assertFalse((self.work / fresh_run.ARCHIVE_FOLDER).exists())

    def test_a_failed_move_puts_every_entry_back(self) -> None:
        before = tree(self.work)
        real = file_retry.rename
        calls = []

        def held_second(source, target):
            calls.append(source)
            if len(calls) == 2:
                raise file_retry.FileHeldError(
                    "Windows would not let the run create sections.")
            return real(source, target)

        with mock.patch.object(fresh_run.file_retry, "rename",
                               side_effect=held_second):
            outcome, lines, _held = self.confirm("yes")
        self.assertEqual("failed", outcome.status)
        self.assertEqual(before, tree(self.work))
        for folder in fresh_run.RUN_FOLDERS:
            self.assertTrue((self.work / folder).is_dir(), folder)
        self.assertEqual([], list((self.work / fresh_run.ARCHIVE_FOLDER).iterdir()))
        self.assertIn(fresh_run.NOT_MOVED.format(
            error="Windows would not let the run create sections."), "\n".join(lines))

    def test_the_command_exit_codes(self) -> None:
        """fresh_start: 0 after a no, 130 after a Ctrl-C, 1 after a failed
        move, and None (go on) after a yes."""
        before = tree(self.work)

        def run(*answers, **options):
            ask, lines, _held = self.answers(*answers)
            return harmonize.fresh_start(self.survey, ask=ask, say=lines.append,
                                         **options), lines

        self.assertEqual(0, run("no")[0])

        def interrupt(_prompt):
            raise KeyboardInterrupt

        code = harmonize.fresh_start(self.survey, ask=interrupt,
                                     say=(lines := []).append)
        self.assertEqual(harmonize.INTERRUPTED, code)
        self.assertIn(harmonize.NOTHING_RAN, lines)
        with mock.patch.object(fresh_run.file_retry, "rename",
                               side_effect=file_retry.FileHeldError("held.")):
            self.assertEqual(1, run("yes")[0])
        self.assertEqual(before, tree(self.work))
        code, lines = run("yes")
        self.assertIsNone(code)
        self.assertIn(f"GLD HARMONIZATION - {SURVEY} - fresh run", lines)
        self.assertFalse((self.work / "variables").exists())

    def test_two_moves_in_one_second_get_two_folders(self) -> None:
        first = fresh_run._stamp_folder(self.work, now)
        second = fresh_run._stamp_folder(self.work, now)
        self.assertEqual(STAMP, first.name)
        self.assertEqual(f"{STAMP}-2", second.name)


class TheFirstRunTests(FreshCase):
    """A run after --fresh is a first run: the first-run page, every find and
    fill paid again, and no replay."""

    def test_a_run_after_fresh_starts_as_a_first_run(self) -> None:
        self.first_run()
        self.assertEqual("moved", self.confirm("yes")[0].status)
        script = rf.RunScript()
        # CHANGED (2026-10-02, benchmarks): "no" to the benchmark fetch
        # question and "no" to the lookup question come after the
        # questionnaire question (the brief: the lookup question is "asked
        # before the first paid step with the other start questions"). The
        # answers of the cards stay as they were.
        # CHANGED (2026-10-03, compare): the lookup question is gone, so its
        # "no" is gone (owner, 2026-10-03: "we dont care no need for
        # permission"). This is an input change only.
        code, text = self.plain_run("yes", "yes", "no", *first_answers(),
                                    script=script)
        self.assertEqual(2, code, text)
        self.assertNotIn("-- the saved run", text)
        self.assertNotIn("Continue where you left off", text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("Type yes to run the 10 agents in order", text)
        self.assertNotIn("replaying, free", text)
        # CHANGED (2026-10-26, cards at the end): the run makes the finds and
        # the fills of all 9 agents before its first card, so every find and
        # the LS fill run before the pause at subnatid1. The assertions were
        # the finds ["SUR", "DEM", "GEO"] and the fills ["DEM", "GEO"]. The
        # rule stays: every find and fill is paid again, with no replay.
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        self.assertEqual(["SUR", "DEM", "GEO", "EDU", "JOB", "IND", "OCC", "WAGE", "SEC"],
                         script.sections("section_find_task"))
        self.assertEqual(["DEM", "GEO", "LS"], script.sections("section_fill_task"))
        # CHANGED (2026-10-02, card titles): the card title is
        # rf.plain_title([...]), for example "Demography (DEM) 1/5 - age", and
        # was "GLD HARMONIZATION - TST_2024_LFS - <variable>". Owner,
        # 2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
        # variable?".
        self.assertIn(rf.plain_title(["age"]), text)

    def test_without_fresh_the_rerun_replays_for_free(self) -> None:
        """The other direction: the same rerun without --fresh."""
        self.first_run()
        script = rf.RunScript()
        # CHANGED (2026-10-02, benchmarks): "no" to the two benchmark
        # questions (see the test above). The test's answer limit counts them.
        # CHANGED (2026-10-03, compare): one benchmark question is left (the
        # fetch question), so one "no". This is an input change only.
        code, text = self.plain_run("yes", "yes", "no", script=script)
        self.assertEqual(2, code, text)
        self.assertIn("Continue where you left off at subnatid1?", text)
        self.assertIn("SUR, replaying, free, loading the saved payload", text)
        self.assertEqual([], script.sessions)
        # CHANGED (2026-10-02, card titles): the card title is
        # rf.plain_title([...]), for example "Demography (DEM) 1/5 - age", and
        # was "GLD HARMONIZATION - TST_2024_LFS - <variable>". Owner,
        # 2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
        # variable?".
        self.assertNotIn(rf.plain_title(["age"]), text)


class TheResumeAnswerTests(FreshCase):
    """The third answer at the resume prompt."""

    def test_start_fresh_sets_the_run_aside_and_shows_a_first_run_page(self) -> None:
        self.first_run()
        with mock.patch.object(harmonize, "open_agent") as agent:
            code, lines, held = self.front_door("start fresh", "yes")
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        agent.assert_not_called()
        self.assertIn(plan_page.FRESH_HINT, [line.strip() for line in lines])
        resume = text.index("Continue where you left off at subnatid1?")
        moved = text.index(fresh_run.MOVED)
        self.assertLess(resume, text.index(fresh_run.LEAD))
        self.assertIn(fresh_run.PROMPT + "yes", lines)
        # After the move, the page shows again as the page of a first run,
        # and the end of input stops it.
        again = text[moved:]
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("run 10 agents in order", again)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("Type yes to run the 10 agents in order", again)
        self.assertNotIn("the saved run", again)
        self.assertIn(harmonize.NOTHING_RAN, again)
        self.assertFalse((self.work / "variables").exists())
        self.assertTrue((self.work / fresh_run.ARCHIVE_FOLDER).is_dir())

    def test_any_other_answer_to_the_question_keeps_the_run(self) -> None:
        self.first_run()
        before = tree(self.work)
        with mock.patch.object(harmonize, "open_agent") as agent:
            code, lines, held = self.front_door("Start  FRESH", "no")
        self.assertEqual((0, []), (code, held))
        agent.assert_not_called()
        self.assertIn(fresh_run.KEPT, "\n".join(lines))
        self.assertEqual(before, tree(self.work))

    def test_a_first_run_page_has_no_third_answer(self) -> None:
        """The other direction: with no saved run, "start fresh" is text for
        the planning agent, and the hint does not show."""
        with mock.patch.object(harmonize, "open_agent") as agent:
            code, lines, _held = self.front_door("start fresh")
        self.assertEqual(0, code)
        agent.assert_called_once()
        self.assertNotIn(plan_page.FRESH_HINT, "\n".join(lines))
        self.assertNotIn(fresh_run.LEAD, "\n".join(lines))

    def test_the_plan_only_page_has_no_third_answer(self) -> None:
        self.first_run()
        before = tree(self.work)
        ask, lines, _held = self.answers("start fresh")
        with mock.patch.object(harmonize, "open_agent") as agent:
            code = harmonize.run(self.survey, gld_schema=plan_page.DEFAULT_SCHEMA,
                                 ask=ask, say=lines.append, proposal_only=True,
                                 confirmation_only=True, whole_run=True)
        self.assertEqual(0, code)
        agent.assert_called_once()
        self.assertNotIn(plan_page.FRESH_HINT, "\n".join(lines))
        self.assertEqual(before, tree(self.work))


class ThePlanOnlyTests(FreshCase):
    """--plan-only with --fresh shows the list and moves nothing."""

    def test_plan_only_shows_the_list_and_moves_nothing(self) -> None:
        self.first_run()
        before = tree(self.work)
        code = harmonize.fresh_start(self.survey, plan_only=True, ask=trap,
                                     say=(lines := []).append)
        self.assertIsNone(code)
        stripped = [line.strip() for line in lines]
        # CHANGED (2026-10-04, build D2a): DEM has 5 unresolved cards, with
        # hsize (it waits for hhid here). It had 4. Owner, 2026-10-04: "1 2 6
        # 7".
        self.assertIn("DEM   1 approved card, 5 unresolved, 1 saved find, 1 saved fill",
                      stripped)
        self.assertIn(fresh_run.PLAN_ONLY, " ".join(stripped))
        self.assertEqual(before, tree(self.work))

    def test_the_command_with_plan_only_and_fresh_moves_nothing(self) -> None:
        self.first_run()
        before = tree(self.work)
        out = io.StringIO()
        with mock.patch.object(harmonize, "run", return_value=0) as run, \
                mock.patch.object(harmonize, "settle_sign_in", side_effect=trap), \
                mock.patch("builtins.input", side_effect=trap), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as stop:
                harmonize.main([str(self.survey), "--plan-only", "--fresh"])
        self.assertEqual(0, stop.exception.code)
        run.assert_called_once()
        self.assertTrue(run.call_args.kwargs["confirmation_only"])
        self.assertIn(fresh_run.PLAN_ONLY, out.getvalue())
        self.assertEqual(before, tree(self.work))


class TheUndoTests(FreshCase):
    """Moving the archive back restores the resume."""

    def test_moving_the_archive_back_restores_the_resume(self) -> None:
        self.first_run()
        before = tree(self.work)
        self.assertEqual("subnatid1", resume_scan.scan(self.survey).left_off)
        outcome = self.confirm("yes")[0]
        scan = resume_scan.scan(self.survey)
        self.assertEqual(schema_catalog.AGENTS[0].variables[0], scan.left_off)
        self.assertFalse(any(agent.saved for agent in scan.agents))
        # The undo of the screen: move what is in the folder back.
        for child in outcome.archive.iterdir():
            os.rename(child, self.work / child.name)
        outcome.archive.rmdir()
        (self.work / fresh_run.ARCHIVE_FOLDER).rmdir()
        self.assertEqual(before, tree(self.work))
        self.assertEqual("subnatid1", resume_scan.scan(self.survey).left_off)
        code, lines, _held = self.front_door()
        self.assertEqual(0, code)
        self.assertIn("Continue where you left off at subnatid1?", "\n".join(lines))


class TheSectionTests(job.JobRunCase):
    """--section moves only that agent, names the cards that use its
    results, and the dependency rule (D4) applies after its new approvals."""

    DEPENDENTS = "LS lstatus, LS icls_v, JOB firmsize_l, JOB firmsize_u, JOB whours"

    def setUp(self) -> None:
        super().setUp()
        code, lines, _held = self.run_all(self.script(), *job.run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn(f"{SURVEY}: 14 approved, 0 skipped", "\n".join(lines))

    def confirm(self, *answers, section):
        ask, lines, held = self.answers(*answers)
        screen = plan_page.Screen(say=lines.append, ask=ask)
        return fresh_run.confirm(self.survey, screen, section=section, now=now), lines

    def rerun_dem(self, age) -> str:
        script = self.script(age=age)
        # CHANGED (2026-10-04, build D2a): six answers, one for each DEM card
        # (hsize waits for hhid here and gets [k]). It had five. A fixture
        # change; no assertion changed. Owner, 2026-10-04: "1 2 6 7".
        ask, lines, held = self.answers("a", "k", "k", "k", "k", "k")
        code = section_run.run(self.survey, section="DEM", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        # The DEM work is gone, so the find and the fill are paid again.
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        return "\n".join(lines)

    def summary(self) -> str:
        code, lines, _held = self.run_all(None, *(["k"] * 10))
        self.assertEqual(0, code, "\n".join(lines))
        return next(line for line in lines if f"{SURVEY}:" in line)

    def test_section_moves_only_that_agent(self) -> None:
        before = tree(self.work)
        dem = fresh_run.scan(self.survey, section="DEM").entries
        outcome, lines = self.confirm("yes", section="DEM")
        self.assertEqual("moved", outcome.status)
        names = {"payloads/current-DEM.json", "sections/DEM",
                 *(f"variables/{name}" for name in schema_catalog.agent_variables("DEM"))}
        self.assertTrue(names <= set(dem))
        # The other entries of DEM are its payload revisions.
        for entry in set(dem) - names:
            self.assertRegex(entry, r"^payloads/[0-9a-f]{64}$")
            shared = json.loads((outcome.archive / entry / "shared-section.json")
                                .read_text(encoding="utf-8"))
            self.assertEqual("DEM", shared["section"])

        # CHANGED (2026-11-12, saved approved values). The values file of
        # each DEM variable moves to the archive with its card
        # (approved_values.set_aside). The files of the other agents stay.
        values = {f"{approved_values.FOLDER}/{name}{approved_values.SUFFIX}"
                  for name in schema_catalog.agent_variables("DEM")}
        self.assertTrue(values & set(before))
        self.assertTrue(any(name.startswith(approved_values.FOLDER + "/") and name not in values
                            for name in before))

        def of_dem(name: str) -> bool:
            return name in values or any(
                name == entry or name.startswith(entry + "/") for entry in dem)

        expected = {(f"{fresh_run.ARCHIVE_FOLDER}/{STAMP}/{name}" if of_dem(name) else name):
                    digest for name, digest in before.items()}
        self.assertEqual(expected, tree(self.work))
        scan = resume_scan.scan(self.survey)
        self.assertFalse(scan.agent("DEM").saved)
        for code in ("SUR", "GEO", "LS", "JOB"):
            with self.subTest(agent=code):
                self.assertTrue(scan.agent(code).saved)
        self.assertIn(fresh_run.MOVED_AGENT.format(code="DEM"), "\n".join(lines))

    def test_the_list_names_the_cards_that_use_its_results(self) -> None:
        outcome, lines = self.confirm("no", section="DEM")
        self.assertEqual("kept", outcome.status)
        stripped = [line.strip() for line in lines]
        self.assertIn(fresh_run.LEAD_AGENT.format(code="DEM"), stripped)
        self.assertIn(fresh_run.DEPENDENTS, stripped)
        self.assertIn(self.DEPENDENTS, stripped)
        self.assertIn(fresh_run.PROMPT_AGENT.format(code="DEM") + "no", lines)
        dem = [agent for agent in schema_catalog.AGENTS if agent.code == "DEM"]
        self.assertIn(fresh_run.FIRST_RUN_AGENT.format(
            code="DEM", count=f"{session_limits.max_requests(dem):,}"), " ".join(stripped))
        # Added (2026-10-15, no plan labels): the screen shows the stale
        # rule, and the rule names no decision of the plan.
        self.assertIn(fresh_run.DEPENDENTS_RULE.format(code="DEM"), " ".join(stripped))
        self.assertNotIn("decision D4", " ".join(stripped))
        # The other direction: no approved card uses a GEO result.
        self.assertEqual((), fresh_run.scan(self.survey, section="GEO").dependents)
        _outcome, lines = self.confirm("no", section="GEO")
        self.assertNotIn(fresh_run.DEPENDENTS, [line.strip() for line in lines])

    def test_new_approvals_with_another_result_make_a_dependent_stale(self) -> None:
        self.assertEqual("moved", self.confirm("yes", section="DEM")[0].status)
        # The invented code 12 becomes missing: age changes, and lstatus
        # does not, because the person aged 12 is below the labor age.
        self.rerun_dem(lambda _opening: rf.age_copy(missing_code=12))
        self.assertIn(f"{SURVEY}: 14 approved (1 stale), 0 skipped", self.summary())

    def test_new_approvals_with_the_same_result_make_nothing_stale(self) -> None:
        """The other direction: the same age result is not a new result."""
        self.assertEqual("moved", self.confirm("yes", section="DEM")[0].status)
        self.rerun_dem(lambda _opening: rf.age_retained())
        summary = self.summary()
        self.assertIn(f"{SURVEY}: 14 approved, 0 skipped", summary)
        self.assertNotIn("stale", summary)


class TheEntryTests(FreshCase):
    """The order of the questions in main()."""

    def launch(self, *flags, fresh=None):
        order: list[str] = []

        def fake_fresh(*args, **kwargs):
            order.append(("fresh", kwargs))
            return fresh

        def fake_sign_in(*args, **kwargs):
            order.append(("sign-in", {}))

        with mock.patch.object(harmonize, "fresh_start", side_effect=fake_fresh), \
                mock.patch.object(harmonize, "settle_sign_in",
                                  side_effect=fake_sign_in), \
                mock.patch.object(harmonize, "run", return_value=0) as run, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as stop:
                harmonize.main([str(self.survey), *flags])
        return stop.exception.code, order, run

    def test_the_fresh_question_comes_before_the_sign_in(self) -> None:
        code, order, run = self.launch("--fresh")
        self.assertEqual(0, code)
        self.assertEqual(["fresh", "sign-in"], [name for name, _ in order])
        self.assertEqual({"section": None, "plan_only": False, "plain": False},
                         order[0][1])
        run.assert_called_once()

    def test_a_no_stops_before_the_sign_in_and_the_page(self) -> None:
        code, order, run = self.launch("--fresh", fresh=0)
        self.assertEqual(0, code)
        self.assertEqual(["fresh"], [name for name, _ in order])
        run.assert_not_called()

    def test_the_section_reaches_the_question(self) -> None:
        _code, order, _run = self.launch("--section", "GEO", "--fresh")
        self.assertEqual("GEO", order[0][1]["section"])

    def test_without_fresh_nothing_is_asked(self) -> None:
        """The other direction."""
        code, order, run = self.launch()
        self.assertEqual(0, code)
        self.assertEqual(["sign-in"], [name for name, _ in order])
        run.assert_called_once()

    def test_the_command_moves_the_saved_run_after_yes(self) -> None:
        self.first_run()
        out = io.StringIO()
        with mock.patch.object(harmonize, "run", return_value=0) as run, \
                mock.patch.object(harmonize, "settle_sign_in", return_value=None), \
                mock.patch("builtins.input", side_effect=["yes"]), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as stop:
                harmonize.main([str(self.survey), "--fresh"])
        self.assertEqual(0, stop.exception.code)
        run.assert_called_once()
        self.assertIn(fresh_run.MOVED, out.getvalue())
        self.assertFalse((self.work / "variables").exists())


def holding(*paths, times=None):
    """Make os.rename refuse to move ``paths``, as Windows refuses to move a
    folder or a file that a program holds open: a PermissionError. With
    ``times``, only the first tries fail. The waits of file_retry do not
    sleep. Added (2026-10-20, held folder); the holds are invented."""
    real = os.rename
    held = {Path(item) for item in paths}
    tries: dict[Path, int] = {}

    def fake(source, target):
        key = Path(source)
        if key in held:
            tries[key] = tries.get(key, 0) + 1
            if times is None or tries[key] <= times:
                raise PermissionError(13, "The file is in use", str(source))
        return real(source, target)

    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(file_retry.os, "rename", side_effect=fake))
    stack.enter_context(mock.patch.object(file_retry, "sleep"))
    return stack


def nothing_lost(before: dict[str, str], work: Path, archive: Path) -> dict[str, str]:
    """Every file of ``before`` is in its place or below the archive folder,
    unchanged. The return value maps each moved file to its new path."""
    after = tree(work)
    prefix = archive.relative_to(work).as_posix() + "/"
    moved = {}
    for name, digest in before.items():
        if after.get(name) == digest:
            continue
        new = prefix + name
        if after.get(new) != digest:
            raise AssertionError(f"{name} is gone or changed")
        moved[name] = new
    return moved


class TheHeldFolderTests(FreshCase):
    """A program holds one variable folder (issue 35). The person can close
    it and try again; any other answer goes on without the folder, and only
    its reuse files move. Added (2026-10-20, held folder). Owner,
    2026-10-19: "Yes" to the flow; 2026-10-20: "Yes do this"."""

    def setUp(self) -> None:
        super().setUp()
        self.first_run()
        self.age = self.work / "variables" / "age"
        self.assertTrue((self.age / "current.json").is_file())
        self.attempts = sorted(path.name for path in (self.age / "attempts").iterdir())
        self.assertTrue(self.attempts)

    def test_a_no_keeps_the_folder_and_moves_only_its_pointer(self) -> None:
        before = tree(self.work)
        with holding(self.age):
            outcome, lines, held = self.confirm("yes", "no", section="DEM")
        self.assertEqual(("moved", []), (outcome.status, held))
        self.assertEqual(("variables/age",), outcome.held)
        moved = nothing_lost(before, self.work, outcome.archive)
        ages = sorted(name for name in moved if name.startswith("variables/age/"))
        self.assertEqual(["variables/age/current.json"], ages)
        # The attempts stay in the folder, and the other DEM work moved.
        self.assertEqual(self.attempts,
                         sorted(path.name for path in (self.age / "attempts").iterdir()))
        self.assertFalse((self.age / "current.json").exists())
        self.assertIn("sections/DEM/", " ".join(moved))
        self.assertFalse((self.work / "sections" / "DEM").exists())
        text = "\n".join(lines)
        self.assertIn(fresh_run.HELD_UNKNOWN.format(
            entry=str(Path("variables/age")), system="The system"), text)
        self.assertIn(fresh_run.HELD_PROMPT + "no", lines)
        self.assertIn(fresh_run.HELD_FLAG.format(
            path=str(Path("Work/harmonization/variables/age")), name="age"), text)
        self.assertIn(fresh_run.MOVED_AGENT.format(code="DEM"), text)
        # The resume scan no longer sees DEM work.
        self.assertFalse(resume_scan.scan(self.survey).agent("DEM").saved)

    def test_the_question_names_the_programs_that_windows_gives(self) -> None:
        with holding(self.age), mock.patch.object(
                fresh_run.file_retry, "holders",
                return_value=["Microsoft Excel", "Visual Studio Code"]):
            outcome, lines, _held = self.confirm("yes", "no", section="DEM")
        self.assertEqual("moved", outcome.status)
        self.assertIn(fresh_run.HELD_BY.format(
            entry=str(Path("variables/age")),
            names="Microsoft Excel and Visual Studio Code", has="have"),
            "\n".join(lines))
        self.assertIn(fresh_run.HELD_PROMPT_BY.format(them="them") + "no", lines)

    def test_a_yes_tries_again_and_a_freed_folder_moves_whole(self) -> None:
        """The other direction: the person closed the program."""
        before = tree(self.work)
        freed = {"now": False}
        real = os.rename

        def fake(source, target):
            if Path(source) == self.age and not freed["now"]:
                raise PermissionError(13, "The file is in use", str(source))
            return real(source, target)

        def answer(prompt):
            if prompt.startswith(fresh_run.HELD_PROMPT):
                freed["now"] = True
            return "yes"

        screen = plan_page.Screen(say=(lines := []).append, ask=answer)
        with mock.patch.object(file_retry.os, "rename", side_effect=fake), \
                mock.patch.object(file_retry, "sleep"):
            outcome = fresh_run.confirm(self.survey, screen, section="DEM", now=now)
        self.assertEqual(("moved", ()), (outcome.status, outcome.held))
        moved = nothing_lost(before, self.work, outcome.archive)
        self.assertFalse(self.age.exists())
        self.assertTrue(all(f"variables/age/attempts/{name}/" in " ".join(moved)
                            for name in self.attempts))
        self.assertNotIn("stayed in place", "\n".join(lines))

    def test_a_yes_and_a_second_failure_go_on_without_the_folder(self) -> None:
        with holding(self.age):
            outcome, lines, held = self.confirm("yes", "yes", section="DEM")
        self.assertEqual(("moved", [], ("variables/age",)),
                         (outcome.status, held, outcome.held))
        # One question only.
        self.assertEqual(1, sum(line.startswith(fresh_run.HELD_PROMPT) for line in lines))
        self.assertTrue((self.age / "attempts").is_dir())
        self.assertFalse((self.age / "current.json").exists())

    def test_a_retry_that_works_in_the_waits_asks_nothing(self) -> None:
        """A short hold (two refusals) ends within the waits of
        file_retry: everything moves and no message shows."""
        before = tree(self.work)
        with holding(self.age, times=2):
            outcome, lines, held = self.confirm("yes", section="DEM")
        self.assertEqual(("moved", [], ()), (outcome.status, held, outcome.held))
        nothing_lost(before, self.work, outcome.archive)
        self.assertFalse(self.age.exists())
        text = "\n".join(lines)
        self.assertNotIn("could not move to the archive", text)
        self.assertNotIn(fresh_run.HELD_PROMPT, text)

    def test_a_held_pointer_still_stops_the_move(self) -> None:
        before = tree(self.work)
        with holding(self.age, self.age / "current.json"):
            outcome, lines, _held = self.confirm("yes", "no", section="DEM")
        self.assertEqual("failed", outcome.status)
        self.assertEqual(before, tree(self.work))
        self.assertEqual([], list((self.work / fresh_run.ARCHIVE_FOLDER).iterdir()))
        message = fresh_run.HELD_REUSE.format(
            path=str(Path("Work/harmonization/variables/age/current.json")), name="age")
        self.assertIn(fresh_run.NOT_MOVED.format(error=message), "\n".join(lines))

    def test_a_held_section_folder_or_payload_pointer_still_stops_the_move(self) -> None:
        before = tree(self.work)
        for held_path in (self.work / "sections" / "DEM",
                          self.work / "payloads" / "current-DEM.json"):
            with self.subTest(path=held_path.name), holding(held_path):
                screen = plan_page.Screen(say=(lines := []).append,
                                          ask=self.answers("yes")[0])
                outcome = fresh_run.confirm(self.survey, screen, section="DEM", now=now)
                self.assertEqual("failed", outcome.status)
                self.assertEqual(before, tree(self.work))
                text = "\n".join(lines)
                # The action word is "move", and the whole path shows.
                self.assertIn(f"would not let the run move {held_path.name}.", text)
                self.assertNotIn("let the run create", text)
                self.assertIn(plan_page.durable(str(held_path)), text)
                self.assertNotIn(fresh_run.HELD_PROMPT, text)

    def test_a_held_entry_names_the_programs_that_windows_gives(self) -> None:
        held_path = self.work / "sections" / "DEM"
        with holding(held_path), mock.patch.object(
                fresh_run.file_retry, "holders", return_value=["Microsoft Excel"]):
            outcome, lines, _held = self.confirm("yes", section="DEM")
        self.assertEqual("failed", outcome.status)
        self.assertIn(fresh_run.HELD_ENTRY_BY.format(
            names="Microsoft Excel", has="has", them="it"),
            " ".join(line.strip() for line in lines))

    def test_the_whole_run_moves_a_held_variables_folder_child_by_child(self) -> None:
        self.plant_kept_files()
        before = tree(self.work)
        with holding(self.work / "variables", self.age):
            outcome, lines, held = self.confirm("yes", "no")
        self.assertEqual(("moved", [], ("variables/age",)),
                         (outcome.status, held, outcome.held))
        moved = nothing_lost(before, self.work, outcome.archive)
        # Only age stays below variables, without its pointer.
        self.assertEqual(["age"], sorted(path.name for path in
                                         (self.work / "variables").iterdir()))
        self.assertIn("variables/age/current.json", moved)
        self.assertEqual(self.attempts,
                         sorted(path.name for path in (self.age / "attempts").iterdir()))
        for name in ("payloads", "sections", "benchmarks.json"):
            self.assertFalse((self.work / name).exists(), name)
        self.assertTrue(any(name.startswith("variables/")
                            and not name.startswith("variables/age/") for name in moved))

    def test_a_held_payloads_folder_still_stops_the_whole_run(self) -> None:
        before = tree(self.work)
        with holding(self.work / "payloads"):
            outcome, lines, _held = self.confirm("yes")
        self.assertEqual("failed", outcome.status)
        self.assertEqual(before, tree(self.work))
        self.assertNotIn(fresh_run.HELD_PROMPT, "\n".join(lines))

    def test_a_ctrl_c_at_the_question_puts_everything_back(self) -> None:
        before = tree(self.work)

        def answer(prompt):
            if prompt.startswith(fresh_run.HELD_PROMPT):
                raise KeyboardInterrupt
            return "yes"

        screen = plan_page.Screen(say=[].append, ask=answer)
        with holding(self.age), self.assertRaises(KeyboardInterrupt):
            fresh_run.confirm(self.survey, screen, section="DEM", now=now)
        self.assertEqual(before, tree(self.work))

    def test_the_next_run_asks_no_resume_question_and_fills_age_again(self) -> None:
        with holding(self.work / "variables", self.age):
            outcome, _lines, _held = self.confirm("yes", "no")
        self.assertEqual(("moved", ("variables/age",)), (outcome.status, outcome.held))
        script = rf.RunScript()
        code, text = self.plain_run("yes", "yes", "no", *first_answers(),
                                    script=script)
        self.assertEqual(2, code, text)
        self.assertNotIn("-- the saved run", text)
        self.assertNotIn("Continue where you left off", text)
        self.assertNotIn("replaying, free", text)
        # CHANGED (2026-10-26, cards at the end): every find and the LS fill
        # run before the first card. The assertions were the finds ["SUR",
        # "DEM", "GEO"] and the fills ["DEM", "GEO"]. The DEM fill of age
        # still runs again.
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        self.assertEqual(["SUR", "DEM", "GEO", "EDU", "JOB", "IND", "OCC", "WAGE", "SEC"],
                         script.sections("section_find_task"))
        self.assertEqual(["DEM", "GEO", "LS"], script.sections("section_fill_task"))
        self.assertIn(rf.plain_title(["age"]), text)
        # A new attempt of age is in the folder, next to the old ones.
        attempts = sorted(path.name for path in (self.age / "attempts").iterdir())
        self.assertLess(len(self.attempts), len(attempts))
        self.assertTrue(set(self.attempts) <= set(attempts))
        self.assertTrue((self.age / "current.json").is_file())

    def test_the_command_goes_on_after_a_held_folder(self) -> None:
        """harmonize.fresh_start: "moved" goes on to the plan page."""
        ask, lines, _held = self.answers("yes", "no")
        with holding(self.age):
            code = harmonize.fresh_start(self.survey, section="DEM", ask=ask,
                                         say=lines.append)
        self.assertIsNone(code)


class TheReuseFileTests(unittest.TestCase):
    """The reuse files of a held folder: the decisions of the automatic
    cards and the lstatus extracts move, the other records stay. Added
    (2026-10-20, held folder). Every name and value is invented."""

    def setUp(self) -> None:
        import tempfile
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.work = Path(holder.name) / "Work" / "harmonization"
        self.work.mkdir(parents=True)

    def write(self, name: str) -> None:
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"invented": name}), encoding="utf-8")

    def move_held(self, entry: str) -> tuple[Path, list[str], list]:
        plan = fresh_run.SetAside(self.work, "EDU", (), (entry,), 0)
        held: list[str] = []
        asked = []
        with holding(self.work / entry):
            folder = fresh_run.move(plan, now=now, held=held,
                                    ask=lambda *args: asked.append(args) or False)
        return folder, held, asked

    def test_an_automatic_child_moves_its_approval_and_skip_records(self) -> None:
        record = "variables/educat5/automatic/" + "a" * 64
        waits = "variables/educat5/automatic/waits-0123456789ab"
        for name in (f"{record}/approval.json", f"{record}/derivation.json",
                     f"{record}/result.json", f"{waits}/skip.json",
                     "variables/educat5/attempts/one/task.json"):
            self.write(name)
        before = tree(self.work)
        folder, held, asked = self.move_held("variables/educat5")
        self.assertEqual(["variables/educat5"], held)
        self.assertEqual([("variables/educat5", [])], asked)
        moved = nothing_lost(before, self.work, folder)
        self.assertEqual({f"{record}/approval.json", f"{waits}/skip.json"}, set(moved))

    def test_lstatus_moves_its_questionnaire_extracts(self) -> None:
        extract = "variables/lstatus/questionnaire-extracts/" + "b" * 64 + ".json"
        for name in ("variables/lstatus/current.json", extract,
                     "variables/lstatus/attempts/one/task.json"):
            self.write(name)
        before = tree(self.work)
        folder, held, _asked = self.move_held("variables/lstatus")
        self.assertEqual(["variables/lstatus"], held)
        moved = nothing_lost(before, self.work, folder)
        self.assertEqual({"variables/lstatus/current.json", extract}, set(moved))

    def test_a_folder_with_no_reuse_file_moves_nothing_and_goes_on(self) -> None:
        self.write("variables/age/attempts/one/task.json")
        before = tree(self.work)
        folder, held, _asked = self.move_held("variables/age")
        self.assertEqual(["variables/age"], held)
        self.assertEqual(before, tree(self.work))
        # No empty folder stays in the archive folder.
        self.assertEqual([], list(folder.iterdir()))

    def test_the_flag_says_when_the_folder_held_no_saved_card(self) -> None:
        self.write("variables/age/attempts/one/task.json")
        self.write("variables/hsize/current.json")
        plan = fresh_run.SetAside(self.work, "DEM", (),
                                  ("variables/age", "variables/hsize"), 0)
        with mock.patch.object(fresh_run, "scan", return_value=plan), \
                holding(self.work / "variables" / "age",
                        self.work / "variables" / "hsize"):
            answers = iter(["yes", "no", "no"])
            screen = plan_page.Screen(say=(lines := []).append,
                                      ask=lambda _prompt: next(answers))
            outcome = fresh_run.confirm(self.work, screen, section="DEM", now=now)
        self.assertEqual(("variables/age", "variables/hsize"), outcome.held)
        text = "\n".join(lines)
        self.assertIn(fresh_run.HELD_FLAG_NONE.format(
            path=str(Path("Work/harmonization/variables/age")), name="age"), text)
        self.assertIn(fresh_run.HELD_FLAG.format(
            path=str(Path("Work/harmonization/variables/hsize")), name="hsize"), text)

    def test_without_a_hold_the_folder_moves_whole(self) -> None:
        """The other direction: no hold, no question, nothing stays."""
        self.write("variables/age/current.json")
        plan = fresh_run.SetAside(self.work, "DEM", (), ("variables/age",), 0)
        held: list[str] = []
        folder = fresh_run.move(plan, now=now, held=held, ask=trap)
        self.assertEqual([], held)
        self.assertTrue((folder / "variables" / "age" / "current.json").is_file())
        self.assertFalse((self.work / "variables" / "age").exists())


class TheHolderTests(unittest.TestCase):
    """file_retry.holders and the action word of file_retry.rename. Added
    (2026-10-20, held folder)."""

    def test_holders_names_no_program_off_windows(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            (Path(name) / "a.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(file_retry, "_on_windows", return_value=False), \
                    mock.patch.object(file_retry, "_restart_manager", side_effect=trap):
                self.assertEqual([], file_retry.holders(name))

    def test_holders_gives_the_names_on_windows_and_none_on_a_failure(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            (Path(name) / "a.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(file_retry, "_on_windows", return_value=True):
                with mock.patch.object(file_retry, "_restart_manager",
                                       return_value=["Microsoft Excel"]) as manager:
                    self.assertEqual(["Microsoft Excel"], file_retry.holders(name))
                self.assertEqual([str(Path(name) / "a.json")], manager.call_args.args[0])
                with mock.patch.object(file_retry, "_restart_manager",
                                       side_effect=OSError("no rstrtmgr")):
                    self.assertEqual([], file_retry.holders(name))
            # An empty folder gives no file to the Restart Manager.
            (Path(name) / "a.json").unlink()
            with mock.patch.object(file_retry, "_on_windows", return_value=True), \
                    mock.patch.object(file_retry, "_restart_manager", side_effect=trap):
                self.assertEqual([], file_retry.holders(name))

    @unittest.skipUnless(os.name == "nt", "the Restart Manager is on Windows only")
    def test_holders_runs_on_windows(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            (Path(name) / "a.json").write_text("{}", encoding="utf-8")
            self.assertEqual([], file_retry.holders(name))

    def test_rename_says_move_and_the_payload_publish_says_create(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            source = Path(name) / "age"
            source.mkdir()
            with holding(source):
                with self.assertRaises(file_retry.FileHeldError) as moved:
                    file_retry.rename(source, Path(name) / "other")
                with self.assertRaises(file_retry.FileHeldError) as created:
                    file_retry.rename(source, Path(name) / "other", action="create")
        self.assertIn("would not let the run move other.", str(moved.exception))
        self.assertIn("would not let the run create other.", str(created.exception))
        text = (HERE.parent / "payload_builder.py").read_text(encoding="utf-8")
        self.assertIn('file_retry.rename(stage, final, action="create")', text)


class TheRulesTests(unittest.TestCase):
    """The names that this module copies, and the answer."""

    def test_the_agent_names_match_their_modules(self) -> None:
        self.assertEqual(section_session.FILL_AGENT_NAME, fresh_run.FILL_AGENT)
        # CHANGED (2026-10-05, option B): the lstatus session is gone, so
        # section_session has no AGENT_NAME. LSTATUS_AGENT stays the agent
        # name of the old lstatus attempts, which a fresh start still moves.
        # The assertion compared it with section_session.AGENT_NAME. The
        # owner asked to "move lstatus onto the normal LS fill".
        self.assertFalse(hasattr(section_session, "AGENT_NAME"))
        self.assertEqual("lstatus-specialist", fresh_run.LSTATUS_AGENT)
        self.assertEqual(card_conversation.TALK_AGENT_NAME, fresh_run.TALK_AGENT)

    def test_the_reuse_names_match_their_modules(self) -> None:
        # Added (2026-10-20, held folder): the names that _reuse_files copies.
        import code_cards
        import questionnaire_extract
        self.assertEqual(code_cards.FOLDER, fresh_run.AUTOMATIC_FOLDER)
        self.assertEqual(questionnaire_extract.FOLDER, resume_scan.EXTRACT_FOLDER)
        self.assertEqual("current.json", fresh_run.POINTER_NAME)

    def test_the_hint_names_the_answer(self) -> None:
        self.assertIn(f'"{fresh_run.ANSWER}"', plan_page.FRESH_HINT)

    def test_the_answer(self) -> None:
        for text in ("start fresh", "Start Fresh", "  START   fresh "):
            self.assertTrue(fresh_run.is_answer(text), text)
        for text in ("fresh", "start", "start fresh now", "yes", "", None):
            self.assertFalse(fresh_run.is_answer(text), text)

    def test_the_module_imports_no_model_module(self) -> None:
        code = ("import sys; sys.path[:0] = [{0!r}, {1!r}]; import fresh_run; "
                "bad = [name for name in ('readiness_chat', 'openai', 'wb_auth', "
                "'model_adapter', 'section_session') if name in sys.modules]; "
                "print(bad)").format(str(HERE.parent), str(HERE.parents[1] / "readiness"))
        found = subprocess.run([sys.executable, "-c", code], capture_output=True,
                               text=True, env={**os.environ,
                                               "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, found.returncode, found.stderr)
        self.assertEqual("[]", found.stdout.strip())


if __name__ == "__main__":
    unittest.main()
