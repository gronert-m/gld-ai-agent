"""The override question on the variable card.

Added (2026-11-04, the override question). Owner, 2026-11-03: "if i spawn
an agent And the changes I want to make for that variable card violate some
kind of rule or it's not applicable, then I think we should be able to note
first during the proposal stage that, oh, that is not possible because of
this check ... And it should be asked somewhere in the variable card, do
you want to override this rule? This is not recommended, but would you like
to override this rule? And then if you say yes, then it will continue
giving the proposal based on what you said to the agent."

The tests cover the design gld-designs/rotation-panel-override/OVERRIDE.md
and the decisions of the lead of 2026-11-04: one question for all the rules
of one change; y or yes is yes, n, no or Enter is no, and other text gets
one more ask; the contract list takes an override for that draft only; the
person's marked parts pass the meaning rules with no question; a stop that
the program cannot pass takes no override.

The talk tests use the GEO section run of test_section_run.py with the
scripted runner of test_card_agent.py, so no model call and no network
call happen. Every message, value, code and column is INVENTED. Each rule is
tested in both directions.
"""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest import mock  # noqa: F401 - unittest.mock below

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import card_log  # noqa: E402
import checker_layer  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import override_rules  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import proposal_runtime  # noqa: E402
import proposal_transport  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402
import template_adapter  # noqa: E402
import test_card_agent as agent  # noqa: E402
from test_schema_catalog import age_exact, base, classification  # noqa: E402

# INVENTED messages of the person.
FIXED = "The survey covers one region. Set subnatid1 to 1 - North for every row."
DOLLAR = "Set subnatid1 to 1 - North $ for every row."
LABELS = "Use the region labels of the dataset."
REGION = "1 - North"
ASK_LINE = override_rules.ASK_ONE
QUESTION_HEAD = override_rules.QUESTION_ONE
FIXED_TEXT = ("The GLD contract of subnatid1 does not list a fixed value. It lists the "
              "GLD variable kept from the data, a copy, a recode or a calculation.")
FIXED_NOTE = ("subnatid1 is a fixed value here, although the GLD contract of subnatid1 "
              "does not list a fixed value.")


def shown(lines, text: str) -> bool:
    """True when one screen line is ``text``, with any indent."""
    return any(line.strip() == text.strip() for line in lines)


def flat(text: str) -> str:
    """The screen text with each run of spaces and line ends as one space,
    so a wrapped line reads as one sentence."""
    return " ".join(text.split())


def mark(proposal: dict, number: int = 1) -> dict:
    """The mark of message ``number`` on the whole construction."""
    proposal["evidence"].append({"id": "p1", "kind": "person_instruction",
                                 "reference": f"message {number}", "page": None,
                                 "quote": None})
    if isinstance(proposal.get("construction"), dict):
        proposal["construction"]["evidence_refs"] = ["p1"]
    return proposal


def fixed_region(value=REGION) -> dict:
    """INVENTED: the person sets subnatid1 to one region for every row, and
    the agent marks the whole construction."""
    proposal = geo.subnatid1_recode()
    proposal["sources"] = []
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": value,
        "context_basis": "INVENTED: the survey covers one region.",
        "evidence_refs": ["e1"], "explanation": "One region for every row."}
    return mark(proposal)


def marked_recode() -> dict:
    return mark(geo.subnatid1_recode())


def submit(proposal: dict, **extra) -> tuple[str, dict]:
    return agent.submit(proposal, **extra)


def output_schema(variable: str) -> dict:
    return json.loads((schema_catalog.ROOT / "output schema"
                       / f"output_{variable}.json").read_text())


def fixed_age(value=15) -> dict:
    """INVENTED: the person sets age to one value for every row."""
    proposal = age_exact()
    proposal["sources"] = []
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": value,
        "context_basis": "INVENTED: one age.", "evidence_refs": ["e1"],
        "explanation": "One age for every row."}
    return mark(proposal)


def isic_recode(crosswalk="available") -> dict:
    """INVENTED: the person says not to use the crosswalk and to keep the
    four-digit codes of the column as a recode."""
    proposal = mark(classification("industrycat_isic"))
    proposal["domain"]["crosswalk"] = {
        "availability": crosswalk,
        "reference": "INVENTED national table" if crosswalk == "available" else None,
        "reason": "INVENTED: a national table exists."}
    return proposal


ISIC_LIST_TEXT = ("The GLD contract of industrycat_isic does not list a fixed value. It "
                  "lists the GLD variable kept from the data, a copy, a recode or a "
                  "crosswalk.")
ISIC_CROSSWALK_TEXT = ("The GLD contract of industrycat_isic asks for a crosswalk when the "
                       "crosswalk is available.")


def isic_fixed(availability: str) -> dict:
    """INVENTED: the person sets industrycat_isic to one code for every
    row. ``availability`` is the crosswalk availability of the domain. With
    "available", the draft breaks the contract list and the crosswalk rule.
    With "not_needed", it breaks the contract list only."""
    proposal = isic_recode(availability)
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": "8610",
        "context_basis": "INVENTED: one industry.", "evidence_refs": ["p1"],
        "explanation": "INVENTED: one code."}
    return proposal


def held_list_override() -> list[dict]:
    """The receipt entries after a yes to the contract list for the fixed
    industrycat_isic of isic_fixed("not_needed")."""
    first = draft_session("industrycat_isic", answers=Answers("yes"))
    first.submit({"variable": "industrycat_isic", "proposal": isic_fixed("not_needed")})
    assert [entry["rule_id"] for entry in first.override_granted] == [
        override_rules.CONTRACT_LIST]
    return override_rules.with_answer(first.override_granted, attempt_id="a-1",
                                      sha256="0" * 64)


