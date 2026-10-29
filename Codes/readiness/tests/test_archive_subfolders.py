"""Tests for the archive rule of 2026-10-06 on the readiness side.

The owner, 2026-10-04: "i saw in the doc check that a file in Doc/Technical
has a duplicate, but it proposed creating an archive in Data/Archive rather
tahn Doc/Technical/Archive... that should be allowed. It said it cannot
create an archive in Doc/Technical. It should be permitted to do that for
Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It should not
create the Archive in Data or Doc top folders". For the originals of
converted documents, whose folder is not known at conversion time, the
owner chose "Doc/Technical/Archive". 2026-10-06: "And also the archive rule
for readiness, lets do that".

The rule: an Archive folder sits directly inside the folder of the files it
holds: Data/Original/Archive, Data/Stata/Archive, Doc/Technical/Archive and
Doc/Questionnaires/Archive, in any capitals. No tool creates a new
Data/Archive or Doc/Archive. An old one stays: the checks skip it, and
nothing moves out of it.

Each part is tested in both directions on invented survey folders:

1. create_folder makes the four archives and refuses a new Data/Archive and
   Doc/Archive with a sentence that names the four places.
2. convert_document keeps the original in the Archive of its Doc
   subfolder: Doc/Technical/Archive for a document at the top of Doc,
   Doc/Questionnaires/Archive for one in Doc/Questionnaires. A file
   directly in Data is refused, because its archive would be a new
   Data/Archive.
3. apply_proposed_action moves a file into the archive the step names, and
   refuses a step that names another folder.
4. The readers skip the new archives: is_archived, the questionnaire walk,
   the count of the documents the doc check sends, the copy flags and the
   data check. An old Data/Archive or Doc/Archive is still skipped, and
   nothing moves.
5. The words the person and the model read name the rule.

No model call and no network call. The converter is a stub.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import flag_helpers  # noqa: E402
import progress  # noqa: E402
import readiness_blocks  # noqa: E402
import readiness_chat as rc  # noqa: E402
import readiness_rule  # noqa: E402
import survey_paths  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

MASTER = "GEO_2024_LFS_V01_M"
HARMONIZED = "GEO_2024_LFS_V01_M_V01_A_GLD"
FOUR = ("Data/Original/Archive", "Data/Stata/Archive",
        "Doc/Technical/Archive", "Doc/Questionnaires/Archive")
RULE = ("An Archive folder sits directly inside the folder of the files it "
        "holds: Data/Original/Archive, Data/Stata/Archive, "
        "Doc/Technical/Archive or Doc/Questionnaires/Archive.")
DATACHECK = HERE.parents[1] / "datacheck"
FIXTURES = DATACHECK / "tests" / "fixtures" / "datacheck"

try:
    import pandas  # noqa: E402, F401
    import pyreadstat  # noqa: E402, F401

    CAN_READ_DATA = True
except Exception:  # pragma: no cover - depends on the machine
    CAN_READ_DATA = False


def tree(root: Path) -> dict[str, bytes | None]:
    """Every file and folder below ``root``, with the bytes of each file."""
    found: dict[str, bytes | None] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        for name in dirnames:
            found[(here / name).relative_to(root).as_posix()] = None
        for name in filenames:
            path = here / name
            found[path.relative_to(root).as_posix()] = path.read_bytes()
    return found


def archive_like(folder: Path) -> list[str]:
    """The on-disk names of the children of ``folder`` that read as archive."""
    if not folder.is_dir():
        return []
    return sorted(name for name in os.listdir(folder)
                  if name.casefold() == "archive")


@contextlib.contextmanager
def stubbed_converter():
    """doc_check with a converter that always succeeds and writes the target."""
    dc = survey_tools._load_doc_check()
    assert dc is not None, "the docreview half of the repo is missing"

    def convert(source, target, converter):  # noqa: ARG001
        target.write_text("an invented converted copy")
        return ""

    with mock.patch.object(dc, "converter_for", return_value=("stubconv", None)), \
         mock.patch.object(dc, "convert_one", new=convert):
        yield dc


class SurveyCase(unittest.TestCase):
    """An invented survey folder with a master and a harmonized folder."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.container = base / "GEO_2024_LFS"
        self.master = self.container / MASTER
        self.harmonized = self.container / HARMONIZED
        for folder in ("Data/Original", "Data/Stata", "Doc/Technical",
                       "Doc/Questionnaires"):
            (self.master / folder).mkdir(parents=True)
        (self.harmonized / "Doc" / "Technical").mkdir(parents=True)
        (self.harmonized / "Doc" / "Questionnaires").mkdir()
        self.doc = self.master / "Doc"
        self.data = self.master / "Data"
        self.meta = base / "meta"
        self.meta.mkdir()
        self.docs = base / "docreview"
        self.docs.mkdir()
        self.tools = SurveyTools(self.container, metadata_dir=self.meta,
                                 docs_dir=self.docs)
        self.asked: list[str] = []
        self.panels: list[str] = []
        panel = mock.patch.object(survey_tools.ui, "confirm_panel",
                                  side_effect=lambda action, lines:
                                  self.panels.append(" ".join(lines)))
        panel.start()
        self.addCleanup(panel.stop)

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"

    def no(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "no"

    def assert_flagged(self, out: str, refusal: str, before: dict) -> None:
        """A call answered no: the decline, the flag of ``refusal`` in the
        panel, and no change. Added 2026-10-27 (check audit): the tools
        refused these places before any question. The owner's rule of
        2026-10-01: flag a file operation, and do not restrict it."""
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertIn(flag_helpers.flag_of(refusal), self.panels[-1])
        self.assertIn(flag_helpers.SURE, self.panels[-1])
        self.assertEqual(before, tree(self.container))
        self.assertEqual([], self.changes())
        self.asked.clear()
        self.panels.clear()

    def changes(self) -> list[dict]:
        path = self.meta / survey_tools.CHANGES_FILENAME
        if not path.exists():
            return []
        return json.loads(path.read_text())["changes"]


class TestCreateFolderMakesTheFourArchives(SurveyCase):

    def test_each_of_the_four_is_created_in_the_master_folder(self) -> None:
        for inner in FOUR:
            with self.subTest(inner=inner):
                out = self.tools.create_folder(f"{MASTER}/{inner}",
                                               confirm=self.yes)
                self.assertEqual(f"created: {MASTER}/{inner}. Recorded in "
                                 f"{survey_tools.CHANGES_FILENAME}. Nothing "
                                 "was moved into it.", out)
                self.assertEqual(["Archive"],
                                 archive_like((self.master / inner).parent))
        self.assertEqual(4, len(self.asked))
        self.assertEqual([f"{MASTER}/{inner}" for inner in FOUR],
                         [c["to"].replace("\\", "/") for c in self.changes()])
        self.assertEqual([], archive_like(self.data))
        self.assertEqual([], archive_like(self.doc))

    def test_the_doc_archives_are_created_in_the_harmonized_folder(self) -> None:
        for inner in ("Doc/Technical/Archive", "Doc/Questionnaires/Archive"):
            with self.subTest(inner=inner):
                out = self.tools.create_folder(f"{HARMONIZED}/{inner}",
                                               confirm=self.yes)
                self.assertTrue(out.startswith("created:"), out)
                self.assertTrue((self.harmonized / inner).is_dir())

    def test_a_new_top_archive_is_refused_with_the_four_places(self) -> None:
        for path in (f"{MASTER}/Data/Archive", f"{MASTER}/Doc/Archive",
                     f"{HARMONIZED}/Doc/Archive", f"{MASTER}/doc/archive"):
            with self.subTest(path=path):
                # CHANGED (2026-10-27, check audit): a flag in the panel,
                # and a no changes nothing (assert_flagged).
                before = tree(self.container)
                out = self.tools.create_folder(path, confirm=self.no)
                top = path.split("/")[1]
                for place in FOUR:
                    self.assertIn(place, self.panels[-1])
                self.assert_flagged(
                    out,
                    f"refusing: the folder {path} is a new archive at the top "
                    f"of {top}. {RULE} No tool creates a new Data/Archive or "
                    "Doc/Archive. Nothing changed.", before)

    def test_a_folder_below_a_new_top_archive_is_refused(self) -> None:
        # CHANGED (2026-10-27, check audit): a flag in the panel, and a no
        # changes nothing.
        before = tree(self.container)
        out = self.tools.create_folder(f"{MASTER}/Data/Archive/2022",
                                       confirm=self.no)
        self.assert_flagged(
            out,
            f"refusing: the folder {MASTER}/Data/Archive/2022 would land in "
            f"the new folder {MASTER}/Data/Archive. {RULE} No tool creates a "
            "new Data/Archive or Doc/Archive. Nothing changed.", before)

    def test_an_old_top_archive_is_reported_and_kept(self) -> None:
        (self.data / "Archive").mkdir()
        (self.data / "Archive" / "LFS_2022.dta").write_bytes(b"retired")
        (self.doc / "archive").mkdir()
        before = tree(self.container)
        for path, shown in ((f"{MASTER}/Data/Archive", f"{MASTER}/Data/Archive"),
                            (f"{MASTER}/Doc/Archive", f"{MASTER}/Doc/archive")):
            with self.subTest(path=path):
                out = self.tools.create_folder(path, confirm=self.yes)
                self.assertEqual(f"'{shown}' already exists; nothing to do. "
                                 f"{RULE}", out)
        self.assertEqual([], self.asked)
        self.assertEqual(before, tree(self.container))

    def test_the_data_archives_stay_out_of_the_harmonized_folder(self) -> None:
        for inner in ("Data/Original/Archive", "Data/Stata/Archive"):
            with self.subTest(inner=inner):
                # CHANGED (2026-10-27, check audit): a flag in the panel,
                # and a no changes nothing.
                before = tree(self.container)
                out = self.tools.create_folder(f"{HARMONIZED}/{inner}",
                                               confirm=self.no)
                self.assert_flagged(
                    out,
                    f"refusing: {inner} belongs in the master folder only, "
                    "because the harmonized folder's Data holds outputs, not "
                    f"deliveries. The convention place is {MASTER}/{inner}.",
                    before)
        self.assertFalse((self.harmonized / "Data").exists())


class TestConvertDocumentKeepsTheOriginalInItsFolder(SurveyCase):

    def convert(self, rel: str) -> str:
        source = self.master / rel
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(r"{\rtf1\ansi An invented report.}")
        with stubbed_converter():
            return self.tools.convert_document(f"{MASTER}/{rel}",
                                               confirm=self.yes)

    def test_a_top_of_doc_original_goes_to_technical_archive(self) -> None:
        out = self.convert("Doc/report.rtf")
        self.assertEqual(
            f"converted: {MASTER}/Doc/report.rtf became report.docx. The "
            f"original moved to {MASTER}/Doc/Technical/Archive/report.rtf. "
            f"Both recorded in {survey_tools.CHANGES_FILENAME}.", out)
        self.assertIn(f"MOVED into {MASTER}/Doc/Technical/Archive",
                      self.panels[0])
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "report.rtf").is_file())
        self.assertTrue((self.doc / "report.docx").is_file())
        self.assertEqual([], archive_like(self.doc))

    def test_a_questionnaires_original_goes_to_questionnaires_archive(self) -> None:
        out = self.convert("Doc/Questionnaires/q.rtf")
        self.assertIn(f"{MASTER}/Doc/Questionnaires/Archive/q.rtf", out)
        self.assertTrue((self.doc / "Questionnaires" / "Archive"
                         / "q.rtf").is_file())
        self.assertTrue((self.doc / "Questionnaires" / "q.docx").is_file())
        self.assertEqual([], archive_like(self.doc))
        self.assertEqual([], archive_like(self.doc / "Technical"))

    def test_a_technical_original_at_any_depth_goes_to_technical_archive(self) -> None:
        out = self.convert("Doc/Technical/annex/notes.rtf")
        self.assertIn(f"{MASTER}/Doc/Technical/Archive/notes.rtf", out)
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "notes.rtf").is_file())
        self.assertEqual([], archive_like(self.doc / "Technical" / "annex"))

    def test_a_subfolder_named_doc_is_not_the_doc_folder(self) -> None:
        """A folder named doc below a Doc subfolder, in any capitals.

        The nearest folder named doc put Doc/Technical/doc/manual.doc into
        the new folder Doc/Technical/doc/Technical/Archive. The outermost
        Doc folder of the master folder decides the archive.
        """
        cases = (("Doc/Technical/doc/manual.doc", "Doc/Technical/Archive",
                  "Doc/Technical/doc"),
                 ("Doc/Questionnaires/doc/q.rtf",
                  "Doc/Questionnaires/Archive", "Doc/Questionnaires/doc"),
                 ("Doc/Technical/Doc/r.rtf", "Doc/Technical/Archive",
                  "Doc/Technical/Doc"))
        for rel, archive, inner in cases:
            with self.subTest(rel=rel):
                out = self.convert(rel)
                name = Path(rel).name
                self.assertIn(f"{MASTER}/{archive}/{name}", out)
                self.assertTrue((self.master / archive / name).is_file())
                self.assertTrue((self.master / inner / Path(name).with_suffix(
                    ".docx")).is_file())
                self.assertEqual([], sorted(
                    child for child in os.listdir(self.master / inner)
                    if (self.master / inner / child).is_dir()))

    def test_a_harmonized_doc_original_stays_in_the_harmonized_folder(self) -> None:
        source = self.harmonized / "Doc" / "q.rtf"
        source.write_text(r"{\rtf1\ansi An invented copy.}")
        with stubbed_converter():
            out = self.tools.convert_document(f"{HARMONIZED}/Doc/q.rtf",
                                              confirm=self.yes)
        self.assertIn(f"{HARMONIZED}/Doc/Technical/Archive/q.rtf", out)
        self.assertTrue((self.harmonized / "Doc" / "Technical" / "Archive"
                         / "q.rtf").is_file())

    def test_an_old_doc_archive_is_kept_and_gets_no_new_file(self) -> None:
        old = self.doc / "Archive"
        old.mkdir()
        (old / "older.doc").write_bytes(b"an invented older file")
        out = self.convert("Doc/report.rtf")
        self.assertTrue(out.startswith("converted:"), out)
        self.assertEqual(["older.doc"], sorted(os.listdir(old)))
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "report.rtf").is_file())

    def test_a_document_in_the_old_doc_archive_does_not_move_out(self) -> None:
        old = self.doc / "Archive"
        old.mkdir()
        (old / "report.rtf").write_text(r"{\rtf1\ansi An archived report.}")
        before = tree(self.container)
        with stubbed_converter():
            out = self.tools.convert_document(f"{MASTER}/Doc/Archive/report.rtf",
                                              confirm=self.yes)
        self.assertEqual(f"refusing: {MASTER}/Doc/Archive/report.rtf already "
                         "exists. Nothing changed.", out)
        self.assertEqual([], self.asked)
        self.assertEqual(before, tree(self.container))

    def test_a_file_directly_in_data_is_refused(self) -> None:
        (self.data / "survey.xls").write_bytes(b"an invented broken workbook")
        before = tree(self.container)
        # CHANGED (2026-10-27, check audit): a flag in the panel, and a no
        # changes nothing.
        with stubbed_converter():
            out = self.tools.convert_document(f"{MASTER}/Data/survey.xls",
                                              confirm=self.no)
        self.assert_flagged(
            out,
            f"refusing: the original {MASTER}/Data/survey.xls would land in "
            f"the new folder {MASTER}/Data/Archive. {RULE} No tool creates a "
            "new Data/Archive or Doc/Archive. Nothing changed.", before)

    def test_a_file_in_original_still_keeps_it_beside_itself(self) -> None:
        """The other direction: the data archive of its own folder."""
        (self.data / "Original" / "survey.xls").write_bytes(b"broken workbook")
        with stubbed_converter():
            out = self.tools.convert_document(
                f"{MASTER}/Data/Original/survey.xls", confirm=self.yes)
        self.assertIn(f"{MASTER}/Data/Original/Archive/survey.xls", out)
        self.assertTrue((self.data / "Original" / "Archive"
                         / "survey.xls").is_file())
        self.assertEqual([], archive_like(self.data))


