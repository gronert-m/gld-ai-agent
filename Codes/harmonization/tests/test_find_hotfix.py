"""The hotfix of 2026-10-03: the lost find, the [s] finds and the silent waits.

Added (2026-10-03, hotfix). The owner tested harmonization-2 3cc474e on his
laptop:
- "when i spawned an agent, it just started readin g the questionnaire files
  and started doing the find again? Thats wrong"
- "i got the error: THe SUR find stopped; the gateway gave HTTP 500"
- "so its weird because find worked? and it still didnt save"
- "So i got this issue sayinh EDM find gave no valid result. Its variables
  get unresoled cards... Why does that happen" and "I think it didnt even
  make an effort"
- "so i spawned an agent and it started to the find, and its been checking
  the find result for 10 minutes now.. whsts goin gon"

The tests cover the four rules of the fix:
1. The find and the lstatus read save their result at acceptance. A later
   failure keeps the saved result and prints one line.
2. [s] starts no find and no read. It uses the held find, else the saved
   find, else it talks from the card. "check" and "find" are not look-up
   words.
3. The live line says "waiting for the gateway, request N, m:ss" while a
   request is in flight.
4. A failed find gives one dim reason line, and its cards keep the reason.

CHANGED (2026-10-03, hotfix, verifier round 1): five more rules.
5. A saved find refills the find_failed cards with no decision (brief 1b).
6. The check of the cited rows and the questionnaire log fold each text
   once, and a long loop shows "item N of M" (brief 1c).
7. A stalled find gets one last request with the notice (brief item 6).
8. Each request has its own server retry (the CORRECTION).
9. The request-log append tries its open again (brief 1a).

The runners are scripted, or the real runner with a fake client. Every
name, value and label is invented. No model call and no network call
happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import run_common  # noqa: E402
import plan_page  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import readiness_chat  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_card_talk_followups as followups  # noqa: E402
import test_questionnaire_extract as extract_tests  # noqa: E402
import test_section_run as geo_run  # noqa: E402
import test_section_session as session_tests  # noqa: E402

VALUE_SENTINEL = "PRIVATE_HOTFIX_VALUE_3317"
NOTE = geo_run.NOTE


class GatewayError(Exception):
    """The stand-in of a gateway error: an error with a status code."""

    def __init__(self, status: int = 500) -> None:
        super().__init__(f"Error code: {status}")
        self.status_code = status


class APITimeoutError(Exception):
    """A stand-in with the class name of the openai timeout error."""


def submit(find):
    return [(qx.FIND_TOOL, find)]


def error_record(number: int, error: BaseException) -> dict:
    """The value-free row of a failed request, as the transport gives it."""
    return readiness_chat.request_record(
        request_no=number, status="error", tool_names=frozenset(),
        error_type=type(error).__name__)


class ClosingFindRunner(geo.BatchRunner):
    """The batch runner, then one more request that fails with ``closing``.

    It does not ask the stop hook before that request, as a transport that
    sends a closing request after the acceptance would. The failed request
    gets its error row first, as in the real transport. ``saved_before``
    holds whether the find file existed when that request went."""

    def __init__(self, *args, closing, path, **kwargs):
        super().__init__(*args, **kwargs)
        self.closing = closing
        self.path = path
        self.saved_before = None

    def run_turn(self, text, *, retry_text=None):
        super().run_turn(text, retry_text=retry_text)
        self.requests += 1
        self.saved_before = self.path.exists()
        self.observer(error_record(self.requests, self.closing))
        raise self.closing


class ClosingReadRunner(extract_tests.ReadRunner):
    """The read runner, then one more request that fails with ``closing``."""

    def __init__(self, *args, closing, path, **kwargs):
        super().__init__(*args, **kwargs)
        self.closing = closing
        self.path = path
        self.saved_before = None

    def run_turn(self, text, *, retry_text=None):
        super().run_turn(text, retry_text=retry_text)
        self.requests += 1
        self.saved_before = self.path.exists()
        self.observer(error_record(self.requests, self.closing))
        raise self.closing


class FakeGateway:
    """A fake client of the real runner (the Responses transport). Each
    step is the arguments of one find submission, [] for a reply with no
    call, a list of (tool name, arguments) calls, or an error to raise. ``seen`` keeps the live text of each
    request, read while the request is in flight."""

    def __init__(self, steps, during=None):
        self.steps = list(steps)
        self.sent = 0
        self.during = during
        self.seen = []
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **_kwargs):
        self.sent += 1
        if self.during is not None:
            self.seen.append(self.during())
        step = self.steps.pop(0) if self.steps else GatewayError(500)
        if isinstance(step, BaseException):
            raise step
        usage = SimpleNamespace(
            input_tokens=100, output_tokens=20,
            input_tokens_details=SimpleNamespace(cached_tokens=0))
        output = []
        # CHANGED (2026-10-03, hotfix, verifier round 1): a step can also be
        # a list of (tool name, arguments) calls.
        calls = (step if isinstance(step, list)
                 else [(qx.FIND_TOOL, step)] if step else [])
        for number, (name, arguments) in enumerate(calls):
            output.append(SimpleNamespace(
                type="function_call", name=name,
                arguments=json.dumps(arguments),
                call_id=f"call_{self.sent}_{number}",
                id=f"fc_{self.sent}_{number}", status="completed"))
        return SimpleNamespace(id=f"resp_{self.sent}", status="completed",
                               incomplete_details=None, output=output,
                               output_text="" if output else "No find.",
                               usage=usage)


def real_runner(client):
    """The patches that make build_runner use ``client`` and the Responses
    transport. Every other part of the runner is real."""
    return [mock.patch.object(readiness_chat.wb_auth, "company_client",
                              lambda: client),
            mock.patch.object(readiness_chat.wb_auth, "company_model",
                              lambda: "invented-model"),
            mock.patch.dict(os.environ, {"MAIFACTORY_API": "responses",
                                         "MAIFACTORY_STATE": "server"})]


class FindCase(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.build = geo.write_geo_payload(self)
        self.work = qx._harmonization_root(self.root.resolve())
        self.path = qx.find_path(self.work, "GEO", self.build.revision)

    def rows(self, agent=qx.FIND_AGENT):
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return [row for row in rows if row["agent"] == agent]

    def closing_factory(self, holder, requests, closing):
        def build(_provider, system, tools, dispatch, *, observer=None):
            runner = ClosingFindRunner(system, tools, dispatch, observer,
                                       requests, closing=closing,
                                       path=self.path)
            holder.append(runner)
            return runner
        return build

    def with_real_runner(self, client, **options):
        patches = real_runner(client)
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return qx.find_or_load(self.root, self.build, section="GEO", **options)


# ---------------------------------------------------------------------------
# 1. the find and the read save at acceptance
# ---------------------------------------------------------------------------


class TheFindIsSavedAtAcceptanceTests(FindCase):
    def test_a_500_or_a_timeout_after_the_acceptance_keeps_the_find(self):
        for closing, words in ((GatewayError(500), "the gateway gave HTTP 500."),
                               (APITimeoutError("hung"),
                                "the gateway gave a timeout.")):
            with self.subTest(closing=type(closing).__name__):
                if self.path.exists():
                    self.path.unlink()
                runners, lines = [], []
                find = qx.find_or_load(
                    self.root, self.build, section="GEO",
                    runner_factory=self.closing_factory(
                        runners, [submit(geo.good_find())], closing),
                    say=lines.append)
                self.assertEqual(geo.good_find(), find)
                # The file existed before the closing request went.
                self.assertTrue(runners[0].saved_before)
                record = json.loads(self.path.read_text())
                self.assertEqual(geo.good_find(), record["find"])
                self.assertEqual([qx.SAVED_THEN_FAILED.format(
                    what="GEO find", problem=words)], lines)
        # Both requests of each find have their row.
        self.assertEqual(4, len(self.rows()))

    def test_an_audit_failure_after_the_acceptance_keeps_the_find(self):
        # The real runner: the row of the accepting request cannot be
        # written, so run() finds the audit incomplete.
        client = FakeGateway([geo.good_find()])
        lines = []
        real = section_session.ValueFreeRequestLog.__call__

        def broken(log, record):
            if log.agent == qx.FIND_AGENT:
                raise OSError("disk full")
            return real(log, record)

        with mock.patch.object(section_session.ValueFreeRequestLog,
                               "__call__", broken):
            find = self.with_real_runner(client, say=lines.append)
        self.assertEqual(geo.good_find(), find)
        self.assertEqual(geo.good_find(),
                         json.loads(self.path.read_text())["find"])
        self.assertEqual([qx.SAVED_THEN_FAILED.format(
            what="GEO find",
            problem=qx.SectionFindSession.TEXTS["audit"])], lines)
        self.assertEqual(1, client.sent)

    def test_the_real_runner_sends_no_request_after_the_acceptance(self):
        # The stop hook ends the turn at the acceptance. A second request
        # would fail with HTTP 500, and it never goes.
        client = FakeGateway([geo.good_find(), GatewayError(500)])
        lines = []
        find = self.with_real_runner(client, say=lines.append)
        self.assertEqual(geo.good_find(), find)
        self.assertEqual(1, client.sent)
        self.assertTrue(self.path.exists())
        self.assertEqual([], lines)
        self.assertEqual(1, len(self.rows()))

    def test_a_find_with_no_acceptance_saves_nothing(self):
        bad = geo.good_find()
        bad["shortlist"]["urban"]["columns"] = [VALUE_SENTINEL]
        for closing in (None, GatewayError(500)):
            with self.subTest(closing=closing):
                runners = []
                factory = (geo.factory(runners, [submit(bad), submit(bad)])
                           if closing is None else self.closing_factory(
                               runners, [submit(bad), submit(bad)], closing))
                with self.assertRaises(Exception):
                    qx.find_or_load(self.root, self.build, section="GEO",
                                    runner_factory=factory,
                                    say=lambda text: self.fail(text))
                self.assertFalse(self.path.exists())

    def test_a_saved_find_is_loaded_with_no_request(self):
        qx.find_or_load(self.root, self.build, section="GEO",
                        runner_factory=self.closing_factory(
                            [], [submit(geo.good_find())], GatewayError(500)),
                        say=lambda text: None)
        again = qx.find_or_load(
            self.root, self.build, section="GEO",
            runner_factory=mock.Mock(side_effect=AssertionError("paid")))
        self.assertEqual(geo.good_find(), again)


class TheExtractIsSavedAtAcceptanceTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.work = self.root / "Work" / "harmonization"
        folder = self.root / "payload"
        folder.mkdir()
        (folder / "shared.json").write_text(json.dumps(self.shared))
        (folder / "task.json").write_text(json.dumps(self.task))
        self.payload = SimpleNamespace(
            revision="c" * 64, shared_path=folder / "shared.json",
            task_paths={"lstatus": folder / "task.json"})
        self.path = qx.extract_path(self.work, self.payload.revision)
        patch = mock.patch.object(qx, "_harmonization_root",
                                  return_value=self.work)
        patch.start()
        self.addCleanup(patch.stop)

    def factory(self, runners, submissions, closing):
        def build(_provider, _system, _tools, dispatch, *, observer=None):
            runner = ClosingReadRunner(dispatch, observer, submissions,
                                       closing=closing, path=self.path)
            runners.append(runner)
            return runner
        return build

    def test_a_500_after_the_acceptance_keeps_the_extract(self):
        runners, lines = [], []
        extract = qx.read_or_load(
            self.root, self.payload, say=lines.append,
            runner_factory=self.factory(
                runners, [extract_tests.good_extract()], GatewayError(500)))
        self.assertEqual(extract_tests.good_extract(), extract)
        self.assertTrue(runners[0].saved_before)
        self.assertEqual(extract_tests.good_extract(),
                         json.loads(self.path.read_text())["extract"])
        self.assertEqual([qx.SAVED_THEN_FAILED.format(
            what="questionnaire extract",
            problem="the gateway gave HTTP 500.")], lines)

    def test_an_extract_with_no_acceptance_saves_nothing(self):
        bad = extract_tests.good_extract("other-form")
        with self.assertRaises(GatewayError) as raised:
            qx.read_or_load(self.root, self.payload,
                            say=lambda text: self.fail(text),
                            runner_factory=self.factory(
                                [], [bad], GatewayError(500)))
        self.assertFalse(self.path.exists())
        # The bad extract cites the unknown document twice (the question and
        # the labor universe).
        self.assertEqual(
            "1 submission in 2 requests, the last with 2 errors "
            "(unknown document id)", raised.exception.failure_reason)


# ---------------------------------------------------------------------------
# 4. the reason of a failed find
# ---------------------------------------------------------------------------


class TheReasonOfAFailedFindTests(FindCase):
    def failed(self, requests):
        with self.assertRaises(section_session.SectionSessionError) as raised:
            qx.find_or_load(self.root, self.build, section="GEO",
                            runner_factory=geo.factory([], requests))
        self.assertFalse(self.path.exists())
        return qx.failure_reason(raised.exception)

    def test_no_submission(self):
        self.assertEqual("the agent sent no submission in 1 request",
                         self.failed([[]]))

    def test_refused_submissions_name_the_count_and_the_codes(self):
        bad = geo.good_find()
        bad["shortlist"]["urban"]["columns"] = [VALUE_SENTINEL]
        bad["questions"][1]["page"] = 9
        reason = self.failed([submit(bad), submit(bad)])
        self.assertEqual("2 submissions in 2 requests, the last with 2 errors "
                         "(page outside 1-2, unknown column)", reason)
        self.assertNotIn(VALUE_SENTINEL, reason)

    def test_the_stop_after_three_requests_with_no_progress(self):
        # CHANGED (2026-10-03, hotfix, verifier round 1): the reason of a
        # stall stop with no submission is "stopped: N requests with no
        # progress, no submission" (it was "the agent sent no submission in
        # 3 requests; it stopped after 3 requests with no progress"). The
        # brief, item 6, from the owner's GHA log: "the reason line of item
        # 4 says 'stopped: N requests with no progress, no submission'".
        # Owner, 2026-10-03: "I think it didnt even make an effort". This
        # runner has no queue_note, so no last chance goes, and the find
        # still stops after 3 requests.
        stalled = [[("unknown_find_tool", {})]] * 4
        runners = []
        with self.assertRaises(section_session.SectionSessionError) as raised:
            qx.find_or_load(self.root, self.build, section="GEO",
                            runner_factory=geo.factory(runners, stalled))
        self.assertEqual(3, runners[0].requests)
        self.assertEqual(
            "stopped: 3 requests with no progress, no submission",
            qx.failure_reason(raised.exception))

    def test_another_error_gives_its_session_text_or_its_type(self):
        self.assertEqual("The find has no shortlist", qx.failure_reason(
            section_session.SectionSessionError("The find has no shortlist.")))
        self.assertEqual("the find stopped with KeyError",
                         qx.failure_reason(KeyError(VALUE_SENTINEL)))


class TheReasonOnTheScreenTests(unittest.TestCase):
    def setUp(self):
        self.case = geo_run.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def run_with(self, calls):
        script = geo_run.Script()
        script.find_calls = calls
        # CHANGED (2026-10-27, check audit): the failed find asks the retry
        # question at once, and Enter ("") skips it. The answers were "yes",
        # "k", "k". Owner, 2026-10-26: "Stop being so anal".
        code, lines = self.case.front_door(script, "yes", "", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        issue = json.loads((self.case.current("urban") / "proposal.json")
                           .read_text())["limitations"][0]["issue"]
        return lines, text, issue

    def test_no_submission_gives_the_dim_line_and_the_card_reason(self):
        lines, text, issue = self.run_with(lambda opening: [])
        reason = "the agent sent no submission in 1 request"
        # CHANGED (2026-10-27, check audit): the reason line comes under the
        # lead line of the retry question, before the question, so the
        # person decides with it. After Enter, the flag line of the
        # unresolved cards follows with no second reason line. The test
        # asserted that the reason line came after that flag line. Owner,
        # 2026-10-26: "Stop being so anal".
        lead = text.index(section_run.FIND_AGAIN_LEAD.format(agent="GEO"))
        flag = text.index("The GEO find gave no valid result. Its variables "
                          "get unresolved cards.")
        self.assertIn(f"  Reason: {reason}.", lines)
        self.assertLess(lead, text.index(f"Reason: {reason}."))
        self.assertLess(text.index(f"Reason: {reason}."), flag)
        self.assertEqual(1, text.count(f"Reason: {reason}."))
        self.assertEqual(f"The GEO find gave no valid result: {reason}.", issue)

    def test_refused_submissions_give_the_count_and_the_codes(self):
        def bad(opening):
            find = geo.good_find(opening["questionnaires"][0]["document_id"])
            find["shortlist"]["urban"]["columns"] = [VALUE_SENTINEL]
            return [("submit_section_find", find)] * 2

        lines, text, issue = self.run_with(bad)
        reason = ("2 submissions in 1 request, the last with 1 error "
                  "(unknown column)")
        self.assertIn(f"  Reason: {reason}.", lines)
        self.assertEqual(f"The GEO find gave no valid result: {reason}.", issue)
        self.assertNotIn(VALUE_SENTINEL, text)
        self.assertNotIn(VALUE_SENTINEL, issue)

    def test_a_valid_find_gives_no_reason_line(self):
        script = geo_run.Script()
        code, lines = self.case.front_door(script, *geo_run.SectionRunTests.FULL)
        self.assertEqual(0, code)
        self.assertFalse(any("Reason:" in line for line in lines))


# ---------------------------------------------------------------------------
# 2. [s] starts no find
# ---------------------------------------------------------------------------


class TheSKeyStartsNoFindTests(unittest.TestCase):
    def setUp(self):
        self.case = geo_run.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def kinds(self, script):
        return [item.get("kind") for item in script.sessions]

    def test_s_with_a_held_find_uses_it(self):
        script = geo_run.Script()
        code, lines = self.case.front_door(script, "yes", "s", NOTE, "a", "a")
        text = "\n".join(lines)
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, and the scripted agent calls request_change, so a question
        # session comes before the change session. The kinds hold one more
        # conversation, and the test reads the change session
        # (geo_run.change_talks). It read self.case.talks(script)[0].
        # CHANGED (2026-10-27, the card agent): one session again, so the
        # kinds hold one conversation. Owner, 2026-10-26: "Yes please".
        self.assertEqual(0, code, text)
        self.assertEqual(["section_find_task", "section_fill_task",
                          "card_conversation_task"],
                         self.kinds(script))
        talk = geo_run.change_talks(script)[0]["opening"]
        self.assertEqual(["Q10"], [item["id"] for item in
                                   talk["evidence"]["questions"]])
        self.assertNotIn(section_run.NO_SAVED_FIND.format(agent="GEO"), text)

    def test_s_after_a_restart_uses_the_saved_find(self):
        # The first run stops at the first card (end of input).
        first = geo_run.Script()
        code, lines = self.case.front_door(first, "yes")
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        self.assertEqual(["section_find_task", "section_fill_task"],
                         self.kinds(first))
        # A new run: the find is not held, and the saved find loads with no
        # request.
        second = geo_run.Script()
        code, lines = self.case.front_door(second, "yes", "s", NOTE, "a", "a")
        text = "\n".join(lines)
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, and the scripted agent calls request_change, so a question
        # session comes before the change session. The kinds hold one more
        # conversation, and the test reads the change session
        # (geo_run.change_talks). It read self.case.talks(script)[0].
        # CHANGED (2026-10-27, the card agent): one session again, so the
        # kinds hold one conversation. Owner, 2026-10-26: "Yes please".
        self.assertEqual(0, code, text)
        self.assertEqual(["card_conversation_task"], self.kinds(second))
        talk = geo_run.change_talks(second)[0]["opening"]
        self.assertEqual(["Q10"], [item["id"] for item in
                                   talk["evidence"]["questions"]])
        self.assertNotIn(section_run.NO_SAVED_FIND.format(agent="GEO"), text)

    def test_s_with_no_saved_find_sends_no_find_request(self):
        # The other direction: no find is held or saved, so [s] talks from
        # the card. The opening has no question and the card's columns.
        script = geo_run.Script()
        script.find_calls = lambda opening: [("submit_section_find", {
            "questions": [], "shortlist": {}})]
        # CHANGED (2026-10-27, the card agent): the find_failed card is an
        # unresolved card, so [s] starts the resolve turn at once, and no
        # message is typed: one conversation. The test typed NOTE and
        # asserted two conversations. The checks of the evidence are as
        # before. Owner, 2026-10-26: "Yes please" (on an unresolved card [s]
        # resolves it).
        # CHANGED (2026-10-27, check audit): Enter ("") skips the retry
        # question of the failed find. Owner, 2026-10-26: "Stop being so
        # anal".
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. The checks are
        # as before. Owner, 2026-11-12: "it doesnt let me ask a question...
        # it just auto-prompts for me".
        code, lines = self.case.front_door(script, "yes", "", "s", "", "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["section_find_task", "card_conversation_task"],
                         self.kinds(script))
        self.assertIn(section_run.NO_SAVED_FIND.format(agent="GEO"), lines)
        evidence = geo_run.change_talks(script)[0]["opening"]["evidence"]
        self.assertEqual([], evidence["questions"])
        self.assertEqual({"subnatid1": {"columns": [], "question_ids": []}},
                         evidence["shortlist"])

    def test_s_with_a_note_and_no_saved_find_fills_from_the_card(self):
        # A card that keeps the note: [s] asks for a note, then one small
        # fill runs. The patch makes the find_failed card keep the note.
        # The fill gets the card find: no question and no find request.
        script = geo_run.Script()
        script.find_calls = lambda opening: [("submit_section_find", {
            "questions": [], "shortlist": {}})]
        # CHANGED (2026-10-27, check audit): Enter ("") skips the retry
        # question of the failed find. Owner, 2026-10-26: "Stop being so
        # anal".
        with mock.patch.object(section_run, "_TALK_FROM", (None,)):
            code, lines = self.case.front_door(script, "yes", "", "s", NOTE,
                                               "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["section_find_task", "section_fill_task"],
                         self.kinds(script))
        self.assertIn(section_run.NO_SAVED_FIND.format(agent="GEO"), lines)
        fill = self.case.fills(script)[0]["opening"]
        self.assertEqual(NOTE, fill["human_review_feedback"])
        self.assertEqual([], fill["evidence"]["questions"])
        self.assertEqual({"subnatid1": {"columns": [], "question_ids": []}},
                         fill["evidence"]["shortlist"])
        self.assertIn("Revised subnatid1 proposal received", text)

    def test_card_find_keeps_the_card_columns_of_the_dataset(self):
        shared = {"columns": [{"variable": "Region"}, {"variable": "hhid"}]}
        proposal = {"sources": [{"id": "Region"}, {"id": VALUE_SENTINEL},
                                {"id": "Region"}, {"id": "hhid"}]}
        self.assertEqual(
            {"questions": [], "shortlist": {"subnatid1": {
                "columns": ["Region", "hhid"], "question_ids": []}}},
            card_conversation.card_find("subnatid1", proposal, shared))
        self.assertEqual([], card_conversation.card_find(
            "subnatid1", None, shared)["shortlist"]["subnatid1"]["columns"])


class TheLookUpWordsTests(followups.GeoTalkCase):
    # CHANGED (2026-10-08, no word triggers): the class tested the look-up
    # words of the hotfix ("check" and "find" are no look-up words). The
    # owner removed the word rule: "Agree let th emodel judge by meaning not
    # word rules. please no word triggers...". Each test says what it
    # asserted before.

    def test_no_word_asks_for_a_look_up(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_check_and_find_ask_for_no_look_up. It asserted asks_lookup
        # False for four messages with check or find, True for three
        # messages with a look-up word, and that LOOKUP_WORDS held no check
        # and no find. (C) asks_lookup and LOOKUP_WORDS are gone.
        self.assertFalse(hasattr(card_conversation, "asks_lookup"))
        self.assertFalse(hasattr(card_conversation, "LOOKUP_WORDS"))

    def test_check_the_codes_and_search_both_offer_the_document_tools(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_check_the_codes_offers_no_document_tool_and_search_does. It
        # asserted that "check the codes" offered no document tool and that
        # "search the questionnaire" did. (W) Both messages offer them now,
        # and (C) the agent that reads nothing makes no document call.
        script = followups.CutScript()
        script.talk_with = lambda opening, first: []
        code, lines, text = self.run_geo(
            script, "yes", "s", "check the codes", "search the questionnaire",
            "", "a", "a")
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        offered = talk["offered"]
        self.assertEqual(2, len(offered))
        for name in followups.DOCUMENTS:
            self.assertIn(name, offered[0])
            self.assertIn(name, offered[1])
        self.assertEqual([], talk["replies"])


# ---------------------------------------------------------------------------
# 3. the wait line
# ---------------------------------------------------------------------------


class TheWaitLineTests(FindCase):
    def screen(self):
        lines = []
        return plan_page.Screen(say=lines.append), lines

    def test_the_line_shows_the_request_and_updates_the_time(self):
        screen, _lines = self.screen()
        live = run_common._LiveLine(screen, label="GEO")
        clock = [1000.0]
        with mock.patch.object(run_common.time, "monotonic",
                               lambda: clock[0]):
            live.step("find", "checking the find result")
            live.tell(waiting=2)
            self.assertIn("waiting for the gateway, request 2, 0:00",
                          live.parts())
            clock[0] += 65
            # The timer of the styled line calls text() each second.
            self.assertIn("waiting for the gateway, request 2, 1:05",
                          live.parts())
            self.assertIn("waiting for the gateway, request 2, 1:05",
                          live.text())
            live.tell(waiting=0)
            self.assertIn("checking the find result", live.parts())
            self.assertFalse(any("waiting for the gateway" in part
                                 for part in live.parts()))

    def test_the_plain_line_prints_the_wait_once_with_no_time(self):
        import io  # noqa: PLC0415

        stream = io.StringIO()
        screen = plan_page.Screen(stream=stream, plain=True,
                                  clock=lambda: "12:00:00")
        live = run_common._LiveLine(screen, label="GEO")
        live.step("find", "waiting for the model")
        live.tell(waiting=1)
        live.tell(tokens=10)
        live.tell(waiting=0)
        # One line per change: the wait line has no wait time (the last
        # time is the clock of the step), and the end of the wait prints
        # the action again.
        self.assertEqual([
            "12:00:00 GEO, find, waiting for the model, 0:00",
            "12:00:00 GEO, find, waiting for the gateway, request 1, 0:00",
            "12:00:00 GEO, find, waiting for the model, 0:00, 10 tokens",
        ], stream.getvalue().splitlines())

    def test_a_find_request_in_flight_shows_the_wait_line(self):
        screen, _lines = self.screen()
        live = run_common._LiveLine(screen, label="GEO")
        live.step("find", "waiting for the model")
        bad = geo.good_find()
        bad["shortlist"]["urban"]["columns"] = [VALUE_SENTINEL]
        client = FakeGateway([bad, geo.good_find()],
                             during=lambda: live._action_text())
        self.with_real_runner(client, status=live.tell,
                              say=lambda text: self.fail(text))
        self.assertEqual(2, client.sent)
        self.assertEqual(["waiting for the gateway, request 1, 0:00",
                          "waiting for the gateway, request 2, 0:00"],
                         client.seen)
        # The other direction: after the last answer, no wait line.
        self.assertIsNone(live.waiting)
        self.assertEqual("checking the find result", live._action_text())

    def test_the_fill_session_and_the_conversation_set_the_hook(self):
        heard = []

        class HookRunner(geo.BatchRunner):
            def set_wait_hook(self, hook):
                heard.append(hook)
                return True

        def factory(_provider, system, tools, dispatch, *, observer=None):
            return HookRunner(system, tools, dispatch, observer, [])

        told = []
        inputs = section_session.fill_inputs(self.root, self.build,
                                             section="GEO", names=["urban"])
        section_session.SectionFillSession(
            shared_payload=inputs.shared, task_payloads=inputs.tasks,
            questionnaire_paths=inputs.questionnaire_paths,
            categorical_profiles=inputs.categorical, find=geo.good_find(),
            variables=["urban"],
            attempt_roots={"urban": self.work / "attempt-urban"},
            request_log_path=inputs.log_path, batch_id="batch",
            output_root=self.work, runner_factory=factory,
            status=lambda **fields: told.append(fields))
        self.assertEqual(1, len(heard))
        # CHANGED (2026-10-08, s-start-speed): the build of the session
        # tells its start steps first (section_session.build_signed_in), so
        # the status heard three steps before the hook. The test asserted
        # the whole list; it now asserts the three steps, then the same two
        # wait calls of the hook.
        self.assertEqual([{"phase": section_session.PREPARING_SESSION},
                          {"phase": section_session.SIGNING_IN},
                          {"phase": section_session.PREPARING_REQUEST}], told)
        told.clear()
        heard[0](4)
        heard[0](0)
        self.assertEqual([{"waiting": 4}, {"waiting": 0}], told)


# ---------------------------------------------------------------------------
# 5. the refill from a saved find (verifier round 1, brief item 1b)
# ---------------------------------------------------------------------------


FAILED_FIND = staticmethod(lambda opening: [("submit_section_find", {
    "questions": [], "shortlist": {}})])


class TheRefillFromASavedFindTests(unittest.TestCase):
    """Brief item 1b: "When the find of an agent is held or its file loads,
    the variables whose current card is find_failed and undecided get their
    fill in the pre-pass of the next run (free find, paid fill as normal),
    and the cards change. With no saved find, nothing changes and no paid
    request starts." Owner, 2026-10-03: "so its weird because find worked?
    and it still didnt save"."""

    def setUp(self):
        self.case = geo_run.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def kinds(self, script):
        return [item.get("kind") for item in script.sessions]

    def origin(self, variable):
        return json.loads((self.case.current(variable) / "task.json")
                          .read_text()).get("origin")

    def failed_first_run(self, *answers):
        first = geo_run.Script()
        first.find_calls = FAILED_FIND
        code, lines = self.case.front_door(first, "yes", *answers)
        self.assertEqual(["section_find_task"], self.kinds(first))
        self.assertEqual("find_failed", self.origin("subnatid1"))
        self.assertEqual("find_failed", self.origin("urban"))

    def save_a_find(self):
        """A find that works is saved for the current payload, as a later
        find saves it."""
        good = geo_run.Script()
        qx.find_or_load(self.case.survey, self.case.payload(), section="GEO",
                        runner_factory=good.factory, say=lambda text: None)
        self.assertEqual(["section_find_task"], self.kinds(good))

    def test_a_saved_find_refills_the_find_failed_cards(self):
        self.failed_first_run()
        self.save_a_find()
        second = geo_run.Script()
        code, lines = self.case.front_door(second, "yes", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # No find request: the find loads for free. One fill for both.
        self.assertEqual(["section_fill_task"], self.kinds(second))
        fill = self.case.fills(second)[0]["opening"]
        self.assertEqual(["subnatid1", "urban"], sorted(
            task["variable"] for task in fill["tasks"]["variables"]))
        # The cards changed: both are model cards now, and approved.
        self.assertIsNone(self.origin("subnatid1"))
        self.assertIsNone(self.origin("urban"))
        self.assertIn("GEO: 2 approved", text)

    def test_no_saved_find_runs_the_find_again_with_no_question(self):
        # CHANGED (2026-10-27, from the comparison to the run): this test was
        # test_no_saved_find_starts_no_request. It asserted that a rerun
        # with no saved find sent nothing, because the answer "k" at the
        # retry question skipped the retry. The retry asks no question now:
        # the owner's answer of 2026-10-26 is that the one yes at the start
        # of the run covers it. So the find runs again (billable), its fill
        # follows, and the cards change.
        self.failed_first_run()
        second = geo_run.Script()
        code, lines = self.case.front_door(second, "yes", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["section_find_task", "section_fill_task"], self.kinds(second))
        self.assertNotIn("Type yes to run these finds again", text)
        self.assertIsNone(self.origin("subnatid1"))
        self.assertIsNone(self.origin("urban"))

    def test_a_skipped_find_failed_card_is_not_refilled(self):
        # A decided card is not refilled: [k] skips both cards.
        # CHANGED (2026-10-27, check audit): Enter ("") skips the retry
        # question of the failed find first. Owner, 2026-10-26: "Stop being
        # so anal".
        self.failed_first_run("", "k", "k")
        self.save_a_find()
        second = geo_run.Script()
        code, lines = self.case.front_door(second, "yes")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], self.kinds(second))
        self.assertEqual("find_failed", self.origin("subnatid1"))
        self.assertEqual("find_failed", self.origin("urban"))

    def test_model_cards_with_a_saved_find_get_no_new_fill(self):
        # Correct work does not change: a rerun of model cards with a saved
        # find sends no find and no fill.
        first = geo_run.Script()
        code, lines = self.case.front_door(first, "yes")
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        second = geo_run.Script()
        code, lines = self.case.front_door(second, "yes", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], self.kinds(second))

    def test_the_card_text_names_what_a_rerun_does(self):
        # Verifier round 1, item 6: the needed line of a find_failed card
        # must be true. A rerun runs no find; it fills from a saved find.
        self.failed_first_run()
        proposal = json.loads((self.case.current("urban") / "proposal.json")
                              .read_text())
        needed = proposal["limitations"][0]["needed_evidence"]
        self.assertEqual(section_run._NEEDED["find_failed"], needed)
        self.assertNotIn("Run the command again", needed)
        # CHANGED (2026-10-03, retry question): the assertion was "A valid
        # find result. A rerun fills this card when a find is saved." With no
        # saved find, a rerun now asks to run the find again. Owner,
        # 2026-10-03, to the question "should a run ask 'The DEM find
        # failed. Run it again? (billable)' at the start?": "yes". The test
        # still asserts the full text, so it is not weaker.
        self.assertEqual("A valid find result. A rerun loads a saved find or "
                         "asks to run it again.", needed)


