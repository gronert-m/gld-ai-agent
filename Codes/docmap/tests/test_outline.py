"""Tests of the free outline (docmap_outline) and the claims of code.

Added (2026-10-06, document map). The PDFs are made by the tests with
invented text. Each rule is tested in both directions: the outline finds
what a page prints, and it gives an absence only when every page has
text. Code proves no absence, so an absence has the check "hint" (check
round 3).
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

    def test_the_glued_and_suffixed_targets_of_geo_are_routing(self):
        # Added (2026-10-07, check round 1). GEO 2024 and GEO 2019 print
        # the glyph U+F0E8 glued to the target id, and ids with a suffix.
        glyph = "\uf0e8"
        for line in (f"4. Other (non-family) person {glyph}B26",
                     f"1. More hours than usual {glyph} C7 (a)",
                     f"3. Fewer hours than usual{glyph} C6(b)",
                     f"3. Mainly for own/family use {glyph} B7D",
                     f"2. No {glyph} E3B",
                     # A glyph on an option line with no id after it.
                     f"2. Other household member (Number)___{glyph}",
                     # Invented forms with a bracket, a chevron or a suffix.
                     "1. Yes (A3)", "1. Yes [A3]", "1. Yes >>A3",
                     "1. Yes  A3 (a)", "2. No \u21e8 A5"):
            self.assertTrue(outline.is_routing_line(line, "letter-dotted"),
                            line)
        # An option whose own text holds a number or a bracket is no
        # routing.
        for line in ("2. 15 or more", "97. Other (specify)", "1. Grade (a)"):
            self.assertFalse(outline.is_routing_line(line, "letter-dotted"),
                             line)

    def test_a_line_that_names_an_id_after_its_start(self):
        # Added (2026-10-07, check round 1). Routing in words that the
        # routing rule does not know.
        for line in ("If No, proceed to B5", "Si la respuesta es 2, pase a P8",
                     "Ask B6 only if B5 = 1", "B6. Ask only if B5 = 1",
                     "2. No (pase a P5)"):
            self.assertTrue(outline.names_an_id(line, "letter-dotted"), line)
        # The id that starts a question line, an option code, a number and
        # an id inside a longer word are no mention.
        for line in ("B5. Did you look for work?", "A1 Did you work?",
                     "1. Under 15", "2. 15 or more", "Form LFSB12 of 2024"):
            self.assertFalse(outline.names_an_id(line, "letter-dotted"), line)
        self.assertFalse(outline.names_an_id("If No, proceed to B5", None))

    def test_a_line_that_holds_only_an_id_is_a_mention(self):
        # Added (2026-10-07, check round 2). pypdf gives the target of a
        # skip column as a line of its own, such as "B3" after "2. No".
        for line in ("B3", "  B12 ", "B3.", "B7D", "C7 (a)", "A1.5", "(B3)"):
            self.assertTrue(outline.names_an_id(line, "letter-dotted"), line)
        self.assertTrue(outline.names_an_id("Q12a", "letter-number"))
        self.assertTrue(outline.names_an_id("2.3", "number-dotted"))
        # A question start, an option, a page number, a header word and a
        # longer word are no mention.
        for line in ("B3. Did you work?", "2. No", "5", "Skip", "SKIP",
                     "Page 3", "LFSB12"):
            self.assertFalse(outline.names_an_id(line, "letter-dotted"), line)
        self.assertFalse(outline.names_an_id("B3", None))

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
    """The two absences that code finds for the whole document. Each one
    is a hint (check round 3)."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)

    def features(self, pages):
        read = outline.read_pages(fakes.write_pdf(self.root / "q.pdf", pages))
        return claims.features(outline.pdf_outline(read), len(read.texts))

    def test_no_routing_is_a_hint_when_every_page_has_text_and_ids(self):
        found = self.features([
            page("A1. Age?", "1. Under 15", "2. 15 or more"),
            page("A2. Sex?", "1. Male", "2. Female", "A3. Married?",
                 "A4. School?", "A5. Work?", "1. Yes", "2. No"),
        ])
        self.assertEqual({"state": "absent", "check": "hint",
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

    def test_the_geo_page_12_forms_give_routing(self):
        # Added (2026-10-07, check round 1). The line forms of GEO 2024
        # page 12 on an invented form. The test PDF font has no U+F0E8, so
        # the page texts go to the outline directly.
        glyph = "\uf0e8"
        texts = [
            page("E1. Did you look for another job?", f"1. Yes {glyph}E3",
                 f"2. No {glyph}H1", "E2. Why are you looking?",
                 f"1. Present job(s) is/are temporary{glyph}H1"),
            page("E3. How many hours do you want to work?",
                 f"1. More hours than usual {glyph} E7 (a)",
                 "E4. Are you available?", f"1. Yes {glyph}E6"),
            page("E5. Why are you not available?", "1. Studies",
                 "E6. What is your main occupation?", "E7. Thank you."),
        ]
        held = outline.pdf_outline(outline.Pages(texts=texts))
        self.assertEqual({"1": 3, "2": 2}, held["routing_lines"])
        found = claims.features(held, len(texts))
        self.assertEqual({"state": "present", "pages": [1, 2],
                          "source": "code"}, found["skip_rules"])

    def test_a_line_that_names_an_id_withholds_the_absence(self):
        # Added (2026-10-07, check round 1). Routing in words that the
        # routing rule does not know: code cannot prove its absence.
        for words in ("If No, proceed to A5", "Si la respuesta es 2, pase a A5"):
            found = self.features([
                page("A1. Age?", "1. Under 15", "2. 15 or more", words),
                page("A2. Sex?", "1. Male", "2. Female", "A3. Married?",
                     "A4. School?", "A5. Work?", "1. Yes", "2. No"),
            ])
            self.assertEqual({"state": "unknown", "source": "code"},
                             found["skip_rules"], words)

    def test_a_skip_column_withholds_the_absence(self):
        # Added (2026-10-07, check round 2). A skip column: the target id
        # stands on the line after its option, with or without a "Skip"
        # header. Code cannot prove that the document prints no routing.
        for lines in (["2. No", "A5"], ["Skip", "2. No", "A5"],
                      ["1. Employee", "A5"]):
            found = self.features([
                page("A1. Age?", "1. Yes", *lines, "A2. Sex?"),
                page("A3. Married?", "A4. School?", "A5. Work?", "1. Yes",
                     "2. No"),
            ])
            self.assertEqual({"state": "unknown", "source": "code"},
                             found["skip_rules"], lines)

    def test_no_id_shape_leaves_the_routing_unknown(self):
        found = self.features([page("How old are you?", "Write the age.")])
        self.assertEqual("unknown", found["skip_rules"]["state"])
        self.assertEqual({"state": "absent", "check": "hint",
                          "source": "code"}, found["code_lists"])


if __name__ == "__main__":
    unittest.main()