class TestAFolderNamedDocOrDataOutsideTheSurvey(SurveyCase):
    """A folder named doc or data that is not a top folder of the survey.

    Added 2026-10-06 (archive rule, check round 2). convert_document took
    the outermost folder named doc as the Doc folder, so Work/doc/w.rtf went
    into the new folders Work/doc/Technical/Archive. The refusal of a new
    top archive matched a folder named data or doc at any depth, so
    Work/data/y.rtf was refused. The owner, 2026-10-04: "It should not
    create the Archive in Data or Doc top folders". The tool description
    says: "A file outside Doc keeps its original in an Archive folder
    beside it".
    """

    def convert(self, rel: str, tools: SurveyTools | None = None,
                shown: str | None = None) -> str:
        source = self.master / rel
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(r"{\rtf1\ansi An invented note.}")
        with stubbed_converter():
            return (tools or self.tools).convert_document(
                shown or f"{MASTER}/{rel}", confirm=self.yes)

    def subfolders(self, folder: Path) -> list[str]:
        return sorted(child for child in os.listdir(folder)
                      if (folder / child).is_dir())

    def test_a_folder_named_doc_keeps_the_original_beside_it(self) -> None:
        for rel in ("Work/doc/w.rtf", "Work/Doc/w2.rtf", "Programs/doc/p.doc",
                    "Data/Additional Data/Doc/a.rtf"):
            with self.subTest(rel=rel):
                folder, name = Path(rel).parent.as_posix(), Path(rel).name
                out = self.convert(rel)
                self.assertIn(f"The original moved to {MASTER}/{folder}/"
                              f"Archive/{name}.", out)
                self.assertTrue((self.master / folder / "Archive"
                                 / name).is_file())
                self.assertEqual(["Archive"],
                                 self.subfolders(self.master / folder))

    def test_a_folder_named_data_is_not_refused(self) -> None:
        for rel in ("Work/data/y.rtf", "Programs/data/x.rtf",
                    "Work/Data/x.xls"):
            with self.subTest(rel=rel):
                folder, name = Path(rel).parent.as_posix(), Path(rel).name
                out = self.convert(rel)
                self.assertTrue(out.startswith("converted:"), out)
                self.assertTrue((self.master / folder / "Archive"
                                 / name).is_file())
        self.assertEqual([], archive_like(self.data))

    def test_the_top_folders_still_decide_from_a_master_root(self) -> None:
        """The other direction, in a chat rooted at the master folder."""
        tools = SurveyTools(self.master, metadata_dir=self.meta,
                            docs_dir=self.docs)
        (self.data / "survey.xls").write_bytes(b"an invented broken workbook")
        before = tree(self.container)
        # CHANGED (2026-10-27, check audit): a flag in the panel, and a no
        # changes nothing.
        with stubbed_converter():
            out = tools.convert_document("Data/survey.xls", confirm=self.no)
        self.assert_flagged(
            out,
            "refusing: the original Data/survey.xls would land in the new "
            f"folder Data/Archive. {RULE} No tool creates a new Data/Archive "
            "or Doc/Archive. Nothing changed.", before)
        out = self.convert("Doc/report.rtf", tools, shown="Doc/report.rtf")
        self.assertIn("Doc/Technical/Archive/report.rtf", out)
        self.assertEqual([], archive_like(self.doc))

    def test_only_a_top_folder_gives_a_new_top_archive(self) -> None:
        find = survey_tools._find_new_top_archive
        for root in (self.container, self.master):
            for rel in ("Data/Archive", "Doc/Archive", "doc/archive/2022"):
                with self.subTest(root=root.name, rel=rel):
                    top = rel.split("/")[0]
                    self.assertEqual(
                        self.master / top / rel.split("/")[1],
                        find(root, self.master / rel))
            for rel in ("Work/data/Archive", "Work/Doc/Archive",
                        "Programs/doc/archive",
                        "Data/Additional Data/Doc/Archive"):
                with self.subTest(root=root.name, rel=rel):
                    self.assertIsNone(find(root, self.master / rel))
        self.assertEqual(self.harmonized / "Doc" / "Archive",
                         find(self.container,
                              self.harmonized / "Doc" / "Archive"))


