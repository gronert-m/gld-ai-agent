"""The talk on a card reads the earlier cards of the run (Added 2026-11-14).

Owner, 2026-11-13: "the variable card agent should be able to check those
information in the previous cards" and "test also on asking how it coded
previous cards". The talk on urban gets the read tools of the general agent
(general_tools.TalkCards). A scripted runner plays the model: it lists the
cards and reads the subnatid1 card. Every message is INVENTED. The survey is
the invented GEO survey of the test fixtures."""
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

import general_tools  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import proposal_review  # noqa: E402
import test_card_agent as agent_tests  # noqa: E402

# INVENTED: the question of the person on the urban card.
MESSAGE = "How did you code subnatid1?"
# The calls of the scripted model: it lists the cards, then reads one.
READS = [(general_tools.LIST_TOOL, {"names": ["subnatid1", "urban"]}),
         (general_tools.CARD_TOOL, {"variable": "subnatid1"})]


class TheEarlierCardTests(agent_tests.AgentCase):
    def read_on_urban(self, *answers, plan=None, no_source=()):
        """Run GEO, ask MESSAGE in the talk on urban, and give the talk, the
        tools of the talk and the replies of the reads."""
        script = agent_tests.AgentScript({MESSAGE: [(None, plan or READS)]})
        script.no_source = set(no_source)
        schemas: list[list[dict]] = []
        factory = script.factory

        def keep(provider, system, tools, dispatch, *, observer=None):
            schemas.append([dict(tool) for tool in tools])
            return factory(provider, system, tools, dispatch, observer=observer)

        script.factory = keep
        code, lines, text = self.run_geo(script, *answers)
        self.assertEqual(0, code, text)
        (talk,) = agent_tests.talks(script)
        self.assertEqual("urban", talk["opening"]["card"]["variable"])
        return talk, schemas[-1], talk["replies"]

    def test_the_talk_reads_how_subnatid1_was_coded(self):
        plan = [*READS, (general_tools.CARD_TOOL, {"variable": "educat4"})]
        talk, tools, (listed, card, none) = self.read_on_urban(
            "yes", "a", "s", MESSAGE, "", "a", plan=plan)
        # The talk offers the four read tools, each with the words for the model.
        offered = {tool["name"]: tool for tool in tools}
        self.assertLessEqual(general_tools.TALK_TOOLS, set(offered))
        self.assertNotIn(general_tools.CHANGE_TOOL, offered)
        self.assertNotIn(general_tools.OPEN_TOOL, offered)
        for name in general_tools.TALK_TOOLS:
            self.assertTrue(offered[name]["description"].endswith(general_tools.TALK_NOTE))
        rows = {row["name"]: row for row in listed["rows"]}
        self.assertEqual("approved", rows["subnatid1"]["outcome"])
        # The facts equal the facts of the talk on the subnatid1 card.
        current = self.case.current("subnatid1")
        self.assertEqual(proposal_review.conversation_facts(current), card["facts"])
        self.assertEqual("approved", card["outcome"])
        self.assertEqual("approve", card["decision"])
        facts = card["facts"]
        self.assertEqual(geo.subnatid1_recode()["construction"]["mapping"],
                         facts["proposal"]["construction"]["mapping"])
        summary = facts["result_summary"]
        self.assertEqual(4, summary["total_rows"])
        self.assertEqual([("2 - Beta", 2, 50.0)],
                         [(row["value"], row["rows"], row["percent"])
                          for row in summary["distribution"] if row["rows"] == 2])
        self.assertEqual("pass", facts["checker_status"])
        self.assertEqual([], facts["checker_findings"])
        # No respondent value and no minimum or maximum of a column.
        text = json.dumps([listed, card, none])
        self.assertNotIn(geo.CATEGORY_SENTINEL, text)
        self.assertNotIn(str(geo.MEAN_SENTINEL), text)
        self.assertFalse(keys_named(card, {"min", "max", "minimum", "maximum"}))
        # A variable with no card in this run gets the refusal.
        self.assertEqual("refused", none["status"])
        self.assertEqual(general_tools.NO_CARD.format(variable="educat4"), none["reason"])

    def test_a_skipped_and_a_missing_card_say_so(self):
        for key, outcome, decision in (("k", "skipped", "skip"),
                                       ("m", "missing", "missing")):
            with self.subTest(key=key):
                self.case.doCleanups()
                self.case.setUp()
                self.work = self.case.work
                talk, tools, (listed, card) = self.read_on_urban(
                    "yes", key, "s", MESSAGE, "", "a")
                rows = {row["name"]: row for row in listed["rows"]}
                self.assertEqual(outcome, rows["subnatid1"]["outcome"])
                self.assertEqual(outcome, card["outcome"])
                self.assertEqual(decision, card["decision"])
                self.assertEqual(proposal_review.conversation_facts(
                    self.case.current("subnatid1")), card["facts"])

    def test_an_unresolved_card_says_so_with_its_reason(self):
        talk, tools, (listed, card) = self.read_on_urban(
            "yes", "k", "s", MESSAGE, "", "a", no_source={"subnatid1"})
        rows = {row["name"]: row for row in listed["rows"]}
        self.assertEqual("unresolved", rows["subnatid1"]["outcome"])
        self.assertEqual("unresolved", card["outcome"])
        facts = card["facts"]
        self.assertEqual(proposal_review.conversation_facts(
            self.case.current("subnatid1")), facts)
        self.assertEqual("blocked", facts["checker_status"])
        self.assertTrue(facts["checker_findings"])
        # The reason of the card: the find marked no source.
        self.assertEqual(geo.NO_SOURCE_REASON, facts["reason"])


def keys_named(value, names) -> bool:
    """True when a mapping in ``value`` has a key of ``names``."""
    if isinstance(value, dict):
        return any(key in names or keys_named(item, names) for key, item in value.items())
    if isinstance(value, list):
        return any(keys_named(item, names) for item in value)
    return False


if __name__ == "__main__":
    unittest.main()
