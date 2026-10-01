"""Tests of survey_tools.document_rows, the rows of a questionnaire file.

Added (2026-10-01, B4a items 9 to 11). Owner's item (SPEC.md item 9):
"read_questionnaire_file takes an optional search text and returns only the
matching rows, with a few rows around them." The file tool of the
harmonization sessions needs the rows of a file, so document_rows gives
them. read_document does not change, so the readiness chat keeps its text.

Every workbook, sheet, variable name, label and line in here is invented.
No model call and no network call happen. A legacy .xls fixture cannot be
written on this Mac (no xlwt; the docreview suite skips for the same
reason). The .xls reader uses the same cell locations as the .xlsx reader.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import survey_tools  # noqa: E402
from survey_tools import SurveyTools, document_rows  # noqa: E402


class DocumentRowsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name) / "Doc"
        self.folder.mkdir()

    def workbook(self, name="layout.xlsx", rows=None):
        import openpyxl  # noqa: PLC0415

        book = openpyxl.Workbook()
        book.active.title = "Record1"
        book.active.append(["Variable", "Label"])
        book.active.append(["wklw", "Worked last week"])
        book.active.append(["age", "Age in years"])
        for index in range(rows or 0):
            book.active.append([f"invented{index:04d}",
                                f"Invented label number {index}"])
        layout = book.create_sheet("Data Layout")
        layout.append(["srch", None, "Looked for work"])
        other = book.create_sheet("Rec'3")
        other.append(["q1"])
        path = self.folder / name
        book.save(path)
        return path

    def test_a_sheet_row_is_one_row_with_its_cells(self):
        found = document_rows(self.workbook())
        self.assertIsNone(found.problem)
        self.assertFalse(found.truncated)
        lines = [row.line() for row in found.rows]
        self.assertEqual([
            "[Record1 row 1] A: Variable | B: Label",
            "[Record1 row 2] A: wklw | B: Worked last week",
            "[Record1 row 3] A: age | B: Age in years",
            "[Data Layout row 1] A: srch | C: Looked for work",
            "[Rec'3 row 1] A: q1",
        ], lines)
        # The quoted sheet names come back without their quotes.
        self.assertEqual(["Record1", "Record1", "Record1", "Data Layout",
                          "Rec'3"], [row.sheet for row in found.rows])
        self.assertEqual("Record1 row 2", found.rows[1].place)
        self.assertEqual("A: wklw | B: Worked last week", found.rows[1].text)

    def test_a_csv_row_is_one_row(self):
        path = self.folder / "codes.csv"
        path.write_text("name,label\nwklw,Worked last week\n\nage,Age in years\n",
                        encoding="utf-8")
        found = document_rows(path)
        self.assertEqual(["[row 1] name | label",
                          "[row 2] wklw | Worked last week",
                          "[row 4] age | Age in years"],
                         [row.line() for row in found.rows])
        self.assertTrue(all(row.sheet is None for row in found.rows))

    def test_a_text_file_gives_one_row_per_nonblank_line(self):
        path = self.folder / "notes.txt"
        lines = [f"invented line {number}" if number % 3 else ""
                 for number in range(1, 60)]
        path.write_text("\n".join(lines), encoding="utf-8")
        found = document_rows(path)
        places = {row.place: row.text for row in found.rows}
        self.assertEqual("invented line 7", places["line 7"])
        self.assertEqual("invented line 50", places["line 50"])
        self.assertNotIn("line 6", places)
        self.assertEqual(len([line for line in lines if line]), len(found.rows))

    def test_a_docx_table_shows_and_the_chat_text_does_not_change(self):
        import docx  # noqa: PLC0415

        document = docx.Document()
        document.add_paragraph("An invented codebook paragraph.")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "wklw"
        table.cell(0, 1).text = "Worked last week"
        path = self.folder / "codebook.docx"
        document.save(path)
        found = document_rows(path)
        texts = [row.text for row in found.rows]
        self.assertIn("An invented codebook paragraph.", texts)
        self.assertIn("wklw", texts)
        self.assertIn("Worked last week", texts)
        # The other direction: read_document of the same file still shows
        # the paragraph and not the table, as before.
        chat = SurveyTools(self.folder.parent).read_document("Doc/codebook.docx")
        self.assertIn("An invented codebook paragraph.", chat)
        self.assertNotIn("Worked last week", chat)

    def test_a_file_that_does_not_read_gives_no_rows_and_the_reason(self):
        path = self.folder / "broken.xlsx"
        path.write_bytes(bytes(range(256)) * 4)
        found = document_rows(path)
        self.assertEqual((), found.rows)
        self.assertIn("'broken.xlsx' cannot be read", found.problem)
        # The other direction: a good file has no problem.
        self.assertIsNone(document_rows(self.workbook()).problem)

    def test_read_document_keeps_its_located_lines_and_its_cap(self):
        self.workbook()
        chat = SurveyTools(self.folder.parent).read_document("Doc/layout.xlsx")
        self.assertIn("[Record1!A2] wklw", chat)
        self.assertIn("['Data Layout'!C1] Looked for work", chat)
        # A large workbook: read_document stays within its cap, and
        # document_rows gives every row with no cap.
        self.workbook("large.xlsx", rows=600)
        chat = SurveyTools(self.folder.parent).read_document("Doc/large.xlsx")
        self.assertLessEqual(len(chat), survey_tools.MAX_TEXT_CHARS)
        self.assertIn("the render cut", chat)
        found = document_rows(self.folder / "large.xlsx")
        whole = "\n".join(row.line() for row in found.rows)
        self.assertGreater(len(whole), survey_tools.MAX_TEXT_CHARS)
        self.assertIn("A: invented0599", whole)


if __name__ == "__main__":
    unittest.main()
