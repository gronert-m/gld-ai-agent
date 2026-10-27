"""The mark of the person: the structure check of person_instruction.

Added (2026-10-27, the card agent). Owner, 2026-10-26: "Override that! I'm
already telling you what to do. Don't add a check on what I'm saying. I'm
responsible for harmonization, not you." The agent marks a part that the
person directed with an evidence item of kind person_instruction and the
reference "message n". Code reads no word of a message: it checks the
structure only (proposal_transport._person_evidence, design section 4.2).
A session with no person refuses every mark, a reference must name a
message of the session, and code writes the reference with the UTC date.

These are the tests of design section 9.1 item 7 (a message of 5,000
characters) and section 9.2 items 3 and 4 (a fill cannot mark its own
parts, and a mark must name a message of the talk), and the tests of the
note of a fill (PC-04 of the design). The skips of the checks for a marked
part come with a later build. Every column, code, label and message is
invented. No model call and no network call happen. Each rule is tested in
both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import card_log  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import proposal_transport  # noqa: E402
import section_session  # noqa: E402
import test_card_agent as agent  # noqa: E402
import test_section_session as session_tests  # noqa: E402

TALK = "card_conversation_task"
SUBMIT = proposal_transport.TOOL_NAME
REPAIR = proposal_transport.REPAIR_TOOL_NAME
TODAY = card_conversation._utc_date()
FIRST = "Use the labels of the dataset for urban."
SECOND = "Code 1 of Urban_Rural is urban: set it to 1."
# A message of 5,000 characters, with spaces, so the card log can keep it in
# parts at a space.
LONG = ("Use the labels of the dataset. " * 162)[:5000].strip() + " end"


def marked(reference="message 1", *, page=None, quote=None, row=0) -> dict:
    """The urban recode with one person_instruction item that one mapping
    row cites."""
    proposal = geo.urban_recode()
    proposal["evidence"].append({"id": "person-1", "kind": "person_instruction",
                                 "reference": reference, "page": page,
                                 "quote": quote})
    proposal["construction"]["mapping"][row]["evidence_refs"] = ["e1", "person-1"]
    return proposal


def draft(person: bool, messages=()):
    proposal = geo.urban_recode()
    session = proposal_transport.ProposalDraftSession(
        expected_variable="urban",
        proposal_schema=proposal_transport.load_output_schema("urban"),
        available_columns=["Urban_Rural"],
        expected_input_revision=proposal["input_revision"],
        expected_shared_payload_sha256=proposal["shared_payload_sha256"],
        expected_survey_id=proposal["survey_id"], expected_row_unit="person")
    session.person_basis = person
    session.person_messages = tuple(messages)
    return session


def references(proposal) -> list[str]:
    return [item["reference"] for item in proposal["evidence"]
            if item["kind"] == "person_instruction"]


# ---------------------------------------------------------------------------
# the structure check (proposal_transport._person_evidence)
# ---------------------------------------------------------------------------


class TheStructureTests(unittest.TestCase):
    TALK2 = (f"card talk of {TODAY}, message 1", f"card talk of {TODAY}, message 2")

    def test_a_session_with_no_person_refuses_a_mark_as_a_repairable_fault(self):
        session = draft(False)
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.submit({"variable": "urban", "proposal": marked()})
        self.assertIn(proposal_transport.PERSON_NO_PERSON, str(caught.exception))
        self.assertEqual(("/evidence/1/kind",), caught.exception.locations)
        # The draft waits for a repair: removing the mark makes it pass.
        accepted, _validation = session.repair({
            "variable": "urban", "base_revision": caught.exception.base_revision,
            "patch": [{"op": "remove", "path": "/evidence/1"},
                      {"op": "replace", "path": "/construction/mapping/0/evidence_refs",
                       "value": ["e1"]}]})
        self.assertEqual([], references(accepted))

    def test_a_person_with_no_message_refuses_a_mark(self):
        # person_basis True with no message, as a direct build could give.
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            draft(True, ()).submit({"variable": "urban", "proposal": marked()})
        self.assertIn(proposal_transport.PERSON_NO_PERSON, str(caught.exception))

    def test_a_mark_of_a_message_of_the_talk_gets_the_reference_of_code(self):
        accepted, validation = draft(True, self.TALK2).submit(
            {"variable": "urban", "proposal": marked("message 2")})
        self.assertTrue(validation["schema_valid"])
        self.assertEqual([self.TALK2[1]], references(accepted))
        # The text that code wrote passes again, as in a later repair.
        again, _validation = draft(True, self.TALK2).submit(
            {"variable": "urban", "proposal": marked(self.TALK2[0])})
        self.assertEqual([self.TALK2[0]], references(again))
        # " Message 1 " is "message 1".
        spaced, _validation = draft(True, self.TALK2).submit(
            {"variable": "urban", "proposal": marked(" Message 1 ")})
        self.assertEqual([self.TALK2[0]], references(spaced))

    def test_a_mark_of_message_5_in_a_talk_of_2_messages_is_refused(self):
        # 9.2 item 4, at the transport.
        for reference in ("message 5", "message 0", "the person", "note of 2026-10-27",
                          f"card talk of {TODAY}, message 9"):
            with self.subTest(reference=reference):
                with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
                    draft(True, self.TALK2).submit(
                        {"variable": "urban", "proposal": marked(reference)})
                self.assertIn(proposal_transport.PERSON_BAD_REFERENCE.format(count=2),
                              str(caught.exception))
                self.assertEqual(("/evidence/1/reference",),
                                 caught.exception.locations)

    def test_a_mark_holds_no_text_of_the_person(self):
        for page, quote in ((1, None), (None, "Code 1 is urban.")):
            with self.subTest(page=page, quote=quote):
                with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
                    draft(True, self.TALK2).submit(
                        {"variable": "urban",
                         "proposal": marked(page=page, quote=quote)})
                self.assertIn(proposal_transport.PERSON_NO_TEXT, str(caught.exception))

    def test_a_proposal_with_no_mark_passes_as_before(self):
        # The other direction: no person_instruction item, no check, in a
        # session with and with no person.
        for session in (draft(False), draft(True, self.TALK2)):
            accepted, validation = session.submit(
                {"variable": "urban", "proposal": geo.urban_recode()})
            self.assertTrue(validation["schema_valid"])
            self.assertEqual([], references(accepted))

    def test_a_repair_that_adds_a_mark_is_checked_too(self):
        session = draft(False)
        bad = geo.urban_recode()
        bad["construction"]["strategy"] = "invented_strategy"
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.submit({"variable": "urban", "proposal": bad})
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as again:
            session.repair({
                "variable": "urban", "base_revision": caught.exception.base_revision,
                "patch": [{"op": "replace", "path": "/construction/strategy",
                           "value": "recode_or_standardize"},
                          {"op": "add", "path": "/evidence/-",
                           "value": marked()["evidence"][-1]}]})
        self.assertIn(proposal_transport.PERSON_NO_PERSON, str(again.exception))


# ---------------------------------------------------------------------------
# 9.2 item 3: a fill cannot mark its own parts; the note of a fill can
# ---------------------------------------------------------------------------


class TheFillTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)

    def fill(self, proposal, **options):
        runners: list = []
        build = geo.write_geo_payload(self)
        result = section_session.run_section_fill(
            self.root, build, section="GEO", variables=["urban"],
            find=geo.good_find(), batch_id="b1", column_loader=lambda: {},
            runner_factory=geo.factory(runners, [[geo.call("urban", proposal)]]),
            **options)
        return result, runners

    def saved(self) -> list[dict]:
        return [json.loads(path.read_text()) for path in self.root.rglob("proposal.json")]

    def test_a_fill_that_cites_person_instruction_is_refused_and_saves_nothing(self):
        result, runners = self.fill(marked())
        self.assertIn("urban", result.failed)
        self.assertEqual({}, result.accepted)
        reply = runners[0].replies[0][0]
        self.assertEqual("repair_required", reply["status"])
        self.assertIn(proposal_transport.PERSON_NO_PERSON, reply["detail"])
        for proposal in self.saved():
            self.assertEqual([], references(proposal))

    def test_a_fill_with_no_mark_is_accepted_as_before(self):
        result, _runners = self.fill(geo.urban_recode())
        self.assertIn("urban", result.accepted)

    def test_a_note_fill_can_mark_a_part_with_message_1(self):
        # The note of the person is the basis of the fill (PC-04): "message
        # 1" is accepted, and code writes "note of <UTC date>".
        result, runners = self.fill(marked(), review_feedback=FIRST)
        self.assertIn("urban", result.accepted)
        proposal = result.accepted["urban"].proposal
        self.assertEqual([f"note of {TODAY}"], references(proposal))
        # The prompt of the note fill names the mark.
        self.assertIn("`person_instruction`", runners[0].system)
        # A note fill still refuses message 2: the note is one message.
        other = TheFillTests(methodName="setUp")
        other.setUp()
        self.addCleanup(other.doCleanups)
        result, runners = other.fill(marked("message 2"), review_feedback=FIRST)
        self.assertIn("urban", result.failed)
        self.assertIn(proposal_transport.PERSON_BAD_REFERENCE.format(count=1),
                      runners[0].replies[0][0]["detail"])

    def test_a_note_of_5000_characters_goes_to_the_fill(self):
        # 9.1 item 7, the note of a fill: no length cap.
        result, runners = self.fill(geo.urban_recode(), review_feedback=LONG)
        self.assertIn("urban", result.accepted)
        opening = json.loads(runners[0].texts[0])
        self.assertEqual(LONG, opening["human_review_feedback"])
        self.assertGreater(len(LONG), 4000)
        # The other direction: a blank note is refused.
        with self.assertRaises(section_session.SectionSessionError):
            self.fill(geo.urban_recode(), review_feedback="   ")


# ---------------------------------------------------------------------------
# the talk: 9.1 item 7 and 9.2 item 4 on the GEO run
# ---------------------------------------------------------------------------


class TheTalkTests(agent.AgentCase):
    def test_a_mark_that_names_message_5_in_a_talk_of_2_messages_is_refused(self):
        # 9.2 item 4. (C) Message 2 cites message 5: refused. (W) The repair
        # in the same message cites message 2: accepted, with the reference
        # of code.
        def second(opening, first, runner):
            def fixed(runner):
                base = runner.record["replies"][-1]["base_revision"]
                return (None, [(REPAIR, {"variable": "urban", "base_revision": base,
                                         "patch": [{"op": "replace",
                                                    "path": "/evidence/1/reference",
                                                    "value": "message 2"}]})])
            return [(None, [(SUBMIT, {"variable": "urban",
                                      "proposal": marked("message 5")})]), fixed]

        script = agent.AgentScript({FIRST: [(None, [])], SECOND: second})
        code, lines, text = self.run_geo(script, "yes", "a", "s", FIRST, SECOND, "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        refused, accepted = talk["replies"]
        self.assertEqual("repair_required", refused["status"])
        self.assertIn(proposal_transport.PERSON_BAD_REFERENCE.format(count=2),
                      refused["detail"])
        self.assertEqual("accepted", accepted["status"])
        revised = self.case.current("urban")
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual([f"card talk of {TODAY}, message 2"], references(proposal))
        self.assertIn(card_conversation.REVISED, text)

    def test_a_question_message_has_no_mark_and_the_card_keeps_its_rules(self):
        # The other direction of the talk: a proposal with no mark is the
        # proposal of before, and the reference list is empty.
        script = agent.AgentScript({FIRST: [(None, [(SUBMIT, {
            "variable": "urban", "proposal": geo.urban_recode()})])]})
        code, lines, text = self.run_geo(script, "yes", "a", "s", FIRST, "a")
        self.assertEqual(0, code, text)
        proposal = json.loads((self.case.current("urban") / "proposal.json").read_text())
        self.assertEqual([], references(proposal))

    def test_a_message_of_5000_characters_goes_to_the_agent_and_the_next_fill(self):
        # 9.1 item 7. (W) The talk sends the whole message, the new attempt
        # keeps it as human_review_feedback, the note reader of a later fill
        # accepts it, and the card log keeps it in parts with no cut.
        script = agent.AgentScript({LONG: [(None, [(SUBMIT, {
            "variable": "urban", "proposal": geo.urban_recode()})])]})
        code, lines, text = self.run_geo(script, "yes", "a", "s", LONG, "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        self.assertEqual(LONG, talk["opening"]["person_message"])
        revised = self.case.current("urban")
        task = json.loads((revised / "task.json").read_text())
        self.assertEqual(LONG, task["human_review_feedback"])
        self.assertEqual(LONG, section_session.load_review_feedback(
            revised, variable="urban", payload_revision=task["payload_revision"]))
        events = [json.loads(line) for line in
                  (self.work / card_log.LOG_NAME).read_text().splitlines()]
        parts = [event["payload"] for event in events
                 if event["event"] == "person_message"]
        self.assertEqual([2, 2], [part["parts"] for part in parts])
        self.assertEqual(LONG, "".join(part["text"] for part in parts))
        for event in events:
            self.assertEqual([], card_log.validate(event), event["event"])
        # (C) A message of 4,000 characters or fewer is one event.
        self.assertEqual(["a" * 4000], card_log.message_parts("a" * 4000))
        self.assertEqual(4001, len("".join(card_log.message_parts("a" * 4001))))


class TheMessagePartTests(unittest.TestCase):
    def test_the_parts_give_back_the_whole_text(self):
        text = ("word " * 2000).strip()
        parts = card_log.message_parts(text)
        self.assertEqual(text, "".join(parts))
        self.assertTrue(all(len(part) <= card_log.MESSAGE_PART for part in parts))
        self.assertTrue(all(part.endswith(" ") for part in parts[:-1]))
        self.assertEqual(["short"], card_log.message_parts("short"))
        # A word longer than a part is cut at the size, and nothing is lost.
        long_word = "x" * (card_log.MESSAGE_PART + 10)
        self.assertEqual(long_word, "".join(card_log.message_parts(long_word)))


if __name__ == "__main__":
    unittest.main()