# ---------------------------------------------------------------------------
# 6. the slow check of a codebook find (verifier round 1, brief item 1c)
# ---------------------------------------------------------------------------


class TheFoldOnceTests(unittest.TestCase):
    """The check of the cited rows and the questionnaire log fold a text
    once. Before, each cited item folded the whole shown text (the check)
    or built and folded the whole text of the file (the log) again."""

    def provider(self):
        provider = section_session.QuestionnaireToolProvider.__new__(
            section_session.QuestionnaireToolProvider)
        provider._shown = {}
        provider._shown_folded = {}
        provider._reads = {}
        provider._page_reads = {}
        provider.pages_seen = set()
        provider.whole_read_chars = 0
        return provider

    def counted(self, minimum):
        real = section_session.document_text.fold_tight
        calls = []

        def fold(value):
            if isinstance(value, str) and len(value) >= minimum:
                calls.append(len(value))
            return real(value)

        return calls, mock.patch.object(section_session.document_text,
                                        "fold_tight", fold)

    def test_the_shown_text_is_folded_once_for_many_items(self):
        provider = self.provider()
        rows = "\n".join(f"[Codes row {n}] Variable: v{n:05d} | Label: "
                         f"Invented label {n}" for n in range(2000))
        provider._show("book", rows)
        calls, patch = self.counted(len(rows))
        with patch:
            for n in range(500):
                self.assertTrue(provider.seen_in_file("book", f"v{n:05d}"))
            self.assertFalse(provider.seen_in_file("book", "v99999"))
        self.assertEqual(1, len(calls))
        # The other direction: a new shown text is folded again, so a row
        # that only the new text holds counts as seen.
        provider._show("book", "[Codes row 9] Variable: newname | Label: x")
        with patch:
            self.assertTrue(provider.seen_in_file("book", "newname"))
        self.assertEqual(2, len(calls))
        # A lost chain forgets the shown text and its fold.
        provider.forget_reads()
        self.assertFalse(provider.seen_in_file("book", "v00001"))

    def test_the_log_reads_and_folds_each_cited_page_once(self):
        import questionnaire_log  # noqa: PLC0415

        text = "\n".join(f"[Codes row {n}] Variable: v{n:05d} | Label: "
                         f"Invented label {n}" for n in range(3000))
        asked = []

        def page_text(document_id, page):
            asked.append((document_id, page))
            return text

        items = [{"name": f"v{n:05d}", "label": f"Invented label {n}",
                  "codes": [], "document_id": "book", "page": 1,
                  "sheet": "Codes"} for n in range(400)]
        items.append(dict(items[0], name="absent", label="Not in the book"))
        manifest = {"files": [{"id": "book", "ref": "Doc/Technical/book.xlsx",
                               "sha256": "b" * 64, "size": 1}],
                    "documents": []}
        heard = []
        lines = questionnaire_log.lines_for(
            {"questions": [], "layout_variables": items}, manifest,
            page_text, source="find:GEO", payload_revision="a" * 64,
            pdf_ids=[], progress=lambda number, total: heard.append(
                (number, total)))
        self.assertEqual([("book", 1)], asked)
        self.assertEqual(401, len(lines))
        self.assertEqual((1, 401), heard[0])
        self.assertEqual((401, 401), heard[-1])
        # The grounding is the same as the grounding of each item alone.
        expected = [questionnaire_log.grounding(item, text, pdf=False,
                                                kind="layout")
                    for item in items]
        self.assertEqual(expected, [line["grounding"] for line in lines])
        self.assertEqual("verified", lines[0]["grounding"])
        self.assertEqual("unverified", lines[-1]["grounding"])

    def test_the_file_text_is_built_once(self):
        provider = self.provider()
        built = []

        class Rows:
            problem = None

            @property
            def rows(self):
                built.append(1)
                return [SimpleNamespace(line=lambda: "[row 1] a")]

        provider._rows = {"book": Rows()}
        provider._files = {"book": Path("book.xlsx")}
        provider._file_texts = {}
        for _ in range(50):
            self.assertEqual("[row 1] a", provider.file_text("book"))
        self.assertEqual(1, len(built))


