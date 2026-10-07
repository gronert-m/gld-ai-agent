#!/usr/bin/env python3
"""Tests for the conversion fixes C1, C4, C5, C9 and C12.

The contracts under test:

  * C1: the final move into place never raises out of convert_one. A
    held destination comes back as the plain locked-file sentence, any
    other OSError comes back as its own text, a half-written target is
    removed, and execute_plan runs the rest of the plan with the
    not_converted record written.
  * C4: a zero exit from textutil or soffice is not proof of a real
    product. The output must carry the signature of the target type
    (PK for .docx and .xlsx, %PDF for .pdf). The Office routes are
    exempt, because the owning application refuses input it cannot
    open.
  * C5: execute_plan re-proves a convert pair against the pipeline's
    own offer list at act time. A crafted target suffix from an edited
    proposed_actions.json is refused before any converter runs.
  * C9: a convertible source whose readable conversion product already
    sits beside it gets an archive offer in the plan, so a stranded
    original has a path back on the next run. The offer's marker is
    re-proven at act time.
  * CHANGED (2026-10-06, archive rule): every archive move went to
    Doc/Archive. The owner, 2026-10-04: "It should not create the Archive
    in Data or Doc top folders", and the owner chose "Doc/Technical/Archive"
    for a document whose folder is not known. The moves of this file go to
    Doc/Technical/Archive.
  * C12: the to_archive move that creates Doc/Technical/Archive records
    folder_created, and a move into an existing folder does not.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import doc_check  # noqa: E402
import readability  # noqa: E402

# A payload that carries the zip signature the .docx check wants. The
# tests that need a product which really opens build one with
# python-docx instead.
PK_PAYLOAD = b"PK\x03\x04 a fake zip body for the signature check\n"


class RecordingLog:
    """Collects (kind, fields) pairs the way RunLog.record would."""

    def __init__(self):
        self.records = []

    def record(self, kind, **fields):
        self.records.append((kind, fields))

    def kinds(self):
        return [kind for kind, _ in self.records]


class ConvertCase(unittest.TestCase):
    """One temp Doc folder and one stub converter per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.doc = self.base / "Doc"
        self.doc.mkdir()
        self.log = RecordingLog()

    def stub_converter(self, payload: bytes) -> tuple[str, str]:
        """A fake textutil: a shell script that writes ``payload`` to
        the -output path. The real argument order is [-convert, ext,
        -output, staged, source], so the staged path is $4."""
        payload_file = self.base / "payload.bin"
        payload_file.write_bytes(payload)
        stub = self.base / "fake_textutil.sh"
        stub.write_text(f'#!/bin/sh\ncat "{payload_file}" > "$4"\n')
        stub.chmod(0o755)
        return ("textutil", str(stub))

    def readable_docx(self, name: str) -> Path:
        """A real .docx with a text layer, so readability.rate says
        machine_readable."""
        import docx as docx_mod  # noqa: PLC0415

        target = self.doc / name
        document = docx_mod.Document()
        document.add_paragraph("Industry codes for the survey round.")
        document.save(str(target))
        self.assertEqual("machine_readable", readability.rate(target))
        return target


