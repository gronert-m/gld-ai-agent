"""The fact ``compare`` of the card talk (added 2026-11-14).

The talk gets the stored COMPARE rows of the card: the lines that the card
shows, with shares, counts, years, ids and words only. After an accepted
revision, the next talk on the card gets the rows of the new revision. The
run is the GEO run of test_stored_compare, with INVENTED people and an
INVENTED WDI series."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import benchmark_tools as bt  # noqa: E402
import card_conversation  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import stored_compare as sc  # noqa: E402
import test_stored_compare as stc  # noqa: E402

TALK = "card_conversation_task"
QUESTION = "Why is the urban share above WDI?"
CHANGE = "Code 1 of Urban_Rural is urban. Apply it."
# The INVENTED values of the card after the revision: 10 urban people of 40.
REVISED = [1] * 10 + [0] * 30


def flat(text: str) -> str:
    return " ".join(text.replace("│", " ").split())


class TheCompareFactTests(unittest.TestCase):
    # The setup and the run of test_stored_compare. The class does not
    # inherit them, so that the tests of that file do not run twice.
    setUp = stc.TheConversationTests.setUp
    run_geo = stc.TheConversationTests.run_geo

    def talks(self, script):
        return [item for item in script.sessions if item.get("kind") == TALK]

    def test_the_talk_gets_the_stored_rows_that_the_card_shows(self):
        script_of = {}
        real = stc.run_tests.Script

        def keep(*args, **kwargs):
            script_of["script"] = real(*args, **kwargs)
            return script_of["script"]

        with mock.patch.object(stc.run_tests, "Script", keep):
            code, lines, kinds = self.run_geo(QUESTION)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        talk, = self.talks(script_of["script"])
        compare = talk["opening"]["card"]["compare"]
        self.assertEqual(sc.HEADING, compare[0])
        self.assertIn("source  WDI SP.URB.TOTL.IN.ZS", compare)
        self.assertTrue(any(f"{stc.URBAN_SHARE}" in line for line in compare))
        # Each line is a line of the card: the talk gets no row of the data.
        card = flat(text[text.index(stc.run_tests.TITLES["urban"]):])
        for line in compare:
            self.assertIn(flat(line), card)

    def test_the_next_talk_gets_the_rows_of_the_accepted_revision(self):
        # An attempt that code first reads after the change has the
        # values of the revision. Each earlier attempt keeps URBAN.
        before: set[str] = set()
        changed: list[bool] = []

        def values(_survey, _payload, root, **_kwargs):
            if not changed:
                before.add(str(root))
            revised = str(root) not in before
            return lambda: list(REVISED if revised else stc.URBAN)

        patch = mock.patch.object(bt, "card_values", values)
        patch.start()
        self.addCleanup(patch.stop)
        script_of = {}
        real = stc.run_tests.Script

        def keep(*args, **kwargs):
            script_of["script"] = real(*args, **kwargs)
            return script_of["script"]

        def talk_with(opening, _first):
            asked = opening.get("person_message") or opening.get("text")
            if asked == CHANGE:
                changed.append(True)
                return [("submit_variable_proposal",
                         {"variable": "urban", "proposal": geo.urban_recode()})]
            return []

        with mock.patch.object(stc.run_tests, "Script", keep):
            code, lines, kinds = self.run_geo(CHANGE, "s", QUESTION,
                                              talk_with=talk_with)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        talks = self.talks(script_of["script"])
        self.assertEqual(2, len(talks), text)
        first = talks[0]["opening"]["card"]["compare"]
        second = talks[1]["opening"]["card"]["compare"]
        # The weight of the first 26 people is 2, so 10 urban people give
        # 20 of 66.
        old, new = stc.URBAN_SHARE, round(100 * 20 / 66, 1)
        self.assertTrue(any(f"{old}" in line for line in first), first)
        self.assertTrue(any(f"{new}" in line for line in second), second)
        self.assertFalse(any(f"{old}" in line for line in second), second)



if __name__ == "__main__":
    unittest.main()
