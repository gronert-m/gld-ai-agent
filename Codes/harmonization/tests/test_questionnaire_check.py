"""The questionnaire check (B4a item 6) and the Office owner files (item 4).

Added (2026-10-01, B4a items 4 and 6). Owner, 2026-10-01: "Can we add a
questionnaire checker -- that if there is multiple questionnaires, we should
flag that in the beginning of harmonization and say, there are multiple
questionnaires, please confirm they will be used? PLease ensure no duplicate
questionnaire to avoid token waste", and "separate prompt". Approved spec,
item 4: "The questionnaire walk skips "~$..." files."

The surveys are the invented fixtures of the plan page (plan_fixtures.py)
and of the payload builder (test_payload_builder.py). Every file name, text
and number is invented. No model call, no network call and no process
start happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import functools
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from pypdf import PdfReader, PdfWriter  # noqa: E402

import benchmark_tools  # noqa: E402
import harmonize  # noqa: E402
import payload_builder as builder  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import questionnaire_set as qset  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import section_session  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import test_run_plan_page as page_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402


def blank_pdf(path: Path, pages: int = 2, title: str | None = None) -> Path:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    if title is not None:
        writer.add_metadata({"/Title": title})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def resaved(source: Path, target: Path) -> Path:
    """A copy of a PDF saved again with a new title: other bytes, the same
    text (the CHECKER K4 probe)."""
    writer = PdfWriter(clone_from=PdfReader(str(source)))
    writer.add_metadata({"/Title": "Re-saved"})
    with target.open("wb") as handle:
        writer.write(handle)
    return target


# Added (2026-10-01, B4a round 1). The default copy names: Windows Explorer
# ("X - Copy", "X - Copy (2)"), macOS Finder ("X copy", "X copy 2"), a
# browser download ("X (1)"), Google Drive ("Copy of X") and the name of the
# earlier tests ("X_copy"). All but the last sort before "X." in path order.
COPY_FORMS = ("{} - Copy", "{} copy", "{} (1)", "Copy of {}",
              "{} - Copy (2)", "{} copy 2", "{}_copy")


def copy_names(original: str) -> list[str]:
    """The default copy names of a file name, with its suffix."""
    stem, suffix = Path(original).stem, Path(original).suffix
    return [form.format(stem) + suffix for form in COPY_FORMS]


class FolderCase(unittest.TestCase):
    """One invented survey folder with an empty Doc/Questionnaires."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "XYZ_2024_LFS"
        self.folder = (self.survey / "XYZ_2024_LFS_V01_M" / "Doc"
                       / "Questionnaires")
        self.folder.mkdir(parents=True)
        qset._TEXTS.clear()

    def names(self, held: qset.QuestionnaireSet) -> list[str]:
        return [item.name for item in held.files]


