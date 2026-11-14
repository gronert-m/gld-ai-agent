"""The card log step 2: the live card events of the [s] talk.

Added (2026-10-16, card log step 2). Owner, 2026-10-16: "you should
document directly what was set in the conversation rather than making me
approve and provide a reason... Just log all the chats, and maybe like a
summary of the change from the proposal... Then that should be also put in
log", and after the mockup: "Yes that looks good. Ok maybe no need to have
an output for reason for change. Only the log". The card does not change.

The GEO tests use the section fixture of test_section_run.py, and the
lstatus tests the LS fixture of test_lstatus_fix.py. A scripted runner
answers each turn, so no model call and no network call happen. Every
message, reply, reason, value and count is invented. Each rule is tested in
both directions.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import card_log  # noqa: E402
import file_retry  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_session  # noqa: E402
import test_card_talk_followups as talk_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402

QUESTION = "Which column gives the settlement type?"
SECOND = "How many codes does it have?"
REPLY = "The column Urban_Rural gives it. It has 2 codes, each with a label."
MESSAGE = "Code 2 of Urban_Rural is urban in this survey, so map it to 1."
REASON = "The person says that code 2 of Urban_Rural is urban, so it maps to 1 Urban."
# An invented respondent value. It must never reach the card log.
PLANTED = "RESPONDENT-VALUE-77031"
SUBMIT = "submit_variable_proposal"


def urban_revised() -> dict:
    """The urban recode with code 2 mapped to 1 Urban (it was 0 Rural)."""
    proposal = geo.urban_recode()
    proposal["construction"]["mapping"][1]["target"] = 1
    return proposal


def submit(proposal: dict, reason: str | None = None) -> tuple[str, dict]:
    arguments = {"variable": "urban", "proposal": proposal}
    if reason is not None:
        arguments[card_conversation.REASON_FIELD] = reason
    return (SUBMIT, arguments)


class GeoTalkCase(unittest.TestCase):
    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.work
        self.log = self.work / card_log.LOG_NAME

    def run_geo(self, script, *answers):
        code, lines = self.case.front_door(script, *answers)
        return code, lines, "\n".join(lines)

    def front_door(self, script, watch, *answers):
        """SectionRunTests.front_door, with ``watch`` called with each
        prompt before its answer."""
        answers = ("yes", "yes", *run_tests.benchmark_answers(self.case.survey),
                   *run_tests.retry_answers(self.case.survey), *answers[1:])
        ask, lines = self.case.answers(*answers)

        def watched(prompt):
            watch(prompt)
            return ask(prompt)

        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = run_tests.harmonize.run(
                self.case.survey, gld_schema=run_tests.plan_page.DEFAULT_SCHEMA,
                ask=watched, say=lines.append,
                after_confirmation=run_tests.functools.partial(
                    run_tests.harmonize.continue_with_section, section="GEO"),
                section="GEO")
        return code, lines

    def events(self) -> list[dict]:
        if not self.log.is_file():
            return []
        events = [json.loads(line) for line in
                  self.log.read_text(encoding="utf-8").splitlines() if line.strip()]
        for event in events:
            self.assertEqual([], card_log.validate(event), event["event"])
        return events

    def of(self, kind: str) -> list[dict]:
        return [event for event in self.events() if event["event"] == kind]

    def attempts(self, variable: str) -> list[Path]:
        return sorted((self.work / "variables" / variable / "attempts").iterdir())

    def talk_rows(self) -> list[dict]:
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return [row for row in rows if row["agent"] == "card-conversation"]

    def change_run(self, *turns, answers=("a",)):
        """The urban card gets [s] and MESSAGE. The question session calls
        request_change, and the change session gives ``turns`` one turn at
        a time. subnatid1 is approved first."""
        script = run_tests.Script()
        queue = list(turns)
        script.talk_with = run_tests.change_then(
            lambda opening, first: queue.pop(0) if queue else [])
        return script, self.run_geo(script, "yes", "a", "s", MESSAGE, *answers)


# ---------------------------------------------------------------------------
# 1. question mode: each message and each reply, with the cost
# ---------------------------------------------------------------------------


class TheQuestionTalkTests(GeoTalkCase):
    def test_two_questions_give_two_messages_and_two_replies_with_the_cost(self):
        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = REPLY
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, SECOND,
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        events = self.events()
        self.assertEqual(["person_message", "agent_reply",
                          "person_message", "agent_reply"],
                         [event["event"] for event in events])
        first, reply, second, reply2 = events
        # CHANGED (2026-10-27, the card agent): the talk has one session, so
        # the mode of every message in the log is "change"
        # (card_conversation.LOG_MODE). It was "question". The readers of
        # the log keep the field. Owner, 2026-10-26: "Yes please".
        self.assertEqual({"mode": "change", "text": QUESTION}, first["payload"])
        self.assertEqual({"mode": "change", "text": SECOND}, second["payload"])
        card, = self.attempts("subnatid1")
        rows = self.talk_rows()
        self.assertEqual(2, len(rows))
        for event in (first, reply, second, reply2):
            self.assertEqual("subnatid1", event["variable"])
            self.assertEqual(card.name, event["attempt_id"])
            self.assertEqual("GEO", event["agent"])
            self.assertEqual(card_log.run_id(), event["run_id"])
        for event in (reply, reply2):
            self.assertEqual("model", event["actor"])
            self.assertEqual("change", event["payload"]["mode"])
            self.assertEqual(REPLY, event["payload"]["text"])
            self.assertEqual([], event["payload"]["tools"])
            # The question mode has no attempt folder, so the cost comes
            # from the requests of the message: one request each.
            self.assertEqual({"requests": 1, "input_tokens": 1000,
                              "output_tokens": 200,
                              "logged_as": rows[0]["attempt_id"]},
                             event["payload"]["cost"])
        # No revision event: a question changes nothing.
        self.assertFalse(any(event["event"].startswith("revision_")
                             for event in events))

    def test_a_run_with_no_talk_writes_no_talk_event(self):
        # The other direction, and the mailbox: a run with no [s] (as a run
        # with no keyboard) writes no talk event.
        code, lines, text = self.run_geo(run_tests.Script(), "yes", "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual([], [event for event in self.events()
                              if event["event"] in ("person_message", "agent_reply")
                              or event["event"].startswith("revision_")])

    def test_a_long_reply_is_kept_in_full(self):
        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "\n".join(f"Invented line {n} of a long reply."
                                      for n in range(1, 400))
        self.assertGreater(len(script.talk_reply), 4000)
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        reply, = self.of("agent_reply")
        self.assertEqual(script.talk_reply, reply["payload"]["text"])


# ---------------------------------------------------------------------------
# 2. change mode: the revision with its reason, change and moved counts
# ---------------------------------------------------------------------------


class TheChangeTalkTests(GeoTalkCase):
    def test_an_accepted_revision_gives_its_reason_change_and_moved_counts(self):
        script, (code, lines, text) = self.change_run(
            [submit(urban_revised(), REASON)])
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.REVISED, text)
        card, revised = self.attempts("urban")
        events = [event for event in self.events() if event["variable"] == "urban"]
        # CHANGED (2026-10-27, the card agent): one session, so the reply of
        # the question session (its tool request_change) is gone from the
        # list, and the message has the mode "change". Owner, 2026-10-26:
        # "Yes please" (one session).
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. Its reply is the last
        # agent_reply. The list had no last agent_reply.
        self.assertEqual(["person_message", "revision_submitted",
                          "agent_reply", "revision_accepted", "agent_reply"],
                         [event["event"] for event in events])
        message, submitted, change_reply, accepted, _check_reply = events
        self.assertEqual({"mode": "change", "text": MESSAGE}, message["payload"])
        self.assertEqual("change", change_reply["payload"]["mode"])
        self.assertEqual([SUBMIT], change_reply["payload"]["tools"])
        for event in (submitted, accepted):
            self.assertEqual(revised.name, event["attempt_id"])
            self.assertEqual(card.name, event["parent_attempt_id"])
        self.assertEqual({"tool": SUBMIT, "strategy": "recode_or_standardize",
                          "source_ids": ["Urban_Rural"], "mapping_rows": 2},
                         submitted["payload"])
        payload = accepted["payload"]
        self.assertEqual(REASON, payload["reason_for_change"])
        self.assertEqual("agent", payload["reason_source"])
        self.assertEqual([{"part": "LOGIC row 2", "source": "Urban_Rural == 2",
                           "from": "0 Rural", "to": "1 Urban"}],
                         payload["changed"])
        self.assertEqual([{"category": "0 Rural", "before": 1, "after": 0},
                          {"category": "1 Urban", "before": 3, "after": 4}],
                         payload["moved"])
        self.assertEqual({"requests": 1, "input_tokens": 1000,
                          "output_tokens": 200, "logged_as": revised.name},
                         payload["cost"])
        self.assertEqual(f"variables/urban/attempts/{revised.name}/proposal.json",
                         payload["proposal"]["path"])
        # The event id is the stable id of acceptance.json, as the rebuild
        # gives it, so a merge keeps one copy.
        digest = hashlib.sha256(
            (revised / "acceptance.json").read_bytes()).hexdigest()
        self.assertEqual(card_log.stable_id(card_log.survey_id(self.case.survey),
                                            "urban", revised.name,
                                            "revision_accepted", digest),
                         accepted["event_id"])
        # The agent's reason never shows on the screen, and the card has no
        # new block.
        self.assertNotIn(REASON, text)
        self.assertNotIn("REASON", text)

    def test_the_reason_leaves_the_arguments_before_the_envelope_check(self):
        # The submit arguments allow only variable and proposal. The
        # revision above is accepted with the reason; this is the other
        # direction: a reason that is not a text is dropped, and the
        # revision is still accepted, with the person's message.
        script, (code, lines, text) = self.change_run(
            [(SUBMIT, {"variable": "urban", "proposal": urban_revised(),
                       card_conversation.REASON_FIELD: {"bad": 1}})])
        self.assertEqual(0, code, text)
        accepted, = self.of("revision_accepted")
        self.assertEqual(MESSAGE, accepted["payload"]["reason_for_change"])
        self.assertEqual("person_message", accepted["payload"]["reason_source"])

    def test_no_reason_from_the_agent_gives_the_last_message(self):
        script, (code, lines, text) = self.change_run([submit(urban_revised())])
        self.assertEqual(0, code, text)
        accepted, = self.of("revision_accepted")
        self.assertEqual(MESSAGE, accepted["payload"]["reason_for_change"])
        self.assertEqual("person_message", accepted["payload"]["reason_source"])

    def test_a_refused_revision_gives_the_check_and_no_value(self):
        bad = urban_revised()
        bad["construction"]["mapping"][1]["target"] = {"invented": PLANTED}
        script, (code, lines, text) = self.change_run(
            [submit(bad, REASON)], answers=("", "a"))
        self.assertEqual(0, code, text)
        submitted, = self.of("revision_submitted")
        refused, = self.of("revision_refused")
        card, = self.attempts("urban")
        self.assertEqual(card.name, refused["parent_attempt_id"])
        self.assertEqual(submitted["attempt_id"], refused["attempt_id"])
        self.assertEqual("repair_required", refused["payload"]["status"])
        self.assertEqual("ValidationError", refused["payload"]["check"])
        self.assertIn("local schema", refused["payload"]["message"])
        self.assertEqual([], self.of("revision_accepted"))
        self.assertNotIn(PLANTED, self.log.read_text(encoding="utf-8"))
        # The other direction: an accepted revision has no refusal.
        other = GeoTalkCase(methodName="setUp")
        other.setUp()
        self.addCleanup(other.doCleanups)
        _script, (code, _lines, text) = other.change_run([submit(urban_revised())])
        self.assertEqual(0, code, text)
        self.assertEqual([], other.of("revision_refused"))
        self.assertEqual(1, len(other.of("revision_accepted")))

    def test_a_planted_value_of_result_json_never_reaches_the_log(self):
        # The talk plants an invented respondent value in result.json of the
        # card attempt before the revision. moved reads the counts only,
        # with the labels of the contract.
        script = run_tests.Script()

        def talk(opening, first):
            if first.get("mode") == "question":
                return [run_tests.CHANGE_REQUEST]
            card, = self.attempts("urban")
            path = card / "result.json"
            result = json.loads(path.read_text())
            result["summary"]["values"] = [{"value": PLANTED, "rows": 1}]
            for item in result["summary"]["distribution"]:
                item["label"] = PLANTED
            result["summary"]["distribution"].append(
                {"code": PLANTED, "label": PLANTED, "rows": 5})
            result["planted"] = PLANTED
            path.write_text(json.dumps(result))
            return [submit(urban_revised(), REASON)]

        script.talk_with = talk
        code, lines, text = self.run_geo(script, "yes", "a", "s", MESSAGE, "a")
        self.assertEqual(0, code, text)
        accepted, = self.of("revision_accepted")
        self.assertEqual([{"category": "0 Rural", "before": 1, "after": 0},
                          {"category": "1 Urban", "before": 3, "after": 4}],
                         accepted["payload"]["moved"])
        self.assertNotIn(PLANTED, self.log.read_text(encoding="utf-8"))

    def test_a_text_revision_gives_the_counts_of_its_targets(self):
        # Added (2026-10-16, the moved counts of a text result). subnatid1
        # maps Region code 2 to "1 - Alpha" (it was "2 - Beta"). The card
        # result has the values form, and the revised result has the short
        # text table of the counts form. Both count the recode targets.
        revised = geo.subnatid1_recode(targets=("1 - Alpha", "1 - Alpha",
                                                "3 - Gamma"))
        queue = [[(SUBMIT, {"variable": "subnatid1", "proposal": revised,
                            card_conversation.REASON_FIELD: REASON})]]
        script = run_tests.Script()
        script.talk_with = run_tests.change_then(
            lambda opening, first: queue.pop(0) if queue else [])
        code, lines, text = self.run_geo(script, "yes", "s",
                                         "Region 2 belongs to Alpha.", "a", "a")
        self.assertEqual(0, code, text)
        accepted, = self.of("revision_accepted")
        self.assertEqual([{"category": "1 - Alpha", "before": 1, "after": 3},
                          {"category": "2 - Beta", "before": 2, "after": 0}],
                         accepted["payload"]["moved"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            card_log.main([str(self.case.survey), "--show", "subnatid1"])
        self.assertIn("2 people moved from 2 - Beta to 1 - Alpha.",
                      out.getvalue())
        self.assertNotIn("No count changed.", out.getvalue())


# ---------------------------------------------------------------------------
# 3. the screen does not change, and a failed write gives one dim line
# ---------------------------------------------------------------------------


def _no_log(*_args, **_kwargs):
    return True


class TheScreenTests(GeoTalkCase):
    def test_the_talk_screen_golden_is_the_same_with_the_log_on(self):
        # talk_tests.talk_screen talks to an invented attempt that does not
        # exist, so its log is off. Here the card attempt is a real folder
        # of a survey, so the log is on, and the screen is the golden file
        # byte for byte.
        with tempfile.TemporaryDirectory() as folder:
            survey = Path(folder) / "TST_2030_LFS"
            card = (survey / "TST_2030_LFS_V01_M_V01_A_GLD" / "Work"
                    / "harmonization" / "variables" / "subnatid1" / "attempts"
                    / "invented-attempt")
            card.mkdir(parents=True)
            for form in ("plain", "styled"):
                screen, stream = talk_tests.screen_for(
                    form, talk_tests.QUESTION, "Read the codebook too.", "")
                session = talk_tests.FakeSession()
                with mock.patch.dict(os.environ, talk_tests.theme_env(), clear=True), \
                        mock.patch.object(card_conversation, "_start",
                                          lambda *_args, **_kwargs: session), \
                        mock.patch.object(card_conversation, "KEYS", lambda: None):
                    ended = card_conversation.talk(
                        survey, None, variable="subnatid1", card_attempt=card,
                        section="GEO", find={}, column_loader=None,
                        runner_factory=None, screen=screen, status=None)
                self.assertFalse(ended)
                golden = (talk_tests.GOLDEN / f"talk-screen-{form}.txt").read_text(
                    encoding="utf-8")
                self.assertEqual(golden, stream.getvalue(), form)
            log = card.parents[3] / card_log.LOG_NAME
            events = [json.loads(line) for line in log.read_text().splitlines()]
            # Two typed messages each time, and one reply: the second
            # message is cut, so it has no reply.
            self.assertEqual(["person_message", "agent_reply", "person_message"] * 2,
                             [event["event"] for event in events])

    def test_the_run_screen_is_the_same_with_and_without_the_log(self):
        script, (code, with_log, text) = self.change_run(
            [submit(urban_revised(), REASON)])
        self.assertEqual(0, code, text)
        self.assertTrue(self.of("revision_accepted"))
        other = GeoTalkCase(methodName="setUp")
        other.setUp()
        self.addCleanup(other.doCleanups)
        with mock.patch.object(card_log, "append_event", _no_log):
            _script, (code, without_log, text) = other.change_run(
                [submit(urban_revised(), REASON)])
        self.assertEqual(0, code, text)
        self.assertFalse(other.log.exists())
        self.assertEqual(without_log, with_log)
        self.assertFalse(any(card_log.FAILED_LINE in line for line in with_log))

    def test_a_read_only_work_folder_gives_one_dim_line_and_the_talk_goes_on(self):
        # Work/harmonization is read only from the start of the talk to the
        # next key prompt of the card, so the card log cannot be made. The
        # run writes its plan before the talk, so the folder is writable
        # then.
        mode = self.work.stat().st_mode
        self.addCleanup(self.work.chmod, mode)
        locked = []
        real = card_log.TalkLog.__init__

        def lock(log, *args, **kwargs):
            real(log, *args, **kwargs)
            self.work.chmod(stat.S_IRUSR | stat.S_IXUSR)
            locked.append(True)

        def unlock(prompt):
            if locked and prompt.startswith("subnatid1 > "):
                self.work.chmod(mode)
                locked.clear()

        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = REPLY
        with mock.patch.object(file_retry, "sleep", lambda _seconds: None), \
                mock.patch.object(card_log.TalkLog, "__init__", lock):
            code, lines = self.front_door(script, unlock, "yes", "s", QUESTION,
                                          SECOND, "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, sum(card_log.FAILED_LINE in line for line in lines))
        # The talk went on: both replies show, and the card is approved.
        self.assertEqual(2, lines.count("  │ " + REPLY))
        self.assertIn("subnatid1 approved", text)
        self.assertFalse(self.log.exists())


# ---------------------------------------------------------------------------
# 4. the merge with the rebuilt history, and the plain history view
# ---------------------------------------------------------------------------


class TheHistoryTests(GeoTalkCase):
    def test_the_merge_keeps_one_copy_of_each_event(self):
        script, (code, lines, text) = self.change_run(
            [submit(urban_revised(), REASON)])
        self.assertEqual(0, code, text)
        card, revised = self.attempts("urban")
        merged = card_log.export(self.case.survey, merge_live=True).events
        ids = [event["event_id"] for event in merged]
        self.assertEqual(len(ids), len(set(ids)))
        accepted = [event for event in merged if event["event"] == "revision_accepted"]
        self.assertEqual(1, len(accepted))
        # The live payload is on top of the rebuilt one: the reason and the
        # exact change, and the checks and the result of the rebuild.
        payload = accepted[0]["payload"]
        self.assertEqual(REASON, payload["reason_for_change"])
        self.assertIsInstance(payload["changed"][0], dict)
        self.assertIn("checks", payload)
        self.assertIn("result", payload)
        said = [event for event in merged if event["event"] == "person_message"
                and event["payload"]["text"] == MESSAGE]
        self.assertEqual(1, len(said))
        self.assertNotEqual(card_log.REBUILT_RUN, said[0]["run_id"])
        for event in merged:
            self.assertEqual([], card_log.validate(event))
        # The other direction: the rebuild alone keeps its own copy of the
        # message and of the revision.
        rebuilt = card_log.export(self.case.survey).events
        self.assertEqual(1, sum(event["event"] == "person_message"
                                and event["payload"]["text"] == MESSAGE
                                for event in rebuilt))
        revision, = [event for event in rebuilt
                     if event["event"] == "revision_accepted"]
        self.assertEqual(accepted[0]["event_id"], revision["event_id"])
        self.assertNotIn("reason_for_change", revision["payload"])

    def show(self, variable: str) -> tuple[int, list[str]]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = card_log.main([str(self.case.survey), "--show", variable])
        return code, out.getvalue().splitlines()

    def test_show_prints_the_plain_history_in_time_order(self):
        script, (code, lines, text) = self.change_run(
            [submit(urban_revised(), REASON)])
        self.assertEqual(0, code, text)
        before = self.log.read_bytes()
        code, shown = self.show("urban")
        self.assertEqual(0, code, shown)
        self.assertEqual(f"urban, {card_log.survey_id(self.case.survey)} "
                         "(times in UTC)", shown[0])
        body = "\n".join(shown)
        # The revision comes at the time of its acceptance, so before the
        # reply of the request that submitted it.
        # CHANGED (2026-10-27, the card agent): one session, so the first
        # reply (of the question session) is gone from the order, and the
        # talk costs one request. Owner, 2026-10-26: "Yes please".
        order = ["The agent proposed recode or standardize of Urban_Rural with",
                 f"You said: {MESSAGE}",
                 "The agent revised the proposal.",
                 "Reason for change: The person says that code 2 of",
                 "Changed: LOGIC row 2, Urban_Rural == 2, from 0 Rural to 1 Urban.",
                 "1 person moved from 0 Rural to 1 Urban.",
                 "The agent replied: I changed the proposal as you asked.",
                 "You approved it."]
        places, start = [], 0
        for item in order:
            start = body.find(item, start)
            places.append(start)
            start = max(start, 0) + 1
        self.assertNotIn(-1, places, body)
        self.assertEqual(sorted(places), places, body)
        # The fill (2 requests of the batch... one request) and the two
        # requests of the talk. CHANGED (2026-10-27, the card agent): the
        # one session of the talk makes one request, so 2 requests. It was
        # 3 with the request of the question session.
        self.assertTrue(shown[-1].startswith("Cost: "), shown[-1])
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. It was 2 requests.
        self.assertIn("3 requests", shown[-1])
        # Read only: no history file, and the live log is the same.
        self.assertEqual(before, self.log.read_bytes())
        self.assertFalse((self.work / card_log.HISTORY_NAME).exists())
        # The other direction: a variable with no event, and a bad name.
        code, shown = self.show("wage_no_compen")
        self.assertEqual(0, code)
        self.assertIn("No card event names this variable.", shown)
        code, _shown = self.show("not a name")
        self.assertEqual(2, code)


# ---------------------------------------------------------------------------
# 5. the lstatus card
# ---------------------------------------------------------------------------


class TheLstatusTalkTests(unittest.TestCase):
    def setUp(self):
        import test_lstatus_fix as ls  # noqa: PLC0415

        self.ls = ls
        self.case = ls.LsCase(methodName="setUp")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def events(self) -> list[dict]:
        path = self.case.work / card_log.LOG_NAME
        events = [json.loads(line) for line in path.read_text().splitlines()]
        for event in events:
            self.assertEqual([], card_log.validate(event), event["event"])
        return events

    def test_a_question_and_a_change_on_the_lstatus_card_are_logged(self):
        ls = self.ls
        script = rf.RunScript()
        script.talk_with = rf.change_then(lambda opening, first: [(
            SUBMIT, {"variable": "lstatus",
                     "proposal": ls.change_proposal(self.case, first),
                     card_conversation.REASON_FIELD: REASON})])
        code, lines, _prompts = self.case.run_ls(script, "a", "s", ls.CHANGE,
                                                 "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        events = [event for event in self.events()
                  if event["variable"] == "lstatus"]
        kinds = [event["event"] for event in events]
        # CHANGED (2026-10-27, the card agent): one session, so the reply of
        # the question session is gone from the list. Owner, 2026-10-26:
        # "Yes please" (one session).
        self.assertEqual(["person_message", "revision_submitted",
                          "agent_reply", "revision_accepted"], kinds)
        self.assertEqual(ls.CHANGE, events[0]["payload"]["text"])
        self.assertEqual("LS", events[0]["agent"])
        accepted = events[-1]["payload"]
        self.assertEqual(REASON, accepted["reason_for_change"])
        self.assertIsInstance(accepted["changed"], list)
        # CHANGED (2026-10-16, the moved counts of lstatus): the test asserted
        # only that the key "moved" exists, so it passed with null. The
        # lstatus summary has no form, and moved was always null. This
        # change gives the same counts, so moved is an empty list.
        self.assertEqual([], accepted["moved"])

    def test_an_lstatus_revision_that_moves_a_count_logs_the_counts(self):
        # Added (2026-10-16, the moved counts of lstatus). The revised
        # residual route assigns 2 Unemployed (it was 3), so the 2 invented
        # people of that route move from 3 to 2.
        ls = self.ls

        def revised(first):
            proposal = copy.deepcopy(ls.change_proposal(self.case, first))
            proposal["construction"]["routes"][1]["assign"]["value"] = 2
            return proposal

        script = rf.RunScript()
        script.talk_with = rf.change_then(lambda opening, first: [(
            SUBMIT, {"variable": "lstatus", "proposal": revised(first),
                     card_conversation.REASON_FIELD: REASON})])
        code, lines, _prompts = self.case.run_ls(script, "a", "s", ls.CHANGE,
                                                 "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        accepted, = [event for event in self.events()
                     if event["event"] == "revision_accepted"]
        self.assertEqual([{"category": "2 Unemployed", "before": 0, "after": 2},
                          {"category": "3 Not-in-labor force", "before": 2,
                           "after": 0}],
                         accepted["payload"]["moved"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            card_log.main([str(self.case.survey), "--show", "lstatus"])
        self.assertIn("2 people moved from 3 Not-in-labor force to 2 Unemployed.",
                      out.getvalue())


# ---------------------------------------------------------------------------
# 6. the parts: the tool, the exact change, the moved counts, the schema
# ---------------------------------------------------------------------------


class TheToolTests(unittest.TestCase):
    def test_the_tool_names_of_the_log_are_the_names_of_the_transport(self):
        transport = section_session.proposal_transport
        self.assertEqual(transport.TOOL_NAME, card_log.SUBMIT_TOOL)
        self.assertEqual(transport.REPAIR_TOOL_NAME, card_log.REPAIR_TOOL)
        self.assertEqual(card_log.REASON_FIELD, card_conversation.REASON_FIELD)

    def test_change_mode_adds_the_reason_to_the_submit_tool_only(self):
        tools = [section_session.proposal_transport.section_tool_schema(["urban"]),
                 section_session.proposal_transport.repair_tool_schema(["urban"])]
        # CHANGED (2026-10-27, the card agent): the session has no mode, so
        # the fake has none. The submit tool also gets the optional reply.
        # The test also asserted that question mode kept request_change
        # only; question mode is gone. Owner, 2026-10-26: "Yes please".
        fake = mock.Mock()
        before = json.loads(json.dumps(tools))
        changed = card_conversation.CardConversation._session_tools(fake, tools)
        submit_tool, repair_tool = changed
        self.assertEqual(card_conversation.REASON_SCHEMA,
                         submit_tool["input_schema"]["properties"][
                             card_conversation.REASON_FIELD])
        self.assertEqual(card_conversation.REPLY_SCHEMA,
                         submit_tool["input_schema"]["properties"][
                             card_conversation.REPLY_FIELD])
        self.assertEqual(["variable", "proposal"],
                         submit_tool["input_schema"]["required"])
        # The other direction: the tools of the fill keep their bytes.
        # CHANGED (2026-11-12, patch of the card proposal): the repair tool
        # of the talk takes a patch of the proposal of the card, so it is
        # with_card_patch of the repair tool of the fill. The assertion was
        # assertEqual(tools[1], repair_tool), the repair tool with its
        # bytes. The tools that the talk got do not change. Owner,
        # 2026-11-12: "Ok so lets add the patch thing".
        self.assertEqual(before, tools)
        self.assertEqual(card_conversation.with_card_patch(tools[1]), repair_tool)
        self.assertNotIn(card_conversation.REASON_FIELD,
                         tools[0]["input_schema"]["properties"])
        self.assertFalse(hasattr(card_conversation, "CHANGE_TOOL"))

    def test_the_prompt_of_change_mode_names_the_reason(self):
        text = card_conversation.TALK_PROMPT.read_text(encoding="utf-8")
        self.assertIn("`reason_for_change` of `submit_variable_proposal`: one "
                      "sentence that says why the proposal changes, from what "
                      "the person said and the documents; no respondent value.",
                      text)
        # CHANGED (2026-10-27, the card agent): card-question.md is gone. The
        # test asserted that it did not name reason_for_change.
        self.assertFalse((card_conversation.HERE / "prompts"
                          / "card-question.md").exists())


def recode(rows, *, source="q31", unmapped="missing_and_flag", strategy=None,
           missing=()) -> dict:
    return {"variable": "empstat",
            "sources": [{"id": source, "missing_codes": list(missing)}],
            "construction": {"strategy": strategy or "recode_or_standardize",
                             "source_id": source, "unmapped": unmapped,
                             "mapping": [{"source_codes": [code], "target": target}
                                         for code, target in rows]}}


class TheExactChangeTests(unittest.TestCase):
    def test_a_recode_row_gives_its_row_source_and_targets(self):
        old = recode([(1, 1), (2, 2), (3, 3), (5, 4)])
        new = recode([(1, 1), (2, 2), (3, 3), (4, 1), (5, 4)])
        self.assertEqual([{"part": "LOGIC row 4", "source": "q31 == 4",
                           "from": ". missing", "to": "1 Paid employee"}],
                         card_log.exact_changes(old, new, variable="empstat"))
        # The observed codes of the profile count in the row order.
        self.assertEqual("LOGIC row 5", card_log.exact_changes(
            old, new, variable="empstat", observed=["0", "1", "2", "3", "4", "5"])
            [0]["part"])
        # The other direction: the same proposal gives no change.
        self.assertEqual([], card_log.exact_changes(old, copy.deepcopy(old),
                                                    variable="empstat"))

    def test_a_text_code_gives_the_part_only(self):
        old = recode([("Invented text", 1)])
        new = recode([("Invented text", 2)])
        self.assertEqual([{"part": "LOGIC row 1"}],
                         card_log.exact_changes(old, new, variable="empstat"))

    def test_a_declared_missing_code_and_the_fallback(self):
        old = recode([(9, 1)], missing=[9])
        new = recode([(9, 1)])
        # The declared missing codes are a part of the sources, so the
        # sources give their name too.
        self.assertEqual([{"part": "LOGIC row 1", "source": "q31 == 9",
                           "from": ". missing", "to": "1 Paid employee"},
                          {"part": "sources"}],
                         card_log.exact_changes(old, new, variable="empstat"))
        old = recode([(1, 1)])
        new = recode([(1, 1)], unmapped="preserve_nonmissing_source")
        changes = card_log.exact_changes(old, new, variable="empstat",
                                         observed=["1", "2"])
        self.assertEqual({"part": "LOGIC row 2", "source": "q31 == 2",
                          "from": ". missing", "to": "keep the source code"},
                         changes[0])
        self.assertIn({"part": "unmapped"}, changes)

    def test_the_strategy_and_the_sources_give_their_names(self):
        old = recode([(1, 1)])
        new = recode([(1, 1)], source="q32", strategy="direct_copy")
        changes = card_log.exact_changes(old, new, variable="empstat")
        self.assertEqual({"part": "strategy", "from": "recode_or_standardize",
                          "to": "direct_copy"}, changes[0])
        self.assertEqual({"part": "source_ids", "from": "q31", "to": "q32"},
                         changes[1])
        # Two recodes of other sources give no row, only the names.
        self.assertFalse(any(item["part"].startswith("LOGIC row")
                             for item in changes))


def result(form="codes", **summary) -> dict:
    return {"summary": {"form": form, **summary}}


class TheMovedCountTests(unittest.TestCase):
    def test_the_codes_form_gives_each_category_that_changes(self):
        before = result(distribution=[
            {"code": 1, "label": "Paid employee", "rows": 10},
            {"code": 4, "label": "Self-employed", "rows": 5},
            {"code": None, "label": "Missing", "rows": 3}], unexpected_rows=0)
        after = result(distribution=[
            {"code": 1, "label": "Paid employee", "rows": 13},
            {"code": 4, "label": "Self-employed", "rows": 5},
            {"code": None, "label": "Missing", "rows": 0}], unexpected_rows=0)
        self.assertEqual([{"category": "1 Paid employee", "before": 10, "after": 13},
                          {"category": ". missing", "before": 3, "after": 0}],
                         card_log.moved_counts("empstat", before, after))
        # The other direction: the same counts move nothing.
        self.assertEqual([], card_log.moved_counts("empstat", before, before))

    def test_another_form_gives_the_missing_rows_and_no_result_gives_none(self):
        before = result("counts", total_rows=10, missing_rows=4,
                        values=[{"value": PLANTED, "rows": 6}])
        after = result("counts", total_rows=10, missing_rows=1)
        moved = card_log.moved_counts("subnatid1", before, after)
        # CHANGED (2026-10-16, the moved counts of a result with no
        # categories): the list held "not missing" 6 to 9 and ". missing" 4
        # to 1. A result with no categories now gives the missing count
        # only, because "not missing" is not a category and the history
        # named it as one.
        self.assertEqual([{"category": ". missing", "before": 4, "after": 1}], moved)
        self.assertNotIn(PLANTED, json.dumps(moved))
        self.assertIsNone(card_log.moved_counts("subnatid1", None, after))
        self.assertIsNone(card_log.moved_counts("subnatid1", {"summary": []}, after))

    def test_the_lstatus_summary_with_no_form_gives_the_codes(self):
        # Added (2026-10-16). The lstatus summary has the codes form but no
        # "form" key. One invented person moves from code 1 to code 3.
        def lstatus(employed, outside):
            return {"summary": {"total_rows": 4, "unexpected_rows": 0,
                                "distribution": [
                                    {"code": 1, "label": "Employed", "rows": employed},
                                    {"code": 2, "label": "Unemployed", "rows": 0},
                                    {"code": 3, "label": PLANTED, "rows": outside},
                                    {"code": None, "label": "Missing", "rows": 0}]}}

        moved = card_log.moved_counts("lstatus", lstatus(2, 2), lstatus(1, 3))
        self.assertEqual([{"category": "1 Employed", "before": 2, "after": 1},
                          {"category": "3 Not-in-labor force", "before": 2,
                           "after": 3}], moved)
        self.assertEqual(["1 person moved from 1 Employed to 3 Not-in-labor force."],
                         card_log._moved_lines(moved))
        self.assertNotIn(PLANTED, json.dumps(moved))
        # The other direction: the same counts move nothing.
        self.assertEqual([], card_log.moved_counts("lstatus", lstatus(2, 2),
                                                   lstatus(2, 2)))

    def test_a_text_result_counts_the_recode_targets_of_its_proposal(self):
        # Added (2026-10-16). Region code 2 moves from "2 - Beta" to
        # "1 - Alpha". The card result has the values form, and the revised
        # result the short text table of the counts form.
        old = geo.subnatid1_recode()
        new = geo.subnatid1_recode(targets=("1 - Alpha", "1 - Alpha", "3 - Gamma"))
        before = result("values", total_rows=4, missing_rows=0, distribution=[
            {"value": "1 - Alpha", "rows": 1, "percent": 25.0},
            {"value": "2 - Beta", "rows": 2, "percent": 50.0},
            {"value": "3 - Gamma", "rows": 1, "percent": 25.0}])
        after = result("counts", total_rows=4, missing_rows=0, distinct_values=2,
                       values=[{"value": "1 - Alpha", "rows": 3},
                               {"value": "3 - Gamma", "rows": 1}])
        moved = card_log.moved_counts("subnatid1", before, after,
                                      before_proposal=old, after_proposal=new)
        self.assertEqual([{"category": "1 - Alpha", "before": 1, "after": 3},
                          {"category": "2 - Beta", "before": 2, "after": 0}], moved)
        self.assertEqual(["2 people moved from 2 - Beta to 1 - Alpha."],
                         card_log._moved_lines(moved))
        # The other direction: a value that is not a target of the proposal
        # (an invented respondent value) gives the missing count only, so
        # the value never reaches the log.
        planted = copy.deepcopy(after)
        planted["summary"]["values"][1]["value"] = PLANTED
        moved = card_log.moved_counts("subnatid1", before, planted,
                                      before_proposal=old, after_proposal=new)
        self.assertEqual([{"category": ". missing", "before": 0, "after": 0}], moved)
        self.assertNotIn(PLANTED, json.dumps(moved))
        # And the same text with no proposal gives the missing count only.
        self.assertEqual([{"category": ". missing", "before": 0, "after": 0}],
                         card_log.moved_counts("subnatid1", before, after))

    def test_a_result_with_no_categories_names_its_missing_count(self):
        # Added (2026-10-16). The mean changes from 30 to 360 (invented),
        # and the missing rows stay at 2. The history says that, and not
        # "No count changed."
        before = result("numbers", total_rows=10, missing_rows=2,
                        stats={"mean": 30})
        after = result("numbers", total_rows=10, missing_rows=2,
                       stats={"mean": 360})
        moved = card_log.moved_counts("wage_no_compen", before, after)
        self.assertEqual([{"category": ". missing", "before": 2, "after": 2}], moved)
        self.assertEqual(["Missing rows: 2 before, 2 after."],
                         card_log._moved_lines(moved))
        # The other direction: a codes result with the same counts still
        # says that no count changed.
        self.assertEqual(["No count changed."], card_log._moved_lines([]))


class TheSchemaTests(unittest.TestCase):
    def event(self, event, actor, payload, **envelope):
        return card_log.make_event(survey_id="TST_2030_LFS", run_id="r1",
                                   agent="LS", variable="empstat", event=event,
                                   actor=actor, payload=payload,
                                   attempt_id=envelope.pop("attempt_id", "a-08"),
                                   **envelope)

    def test_the_new_events_pass_and_the_rules_refuse_the_wrong_ones(self):
        long = "x" * 5000
        good = [
            self.event("agent_reply", "model",
                       {"mode": "change", "text": long, "tools": [SUBMIT],
                        "cost": card_log.cost(1, 10, 2, "a-08")}),
            self.event("revision_refused", "code",
                       {"tool": SUBMIT, "status": "repair_required",
                        "check": "ValidationError", "message": "Invented."},
                       parent_attempt_id="a-07"),
            self.event("revision_accepted", "code",
                       {"proposal": {"path": "p.json", "sha256": "a" * 64},
                        "reason_for_change": "Invented reason.",
                        "reason_source": "agent",
                        "changed": [{"part": "LOGIC row 4", "source": "q31 == 4",
                                     "from": ". missing", "to": "1 Paid employee"},
                                    "mapping row 4"],
                        "moved": [{"category": "1 Paid employee", "before": 1,
                                   "after": 2}]},
                       parent_attempt_id="a-07"),
        ]
        for event in good:
            self.assertEqual([], card_log.validate(event), event["event"])
        bad = [
            # A person's message keeps its limit of 4,000 characters.
            self.event("person_message", "person", {"mode": "change", "text": long}),
            # The reason is only in revision_accepted, with its source.
            self.event("agent_reply", "model", {"mode": "change",
                                                "reason_for_change": "Invented."}),
            self.event("revision_accepted", "code",
                       {"proposal": {"path": "p.json", "sha256": "a" * 64},
                        "reason_for_change": "Invented."},
                       parent_attempt_id="a-07"),
            # A revision names its parent.
            self.event("revision_submitted", "model", {"tool": SUBMIT}),
            # A model reply has no person text and a mode of the talk.
            self.event("agent_reply", "person", {"mode": "change", "text": "x"}),
            self.event("agent_reply", "model", {"mode": "note", "text": "x"}),
            # A moved count is a count.
            self.event("revision_accepted", "code",
                       {"proposal": {"path": "p.json", "sha256": "a" * 64},
                        "moved": [{"category": "x", "before": -1, "after": 2}]},
                       parent_attempt_id="a-07"),
        ]
        for event in bad:
            self.assertNotEqual([], card_log.validate(event), event["payload"])


class TheHeldRevisionTests(unittest.TestCase):
    def test_flush_writes_a_held_revision_with_no_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            root = (Path(folder) / "TST_2030_LFS" / "TST_2030_LFS_V01_M_V01_A_GLD"
                    / "Work" / "harmonization")
            root.mkdir(parents=True)
            survey = root.parents[2]
            event = card_log.make_event(
                survey_id="TST_2030_LFS", run_id="r1", agent="LS",
                variable="empstat", event="revision_accepted", actor="code",
                attempt_id="a-08", parent_attempt_id="a-07",
                payload={"proposal": {"path": "p.json", "sha256": "a" * 64},
                         "reason_for_change": "Invented.",
                         "reason_source": "agent", "changed": []})
            card_log.hold_revision(survey, root / "a-08", event, root / "a-07")
            # Another attempt releases nothing.
            self.assertIsNone(card_log.release_revision(survey, root / "a-09"))
            card_log.flush_held()
            written, = [json.loads(line) for line in
                        (root / card_log.LOG_NAME).read_text().splitlines()]
            self.assertIsNone(written["payload"]["moved"])
            self.assertIsNone(card_log.release_revision(survey, root / "a-08"))


if __name__ == "__main__":
    unittest.main()
