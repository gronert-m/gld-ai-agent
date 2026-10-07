"""Tests of the free outline (docmap_outline) and the claims of code.

Added (2026-10-06, document map). The PDFs are made by the tests with
invented text. Each rule is tested in both directions: the outline finds
what a page prints, and it proves an absence only when every page has text.
The page "1. Employee  B12" is the form of GEO 2024 page 5: routing with no
skip word.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import docmap_fakes as fakes  # noqa: E402
import docmap_claims as claims  # noqa: E402
import docmap_outline as outline  # noqa: E402

FILLER = ("Interviewer: read each question aloud and write the code of the "
          "answer in the box. Do not read the codes. ") * 3


def page(*lines: str) -> str:
    return "\n".join([*lines, FILLER[:120], FILLER[120:240]])


class OutlineTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)

    def pdf(self, pages):
        return outline.read_pages(fakes.write_pdf(self.root / "q.pdf", pages))

    def test_the_id_shape_and_the_ids_of_each_page(self):
        pages = self.pdf([
            page("Labour Force Survey", "For the members aged 15 and above"),
            page("A. Activity", "A1. Did you work last week?", "1. Yes  A3",
                 "2. No  continue", "A2. Did you have a job?", "1. Yes",
                 "2. No"),
            page("A3. Did you look for work?", "1. Yes  B1", "2. No  B1",
                 "B1. What was your main job?", "B2. Your status?",
                 "1. Employee  B12", "2. Own business  B10"),
        ])
        held = outline.pdf_outline(pages)
        self.assertEqual("letter-dotted", held["id_shape"])
        self.assertEqual({"2": ["A1", "A2"], "3": ["A3", "B1", "B2"]},
                         held["ids_by_page"])
        self.assertEqual([], held["image_pages"])
        self.assertEqual({"2": 2, "3": 4}, held["routing_lines"])
        self.assertEqual({"2": 4, "3": 4}, held["option_lines"])

    def test_routing_with_no_skip_word_is_found(self):
        # "1. Employee  B12" holds no skip word. The id at the end of the
        # option line is the routing (GEO 2024 page 5).
        self.assertTrue(outline.is_routing_line("1. Employee  B12",
                                                "letter-dotted"))
        self.assertTrue(outline.is_routing_line("2. No  continue", None))
        self.assertTrue(outline.is_routing_line("If no, go to Q5", None))
        # An option with no target, a question line and plain text are no
        # routing.
        self.assertFalse(outline.is_routing_line("1. Employee", "letter-dotted"))
        self.assertFalse(outline.is_routing_line("B12. How many employees?",
                                                 "letter-dotted"))
        self.assertFalse(outline.is_routing_line("The employee works for B12",
                                                 "letter-dotted"))

    def test_too_few_ids_give_no_shape(self):
        pages = self.pdf([page("A1. One question", "A2. Two questions")])
        self.assertIsNone(outline.pdf_outline(pages)["id_shape"])

    def test_a_page_with_little_text_is_an_image_page(self):
        pages = self.pdf([page("A1. Did you work?"), "A2. Short"])
        self.assertEqual([2], pages.image_pages)
        held = outline.pdf_outline(pages)
        self.assertEqual([2], held["image_pages"])
        self.assertEqual([1], held["text_pages"])

    def test_pages_with_the_same_text_have_the_same_hash(self):
        same = page("A1. Did you work?", "1. Yes", "2. No")
        pages = self.pdf([same, same, page("B1. Other text", "1. Yes")])
        hashes = outline.pdf_outline(pages)["text_hashes"]
        self.assertEqual(hashes["1"], hashes["2"])
        self.assertNotEqual(hashes["1"], hashes["3"])

    def test_a_file_that_is_not_a_pdf_gets_its_rows(self):
        path = self.root / "layout.txt"
        path.write_text("Q1 age\nQ2 sex\n\nQ3 marital status\n", encoding="utf-8")
        held, problem = outline.rows_outline(path)
        self.assertEqual("", problem)
        self.assertEqual(3, held["rows"])
        self.assertEqual("[line 1] Q1 age", held["first_rows"][0])


class FeatureTests(unittest.TestCase):
    """The two absences that code proves for the whole document."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)

    def features(self, pages):
        read = outline.read_pages(fakes.write_pdf(self.root / "q.pdf", pages))
        return claims.features(outline.pdf_outline(read), len(read.texts))

    def test_no_routing_is_checked_when_every_page_has_text_and_ids(self):
        found = self.features([
            page("A1. Age?", "1. Under 15", "2. 15 or more"),
            page("A2. Sex?", "1. Male", "2. Female", "A3. Married?",
                 "A4. School?", "A5. Work?", "1. Yes", "2. No"),
        ])
        self.assertEqual({"state": "absent", "check": "checked",
                          "source": "code"}, found["skip_rules"])
        self.assertEqual("present", found["code_lists"]["state"])

    def test_a_routing_line_refutes_the_absence(self):
        # The same document with the GEO page 5 form gives routing, so no
        # absence can be claimed.
        found = self.features([
            page("A1. Age?", "1. Under 15", "2. 15 or more"),
            page("A2. Sex?", "1. Male", "2. Female", "A3. Status?",
                 "1. Employee  B12", "A4. School?", "A5. Work?"),
        ])
        self.assertEqual("present", found["skip_rules"]["state"])
        self.assertEqual([2], found["skip_rules"]["pages"])

    def test_an_image_page_leaves_the_absence_unknown(self):
        found = self.features([
            page("A1. Age?", "1. Under 15", "A2. Sex?", "A3. Married?",
                 "A4. School?", "A5. Work?"),
            "scan",
        ])
        self.assertEqual("unknown", found["skip_rules"]["state"])
        self.assertEqual("present", found["code_lists"]["state"])

    def test_no_id_shape_leaves_the_routing_unknown(self):
        found = self.features([page("How old are you?", "Write the age.")])
        self.assertEqual("unknown", found["skip_rules"]["state"])
        self.assertEqual({"state": "absent", "check": "checked",
                          "source": "code"}, found["code_lists"])


if __name__ == "__main__":
    unittest.main()
