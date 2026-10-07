"""Tests of the code checks of a mapping answer (docmap_claims).

Added (2026-10-06, document map). Both directions: a correct answer passes
with each claim "checked", and each fault (a wrong page, a page outside the
call, a wrong quote, an anchor outside its section, a short id that is not
at a line start, an unknown topic key, a fact that is also listed as not
printed, an unknown or a missing file) is refused with a message that names
the page or the quote. The texts are invented.
"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import docmap_fakes as fakes  # noqa: E402
import docmap_claims as claims  # noqa: E402

TEXTS = [
    "Labour Force Survey\nFor the members aged 15 years and above\n"
    "Date of the interview",
    "A. Activity in the reference week\nA1. During the last 7 days did you "
    "work for pay?\n1. Yes  A3\n2. No  continue",
    "A3. Did you look for work in the last 4 weeks?\n1. Yes\n2. No",
    "",
]


def part(pages=(1, 2, 3, 4), label="main.pdf", images=(4,)):
    return claims.Part(label=label, sha256="a" * 64, total=4,
                       pages=list(pages), texts=list(TEXTS),
                       image_pages=list(images))


def answer(**changes):
    entry = fakes.section(
        [[2, 3]], (2, "A. Activity in the reference week"),
        filters=[(1, "For the members aged 15 years and above")],
        skip=(2, "1. Yes A3"),
        min_age=(1, "aged 15 years and above", 15),
        period=(2, "During the last 7 days", "last 7 days"),
        universe=(1, "For the members aged 15 years and above"),
        not_printed=["provided_status"])
    entry.update(changes)
    return {"documents": [{"file": "main.pdf", "summary": "The main form.",
                           "sections": {"LS": entry}}]}


class CheckTests(unittest.TestCase):
    def test_a_correct_answer_passes_and_each_claim_is_checked(self):
        errors, kept = claims.check_answer(answer(), [part()])
        self.assertEqual([], errors)
        section = kept["main.pdf"]["sections"]["LS"]
        self.assertEqual([[2, 3]], section["pages"])
        for name in ("anchor", "skip_rules", "min_age", "reference_period",
                     "universe"):
            self.assertEqual("checked", section[name]["check"], name)
        self.assertEqual(15, section["min_age"]["value"])
        self.assertEqual(["provided_status"], section["not_printed"])

    def test_the_arrow_glyph_of_the_page_does_not_break_a_quote(self):
        # The page prints U+F0E8 between "Yes" and "A3", as GEO 2024 does.
        # The model can drop it or write an arrow.
        for quote in ("1. Yes A3", "1. Yes → A3", "1. Yes  A3"):
            self.assertEqual(("checked", ""),
                             claims.quote_check(part(), 2, quote), quote)

    def test_each_fault_is_refused_and_named(self):
        cases = [
            ({"pages": [[2, 9]]}, "pages 2-9 are outside the file"),
            ({"anchor": {"page": 3, "quote": "A. Activity in the reference "
                                             "week"}},
             "page 3: the quote \"A. Activity in the reference week\" is not "
             "on that page"),
            ({"anchor": {"page": 2, "quote": "A. Activity in the last month"}},
             "page 2: the quote \"A. Activity in the last month\" is not on "
             "that page"),
            ({"anchor": {"page": 1, "quote": "Labour Force Survey"}},
             "the LS anchor on page 1 is not on a page of the section ranges"),
            ({"skip_rules": {"page": 2, "quote": "A3"}},
             "page 2: the id \"A3\" is not at the start of a line"),
            ({"not_printed": ["unicorns"]},
             "not_printed holds \"unicorns\", which is not a key of LS"),
            ({"not_printed": ["universe"]},
             "LS gives universe and also lists it in not_printed"),
            ({"filter": [{"page": 7, "quote": "For the members"}]},
             "page 7 is outside the file"),
        ]
        for change, words in cases:
            with self.subTest(words=words):
                errors, _ = claims.check_answer(answer(**change), [part()])
                self.assertTrue(any(words in error for error in errors), errors)

    def test_a_page_outside_the_call_is_refused(self):
        errors, _ = claims.check_answer(answer(), [part(pages=(1, 2))])
        self.assertTrue(any("page 3, which was not sent in this call" in error
                            for error in errors), errors)

    def test_a_short_id_at_a_line_start_passes(self):
        errors, _ = claims.check_answer(
            answer(anchor={"page": 2, "quote": "A1."}), [part()])
        self.assertEqual([], errors)

    def test_an_unknown_file_and_a_missing_file_are_refused(self):
        wrong = answer()
        wrong["documents"][0]["file"] = "other.pdf"
        errors, _ = claims.check_answer(wrong, [part()])
        self.assertTrue(any("names the file \"other.pdf\"" in error
                            for error in errors))
        self.assertTrue(any("no entry for the file main.pdf" in error
                            for error in errors))

    def test_a_claim_on_a_page_with_no_text_is_an_image_claim(self):
        errors, kept = claims.check_answer(
            answer(pages=[[2, 4]], universe={"page": 4, "quote": "Anything"}),
            [part()])
        self.assertEqual([], errors)
        self.assertEqual("image",
                         kept["main.pdf"]["sections"]["LS"]["universe"]["check"])

    def test_the_keep_mode_marks_each_failed_claim_refuted(self):
        bad = answer(anchor={"page": 2, "quote": "A. Activity in the last "
                                                 "month"})
        errors, kept = claims.check_answer(bad, [part()])
        self.assertEqual(1, len(errors))
        section = kept["main.pdf"]["sections"]["LS"]
        self.assertEqual("refuted", section["anchor"]["check"])
        self.assertEqual("checked", section["universe"]["check"])

    def test_a_refuted_anchor_drops_the_ranges_of_its_section(self):
        # Added (2026-10-07, check round 1). The anchor is the only
        # evidence of the ranges (challenge point 11). An anchor on a page
        # that does not print it, and an anchor outside the ranges, both
        # leave the section with no range. The checked facts stay.
        for anchor in ({"page": 3, "quote": "A. Activity in the reference "
                                            "week"},
                       {"page": 1, "quote": "Labour Force Survey"}):
            errors, kept = claims.check_answer(answer(anchor=anchor), [part()])
            self.assertEqual(1, len(errors), anchor)
            section = kept["main.pdf"]["sections"]["LS"]
            self.assertEqual("refuted", section["anchor"]["check"])
            self.assertEqual([], section["pages"])
            self.assertEqual("checked", section["skip_rules"]["check"])
        # A checked anchor keeps the ranges.
        _, kept = claims.check_answer(answer(), [part()])
        self.assertEqual([[2, 3]], kept["main.pdf"]["sections"]["LS"]["pages"])


class MergeTests(unittest.TestCase):
    def test_two_chunks_merge_and_an_absence_needs_every_chunk(self):
        first = {"summary": "One.", "sections": {"LS": {
            "pages": [[2, 3]], "filter": [],
            "anchor": {"page": 2, "quote": "x", "check": "checked"},
            "skip_rules": None, "min_age": None, "reference_period": None,
            "universe": None, "not_printed": ["provided_status", "job_search"]}}}
        second = {"summary": "", "sections": {"LS": {
            "pages": [[15, 16]], "filter": [],
            "skip_rules": {"page": 15, "quote": "y", "check": "checked"},
            "min_age": None, "reference_period": None, "universe": None,
            "not_printed": ["provided_status", "skip_rules"]}}}
        third = {"summary": "Three.", "sections": {}}
        merged = claims.merge_parts([first, second, third])
        section = merged["sections"]["LS"]
        self.assertEqual("One.", merged["summary"])
        self.assertEqual([[2, 3], [15, 16]], section["pages"])
        self.assertEqual(15, section["skip_rules"]["page"])
        # provided_status: both chunks with LS list it, and the third has no
        # LS. job_search: the second chunk does not list it. skip_rules: one
        # chunk gives it.
        self.assertEqual(["provided_status"], section["not_printed"])

    def test_an_agent_in_no_chunk_has_no_section(self):
        merged = claims.merge_parts([{"summary": "x", "sections": {}}])
        self.assertEqual({}, merged["sections"])


if __name__ == "__main__":
    unittest.main()
