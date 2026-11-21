"""The DOC MAP block of readiness for a survey with no questionnaire file.

Added (2026-10-17, codebook map). Owner, 2026-10-17: "Can you also add a doc
map? So if there's no questionnaire, you can use create a doc map out of the
codebook." The clean survey of the screen tests loses its questionnaire and
gets an invented codebook in Doc/Technical. No test calls a model: the map
adapter is the scripted adapter of Codes/docmap/tests/docmap_fakes.py. Both
directions are tested:

* a PDF codebook gets the billable box with the estimate; Enter makes no
  call and keeps the free outline; a typed yes maps it by variable;
* a Word codebook gets its blocks for free, with no box and no call;
* an Excel codebook gets no map, no line and no call (CHANGED 2026-11-16,
  owner rule: the doc map runs only for PDF and Word files);
* the clean survey with its questionnaire keeps the block of before.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
DOCMAP_TESTS = HERE.parents[1] / "docmap" / "tests"
sys.path.insert(0, str(DOCMAP_TESTS))

import docmap_fakes as fakes  # noqa: E402
import readiness_blocks as rb  # noqa: E402
import run_readiness  # noqa: E402
import screen_fixtures as sf  # noqa: E402

MASTER = "CLN_2024_LFS_V01_M"
# Names that follow the naming convention, so doc-review sends nothing and
# leaves the files with no doc-check type.
BOOK = "CLN_2024_LFS_Codebook-Main.pdf"
TABLE = "CLN_2024_LFS_Codebook-Codes.xlsx"
WORD = "CLN_2024_LFS_Codebook-Codes.docx"
CODEBOOK = [fakes.page("Q101 Sex of the person", "1 Male", "2 Female"),
            fakes.page("Q201 Worked for pay last week", "1 Yes", "2 No")]


def codebook_answer() -> dict:
    return {"documents": [{"file": BOOK, "summary": "The codebook.",
                           "blocks": [
                               {"block_id": "Q101", "kind": "question", "agent": "DEM",
                                "page": 1, "first_line": 1, "end_page": 1, "last_line": 3},
                               {"block_id": "Q201", "kind": "question", "agent": "LS",
                                "page": 2, "first_line": 1, "end_page": 2, "last_line": 3}],
                           "sections": {"DEM": {"blocks": ["Q101"]},
                                        "LS": {"blocks": ["Q201"]}}}]}


def with_codebook(kind):
    original = sf.clean_survey

    def survey(root):
        found = original(root)
        doc = found / MASTER / "Doc"
        for path in (doc / "Questionnaires").iterdir():
            path.unlink()
        if kind == "pdf":
            fakes.write_pdf(doc / "Technical" / BOOK, CODEBOOK)
        elif kind == "docx":
            import docx  # noqa: PLC0415

            document = docx.Document()
            # A heading line, then one line for each invented variable.
            for line in ("The codebook of the invented survey", "sex  Sex",
                         "age  Age", "emp  Worked last week"):
                document.add_paragraph(line)
            document.save(doc / "Technical" / WORD)
        else:
            import openpyxl  # noqa: PLC0415

            book = openpyxl.Workbook()
            sheet = book.active
            for row in (["Variable", "Label"], ["sex", "Sex"], ["age", "Age"],
                        ["emp", "Worked last week"]):
                sheet.append(row)
            book.save(doc / "Technical" / TABLE)
        return found

    return survey


class TestTheCodebookMap(unittest.TestCase):
    def run_survey(self, answers, *, kind="pdf", adapter=None):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        built = []

        def make(limit):
            built.append(limit)
            return adapter

        with mock.patch.object(sf, "clean_survey", side_effect=with_codebook(kind)):
            survey = sf.clean_survey(root)
        with sf.readiness_run(answers, responses={}, root=root,
                              map_step=True) as (out, script), \
                mock.patch.object(rb, "map_adapter", side_effect=make):
            sys.argv = ["run_readiness.py", str(survey), "--no-chat",
                        "--sign-in", "desktop"]
            try:
                run_readiness.main()
            except SystemExit as exc:
                self.assertIn(exc.code, (0, None), out.getvalue())
        return sf.visible(out.getvalue()), script, survey, built

    def stored(self, survey):
        import docmap_mapper  # noqa: PLC0415
        import docmap_store  # noqa: PLC0415

        plan = docmap_mapper.prepare(survey, copy_from_siblings=False)
        return {item.file: docmap_store.load(plan.folder, item.sha256)
                for item in plan.documents}

    def test_enter_makes_no_call_and_keeps_the_outline(self):
        screen, script, survey, built = self.run_survey(["y", ""])
        self.assertIn("DOC MAP", screen)
        self.assertIn(f"{BOOK}   2 pages   codebook   read by variable", screen)
        self.assertIn(f"map {BOOK}", screen)
        # The box folds its lines, so the words are compared with one space.
        words = " ".join(screen.split())
        self.assertIn("The model reads 2 pages once and marks each variable.", words)
        self.assertIn("output tokens (estimated).", words)
        self.assertIn("You skipped it. No model call was made. The free "
                      "outline is kept.", screen)
        # CHANGED (2026-11-16, the numbered list of the doc map): the prompt
        # was "Type yes to run it (Enter skips):". The owner asked on
        # 2026-11-16 for one numbered row for each PDF in place of the one yes.
        self.assertEqual("Type all, numbers like 1-3,7, or press Enter to skip:",
                         script.prompts[-1])
        self.assertEqual([], built)
        held = self.stored(survey)[BOOK]
        self.assertEqual("outline_only", held["status"])

    def test_a_yes_maps_the_codebook_by_variable(self):
        adapter = fakes.scripted_adapter([codebook_answer()])
        # CHANGED (2026-11-16, the numbered list of the doc map): the answer
        # was "yes". Now the number 1 chooses the one row. The asserts do not
        # change.
        screen, _, survey, built = self.run_survey(["y", "1"], adapter=adapter)
        self.assertEqual(1, len(built))
        self.assertEqual(1, len(adapter.scripted.requests))
        self.assertIn("1 of 1 documents mapped", screen)
        self.assertIn(f"{BOOK}   2 variables mapped", screen)
        held = self.stored(survey)[BOOK]
        self.assertEqual(("mapped", "codebook"), (held["status"], held["reading"]["reason"]))
        self.assertIn("READY for harmonization-prep", screen)

    def test_a_word_codebook_gets_free_blocks_with_no_box(self):
        # CHANGED (2026-11-16, PDF and Word only): this test used an Excel
        # codebook. Only a Word file gets the free blocks now.
        screen, script, survey, built = self.run_survey(["y"], kind="docx")
        self.assertIn(f"{WORD}   3 variables   read by variable, free", screen)
        self.assertIn("1 codebook read by variable for free; no paid map is needed.",
                      screen)
        self.assertNotIn("billable step: map", screen)
        self.assertEqual([], built)
        self.assertEqual("mapped", self.stored(survey)[WORD]["status"])

    def test_an_excel_codebook_gets_no_map(self):
        # CHANGED (2026-11-16, PDF and Word only): an Excel codebook gave
        # free blocks before the owner rule. Now it gets no line, no box, no
        # call and no saved map.
        screen, script, survey, built = self.run_survey(["y"], kind="xlsx")
        self.assertNotIn(TABLE, screen)
        self.assertNotIn("read by variable", screen)
        self.assertNotIn("billable step: map", screen)
        self.assertEqual([], built)
        self.assertEqual({}, self.stored(survey))

    def test_a_survey_with_its_questionnaire_shows_no_codebook(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = sf.clean_survey(root)
        fakes.write_pdf(survey / MASTER / "Doc" / "Technical" / BOOK, CODEBOOK)
        with sf.readiness_run(["y", ""], responses={}, root=root,
                              map_step=True) as (out, _script), \
                mock.patch.dict("os.environ", {"GLD_ATTACH_MAX_PAGES": "0"}), \
                mock.patch.object(rb, "map_adapter", side_effect=AssertionError):
            sys.argv = ["run_readiness.py", str(survey), "--no-chat",
                        "--sign-in", "desktop"]
            try:
                run_readiness.main()
            except SystemExit:
                pass
        screen = sf.visible(out.getvalue())
        self.assertIn("map CLN_2024_LFS_Q-Household.pdf", screen)
        self.assertNotIn(BOOK, screen)
        self.assertNotIn("read by variable", screen)


if __name__ == "__main__":
    unittest.main()