class TestApplyProposedActionUsesTheStepArchive(SurveyCase):

    def plan(self, step: dict) -> None:
        (self.docs / "proposed_actions.json").write_text(json.dumps({
            "survey": "GEO_2024_LFS", "state": "REVIEW",
            "actions": [{"n": 1, **step}]}))

    def test_a_copy_of_a_technical_file_goes_to_technical_archive(self) -> None:
        filed = self.doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
        filed.write_bytes(b"%PDF-1.4 invented report")
        (self.doc / "copy.pdf").write_bytes(filed.read_bytes())
        self.plan({"kind": "archive_duplicate", "file": "copy.pdf",
                   "duplicate_of": "Technical/GEO_2024_LFS_AR-Main.pdf",
                   "archive_folder": "Technical",
                   "sentence": "copy.pdf moves to Doc/Technical/Archive."})
        tools = SurveyTools(self.master, metadata_dir=self.meta,
                            docs_dir=self.docs)
        out = tools.apply_proposed_action(1, confirm=self.yes)
        self.assertIn("done: copy.pdf.", out)
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "copy.pdf").is_file())
        self.assertFalse((self.doc / "copy.pdf").exists())
        self.assertEqual([], archive_like(self.doc))

    def test_a_step_that_names_another_folder_is_refused(self) -> None:
        filed = self.doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
        filed.write_bytes(b"%PDF-1.4 invented report")
        (self.doc / "copy.pdf").write_bytes(filed.read_bytes())
        self.plan({"kind": "archive_duplicate", "file": "copy.pdf",
                   "duplicate_of": "Technical/GEO_2024_LFS_AR-Main.pdf",
                   "archive_folder": "../../Data", "sentence": "x"})
        tools = SurveyTools(self.master, metadata_dir=self.meta,
                            docs_dir=self.docs)
        before = tree(self.container)
        out = tools.apply_proposed_action(1, confirm=self.yes)
        self.assertIn("could not be done", out)
        self.assertIn("does not name Questionnaires or Technical", out)
        self.assertEqual(before, tree(self.container))


    def twins_step(self) -> dict:
        """The step that the doc check writes for two copies in
        Doc/Technical, made by doc_check.action_plan itself."""
        dc = survey_tools._load_doc_check()
        data = b"%PDF-1.4 an invented older report"
        rows = []
        for name in ("annual report (1).pdf", "annual report.pdf"):
            path = self.doc / "Technical" / name
            path.write_bytes(data)
            rows.append({"original_filename": name,
                         "original_path": str(path),
                         "file_hash": "an invented hash",
                         "proposed_filename": "GEO_2024_LFS_AR-Older.pdf",
                         "blocking_conditions": [
                             "duplicate_proposed_filename"],
                         "destination": "Doc/Technical",
                         "location": "Doc/Technical"})
        steps = [step for step in dc.action_plan(rows, {}, self.doc)
                 if step["kind"] == "archive_duplicate"]
        self.assertEqual(1, len(steps))
        return steps[0]

    def test_two_copies_in_technical_move_through_the_chat(self) -> None:
        """Added 2026-10-06 (archive rule, check round 2). The chat answered
        "action 1 could not be done: annual report (1).pdf is not there any
        more", and the next run proposed the same step again."""
        self.plan(self.twins_step())
        tools = SurveyTools(self.master, metadata_dir=self.meta,
                            docs_dir=self.docs)
        out = tools.apply_proposed_action(1, confirm=self.yes)
        self.assertEqual("done: annual report.pdf. Run doc-check again to "
                         "refresh the screen and the list.", out)
        technical = self.doc / "Technical"
        self.assertTrue((technical / "Archive" / "annual report.pdf").is_file())
        self.assertFalse((technical / "annual report.pdf").exists())
        self.assertTrue((technical / "annual report (1).pdf").is_file())
        self.assertEqual([], archive_like(self.doc))

    def test_a_step_with_a_crafted_location_is_refused(self) -> None:
        self.plan(dict(self.twins_step(), location="../../Data"))
        tools = SurveyTools(self.master, metadata_dir=self.meta,
                            docs_dir=self.docs)
        before = tree(self.container)
        out = tools.apply_proposed_action(1, confirm=self.yes)
        self.assertEqual("action 1 could not be done: the step does not name "
                         "a Doc subfolder; run doc-check again for a fresh "
                         "list", out)
        self.assertEqual(before, tree(self.container))