class ReadSetTests(FolderCase):
    def test_a_byte_copy_is_attached_once(self) -> None:
        first = blank_pdf(self.folder / "A Form.pdf", 3, title="A")
        shutil.copyfile(first, self.folder / "B Form.pdf")
        held = qset.read_set(self.survey)
        self.assertEqual(["A Form.pdf"], self.names(held))
        self.assertEqual(1, held.count)
        self.assertEqual(3, held.pages)
        self.assertEqual([qset.Duplicate(
            "B Form.pdf", "XYZ_2024_LFS_V01_M/Doc/Questionnaires/B Form.pdf",
            "A Form.pdf", "XYZ_2024_LFS_V01_M/Doc/Questionnaires/A Form.pdf",
            qset.SAME_BYTES)], list(held.duplicates))

    def test_a_resaved_pdf_with_the_same_text_is_attached_once(self) -> None:
        first = session_tests._text_pdf(self.folder / "Labor Form.pdf",
                                        ["Q1 Did you work last week?",
                                         "Q2 How many hours?"])
        # The copy's name holds the name of the original, so the original
        # is the kept file.
        second = resaved(first, self.folder / "Labor Form_v2.pdf")
        self.assertNotEqual(first.read_bytes(), second.read_bytes())
        held = qset.read_set(self.survey)
        self.assertEqual(["Labor Form.pdf"], self.names(held))
        self.assertEqual(1, len(held.duplicates))
        copy = held.duplicates[0]
        self.assertEqual(("Labor Form_v2.pdf", "Labor Form.pdf", qset.SAME_TEXT),
                         (copy.name, copy.kept_name, copy.how))

    def test_other_files_stay_apart(self) -> None:
        # Two blank PDFs with other bytes and no text stay two files.
        blank_pdf(self.folder / "A.pdf", 2, title="A")
        blank_pdf(self.folder / "B.pdf", 2, title="B")
        # Two text PDFs with other texts and the same page count stay two.
        session_tests._text_pdf(self.folder / "C.pdf", ["Q1 Age"])
        session_tests._text_pdf(self.folder / "D.pdf", ["Q1 Sex"])
        # An empty text file is skipped, as the manifest skips it.
        (self.folder / "E.txt").write_bytes(b"")
        # A non-PDF byte copy is "same bytes".
        (self.folder / "F.txt").write_text("codebook", encoding="utf-8")
        (self.folder / "G.txt").write_text("codebook", encoding="utf-8")
        held = qset.read_set(self.survey)
        self.assertEqual(["A.pdf", "B.pdf", "C.pdf", "D.pdf", "F.txt"],
                         self.names(held))
        self.assertEqual([("G.txt", "F.txt", qset.SAME_BYTES)],
                         [(item.name, item.kept_name, item.how)
                          for item in held.duplicates])
        other = next(item for item in held.files if item.name == "F.txt")
        self.assertFalse(other.pdf)
        self.assertIsNone(other.pages)
        self.assertEqual(5, held.count)
        self.assertEqual(6, held.pages)

    def test_the_text_is_read_only_for_an_equal_page_count(self) -> None:
        session_tests._text_pdf(self.folder / "A.pdf", ["Q1 Age"])
        session_tests._text_pdf(self.folder / "B.pdf", ["Q1 Age", "Q2 Sex"])
        real = qset._pdf_text
        with mock.patch.object(qset, "_pdf_text", side_effect=real) as spy:
            held = qset.read_set(self.survey)
        self.assertEqual(2, held.count)
        spy.assert_not_called()
        # The other direction: an equal page count reads the text.
        session_tests._text_pdf(self.folder / "C.pdf", ["Q1 Sex", "Q2 Age"])
        with mock.patch.object(qset, "_pdf_text", side_effect=real) as spy:
            held = qset.read_set(self.survey)
        self.assertEqual(3, held.count)
        self.assertGreaterEqual(spy.call_count, 1)

    def test_an_owner_file_is_not_in_the_set(self) -> None:
        blank_pdf(self.folder / "A.pdf", 2)
        (self.folder / "~$A.docx").write_bytes(b"lock")
        held = qset.read_set(self.survey)
        self.assertEqual(["A.pdf"], self.names(held))
        self.assertEqual((), held.duplicates)
        self.assertEqual((self.folder,), held.folders)

    def test_a_default_copy_name_keeps_the_original(self) -> None:
        """Added (2026-10-01, B4a round 1). A copy with a default copy name
        is the copy, also when its name sorts before the original."""
        original = blank_pdf(self.folder / "LFS-Refusal-Sheet.pdf", 2, title="R")
        names = copy_names(original.name)
        # Six of the seven names sort before the original in path order.
        self.assertEqual(["LFS-Refusal-Sheet_copy.pdf"],
                         [name for name in names
                          if name.casefold() > original.name.casefold()])
        for name in names:
            with self.subTest(name=name):
                copy = shutil.copyfile(original, self.folder / name)
                try:
                    held = qset.read_set(self.survey)
                finally:
                    copy.unlink()
                self.assertEqual(["LFS-Refusal-Sheet.pdf"], self.names(held))
                self.assertEqual([qset.Duplicate(
                    name, "XYZ_2024_LFS_V01_M/Doc/Questionnaires/" + name,
                    "LFS-Refusal-Sheet.pdf",
                    "XYZ_2024_LFS_V01_M/Doc/Questionnaires/LFS-Refusal-Sheet.pdf",
                    qset.SAME_BYTES)], list(held.duplicates))
                self.assertEqual(2, held.pages)

    def test_a_resaved_copy_with_a_copy_name_keeps_the_original(self) -> None:
        first = session_tests._text_pdf(self.folder / "Labor Form.pdf",
                                        ["Q1 Did you work last week?"])
        resaved(first, self.folder / "Labor Form - Copy.pdf")
        held = qset.read_set(self.survey)
        self.assertEqual(["Labor Form.pdf"], self.names(held))
        self.assertEqual([("Labor Form - Copy.pdf", "Labor Form.pdf", qset.SAME_TEXT)],
                         [(item.name, item.kept_name, item.how)
                          for item in held.duplicates])

    def test_a_copy_of_a_copy_keeps_the_original(self) -> None:
        original = blank_pdf(self.folder / "Form.pdf", 2, title="F")
        shutil.copyfile(original, self.folder / "Form - Copy.pdf")
        shutil.copyfile(original, self.folder / "Form - Copy - Copy.pdf")
        held = qset.read_set(self.survey)
        self.assertEqual(["Form.pdf"], self.names(held))
        self.assertEqual([("Form - Copy - Copy.pdf", "Form.pdf", qset.SAME_BYTES),
                          ("Form - Copy.pdf", "Form.pdf", qset.SAME_BYTES)],
                         [(item.name, item.kept_name, item.how)
                          for item in held.duplicates])

    def test_a_copy_name_with_other_content_is_its_own_file(self) -> None:
        # The other direction: a name that holds another name is no copy
        # when the content differs, so both files are kept.
        blank_pdf(self.folder / "LFS-Refusal-Sheet.pdf", 2, title="R")
        blank_pdf(self.folder / "LFS-Refusal-Sheet - Copy.pdf", 2, title="Other")
        held = qset.read_set(self.survey)
        self.assertEqual(["LFS-Refusal-Sheet - Copy.pdf", "LFS-Refusal-Sheet.pdf"],
                         self.names(held))
        self.assertEqual((), held.duplicates)
        # When no name of a group holds another name, the path order keeps
        # the first file, as before.
        main = blank_pdf(self.folder / "LFS-Main-Questionnaire.pdf", 3, title="M")
        shutil.copyfile(main, self.folder / "Main-copy.pdf")
        held = qset.read_set(self.survey)
        self.assertEqual([("Main-copy.pdf", "LFS-Main-Questionnaire.pdf",
                           qset.SAME_BYTES)],
                         [(item.name, item.kept_name, item.how)
                          for item in held.duplicates])