class TestTheFinalMoveIsGuarded(ConvertCase):
    """C1: a fault in the move into place is a problem string, never a
    raise, and never a partial file at the promised name."""

    def test_a_held_destination_returns_the_locked_file_sentence(self):
        source = self.doc / "report.doc"
        source.write_bytes(b"old word bytes")
        target = self.doc / "report.docx"
        with mock.patch.object(doc_check.shutil, "move",
                               side_effect=PermissionError(13, "denied")):
            problem = doc_check.convert_one(
                source, target, self.stub_converter(PK_PAYLOAD))
        self.assertIn("Close it", problem)
        self.assertIn("say yes again", problem)
        self.assertFalse(target.exists(),
                         "nothing may sit at the promised name")
        self.assertTrue(source.is_file(), "the original is never touched")

    def test_a_fault_mid_move_removes_the_partial_target(self):
        source = self.doc / "report.doc"
        source.write_bytes(b"old word bytes")
        target = self.doc / "report.docx"

        def move(src, dst, *args, **kwargs):
            # The cross-device fallback inside shutil.move copies, and
            # a fault mid-copy leaves a partial file at the target.
            Path(dst).write_bytes(b"PK\x03 a partial copy")
            raise OSError("copy failed halfway")

        with mock.patch.object(doc_check.shutil, "move", move):
            problem = doc_check.convert_one(
                source, target, self.stub_converter(PK_PAYLOAD))
        self.assertEqual("copy failed halfway", problem)
        self.assertFalse(target.exists(),
                         "the partial file must be removed")

    def test_one_stuck_move_does_not_stop_the_rest_of_the_plan(self):
        (self.doc / "a.doc").write_bytes(b"first old word file")
        (self.doc / "b.doc").write_bytes(b"second old word file")
        plan = [
            {"kind": "convert", "file": "a.doc", "target": "a.docx",
             "sentence": "x"},
            {"kind": "convert", "file": "b.doc", "target": "b.docx",
             "sentence": "x"},
        ]
        converter = self.stub_converter(PK_PAYLOAD)
        real_move = shutil.move

        def move(src, dst, *args, **kwargs):
            if str(dst).endswith("a.docx"):
                raise PermissionError(13, "denied")
            return real_move(src, dst, *args, **kwargs)

        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: converter), \
                mock.patch.object(doc_check.shutil, "move", move):
            outcome = doc_check.execute_plan(plan, self.doc, self.log)

        self.assertEqual(1, len(outcome["failed"]))
        self.assertEqual("a.doc", outcome["failed"][0][0])
        self.assertIn("Close it", outcome["failed"][0][1])
        self.assertEqual(["b.doc"], outcome["converted"])
        self.assertEqual(["b.doc"], outcome["archived"])
        # The exact record order: the stuck step leaves its
        # not_converted twin, and the second step still runs whole.
        self.assertEqual(["not_converted", "converted",
                          "folder_created", "archived"],
                         self.log.kinds())
        self.assertTrue((self.doc / "a.doc").is_file())
        self.assertFalse((self.doc / "a.docx").exists())
        self.assertTrue((self.doc / "b.docx").is_file())

    def test_a_normal_convert_still_lands(self):
        """The other direction: the guard does not block correct work."""
        (self.doc / "report.doc").write_bytes(b"old word bytes")
        step = {"kind": "convert", "file": "report.doc",
                "target": "report.docx", "sentence": "x"}
        converter = self.stub_converter(PK_PAYLOAD)
        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: converter):
            outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["report.doc"], outcome["converted"])
        self.assertEqual(PK_PAYLOAD,
                         (self.doc / "report.docx").read_bytes())
        # CHANGED (2026-10-06, archive rule): the original went to
        # Doc/Archive. The owner chose "Doc/Technical/Archive".
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "report.doc").is_file())


class TestTheOutputSignature(ConvertCase):
    """C4: a zero exit with wrong bytes is an honest failure, and only
    on the transcoding routes."""

    def test_junk_docx_output_is_refused_and_names_the_likely_cause(self):
        source = self.doc / "report.doc"
        source.write_bytes(b"these bytes are not an OLE2 word file")
        target = self.doc / "report.docx"
        problem = doc_check.convert_one(
            source, target,
            self.stub_converter(b"mojibake text, not a zip"))
        self.assertIn("PK", problem)
        self.assertIn(".docx", problem)
        self.assertIn("report.doc", problem,
                      "the message names the likely cause")
        self.assertFalse(target.exists(),
                         "a wrong product never lands at the target")

    def test_a_pdf_product_must_start_with_the_pdf_signature(self):
        source = self.doc / "deck.ppt"
        source.write_bytes(b"old slides")
        target = self.doc / "deck.pdf"
        problem = doc_check.convert_one(
            source, target, self.stub_converter(b"not a pdf at all"))
        self.assertIn("%PDF", problem)
        self.assertFalse(target.exists())

    def test_a_real_signature_passes(self):
        """The other direction: good output converts as before."""
        source = self.doc / "deck.ppt"
        source.write_bytes(b"old slides")
        target = self.doc / "deck.pdf"
        problem = doc_check.convert_one(
            source, target,
            self.stub_converter(b"%PDF-1.4\na fake pdf body\n"))
        self.assertEqual("", problem)
        self.assertTrue(target.is_file())

    def test_the_office_routes_stay_exempt(self):
        """The owning application refuses input it cannot open, so a
        zero exit there already proves the input. The existing suite
        fakes these routes with plain bytes, and that stays valid."""
        source = self.doc / "book.xls"
        source.write_bytes(b"old excel bytes")
        target = self.doc / "book.xlsx"

        def fake_run(cmd, capture_output, text, timeout):
            Path(cmd[3]).write_bytes(b"xlsx bytes")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(doc_check.subprocess, "run", fake_run):
            problem = doc_check.convert_one(
                source, target, ("office_python", sys.executable))
        self.assertEqual("", problem)
        self.assertEqual(b"xlsx bytes", target.read_bytes())