class TheItemLineTests(FindCase):
    """The live line of a long check: "checking the find result: item N of
    M". Owner, 2026-10-03: "its been checking the find result for 10
    minutes now.. whsts goin gon"."""

    def told_actions(self, clock_step):
        told = []
        clock = [0.0]

        def monotonic():
            clock[0] += clock_step
            return clock[0]

        session = SimpleNamespace(TEXTS=qx.SectionFindSession.TEXTS,
                                  _tell=lambda **fields: told.append(
                                      fields.get("action")))
        with mock.patch.object(qx.time, "monotonic", monotonic):
            line = qx.QuestionnaireReadSession._item_line(
                session, session.TEXTS["checking"])
            for number in range(1, 6):
                line(number, 5)
        return told

    def test_a_slow_check_names_the_item(self):
        # Each item takes 0.6 seconds: the line shows every second.
        self.assertEqual(["checking the find result: item 2 of 5",
                          "checking the find result: item 4 of 5"],
                         self.told_actions(0.6))

    def test_a_fast_check_prints_nothing_new(self):
        self.assertEqual([], self.told_actions(0.001))

    def test_the_seen_check_and_the_log_use_the_line(self):
        # The seen check and the log step tell the item line when they are
        # slow. The patched clock makes each step take 2 seconds.
        told = []
        clock = [0.0]

        def monotonic():
            clock[0] += 2.0
            return clock[0]

        session = qx.SectionFindSession.__new__(qx.SectionFindSession)
        session.TEXTS = qx.SectionFindSession.TEXTS
        session.new_document = True
        session.attached = frozenset()
        session.page_counts = {"book": 1}
        session.status = lambda **fields: told.append(fields.get("action"))
        provider = TheFoldOnceTests.provider(self)
        provider.is_pdf = lambda document_id: False
        provider._show("book", "[row 1] Variable: reg")
        session.provider = provider
        find = {"questions": [], "layout_variables": [
            {"name": "reg", "label": "Region", "codes": [],
             "document_id": "book", "page": 1, "sheet": None}] * 3}
        with mock.patch.object(qx.time, "monotonic", monotonic):
            self.assertEqual([], session._seen_errors(find))
        self.assertEqual(["checking the find result: item 1 of 3",
                          "checking the find result: item 2 of 3",
                          "checking the find result: item 3 of 3"], told)


