#!/usr/bin/env python3
"""Tests for the archive rule of 2026-10-06 in the doc check.

The owner, 2026-10-04: "i saw in the doc check that a file in Doc/Technical
has a duplicate, but it proposed creating an archive in Data/Archive rather
tahn Doc/Technical/Archive... that should be allowed. It said it cannot
create an archive in Doc/Technical. It should be permitted to do that for
Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It should not
create the Archive in Data or Doc top folders". For the originals of
converted documents, whose folder is not known at conversion time, the
owner chose "Doc/Technical/Archive". 2026-10-06: "And also the archive rule
for readiness, lets do that".

The contracts under test, each in both directions:

  * Where an archive move goes. A copy of a document filed in
    Doc/Technical goes to Doc/Technical/Archive, and one filed in
    Doc/Questionnaires goes to Doc/Questionnaires/Archive. Of two unfiled
    copies, the spare goes to the Archive of the destination of the kept
    copy, or to Doc/Technical/Archive when the keep has none. The
    original of a conversion at the top of Doc goes to
    Doc/Technical/Archive. No step creates Doc/Archive.
  * A step that names another archive folder is refused at act time, and
    nothing moves.
  * An old Doc/Archive stays: the folder check counts it, no step moves a
    file out of it, and no step puts a new file in it.
  * No check reads a file in an archive: the intake sweep, the filed
    hashes, and a whole session with a counting model adapter.
  * The promotion into _A_GLD leaves the archives of the two subfolders
    behind without a warning, and still copies the filed files.

All folders and files are invented. No model call and no network call.
"""
from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import _support  # noqa: E402

import contracts as contracts_mod  # noqa: E402
import doc_check  # noqa: E402
import intake  # noqa: E402
import run_full  # noqa: E402
import runlog  # noqa: E402
import ui  # noqa: E402
from test_doc_promotion import PromotionCase, hash_tree  # noqa: E402
from test_sequenced_session import AR, Q, SessionCase  # noqa: E402

SURVEY = "GEO_2024_LFS"
MASTER = "GEO_2024_LFS_V01_M"


def tree(root: Path) -> dict[str, bytes | None]:
    """Every file and folder below ``root``, with the bytes of each file."""
    found: dict[str, bytes | None] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        found[rel] = path.read_bytes() if path.is_file() else None
    return found