class TestTheConvertPairGate(ConvertCase):
    """C5: execute_plan honors only the pipeline's own convert pairs."""

    def test_a_crafted_target_suffix_is_refused_before_any_converter(self):
        (self.doc / "report.doc").write_bytes(b"old word bytes")
        step = {"kind": "convert", "file": "report.doc",
                "target": "report.txt", "sentence": "x"}
        converter = self.stub_converter(PK_PAYLOAD)
        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: converter):
            outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual(1, len(outcome["failed"]))
        self.assertIn("not a conversion this pipeline offers",
                      outcome["failed"][0][1])
        self.assertEqual(["not_converted"], self.log.kinds())
        self.assertFalse((self.doc / "report.txt").exists())
        self.assertFalse((self.doc / "report.docx").exists())
        self.assertTrue((self.doc / "report.doc").is_file())

    def test_the_issued_target_still_passes_the_gate(self):
        """The other direction: the gate does not block the pair the
        planner itself issues."""
        (self.doc / "report.doc").write_bytes(b"old word bytes")
        step = {"kind": "convert", "file": "report.doc",
                "target": "report.docx", "sentence": "x"}
        converter = self.stub_converter(PK_PAYLOAD)
        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: converter):
            outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["report.doc"], outcome["converted"])
        self.assertTrue((self.doc / "report.docx").is_file())


class TestTheStrandedOriginalOffer(ConvertCase):
    """C9: a finished conversion's leftover original gets a path back."""

    def test_a_stranded_original_gets_the_archive_offer(self):
        (self.doc / "report.doc").write_bytes(b"old word bytes")
        self.readable_docx("report.docx")
        plan = doc_check.action_plan([], {}, self.doc)
        self.assertEqual([], [s for s in plan if s["kind"] == "convert"],
                         "the convert offer stays suppressed")
        offers = [s for s in plan if s.get("already_converted")]
        self.assertEqual(1, len(offers))
        step = offers[0]
        self.assertEqual("archive_duplicate", step["kind"])
        self.assertEqual("report.doc", step["file"])
        self.assertEqual("report.docx", step["duplicate_of"])
        self.assertIn("already converted", step["sentence"])

        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["report.doc"], outcome["archived"])
        # CHANGED (2026-10-06, archive rule): the original went to
        # Doc/Archive. The owner chose "Doc/Technical/Archive".
        self.assertEqual("Technical", step["archive_folder"])
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "report.doc").is_file())
        self.assertTrue((self.doc / "report.docx").is_file(),
                        "the readable product stays at the top of Doc")

    def test_a_bad_product_blocks_the_offer(self):
        """The other direction: a target that does not read keeps the
        original in place, because it could be the only real content."""
        (self.doc / "report.doc").write_bytes(b"old word bytes")
        (self.doc / "report.docx").write_bytes(b"not a real docx")
        self.assertEqual([], doc_check.stranded_originals(self.doc))
        plan = doc_check.action_plan([], {}, self.doc)
        self.assertEqual([], plan)

    def test_a_source_that_reads_gets_no_offer(self):
        """The other direction: a live readable original beside an
        unrelated sibling is never offered for the archive."""
        (self.doc / "book.xls").write_bytes(b"a healthy workbook")
        (self.doc / "book.xlsx").write_bytes(PK_PAYLOAD)
        with mock.patch.object(readability, "rate",
                               lambda path: "machine_readable"):
            self.assertEqual([], doc_check.stranded_originals(self.doc))

    def test_a_tampered_marker_is_reproven_at_act_time(self):
        (self.doc / "live.doc").write_bytes(b"a live original")
        (self.doc / "other.docx").write_bytes(PK_PAYLOAD)
        step = {"kind": "archive_duplicate", "file": "live.doc",
                "duplicate_of": "other.docx",
                "already_converted": True, "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual(1, len(outcome["failed"]))
        self.assertIn("not the conversion this pipeline issues",
                      outcome["failed"][0][1])
        self.assertEqual(["not_archived"], self.log.kinds())
        self.assertTrue((self.doc / "live.doc").is_file(),
                        "nothing moved")


class TestTheArchiveFolderRecord(ConvertCase):
    """C12: the move that creates the archive records the folder.

    CHANGED (2026-10-06, archive rule): the folder was Doc/Archive. The
    owner chose "Doc/Technical/Archive"."""

    def test_the_first_move_records_folder_created(self):
        (self.doc / "notes.pdf").write_bytes(b"%PDF-1.4 old year")
        step = {"kind": "archive_file", "file": "notes.pdf",
                "why": "the year does not match", "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["folder_created", "archived"], self.log.kinds())
        folder = self.log.records[0][1]
        self.assertEqual(f"Doc/Technical/{doc_check.ARCHIVE_DIRNAME}",
                         folder["path"])
        self.assertEqual("person", folder["actor"])

    def test_an_existing_folder_adds_no_record(self):
        """The other direction: an archive folder that is already there
        appears in no new record."""
        (self.doc / "Technical" / doc_check.ARCHIVE_DIRNAME).mkdir(parents=True)
        (self.doc / "notes.pdf").write_bytes(b"%PDF-1.4 old year")
        step = {"kind": "archive_file", "file": "notes.pdf",
                "why": "the year does not match", "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["archived"], self.log.kinds())


if __name__ == "__main__":
    unittest.main()
