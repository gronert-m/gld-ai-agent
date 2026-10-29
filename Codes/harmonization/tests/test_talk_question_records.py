"""A card talk may add a record for a question that it read in the talk.

Added (2026-10-20, talk question records). On an lstatus card talk the
agent drafted routes on two questions that the evidence of the first
message did not hold. The check refused each id in `questionnaire_when`,
because `proposal.questions` had no record for it. The prompt rule "Cite a
question only when it is in the evidence of the first message" kept the
agent from adding a record, also after a page read. Owner, 2026-10-20:
"Yes it should add a record for a question that it reads during the talk."

The prompts now say: each question id needs a record in
`proposal.questions`; a talk may add a complete record for a question that
it read on a page in this talk, and cite that page; without a record, the
agent tests the column with `source_id` in `when` and leaves the id out of
`questionnaire_when`; it never cites a question that it did not read. The
check (schema_catalog.validate_proposal) does not change. The tests below
show that the check accepts the two forms of the rule and still refuses an
id with no record.

Each check runs in both directions. Every question, column and page is
invented. No model call and no network call happen.
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation as cc  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
from test_schema_catalog import lstatus_routing, source  # noqa: E402

OLD_RULE = ("Cite a question only when it is in the evidence of the first "
            "message.")
RECORD_RULE = (
    "Each question id in a binding, a data condition, `questionnaire_when`, a "
    "substitute or a data step needs a record in `proposal.questions`.",
    "You may also add a record for a question that you read on a page in "
    "this talk with the document tools: give the record every field of a "
    "question of the output schema, copy the text and the options as the "
    "page prints them, and cite that page in an evidence item of kind "
    "`questionnaire` that the record names in `evidence_refs`.",
    "Without a record, test the column of the question with `source_id` in "
    "`when`, and leave the question id out of `questionnaire_when` and the "
    "bindings.",
    "Never cite a question that is not in the evidence and that you did not "
    "read in this talk.",
)
LSTATUS_RULE = (
    "Name in it only a question that has a record in `proposal.questions`: a "
    "question of the evidence, or a question that you read on a page in this "
    "talk (the record rule above).",
    "Leave out a question with no record, and test its column with "
    "`source_id` in `when`.",
)


def flat(text: str) -> str:
    return " ".join(text.split())


def conversation(variables: list[str], section: str):
    """A CardConversation with only the fields that _prompt_text reads.

    CHANGED (2026-10-27, the card agent): the session has no mode, so the
    helper takes none. Owner, 2026-10-26: "Yes please" (one session)."""
    talk = object.__new__(cc.CardConversation)
    talk.variables = variables
    talk.section = section
    return talk


class ThePromptTests(unittest.TestCase):
    def test_the_talk_prompt_lets_a_talk_add_a_record(self):
        text = flat(cc.TALK_PROMPT.read_text(encoding="utf-8"))
        for sentence in RECORD_RULE:
            with self.subTest(sentence=sentence[:40]):
                self.assertIn(sentence, text)
        self.assertNotIn(OLD_RULE, text)
        self.assertIn("Cite a question only by the rule below.", text)
        # The direct instruction still sends at once.
        self.assertIn("in your first request, with no search and no read", text)
        self.assertNotIn("—", text)

    def test_the_lstatus_talk_prompt_names_only_recorded_questions(self):
        text = flat(cc.LSTATUS_TALK_PROMPT.read_text(encoding="utf-8"))
        for sentence in LSTATUS_RULE:
            with self.subTest(sentence=sentence[:40]):
                self.assertIn(sentence, text)
        self.assertIn("Write it with question ids only, also for a question "
                      "that the data does not hold. Code never runs it.", text)
        self.assertIn('`when` is the data logic: the condition that runs on '
                      'the data. Give each route a short `label` of at most '
                      '40 characters', text)
        self.assertNotIn("—", text)

    def test_change_mode_gets_the_rule_and_the_fill_does_not(self):
        lstatus = flat(conversation(["lstatus"], "LS")._prompt_text())
        urban = flat(conversation(["urban"], "GEO")._prompt_text())
        for text in (lstatus, urban):
            self.assertIn(RECORD_RULE[1], text)
            self.assertNotIn(OLD_RULE, text)
        self.assertIn(LSTATUS_RULE[0], lstatus)
        self.assertLess(lstatus.index(RECORD_RULE[1]), lstatus.index(LSTATUS_RULE[0]))
        # The other direction: the lstatus rule stays on the lstatus card,
        # and the fill gets neither rule.
        # CHANGED (2026-10-27, the card agent): question mode is gone, so
        # the loop checks the fill only. It checked the prompt of question
        # mode too. Owner, 2026-10-26: "Yes please" (one session).
        self.assertNotIn(LSTATUS_RULE[0], urban)
        fill = flat(section_session.FILL_PROMPT.read_text(encoding="utf-8"))
        for text in (fill,):
            self.assertNotIn(RECORD_RULE[1], text)
            self.assertNotIn(LSTATUS_RULE[0], text)


def eq(question_id, value):
    return {"input": {"question_id": question_id}, "operator": "eq",
            "value": value}


def column(source_id, value):
    return {"input": {"source_id": source_id}, "operator": "eq", "value": value}


def without_record():
    """An invented lstatus proposal whose first route also tests the column
    q33 of a question that has no record."""
    p = lstatus_routing()
    p["sources"].append(source("q33"))
    p["construction"]["routes"][0]["when"] = {"all": [eq("Q1", 1),
                                                      column("q33", 1)]}
    return p


def with_record(p):
    """The proposal with a complete record of Q33, read on page 3 in the
    talk, and the evidence item of that page."""
    record = copy.deepcopy(p["questions"][0])
    record.update(id="Q33", printed_id="33", page=3, evidence_refs=["e2"],
                  text_en="Did you grow crops mainly for sale last week?")
    p["questions"].append(record)
    p["evidence"].append({"id": "e2", "kind": "questionnaire",
                          "reference": "synthetic-form", "page": 3,
                          "quote": "Did you grow crops mainly for sale last week?"})
    p["construction"]["routes"][0]["questionnaire_when"] = {
        "all": [eq("Q1", 1), eq("Q33", 1)]}
    return p


class TheCheckTests(unittest.TestCase):
    """The check accepts each form that the prompt asks for."""

    def test_a_column_with_source_id_and_no_record_passes(self):
        p = without_record()
        self.assertNotIn("Q33", str(p["construction"]["routes"][0]
                                    ["questionnaire_when"]))
        catalog.validate_proposal(p)

    def test_an_id_with_no_record_is_still_refused(self):
        p = without_record()
        p["construction"]["routes"][0]["questionnaire_when"] = {
            "all": [eq("Q1", 1), eq("Q33", 1)]}
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(p)
        self.assertEqual("Questionnaire condition names an unknown question: "
                         "Q33", str(caught.exception))
        # A binding of an id with no record is refused first.
        # CHANGED (2026-10-27, check audit): one error now names every
        # reference fault with their count, so the condition on Q33 comes
        # after the binding. The assertion was the one message "Unknown bound
        # question: Q33".
        p["bindings"].append({"question_id": "Q33", "status": "matched",
                              "source_ids": ["q33"], "code_map": [],
                              "explanation": "Invented binding."})
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(p)
        self.assertEqual("2 faults: Unknown bound question: Q33; Questionnaire "
                         "condition names an unknown question: Q33",
                         str(caught.exception))
        self.assertEqual(2, caught.exception.count)

    def test_a_complete_record_of_a_page_read_in_the_talk_passes(self):
        p = with_record(without_record())
        catalog.validate_proposal(p)
        # With the record, a binding of the question to its column passes too.
        p["bindings"].append({"question_id": "Q33", "status": "matched",
                              "source_ids": ["q33"], "code_map": [
                                  {"question_code": code, "source_id": "q33",
                                   "stored_codes": [code]} for code in (1, 2)],
                              "explanation": "Invented binding."})
        catalog.validate_proposal(p)

    def test_a_record_without_its_page_evidence_is_refused(self):
        p = with_record(without_record())
        p["evidence"] = [item for item in p["evidence"] if item["id"] != "e2"]
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(p)
        self.assertEqual("Unknown evidence reference: e2", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
