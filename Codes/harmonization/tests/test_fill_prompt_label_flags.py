"""The fill prompt says that a label fault gives a flag (2026-10-20).

Added (2026-10-20). Since 2026-10-17 the recode label rule never refuses a
proposal (proposal_transport._validate_candidate, source_labels). A code
with no value label and no cited label source, or a quote that code does not
find on the cited page, gives a label flag on the card, and the runtime
keeps the proposal. The fill prompt still said that the runtime refuses such
a recode and checks the quote. Owner, 2026-10-20, on the correction of
those lines: "yes, please update that".

The prompt still asks for the page or sheet and an exact quote of the
printed labels, and it still forbids a guess of the meaning of a code. The
card conversation adds its own rules after the fill prompt, and another
build owns those files, so this file tests the fill prompt only.

Every column, code, page and document is invented. The fill runs with a
scripted runner. No model call and no network call happen. Each rule is
tested in both directions.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import section_session  # noqa: E402
import source_labels  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import test_source_labels as label_tests  # noqa: E402

# The two sentences of the new text, as one line each.
UNLABELED_FLAG = ("A recode that maps a code with no value label and no cited "
                  "label source gets a label flag on the card. The flag names "
                  "the code and its target, and the runtime keeps the "
                  "proposal.")
QUOTE_FLAG = ("Code looks for the quote on the cited page. When code does not "
              "find the quote there, the runtime keeps the proposal, and the "
              "card shows a label flag for the person to review.")
# The old claims. Since 2026-10-17 the runtime does neither.
OLD_REFUSAL = "The runtime refuses a recode that maps such a code"
OLD_QUOTE_CHECK = "The runtime checks the quote"
OLD_FOUND_QUOTE = "a quote that the runtime finds"


def flat(text: str) -> str:
    return " ".join(text.split())


def fill_prompt() -> str:
    return flat(section_session.FILL_PROMPT.read_text(encoding="utf-8"))


def flag_lines(proposal) -> list[str]:
    return [item["issue"] for item in proposal.get("limitations") or []
            if item["needed_evidence"] == source_labels.FLAG_EVIDENCE]


class ThePromptTextTests(unittest.TestCase):
    """The prompt file: the flag text is there, the refusal text is gone."""

    def test_the_prompt_says_a_label_fault_gives_a_flag(self):
        text = fill_prompt()
        self.assertIn(UNLABELED_FLAG, text)
        self.assertIn(QUOTE_FLAG, text)
        self.assertNotIn(OLD_REFUSAL, text)
        self.assertNotIn(OLD_QUOTE_CHECK, text)
        self.assertNotIn(OLD_FOUND_QUOTE, text)
        # The ban on a guess comes before the flag sentence.
        self.assertLess(text.index("Never guess its meaning."),
                        text.index(UNLABELED_FLAG))

    def test_no_sentence_says_that_a_label_or_a_quote_is_refused(self):
        sentences = re.split(r"(?<=[.;:])\s+", fill_prompt())
        refusals = [sentence for sentence in sentences
                    if re.search(r"\brefus", sentence)]
        # The other refusals of the prompt stay (routes, the report reads,
        # the level list, the cross-tabulation, the 2% step), so the scan
        # finds sentences.
        self.assertTrue(refusals)
        # A sentence about a label, a quote or a recode of a code with no
        # label must not say "refuse". The old sentence was "The runtime
        # refuses a recode that maps such a code."
        self.assertEqual([], [sentence for sentence in refusals
                              if re.search(r"\b(label|quote|recode)", sentence)])

    def test_the_prompt_keeps_the_evidence_rules(self):
        # The other direction: the correction keeps every rule that makes
        # the agent cite a source and never guess a code.
        # Each rule is also in the prompt before the correction, so this
        # test shows that the correction removed no rule.
        text = fill_prompt()
        lower = text.lower()
        for rule in ("label must come from a document",
                     "For a sheet, cite page 1",
                     "Quote the printed code labels.",
                     "A stored code that no document explains stays missing.",
                     "Declare it a missing code of the source.",
                     "Never guess its meaning.",
                     "send an unresolved proposal",
                     '"' + review.CODES_UNREADABLE + '"'):
            with self.subTest(rule=rule):
                self.assertIn(rule, text)
        self.assertIn("the card shows the label with its document and page "
                      "or sheet.", lower)
        self.assertRegex(text, r"cite it with an? (exact )?quote")


class TheSystemPromptTests(fill_tests.SectionFillCase):
    """The text reaches the system prompt of a fill, in every section."""

    def test_the_fill_system_prompt_holds_the_flag_sentences(self):
        _result, runners = self.fill([self.three_good()])
        system = flat(runners[0].system)
        self.assertIn(UNLABELED_FLAG, system)
        self.assertIn(QUOTE_FLAG, system)
        self.assertIn("Never guess its meaning.", system)
        self.assertNotIn(OLD_REFUSAL, system)
        self.assertNotIn(OLD_QUOTE_CHECK, system)

    def test_the_sentences_are_outside_the_section_passages(self):
        raw = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        for section in ("GEO", "DEM", "LS", "JOB", None):
            with self.subTest(section=section):
                text = flat(section_session.prompt_for_section(raw, section))
                self.assertIn(UNLABELED_FLAG, text)
                self.assertIn(QUOTE_FLAG, text)


class TheRuntimeAgreesTests(unittest.TestCase):
    """What the prompt says is what the runtime does."""

    session = label_tests.PersonLabelOverrideTests.session
    submit = label_tests.PersonLabelOverrideTests.submit
    proposal = label_tests.PersonLabelOverrideTests.proposal

    def test_an_unlabeled_recode_is_kept_with_a_flag(self):
        proposal = self.proposal()
        accepted, validation = self.submit(proposal)
        self.assertEqual(proposal["construction"], accepted["construction"])
        self.assertEqual(["no_label"],
                         [problem["kind"] for problem
                          in validation["source_label_override"]["problems"]])
        lines = flag_lines(accepted)
        self.assertEqual(1, len(lines))
        # The flag names the code and its target, as the prompt says.
        self.assertIn("The agent mapped code 1 to 1 married", lines[0])

    def test_a_quote_that_code_does_not_find_is_kept_with_a_flag(self):
        proposal = label_tests.with_source(
            self.proposal(), quote="Invented words that are not on the page")
        accepted, validation = self.submit(proposal)
        self.assertEqual(proposal["construction"], accepted["construction"])
        self.assertEqual(["quote_not_found"],
                         [problem["kind"] for problem
                          in validation["source_label_override"]["problems"]])
        lines = flag_lines(accepted)
        self.assertEqual(1, len(lines))
        self.assertIn("Code did not find the quote on that page.", lines[0])

    def test_a_quote_that_code_finds_gives_no_flag(self):
        # The other direction: a cited source with a quote of its page is a
        # clean proposal.
        accepted, validation = self.submit(
            label_tests.with_source(self.proposal()))
        self.assertEqual([], flag_lines(accepted))
        self.assertNotIn("source_label_override", validation)

    def test_a_schema_fault_still_refuses(self):
        # The prompt still says that the runtime checks the schema. Only the
        # label rule became a flag.
        proposal = self.proposal()
        proposal.pop("domain")
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            self.submit(proposal)


if __name__ == "__main__":
    unittest.main()