class TestTheReadersSkipTheArchives(SurveyCase):

    def test_is_archived_names_the_four_and_the_old_two(self) -> None:
        root = self.container
        for rel in (*FOUR, "Data/Archive", "Doc/Archive",
                    "Doc/technical/ARCHIVE", "doc/Questionnaires/archive"):
            with self.subTest(rel=rel):
                self.assertTrue(survey_paths.is_archived(
                    root, root / MASTER / rel / "x.pdf"))
        for rel in ("Doc/Technical", "Doc/Technical/2022/archive",
                    "Doc/Other/Archive", "Work/Technical/Archive",
                    "Data/Technical/Archive", "Doc/Stata/Archive",
                    "Doc/Technical/Archives"):
            with self.subTest(rel=rel):
                self.assertFalse(survey_paths.is_archived(
                    root, root / MASTER / rel / "x.pdf"))

    def test_the_questionnaire_walk_skips_the_archive(self) -> None:
        (self.doc / "Questionnaires" / "Archive").mkdir()
        (self.doc / "Questionnaires" / "Archive" / "old_q.pdf").write_bytes(
            b"%PDF-1.4 an invented old questionnaire")
        (self.doc / "Questionnaires" / "GEO_2024_LFS_Q-Main.pdf").write_bytes(
            b"%PDF-1.4 an invented questionnaire")
        (self.doc / "Technical" / "Archive").mkdir()
        (self.doc / "Technical" / "Archive" / "old_codes.xlsx").write_bytes(b"x")
        (self.doc / "Technical" / "codes.xlsx").write_bytes(b"y")
        found, _ = progress.questionnaire_documents(self.container)
        self.assertEqual(["GEO_2024_LFS_Q-Main.pdf"], [p.name for p in found])
        technical = progress.doc_folder_files(self.container, "Technical",
                                              {".xlsx"})
        self.assertEqual(["codes.xlsx"], [p.name for p in technical])

    def test_the_documents_sent_leave_the_archives_out(self) -> None:
        for rel in ("Technical/Archive/old annex.pdf",
                    "Questionnaires/Archive/draft.pdf", "Archive/older.pdf"):
            path = self.doc / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"%PDF-1.4 retired")
        self.assertEqual((0, 0), readiness_blocks.documents_sent(self.doc))
        # The other direction: the same name directly in Doc/Technical and
        # at the top of Doc is sent.
        (self.doc / "Technical" / "loose annex.pdf").write_bytes(b"%PDF-1.4")
        (self.doc / "report.pdf").write_bytes(b"%PDF-1.4")
        self.assertEqual((1, 1), readiness_blocks.documents_sent(self.doc))

    def test_a_copy_into_a_doc_archive_has_no_doc_flag(self) -> None:
        (self.doc / "Technical" / "Archive").mkdir()
        (self.doc / "Technical" / "notes.pdf").write_bytes(b"%PDF-1.4 notes")
        out = self.tools.copy_file(f"{MASTER}/Doc/Technical/notes.pdf",
                                   f"{MASTER}/Doc/Technical/Archive",
                                   confirm=self.yes)
        self.assertIn("copied:", out)
        self.assertNotIn(survey_tools.COPY_DOC_FLAG, self.panels[-1])
        # The other direction: a copy into Doc/Questionnaires keeps it.
        out = self.tools.copy_file(f"{MASTER}/Doc/Technical/notes.pdf",
                                   f"{MASTER}/Doc/Questionnaires",
                                   confirm=self.yes)
        self.assertIn("copied:", out)
        self.assertIn(survey_tools.COPY_DOC_FLAG, self.panels[-1])

    def test_a_move_into_an_old_data_archive_still_works(self) -> None:
        """An old Data/Archive is kept, and it still takes a file."""
        (self.data / "Archive").mkdir()
        (self.data / "Stata" / "old.dta").write_bytes(b"an invented dataset")
        out = self.tools.move_file(f"{MASTER}/Data/Stata/old.dta",
                                   f"{MASTER}/Data/Archive", confirm=self.yes)
        self.assertTrue(out.startswith("moved:"), out)
        self.assertTrue((self.data / "Archive" / "old.dta").is_file())


