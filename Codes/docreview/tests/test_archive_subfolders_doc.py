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