# ---------------------------------------------------------------------------
# 7. the last chance before a stall stop (verifier round 1, brief item 6)
# ---------------------------------------------------------------------------


class NoteRunner(geo.BatchRunner):
    """BatchRunner with the queue_note hook of the real runner. ``notes``
    holds (request number, text) for each queued note."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.notes = []

    def queue_note(self, text):
        self.notes.append((self.requests, text))
        return True


def note_factory(holder, requests):
    def build(_provider, system, tools, dispatch, *, observer=None):
        runner = NoteRunner(system, tools, dispatch, observer, requests)
        holder.append(runner)
        return runner
    return build


STALL = [("unknown_find_tool", {})]


class TheLastChanceTests(FindCase):
    """Brief item 6: "When a find (or the LS read) is about to end for no
    progress and has no accepted submission, send one last request with the
    last-request notice". Owner, 2026-10-03: "I think it didnt even make an
    effort"."""

    NOTICE = qx.SectionFindSession.TEXTS["last_request"]

    def notice_rows(self):
        return [row["request_no"] for row in self.rows()
                if row.get("last_request_notice")]

    def test_a_stalled_find_gets_one_last_request_and_submits(self):
        runners = []
        find = qx.find_or_load(
            self.root, self.build, section="GEO",
            runner_factory=note_factory(runners, [
                STALL, STALL, STALL, submit(geo.good_find())]))
        self.assertEqual(geo.good_find(), find)
        self.assertTrue(self.path.exists())
        self.assertEqual(4, runners[0].requests)
        self.assertEqual([(3, self.NOTICE)], runners[0].notes)
        self.assertEqual([4], self.notice_rows())

    def test_no_submission_on_the_last_request_ends_the_find(self):
        runners = []
        with self.assertRaises(section_session.SectionSessionError) as raised:
            qx.find_or_load(self.root, self.build, section="GEO",
                            runner_factory=note_factory(
                                runners, [STALL] * 6))
        self.assertFalse(self.path.exists())
        self.assertEqual(4, runners[0].requests)
        self.assertEqual([(3, self.NOTICE)], runners[0].notes)
        self.assertEqual("stopped: 4 requests with no progress, no submission",
                         qx.failure_reason(raised.exception))

    def test_a_find_with_progress_gets_no_stall_notice(self):
        runners = []
        bad = geo.good_find()
        bad["shortlist"]["urban"]["columns"] = [VALUE_SENTINEL]
        find = qx.find_or_load(
            self.root, self.build, section="GEO",
            runner_factory=note_factory(runners, [
                submit(bad), STALL, submit(geo.good_find())]))
        self.assertEqual(geo.good_find(), find)
        self.assertEqual([], runners[0].notes)
        self.assertEqual([], self.notice_rows())

    def test_the_last_chance_comes_once(self):
        # The last request submits a find that needs a repair (progress),
        # then the find stalls again: it stops with no second notice.
        runners = []
        bad = geo.good_find()
        bad["shortlist"]["urban"]["columns"] = [VALUE_SENTINEL]
        with self.assertRaises(section_session.SectionSessionError):
            qx.find_or_load(self.root, self.build, section="GEO",
                            runner_factory=note_factory(runners, [
                                STALL, STALL, STALL, submit(bad),
                                STALL, STALL, STALL, STALL]))
        self.assertEqual([(3, self.NOTICE)], runners[0].notes)
        self.assertEqual(7, runners[0].requests)

    def test_the_lstatus_read_gets_the_last_chance_too(self):
        session = qx.QuestionnaireReadSession.__new__(
            qx.QuestionnaireReadSession)
        notes = []
        session.runner = SimpleNamespace(
            queue_note=lambda text: notes.append(text) or True)
        session.extract = None
        session.submissions = 0
        session._error_counts = []
        session.request_audit_failed = False
        session.observed_requests = 3
        session.consecutive_no_progress = 3
        session._last_chance = None
        session._chance_submissions = 0
        session._notice_request = None
        self.assertTrue(session.should_stop())
        session._queue_stall_notice({"status": "completed",
                                     "tool_calls": ["read"]})
        self.assertEqual([qx.QuestionnaireReadSession.TEXTS["last_request"]],
                         notes)
        self.assertFalse(session.should_stop())
        session.observed_requests = 4
        self.assertTrue(session.should_stop())