class ManifestTests(unittest.TestCase):
    """The payload manifest lists the kept files only, and an Office owner
    file changes nothing."""

    def setUp(self) -> None:
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant()
        self.folder = self.case.master / "Doc" / "Questionnaires"
        qset._TEXTS.clear()

    def test_an_owner_file_leaves_the_payload_current(self) -> None:
        built = self.case.build()
        (self.folder / "~$Labor Form.docx").write_bytes(b"lock")
        self.assertEqual(built.revision,
                         builder.load_current_payload(self.case.survey).revision)
        # The other direction: a new document makes the payload stale.
        (self.folder / "Extra.docx").write_bytes(b"some text")
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "questionnaire set changed"):
            builder.load_current_payload(self.case.survey)

    def test_the_manifest_lists_each_copy_once(self) -> None:
        built = self.case.build()
        shared, _tasks = builder.load_verified_payload_records(built, ("lstatus",))
        refs = [item["ref"] for item in shared["questionnaires"]["documents"]]
        self.assertEqual(2, len(refs))
        # A byte copy added after the build leaves the payload current. Its
        # name holds the name of the original, so the kept file stays the
        # same.
        shutil.copyfile(self.folder / "Labor Form.pdf",
                        self.folder / "Labor Form_copy.pdf")
        self.assertEqual(built.revision,
                         builder.load_current_payload(self.case.survey).revision)
        manifest = builder.questionnaire_manifest(self.case.survey)
        self.assertEqual(refs, [item["ref"] for item in manifest["documents"]])
        # The other direction: a distinct PDF makes the payload stale.
        payload_fixtures._write_pdf(self.folder / "Extra.pdf", 3)
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "questionnaire set changed"):
            builder.load_current_payload(self.case.survey)

    def test_an_unreadable_pdf_stays_out_and_the_build_goes_on(self) -> None:
        """Added (2026-10-27, check audit). A PDF that pypdf cannot open, or
        a PDF with no page, stays out of the manifest, and the payload
        builds. The build stopped before. Owner, 2026-10-26: "Stop being so
        anal"."""
        (self.folder / "Broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")
        built = self.case.build()
        shared, _tasks = builder.load_verified_payload_records(built, ("lstatus",))
        names = [Path(item["ref"]).name
                 for item in shared["questionnaires"]["documents"]]
        self.assertNotIn("Broken.pdf", names)
        self.assertEqual(2, len(names))
        self.assertEqual(["Broken.pdf"],
                         builder.unreadable_questionnaires(self.case.survey))
        # The saved payload stays current while the file stays as it is.
        self.assertEqual(built.revision,
                         builder.load_current_payload(self.case.survey).revision)
        # The other direction: a readable PDF in its place joins the
        # manifest, so the payload is stale.
        payload_fixtures._write_pdf(self.folder / "Broken.pdf", 2)
        self.assertEqual([], builder.unreadable_questionnaires(self.case.survey))
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "questionnaire set changed"):
            builder.load_current_payload(self.case.survey)

    def test_a_file_that_changes_during_the_build_still_stops_it(self) -> None:
        """Added (2026-10-27, check audit). The guard next to the change: the
        manifest binds the exact bytes that the agents cite, so a file that
        changes while the build reads it still stops the build."""
        calls = {"count": 0}
        real = builder._fingerprint

        def changing(path):
            found = real(path)
            if Path(path).name == "Labor Form.pdf":
                calls["count"] += 1
                if calls["count"] == 2:
                    return (found[0] + 1, found[1])
            return found

        with mock.patch.object(builder, "_fingerprint", side_effect=changing):
            with self.assertRaisesRegex(builder.PayloadBuildError,
                                        "changed while the payload was built"):
                builder.questionnaire_manifest(self.case.survey)

    def test_a_default_copy_name_leaves_the_payload_current(self) -> None:
        """Added (2026-10-01, B4a round 1). A copy with a default copy name
        leaves the saved payload current, so the saved work stays free."""
        built = self.case.build()
        refs = [item["ref"] for item in builder.questionnaire_manifest(
            self.case.survey)["documents"]]
        for name in copy_names("Labor Form.pdf"):
            with self.subTest(name=name):
                copy = shutil.copyfile(self.folder / "Labor Form.pdf",
                                       self.folder / name)
                try:
                    revision = builder.load_current_payload(self.case.survey).revision
                    manifest = builder.questionnaire_manifest(self.case.survey)
                finally:
                    copy.unlink()
                self.assertEqual(built.revision, revision)
                self.assertEqual(refs, [item["ref"] for item in manifest["documents"]])
        # The other direction: a file with a copy name and other content is
        # a new file, so the payload is stale and the detail names it.
        payload_fixtures._write_pdf(self.folder / "Labor Form - Copy.pdf",
                                    title="Other")
        with self.assertRaises(builder.PayloadBuildError) as caught:
            builder.load_current_payload(self.case.survey)
        self.assertEqual("questionnaires", caught.exception.cause)
        self.assertEqual("new: Labor Form - Copy.pdf", caught.exception.detail)