class TestTheReadinessArchiveMove(SurveyCase):
    """The conversion flow of harmonization-readiness moves a source into
    the Archive of its own folder, and an existing lowercase archive takes
    it, so no second folder appears."""

    def run_for(self, source: Path) -> readiness_blocks.Run:
        import argparse  # noqa: PLC0415

        args = argparse.Namespace(convert=None, docs_live=None, no_chat=True)
        run = readiness_blocks.Run(args, self.container, self.container,
                                   self.meta, self.docs, view=None)
        run.report = {"conversions_needed": [str(source)]}
        return run

    def test_a_stata_source_goes_to_stata_archive(self) -> None:
        source = self.data / "Stata" / "income.csv"
        source.write_text("a\n1\n", encoding="utf-8")
        run = self.run_for(source)
        self.assertEqual("Data/Stata/Archive",
                         readiness_blocks.archive_shown(run, "income.csv"))
        target, problem = readiness_blocks.archive_move(run, "income.csv")
        self.assertEqual("", problem)
        self.assertEqual(self.data / "Stata" / "Archive" / "income.csv", target)
        self.assertEqual([], archive_like(self.data))
        self.assertEqual("undone: income.csv is back in Data/Stata",
                         readiness_blocks.archive_undo(run, target))
        self.assertTrue(source.is_file())

    def test_an_existing_lowercase_archive_takes_the_file(self) -> None:
        (self.data / "Original" / "archive").mkdir()
        source = self.data / "Original" / "income.csv"
        source.write_text("a\n1\n", encoding="utf-8")
        run = self.run_for(source)
        self.assertEqual("Data/Original/Archive",
                         readiness_blocks.archive_shown(run, "income.csv"))
        target, problem = readiness_blocks.archive_move(run, "income.csv")
        self.assertEqual("", problem)
        self.assertEqual(self.data / "Original" / "archive" / "income.csv",
                         target)
        self.assertEqual(["archive"], archive_like(self.data / "Original"))