class TheGhaLogReplayTests(FindCase):
    """The free replay of the owner's GHA log with the real runner and a
    fake gateway: three read-only requests with no progress, then the
    notice, then a submission. The reads name a sheet that the codebook
    does not have, so each one is refused and makes no progress."""

    def test_three_reads_then_the_notice_then_the_find(self):
        import openpyxl  # noqa: PLC0415
        import document_access  # noqa: PLC0415

        book = openpyxl.Workbook()
        book.active.title = "Codes"
        book.active.append(["Variable", "Label"])
        book.active.append(["reg", "Invented region code"])
        technical = self.root / "Doc" / "Technical"
        technical.mkdir(parents=True, exist_ok=True)
        book.save(technical / "codebook.xlsx")
        document_access.clear_cache()
        self.addCleanup(document_access.clear_cache)
        shared, _tasks = __import__("payload_builder") \
            .load_verified_payload_records(self.build, list(geo.GEO))
        documents = document_access.document_set(self.root, shared)
        book_id = next(fact["document_id"] for fact in documents.facts
                       if fact["file"] == "codebook.xlsx")
        read = [(section_session.FILE_TOOL,
                 {"document_id": book_id, "sheet": "Household"})] * 4
        inputs = []

        class Gateway(FakeGateway):
            def create(self, **kwargs):
                inputs.append(json.dumps(kwargs.get("input"), default=str))
                return super().create(**kwargs)

        client = Gateway([read, read, read, geo.good_find(), GatewayError(500)])
        find = self.with_real_runner(client, say=lambda text: self.fail(text))
        self.assertEqual(geo.good_find(), find)
        self.assertEqual(4, client.sent)
        self.assertTrue(self.path.exists())
        notice = qx.SectionFindSession.TEXTS["last_request"]
        self.assertEqual([False, False, False, True],
                         [notice in text for text in inputs])
        rows = self.rows()
        self.assertEqual([1, 2, 3, 4], [row["request_no"] for row in rows])
        self.assertEqual([4], [row["request_no"] for row in rows
                               if row.get("last_request_notice")])


