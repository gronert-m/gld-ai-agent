"""The talk on a card goes back to an earlier card (go_to_card).

Added (2026-11-14, go back to a card). Owner, 2026-11-13: "Or it can even
let me return to previous cards if I asked it to do that". The talk only
queues the earlier card. The talk ends, the current card keeps no
decision, the earlier card opens with its keys, and the current card shows
again after it. Every message is INVENTED.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card_conversation  # noqa: E402
import general_tools  # noqa: E402
import proposal_review  # noqa: E402
import section_run  # noqa: E402
import test_card_agent as agent_tests  # noqa: E402

# INVENTED: the request of the person on the urban card.
BACK = "Go back to subnatid1, please."
# The scripted model asks for the card of the talk first, then for subnatid1.
PLAN = [(general_tools.GO_TOOL, {"variable": "urban"}),
        (general_tools.GO_TOOL, {"variable": "subnatid1"})]
URBAN_CARD = "Geography (GEO) 2/2 - urban"


class TheGoBackTests(agent_tests.AgentCase):
    def go_back(self, *answers):
        script = agent_tests.AgentScript({BACK: [(None, PLAN)]})
        code, _lines, text = self.run_geo(script, *answers)
        (talk,) = agent_tests.talks(script)
        return code, text, talk, script

    def current(self, name):
        attempt = self.case.current(name)
        return attempt.name, proposal_review.outcome(attempt)

    def test_the_earlier_card_opens_and_no_decision_changes(self):
        code, text, talk, script = self.go_back("yes", "a", "s", BACK, "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn(general_tools.GO_TOOL, script.tools[-1])
        same, queued = talk["replies"]
        self.assertEqual("refused", same["status"])
        self.assertEqual(general_tools.GO_SAME.format(variable="urban"), same["reason"])
        self.assertEqual("queued", queued["status"])
        self.assertIn(card_conversation.GO_LINE.format(variable="subnatid1"), text)
        # The urban card shows again after subnatid1, and both keep the
        # decision that the person typed.
        self.assertEqual(2, text.count(URBAN_CARD))
        self.assertEqual("approved", self.current("subnatid1")[1])
        self.assertEqual("approved", self.current("urban")[1])

    def test_the_end_of_input_on_the_earlier_card_keeps_every_decision(self):
        _code, text, _talk, _script = self.go_back("yes", "a", "s", BACK)
        name, outcome = self.current("subnatid1")
        # The approval of before stays (keep_before), and urban has none.
        self.assertEqual("approved", outcome, text)
        self.assertNotIn("reopened", name)
        self.assertEqual("open", self.current("urban")[1])

    def test_a_skip_on_the_earlier_card_runs_the_card_that_reads_it_again(self):
        real = section_run.CardReview

        def review(*args, **options):
            # urban reads subnatid1 in this test only.
            if args and args[0] == "urban":
                args = list(args)
                args[5] = lambda names: "subnatid1" in names
            return real(*args, **options)

        with mock.patch.object(section_run, "CardReview", review):
            code, text, _talk, _script = self.go_back("yes", "a", "s", BACK, "k", "a")
        self.assertEqual(0, code, text)
        self.assertEqual("skipped", self.current("subnatid1")[1])
        name, outcome = self.current("urban")
        self.assertEqual("approved", outcome)
        self.assertIn("reopened", name)
        first = self.attempts("urban")[0]
        self.assertNotIn("reopened", first.name)
        self.assertEqual("open", proposal_review.outcome(first))


if __name__ == "__main__":
    unittest.main()