@unittest.skipUnless(CAN_READ_DATA, "pandas and pyreadstat are needed to read the fixtures")
class TestTheDataCheckSkipsTheArchives(unittest.TestCase):
    """The data check counts each archive and reads none, so the result is
    the one of the same survey with no archive."""

    def run_check(self, base: Path, archives: bool) -> dict:
        if str(DATACHECK) not in sys.path:
            sys.path.insert(0, str(DATACHECK))
        import data_check  # noqa: PLC0415

        container = base / "GEO_2024_LFS"
        inner = [p for p in (FIXTURES / "S1_clean_pair").iterdir()
                 if p.is_dir()][0]
        master = container / inner.name
        shutil.copytree(inner, master)
        (container / (inner.name + "_A_GLD")).mkdir()
        if archives:
            for rel in ("Data/Archive", "Data/Stata/Archive",
                        "Data/Original/Archive"):
                folder = master / rel
                folder.mkdir()
                (folder / "LFS_2022.dta").write_bytes(b"not a real dta")
                (folder / "LFS_2022.csv").write_text("a\n1\n", encoding="utf-8")
        return data_check.run_data_check(container, base / "meta")

    def test_the_archives_are_counted_and_not_read(self) -> None:
        with tempfile.TemporaryDirectory() as one, \
                tempfile.TemporaryDirectory() as two:
            without = self.run_check(Path(one), archives=False)
            with_archives = self.run_check(Path(two), archives=True)
        self.assertEqual({"folder": "Data/Archive", "files": 2},
                         with_archives["archived_data"])
        self.assertEqual([{"folder": "Data/Original/Archive", "files": 2},
                          {"folder": "Data/Stata/Archive", "files": 2}],
                         with_archives["folder_archives"])
        self.assertEqual([], with_archives["skipped_subdirectories"])
        self.assertEqual(without["status"], with_archives["status"])
        self.assertEqual(without["counts"], with_archives["counts"])