# ---------------------------------------------------------------------------
# 8. each request has its own server retry (the CORRECTION of the brief)
# ---------------------------------------------------------------------------


class TheRetryOfEachRequestTests(FindCase):
    """The brief: "give each request its own server retry (one retry per
    request, inside the request ceiling) in place of one retry per
    session"."""

    def test_a_500_at_two_requests_of_one_find_keeps_the_find(self):
        bad = geo.good_find()
        bad["shortlist"]["urban"]["columns"] = [VALUE_SENTINEL]
        client = FakeGateway([GatewayError(500), bad, GatewayError(500),
                              geo.good_find()])
        find = self.with_real_runner(client, say=lambda text: self.fail(text))
        self.assertEqual(geo.good_find(), find)
        self.assertEqual(4, client.sent)
        self.assertTrue(self.path.exists())
        self.assertEqual([(1, "error"), (2, "completed"), (3, "error"),
                          (4, "completed")],
                         [(row["request_no"], row["status"])
                          for row in self.rows()])

    def test_two_500s_in_a_row_on_one_request_end_the_find(self):
        client = FakeGateway([GatewayError(500), GatewayError(500),
                              geo.good_find()])
        with self.assertRaises(GatewayError):
            self.with_real_runner(client, say=lambda text: self.fail(text))
        self.assertEqual(2, client.sent)
        self.assertFalse(self.path.exists())


