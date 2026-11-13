"""The card agent on the whole path: the marks of the person, the code card,
the local-failure card, the code approval and four fixes of the talk.

Added (2026-10-27, the card agent marks). Owner, 2026-10-26: "When I have a
variable card agent, should be something like you", and "Override that!
I'm already telling you what to do. Don't add a check on what I'm saying.
I'm responsible for harmonization, not you." The decision for him, night of
2026-10-27: a part that the person directed gets no count and no flag, and
the card shows "set by you" in LOGIC.

CHANGED (2026-10-27, do-file notes): the do-file gets no line "Coded by the
reviewer". Owner, 2026-10-27: "Not say or log that it was done by me." The
test of the mixed case asserts that the block names no person now.

These are the tests of design section 9.3 item 9 on the whole path (a change
on a waiting card), of section 8.2 (the card screen and the run), of the
card log event code_approval, and of four faults of the talk that the last
checker found: the turns after a cut that the runner cannot rewind, the
reason of an earlier message, the date of a note, and the status line of a
declined comparison. The marks at the transport, the checker, the card and
the renderer are in test_person_marks.py.

Every column, code, label, message and value is invented. Scripted runners
answer every session, so no model call and no network call happen. Each
rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import card_conversation  # noqa: E402
import card_log  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import reuse_cards  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import source_labels  # noqa: E402
import stored_compare  # noqa: E402
import test_card_agent as agent  # noqa: E402
import test_card_conversation as conversation_tests  # noqa: E402
import test_code_approval as approval_tests  # noqa: E402
import test_compare_requests as compare_tests  # noqa: E402
import test_find_variables as find_tests  # noqa: E402
import test_person_directed as directed_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402
from test_approved_columns import JobRunCase, run_answers  # noqa: E402

SUBMIT = proposal_transport.TOOL_NAME
TODAY = card_conversation._utc_date()
MESSAGE = "Code 1 of Urban_Rural is urban: set it to 1."
QUESTION = "Which column gives this value?"
LATER = "Now say what you changed."
REASON = "The person asked for the labels of the dataset."


def marked_urban() -> dict:
    """The urban recode in which the person directed row 0 (code 1)."""
    proposal = geo.urban_recode()
    proposal["evidence"].append({"id": "person-1", "kind": "person_instruction",
                                 "reference": "message 1", "page": None,
                                 "quote": None})
    proposal["construction"]["mapping"][0]["evidence_refs"] = ["e1", "person-1"]
    return proposal


def events_of(work: Path, variable: str | None = None) -> list[dict]:
    path = work / card_log.LOG_NAME
    if not path.is_file():
        return []
    found = [json.loads(line) for line in path.read_text().splitlines()]
    return [event for event in found if variable in (None, event["variable"])]


def label_flags(proposal) -> list[str]:
    return [item["issue"] for item in proposal["limitations"]
            if item["needed_evidence"] == source_labels.FLAG_EVIDENCE]


# ---------------------------------------------------------------------------
# the mixed case on the whole path: one directed row and one agent row
# ---------------------------------------------------------------------------


class TheMixedTalkTests(agent.AgentCase):
    def setUp(self):
        super().setUp()
        # Urban_Rural has observed codes and no dataset value labels.
        self.case.case.plant(
            extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"}})

    def test_only_the_agent_row_gets_the_flag_and_the_block_gets_the_notes(self):
        script = agent.AgentScript({MESSAGE: [(None, [(SUBMIT, {
            "variable": "urban", "proposal": marked_urban()})])]})
        code, lines, text = self.run_geo(script, "yes", "a", "s", MESSAGE, "a")
        self.assertEqual(0, code, text)
        revised = self.case.current("urban")
        proposal = json.loads((revised / "proposal.json").read_text())
        reference = f"card talk of {TODAY}, message 1"
        self.assertIn(reference, [item["reference"] for item in proposal["evidence"]])
        flag, = label_flags(proposal)
        self.assertEqual("Code 2 of Urban_Rural has no value label and no cited "
                         "source. The agent mapped it to 0 Rural.", flag)
        # The card after the change: "set by you" on the row of code 1, and
        # the one flag of code 2 in NOTES.
        after = lines[next(index for index, line in enumerate(lines)
                           if card_conversation.REVISED in line):]
        row = next(line for line in after if line.lstrip().startswith("1 (no label)"))
        self.assertTrue(row.rstrip().endswith(review.DIRECTED_WORDS), row)
        other = next(line for line in after if line.lstrip().startswith("2 (no label)"))
        self.assertNotIn(review.DIRECTED_WORDS, other)
        joined = " ".join(" ".join(after).split())
        self.assertIn("limit " + flag, joined)
        self.assertNotIn("Codes 1 and 2", joined)
        self.assertNotIn("Applied at your request", joined)
        # The block: the note of the agent's flag, and no line that names
        # the person.
        # CHANGED (2026-10-27, do-file notes): the block has no line "Coded
        # by the reviewer (card talk of <date>, message 1): Urban_Rural code
        # 1 to 1." before the note. The test asserted that line and its
        # place. Owner, 2026-10-27: "Not say or log that it was done by me."
        block = (revised / review.RENDERED_BLOCK).read_text(encoding="utf-8")
        for words in ("reviewer", "Coded by", reference, "by you"):
            self.assertNotIn(words, block)
        self.assertIn("\t* Note: Code 2 of Urban_Rural has no value label", block)
        self.assertEqual("*<_urban_>", block.splitlines()[0])
        self.assertTrue(block.splitlines()[1].startswith("\t* Note: Code 2"), block)
        # The task of the revision keeps the date of the message, and the
        # card log names the directed part.
        task = json.loads((revised / "task.json").read_text())
        self.assertEqual(TODAY, task[section_session.NOTE_DATE_FIELD])
        accepted, = [event for event in events_of(self.work, "urban")
                     if event["event"] == "revision_accepted"]
        self.assertEqual(["/construction/mapping/0"],
                         accepted["payload"][card_log.DIRECTED_FIELD])
        for event in events_of(self.work):
            self.assertEqual([], card_log.validate(event), event["event"])

    def test_a_change_with_no_mark_keeps_the_flags_of_before(self):
        # The other direction: no directed part, so both codes keep the flag
        # with "Applied at your request", the card has no "set by you", the
        # block has no reviewer note and the event names no part.
        script = agent.AgentScript({MESSAGE: [(None, [(SUBMIT, {
            "variable": "urban", "proposal": geo.urban_recode()})])]})
        code, lines, text = self.run_geo(script, "yes", "a", "s", MESSAGE, "a")
        self.assertEqual(0, code, text)
        revised = self.case.current("urban")
        flag, = label_flags(json.loads((revised / "proposal.json").read_text()))
        self.assertTrue(flag.startswith(proposal_transport.SOURCE_LABEL_PERSON_NOTE))
        self.assertIn("Codes 1 and 2 of Urban_Rural", flag)
        # No LOGIC row has the words. (NOTES keeps its tag "set by you" of
        # the message, as before.)
        rows = [line for line in lines if "(no label)" in line]
        self.assertTrue(rows)
        self.assertFalse(any(review.DIRECTED_WORDS in line for line in rows))
        block = (revised / review.RENDERED_BLOCK).read_text(encoding="utf-8")
        self.assertNotIn("Coded by the reviewer", block)
        accepted, = [event for event in events_of(self.work, "urban")
                     if event["event"] == "revision_accepted"]
        self.assertNotIn(card_log.DIRECTED_FIELD, accepted["payload"])


# ---------------------------------------------------------------------------
# 9.3 item 9 on the whole path: a change on a card that waits
# ---------------------------------------------------------------------------


def with_male() -> dict:
    """The urban recode with a scope that reads male, a variable of the
    earlier agent DEM. In the whole run the fill accepts it with the draft
    pin, because male has no decision when the GEO fill runs."""
    proposal = geo.urban_recode()
    proposal["dependencies"] = ["male"]
    proposal["dependency_revisions"] = {}
    proposal["scope"]["applies_if"] = {"input": {"gld_variable": "male"},
                                       "operator": "ne", "value": None}
    return proposal


class TheWaitingCardPathTests(JobRunCase):
    """9.3 item 9 on the whole path of the whole run. The model proposal of
    urban reads male, and [k] leaves male with no approval, so the urban
    card waits for male. The talk can change the card. In the whole run male
    is a deferred parent, so the transport accepts a change that keeps it
    with the draft pin, and the parent check of the card loop keeps the card
    waiting. A change that removes the parent runs. The dependency refusal
    of a parent that is no deferred parent is the test of the transport in
    test_card_agent.TheWaitingCardTests."""

    KEEP = "Keep the scope on male."
    DROP = "Drop the scope on male."

    def test_a_change_that_keeps_the_parent_waits_and_one_that_removes_it_runs(self):
        script = self.script()
        script.proposals["urban"] = lambda _opening: with_male()

        def talk(opening, first):
            text = opening.get("person_message") or opening.get("text")
            proposal = with_male() if text == self.KEEP else geo.urban_recode()
            return [(SUBMIT, {"variable": "urban", "proposal": proposal})]

        script.talk_with = talk
        answers = run_answers(male=["k"],
                              urban=["s", self.KEEP, "s", self.DROP, "a"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        self.assertEqual(2, len(talks), text)
        # Both talks have the wait in their opening.
        for found in talks:
            self.assertEqual(["male"], found["opening"]["waits_for"]["parents"])
        self.assertEqual(["accepted"], [reply["status"] for reply in talks[0]["replies"]])
        self.assertEqual(["accepted"], [reply["status"] for reply in talks[1]["replies"]])
        # After the change that keeps male, the card still waits for male.
        first = text.index(card_conversation.REVISED)
        second = text.index(card_conversation.REVISED, first + 1)
        self.assertIn("waits for male", text[first:second])
        # After the change that removes male, the card runs and [a]
        # approves it.
        revised = self.attempt("urban")
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual([], proposal["dependencies"])
        self.assertTrue((revised / review.APPROVAL_RECORD).is_file(), text)


# ---------------------------------------------------------------------------
# section 8.2: [s] on a card that code computed, and on a local failure
# ---------------------------------------------------------------------------


class TheCodeCardTalkTests(find_tests.FindCase):
    REPLY = "Code counted the person records of each approved hhid."

    def test_s_on_a_card_that_code_computed_opens_the_talk(self):
        # The key is clear, so code builds hhid, and [a] approves the keys
        # card. Then code counts hsize from the approved hhid. [s] on the
        # hsize card opens the talk; it said CODE_BUILT_NO_SPAWN before.
        self.clear_keys()
        code, lines, _script, _tools = self.run_agent("SUR", answers={"hhid": ["a"]})
        self.assertEqual(0, code, "\n".join(lines))
        script = rf.RunScript()
        script.talk_with = lambda opening, first: []
        script.talk_reply = self.REPLY
        code, lines, script, _tools = self.run_agent(
            "DEM", script=script,
            answers={"hsize >": ["s"],
                     card_conversation.TALK_QUESTION: [QUESTION, ""]})
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        self.assertEqual(["hsize"], [item["opening"]["card"]["variable"]
                                     for item in talks], text)
        self.assertEqual(QUESTION, talks[0]["opening"]["person_message"])
        self.assertNotIn(review.CODE_BUILT_NO_SPAWN, text)
        self.assertIn(self.REPLY, text)
        hsize = text[text.index(rf.plain_title(["hsize"])):]
        self.assertIn("[s] spawn agent (billable)", hsize[:hsize.index("hsize > ")])
        self.lines = lines


class TheReviewKeyTests(unittest.TestCase):
    """proposal_review: [s] of a card from code and of a local failure, on
    the lstatus review fixture of test_proposal_review.py."""

    def setUp(self):
        self.case = conversation_tests.ReviewCallbackTests(
            methodName="test_s_with_a_callback_opens_it_and_saves_no_retry")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.root = self.case.root
        self.fixture = self.case.case

    def code_card(self):
        review.persist_checked_attempt(self.root, self.fixture.checked("pass"))
        task = json.loads((self.root / "task.json").read_text())
        task["origin"] = review.CODE_BUILT
        conversation_tests.review_tests.write_json(self.root / "task.json", task)

    def test_s_of_a_code_card_calls_the_talk_that_the_run_gives(self):
        self.code_card()
        called: list[Path] = []
        screen, lines = self.fixture.screen("s", "k")
        decision = review.review_attempt(
            self.root, screen=screen, converse=lambda root: called.append(root) or False)
        self.assertEqual("skip", decision.decision)
        self.assertEqual([self.root], called)
        self.assertNotIn(review.CODE_BUILT_NO_SPAWN, " ".join(lines))

    def test_with_no_talk_a_code_card_keeps_the_line_of_before(self):
        self.code_card()
        screen, lines = self.fixture.screen("s", "k")
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertIn(review.CODE_BUILT_NO_SPAWN, " ".join(lines))

    def failure(self):
        review.persist_failed_attempt(self.root, stage="execution",
                                      error=RuntimeError("an invented failure"))

    def test_s_of_a_local_failure_card_calls_the_talk(self):
        self.failure()
        called: list[Path] = []
        screen, lines = self.fixture.screen("s")
        decision = review.review_failed_attempt(
            self.root, screen=screen, converse=lambda root: called.append(root) or True)
        self.assertEqual(("revised", True), (decision.decision, decision.failed_attempt))
        self.assertEqual([self.root], called)
        self.assertFalse((self.root / review.RETRY_RECORD).exists())
        self.assertFalse(any(line.startswith("What should the agent change?")
                             for line in lines))

    def test_with_no_talk_a_local_failure_card_keeps_the_note(self):
        self.failure()
        screen, lines = self.fixture.screen("s", "Use the other column.")
        decision = review.review_failed_attempt(self.root, screen=screen)
        self.assertEqual("retry", decision.decision)
        self.assertTrue((self.root / review.RETRY_RECORD).is_file())

    def test_the_card_facts_of_a_local_failure_give_the_resolve_issue(self):
        self.failure()
        facts = review.conversation_facts(self.root)
        failure = json.loads((self.root / review.LOCAL_FAILURE_RECORD).read_text())
        self.assertEqual(failure["safe_explanation"], facts["local_failure"])
        self.assertEqual({"issues": [failure["safe_explanation"]]},
                         card_conversation.resolve_facts(facts))
        self.assertNotIn("invented failure", json.dumps(facts))


class TheLocalFailureTalkTests(agent.AgentCase):
    def test_s_on_a_local_failure_card_starts_the_resolve_turn(self):
        # The urban recode maps a blank text code, so its run fails (an
        # invented failure). [s] starts the resolve turn at once, with the
        # safe failure text as its issue.
        script = agent.AgentScript({"resolve": [(None, [(SUBMIT, {
            "variable": "urban", "proposal": geo.urban_recode()})])]})

        def blank_code():
            proposal = geo.urban_recode()
            proposal["construction"]["mapping"][1]["source_codes"] = [" "]
            return proposal

        script.proposals["urban"] = blank_code
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first on the local-failure card too, so the answers hold one more
        # "" after "s": the Enter in the empty first box, which starts the
        # resolve turn. The checks are as before. Owner, 2026-11-12: "it
        # doesnt let me ask a question... it just auto-prompts for me".
        code, lines, text = self.run_geo(script, "yes", "a", "s", "", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        opening = talk["opening"]
        self.assertNotIn("person_message", opening)
        failed = next(path for path in self.attempts("urban")
                      if (path / review.LOCAL_FAILURE_RECORD).is_file())
        safe = json.loads((failed / review.LOCAL_FAILURE_RECORD).read_text())[
            "safe_explanation"]
        self.assertEqual(safe, opening["card"]["local_failure"])
        self.assertEqual(safe, opening["resolve"]["issues"][0])
        self.assertIn(card_conversation.RESOLVE_LINE, text)
        self.assertIn(card_conversation.REVISED, text)
        self.assertIn("urban approved", text)
        self.assertNotIn("What should the agent change?", text)


# ---------------------------------------------------------------------------
# the card log: a code approval is an approval of code
# ---------------------------------------------------------------------------


class TheCodeApprovalLogTests(approval_tests.CodeCase):
    def test_the_whole_run_logs_one_code_approval_of_code(self):
        self.write_plan(approval_tests.gated(approval_tests.URBAN),
                        approval_tests.SUBNATID1)
        code, lines, held = self.whole_run(*self.answers_without(("urban",)))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIsNotNone(reuse_cards.code_approval(self.attempt("urban")))
        self.assertIsNone(reuse_cards.code_approval(self.attempt("subnatid1")))
        # The live log: one code_approval event of the actor code for urban.
        live = [event for event in events_of(self.work)
                if event["event"] == "code_approval"]
        self.assertEqual(["urban"], [event["variable"] for event in live])
        event = live[0]
        self.assertEqual("code", event["actor"])
        self.assertEqual({"approved_by": "code", "reference": "TST 2023 V02",
                          "gate": approval_tests.GATE,
                          "plan_entry_sha256": self.task("urban")["plan_entry_sha256"],
                          "checker_status": "pass"}, event["payload"])
        self.assertEqual([], card_log.validate(event))
        # The rebuild gives the same event with the same id, and no
        # approved event of the person for urban. subnatid1 keeps its
        # approved event of the person.
        rebuilt, _flags = card_log.rebuild(self.survey)
        urban = [item for item in rebuilt if item["variable"] == "urban"
                 and item["event"] in ("approved", "code_approval")]
        self.assertEqual([("code_approval", "code", event["event_id"])],
                         [(item["event"], item["actor"], item["event_id"])
                          for item in urban])
        subnatid1 = [item for item in rebuilt if item["variable"] == "subnatid1"
                     and item["event"] in ("approved", "code_approval")]
        self.assertEqual([("approved", "person")],
                         [(item["event"], item["actor"]) for item in subnatid1])
        lines_of, _flags = card_log.history_lines(self.survey, "urban")
        self.assertIn("Code approved it at the end of the run, from the reference "
                      "survey TST 2023 V02.", " ".join(" ".join(lines_of).split()))
        self.assertNotIn("You approved it.", lines_of)
        self.events = (live, rebuilt, lines_of)

    def test_a_record_of_another_approval_gives_no_code_event(self):
        self.assertIsNone(card_log.code_approval_payload({"approved_by": "person"}))
        self.assertIsNone(card_log.code_approval_payload(None))
        self.assertIn("code_approval", card_log.EVENT_TYPES)


# ---------------------------------------------------------------------------
# the four faults of the talk
# ---------------------------------------------------------------------------


class TheTalkFaultTests(agent.AgentCase):
    def test_a_cut_that_cannot_rewind_keeps_the_turns_of_the_talk(self):
        # Fault a. Message 1 is answered. Message 2 is cut, and the runner
        # cannot rewind (chain_lost), so the talk starts a new session for
        # message 3. That session gets message 1 in earlier_messages, and
        # message 3 gets the number 2. Before, it got no turn and the
        # number 1.
        cut = "This message is cut."
        script = agent.AgentScript()
        real = card_conversation.CardConversation.ask

        def ask(self, message, **options):
            if message == cut:
                self.chain_lost = True
                raise card_conversation.MessageCut()
            return real(self, message, **options)

        with mock.patch.object(card_conversation.CardConversation, "ask", ask):
            code, lines, text = self.run_geo(script, "yes", "s", agent.QUESTION,
                                             cut, LATER, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.CUT_LINE, text)
        first, second = agent.talks(script)
        self.assertNotIn("earlier_messages", first["opening"])
        self.assertEqual([{"number": 1, "person_message": agent.QUESTION,
                           "reply": agent.REPLY}],
                         second["opening"]["earlier_messages"])
        self.assertEqual(LATER, second["opening"]["person_message"])
        self.assertEqual(2, second["opening"]["person_message_number"])

    def test_the_reason_of_an_earlier_message_does_not_show(self):
        # Fault b. Message 1 submits a refused proposal with a reason;
        # message 2 submits a good one with no reason and no reply. The
        # reason of message 1 shows nowhere, and the revision takes the
        # message of the person as its reason.
        script = agent.AgentScript({
            agent.CHANGE: [(None, [agent.submit(agent.broken(), reason_for_change=REASON)])],
            agent.SECOND: [(None, [agent.submit()])]})
        script.talk_reply = card_conversation.FINISHED
        code, lines, text = self.run_geo(script, "yes", "s", agent.CHANGE,
                                         agent.SECOND, "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.REVISED, text)
        self.assertNotIn(REASON, text)
        accepted, = [event for event in events_of(self.work, "subnatid1")
                     if event["event"] == "revision_accepted"]
        self.assertEqual((agent.SECOND, card_log.REASON_PERSON),
                         (accepted["payload"]["reason_for_change"],
                          accepted["payload"]["reason_source"]))

    def test_a_reason_of_the_same_message_still_shows(self):
        # The other direction of fault b: the reason of the accepted
        # submission shows, as before.
        script = agent.AgentScript({agent.CHANGE: [
            (None, [agent.submit(reason_for_change=REASON)])]})
        script.talk_reply = card_conversation.FINISHED
        code, lines, text = self.run_geo(script, "yes", "s", agent.CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn(REASON, text)

    def test_a_declined_comparison_prints_no_status_line(self):
        # Fault d. Message 1 says no to the token question, and message 2
        # says yes. Only message 2 shows the status line, after the question.
        opener = compare_tests.Opener(wdi={"SP.POP.TOTL": [(2024, 1000.0)]})
        search = (benchmark_tools.SEARCH_ILOSTAT_TOOL, {"words": "labour force"})
        script = agent.AgentScript({agent.QUESTION: [(None, [search])],
                                    agent.SECOND: [(None, [search])]}, interim=False)
        with mock.patch.object(benchmark_tools, "OPENER", opener):
            code, lines, text = self.run_geo(script, "yes", "s", agent.QUESTION, "",
                                             agent.SECOND, "yes", "", "a", "a")
        self.assertEqual(0, code, text)
        status = "  Searching the ILOSTAT series"
        self.assertEqual(1, lines.count(status), text)
        asked = [index for index, line in enumerate(lines)
                 if stored_compare.CALL_LEAD in line]
        self.assertEqual(2, len(asked))
        self.assertGreater(lines.index(status), asked[1])


class TheNoteDateTests(unittest.TestCase):
    """Fault c: the reference of a mark of a note names the date of the
    note."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)

    fill = directed_tests.TheFillTests.fill
    saved = directed_tests.TheFillTests.saved

    def test_a_saved_note_gives_its_own_date(self):
        note = section_session.ReviewNote(directed_tests.FIRST, "2026-10-20")
        result, _runners = self.fill(directed_tests.marked(), review_feedback=note)
        self.assertIn("urban", result.accepted)
        self.assertEqual(["note of 2026-10-20"],
                         directed_tests.references(result.accepted["urban"].proposal))
        task = json.loads(next(self.root.rglob("task.json")).read_text())
        self.assertEqual("2026-10-20", task[section_session.NOTE_DATE_FIELD])

    def test_a_note_with_no_date_gives_the_date_of_the_fill(self):
        result, _runners = self.fill(directed_tests.marked(),
                                     review_feedback=directed_tests.FIRST)
        self.assertEqual([f"note of {TODAY}"],
                         directed_tests.references(result.accepted["urban"].proposal))
        task = json.loads(next(self.root.rglob("task.json")).read_text())
        self.assertEqual(TODAY, task[section_session.NOTE_DATE_FIELD])

    def test_the_note_reader_gives_the_date_of_the_record(self):
        self.assertEqual("2026-10-20", section_session.note_date(
            section_session.ReviewNote("A note.", "2026-10-20")))
        self.assertIsNone(section_session.note_date(
            section_session.ReviewNote("A note.", "not a date")))
        self.assertIsNone(section_session.note_date("A plain note."))
        self.assertEqual("A note.", str(section_session.ReviewNote("A note.")))