class DocCase(unittest.TestCase):
    """One master folder with both Doc subfolders and a run log."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.doc = self.tmp / MASTER / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        self.contracts = contracts_mod.load_contracts()
        self.log = runlog.RunLog(self.tmp / "out", "doc", SURVEY)
        ui.force_plain()
        self.addCleanup(ui.force_plain)

    def put(self, rel: str, data: bytes = b"%PDF-1.4 invented pages") -> Path:
        path = self.doc / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def row(self, name: str, **extra) -> dict:
        from vendored import sha256_file  # noqa: PLC0415

        path = self.doc / name
        return {"original_filename": name, "original_path": str(path),
                "file_hash": sha256_file(path), **extra}

    def archived_kinds(self) -> list[str]:
        return [entry["kind"] for entry in self.log.entries()]


class TestACopyOfAFiledDocument(DocCase):
    """A copy at the top of Doc of a filed document goes to the Archive of
    the folder of the filed copy."""

    def check(self, folder: str, filed: str) -> None:
        self.put(f"{folder}/{filed}")
        self.put("copy_of_it.pdf")
        plan = doc_check.action_plan([self.row("copy_of_it.pdf")], {},
                                     self.doc, self.contracts)
        steps = [s for s in plan if s["kind"] == "archive_duplicate"]
        self.assertEqual(1, len(steps), plan)
        step = steps[0]
        self.assertEqual(f"{folder}/{filed}", step["duplicate_of"])
        self.assertEqual(folder, step["archive_folder"])
        self.assertEqual(f"copy_of_it.pdf holds the same bytes as the filed "
                         f"{folder}/{filed}. copy_of_it.pdf moves to "
                         f"Doc/{folder}/Archive.", step["sentence"])
        self.assertEqual(["Doc/copy_of_it.pdf", f"   → Doc/{folder}/Archive/, "
                          f"a copy of Doc/{folder}/{filed}"],
                         doc_check._action_lines(step))
        self.assertEqual("", doc_check.step_stale(step, self.doc))

        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["copy_of_it.pdf"], outcome["archived"])
        self.assertTrue((self.doc / folder / "Archive"
                         / "copy_of_it.pdf").is_file())
        self.assertTrue((self.doc / folder / filed).is_file(), "the keep stays")
        self.assertFalse((self.doc / "copy_of_it.pdf").exists())
        self.assertFalse((self.doc / "Archive").exists(),
                         "a new Doc/Archive must never be made")
        entry = [e for e in self.log.entries() if e["kind"] == "archived"][0]
        self.assertEqual(f"Doc/{folder}/Archive", entry["to"])
        self.assertEqual("copy_of_it.pdf is already in the archive",
                         doc_check.step_stale(step, self.doc))

    def test_a_copy_of_a_technical_file_goes_to_technical_archive(self) -> None:
        self.check("Technical", "GEO_2024_LFS_AR-Main.pdf")

    def test_a_copy_of_a_questionnaire_goes_to_questionnaires_archive(self) -> None:
        self.check("Questionnaires", "GEO_2024_LFS_Q-Household.pdf")

    def test_a_file_with_other_bytes_gets_no_archive_step(self) -> None:
        """The other direction: only a byte-identical copy is archived."""
        self.put("Technical/GEO_2024_LFS_AR-Main.pdf", b"%PDF-1.4 the report")
        self.put("copy_of_it.pdf", b"%PDF-1.4 a different report")
        plan = doc_check.action_plan([self.row("copy_of_it.pdf")], {},
                                     self.doc, self.contracts)
        self.assertEqual([], [s for s in plan
                              if s["kind"] == "archive_duplicate"])


class TestTwoUnfiledCopies(DocCase):
    """The spare goes to the Archive of the destination of the kept copy."""

    def plan_for(self, destination: str | None) -> dict:
        self.put("q_a.pdf")
        self.put("q_b.pdf")
        extra = {"proposed_filename": "GEO_2024_LFS_Q-Main.pdf",
                 "blocking_conditions": ["duplicate_proposed_filename"]}
        if destination is not None:
            extra["destination"] = destination
        rows = [self.row("q_a.pdf", **extra), self.row("q_b.pdf", **extra)]
        plan = doc_check.action_plan(rows, {}, self.doc, self.contracts)
        steps = [s for s in plan if s["kind"] == "archive_duplicate"]
        self.assertEqual(1, len(steps), plan)
        self.assertEqual("q_b.pdf", steps[0]["file"])
        self.assertEqual("q_a.pdf", steps[0]["duplicate_of"])
        return steps[0]

    def test_the_spare_goes_to_the_archive_of_the_destination(self) -> None:
        step = self.plan_for("Doc/Questionnaires")
        self.assertEqual("Questionnaires", step["archive_folder"])
        self.assertIn("q_b.pdf moves to Doc/Questionnaires/Archive.",
                      step["sentence"])
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertTrue((self.doc / "Questionnaires" / "Archive"
                         / "q_b.pdf").is_file())
        self.assertTrue((self.doc / "q_a.pdf").is_file(), "the keep stays")
        self.assertFalse((self.doc / "Archive").exists())

    def test_a_keep_with_no_destination_gives_technical_archive(self) -> None:
        step = self.plan_for(None)
        self.assertEqual("Technical", step["archive_folder"])
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "q_b.pdf").is_file())
        self.assertFalse((self.doc / "Archive").exists())


class TestTheOriginalOfAConversion(DocCase):
    """The original of a document converted at the top of Doc goes to
    Doc/Technical/Archive, because its folder is not known yet."""

    def stub(self):
        def convert(source, target, converter):  # noqa: ARG001
            Path(target).write_bytes(b"PK\x03\x04 an invented docx")
            return ""

        return (mock.patch.object(doc_check, "converter_for",
                                  lambda suffix: ("stubconv", "stub")),
                mock.patch.object(doc_check, "convert_one", convert))

    def test_the_plan_and_the_move_name_technical_archive(self) -> None:
        self.put("codes.doc", b"\xd0\xcf\x11\xe0 an invented old word file")
        first, second = self.stub()
        with first, second:
            plan = doc_check.action_plan([], {}, self.doc, self.contracts)
            steps = [s for s in plan if s["kind"] == "convert"]
            self.assertEqual(1, len(steps), plan)
            step = steps[0]
            self.assertEqual("Technical", step["archive_folder"])
            self.assertIn("The original moves to Doc/Technical/Archive;",
                          step["sentence"])
            outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["codes.doc"], outcome["converted"])
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "codes.doc").is_file())
        self.assertTrue((self.doc / "codes.docx").is_file())
        self.assertFalse((self.doc / "Archive").exists())

    def test_archive_originals_creates_technical_archive(self) -> None:
        source = self.put("codes.doc", b"\xd0\xcf\x11\xe0 an invented file")
        with redirect_stdout(io.StringIO()) as buf:
            result = doc_check.archive_originals(
                self.doc, [source], confirm=lambda _: "yes", log=self.log)
        self.assertTrue(result["created"])
        self.assertEqual(["codes.doc"], result["archived"])
        self.assertIn("CREATE Doc/Technical/Archive", buf.getvalue())
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "codes.doc").is_file())
        self.assertFalse((self.doc / "Archive").exists())
        created = [e for e in self.log.entries()
                   if e["kind"] == "folder_created"]
        self.assertEqual(["Doc/Technical/Archive"],
                         [e["path"] for e in created])

    def test_archive_originals_puts_an_underscore_after_a_digit(self) -> None:
        """Added 2026-10-07 (archive digit). The owner: "Yes _1.pdf works".
        codes_2023.doc moves as codes_2023_1.doc. codes.doc still moves
        as codes1.doc."""
        archive = self.doc / "Technical" / "Archive"
        for name in ("codes_2023.doc", "codes.doc"):
            self.put(f"Technical/Archive/{name}", b"an older copy")
        sources = [self.put(name, b"\xd0\xcf\x11\xe0 an invented file")
                   for name in ("codes_2023.doc", "codes.doc")]
        with redirect_stdout(io.StringIO()) as buf:
            result = doc_check.archive_originals(
                self.doc, sources, confirm=lambda _: "yes", log=self.log)
        self.assertEqual(["codes_2023.doc", "codes.doc"], result["archived"])
        text = buf.getvalue()
        self.assertIn("moved as codes_2023_1.doc", text)
        self.assertIn("moved as codes1.doc", text)
        self.assertTrue((archive / "codes_2023_1.doc").is_file())
        self.assertTrue((archive / "codes1.doc").is_file())
        self.assertFalse((archive / "codes_20231.doc").exists())
        self.assertFalse((archive / "codes_1.doc").exists())
        self.assertEqual(b"an older copy",
                         (archive / "codes_2023.doc").read_bytes())
        named = {e["file"]: e.get("as_name") for e in self.log.entries()
                 if e["kind"] == "archived"}
        self.assertEqual({"codes_2023.doc": "codes_2023_1.doc",
                          "codes.doc": "codes1.doc"}, named)


class TestATamperedStep(DocCase):
    """A step from proposed_actions.json that names another archive."""

    def test_an_unknown_archive_folder_is_refused_and_nothing_moves(self) -> None:
        self.put("Technical/GEO_2024_LFS_AR-Main.pdf")
        self.put("copy_of_it.pdf")
        before = tree(self.doc.parent)
        for value in ("../Data", "Archive", "technical", "Other"):
            with self.subTest(value=value):
                step = {"kind": "archive_duplicate", "file": "copy_of_it.pdf",
                        "duplicate_of": "Technical/GEO_2024_LFS_AR-Main.pdf",
                        "archive_folder": value, "sentence": "x"}
                self.assertIn("does not name Questionnaires or Technical",
                              doc_check.step_stale(step, self.doc))
                outcome = doc_check.execute_plan([step], self.doc, self.log)
                self.assertEqual(1, len(outcome["failed"]))
                self.assertIn("does not name Questionnaires or Technical",
                              outcome["failed"][0][1])
                self.assertEqual(before, tree(self.doc.parent))
        self.assertEqual(["not_archived"] * 4, self.archived_kinds())

    def test_the_two_known_folders_are_accepted(self) -> None:
        """The other direction: the check refuses only other values."""
        for value in ("Technical", "Questionnaires"):
            with self.subTest(value=value):
                self.assertEqual((value, ""), doc_check.step_archive_home(
                    {"kind": "archive_file", "archive_folder": value}))
        # A step written before 2026-10-06 has no archive_folder.
        self.assertEqual(("Questionnaires", ""), doc_check.step_archive_home(
            {"kind": "archive_duplicate",
             "duplicate_of": "Questionnaires/x.pdf"}))
        self.assertEqual(("Technical", ""), doc_check.step_archive_home(
            {"kind": "archive_file"}))


class TestAnOldDocArchive(DocCase):
    """An old Doc/Archive stays, is counted, and gets no new file."""

    def test_the_folder_check_counts_every_archive_on_its_own_line(self) -> None:
        self.put("Archive/old_report.doc", b"an invented old file")
        self.put("Technical/Archive/spare.pdf")
        self.put("Technical/Archive/spare2.pdf")
        self.put("Questionnaires/archive/old_q.pdf")
        report = doc_check.folder_report(self.doc, self.contracts)
        self.assertEqual([], report.unread_subfolders)
        self.assertEqual(4, report.archived_files)
        self.assertEqual([("Doc/Archive", 1),
                          ("Doc/Questionnaires/Archive", 1),
                          ("Doc/Technical/Archive", 2)], report.archives)
        self.assertEqual(
            ["Doc/Questionnaires/archive is named in lowercase; the "
             "convention is Doc/Questionnaires/Archive. Rename the folder "
             "when convenient."], report.notes[-1:])

    def test_a_new_archive_move_leaves_the_old_archive_unchanged(self) -> None:
        old = self.put("Archive/copy_of_it.pdf", b"an older copy in the old")
        self.put("Technical/GEO_2024_LFS_AR-Main.pdf")
        self.put("copy_of_it.pdf")
        plan = doc_check.action_plan([self.row("copy_of_it.pdf")], {},
                                     self.doc, self.contracts)
        step = next(s for s in plan if s["kind"] == "archive_duplicate")
        self.assertEqual("", doc_check.step_stale(step, self.doc))
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(b"an older copy in the old", old.read_bytes())
        self.assertEqual(["copy_of_it.pdf"],
                         sorted(p.name for p in old.parent.iterdir()))
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "copy_of_it.pdf").is_file())

    def test_a_file_in_the_old_archive_is_never_in_a_plan(self) -> None:
        self.put("Archive/old_q.pdf")
        self.put("Technical/GEO_2024_LFS_AR-Main.pdf")
        plan = doc_check.action_plan([], {}, self.doc, self.contracts)
        self.assertEqual([], plan)


class TestNoCheckReadsAnArchivedFile(DocCase):
    """The intake sweep and the filed hashes never read an archive."""

    def test_the_intake_sweep_leaves_the_archives_out(self) -> None:
        for rel in ("Technical/Archive/old annex.pdf",
                    "Questionnaires/Archive/draft questionnaire.pdf",
                    "Archive/older report.pdf"):
            self.put(rel)
        self.put("Technical/loose annex.pdf")
        manifest = intake.scan(self.doc, self.contracts.readme_filename(),
                               self.contracts)
        names = [record.name for record in manifest.files]
        # The other direction: the same kind of name directly in
        # Doc/Technical joins the intake set.
        self.assertEqual(["loose annex.pdf"], names)
        self.assertEqual({"Doc/Questionnaires": [],
                          "Doc/Technical": ["loose annex.pdf"]},
                         manifest.subfolder_files)

    def test_the_filed_hashes_leave_the_archives_out(self) -> None:
        self.put("Technical/Archive/spare.pdf", b"%PDF-1.4 archived bytes")
        self.put("Technical/GEO_2024_LFS_AR-Main.pdf", b"%PDF-1.4 filed bytes")
        from vendored import sha256_file  # noqa: PLC0415

        hashes = doc_check.filed_file_hashes(self.doc)
        self.assertEqual(["Technical/GEO_2024_LFS_AR-Main.pdf"],
                         sorted(hashes.values()))
        self.assertNotIn(sha256_file(self.doc / "Technical" / "Archive"
                                     / "spare.pdf"), hashes)


class TestASessionNeverSendsAnArchivedFile(SessionCase):
    """A whole doc-check session with a counting adapter. The adapter
    answers only the two delivered documents, so a call about any
    archived file would fail the run and show in ``adapter.seen``."""

    def test_only_the_delivered_documents_are_classified(self) -> None:
        doc = self.survey()
        archived = {
            "Technical/Archive/old annex.pdf": b"%PDF-1.4 an old annex",
            "Questionnaires/Archive/draft.pdf": b"%PDF-1.4 an old draft",
            "Archive/older report.pdf": b"%PDF-1.4 an older report",
        }
        for rel, data in archived.items():
            path = doc / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        provider, adapter, config = self.live_stack(answers)

        bundle, text, asked = self.run_session(
            doc, provider, config, ("no", "yes", "yes"))

        self.assertEqual(sorted([AR, Q]), sorted(adapter.seen))
        for rel, data in archived.items():
            with self.subTest(rel=rel):
                self.assertEqual(data, (doc / rel).read_bytes())
        # The other direction: the same session on the same survey with no
        # archive bills the same files and ends in the same state, so the
        # archives neither add work nor hide any.
        # The control gets its own folder, so it has its own response cache
        # and bills its own calls.
        shared = self.tmp
        self.tmp = shared / "control"
        self.tmp.mkdir()
        try:
            control = _support.copy_clean_survey(self.tmp) / "Doc"
            provider, control_adapter, config = self.live_stack(answers)
            control_bundle, control_text, _ = self.run_session(
                control, provider, config, ("no", "yes", "yes"))
        finally:
            self.tmp = shared
        self.assertEqual(sorted(control_adapter.seen), sorted(adapter.seen))
        self.assertEqual(control_bundle["state"], bundle["state"], text)
        self.assertNotIn("holds 1 archived file(s)", control_text)
        self.assertNotIn("Not looked in", text)
        self.assertIn("Doc/Technical/Archive holds 1 archived file(s)", text)
        self.assertIn("Doc/Archive holds 1 archived file(s)", text)


class TestTwoCopiesInADocSubfolder(DocCase):
    """Two copies that the intake sweep took from one Doc subfolder.

    Added 2026-10-06 (archive rule, check round 2). This is the owner's own
    case of 2026-10-04: "a file in Doc/Technical has a duplicate". The step
    named only the bare file, and the act-time checks looked for it at the
    top of Doc, so the move into Doc/Technical/Archive was never done.
    """

    ONE = "annual report.pdf"
    TWO = "annual report (1).pdf"

    def twins(self, folder: str, keep_folder: str | None = None) -> list:
        keep_folder = keep_folder or folder
        self.put(f"{keep_folder}/{self.TWO}")
        self.put(f"{folder}/{self.ONE}")
        extra = {"proposed_filename": "GEO_2024_LFS_AR-Older.pdf",
                 "blocking_conditions": ["duplicate_proposed_filename"],
                 "destination": "Doc/Technical"}
        return [self.row(f"{keep_folder}/{self.TWO}", **extra,
                         location=f"Doc/{keep_folder}"),
                self.row(f"{folder}/{self.ONE}", **extra,
                         location=f"Doc/{folder}")]

    def plan_for(self, rows: list) -> dict:
        for row in rows:
            row["original_filename"] = Path(row["original_filename"]).name
        plan = doc_check.action_plan(rows, {}, self.doc, self.contracts)
        steps = [s for s in plan if s["kind"] == "archive_duplicate"]
        self.assertEqual(1, len(steps), plan)
        return steps[0]

    def test_the_spare_moves_into_the_archive_of_its_folder(self) -> None:
        for folder in ("Technical", "Questionnaires"):
            with self.subTest(folder=folder):
                step = self.plan_for(self.twins(folder))
                self.assertEqual(self.ONE, step["file"])
                self.assertEqual(f"Doc/{folder}", step["location"])
                self.assertEqual(f"{folder}/{self.TWO}", step["duplicate_of"])
                self.assertEqual(folder, step["archive_folder"])
                self.assertEqual(
                    f"Doc/{folder}/{self.ONE} holds the same bytes as "
                    f"Doc/{folder}/{self.TWO}. {self.ONE} moves to "
                    f"Doc/{folder}/Archive.", step["sentence"])
                self.assertEqual("", doc_check.step_stale(step, self.doc))

                outcome = doc_check.execute_plan([step], self.doc, self.log)
                self.assertEqual([], outcome["failed"])
                self.assertEqual([self.ONE], outcome["archived"])
                self.assertTrue((self.doc / folder / "Archive"
                                 / self.ONE).is_file())
                self.assertFalse((self.doc / folder / self.ONE).exists())
                self.assertTrue((self.doc / folder / self.TWO).is_file(),
                                "the keep stays")
                self.assertFalse((self.doc / "Archive").exists())
                self.assertEqual(f"{self.ONE} is already in the archive",
                                 doc_check.step_stale(step, self.doc))

    def test_a_spare_in_another_folder_than_the_keep(self) -> None:
        """The spare goes to the Archive of its own folder."""
        step = self.plan_for(self.twins("Questionnaires", "Technical"))
        self.assertEqual("Questionnaires", step["archive_folder"])
        self.assertEqual(f"Technical/{self.TWO}", step["duplicate_of"])
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertTrue((self.doc / "Questionnaires" / "Archive"
                         / self.ONE).is_file())
        self.assertTrue((self.doc / "Technical" / self.TWO).is_file())

    def test_a_tampered_location_is_refused_and_nothing_moves(self) -> None:
        step = self.plan_for(self.twins("Technical"))
        before = tree(self.tmp / MASTER)
        for location in ("../../Data", "Doc/Other", "Doc", "Technical"):
            with self.subTest(location=location):
                bad = dict(step, location=location)
                self.assertEqual("the step does not name a Doc subfolder; "
                                 "run doc-check again for a fresh list",
                                 doc_check.step_stale(bad, self.doc))
                outcome = doc_check.execute_plan([bad], self.doc, self.log)
                self.assertEqual([(self.ONE, "the step does not name a Doc "
                                   "subfolder; run doc-check again for a "
                                   "fresh list")], outcome["failed"])
        self.assertEqual(before, tree(self.tmp / MASTER))

    def test_a_spare_that_left_its_folder_is_named_in_that_folder(self) -> None:
        step = self.plan_for(self.twins("Technical"))
        (self.doc / "Technical" / self.ONE).unlink()
        self.assertEqual(f"{self.ONE} is not in Doc/Technical any more",
                         doc_check.step_stale(step, self.doc))

    def test_two_copies_at_the_top_of_doc_keep_their_step(self) -> None:
        """The other direction: top-of-Doc twins carry no location, and
        the sentence and the keep stay as before."""
        self.put(self.ONE)
        self.put(self.TWO)
        extra = {"proposed_filename": "GEO_2024_LFS_AR-Older.pdf",
                 "blocking_conditions": ["duplicate_proposed_filename"],
                 "destination": "Doc/Technical"}
        step = self.plan_for([self.row(self.ONE, **extra),
                              self.row(self.TWO, **extra)])
        self.assertNotIn("location", step)
        self.assertEqual(self.TWO, step["duplicate_of"])
        self.assertEqual(f"{self.ONE} holds the same bytes as {self.TWO}. "
                         f"{self.ONE} moves to Doc/Technical/Archive.",
                         step["sentence"])
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / self.ONE).is_file())


class TestASessionArchivesACopyInTechnical(SessionCase):
    """A whole run_full session on two identical PDFs in Doc/Technical.

    Added 2026-10-06 (archive rule, check round 2). The session said
    "annual report.pdf is not at the top of Doc any more; not asked", and
    the survey stayed BLOCKED. The answer "back" puts the file back in
    Doc/Technical."""

    ONE = "annual report.pdf"
    TWO = "annual report (1).pdf"

    def survey_with_twins(self) -> tuple[Path, dict]:
        import make_fixtures  # noqa: PLC0415 - fixture authoring: real PDFs

        doc = self.survey()
        data = make_fixtures._text_pdf([["Annual Report 2023",
                                         "An invented older edition."]])
        (doc / "Technical" / self.ONE).write_bytes(data)
        (doc / "Technical" / self.TWO).write_bytes(data)
        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        for name in (self.ONE, self.TWO):
            answers[name] = dict(answers[AR], current_file_name=name,
                                 descriptor="Older")
        return doc, answers

    def test_the_copy_moves_and_the_batch_is_no_longer_blocked(self) -> None:
        doc, answers = self.survey_with_twins()
        provider, _, config = self.live_stack(answers)
        bundle, text, _ = self.run_session(
            doc, provider, config,
            ("no",                  # the agent offer
             "yes",                 # archive the copy in Doc/Technical
             "yes", "yes", "yes"))  # the three renames
        self.assertNotIn("not at the top of Doc any more", text)
        self.assertTrue((doc / "Technical" / "Archive" / self.ONE).is_file())
        self.assertFalse((doc / "Technical" / self.ONE).exists())
        self.assertFalse((doc / "Archive").exists())
        self.assertNotEqual("BLOCKED", bundle["state"], text)
        archived = [e for e in self.log_entries()
                    if e.get("kind") == "archived"]
        self.assertEqual([(self.ONE, "Doc/Technical/Archive")],
                         [(e["file"], e["to"]) for e in archived])

    def test_back_puts_the_copy_back_in_technical(self) -> None:
        doc, answers = self.survey_with_twins()
        provider, _, config = self.live_stack(answers)
        doc_check._BLOCKS.clear()
        self.addCleanup(doc_check._BLOCKS.clear)
        script = ["no", "yes", "back"]
        seen: list[str] = []

        def typed(shown: str = "") -> str:
            seen.append(shown)
            return script.pop(0) if script else "no"

        out = io.StringIO()
        with redirect_stdout(out), \
             mock.patch.dict("os.environ", {doc_check.ENV_SCREEN: "blocks"}), \
             mock.patch("builtins.input", side_effect=typed):
            run_full.run_full(
                doc, None, self.contracts, "SEQ", "1970-01-01T00:00:00Z",
                live=False, config=config, provider=provider,
                decide_live=lambda result: run_full.screen_and_ask(
                    result, self.contracts, doc, ask=True, default=False,
                    out_dir=self.out, metadata_dir=self.metadata),
                out_dir=self.out, confirm_fn=typed,
                metadata_dir=self.metadata)
        text = out.getvalue()
        self.assertEqual([], script, seen)
        self.assertIn(f"undone: {self.ONE} is back in Doc/Technical", text)
        self.assertTrue((doc / "Technical" / self.ONE).is_file())
        self.assertFalse((doc / self.ONE).exists())
        self.assertFalse((doc / "Technical" / "Archive" / self.ONE).exists())

    def test_back_after_a_numbered_name_moves_the_right_file(self) -> None:
        """Added 2026-10-07 (archive rule). The archive already holds a file
        named like the copy, so the copy moves as "annual report1.pdf". Back
        must move that file back under its own name and leave the older
        file in the archive. Before the fix, back would have taken the
        older file out of the archive."""
        doc, answers = self.survey_with_twins()
        archive = doc / "Technical" / "Archive"
        archive.mkdir()
        (archive / self.ONE).write_bytes(b"%PDF-1.4 an invented older one")
        provider, _, config = self.live_stack(answers)
        doc_check._BLOCKS.clear()
        self.addCleanup(doc_check._BLOCKS.clear)
        script = ["no", "yes", "back"]
        seen: list[str] = []

        def typed(shown: str = "") -> str:
            seen.append(shown)
            return script.pop(0) if script else "no"

        out = io.StringIO()
        with redirect_stdout(out), \
             mock.patch.dict("os.environ", {doc_check.ENV_SCREEN: "blocks"}), \
             mock.patch("builtins.input", side_effect=typed):
            run_full.run_full(
                doc, None, self.contracts, "SEQ", "1970-01-01T00:00:00Z",
                live=False, config=config, provider=provider,
                decide_live=lambda result: run_full.screen_and_ask(
                    result, self.contracts, doc, ask=True, default=False,
                    out_dir=self.out, metadata_dir=self.metadata),
                out_dir=self.out, confirm_fn=typed,
                metadata_dir=self.metadata)
        text = out.getvalue()
        self.assertEqual([], script, seen)
        self.assertIn(f"archived {self.ONE} as annual report1.pdf", text)
        self.assertIn(f"undone: {self.ONE} is back in Doc/Technical", text)
        self.assertTrue((doc / "Technical" / self.ONE).is_file())
        self.assertFalse((archive / "annual report1.pdf").exists())
        self.assertEqual(b"%PDF-1.4 an invented older one",
                         (archive / self.ONE).read_bytes())

    def test_back_after_an_underscore_name_moves_the_right_file(self) -> None:
        """Added 2026-10-07 (archive digit). The name of the copy ends in a
        digit, so it moves as "annual report 2023_1.pdf". Back moves that
        file back under its own name and leaves the older file."""
        self.ONE = "annual report 2023.pdf"
        self.TWO = "annual report 2023 (1).pdf"
        numbered = "annual report 2023_1.pdf"
        doc, answers = self.survey_with_twins()
        archive = doc / "Technical" / "Archive"
        archive.mkdir()
        (archive / self.ONE).write_bytes(b"%PDF-1.4 an invented older one")
        provider, _, config = self.live_stack(answers)
        doc_check._BLOCKS.clear()
        self.addCleanup(doc_check._BLOCKS.clear)
        script = ["no", "yes", "back"]
        seen: list[str] = []

        def typed(shown: str = "") -> str:
            seen.append(shown)
            return script.pop(0) if script else "no"

        out = io.StringIO()
        with redirect_stdout(out), \
             mock.patch.dict("os.environ", {doc_check.ENV_SCREEN: "blocks"}), \
             mock.patch("builtins.input", side_effect=typed):
            run_full.run_full(
                doc, None, self.contracts, "SEQ", "1970-01-01T00:00:00Z",
                live=False, config=config, provider=provider,
                decide_live=lambda result: run_full.screen_and_ask(
                    result, self.contracts, doc, ask=True, default=False,
                    out_dir=self.out, metadata_dir=self.metadata),
                out_dir=self.out, confirm_fn=typed,
                metadata_dir=self.metadata)
        text = out.getvalue()
        self.assertEqual([], script, seen)
        self.assertIn(f"archived {self.ONE} as {numbered}", text)
        self.assertIn(f"undone: {self.ONE} is back in Doc/Technical", text)
        self.assertTrue((doc / "Technical" / self.ONE).is_file())
        self.assertFalse((archive / numbered).exists())
        self.assertEqual(b"%PDF-1.4 an invented older one",
                         (archive / self.ONE).read_bytes())


class TestThePromotionLeavesTheArchivesBehind(PromotionCase):
    """The Archive of each Doc subfolder stays in the master folder, and
    the promotion says nothing about it. A nested folder that is not an
    archive is still held and reported."""

    def test_the_archives_stay_and_the_filed_files_copy(self) -> None:
        for rel in ("Questionnaires/Archive/old_q.pdf",
                    "Technical/archive/old_annex.pdf",
                    "Archive/older.pdf"):
            path = self.doc / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"%PDF-1.4 retired")
        nested = self.doc / "Technical" / "nested"
        nested.mkdir()
        (nested / "inner.txt").write_text("nobody reviewed this")
        before = hash_tree(self.master)

        _, text, _ = self.run_session(["y"])

        copied = {p.relative_to(self.gld).as_posix()
                  for p in self.gld.rglob("*") if p.is_file()}
        self.assertEqual({"Doc/Questionnaires/GEO_2024_LFS_Q-Household.pdf",
                          f"Doc/Technical/{self.readme}"}, copied)
        self.assertNotIn("held, not copied: Questionnaires/Archive", text)
        self.assertNotIn("held, not copied: Technical/archive", text)
        self.assertIn("held, not copied: Technical/nested: a nested folder "
                      "was not reviewed by the doc check", text)
        self.assertEqual(before, hash_tree(self.master),
                         "the promotion is a copy; the master is unchanged")

    def test_the_manifest_holds_only_the_nested_folder(self) -> None:
        (self.doc / "Technical" / "Archive").mkdir()
        (self.doc / "Technical" / "Archive" / "old.pdf").write_bytes(b"x")
        (self.doc / "Questionnaires" / "nested").mkdir()
        manifest = doc_check.promotion_manifest(self.doc, self.gld, None)
        self.assertEqual([("Questionnaires/nested", "a nested folder was not "
                           "reviewed by the doc check")], manifest.held)
        self.assertEqual(sorted(["Questionnaires/GEO_2024_LFS_Q-Household.pdf",
                                 f"Technical/{self.readme}"]),
                         sorted(shown for _, _, shown in manifest.to_copy))


if __name__ == "__main__":
    unittest.main()