class TheRetryAfterStalledRequestsTests(FindCase):
    """Added (2026-10-03, hotfix, verifier round 2). A request that gets an
    HTTP 500 after requests with no progress goes once more, and the retry
    of the last chance carries the notice again. Before, the error row
    counted as no progress, the stall stop came true, and the stop refused
    the retry. The owner's correction of 2026-10-03: "give each request its
    own server retry (one retry per request, inside the request ceiling)".
    The reads name a sheet that the codebook does not have, as in the GHA
    replay, so each one is refused and makes no progress."""

    NOTICE = qx.SectionFindSession.TEXTS["last_request"]

    def refused_reads(self):
        import openpyxl  # noqa: PLC0415
        import document_access  # noqa: PLC0415

        book = openpyxl.Workbook()
        book.active.title = "Codes"
        book.active.append(["Variable", "Label"])
        book.active.append(["reg", "Invented region code"])
        technical = self.root / "Doc" / "Technical"
        technical.mkdir(parents=True, exist_ok=True)
        book.save(technical / "codebook.xlsx")
        document_access.clear_cache()
        self.addCleanup(document_access.clear_cache)
        shared, _tasks = __import__("payload_builder") \
            .load_verified_payload_records(self.build, list(geo.GEO))
        documents = document_access.document_set(self.root, shared)
        book_id = next(fact["document_id"] for fact in documents.facts
                       if fact["file"] == "codebook.xlsx")
        return [(section_session.FILE_TOOL,
                 {"document_id": book_id, "sheet": "Household"})] * 4

    def gateway(self, steps):
        inputs = []

        class Gateway(FakeGateway):
            def create(self, **kwargs):
                inputs.append(json.dumps(kwargs.get("input"), default=str))
                return super().create(**kwargs)

        return Gateway(steps), inputs

    def statuses(self):
        return [(row["request_no"], row["status"]) for row in self.rows()]

    def test_a_500_on_the_last_chance_request_goes_once_more(self):
        read = self.refused_reads()
        client, inputs = self.gateway(
            [read, read, read, GatewayError(500), geo.good_find()])
        find = self.with_real_runner(client, say=lambda text: self.fail(text))
        self.assertEqual(geo.good_find(), find)
        self.assertEqual(5, client.sent)
        self.assertTrue(self.path.exists())
        # The retry sends the same body, so it carries the notice again.
        self.assertEqual([False, False, False, True, True],
                         [self.NOTICE in text for text in inputs])
        self.assertEqual([(1, "completed"), (2, "completed"),
                          (3, "completed"), (4, "error"), (5, "completed")],
                         self.statuses())
        self.assertEqual([4, 5], [row["request_no"] for row in self.rows()
                                  if row.get("last_request_notice")])
        self.assertFalse(any("server_retry" in row for row in self.rows()))

    def test_a_500_after_two_stalled_requests_goes_once_more(self):
        read = self.refused_reads()
        client, inputs = self.gateway(
            [read, read, GatewayError(500), geo.good_find()])
        find = self.with_real_runner(client, say=lambda text: self.fail(text))
        self.assertEqual(geo.good_find(), find)
        self.assertEqual(4, client.sent)
        self.assertTrue(self.path.exists())
        # The error row is not a request with no progress, so the find gets
        # no stall notice.
        self.assertFalse(any(self.NOTICE in text for text in inputs))
        self.assertEqual([(1, "completed"), (2, "completed"), (3, "error"),
                          (4, "completed")], self.statuses())

    def test_a_second_500_on_the_last_chance_request_ends_the_find(self):
        # The other direction: one retry is the count of each request.
        read = self.refused_reads()
        client, _inputs = self.gateway(
            [read, read, read, GatewayError(500), GatewayError(500),
             geo.good_find()])
        with self.assertRaises(GatewayError):
            self.with_real_runner(client, say=lambda text: self.fail(text))
        self.assertEqual(5, client.sent)
        self.assertFalse(self.path.exists())
        self.assertEqual([(1, "completed"), (2, "completed"),
                          (3, "completed"), (4, "error"), (5, "error")],
                         self.statuses())

    def test_a_retry_with_no_submission_ends_the_stalled_find(self):
        # The other direction: the retry is the last chance, not a new one.
        read = self.refused_reads()
        client, inputs = self.gateway(
            [read, read, read, GatewayError(500), read, geo.good_find()])
        with self.assertRaises(section_session.SectionSessionError) as raised:
            self.with_real_runner(client, say=lambda text: None)
        self.assertEqual(5, client.sent)
        self.assertFalse(self.path.exists())
        self.assertEqual([False, False, False, True, True],
                         [self.NOTICE in text for text in inputs])
        self.assertEqual("stopped: 4 requests with no progress, no submission",
                         qx.failure_reason(raised.exception))

    def test_an_error_with_no_retry_still_counts_as_no_progress(self):
        # The other direction, on the session: an error row with no retry
        # (no "server_retry") is a request with no progress, as before.
        session = qx.QuestionnaireReadSession.__new__(
            qx.QuestionnaireReadSession)
        session.runner = SimpleNamespace(queue_note=lambda text: True)
        session.extract = None
        session.submissions = 0
        session._error_counts = []
        session.request_audit_failed = False
        session.observed_requests = 2
        session.consecutive_no_progress = 2
        session._progress = session._stalled = False
        session._last_chance = None
        session._chance_submissions = 0
        session._notice_request = None
        session.status = None
        rows = []
        session.request_logger = rows.append
        retried = {**error_record(3, GatewayError(500)), "server_retry": True}
        session._observe_request(retried)
        self.assertEqual(2, session.consecutive_no_progress)
        self.assertFalse(session.should_stop())
        self.assertNotIn("server_retry", rows[-1])
        session._observe_request(error_record(4, GatewayError(500)))
        self.assertEqual(3, session.consecutive_no_progress)
        self.assertTrue(session.should_stop())

    def test_the_fill_does_not_count_a_retried_error(self):
        # The fill sessions use the same rule. The other direction is
        # test_section_session's test_three_consecutive_transport_failures_
        # stop_custom_dispatch: an error with no retry still counts.
        built, _holder, _draft = session_tests.SectionSessionCase.make_session(
            self, lambda _dispatch: None)
        for number, record in enumerate((
            {"status": "completed", "outcomes": ["malformed"]},
            {"status": "completed", "outcomes": ["cut_off"]},
            {"status": "error", "error_type": "InternalServerError",
             "server_retry": True},
        ), start=1):
            built._observe_request({"request_no": number, **record})
        self.assertEqual(2, built.consecutive_no_progress)
        self.assertFalse(built.should_stop())
        built._observe_request({"request_no": 4, "status": "error",
                                "error_type": "InternalServerError"})
        self.assertEqual(3, built.consecutive_no_progress)
        self.assertTrue(built.should_stop())