# ---------------------------------------------------------------------------
# the talk schema, the caps and the card facts
# ---------------------------------------------------------------------------


class TheSchemaAndFactTests(unittest.TestCase):
    def test_the_talk_schema_keeps_the_code_only_shapes_with_their_line(self):
        schema = proposal_transport.load_output_schema("hsize")
        shapes = schema["properties"]["construction"]["oneOf"]
        code_only = [shape for shape in shapes if shape.get("x-code-only") is True]
        self.assertTrue(code_only)
        talk = section_session.talk_schema(schema)["properties"]["construction"]["oneOf"]
        self.assertEqual(len(shapes), len(talk))
        for shape in talk:
            if shape.get("x-code-only") is True:
                self.assertEqual(section_session.CODE_ONLY_LINE, shape["description"])
        self.assertIn("Use it only when the person asks", section_session.CODE_ONLY_LINE)
        # The fill keeps its schema with no code-only shape.
        fill = section_session.model_schema(schema)["properties"]["construction"]["oneOf"]
        self.assertEqual(len(shapes) - len(code_only), len(fill))
        self.assertTrue(card_conversation.CardConversation.CODE_ONLY_SHAPES)
        self.assertFalse(section_session.SectionFillSession.CODE_ONLY_SHAPES)

    def test_a_note_of_5000_characters_is_saved_for_a_retry(self):
        # The three caps of 4,000 characters are gone: save_retry, the
        # feedback of a local failure and the check of a saved retry.json.
        case = conversation_tests.ReviewCallbackTests(
            methodName="test_s_with_a_callback_opens_it_and_saves_no_retry")
        case.setUp()
        self.addCleanup(case.doCleanups)
        review.persist_checked_attempt(case.root, case.case.checked("fail"))
        note = ("Use the labels. " * 320)[:5000].strip()
        path = review.save_retry(case.root, note)
        self.assertEqual(note, json.loads(path.read_text())["instructions"])
        self.assertEqual("retry", review.inspect_attempt(case.root).decision)
        feedback = review._failure_retry_feedback({"safe_explanation": "x" * 46},
                                                  "y" * 5000)
        self.assertTrue(feedback.endswith("Human review: " + "y" * 5000))
        # The other direction: a blank note is still refused.
        with self.assertRaises(review.ProposalReviewError):
            review.save_retry(case.root, "   ")

    def test_the_card_facts_hold_only_the_findings_that_the_card_shows(self):
        checker = {"report": {"findings": [
            {"check": "evidence", "status": "review", "message": "Quotes."},
            {"check": "unmapped_stored_codes", "status": "review",
             "message": "2 in-scope rows of q1 (Q1) hold a stored code that the "
                        "code map of Q1 does not list.",
             "metrics": {"affected_rows": 2}},
            {"check": "type_domain", "status": "fail", "message": "Type."},
            {"check": "mapping", "status": "pass", "message": "Ran."}]}}
        self.assertEqual(["unmapped_stored_codes", "type_domain"],
                         [item["check"] for item in review.card_findings(checker)])
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _p: None)
        lines = review.check_flag_lines(screen, {"scope": {"row_unit": "person"}},
                                        checker)
        joined = " ".join(" ".join(lines).split())
        self.assertIn("2 in-scope rows of q1 (Q1) hold a stored code that the code "
                      "map of Q1 does not list.", joined)


