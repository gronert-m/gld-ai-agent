"""A change that the person directs in the card talk is flagged and not
blocked.

Added (2026-11-14, flag and do not block). Owner, 2026-11-13: "if i want to
change something thru the card agent it should not block me... Just flag
its an issue but not block me. The card agent should have a lot of
capabilities." A rule of the GLD contract that stops a change which the
person directed in whole now passes with no question. The card flags it
with "override:", and the do-file gets a "* Note:" line. A part that the
person did not direct, a protection stop and a fault of the form still
stop the change.

The talk test uses the GEO section run with the scripted runner of
test_card_agent.py, so no model call and no network call happen. Every
message, value, code and column is INVENTED.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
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
import checker_layer  # noqa: E402
import override_rules  # noqa: E402
import proposal_review  # noqa: E402
import proposal_transport  # noqa: E402
import section_run  # noqa: E402
import template_adapter  # noqa: E402
import test_automatic_run as automatic  # noqa: E402
import test_card_agent as agent  # noqa: E402
from test_card_override import (FIXED, FIXED_NOTE, FIXED_TEXT, Answers,  # noqa: E402
                                draft_session, fixed_region, flat, mark,
                                submit)
from test_constructions import context, mapping  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402

DIRECTED = f"{FIXED_TEXT} {override_rules.DIRECTED_LINE}"
PASSED = "JOIN_PARITY_PASSED"
NAN = float("nan")
# INVENTED: two source columns of the education code, a number and a text.
JOIN_COLUMNS = {"EduA": [3.0, 12.0, NAN, 7.0, 4.0], "EduB": ["B1", "", "C", " x ", "2"]}
JOIN_TYPES = {"EduA": "numeric", "EduB": "string"}


def join_draft(separator: str = " / ") -> dict:
    """INVENTED: the person asks to join EduA and EduB in educat_orig, and
    the agent marks the whole construction."""
    proposal = base("educat_orig")
    proposal["sources"] = [source("EduA"), source("EduB")]
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "join_text",
        "parts": [{"source_id": "EduA"}, {"source_id": "EduB"}],
        "separator": separator, "evidence_refs": ["e1"],
        "explanation": "INVENTED: join the two codes."}
    return mark(proposal)


def directed_join() -> tuple[dict, object]:
    """The accepted join of a card talk with a person, and its session."""
    session = draft_session("educat_orig", columns=tuple(JOIN_COLUMNS),
                            answers=Answers("no"))
    accepted, _validation = session.submit({"variable": "educat_orig",
                                            "proposal": join_draft()})
    return accepted, session


class TheDirectedChangeTests(agent.AgentCase):
    def test_a_directed_change_that_a_contract_rule_stops_applies_with_a_flag(self):
        # (W) The person asks for a fixed subnatid1. The contract does not
        # list a fixed value. Code applies the change with no question, the
        # card shows the flag, and the do-file gets the note.
        script = agent.AgentScript({FIXED: [(None, [submit(
            fixed_region(), reason_for_change="The person sets one region.")])]})
        code, _lines, text = self.run_geo(script, "yes", "s", FIXED, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        accepted = talk["replies"][-1]
        self.assertEqual("accepted", accepted["status"])
        self.assertEqual([DIRECTED], accepted["overridden"])
        self.assertNotIn(override_rules.ASK_ONE.strip(), flat(text))
        self.assertIn("subnatid1 approved", text)
        revised = self.case.current("subnatid1")
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual([FIXED_NOTE], [item["issue"] for item in
                                        override_rules.override_limitations(proposal)])
        self.assertIn(override_rules.CARD_TAG + FIXED_NOTE,
                      proposal_review._note_lines(proposal))
        self.assertIn("override:", text)
        notes = template_adapter._note_lines(proposal)
        self.assertTrue(any(FIXED_NOTE[:40] in line for line in notes), notes)
        # CHANGED (2026-11-14, early fixes): no question ran, but the person
        # directed the change, so code writes the override record with the
        # answer "directed", the receipt entry and one override_answered
        # event. Before, no record, no entry and no event followed.
        record = json.loads((revised / override_rules.RECORD_NAME).read_text())
        self.assertEqual([], override_rules.validate_record(record))
        self.assertEqual(("directed", []), (record["answer"], record["typed"]))
        self.assertEqual(FIXED, record["person_words"])
        self.assertEqual(revised.name, record["new_attempt_id"])
        self.assertEqual([FIXED_NOTE], record["do_file_notes"])
        receipt = json.loads((revised / "acceptance.json").read_text())
        (entry,) = receipt["overrides"]
        self.assertEqual([], override_rules.validate_record(entry, "receipt_entry"))
        self.assertEqual(record["request_id"], entry["request_id"])
        events = card_log.read_events(card_log.log_path(self.case.survey))
        (answered,) = [event for event in events
                       if event["event"] in ("override_asked", "override_answered")]
        self.assertEqual("override_answered", answered["event"])
        self.assertEqual([], card_log.validate(answered))
        self.assertEqual(["You overrode 1 rule."], card_log._entry(answered))


class TheTransportTests(unittest.TestCase):
    def test_a_directed_change_passes_the_contract_rule_with_no_question(self):
        # (W) The contract_limit group: the transport applies the change.
        answers = Answers("no")
        session = draft_session("subnatid1", answers=answers)
        accepted, _validation = session.submit({"variable": "subnatid1",
                                                "proposal": fixed_region()})
        self.assertEqual([], answers.requests)
        self.assertEqual([FIXED_NOTE], [item["issue"] for item in
                                        override_rules.override_limitations(accepted)])
        self.assertEqual([DIRECTED], [entry["note"] for entry in session.override_granted])

    def test_the_not_applicable_line_becomes_a_review_with_the_flag(self):
        # (W) The not_applicable group: the deferred line of a directed change
        # becomes a review line with the override flag.
        proposal = fixed_region()
        findings = [{"check": "deferred", "status": "fail"}]
        self.assertEqual(1, override_rules.honor_overrides("subnatid1", proposal, findings))
        self.assertEqual("review", findings[0]["status"])
        self.assertIn("subnatid1 has values here", findings[0]["metrics"]["override"])
        # (C) With no mark of the person, the line keeps its status.
        quiet = [{"check": "deferred", "status": "fail"}]
        self.assertEqual(0, override_rules.honor_overrides("subnatid1", base("subnatid1"), quiet))
        self.assertEqual("fail", quiet[0]["status"])

    def test_a_directed_join_on_educat_orig_passes_the_schema_with_the_flag(self):
        # (W) The policy of educat_orig lists no calculation and no operation.
        # A directed join passes with the flag and no question.
        accepted, session = directed_join()
        self.assertEqual("join_text", accepted["construction"]["operation"])
        self.assertEqual(1, len(override_rules.override_limitations(accepted)))
        self.assertEqual([], session.override_ask.requests)
        (answer,) = [entry["note"] for entry in session.override_granted]
        self.assertTrue(answer.endswith(override_rules.DIRECTED_LINE))
        # (C) A separator that Stata cannot write stops the join.
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            draft_session("educat_orig", columns=tuple(JOIN_COLUMNS)).submit(
                {"variable": "educat_orig", "proposal": join_draft('"')})

    def test_a_part_that_the_person_did_not_direct_keeps_the_stop(self):
        # (C) The same change with no mark on the construction keeps the stop.
        proposal = fixed_region()
        proposal["construction"]["evidence_refs"] = ["e1"]
        answers = Answers("yes")
        session = draft_session("subnatid1", answers=answers)
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.submit({"variable": "subnatid1", "proposal": proposal})
        self.assertIn(FIXED_TEXT, str(caught.exception))
        self.assertIn(override_rules.MARK_LINE, str(caught.exception))
        self.assertEqual([], answers.requests)
        self.assertEqual([], session.override_granted)

    def test_a_protection_stop_and_a_form_fault_still_stop_a_directed_change(self):
        # (C) A fault of the form: the lstatus card runs no fixed value.
        lstatus = mark(base("lstatus"))
        lstatus["sources"] = []
        lstatus["domain"] = {"own_use_production": {"treatment": "INVENTED"}}
        lstatus["construction"] = {"strategy": "fixed_value_or_metadata", "value": 1,
                                   "context_basis": "INVENTED", "evidence_refs": ["p1"],
                                   "explanation": "INVENTED"}
        session = draft_session("lstatus", answers=Answers("yes"))
        session.runtime_strategies = tuple(card_conversation.LSTATUS_STRATEGIES)
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.submit({"variable": "lstatus", "proposal": lstatus})
        self.assertIn("The app cannot run a fixed value for lstatus.", str(caught.exception))
        # (C) A shape fault: a construction with no value.
        shape = fixed_region()
        del shape["construction"]["value"]
        session = draft_session("subnatid1", answers=Answers("yes"))
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            session.submit({"variable": "subnatid1", "proposal": shape})
        self.assertEqual([], session.override_granted)
        # (C) A protection stop: a mark in a turn with no person.
        quiet = draft_session("subnatid1", person=False, answers=Answers("yes"))
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            quiet.submit({"variable": "subnatid1", "proposal": fixed_region()})
        self.assertEqual([], quiet.override_granted)


class TheJoinTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
    def test_the_join_gives_the_same_rows_in_python_the_replay_and_stata(self):
        from test_construction_stata_parity import case_text, python_values  # noqa: PLC0415
        from test_run_stata_parity import run_stata  # noqa: PLC0415
        from test_template_adapter import both_forms  # noqa: PLC0415
        accepted, _session = directed_join()
        values, _unmapped = python_values(accepted, JOIN_COLUMNS, JOIN_TYPES, {}, {})
        # A blank part gives a blank result, and a text part keeps its spaces.
        self.assertEqual(["3 / B1", None, None, "7 /  x ", "4 / 2"], list(values))
        after = {"educat_orig": list(values)}
        replay = mapping(checker_layer.check_result(
            "educat_orig", JOIN_COLUMNS, after, proposal=copy.deepcopy(accepted),
            context=context(5, outside_executor=True)))
        self.assertEqual("pass", replay["status"])
        case = ("educat_orig join", lambda: copy.deepcopy(accepted), JOIN_COLUMNS,
                JOIN_TYPES, {}, {})
        text = both_forms(lambda: case_text([case])[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])


class TheJoinListTests(unittest.TestCase):
    """Only the card talk lists the text join. The fill schema has no shape
    for it, so a fill model that picks it gets a refusal."""

    def test_the_card_talk_lists_join_text_and_the_fill_does_not(self):
        import section_session  # noqa: PLC0415
        self.assertNotIn("join_text", section_session.EXECUTABLE_OPERATIONS)
        names = ["int_year", "educat_orig", "industry_orig", "occup_orig",
                 "industry_orig_2", "occup_orig_2"]
        fill = object.__new__(section_session.SectionFillSession)
        talk = object.__new__(card_conversation.CardConversation)
        fill.variables = talk.variables = names
        year = {"int_year": ["date_year", "arithmetic"]}
        self.assertEqual(year, fill.runtime_operations())
        self.assertEqual({**year, **{name: ["join_text"] for name in names[1:]}},
                         talk.runtime_operations())

    def test_a_bad_part_of_the_join_names_the_source_column(self):
        import proposal_executor  # noqa: PLC0415
        from test_construction_stata_parity import python_values  # noqa: PLC0415
        accepted, _session = directed_join()
        with self.assertRaisesRegex(proposal_executor.ProposalExecutionError,
                                    "^The source column EduA holds a number with a fraction$"):
            python_values(accepted, {"EduA": [3.5], "EduB": ["x"]}, JOIN_TYPES, {}, {})


class TheAnswerTests(unittest.TestCase):
    def test_the_answer_to_the_agent_names_the_rule_in_plain_words(self):
        fault = {"rule_id": override_rules.CONTRACT_LIST,
                 "strategy": "calculation_or_derivation",
                 "allowed": ["verified_gld_variable_retained", "direct_copy",
                             "recode_or_standardize"]}
        answer = override_rules.directed_answer(fault, "educat_orig")
        self.assertTrue(answer.startswith("The GLD contract of educat_orig does not list"))
        self.assertTrue(answer.endswith("Applied because the person asked. The card flags it."))
        for word in ("strategy", "schema"):
            self.assertNotIn(word, answer.lower())


class TheGroupCardCase(automatic.AutomaticRunCase):
    """One section run of the INVENTED survey of tests/test_automatic_run.py
    with [s] on a card. A scripted runner plays the agent of the talk."""

    def run_section(self, section, cards, talk):
        """Run ``section``. A card in ``cards`` takes its answers in order,
        then [k]. The box of a talk takes the next line of ``talk``."""
        cards = {name: list(answers) for name, answers in cards.items()}
        talk = list(talk)
        lines: list[str] = []

        def ask(prompt):
            if prompt == card_conversation.TALK_QUESTION or prompt.startswith("Ask the agent"):
                answer = talk.pop(0) if talk else ""
            elif prompt.rstrip().endswith(">"):
                held = cards.get(prompt.rstrip().rstrip(">").rstrip())
                answer = held.pop(0) if held else "k"
            else:
                answer = ""
            lines.append(prompt + answer)
            if len(lines) > 400:
                raise AssertionError("The run asked too many questions.")
            return answer

        with mock.patch.object(card_conversation, "KEYS", lambda: None):
            code = section_run.run(self.survey, section=section, say=lines.append,
                                   ask=ask, runner_factory=self.script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        return text


class TheDirectedChangeOnAGroupCardTests(TheGroupCardCase):
    """[s] on the card of the survey constants of the INVENTED survey. The
    person directs a recode of the INVENTED column Region for veralt. The
    contract of veralt lists no recode, so the change applies with the flag.
    veralt is not the first member of the card."""

    def test_the_override_record_names_the_member_that_changed(self):
        def talk_with(_opening, first):
            members = first["card"].get("members") or {}
            if "veralt" not in members:
                return []
            proposal = copy.deepcopy(members["veralt"]["proposal"])
            proposal["sources"] = [{"id": "Region", "kind": "raw_answer",
                                    "missing_codes": []}]
            proposal["construction"] = {
                "strategy": "recode_or_standardize", "source_id": "Region",
                "mapping": [{"source_codes": [code], "target": f"V0{code}",
                             "evidence_refs": ["e1"]} for code in (1, 2, 3)],
                "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
                "explanation": "One value for each region (INVENTED)."}
            mark(proposal)
            return [("submit_variable_proposal",
                     {"variable": "veralt", "proposal": proposal,
                      "reason_for_change": "The person asks for it (INVENTED)."})]

        self.script.talk_with = talk_with
        lines = self.run_section("SUR", {"survey constants": ["s", "a"]},
                                 ["Give veralt one value for each region.", ""])
        replies = [reply for reply in self.script.sessions[-1]["replies"]
                   if isinstance(reply, dict)]
        self.assertEqual(["accepted"], [reply.get("status") for reply in replies], lines)
        attempts = self.work / "variables" / "veralt" / "attempts"
        records = sorted(attempts.glob("*/override.json"))
        self.assertEqual(1, len(records), lines)
        record = json.loads(records[0].read_text(encoding="utf-8"))
        # The record and the card log name veralt and an attempt of veralt.
        self.assertEqual("veralt", record["card"]["variable"])
        self.assertTrue((attempts / record["card"]["attempt_id"]).is_dir(), record["card"])
        history = {name: "\n".join(card_log.history_lines(self.survey, name)[0])
                   for name in ("harmonization", "veralt")}
        self.assertIn("You overrode 1 rule.", history["veralt"])
        # The other direction: the first member of the card gets no override.
        self.assertNotIn("overrode", history["harmonization"])


if __name__ == "__main__":
    unittest.main()