# ---------------------------------------------------------------------------
# 9. the request-log append tries the open again (brief item 1a)
# ---------------------------------------------------------------------------


class TheRequestLogRetryTests(unittest.TestCase):
    def setUp(self):
        import tempfile  # noqa: PLC0415

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.log = section_session.ValueFreeRequestLog(
            self.root / "request-log" / "log.jsonl", agent=qx.FIND_AGENT,
            variable="GEO", section="GEO", attempt_id="a",
            output_root=self.root)
        import file_retry  # noqa: PLC0415

        self.file_retry = file_retry
        patch = mock.patch.object(file_retry, "sleep", lambda seconds: None)
        patch.start()
        self.addCleanup(patch.stop)

    def opener(self, refusals):
        real = open
        count = {"n": 0}

        def held(path, *args, **kwargs):
            if str(path).endswith("log.jsonl") and count["n"] < refusals:
                count["n"] += 1
                raise PermissionError("held")
            return real(path, *args, **kwargs)

        return count, mock.patch("builtins.open", held)

    def test_a_held_file_is_appended_after_a_wait(self):
        count, patch = self.opener(2)
        with patch:
            self.log({"request_no": 1, "status": "completed"})
        self.assertEqual(2, count["n"])
        self.assertEqual(1, self.log.records)
        rows = (self.root / "request-log" / "log.jsonl").read_text().splitlines()
        self.assertEqual(1, len(rows))
        self.assertEqual(1, json.loads(rows[0])["request_no"])

    def test_a_file_held_after_the_last_try_raises(self):
        count, patch = self.opener(100)
        with patch, self.assertRaises(self.file_retry.FileHeldError):
            self.log({"request_no": 1, "status": "completed"})
        self.assertEqual(len(self.file_retry.WAITS) + 1, count["n"])
        self.assertEqual(0, self.log.records)


if __name__ == "__main__":
    unittest.main()
