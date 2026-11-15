"""The fill and the find tell the agent to test the routing of the own-use
people in the data before it sets icls_v.

Added (2026-11-14, Issue 56). An lstatus run set icls_v to ICLS-19 only
because the questionnaire has an own-use question. The owner: "we have to
be clear what 'follow-up answers' mean." So the fill prompt defines the
own-use-only people, the follow-up columns and a follow-up answer, and it
gives the decision. The find prompt no longer says that ICLS-19 excludes
the own-use producers, because that sentence made the question a cue.
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import questionnaire_extract as qx  # noqa: E402
import section_session  # noqa: E402

FIRST = "An own-use production question alone does not decide icls_v."
FILL = (
    FIRST,
    "Before you set icls_v, test the routing in the data with "
    "`cross_tabulate_columns` or another count tool.",
    "An own-use-only person answers yes to the own-use production question.",
    "A follow-up column is a raw column of a job question in the reference "
    "period of the work question.",
    "A follow-up answer is a real value in a follow-up column.",
    "When nearly all own-use-only people have follow-up answers, the "
    'questionnaire counts them as employed, and icls_v is "ICLS-13".',
    "When nearly none of them have follow-up answers, the questionnaire routes "
    'them out of the employment questions, and icls_v is "ICLS-19".',
    "When the counts are mixed, do not decide alone.",
    "Write the counts as one limitation of icls_v.",
)
OLD_FIND = "ICLS-19 excludes people who produce only for their own use"


def flat(text: str) -> str:
    return " ".join(text.split())


class TheIclsTextTests(unittest.TestCase):

    def test_the_ls_fill_holds_the_routing_test(self):
        text = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        ls = flat(section_session.prompt_for_section(text, "LS"))
        for sentence in FILL:
            with self.subTest(sentence=sentence[:40]):
                self.assertEqual(1, ls.count(sentence))
        # The other direction: the fill of another agent keeps its text.
        self.assertNotIn(FIRST, flat(section_session.prompt_for_section(text, "GEO")))

    def test_the_ls_find_drops_the_cue(self):
        text = qx.FIND_PROMPT.read_text(encoding="utf-8")
        ls = flat(section_session.prompt_for_section(text, "LS"))
        self.assertEqual(1, ls.count(FIRST))
        self.assertIn("So also list the job questions of the reference period", ls)
        self.assertNotIn(OLD_FIND, flat(text))


if __name__ == "__main__":
    unittest.main()