class TheCodeOnlyGateTests(unittest.TestCase):
    """section_run._cannot_run: a model proposal with a code-only operation
    runs only when the person directed the whole construction. A code
    attempt runs as before. The proposal is the hsize count that code
    writes (test_hsize_count.count_proposal)."""

    def gate(self, proposal: dict, origin: str = "fill"):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            attempt = Path(folder) / "a-1"
            attempt.mkdir()
            (attempt / "proposal.json").write_text(json.dumps(proposal))
            (attempt / "task.json").write_text(json.dumps({"origin": origin}))
            return section_run._cannot_run(attempt)

    @staticmethod
    def proposal(*refs: str, item: bool = True) -> dict:
        import test_hsize_count as hsize
        proposal = hsize.count_proposal()
        if item:
            proposal["evidence"].append({"id": "person-1", "kind": "person_instruction",
                                         "reference": "card talk of 2026-10-27, message 1",
                                         "page": None, "quote": None})
        proposal["construction"]["evidence_refs"] += list(refs)
        return proposal

    def test_a_model_count_with_no_mark_gets_the_code_only_card(self):
        reason = section_run.constructions.code_only_reason("household_count")
        self.assertEqual(("calculation_or_derivation", [], reason),
                         self.gate(self.proposal(item=False)))
        # An item that no part cites marks no part, so the card stays.
        self.assertEqual(("calculation_or_derivation", [], reason),
                         self.gate(self.proposal()))

    def test_a_model_count_that_the_person_directed_runs(self):
        self.assertIsNone(self.gate(self.proposal("person-1")))

    def test_a_code_count_runs_with_no_mark(self):
        self.assertIsNone(self.gate(self.proposal(item=False), origin="code_built"))

    def test_a_cited_item_of_another_kind_marks_no_part(self):
        proposal = self.proposal("e9", item=False)
        proposal["evidence"].append({"id": "e9", "kind": "profile", "reference": "hhid",
                                     "page": None, "quote": None})
        self.assertIsNotNone(self.gate(proposal))


class TheNoLabelTests(unittest.TestCase):
    def test_the_new_texts_hold_no_internal_label(self):
        for text in (review.DIRECTED_WORDS, proposal_transport.DIRECTED_TYPE_RULE,
                     section_session.CODE_ONLY_LINE,
                     "Code approved it at the end of the run"):
            with self.subTest(text=text):
                self.assertNotIn("—", text)
                self.assertNotRegex(text, r"\b(RG|PC|SC|RX|TL)-\d")
                self.assertNotIn("...", text)


if __name__ == "__main__":
    unittest.main()