class PageTests(unittest.TestCase):
    """The block of the plan page (fixture "prepped": 3 PDFs, 23 pages)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)
        self.survey = fx.build_survey(self.root, "prepped")
        self.folder = self.survey / fx.MASTER / "Doc" / "Questionnaires"
        qset._TEXTS.clear()

    def text(self, **options) -> str:
        code, text = page_tests.page_text(self.root, self.survey, self.schema,
                                          "plain", **options)
        self.assertEqual(0, code, text)
        return text

    def lines(self, **options) -> list[str]:
        return [line.removeprefix(fx.CLOCK + " ")
                for line in self.text(**options).splitlines()]

    def test_the_run_page_lists_the_files_and_the_flag(self) -> None:
        lines = self.lines()
        self.assertIn("-- " + plan_page.QUESTIONNAIRE_RULE + " ", "\n".join(lines))
        self.assertIn("LFS-Household-Roster.pdf    9 pages", lines)
        self.assertIn("LFS-Main-Questionnaire.pdf  8 pages", lines)
        self.assertIn("LFS-Refusal-Sheet.pdf       6 pages", lines)
        self.assertIn("3 files and 23 pages go to every find. After yes, a "
                      "separate question asks you to confirm them.", lines)
        # The block comes before the assembled dataset.
        text = "\n".join(lines)
        self.assertLess(text.index(plan_page.QUESTIONNAIRE_RULE),
                        text.index(plan_page.ASSEMBLED_RULE))

    def test_one_file_gives_no_flag_line(self) -> None:
        (self.folder / "LFS-Household-Roster.pdf").unlink()
        (self.folder / "LFS-Refusal-Sheet.pdf").unlink()
        text = self.text()
        self.assertIn("LFS-Main-Questionnaire.pdf  8 pages", text)
        self.assertNotIn("go to every find", text)

    def test_a_copy_gets_its_line(self) -> None:
        shutil.copyfile(self.folder / "LFS-Main-Questionnaire.pdf",
                        self.folder / "Main-copy.pdf")
        lines = self.lines()
        self.assertIn("attached once: Main-copy.pdf is a copy of "
                      "LFS-Main-Questionnaire.pdf (same bytes)", lines)
        self.assertNotIn("Main-copy.pdf  ", "\n".join(lines))
        self.assertIn("3 files and 23 pages go to every find. After yes, a "
                      "separate question asks you to confirm them.", lines)

    def test_a_default_copy_name_names_the_original(self) -> None:
        """Added (2026-10-01, B4a round 1). The page lists the original and
        names the Windows copy as the copy."""
        shutil.copyfile(self.folder / "LFS-Refusal-Sheet.pdf",
                        self.folder / "LFS-Refusal-Sheet - Copy.pdf")
        lines = self.lines()
        self.assertIn("LFS-Refusal-Sheet.pdf       6 pages", lines)
        self.assertIn("attached once: LFS-Refusal-Sheet - Copy.pdf is a copy of "
                      "LFS-Refusal-Sheet.pdf (same bytes)", lines)
        self.assertNotIn("LFS-Refusal-Sheet - Copy.pdf  ", "\n".join(lines))

    def test_the_plan_only_page_says_the_count_only(self) -> None:
        lines = self.lines(confirmation_only=True)
        self.assertIn("3 files and 23 pages go to every find.", lines)
        self.assertNotIn("separate question", "\n".join(lines))

    def test_no_file_gives_the_none_line(self) -> None:
        for path in list(self.folder.iterdir()):
            path.unlink()
        lines = self.lines()
        self.assertIn(plan_page.QUESTIONNAIRE_NONE, lines)
        self.assertNotIn("go to every find", "\n".join(lines))

    def test_the_agent_page_has_the_block(self) -> None:
        text = self.text(section="GEO", whole_run=False)
        self.assertIn(plan_page.QUESTIONNAIRE_RULE, text)
        self.assertIn("LFS-Refusal-Sheet.pdf       6 pages", text)

    def test_the_ls_page_has_the_block(self) -> None:
        # CHANGED (2026-10-05, option B): the labor-status page of before is
        # gone. It had no block, and this test was
        # test_the_lstatus_page_has_no_block. The LS page is the page of an
        # agent now, so it has the block: its questionnaire read attaches the
        # files. The request of the old page (no section, not the whole run)
        # shows the run page, which has the block too. The owner asked to
        # "move lstatus onto the normal LS fill with the coming routes".
        text = self.text(section="LS", whole_run=False)
        self.assertIn(plan_page.QUESTIONNAIRE_RULE, text)
        self.assertIn("LFS-Refusal-Sheet.pdf       6 pages", text)
        self.assertIn(plan_page.QUESTIONNAIRE_RULE, self.text(whole_run=False))

    def test_a_long_name_folds_and_another_file_is_read_on_request(self) -> None:
        long = "Q" * 95 + ".pdf"
        fx.write_pdf(self.folder / long, 2)
        (self.folder / "codebook.xlsx").write_bytes(b"invented sheet bytes")
        lines = self.lines()
        index = lines.index(long)
        self.assertEqual(" " * 10 + "2 pages", lines[index + 1])
        # The other rows keep their column: one long name folds alone.
        self.assertIn("LFS-Household-Roster.pdf" + " " * 36 + "9 pages", lines)
        self.assertIn("read when the agent asks", "\n".join(
            line for line in lines if line.startswith("codebook.xlsx")))
        self.assertTrue(all(len(line) <= plan_page.LINE_LIMIT for line in lines
                            if not line.startswith("Type yes")))


class StartCheckTests(unittest.TestCase):
    """run_start: the separate question after the page's yes."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.survey = fx.build_survey(self.root, "prepped")
        self.folder = self.survey / fx.MASTER / "Doc" / "Questionnaires"
        qset._TEXTS.clear()

    def check(self, *answers):
        held = list(answers)
        lines: list[str] = []
        asked: list[str] = []

        def ask(prompt):
            asked.append(prompt)
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        screen = plan_page.Screen(say=lines.append, ask=ask)
        result = run_start.check(self.survey, screen, None, codes=("GEO",))
        return result, lines, asked

    LEAD = ("3 questionnaire files go to every find (23 pages). Confirm that "
            "they all belong to GEO_2024_LFS.")
    # CHANGED (2026-10-27, check audit): the prompt names the answer "leave
    # out <file name>". It was "Type yes to use all 3 files; any other answer
    # stops the run. " Owner, 2026-10-26: "Stop being so anal".
    PROMPT = ("Type yes to use all 3 files, or leave out <file name> to set one "
              "aside; any other answer stops the run. ")
    # CHANGED (2026-10-02, benchmarks): the two benchmark questions come last
    # in the start check: the fetch question (this fixture has no
    # benchmarks.json) and the lookup question. Owner, 2026-10-02: "ok do
    # it"; the brief: the lookup question is "asked before the first paid
    # step with the other start questions". They never stop the run.
    # CHANGED (2026-10-03, compare): the lookup question is gone, so the one
    # benchmark question is the fetch question. Owner, 2026-10-03: "ok pls
    # remove the part where it asys "agents may look up WDI and ILOSTAT values
    # for GHA" we dont care no need for permission". The list held
    # LOOKUP_QUESTION too. The tests below still assert the exact prompts.
    BENCHMARK_PROMPTS = [benchmark_tools.FETCH_PROMPT]

    def assert_goes_on(self, result) -> None:
        """CHANGED (2026-10-01, B4a items 1 and 3): stage 2 fills the
        StartCheck with the agents to rebuild and the saved run, so the
        three tests below asserted ``StartCheck() == result`` before. They
        now assert a StartCheck with nothing to rebuild (this fixture has no
        saved payload) and a scan of GEO. The meaning stays: the run goes
        on. Owner (the investigation fix 3, approved with "yes approve"):
        "the run names the agent and the cause before any paid find"."""
        self.assertIsInstance(result, run_start.StartCheck)
        self.assertEqual(frozenset(), result.rebuild)
        self.assertEqual(("GEO",), tuple(agent.code for agent in result.scan.agents))

    def test_yes_goes_on(self) -> None:
        for answer in ("yes", "YES", "  Yes  "):
            with self.subTest(answer=answer):
                # CHANGED (2026-10-27, check audit): a yes is saved for the
                # same files, so each answer starts with no saved yes.
                run_start.confirmed_path(self.survey).unlink(missing_ok=True)
                result, lines, asked = self.check(answer)
                # CHANGED (2026-10-01, B4a item 3): see assert_goes_on.
                self.assert_goes_on(result)
                self.assertIn("flag  " + self.LEAD, lines)
                # CHANGED (2026-10-02, benchmarks): the benchmark questions
                # follow the one questionnaire question (BENCHMARK_PROMPTS).
                self.assertEqual([self.PROMPT, *self.BENCHMARK_PROMPTS], asked)
                self.assertNotIn("flag  " + run_start.STOPPED, lines)

    def test_another_answer_and_the_end_of_input_stop(self) -> None:
        # CHANGED (2026-10-15, reply style): "y" left this list, because it
        # is a yes now, by the one yes rule of ui.is_yes
        # (test_one_yes_gates.py). "nope" and "yes no" took its place.
        # Owner, 2026-10-15: "make sure that yes, y, yeah, yup, etc. is
        # recognized".
        for answers in (("no",), ("nope",), ("yes no",), (None,)):
            with self.subTest(answers=answers):
                result, lines, _asked = self.check(*answers)
                self.assertIsNone(result)
                index = lines.index("flag  " + run_start.STOPPED)
                self.assertEqual(run_start.LEAVE_OUT, lines[index + 1])
                self.assertEqual(plan_page.durable(str(self.folder)),
                                 lines[index + 2].strip())
                self.assertEqual(index + 3, len(lines))

    def test_an_empty_line_asks_again(self) -> None:
        result, _lines, asked = self.check("", "   ", "yes")
        # CHANGED (2026-10-01, B4a item 3): see assert_goes_on.
        self.assert_goes_on(result)
        # CHANGED (2026-10-02, benchmarks): the benchmark questions follow
        # the three questionnaire prompts (BENCHMARK_PROMPTS).
        self.assertEqual([self.PROMPT] * 3 + self.BENCHMARK_PROMPTS, asked)

    def test_one_file_asks_nothing(self) -> None:
        (self.folder / "LFS-Household-Roster.pdf").unlink()
        (self.folder / "LFS-Refusal-Sheet.pdf").unlink()

        # CHANGED (2026-10-02, benchmarks): the start check asks the two
        # benchmark questions (BENCHMARK_PROMPTS). The ask gives them the end
        # of input, and any other prompt still fails the test, so one file
        # asks no questionnaire question.
        asked: list[str] = []

        def never(prompt):
            if prompt not in self.BENCHMARK_PROMPTS:
                raise AssertionError("the start check asked a question")
            asked.append(prompt)
            return None

        screen = plan_page.Screen(say=lambda _line: None, ask=never)
        # CHANGED (2026-10-01, B4a item 3): see assert_goes_on.
        self.assert_goes_on(
            run_start.check(self.survey, screen, None, codes=("GEO",)))
        self.assertEqual(self.BENCHMARK_PROMPTS, asked)

    # -- the saved yes and the leave-out answer (Added 2026-10-27, check
    # audit). Owner, 2026-10-26: "Stop being so anal".

    def test_a_yes_is_kept_for_the_same_files(self) -> None:
        result, _lines, asked = self.check("yes")
        self.assert_goes_on(result)
        self.assertTrue(run_start.confirmed_path(self.survey).is_file())
        # The next run with the same files asks nothing and says why.
        result, lines, asked = self.check()
        self.assert_goes_on(result)
        self.assertNotIn(self.PROMPT, asked)
        self.assertFalse(any(line.startswith("flag  " + self.LEAD) for line in lines))
        day = run_start.confirmed_day(
            self.survey, qset.read_set(self.survey))
        self.assertIn(run_start.QUESTIONNAIRES_KEPT.format(count=3, day=day),
                      [line.strip() for line in lines])
        record = json.loads(run_start.confirmed_path(self.survey).read_text())
        self.assertEqual({"schema_version", "survey", "confirmed_at_utc", "files"},
                         set(record))
        self.assertEqual({"ref", "sha256"}, set(record["files"][0]))

    def test_a_changed_set_asks_again(self) -> None:
        self.check("yes")
        # A new file changes the set, so the question comes again.
        (self.folder / "Other.docx").write_bytes(b"other questions")
        result, lines, asked = self.check(None)
        self.assertIsNone(result)
        self.assertTrue(asked[0].startswith("Type yes to use all 4 files"))
        self.assertIn("flag  " + run_start.STOPPED, lines)

    def test_leave_out_moves_one_file_and_asks_again(self) -> None:
        result, lines, asked = self.check("leave out lfs-refusal-sheet.pdf", "yes")
        self.assert_goes_on(result)
        archive = self.folder / run_start.ARCHIVE_FOLDER
        self.assertTrue((archive / "LFS-Refusal-Sheet.pdf").is_file())
        self.assertFalse((self.folder / "LFS-Refusal-Sheet.pdf").exists())
        # The done line folds under its first letter, and the path stays whole.
        start = lines.index("ok    LFS-Refusal-Sheet.pdf moved to")
        self.assertEqual(run_start.LEFT_OUT.format(
            name="LFS-Refusal-Sheet.pdf", folder=plan_page.durable(str(archive))),
            " ".join(line.strip() for line in lines[start:start + 3])[6:].strip()
            .replace("ok    ", "", 1))
        self.assertTrue(all(line.startswith("      ") for line in lines[start + 1:start + 3]))
        self.assertEqual(3, len(qset.read_set(self.survey).files) + 1)
        self.assertTrue(asked[1].startswith("Type yes to use all 2 files"))
        self.assertNotIn("flag  " + run_start.STOPPED, lines)

    def test_leave_out_down_to_one_file_goes_on(self) -> None:
        result, _lines, asked = self.check("leave out LFS-Refusal-Sheet.pdf",
                                           "Leave  Out LFS-Household-Roster.pdf")
        self.assert_goes_on(result)
        self.assertEqual(1, qset.read_set(self.survey).count)
        self.assertEqual(2, sum(prompt.startswith("Type yes to use all")
                                for prompt in asked))

    def test_leave_out_an_unknown_name_changes_nothing(self) -> None:
        result, lines, asked = self.check("leave out Nothing.pdf", None)
        self.assertIsNone(result)
        self.assertIn("flag  " + run_start.LEAVE_OUT_UNKNOWN.format(name="Nothing.pdf"),
                      lines)
        self.assertEqual(3, qset.read_set(self.survey).count)
        self.assertFalse((self.folder / run_start.ARCHIVE_FOLDER).exists())
        self.assertEqual(2, len(asked[:2]))

    def test_leave_out_never_overwrites_an_archived_file(self) -> None:
        archive = self.folder / run_start.ARCHIVE_FOLDER
        archive.mkdir()
        (archive / "LFS-Refusal-Sheet.pdf").write_bytes(b"older copy")
        self.check("leave out LFS-Refusal-Sheet.pdf", None)
        self.assertEqual(b"older copy", (archive / "LFS-Refusal-Sheet.pdf").read_bytes())
        self.assertTrue((archive / "LFS-Refusal-Sheet-2.pdf").is_file())

    def test_the_copies_are_named_before_the_prompt(self) -> None:
        shutil.copyfile(self.folder / "LFS-Main-Questionnaire.pdf",
                        self.folder / "Main-copy.pdf")
        _result, lines, _asked = self.check("yes")
        copy = ("attached once: Main-copy.pdf is a copy of "
                "LFS-Main-Questionnaire.pdf (same bytes)")
        self.assertIn(copy, [line.strip() for line in lines])
        self.assertLess([line.strip() for line in lines].index(copy),
                        lines.index(self.PROMPT + "yes"))