class Answers:
    """The fake override question of a transport test: it records each
    request and gives the scripted answers."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.requests: list[dict] = []

    def __call__(self, request):
        self.requests.append(dict(request))
        return self.answers.pop(0) if self.answers else "no"


def draft_session(variable: str, columns=("raw_value",), *, person=True,
                  answers: Answers | None = None) -> proposal_transport.ProposalDraftSession:
    """A real ProposalDraftSession of a card talk with a person, with the
    fake question."""
    template = base(variable)
    session = proposal_transport.ProposalDraftSession(
        expected_variable=variable, available_columns=sorted(columns),
        proposal_schema=output_schema(variable),
        expected_input_revision=template["input_revision"],
        expected_shared_payload_sha256=template["shared_payload_sha256"],
        expected_survey_id=template["survey_id"], expected_row_unit="person",
        expected_dependency_revisions={})
    session.person_basis = person
    session.person_messages = ("card talk of 2026-11-04, message 1",) if person else ()
    session.override_ask = answers if answers is not None else Answers("yes")
    session.runtime_strategies = tuple(section_session.EXECUTABLE_STRATEGIES)
    return session


# ---------------------------------------------------------------------------
# the card talk, end to end
# ---------------------------------------------------------------------------


class TheTalkTests(agent.AgentCase):
    def events(self, *names):
        return [event for event in card_log.read_events(card_log.log_path(self.case.survey))
                if event["event"] in names]

    def test_a_blocked_change_with_yes_is_applied_with_a_flag_a_record_and_a_note(self):
        # (W) The person asks for a fixed subnatid1. The contract does not
        # list a fixed value, so code asks one question on the card. The
        # person types y. The agent spends one request, the change is
        # applied, and [a] approves the card.
        script = agent.AgentScript({FIXED: [(None, [submit(
            fixed_region(), reason_for_change="The person sets one region.")])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "y", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        self.assertEqual(1, talk["requests"])
        accepted = talk["replies"][-1]
        self.assertEqual("accepted", accepted["status"])
        self.assertEqual([FIXED_NOTE], accepted["overridden"])
        # The question shows on the screen, before "Applying the change...".
        self.assertTrue(shown(lines, QUESTION_HEAD), text)
        self.assertIn("1. " + FIXED_TEXT, flat(text))
        self.assertTrue(shown(lines, ASK_LINE + "y"), text)
        self.assertIn(override_rules.YES_ONE, flat(text))
        self.assertLess(text.index(ASK_LINE), text.index(card_conversation.REVISED))
        self.assertIn("subnatid1 approved", text)
        # The saved proposal holds the override limitation, and the card
        # shows the flag line in NOTES.
        revised = self.case.current("subnatid1")
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual([FIXED_NOTE], [item["issue"] for item in
                                        override_rules.override_limitations(proposal)])
        self.assertIn(override_rules.CARD_TAG + FIXED_NOTE,
                      proposal_review._note_lines(proposal))
        self.assertIn("override:", text)
        # The record: override.json in the new attempt, the receipt entry,
        # and the two card log events. Each one is valid.
        record = json.loads((revised / "override.json").read_text())
        self.assertEqual([], override_rules.validate_record(record))
        self.assertEqual("yes", record["answer"])
        self.assertEqual(["y"], record["typed"])
        self.assertEqual(revised.name, record["new_attempt_id"])
        self.assertEqual([FIXED_NOTE], record["do_file_notes"])
        receipt = json.loads((revised / "acceptance.json").read_text())
        (entry,) = receipt["overrides"]
        self.assertEqual([], override_rules.validate_record(entry, "receipt_entry"))
        self.assertEqual(record["request_id"], entry["request_id"])
        asked, answered = self.events("override_asked", "override_answered")
        self.assertEqual(("code", "person"), (asked["actor"], answered["actor"]))
        self.assertEqual([], card_log.validate(asked))
        self.assertEqual([], card_log.validate(answered))
        self.assertEqual([], override_rules.validate_record(asked["payload"]))
        self.assertEqual([FIXED_TEXT], [block["text"] for block in asked["payload"]["blocks"]])
        # A rebuilt log gives the answer from override.json with the id of
        # the live event, so the merge keeps one event.
        rebuilt, _flags = card_log.rebuild(self.case.survey)
        (again,) = [event for event in rebuilt if event["event"] == "override_answered"]
        self.assertEqual(answered["event_id"], again["event_id"])
        self.assertEqual([], card_log.validate(again))
        self.assertEqual(["You overrode 1 rule."], card_log._entry(answered))
        # The do-file gets a plain note with no attribution.
        notes = template_adapter._note_lines(proposal)
        self.assertTrue(any(FIXED_NOTE[:40] in line for line in notes), notes)
        joined = " ".join(notes)
        for word in ("reviewer", "by you", "at your request", "Coded by"):
            self.assertNotIn(word, joined)

    def test_a_blocked_change_with_no_keeps_the_rule_and_the_agent_sends_a_form_that_runs(self):
        # (C) The person presses Enter. The agent gets override_declined,
        # and it sends the recode of the next request. No override is saved.
        script = agent.AgentScript({FIXED: [(None, [submit(fixed_region())]),
                                            (None, [submit(marked_recode())])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        first, second = talk["replies"]
        self.assertEqual(override_rules.DECLINED_STATUS, first["status"])
        self.assertEqual([FIXED_TEXT], first["rules"])
        self.assertEqual("accepted", second["status"])
        self.assertNotIn("overridden", second)
        self.assertIn(override_rules.NO_ONE, flat(text))
        revised = self.case.current("subnatid1")
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual([], override_rules.override_limitations(proposal))
        self.assertFalse((revised / "override.json").exists())
        self.assertNotIn("overrides", json.loads((revised / "acceptance.json").read_text()))
        (answered,) = self.events("override_answered")
        self.assertEqual("no", answered["payload"]["answer"])
        self.assertEqual([""], answered["payload"]["typed"])

    def test_the_kept_rule_gets_no_second_question_in_the_same_message(self):
        # (C) After a no, the same rule in the same message is a repair with
        # the kept-rule line, and no question comes again.
        script = agent.AgentScript({FIXED: [(None, [submit(fixed_region())]),
                                            (None, [submit(fixed_region())]),
                                            (None, [submit(marked_recode())])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "n", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        statuses = [reply["status"] for reply in talk["replies"]]
        self.assertEqual([override_rules.DECLINED_STATUS, "repair_required", "accepted"],
                         statuses)
        self.assertIn(override_rules.KEPT_RULE, talk["replies"][1]["detail"])
        self.assertEqual(1, text.count(ASK_LINE))

    def test_an_unclear_answer_gets_one_more_ask_and_a_yes_after_it_overrides(self):
        script = agent.AgentScript({FIXED: [(None, [submit(fixed_region())])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "ok keep it", "yes",
                                         "a", "a")
        self.assertEqual(0, code, text)
        self.assertTrue(shown(lines, override_rules.ASK_AGAIN + "yes"), text)
        self.assertIn(override_rules.YES_ONE, flat(text))
        record = json.loads((self.case.current("subnatid1") / "override.json").read_text())
        self.assertEqual(["ok keep it", "yes"], record["typed"])

    def test_a_form_and_a_rule_in_one_change_give_the_form_first_then_the_question(self):
        # Two blocks in one change: a dollar sign that Stata cannot write
        # (a form, no question) and the contract list. The form comes first
        # with its plain text. The next draft breaks only the rule, so the
        # question comes then.
        script = agent.AgentScript({DOLLAR: [
            (None, [submit(fixed_region("1 - North $"))]),
            (None, [submit(fixed_region())])]})
        code, lines, text = self.run_geo(script, "yes", "s", DOLLAR, "y", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        first, second = talk["replies"]
        self.assertEqual("repair_required", first["status"])
        self.assertIn("Stata cannot write a value of subnatid1 as it is.", first["detail"])
        self.assertEqual(["/construction/value"], first["locations"])
        self.assertEqual("accepted", second["status"])
        self.assertEqual(1, text.count(ASK_LINE))

    def test_a_block_that_cannot_be_overridden_asks_nothing(self):
        # (C) A text that Stata cannot write takes no override: the agent
        # gets the plain reason, no question shows, and nothing is saved.
        script = agent.AgentScript({DOLLAR: [(None, [submit(fixed_region("1 - North $"))])]})
        code, lines, text = self.run_geo(script, "yes", "s", DOLLAR, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        self.assertEqual(["repair_required"], [reply["status"] for reply in talk["replies"]])
        self.assertNotIn(ASK_LINE, text)
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertEqual([], self.events("override_asked", "override_answered"))
        self.assertEqual(1, len(self.attempts()))

    def test_a_change_with_no_block_asks_no_question(self):
        # (C) A change that the contract lists runs as before: no question,
        # no override, no record.
        script = agent.AgentScript({LABELS: [(None, [submit(marked_recode())])]})
        code, lines, text = self.run_geo(script, "yes", "s", LABELS, "a", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn(ASK_LINE, text)
        self.assertIn(card_conversation.REVISED, text)
        revised = self.case.current("subnatid1")
        self.assertFalse((revised / "override.json").exists())
        self.assertEqual([], self.events("override_asked", "override_answered"))

    def test_an_unmarked_draft_names_the_rule_and_the_mark_and_asks_nothing(self):
        # (C) The agent forgets the mark: the rule follows the agent, so the
        # repair names the rule and the mark, and no question comes.
        proposal = fixed_region()
        proposal["construction"]["evidence_refs"] = ["e1"]
        script = agent.AgentScript({FIXED: [(None, [submit(proposal)])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        (reply,) = talk["replies"]
        self.assertEqual("repair_required", reply["status"])
        self.assertIn(FIXED_TEXT, reply["detail"])
        self.assertIn(override_rules.MARK_LINE, reply["detail"])
        self.assertNotIn(ASK_LINE, text)

    def test_the_end_of_input_at_the_question_stops_the_message(self):
        script = agent.AgentScript({FIXED: [(None, [submit(fixed_region())]),
                                            (None, [submit(marked_recode())])]})
        script.talk_reply = card_conversation.FINISHED
        # The answer list runs out at the question: the end of input. The
        # message stops after the answer, so the second request never
        # comes, and the card keeps its proposal.
        _code, lines, _text = self.run_geo(script, "yes", "s", FIXED)
        (talk,) = agent.talks(script)
        self.assertEqual(1, talk["requests"])
        self.assertEqual(override_rules.DECLINED_STATUS, talk["replies"][0]["status"])
        self.assertIn(override_rules.NONE_ONE, flat("\n".join(lines)))
        self.assertEqual(1, len(self.attempts()))

    # The tests below come from the probes of the build check of 2026-11-04.

    def test_a_question_only_message_and_an_unmarked_listed_change_ask_nothing(self):
        # (C) The person asks a question (no submit), then asks for the
        # labels, and the agent sends a recode with no mark. No override
        # question shows, and no override event is written.
        question = "How many codes does the region column have?"
        change = "Use the labels."
        script = agent.AgentScript({question: [(None, [])],
                                    change: [(None, [submit(geo.subnatid1_recode())])]})
        code, lines, text = self.run_geo(script, "yes", "s", question, change, "a", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn(ASK_LINE.strip(), text)
        self.assertNotIn("override", text.casefold().replace("override_", ""))
        self.assertEqual([], self.events("override_asked", "override_answered"))

    def test_a_second_talk_with_the_same_value_keeps_the_override_with_no_question(self):
        # (W) After a yes, the person opens [s] again on the new card and
        # asks for the same fixed value. Code adds the override back from the
        # receipt, no second question comes, and the new receipt keeps the
        # entry.
        again = "Keep the one region and say why."
        script = agent.AgentScript({
            FIXED: [(None, [submit(fixed_region(), reason_for_change="INVENTED reason.")])],
            again: [(None, [submit(fixed_region(),
                                   reason_for_change="INVENTED reason two.")])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "y",
                                         "s", again, "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(ASK_LINE.strip()), text)
        statuses = [reply["status"] for talk in agent.talks(script)
                    for reply in talk["replies"]]
        self.assertEqual(["accepted", "accepted"], statuses, text)
        current = self.case.current("subnatid1")
        receipt = json.loads((current / "acceptance.json").read_text())
        self.assertEqual([override_rules.CONTRACT_LIST],
                         [entry["rule_id"] for entry in receipt.get("overrides") or []])
        proposal = json.loads((current / "proposal.json").read_text())
        self.assertEqual([FIXED_NOTE], [item["issue"] for item in
                                        override_rules.override_limitations(proposal)])
        self.assertIn("subnatid1 approved", text)

    def test_a_plain_copy_of_a_number_column_into_text_stops_before_applying(self):
        # (W) The person asks to copy the region column as it is. Region is a
        # number column of the GEO fixture, and subnatid1 is a text, so the
        # plain copy does not run. The stop comes before "Applying the
        # change...", with the kind text and no question. The next request
        # (a recode) is accepted.
        message = "Copy the region column as it is."
        draft = geo.subnatid1_recode()
        draft["construction"] = {"strategy": "direct_copy", "source_id": "Region",
                                 "conversion": "identity", "evidence_refs": ["e1"],
                                 "explanation": "INVENTED: a plain copy."}
        script = agent.AgentScript({message: [(None, [submit(mark(draft))]),
                                              (None, [submit(marked_recode())])]})
        code, lines, text = self.run_geo(script, "yes", "s", message, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        first, second = talk["replies"]
        self.assertEqual("repair_required", first["status"], first)
        self.assertIn("so a plain copy does not run", first["detail"])
        self.assertEqual("accepted", second["status"], second)
        self.assertNotIn(ASK_LINE.strip(), text)

    def test_a_listed_strategy_that_the_card_does_not_run_stops_before_applying(self):
        # (W) A calculation with no operation is in the contract list of
        # subnatid1, but the card does not run it. In a talk the gate stops
        # it with its plain text, and no question comes.
        message = "Build the region from a formula."
        draft = mark(geo.subnatid1_recode())
        draft["construction"] = {"strategy": "calculation_or_derivation",
                                 "evidence_refs": ["p1"], "explanation": "INVENTED"}
        script = agent.AgentScript({message: [(None, [submit(draft)])]})
        code, lines, text = self.run_geo(script, "yes", "s", message, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent.talks(script)
        (reply,) = talk["replies"]
        self.assertEqual("repair_required", reply["status"], reply)
        self.assertIn("The app cannot run a calculation for subnatid1.", reply["detail"])
        self.assertNotIn(ASK_LINE.strip(), text)
        self.assertNotIn(card_conversation.REVISED, text)

    # Added (2026-11-04, the override question, text fixes): NOTES names the
    # message of the person only when the card holds its change.

    def test_after_a_yes_notes_name_the_message_of_the_change(self):
        # (W) A yes applies the change of the message, so the card after
        # "Applying the change..." names the message in NOTES.
        script = agent.AgentScript({FIXED: [(None, [submit(fixed_region())])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "y", "a", "a")
        self.assertEqual(0, code, text)
        after = flat(text[text.index(card_conversation.REVISED):])
        self.assertIn(flat(proposal_review.SET_BY_YOU + FIXED), after)
        self.assertIn(override_rules.CARD_TAG.strip(), after)
        task = json.loads((self.case.current("subnatid1") / "task.json").read_text())
        self.assertNotIn(override_rules.DECLINED_FIELD, task)

    def test_after_a_no_notes_do_not_name_the_declined_change(self):
        # (C) A no keeps the rule, and the agent sends the recode. The card
        # does not hold the fixed value, so NOTES does not name the message
        # as set by the person. The task and the card log keep the message
        # that the person typed.
        script = agent.AgentScript({FIXED: [(None, [submit(fixed_region())]),
                                            (None, [submit(marked_recode())])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.REVISED, text)
        self.assertNotIn(proposal_review.SET_BY_YOU.strip(), text)
        task = json.loads((self.case.current("subnatid1") / "task.json").read_text())
        self.assertIs(True, task[override_rules.DECLINED_FIELD])
        self.assertEqual(FIXED, task["human_review_feedback"])
        self.assertIn(FIXED, [event["payload"].get("text")
                              for event in self.events("person_message")])

    def test_after_a_no_the_card_keeps_the_override_that_it_holds(self):
        # (W) The first talk overrides the rule for one region. In a second
        # talk the person asks for another region and says no. The agent
        # sends the region that the card holds, and code adds the held
        # override back with no question. NOTES keeps the override line of
        # the change that the card holds, and it does not name the declined
        # message.
        south = "INVENTED: Set subnatid1 to 2 - South for every row."
        script = agent.AgentScript({
            FIXED: [(None, [submit(fixed_region(), reason_for_change="INVENTED reason.")])],
            south: [(None, [submit(fixed_region("2 - South"))]),
                    (None, [submit(fixed_region())])]})
        code, lines, text = self.run_geo(script, "yes", "s", FIXED, "y",
                                         "s", south, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(2, text.count(ASK_LINE.strip()), text)
        statuses = [reply["status"] for talk in agent.talks(script)
                    for reply in talk["replies"]]
        self.assertEqual(["accepted", override_rules.DECLINED_STATUS, "accepted"],
                         statuses, text)
        # The card of the first talk names its message.
        first = flat(text[:text.index(override_rules.NO_ONE)])
        self.assertIn(flat(proposal_review.SET_BY_YOU + FIXED), first)
        # The card after the no keeps the override line and names no message.
        last = flat(text[text.rindex(card_conversation.REVISED):])
        self.assertIn(flat(override_rules.CARD_TAG + FIXED_NOTE), last)
        self.assertNotIn(proposal_review.SET_BY_YOU.strip(), last)
        self.assertNotIn("2 - South", last)
        current = self.case.current("subnatid1")
        proposal = json.loads((current / "proposal.json").read_text())
        self.assertEqual([FIXED_NOTE], [item["issue"] for item in
                                        override_rules.override_limitations(proposal)])
        task = json.loads((current / "task.json").read_text())
        self.assertIs(True, task[override_rules.DECLINED_FIELD])
        self.assertIn("subnatid1 approved", text)


# ---------------------------------------------------------------------------
# the transport and the record
# ---------------------------------------------------------------------------


class TheTransportTests(unittest.TestCase):
    def test_two_rules_of_one_change_get_one_question_that_names_both(self):
        # A fixed industrycat_isic with the crosswalk available breaks the
        # contract list and the crosswalk rule. One question names both, and
        # a yes passes both.
        proposal = isic_recode()
        proposal["construction"] = {
            "strategy": "fixed_value_or_metadata", "value": "8610",
            "context_basis": "INVENTED: one industry.", "evidence_refs": ["p1"],
            "explanation": "One code."}
        answers = Answers("yes")
        session = draft_session("industrycat_isic", answers=answers)
        accepted, _validation = session.submit({"variable": "industrycat_isic",
                                                "proposal": proposal})
        (request,) = answers.requests
        self.assertEqual([override_rules.CONTRACT_LIST, override_rules.CONTRACT_CONDITION],
                         [fault["rule_id"] for fault in request["faults"]])
        self.assertEqual(2, len(override_rules.override_limitations(accepted)))
        lines = override_rules.question_lines(request["texts"])
        self.assertEqual(override_rules.QUESTION_MANY.format(count=2), lines[0])
        self.assertEqual(override_rules.ASK_MANY, override_rules.ask_prompt(2))
        self.assertIn("these rules", override_rules.ASK_MANY)

    def test_a_yes_to_the_crosswalk_rule_reaches_every_later_stage(self):
        answers = Answers("yes")
        session = draft_session("industrycat_isic", answers=answers)
        accepted, _validation = session.submit({"variable": "industrycat_isic",
                                                "proposal": isic_recode()})
        self.assertEqual([override_rules.CONTRACT_CONDITION],
                         [fault["rule_id"] for fault in answers.requests[0]["faults"]])
        raw = {"raw_value": ["8610", "8610", "4711"]}          # INVENTED codes
        types = {"raw_value": "string"}
        schema_catalog.validate_proposal(accepted, available_columns=set(raw))
        checked, _ = proposal_runtime.validate_submission(
            {"variable": "industrycat_isic", "proposal": accepted},
            expected_variable="industrycat_isic", available_columns=set(raw),
            expected_survey_id=accepted["survey_id"], expected_row_unit="person",
            expected_input_revision=accepted["input_revision"],
            expected_shared_payload_sha256=accepted["shared_payload_sha256"],
            proposal_schema=output_schema("industrycat_isic"),
            approved_dependencies={}, questionnaire_documents={})
        self.assertEqual(accepted, checked)
        execution = proposal_executor.execute_variable(accepted, raw, column_types=types)
        self.assertEqual("8610", execution.result.after["industrycat_isic"][0])
        block = template_adapter.render_proposal(
            accepted, available_columns=set(raw),
            proposal_schema=output_schema("industrycat_isic"),
            expected_survey_id=accepted["survey_id"],
            expected_input_revision=accepted["input_revision"],
            expected_shared_payload_sha256=accepted["shared_payload_sha256"],
            approved_dependencies={}, column_types=types)
        self.assertIn("* Note: industrycat_isic is a recode here", block)
        # (C) With no override the same draft stops in the executor.
        bare = copy.deepcopy(accepted)
        bare["limitations"] = []
        with self.assertRaises(Exception):
            proposal_executor.execute_variable(bare, raw, column_types=types)

    def test_only_code_writes_an_override(self):
        # A model draft that copies an override limitation loses it, so the
        # question still comes; with a no, nothing is accepted.
        forged = fixed_age()
        forged["limitations"].append(override_rules.override_limitation("INVENTED note."))
        answers = Answers("no")
        session = draft_session("age", answers=answers)
        with self.assertRaises(proposal_transport.OverrideDeclined):
            session.submit({"variable": "age", "proposal": forged})
        self.assertEqual(1, len(answers.requests))
        # A fill has no person: the copied limitation goes, no question
        # comes, and the contract refuses the draft as before.
        fill = draft_session("age", person=False, answers=Answers("yes"))
        forged = fixed_age()
        forged["evidence"] = [item for item in forged["evidence"]
                              if item["kind"] != "person_instruction"]
        forged["construction"]["evidence_refs"] = ["e1"]
        forged["limitations"].append(override_rules.override_limitation("INVENTED note."))
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            fill.submit({"variable": "age", "proposal": forged})
        self.assertEqual([], fill.override_ask.requests)

    def test_an_override_holds_only_for_the_same_value_in_a_talk_with_a_person(self):
        first = draft_session("age", answers=Answers("yes"))
        accepted, _ = first.submit({"variable": "age", "proposal": fixed_age()})
        held = override_rules.with_answer(first.override_granted, attempt_id="a-1",
                                          sha256="0" * 64)
        # The same value in a later talk: code adds the override back, and
        # no question comes.
        again = draft_session("age", answers=Answers())
        again.override_held = tuple(held)
        kept, _ = again.submit({"variable": "age", "proposal": fixed_age()})
        self.assertEqual([], again.override_ask.requests)
        self.assertEqual(1, len(override_rules.override_limitations(kept)))
        self.assertEqual(held, again.override_kept)
        # Another value gets a new question.
        other = draft_session("age", answers=Answers("no"))
        other.override_held = tuple(held)
        with self.assertRaises(proposal_transport.OverrideDeclined):
            other.submit({"variable": "age", "proposal": fixed_age(16)})
        self.assertEqual(1, len(other.override_ask.requests))
        # A fill or a second look (no person) never takes it over.
        draft = fixed_age()
        self.assertEqual([], override_rules.own_overrides(
            draft, held, schema=output_schema("age"), person=False))
        self.assertEqual([], override_rules.override_limitations(draft))

    def test_the_gate_and_the_literal_check_refuse_only_in_a_talk_with_a_person(self):
        # (W) In a card talk, a fixed lstatus (the lstatus card runs no fixed
        # value) and a number above the Stata range stop before acceptance.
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
        self.assertEqual([], session.override_ask.requests)
        big = draft_session("age", answers=Answers("yes"))
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            big.submit({"variable": "age", "proposal": fixed_age(1e308)})
        self.assertIn("Stata cannot write a value of age", str(caught.exception))
        # (C) A large number that Stata stores passes the literal check.
        self.assertEqual([], override_rules.literal_faults(fixed_age(1e307)))
        # (C) With no talk, the gate and the literal check do not run, so the
        # fill keeps the handling of before.
        quiet = draft_session("urban", answers=Answers("yes"))
        quiet.override_ask = None
        recode = base("urban")
        recode["construction"] = {"strategy": "recode_or_standardize",
                                  "source_id": "raw_value",
                                  "mapping": [{"source_codes": ["a$"], "target": 1,
                                               "evidence_refs": ["e1"]}],
                                  "unmapped": "missing_and_flag",
                                  "evidence_refs": ["e1"], "explanation": "INVENTED"}
        quiet.submit({"variable": "urban", "proposal": recode})

    def test_a_copy_of_a_column_of_another_kind_stops_before_acceptance(self):
        session = draft_session("subnatid1", columns=("raw_value",), answers=Answers())
        session.column_types = {"raw_value": "numeric"}
        proposal = mark(base("subnatid1"))
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.submit({"variable": "subnatid1", "proposal": proposal})
        self.assertIn("so a plain copy does not run", str(caught.exception))
        # (C) A text column passes.
        session.column_types = {"raw_value": "string"}
        session.submit({"variable": "subnatid1", "proposal": mark(base("subnatid1"))})

    def test_the_person_marked_parts_still_pass_the_meaning_rules_with_no_question(self):
        # Owner, 2026-10-26: "Don't add a check on what I'm saying." A
        # directed recode row of age passes the exact-age rule with no
        # question, as before.
        proposal = age_exact()
        proposal["evidence"].append({"id": "p1", "kind": "person_instruction",
                                     "reference": "message 1", "page": None,
                                     "quote": None})
        proposal["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "raw_value",
            "mapping": [{"source_codes": [99], "target": 98, "evidence_refs": ["p1"]}],
            "unmapped": "preserve_nonmissing_source", "evidence_refs": ["p1"],
            "explanation": "INVENTED: code 99 is don't know."}
        answers = Answers("yes")
        session = draft_session("age", answers=answers)
        session.submit({"variable": "age", "proposal": proposal})
        self.assertEqual([], answers.requests)

    # The tests below come from the probes of the build check of 2026-11-04.

    def test_a_repair_patch_that_reaches_the_rule_gets_the_question(self):
        # (W) The first draft has a dollar sign (a form). The repair patch
        # takes it out, and the draft then breaks only the contract list. The
        # question comes in the repair path too, and a yes adds the override.
        answers = Answers("yes")
        session = draft_session("subnatid1", answers=answers)
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            session.submit({"variable": "subnatid1", "proposal": fixed_region("1 - North $")})
        self.assertEqual([], answers.requests)
        accepted, _ = session.repair({
            "variable": "subnatid1", "base_revision": session.revision,
            "patch": [{"op": "replace", "path": "/construction/value", "value": REGION}]})
        self.assertEqual(1, len(answers.requests))
        self.assertEqual([FIXED_NOTE], [item["issue"] for item in
                                        override_rules.override_limitations(accepted)])

    def test_a_repair_patch_of_a_fill_cannot_add_an_override(self):
        # (C) A fill (no person) whose repair patch adds a copied override
        # and a fixed value: code removes the limitation, no question comes,
        # and the contract refuses the draft as before.
        answers = Answers("yes")
        session = draft_session("age", person=False, answers=answers)
        session.override_ask = None
        broken = age_exact()
        broken["construction"]["strategy"] = "invented_strategy"
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            session.submit({"variable": "age", "proposal": broken})
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.repair({
                "variable": "age", "base_revision": session.revision,
                "patch": [
                    {"op": "replace", "path": "/construction",
                     "value": {"strategy": "fixed_value_or_metadata", "value": 15,
                               "context_basis": "INVENTED", "evidence_refs": ["e1"],
                               "explanation": "INVENTED"}},
                    {"op": "replace", "path": "/sources", "value": []},
                    {"op": "add", "path": "/limitations/-",
                     "value": override_rules.override_limitation("INVENTED copied note.")}]})
        self.assertEqual([], answers.requests)
        self.assertNotIn(override_rules.OVERRIDE_EVIDENCE, str(session._draft))
        self.assertIn("strategy", str(caught.exception))

    def test_texts_and_numbers_that_stata_writes_pass_the_literal_check(self):
        # (C) An apostrophe, a percent sign, an ampersand, a parenthesis, a
        # semicolon, a large negative number, the largest Stata double and a
        # None: Stata writes each one, so no stop and no question come.
        answers = Answers("yes")
        session = draft_session("subnatid1", columns=("Region",), answers=answers)
        proposal = marked_recode()
        proposal["construction"]["mapping"][0]["target"] = "1 - O'Hara (North) & 50%; ok"
        self.assertEqual([], override_rules.literal_faults(proposal))
        accepted, _ = session.submit({"variable": "subnatid1", "proposal": proposal})
        self.assertEqual([], answers.requests)
        self.assertEqual([], override_rules.override_limitations(accepted))
        numbers = {"construction": {"mapping": [
            {"source_codes": [-1e308, 0, None], "target": 1},
            {"source_codes": [float.fromhex("0x1.fffffffffffffp+1022")], "target": 2}]}}
        self.assertEqual([], override_rules.literal_faults(numbers))
        # (W) The next double above c(maxdouble) is missing in Stata.
        numbers["construction"]["mapping"][1]["source_codes"] = [float.fromhex("0x1p+1023")]
        self.assertTrue(override_rules.literal_faults(numbers))

    def test_each_text_that_stata_cannot_write_stops_in_each_literal_place(self):
        # (W) A backtick, a double quote, a line break and a dollar sign in a
        # target, a source code and a condition value of the scope.
        for bad in ("a`b", 'a"b', "a\nb", "a$b"):
            with self.subTest(text=repr(bad)):
                proposal = marked_recode()
                proposal["construction"]["mapping"][0]["target"] = bad
                self.assertTrue(override_rules.literal_faults(proposal))
                proposal = marked_recode()
                proposal["construction"]["mapping"][0]["source_codes"] = [bad]
                self.assertTrue(override_rules.literal_faults(proposal))
                proposal = marked_recode()
                proposal["scope"]["applies_if"] = {"source_id": "raw_value", "op": "in",
                                                   "values": [bad]}
                self.assertTrue(override_rules.literal_faults(proposal))

    def test_a_misspelled_or_missing_strategy_gets_the_schema_error_not_the_gate(self):
        # (C) In a talk, a strategy name that the catalog does not hold is a
        # fault of the schema. The agent gets the schema error, and no
        # question comes.
        for strategy in ("recode", None):
            with self.subTest(strategy=strategy):
                draft = marked_recode()
                if strategy is None:
                    draft["construction"].pop("strategy")
                else:
                    draft["construction"]["strategy"] = strategy
                answers = Answers("yes")
                session = draft_session("subnatid1", columns=("Region",), answers=answers)
                with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
                    session.submit({"variable": "subnatid1", "proposal": draft})
                self.assertNotIn("The app cannot run", str(caught.exception))
                self.assertIn("schema check", str(caught.exception))
                self.assertEqual([], answers.requests)
                self.assertEqual([], override_rules.strategy_rule_faults(
                    output_schema("subnatid1"), draft))
        # (W) A strategy of the catalog that the card does not run keeps the
        # gate text.
        self.assertIsNotNone(override_rules.run_gate(
            fixed_region(), runtime_strategies=("recode_or_standardize",)))


class TheKeptOverrideTests(unittest.TestCase):
    """An override that code adds back from the receipt covers only its own
    rule. A new rule of the same value gets a question that names only that
    rule. Every value is INVENTED."""

    def test_the_held_override_covers_its_own_rule_with_no_question(self):
        # (C) The same fixed code and the same crosswalk availability: code
        # adds the override back, and no question comes.
        held = held_list_override()
        answers = Answers()
        again = draft_session("industrycat_isic", answers=answers)
        again.override_held = tuple(held)
        kept, _ = again.submit({"variable": "industrycat_isic",
                                "proposal": isic_fixed("not_needed")})
        self.assertEqual([], answers.requests)
        self.assertEqual([override_rules.CONTRACT_LIST],
                         [entry["rule_id"] for entry in again.override_kept])
        self.assertEqual(1, len(override_rules.override_limitations(kept)))

    def test_a_new_rule_on_the_same_value_gets_a_question_and_a_no_keeps_it(self):
        # (W) The domain now says that the crosswalk is available, so the
        # crosswalk rule also stops the same fixed code. The held override
        # covers the contract list only. The question names only the
        # crosswalk rule, and a no refuses the draft.
        held = held_list_override()
        answers = Answers("no")
        again = draft_session("industrycat_isic", answers=answers)
        again.override_held = tuple(held)
        with self.assertRaises(proposal_transport.OverrideDeclined) as caught:
            again.submit({"variable": "industrycat_isic", "proposal": isic_fixed("available")})
        (request,) = answers.requests
        self.assertEqual([override_rules.CONTRACT_CONDITION],
                         [fault["rule_id"] for fault in request["faults"]])
        self.assertEqual([ISIC_CROSSWALK_TEXT], request["texts"])
        self.assertEqual((ISIC_CROSSWALK_TEXT,), caught.exception.rules)

    def test_a_yes_to_the_new_rule_records_both_rules(self):
        # (W) A yes to the crosswalk rule: the draft holds one override for
        # each rule, the receipt gets the new entry and keeps the held one,
        # and the crosswalk line of the checker becomes a review line.
        held = held_list_override()
        answers = Answers("yes")
        again = draft_session("industrycat_isic", answers=answers)
        again.override_held = tuple(held)
        accepted, _ = again.submit({"variable": "industrycat_isic",
                                    "proposal": isic_fixed("available")})
        self.assertEqual(1, len(answers.requests))
        self.assertEqual([override_rules.CONTRACT_CONDITION],
                         [entry["rule_id"] for entry in again.override_granted])
        self.assertEqual([override_rules.CONTRACT_LIST],
                         [entry["rule_id"] for entry in again.override_kept])
        self.assertEqual({override_rules.CONTRACT_LIST, override_rules.CONTRACT_CONDITION},
                         set(override_rules.overridden_rules(accepted)))
        schema_catalog.validate_proposal(accepted, available_columns={"raw_value"})
        findings = [{"check": "classification_crosswalk", "status": "blocked",
                     "message": "INVENTED", "metrics": {}}]
        self.assertEqual(1, override_rules.honor_overrides("industrycat_isic", accepted,
                                                           findings))
        self.assertIn("asks for a crosswalk", findings[0]["metrics"]["override"])

    def test_an_override_covers_only_the_rule_whose_note_it_holds(self):
        # (C) The same accepted draft with the crosswalk override taken out:
        # the contract list stays open, but the crosswalk rule refuses the
        # draft again, and the crosswalk line of the checker stays blocked.
        answers = Answers("yes")
        session = draft_session("industrycat_isic", answers=answers)
        accepted, _ = session.submit({"variable": "industrycat_isic",
                                      "proposal": isic_fixed("available")})
        notes = [item["issue"] for item in override_rules.override_limitations(accepted)]
        self.assertEqual(2, len(notes))
        partial = copy.deepcopy(accepted)
        partial["limitations"] = [item for item in partial["limitations"]
                                  if "crosswalk" not in str(item.get("issue"))]
        self.assertEqual({override_rules.CONTRACT_LIST},
                         set(override_rules.overridden_rules(partial)))
        with self.assertRaises(Exception):
            schema_catalog.validate_proposal(partial, available_columns={"raw_value"})
        findings = [{"check": "classification_crosswalk", "status": "blocked",
                     "message": "INVENTED", "metrics": {}}]
        self.assertEqual(0, override_rules.honor_overrides("industrycat_isic", partial,
                                                           findings))
        self.assertEqual("blocked", findings[0]["status"])
        # (W) The widened schema allows the strategy in the guard for the
        # list, but keeps the crosswalk rule.
        schema = output_schema("industrycat_isic")
        widened = override_rules.schema_with_override(schema, partial)
        self.assertIn("fixed_value_or_metadata", override_rules.guard_enum(widened))
        self.assertEqual([override_rules.CONTRACT_CONDITION],
                         [fault["rule_id"] for fault in
                          override_rules.strategy_rule_faults(widened, partial)])

    def test_a_kept_rule_and_a_new_rule_in_one_message_get_no_second_question(self):
        # (W) After a no to the contract list, a draft in the same message
        # that breaks the list and the crosswalk rule gets the kept-rule
        # line, and no second question.
        answers = Answers("no", "no")
        session = draft_session("industrycat_isic", answers=answers)
        with self.assertRaises(proposal_transport.OverrideDeclined):
            session.submit({"variable": "industrycat_isic",
                            "proposal": isic_fixed("not_needed")})
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.submit({"variable": "industrycat_isic",
                            "proposal": isic_fixed("available")})
        self.assertEqual(1, len(answers.requests))
        detail = str(caught.exception)
        self.assertIn(override_rules.KEPT_RULE, detail)
        self.assertIn(ISIC_CROSSWALK_TEXT, detail)
        self.assertLess(detail.index(ISIC_CROSSWALK_TEXT), detail.index(ISIC_LIST_TEXT))
        # (C) A draft that breaks only the new rule still gets its question.
        recode = draft_session("industrycat_isic", answers=Answers("no", "no"))
        with self.assertRaises(proposal_transport.OverrideDeclined):
            recode.submit({"variable": "industrycat_isic",
                           "proposal": isic_fixed("not_needed")})
        with self.assertRaises(proposal_transport.OverrideDeclined):
            recode.submit({"variable": "industrycat_isic", "proposal": isic_recode()})
        self.assertEqual(2, len(recode.override_ask.requests))

    def test_a_fill_never_keeps_a_held_override(self):
        # (C) The same held override in a session with no person: code
        # removes the limitation, no question comes, and the contract refuses
        # the fixed value as before.
        first = draft_session("age", answers=Answers("yes"))
        first.submit({"variable": "age", "proposal": fixed_age()})
        held = override_rules.with_answer(first.override_granted, attempt_id="a-1",
                                          sha256="0" * 64)
        fill = draft_session("age", person=False, answers=Answers("yes"))
        fill.override_held = tuple(held)
        proposal = fixed_age()
        proposal["evidence"] = [item for item in proposal["evidence"]
                                if item["kind"] != "person_instruction"]
        proposal["construction"]["evidence_refs"] = ["e1"]
        proposal["limitations"].append(override_rules.override_limitation(FIXED_NOTE))
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            fill.submit({"variable": "age", "proposal": proposal})
        self.assertEqual([], fill.override_ask.requests)


class TheAnswerTests(unittest.TestCase):
    def read(self, *typed):
        held = list(typed)
        return override_rules.read_answer(lambda _prompt: held.pop(0) if held else None,
                                          override_rules.ASK_ONE)

    def test_the_keys_of_the_answer(self):
        self.assertEqual(("yes", ["y"]), self.read("y"))
        self.assertEqual(("yes", ["Yes "]), self.read("Yes "))
        self.assertEqual(("no", ["n"]), self.read("n"))
        self.assertEqual(("no", ["No"]), self.read("No"))
        self.assertEqual(("no", [""]), self.read(""))
        self.assertEqual(("yes", ["sure", "y"]), self.read("sure", "y"))
        self.assertEqual(("no", ["sure", "maybe"]), self.read("sure", "maybe"))
        self.assertEqual(("none", []), self.read())
        self.assertEqual(("none", ["sure"]), self.read("sure"))
        # From the probes of the build check: case and spaces do not count,
        # and a longer text is unclear.
        for typed, want in (("Y", "yes"), ("  YES  ", "yes"), ("N", "no"), (" no ", "no"),
                            ("yes please", "no"), ("ja", "no")):
            with self.subTest(typed=typed):
                self.assertEqual(want, self.read(typed, "maybe")[0])

    def test_the_question_text_is_the_owner_question(self):
        self.assertEqual("Do you want to override this rule? We do not recommend it. [y/N] ",
                         override_rules.ASK_ONE)
        self.assertEqual("Please type y or n. ", override_rules.ASK_AGAIN)

    def test_the_card_texts_are_plain(self):
        texts = [override_rules.QUESTION_ONE, override_rules.ASK_ONE, override_rules.ASK_MANY,
                 override_rules.YES_ONE, override_rules.YES_MANY, override_rules.NO_ONE,
                 override_rules.NO_MANY, override_rules.NONE_ONE, override_rules.TEMPLATE_LINE,
                 override_rules.DECLINED_DETAIL, override_rules.MARK_LINE,
                 override_rules.KEPT_RULE, override_rules.KEPT_RULES,
                 override_rules.LITERAL_RULE,
                 override_rules.KIND_RULE, *override_rules.GATE_TEXTS.values(),
                 FIXED_TEXT, FIXED_NOTE]
        for text in texts:
            with self.subTest(text=text):
                self.assertNotIn("\u2014", text)
                self.assertNotRegex(text, r"\b(pol|prog|sess)-\d")
                self.assertNotRegex(text, r"(?i)\bdecision \d|\bbuild [A-Z]\b")


# ---------------------------------------------------------------------------
# the checker line that repeats the crosswalk rule
# ---------------------------------------------------------------------------


class TheCheckerTests(unittest.TestCase):
    """A yes to the crosswalk rule must give a card that the person can
    approve. With no review row, the checker repeats the rule as a blocked
    line, and [a] stays closed."""

    @staticmethod
    def check(proposal):
        raw = {"raw_value": ["8610", "8610", "4711"],          # INVENTED codes
               "lstatus": [1, 1, 1]}
        after = {"raw_value": list(raw["raw_value"]), "lstatus": [1, 1, 1],
                 "industrycat_isic": ["8610", "8610", "4711"]}
        return checker_layer.check_result("industrycat_isic", raw, after,
                                          proposal=proposal, context={
            "expected_revision": proposal["input_revision"],
            "actual_revision": proposal["input_revision"],
            "row_ids_before": [0, 1, 2], "row_ids_after": [0, 1, 2],
            "classification_reference": {"revision": "isic_4", "codes": ["8610", "4711"]}})

    @staticmethod
    def accepted():
        session = draft_session("industrycat_isic", answers=Answers("yes"))
        proposal, _ = session.submit({"variable": "industrycat_isic",
                                      "proposal": isic_recode()})
        return proposal

    def test_a_yes_to_the_crosswalk_rule_gives_a_card_that_the_person_can_approve(self):
        report = self.check(self.accepted())
        (line,) = [item for item in report["findings"]
                   if item["check"] == "classification_crosswalk"]
        self.assertEqual("review", line["status"])
        self.assertIn("asks for a crosswalk", line["metrics"]["override"])
        self.assertEqual("review", report["status"])
        self.assertNotIn(report["status"], proposal_review.BLOCKING_STATUSES)

    def test_with_no_review_rule_or_no_override_the_card_stays_closed(self):
        # (C) The same accepted proposal with the review rule taken out: the
        # crosswalk line closes [a] again. So the rule, not the widening,
        # keeps the card open.
        with unittest.mock.patch.dict(override_rules.REVIEW_LINES, clear=True):
            report = self.check(self.accepted())
        self.assertEqual("blocked", report["status"])
        self.assertIn(("classification_crosswalk", "blocked"),
                      [(item["check"], item["status"]) for item in report["findings"]])
        # (C) With no override, the proposal itself fails the check.
        report = self.check(isic_recode())
        self.assertEqual("fail", report["status"])
        findings = [{"check": "classification_crosswalk", "status": "blocked",
                     "message": "INVENTED", "metrics": {}}]
        self.assertEqual(0, override_rules.honor_overrides(
            "industrycat_isic", isic_recode(), findings))
        self.assertEqual("blocked", findings[0]["status"])

    def test_an_override_changes_only_the_crosswalk_line(self):
        # (C) From the probes of the build check: a blocked row_stability
        # line, a blocked empty_result line, a failed proposal line and a
        # failed crosswalk line keep their status. Only the blocked
        # crosswalk line becomes a review line.
        findings = [
            {"check": "row_stability", "status": "blocked", "message": "INVENTED", "metrics": {}},
            {"check": "empty_result", "status": "blocked", "message": "INVENTED", "metrics": {}},
            {"check": "proposal", "status": "fail", "message": "INVENTED", "metrics": {}},
            {"check": "classification_crosswalk", "status": "fail", "message": "INVENTED",
             "metrics": {}},
            {"check": "classification_crosswalk", "status": "blocked", "message": "INVENTED",
             "metrics": {}}]
        self.assertEqual(1, override_rules.honor_overrides("industrycat_isic",
                                                           self.accepted(), findings))
        self.assertEqual(["blocked", "blocked", "fail", "fail", "review"],
                         [item["status"] for item in findings])


# ---------------------------------------------------------------------------
# the rule table is complete
# ---------------------------------------------------------------------------


def refusal_sites() -> set[tuple[str, str]]:
    """(the code text of the rule, the then text) of each refusal site of
    schema_catalog._validate_references."""
    tree = ast.parse((HERE.parent / "schema_catalog.py").read_text())
    function = next(node for node in ast.walk(tree)
                    if isinstance(node, ast.FunctionDef) and node.name == "_validate_references")
    sites = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "_refuse":
            first = node.args[0]
            key = first.value if isinstance(first, ast.Constant) else ast.unparse(first)
            then = node.args[3].value if len(node.args) > 3 \
                and isinstance(node.args[3], ast.Constant) else ""
            sites.add((key, then))
    return sites


def checker_lines() -> set[tuple[str, str, str]]:
    """(file, check, status) of each checker line that can close [a]."""
    found = set()
    for name in ("checker_layer.py", "specialized_checks.py"):
        tree = ast.parse((HERE.parent / name).read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute) \
                    or not node.args:
                continue
            if node.func.attr == "columns":
                found.add((name, "<columns>", "blocked"))
                continue
            first = node.args[0]
            if node.func.attr not in ("add", "count") or not (
                    isinstance(first, ast.Constant) and isinstance(first.value, str)):
                continue
            if node.func.attr == "count":
                review = [item for item in node.keywords if item.arg == "review"]
                if review and isinstance(review[0].value, ast.Constant) \
                        and review[0].value.value is True:
                    continue
                found.add((name, first.value, "fail"))
                continue
            if len(node.args) < 2:
                continue

            def statuses(value):
                if isinstance(value, ast.Constant):
                    return [value.value]
                if isinstance(value, ast.IfExp):
                    return statuses(value.body) + statuses(value.orelse)
                return ["<" + ast.unparse(value) + ">"]

            for status in statuses(node.args[1]):
                if status not in ("pass", "review"):
                    found.add((name, first.value, status))
    return found


class TheTableTests(unittest.TestCase):
    def test_each_refusal_of_validate_proposal_has_a_row(self):
        sites = refusal_sites()
        rows = set(override_rules.VALIDATE_PROPOSAL_ROWS)
        self.assertEqual(set(), sites - rows, "add a row to VALIDATE_PROPOSAL_ROWS")
        self.assertEqual(set(), rows - sites, "a row names no refusal of the code")
        self.assertEqual(set(schema_catalog.BAND_PROBLEMS), set(override_rules.BAND_KINDS))
        self.assertEqual(set(schema_catalog.FORMULA_PROBLEMS),
                         set(override_rules.FORMULA_KINDS))
        for group, _passes in override_rules.VALIDATE_PROPOSAL_ROWS.values():
            self.assertIn(group, override_rules.GROUPS)

    def test_the_check_fails_when_a_row_is_taken_out(self):
        # The other direction: a table with one row less misses a site.
        rows = set(override_rules.VALIDATE_PROPOSAL_ROWS)
        trimmed = rows - {sorted(rows)[0]}
        self.assertTrue(refusal_sites() - trimmed)
        lines = set(override_rules.CHECKER_LINES)
        self.assertTrue(checker_lines() - (lines - {sorted(lines)[0]}))

    def test_each_conditional_strategy_rule_of_the_output_schemas_has_a_row(self):
        found = set()
        for path in sorted((schema_catalog.ROOT / "output schema").glob("output_*.json")):
            variable = path.stem[len("output_"):]
            for where, _node in override_rules.condition_nodes(json.loads(path.read_text())):
                found.add((variable, where))
        self.assertEqual(set(override_rules.CONDITION_ROWS), found)

    def test_each_stop_of_the_gate_has_a_row_and_a_text(self):
        tree = ast.parse((HERE.parent / "override_rules.py").read_text())
        function = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name == "run_gate")
        ids = {value.value for node in ast.walk(function) if isinstance(node, ast.Dict)
               for key, value in zip(node.keys, node.values)
               if isinstance(key, ast.Constant) and key.value == "rule_id"
               and isinstance(value, ast.Constant)}
        self.assertEqual(ids, set(override_rules.GATE_ROWS))
        self.assertEqual(ids, set(override_rules.GATE_TEXTS))

    def test_each_transport_row_names_a_constant_of_the_code(self):
        for name in override_rules.TRANSPORT_ROWS:
            self.assertIsInstance(getattr(proposal_transport, name, None), str, name)

    def test_each_checker_line_that_closes_approval_has_a_row(self):
        # The table covers each checker line that closes [a], and names the
        # lines that repeat a rule that a yes can set aside.
        lines = checker_lines()
        rows = set(override_rules.CHECKER_LINES)
        self.assertEqual(set(), lines - rows, "add a row to override_rules.CHECKER_LINES")
        self.assertEqual(set(), rows - lines, "a row names no checker line of the code")
        for key, (group, repeats, covered) in override_rules.CHECKER_LINES.items():
            with self.subTest(line=key):
                self.assertIn(group, override_rules.GROUPS)
                self.assertTrue(set(repeats) <= set(override_rules.STRATEGY_RULES))
                if repeats:
                    self.assertEqual("contract_limit", group)
                    self.assertIn(covered, ("widening", "review"))
                if covered == "review":
                    self.assertIn(key[1:], override_rules.REVIEW_LINES)
        self.assertEqual(
            {key[1:] for key, (_g, _r, covered) in override_rules.CHECKER_LINES.items()
             if covered == "review"}, set(override_rules.REVIEW_LINES))

    def test_the_rotation_panel_review_lines_have_no_row(self):
        # From the merge with the rotation panel build: household_period and
        # panel_time_key changed from blocked to review. A review line leaves
        # [a] open, so the table must not keep a row for them.
        source = (HERE.parent / "specialized_checks.py").read_text()
        lines = checker_lines()
        for check in ("household_period", "panel_time_key"):
            with self.subTest(check=check):
                self.assertIn(f"run.add('{check}', 'review'", source)
                self.assertEqual(set(), {key for key in lines if key[1] == check})
                self.assertEqual(set(), {key for key in override_rules.CHECKER_LINES
                                         if key[1] == check})


class TheRecordTests(unittest.TestCase):
    def test_a_no_record_names_no_override_and_a_yes_record_needs_one(self):
        card = {"survey_id": "INV_2024_LFS", "variable": "age", "attempt_id": "a-1",
                "place": "card_talk"}
        fault = override_rules.strategy_rule_faults(output_schema("age"), fixed_age())[0]
        note = override_rules.fault_note(fault, "age")
        common = dict(request_id="8c62805b-245b-4068-817c-7c85e8e9ea86", card=card,
                      message_number=1, faults=[fault], notes=[note],
                      person_words="INVENTED message.", reason="INVENTED reason.",
                      new_attempt_id="a-2")
        yes = override_rules.answer_record(answer="yes", typed=["y"], **common)
        no = override_rules.answer_record(answer="no", typed=["n"], **common)
        none = override_rules.answer_record(answer="none", typed=[], **common)
        for record in (yes, no, none):
            self.assertEqual([], override_rules.validate_record(record))
        self.assertEqual([], no["overridden"])
        self.assertIsNone(no["new_attempt_id"])
        broken = dict(yes, overridden=[])
        self.assertTrue(override_rules.validate_record(broken))
        attributed = dict(yes, do_file_notes=["Coded by the reviewer."])
        self.assertTrue(override_rules.validate_record(attributed))
        # From the probes of the build check: an unclear answer and then the
        # end of input give a valid "none" record, and a long typed answer
        # is cut, so the record stays valid.
        held = ["sure"]
        answer, typed = override_rules.read_answer(
            lambda _prompt: held.pop(0) if held else None, override_rules.ASK_ONE)
        self.assertEqual(("none", ["sure"]), (answer, typed))
        self.assertEqual([], override_rules.validate_record(
            override_rules.answer_record(answer=answer, typed=typed, **common)))
        self.assertEqual([], override_rules.validate_record(
            override_rules.answer_record(answer="no", typed=["y" * 500, "n"], **common)))


# ---------------------------------------------------------------------------
# the text fixes of the last check of 2026-11-04
# ---------------------------------------------------------------------------


def arithmetic_draft(variable: str) -> dict:
    """INVENTED: the person asks for a calculation with the operation
    arithmetic, and the agent marks the whole construction."""
    proposal = mark(base(variable))
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "arithmetic",
        "formula": {"multiply": [{"source_id": "raw_value", "unit": "hours",
                                  "if_blank": "blank"}, {"number": 2}]},
        "evidence_refs": ["p1"], "explanation": "INVENTED formula."}
    return proposal


def talk_of(*drafts) -> object:
    """A card talk with one slot for each draft session, as kept_rules
    reads it."""
    from types import SimpleNamespace
    return SimpleNamespace(slots={f"slot{number}": SimpleNamespace(draft=draft)
                                  for number, draft in enumerate(drafts)})


class TheTextFixTests(unittest.TestCase):
    """Added (2026-11-04, the override question, text fixes). Each fix is
    tested in both directions. Every message, value and code is INVENTED."""

    NUMBER_TEXT = ("The operation arithmetic is set up for each GLD variable that "
                   "takes a number. It is not set up for subnatid1. Ask the person "
                   "which form that runs keeps the meaning.")

    # NOTES after a no

    def test_the_card_names_the_message_only_when_it_holds_the_change(self):
        task = {"agent": proposal_review.CONVERSATION_AGENT,
                "human_review_feedback": FIXED}
        self.assertEqual(FIXED, proposal_review.conversation_note(task))
        declined = dict(task, **{override_rules.DECLINED_FIELD: True})
        self.assertEqual("", proposal_review.conversation_note(declined))
        # (C) A fill names no message, as before.
        self.assertEqual("", proposal_review.conversation_note(dict(task, agent="fill")))

    def test_a_yes_after_a_no_in_one_message_holds_the_change(self):
        # (W) A no to the contract list, then a recode that breaks only the
        # crosswalk rule, and a yes: the card holds the change of the yes.
        both = draft_session("industrycat_isic", answers=Answers("no", "yes"))
        with self.assertRaises(proposal_transport.OverrideDeclined):
            both.submit({"variable": "industrycat_isic", "proposal": isic_fixed("not_needed")})
        both.submit({"variable": "industrycat_isic", "proposal": isic_recode()})
        self.assertEqual(2, len(both.override_ask.requests))
        self.assertFalse(card_conversation.kept_rules(talk_of(both)))
        # (C) A no, then a recode that breaks no rule: the card does not
        # hold the change of the message.
        kept = draft_session("industrycat_isic", answers=Answers("no"))
        with self.assertRaises(proposal_transport.OverrideDeclined):
            kept.submit({"variable": "industrycat_isic", "proposal": isic_fixed("not_needed")})
        kept.submit({"variable": "industrycat_isic", "proposal": isic_recode("not_needed")})
        self.assertEqual(1, len(kept.override_ask.requests))
        self.assertTrue(card_conversation.kept_rules(talk_of(kept)))
        # (C) A change with no question.
        quiet = draft_session("industrycat_isic", answers=Answers())
        quiet.submit({"variable": "industrycat_isic", "proposal": isic_recode("not_needed")})
        self.assertFalse(card_conversation.kept_rules(talk_of(quiet)))

    # the arithmetic stop

    def test_the_arithmetic_stop_names_the_variables_that_take_a_number(self):
        gate = override_rules.run_gate(arithmetic_draft("subnatid1"), runtime_strategies=None)
        self.assertEqual("number_operation", gate["rule_id"])
        text = override_rules.gate_text(gate, "subnatid1")
        self.assertEqual(self.NUMBER_TEXT, text)
        self.assertNotIn("no variable", text)
        # In a talk the agent gets the text, and no question comes.
        answers = Answers("yes")
        session = draft_session("subnatid1", answers=answers)
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.submit({"variable": "subnatid1", "proposal": arithmetic_draft("subnatid1")})
        self.assertIn(self.NUMBER_TEXT, flat(str(caught.exception)))
        self.assertEqual([], answers.requests)
        # (C) A variable that takes a number passes the gate.
        for variable in ("whours", "wage_no_compen"):
            with self.subTest(variable=variable):
                self.assertIsNone(override_rules.run_gate(arithmetic_draft(variable),
                                                          runtime_strategies=None))
        # (C) An operation with a variable list keeps its text with the names.
        listed = mark(base("subnatid1"))
        listed["construction"] = {"strategy": "recode_or_standardize",
                                  "operation": "pad_full", "source_id": "raw_value",
                                  "evidence_refs": ["p1"], "explanation": "INVENTED"}
        gate = override_rules.run_gate(listed, runtime_strategies=None)
        self.assertEqual("operation_list", gate["rule_id"])
        # CHANGED (2026-11-12, section 10): the text names the two detailed
        # codes of the second job too. It named industrycat_isic and
        # occup_isco only.
        self.assertIn("The operation pad_full is set up for industrycat_isic, "
                      "occup_isco, industrycat_isic_2 and occup_isco_2. It is not "
                      "set up for subnatid1.",
                      override_rules.gate_text(gate, "subnatid1"))

    # the words of the card log and of the note

    def test_the_override_note_of_the_routes_reads_as_a_sentence(self):
        routes = fixed_age()
        routes["construction"]["strategy"] = "multi_question_construction"
        (fault,) = override_rules.strategy_rule_faults(output_schema("age"), routes)
        self.assertEqual(override_rules.CONTRACT_LIST, fault["rule_id"])
        self.assertEqual("age is built from routes here, although the GLD contract "
                         "of age does not list routes.",
                         override_rules.fault_note(fault, "age"))
        condition = {"rule_id": override_rules.CONTRACT_CONDITION,
                     "strategy": "multi_question_construction",
                     "required": ["classification_crosswalk"], "path": "INVENTED"}
        self.assertTrue(override_rules.fault_note(condition, "age").startswith(
            "age is built from routes here, although"))
        # (C) The other strategies keep their words, each with an article.
        for strategy in override_rules.STRATEGY_WORDS:
            with self.subTest(strategy=strategy):
                note = override_rules.fault_note(
                    {"rule_id": override_rules.CONTRACT_LIST, "strategy": strategy}, "age")
                self.assertNotIn("is routes", note)
                self.assertRegex(note, r"^age is (a |an |the |built from )")
        (fixed,) = override_rules.strategy_rule_faults(output_schema("subnatid1"),
                                                      fixed_region())
        self.assertEqual(FIXED_NOTE, override_rules.fault_note(fixed, "subnatid1"))

    def test_the_card_log_says_these_rules_when_the_person_kept_more_than_one(self):
        import tempfile

        def events(survey, proposal, answer):
            answers = Answers("no")
            session = draft_session("industrycat_isic", answers=answers)
            with self.assertRaises(proposal_transport.OverrideDeclined):
                session.submit({"variable": "industrycat_isic", "proposal": proposal})
            (request,) = answers.requests
            card = {"survey_id": survey.name, "variable": "industrycat_isic",
                    "attempt_id": "a-1", "place": "card_talk"}
            asked = override_rules.request_record(
                request_id=request["request_id"], card=card, message_number=1,
                faults=request["faults"], texts=request["texts"], notes=request["notes"],
                question=override_rules.question_lines(request["texts"]),
                held_sha256=request["held_draft_sha256"])
            answered = override_rules.answer_record(
                request_id=request["request_id"], card=card, message_number=1,
                answer=answer, typed=[""] if answer == "no" else [],
                faults=request["faults"], notes=request["notes"],
                person_words="INVENTED message.", reason=None, new_attempt_id=None)
            common = dict(survey_id=survey.name, run_id="INVENTED-run", agent="card",
                          variable="industrycat_isic", attempt_id="a-1")
            return [card_log.make_event(event="override_asked", actor="code",
                                        payload=asked, at="2026-11-04T10:00:00Z", **common),
                    card_log.make_event(event="override_answered", actor="person",
                                        payload=answered, at="2026-11-04T10:00:05Z",
                                        **common)]

        cases = [(isic_fixed("available"), "no", "Code asked you whether to override "
                  "2 rules of the GLD contract.", "You kept these rules."),
                 (isic_fixed("available"), "none", None,
                  "You gave no answer, so these rules stayed."),
                 (isic_fixed("not_needed"), "no", "Code asked you whether to override "
                  "a rule of the GLD contract.", "You kept the rule."),
                 (isic_fixed("not_needed"), "none", None,
                  "You gave no answer, so the rule stayed.")]
        for proposal, answer, asked_line, answered_line in cases:
            with self.subTest(answer=answer, line=answered_line), \
                    tempfile.TemporaryDirectory() as folder:
                survey = Path(folder) / "INV_2024_LFS"
                survey.mkdir()
                card_log.harmonization_root(survey).mkdir(parents=True)
                for event in events(survey, proposal, answer):
                    self.assertEqual([], card_log.validate(event))
                    self.assertTrue(card_log.append_event(survey, event))
                lines, _flags = card_log.history_lines(survey, "industrycat_isic")
                self.assertTrue(any(line.endswith(answered_line) for line in lines), lines)
                if asked_line is not None:
                    self.assertTrue(any(line.endswith(asked_line) for line in lines), lines)
                for wrong in ("You kept the rule.", "You kept these rules."):
                    if wrong != answered_line:
                        self.assertFalse(any(line.endswith(wrong) for line in lines), lines)
        # (C) With no count, a no keeps the words of one rule.
        self.assertEqual(["You kept the rule."], card_log._entry(
            {"event": "override_answered", "payload": {"answer": "no"}}))


if __name__ == "__main__":
    unittest.main()