class TestTheWordsNameTheRule(unittest.TestCase):

    def test_the_rule_sentence_names_the_four_places(self) -> None:
        self.assertEqual(RULE, survey_tools.ARCHIVE_RULE)
        self.assertEqual(FOUR[:2], survey_tools.DATA_ARCHIVE_FOLDERS)
        self.assertEqual(("Doc/Questionnaires/Archive", "Doc/Technical/Archive"),
                         survey_tools.DOC_ARCHIVE_FOLDERS)
        for place in FOUR:
            self.assertIn(place, survey_tools.GFFS_FOLDERS)
        for place in ("Data/Archive", "Doc/Archive"):
            self.assertNotIn(place, survey_tools.GFFS_FOLDERS)

    def test_no_advice_sends_a_file_to_data_archive(self) -> None:
        texts = {
            "WHY_DATA": readiness_rule.WHY_DATA,
            "DATA_WAIVER_NOTE": survey_tools.DATA_WAIVER_NOTE,
            "COPY_DATA_FLAG": survey_tools.COPY_DATA_FLAG,
            **{f"STEP {key}": value
               for key, value in readiness_rule.STEP_BY_STOP.items()},
        }
        for name, text in texts.items():
            with self.subTest(name=name):
                self.assertNotIn("to Data/Archive", text)
        self.assertIn("Data/Original/Archive or Data/Stata/Archive",
                      readiness_rule.WHY_DATA)
        self.assertEqual("Move the alternates in each group to "
                         "Data/Stata/Archive.",
                         readiness_rule.STEP_BY_STOP["possible_variant_groups"])

    def test_the_prompt_names_the_rule(self) -> None:
        system = " ".join(rc.SYSTEM.split())
        addendum = " ".join(rc.SURVEY_ADDENDUM.split())
        self.assertIn("An Archive folder sits directly inside the folder of "
                      "the files it holds: Data/Original/Archive, "
                      "Data/Stata/Archive, Doc/Technical/Archive and "
                      "Doc/Questionnaires/Archive", system)
        self.assertIn("No tool creates a new Data/Archive or Doc/Archive.",
                      system)
        self.assertNotIn("move a file the survey does not need to "
                         "Data/Archive", addendum)
        self.assertNotIn("original into Doc/Archive", addendum)


if __name__ == "__main__":
    unittest.main()