class FrontDoorTests(unittest.TestCase):
    """harmonize.run with the GEO section: a no to the questionnaire
    question starts no paid step."""

    def setUp(self) -> None:
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"}})
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")
        qset._TEXTS.clear()

    def run_front_door(self, *answers):
        held = list(answers)
        lines: list[str] = []

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=rf.refuse):
            code = harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append,
                after_confirmation=functools.partial(
                    harmonize.continue_with_section, section="GEO"),
                section="GEO")
        return code, lines

    def test_no_stops_before_any_paid_step(self) -> None:
        for answer in ("no", None):
            with self.subTest(answer=answer):
                code, lines = self.run_front_door("yes", answer)
                text = "\n".join(lines)
                self.assertEqual(0, code, text)
                self.assertFalse((self.work / "payloads").exists())
                page = next(index for index, line in enumerate(lines)
                            if line.startswith("Type yes to build the GEO payload"))
                lead = lines.index(
                    "flag  2 questionnaire files go to every find (4 pages). "
                    "Confirm that they all belong to TST_2024_LFS.")
                prompt = next(index for index, line in enumerate(lines)
                              if line.startswith("Type yes to use all 2 files"))
                stopped = lines.index("flag  " + run_start.STOPPED)
                self.assertLess(page, lead)
                self.assertLess(lead, prompt)
                self.assertLess(prompt, stopped)
                self.assertIn(run_start.LEAVE_OUT, lines)


if __name__ == "__main__":
    unittest.main()
