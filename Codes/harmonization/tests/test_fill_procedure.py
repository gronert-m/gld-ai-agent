"""The procedure block of the Fill agent (added 2026-11-14).

The Fill prompt holds the ordered steps of a batch, after its first
paragraph. The card talk and the second look build on the same prompt
code, but their prompts do not hold the steps."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import card_conversation as cc  # noqa: E402
import reference_payload  # noqa: E402
import second_look as sl  # noqa: E402
import section_session as ss  # noqa: E402

FIRST_LINE = "How you work on a batch, in order:"
PROMPTS = HERE.parent / "prompts"


def prompt_of(cls, evidence=None, section="SEC", variables=("whours_2",)):
    """The system prompt text of a session of the class. The test sets
    only the fields that the prompt code reads."""
    session = object.__new__(cls)
    session.evidence = dict(evidence or {})
    session.section = section
    session.variables = list(variables)
    return cls._prompt_text(session)


def first_line(name):
    return (PROMPTS / name).read_text(encoding="utf-8").strip().splitlines()[0]


class FillProcedureTests(unittest.TestCase):
    def test_fill_prompt_holds_the_block_once(self):
        text = prompt_of(ss.SectionFillSession)
        self.assertEqual(text.count(FIRST_LINE), 1)

    def test_talk_and_second_look_do_not_hold_the_block(self):
        for cls in (cc.CardConversation, sl.SecondLookSession):
            with self.subTest(cls=cls.__name__):
                self.assertNotIn(FIRST_LINE, prompt_of(cls))

    def test_order_with_primary_card_and_reference(self):
        evidence = {reference_payload.PRIMARY_EVIDENCE_KEY: {},
                    reference_payload.EVIDENCE_KEY: {}}
        text = prompt_of(ss.SectionFillSession, evidence)
        places = [text.find(FIRST_LINE),
                  text.find(first_line("section-fill-second-job.md")),
                  text.find(first_line("section-fill-reference.md")),
                  text.find("whours, unempldur_l and unempldur_u may use")]
        self.assertNotIn(-1, places)
        self.assertEqual(places, sorted(places))


if __name__ == "__main__":
    unittest.main()
