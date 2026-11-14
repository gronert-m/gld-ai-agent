"""A patch of the proposal of the card in the card talk.

Added (2026-11-12, patch of the card proposal). Owner, 2026-11-12: "Ok so
lets add the patch thing". The design is option 4.2 of
gld-designs/agent-efficiency/BRAINSTORM.md. In the card talk the agent can
send repair_variable_proposal with base_revision 0. Code applies the patch
to a copy of the proposal of the card and runs every check of a whole
proposal. When the checks refuse it, the proposal of the card stays.

The talk tests use the GEO section run of test_section_run.py with the
scripted runner of test_card_agent.py, so no model call and no network call
happen. Every message, code and label is INVENTED.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import card_log  # noqa: E402
import override_rules  # noqa: E402
import proposal_transport  # noqa: E402
import test_card_agent as agent  # noqa: E402
import test_card_override as override_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402

# INVENTED messages of the person and an INVENTED label.
CHANGE = "Map code 3 to region 2."
SECOND = "Map code 2 to region 1."
NEW_THREE = "2 - Beta"
NEW_TWO = "1 - Alpha"
CARD = proposal_transport.CARD_REVISION
# The parts of a card event that differ between two runs by design: the
# ids, the times, the run and the attempt names, and the cost.
_RUN_PARTS = ("event_id", "at", "run_id", "attempt_id", "parent_attempt_id")
_ATTEMPT = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9]{6}-[A-Z0-9_]+(-[a-z]+)?-[0-9a-f]{8}")


def patch(operations, base=CARD, **extra) -> tuple[str, dict]:
    return (agent.REPAIR, {"variable": "subnatid1", "base_revision": base,
                           "patch": operations, **extra})


def three(target=NEW_THREE) -> list[dict]:
    """The patch that changes the target of code 3 only."""
    return [{"op": "replace", "path": "/construction/mapping/2/target",
             "value": target}]


def with_target(proposal, index, target) -> dict:
    proposal = copy.deepcopy(proposal)
    proposal["construction"]["mapping"][index]["target"] = target
    return proposal


def card_of(opening) -> dict:
    return copy.deepcopy(opening["card"]["proposal"])


def size(call) -> int:
    """The characters of one tool call of the model: its name and its
    arguments as compact JSON."""
    name, arguments = call
    return len(name) + len(json.dumps(arguments, separators=(",", ":")))


def plain(value):
    """A record with the names of the attempts and the times taken out."""
    text = _ATTEMPT.sub("ATTEMPT", json.dumps(value, sort_keys=True))
    # CHANGED (2026-11-12, join of release 24): the name of a talk
    # transcript starts with the UTC time of the talk
    # (talk_transcript.py), so that time is taken out too.
    text = re.sub(r"[0-9]{8}-[0-9]{6}-ATTEMPT", "TIME-ATTEMPT", text)
    text = re.sub(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+(Z|\+00:00)?", "TIME", text)
    # Each run has its own folder, so the hashes of its payload and files
    # differ. The tests compare each proposal with its own card instead.
    text = re.sub(r"[0-9a-f]{64}", "SHA", text)
    return json.loads(text)


class PatchCase(agent.AgentCase):
    def events(self):
        return card_log.read_events(card_log.log_path(self.case.survey))

    def other_case(self):
        """A second GEO run in its own folder, for the whole proposal."""
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def run_in(self, case, script, *answers):
        saved = self.case
        self.case = case
        try:
            return self.run_geo(script, *answers)
        finally:
            self.case = saved


class ThePatchTests(PatchCase):
    def test_a_patch_of_one_code_gives_the_revision_of_the_whole_proposal(self):
        # (W) The agent sends a patch of one target. The runtime accepts a
        # revision with only that change. A second run sends the whole
        # proposal with the same change: the proposal, the records, the
        # card log events and the card are the same.
        calls = {}

        def by_patch(opening, first, runner):
            calls["card"] = card_of(opening)
            calls["patch"] = patch(three(), reason_for_change=agent.REASON)
            return [(None, [calls["patch"]])]

        def by_whole(opening, first, runner):
            calls["other_card"] = card_of(opening)
            calls["whole"] = agent.submit(with_target(card_of(opening), 2, NEW_THREE),
                                          reason_for_change=agent.REASON)
            return [(None, [calls["whole"]])]

        patched = agent.AgentScript({CHANGE: by_patch})
        code, lines, text = self.run_geo(patched, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        other = self.other_case()
        whole = agent.AgentScript({CHANGE: by_whole})
        code, other_lines, other_text = self.run_in(other, whole, "yes", "s", CHANGE,
                                                    "a", "a")
        self.assertEqual(0, code, other_text)
        (talk,) = agent.talks(patched)
        (whole_talk,) = agent.talks(whole)
        self.assertEqual(["accepted"], [reply["status"] for reply in talk["replies"]])
        self.assertEqual(whole_talk["replies"], talk["replies"])
        # Only the target of code 3 changed.
        revised = self.case.current("subnatid1")
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual(with_target(calls["card"], 2, NEW_THREE), proposal)
        # The same records as the whole proposal.
        other_revised = other.current("subnatid1")
        names = sorted(path.name for path in revised.iterdir())
        self.assertEqual(sorted(path.name for path in other_revised.iterdir()), names)
        other_proposal = json.loads((other_revised / "proposal.json").read_text())
        self.assertEqual(with_target(calls["other_card"], 2, NEW_THREE), other_proposal)
        self.assertEqual(plain(other_proposal), plain(proposal))
        for name in ("acceptance.json", "task.json", "checker.json"):
            with self.subTest(record=name):
                self.assertEqual(
                    plain(json.loads((other_revised / name).read_text())),
                    plain(json.loads((revised / name).read_text())))
        # The same card log events. Only the tool names differ: the
        # revision_submitted names the tool, the count of operations and
        # patch_of, and the agent_reply names the tools of the message.
        mine = [event for event in self.events()]
        theirs = card_log.read_events(card_log.log_path(other.survey))
        self.assertEqual([event["event"] for event in theirs],
                         [event["event"] for event in mine])
        for event in mine:
            self.assertEqual([], card_log.validate(event))

        def kept(events):
            return [plain({key: value for key, value in event.items()
                           if key not in _RUN_PARTS and key != "payload"}
                          | {"payload": {key: value for key, value in event["payload"].items()
                                         if key not in ("cost", "tools")}})
                    for event in events if event["event"] != "revision_submitted"]

        self.assertEqual(kept(theirs), kept(mine))
        (reply,) = [event for event in mine if event["event"] == "agent_reply"]
        self.assertEqual([agent.REPAIR], reply["payload"]["tools"])
        (submitted,) = [event for event in mine if event["event"] == "revision_submitted"]
        self.assertEqual({"tool": agent.REPAIR, "operations": 1,
                          card_log.PATCH_FIELD: card_log.PATCH_OF_CARD},
                         submitted["payload"])
        (whole_submitted,) = [event for event in theirs
                              if event["event"] == "revision_submitted"]
        self.assertNotIn(card_log.PATCH_FIELD, whole_submitted["payload"])
        (accepted,) = [event for event in mine if event["event"] == "revision_accepted"]
        self.assertEqual(agent.REASON, accepted["payload"]["reason_for_change"])
        # The same card on the screen, from the revised line to the end.
        start = lines.index("ok    " + card_conversation.REVISED)
        other_start = other_lines.index("ok    " + card_conversation.REVISED)
        self.assertEqual(plain(other_lines[other_start:]), plain(lines[start:]))
        self.assertIn(NEW_THREE, text[text.index(card_conversation.REVISED):])
        # The output of the model: the patch call is small.
        patch_chars, whole_chars = size(calls["patch"]), size(calls["whole"])
        print(f"\npatch call: {patch_chars:,} characters; "
              f"whole proposal call: {whole_chars:,} characters")
        self.assertLess(patch_chars * 5, whole_chars)

    def test_a_refused_patch_keeps_the_card_and_gives_the_refusal_of_a_whole_proposal(self):
        # (C) The patch sets an invented strategy. The checks refuse it with
        # the refusal that a whole proposal with the same change gets. The
        # card and its proposal stay, and no attempt is added.
        def plan(opening, first, runner):
            broken = card_of(opening)
            broken["construction"]["strategy"] = "invented_strategy"
            return [(None, [patch([{"op": "replace", "path": "/construction/strategy",
                                    "value": "invented_strategy"}])]),
                    (None, [agent.submit(broken)])]

        script = agent.AgentScript({CHANGE: plan})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        (before,) = self.attempts()
        by_patch, by_whole = talk["replies"]
        self.assertEqual("repair_required", by_patch["status"])
        self.assertEqual(by_whole["detail"], by_patch["detail"])
        self.assertEqual(by_whole["locations"], by_patch["locations"])
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertEqual([before], self.attempts())
        self.assertEqual(before, self.case.current("subnatid1"))
        self.assertEqual(card_of(talk["opening"]),
                         json.loads((before / "proposal.json").read_text()))
        refused = [event for event in self.events() if event["event"] == "revision_refused"]
        self.assertEqual(2, len(refused))
        self.assertEqual(refused[1]["payload"]["message"], refused[0]["payload"]["message"])

    def test_after_a_refused_patch_the_next_patch_starts_from_the_card(self):
        # (W) A refused patch does not change the base: the next patch of
        # revision 0 gives the card proposal with only its own change.
        calls = {}

        def plan(opening, first, runner):
            calls["card"] = card_of(opening)
            return [(None, [patch([{"op": "replace", "path": "/construction/strategy",
                                    "value": "invented_strategy"}])]),
                    (None, [patch(three())])]

        script = agent.AgentScript({CHANGE: plan})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        self.assertEqual(["repair_required", "accepted"],
                         [reply["status"] for reply in talk["replies"]])
        proposal = json.loads((self.case.current("subnatid1") / "proposal.json").read_text())
        self.assertEqual(with_target(calls["card"], 2, NEW_THREE), proposal)

    def test_a_refused_patch_can_be_repaired_as_a_draft(self):
        # (W) The repair of a refused draft works as before: the agent names
        # the base_revision of the refusal.
        def fixed(runner):
            base = runner.record["replies"][-1]["base_revision"]
            return (None, [patch([{"op": "replace", "path": "/construction/strategy",
                                   "value": "recode_or_standardize"}], base=base)])

        script = agent.AgentScript({CHANGE: [
            (None, [patch(three() + [{"op": "replace", "path": "/construction/strategy",
                                      "value": "invented_strategy"}])]),
            fixed]})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        first, second = talk["replies"]
        self.assertEqual("repair_required", first["status"])
        self.assertEqual(1, first["base_revision"])
        self.assertEqual("accepted", second["status"])
        proposal = json.loads((self.case.current("subnatid1") / "proposal.json").read_text())
        self.assertEqual(NEW_THREE, proposal["construction"]["mapping"][2]["target"])
        submitted = [event for event in self.events() if event["event"] == "revision_submitted"]
        self.assertEqual([card_log.PATCH_OF_CARD, None],
                         [event["payload"].get(card_log.PATCH_FIELD) for event in submitted])

    def test_a_stale_revision_is_refused_and_nothing_changes(self):
        # (C) A patch of revision 7 names no current revision. Code refuses
        # it with the stale text, and the card stays. Then a refused draft
        # waits as revision 1, and a patch of revision 2 is stale too.
        def stale_after_draft(runner):
            return (None, [patch(three(), base=2)])

        script = agent.AgentScript({CHANGE: [
            (None, [patch(three(), base=7)]),
            (None, [patch([{"op": "replace", "path": "/construction/strategy",
                            "value": "invented_strategy"}])]),
            stale_after_draft]})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        (before,) = self.attempts()
        first, second, third = talk["replies"]
        self.assertEqual({"status": "refused", "reason": proposal_transport.STALE_PATCH.format(
            named="revision 7", held="")}, first)
        self.assertEqual("repair_required", second["status"])
        self.assertEqual("refused", third["status"])
        self.assertIn("revision 1 is the draft that waits for a repair", third["reason"])
        self.assertIn("Nothing changed.", third["reason"])
        self.assertEqual(card_of(talk["opening"]),
                         json.loads((before / "proposal.json").read_text()))

    def test_a_second_patch_works_on_the_result_of_the_first(self):
        # (W) Two talks on the card. The second talk patches the proposal
        # that the first patch made, so the card holds both changes.
        cards = []

        def first(opening, first_opening, runner):
            cards.append(card_of(opening))
            return [(None, [patch(three())])]

        def second(opening, first_opening, runner):
            cards.append(card_of(opening))
            return [(None, [patch([{"op": "replace",
                                    "path": "/construction/mapping/1/target",
                                    "value": NEW_TWO}])])]

        script = agent.AgentScript({CHANGE: first, SECOND: second})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "s", SECOND,
                                         "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(with_target(cards[0], 2, NEW_THREE), cards[1])
        proposal = json.loads((self.case.current("subnatid1") / "proposal.json").read_text())
        self.assertEqual(with_target(cards[1], 1, NEW_TWO), proposal)
        self.assertEqual(3, len(self.attempts()))

    def test_a_patch_that_needs_the_override_question_asks_it_as_a_whole_proposal(self):
        # (W) The person asks for one region on every row. The patch turns
        # the recode into a fixed value with the mark of the message. The
        # contract does not list a fixed value, so code asks the question,
        # and the yes applies the change with its override record.
        def plan(opening, first, runner):
            fixed = override_tests.fixed_region()
            return [(None, [patch([
                {"op": "replace", "path": "/sources", "value": []},
                {"op": "replace", "path": "/construction", "value": fixed["construction"]},
                {"op": "add", "path": "/evidence/-", "value": fixed["evidence"][-1]}])])]

        script = agent.AgentScript({override_tests.FIXED: plan})
        code, lines, text = self.run_geo(script, "yes", "s", override_tests.FIXED, "y",
                                         "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        (accepted,) = talk["replies"]
        self.assertEqual("accepted", accepted["status"])
        self.assertEqual([override_tests.FIXED_NOTE], accepted["overridden"])
        self.assertTrue(override_tests.shown(lines, override_tests.QUESTION_HEAD), text)
        revised = self.case.current("subnatid1")
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual([override_tests.FIXED_NOTE],
                         [item["issue"] for item in
                          override_rules.override_limitations(proposal)])
        self.assertEqual("yes", json.loads((revised / "override.json").read_text())["answer"])
        names = [event["event"] for event in self.events()]
        self.assertIn("override_asked", names)
        self.assertIn("override_answered", names)

    def test_a_no_to_the_override_question_keeps_the_card(self):
        # (C) The same patch with Enter at the question: the agent gets
        # override_declined, and the card stays.
        def plan(opening, first, runner):
            fixed = override_tests.fixed_region()
            return [(None, [patch([
                {"op": "replace", "path": "/sources", "value": []},
                {"op": "replace", "path": "/construction", "value": fixed["construction"]},
                {"op": "add", "path": "/evidence/-", "value": fixed["evidence"][-1]}])])]

        script = agent.AgentScript({override_tests.FIXED: plan})
        code, lines, text = self.run_geo(script, "yes", "s", override_tests.FIXED, "",
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        (declined,) = talk["replies"]
        self.assertEqual(override_rules.DECLINED_STATUS, declined["status"])
        self.assertEqual(1, len(self.attempts()))


class TheTransportTests(unittest.TestCase):
    def session(self, base=True):
        session = override_tests.draft_session("subnatid1", columns=("Region",))
        session.override_ask = None
        if base:
            session.set_base(self.card())
        return session

    @staticmethod
    def card():
        import geo_fixtures as geo  # noqa: PLC0415

        from test_schema_catalog import base  # noqa: PLC0415

        proposal = geo.subnatid1_recode()
        template = base("subnatid1")
        for key in ("input_revision", "shared_payload_sha256", "survey_id"):
            proposal[key] = template[key]
        return proposal

    def test_with_no_base_the_repair_reads_no_base_revision_as_before(self):
        # (C) A fill has no proposal of the card. A patch with no draft is
        # refused as before, and base_revision 0 does not reach a card.
        session = self.session(base=False)
        self.assertFalse(session.has_base)
        with self.assertRaises(proposal_transport.ProposalTransportError):
            session.repair({"variable": "subnatid1", "base_revision": 0,
                            "patch": three()})
        self.assertFalse(session.has_draft)

    def test_a_base_of_another_variable_gives_no_base(self):
        session = self.session(base=False)
        other = self.card()
        other["variable"] = "urban"
        session.set_base(other)
        self.assertFalse(session.has_base)
        session.set_base(None)
        self.assertFalse(session.has_base)

    def test_the_base_stays_after_an_accepted_and_a_refused_patch(self):
        session = self.session()
        card = copy.deepcopy(session._base)
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            session.repair({"variable": "subnatid1", "base_revision": 0, "patch": [
                {"op": "replace", "path": "/construction/strategy",
                 "value": "invented_strategy"}]})
        self.assertEqual(card, session._base)
        accepted, _validation = session.repair(
            {"variable": "subnatid1", "base_revision": 0, "patch": three()})
        self.assertEqual(card, session._base)
        self.assertEqual(NEW_THREE, accepted["construction"]["mapping"][2]["target"])
        self.assertEqual(2, session.revision)

    def test_a_stale_revision_and_a_bad_number_raise_stale_patch(self):
        session = self.session()
        for named in (3, True, "0", None):
            with self.subTest(named=named):
                with self.assertRaises(proposal_transport.StalePatch):
                    session.repair({"variable": "subnatid1", "base_revision": named,
                                    "patch": three()})
                self.assertFalse(session.has_draft)
                self.assertEqual(0, session.revision)


class TheToolTests(unittest.TestCase):
    def test_the_talk_repair_tool_names_the_card_and_the_fill_tool_keeps_its_bytes(self):
        fill = proposal_transport.repair_tool_schema(["subnatid1"])
        kept = copy.deepcopy(fill)
        talk = card_conversation.with_card_patch(fill)
        self.assertEqual(kept, fill)
        self.assertEqual(card_conversation.PATCH_DESCRIPTION, talk["description"])
        properties = talk["input_schema"]["properties"]
        self.assertEqual(0, properties["base_revision"]["minimum"])
        self.assertEqual(1, fill["input_schema"]["properties"]["base_revision"]["minimum"])
        self.assertEqual(card_conversation.REASON_SCHEMA,
                         properties[card_conversation.REASON_FIELD])
        self.assertEqual(card_conversation.REPLY_SCHEMA,
                         properties[card_conversation.REPLY_FIELD])
        self.assertEqual(["variable", "base_revision", "patch"],
                         talk["input_schema"]["required"])

    def test_the_prompt_names_the_patch_in_one_passage(self):
        text = card_conversation.TALK_PROMPT.read_text(encoding="utf-8")
        # CHANGED (2026-11-14, card procedure): the patch passage moved
        # into step 7 of the card procedure. Step 7 does not name the tool
        # repair_variable_proposal or base_revision 0. The text of the tool
        # keeps both, and the test of the tool above still checks them. The
        # test asserted "For a small change, send a patch of `card.proposal`
        # with `repair_variable_proposal` and `base_revision` 0.".
        self.assertIn("   Send a patch for a small change, and a whole proposal only for a\n"
                      "   new construction.", text)
        self.assertNotIn("—", text)

    def test_the_status_line_of_a_patch_names_the_card(self):
        words = card_conversation.CardConversation.status_words
        fake = mock.Mock()
        self.assertEqual("Changing the proposal of the card",
                         words(fake, agent.REPAIR, {"base_revision": 0}))
        self.assertEqual("Repairing the revised proposal",
                         words(fake, agent.REPAIR, {"base_revision": 1}))


if __name__ == "__main__":
    unittest.main()
