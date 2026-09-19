"""Offline tests for five conversion fixes in the chat verbs.

C2 and C7: apply_proposed_action says the archive_failed partial outcome.
C3: convert_document treats a closed stdin as a recorded no.
C6: the system-prompt sentence names every format the tool converts.
C10: the original archives into the Doc root's archive, never a nested one.
C11: the archive-name-taken refusal runs before the typed yes and is
recorded.

Every test runs without a real converter. A stub creates the target file
and reports success, so the tests prove the chat behavior, not LibreOffice.
"""
from __future__ import annotations

import contextlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_chat as rc
import survey_tools
from survey_tools import SurveyTools


def stub_convert(source, target, converter):
    """A converter that always succeeds: it writes the target file."""
    target.write_text("a converted copy")
    return ""


@contextlib.contextmanager
def stubbed_converter():
    """The doc_check module with a converter that always succeeds.

    Both the verb and execute_plan read converter_for and convert_one
    from the same module object, so one patch covers both call sites.
    """
    dc = survey_tools._load_doc_check()
    assert dc is not None, "the docreview half of the repo is missing"
    with mock.patch.object(dc, "converter_for",
                           return_value=("stubconv", None)), \
         mock.patch.object(dc, "convert_one", new=stub_convert):
        yield dc


class ConversionCase(unittest.TestCase):
    """One survey with a Doc folder, a metadata folder and a docs folder."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.root = base / "GEO_2024_LFS_V01_M"
        self.doc = self.root / "Doc"
        self.doc.mkdir(parents=True)
        self.meta = base / "meta"
        self.meta.mkdir()
        self.docs = base / "docreview"
        self.docs.mkdir()
        self.source = self.doc / "report.rtf"
        # A damaged .rtf: it has no {\rtf header, so it rates corrupted.
        # The doc check offers a conversion only for a file it cannot read,
        # and since 2026-09-17 a valid .rtf reads.
        self.source.write_text("A labour force report, saved with a broken RTF header.")
        self.tools = SurveyTools(self.root, metadata_dir=self.meta,
                                 docs_dir=self.docs)

    def write_convert_plan(self) -> None:
        (self.docs / "proposed_actions.json").write_text(json.dumps({
            "survey": "GEO_2024_LFS", "state": "REVIEW",
            "actions": [{
                "n": 1, "kind": "convert", "file": "report.rtf",
                "target": "report.docx",
                "sentence": "Convert report.rtf into report.docx. The "
                            "original moves to Doc/Archive."}]}))

    def entries(self):
        path = self.meta / "doc_log.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line
                in path.read_text().splitlines() if "kind" in line]


class TestApplyActionSaysThePartialOutcome(ConversionCase):
    """C2 and C7: when the convert lands but the original cannot move to
    Doc/Archive, the done line must say so and say why. run_full already
    reports this partial outcome; the chat must not hide it."""

    def test_the_done_line_says_the_archive_failure(self) -> None:
        self.write_convert_plan()
        archive = self.doc / "Archive"
        archive.mkdir()
        (archive / "report.rtf").write_text("an older one")
        with stubbed_converter():
            out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("done: report.rtf", out)
        self.assertIn("could not move to Doc/Archive", out)
        self.assertIn("already exists", out)
        self.assertTrue((self.doc / "report.docx").is_file(),
                        "the conversion itself landed")
        self.assertTrue(self.source.is_file(),
                        "the original still sits beside the new copy")
        self.assertEqual("an older one", (archive / "report.rtf").read_text(),
                         "nothing overwrote the older archived copy")

    def test_a_clean_apply_keeps_the_plain_done_line(self) -> None:
        """The other direction: the warning never fires on a clean run."""
        self.write_convert_plan()
        with stubbed_converter():
            out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("done: report.rtf", out)
        self.assertIn("Run doc-check again", out)
        self.assertNotIn("could not move", out)
        self.assertTrue((self.doc / "Archive" / "report.rtf").is_file())
        self.assertTrue((self.doc / "report.docx").is_file())

    def test_convert_document_says_its_own_archive_failure(self) -> None:
        """The direct verb also says the partial outcome. A plain file
        named Archive makes the mkdir fail after the conversion."""
        (self.doc / "Archive").write_text("a file, not a folder")
        with stubbed_converter():
            out = self.tools.convert_document("Doc/report.rtf",
                                              confirm=lambda _: "yes")
        self.assertIn("converted", out)
        self.assertIn("could not be archived", out)
        self.assertTrue(self.source.is_file(),
                        "the original still sits beside the new copy")
        kinds = [e["kind"] for e in self.entries()]
        self.assertIn("not_archived", kinds)


class TestAClosedStdinIsARecordedNo(ConversionCase):
    """C3: EOFError at the prompt is a no, and the no is recorded, the
    same rule the sibling verbs promote_doc and run_doc_check follow."""

    def test_eof_at_the_prompt_is_a_recorded_no(self) -> None:
        def eof(_prompt: str) -> str:
            raise EOFError

        out = self.tools.convert_document("Doc/report.rtf", confirm=eof)
        self.assertIn("did not confirm", out)
        self.assertTrue(self.source.is_file())
        self.assertFalse((self.doc / "report.docx").exists())
        self.assertFalse((self.doc / "Archive").exists())
        declines = [e for e in self.entries() if e["kind"] == "consent"]
        self.assertEqual(1, len(declines))
        self.assertEqual("declined", declines[0]["outcome"])
        self.assertIn("convert Doc/report.rtf", declines[0]["question"])

    def test_a_typed_yes_still_converts(self) -> None:
        """The other direction: the guard does not block a real yes."""
        with stubbed_converter():
            out = self.tools.convert_document("Doc/report.rtf",
                                              confirm=lambda _: "yes")
        self.assertIn("converted", out)
        self.assertTrue((self.doc / "report.docx").is_file())
        self.assertTrue((self.doc / "Archive" / "report.rtf").is_file())


class TestThePromptSentenceNamesEveryFormat(unittest.TestCase):
    """C6: the system-prompt sentence must cover the same formats the
    tool schema and doc_check.CONVERTIBLE cover."""

    def test_the_addendum_names_every_convertible_source(self) -> None:
        dc = survey_tools._load_doc_check()
        self.assertIsNotNone(dc)
        for suffix in dc.CONVERTIBLE:
            self.assertIn(suffix, rc.SURVEY_ADDENDUM, suffix)

    def test_the_addendum_names_the_three_conversions(self) -> None:
        self.assertIn(".docx", rc.SURVEY_ADDENDUM)
        self.assertIn(".xlsx", rc.SURVEY_ADDENDUM)
        self.assertIn("PDF", rc.SURVEY_ADDENDUM)

    def test_the_addendum_still_promises_the_archive_move(self) -> None:
        """The other direction: the wider sentence drops nothing."""
        self.assertIn("convert_document", rc.SURVEY_ADDENDUM)
        self.assertIn("original into Doc/Archive", rc.SURVEY_ADDENDUM)


class TestTheArchiveIsTheDocRootsArchive(ConversionCase):
    """C10: the original always archives into the Doc root's archive.
    A nested archive inside Questionnaires or Technical is off-contract
    and the promotion holds it forever."""

    def convert_inside(self, folder: str) -> str:
        nested = self.doc / folder
        nested.mkdir()
        source = nested / "q.rtf"
        source.write_text(r"{\rtf1\ansi A nested document.}")
        with stubbed_converter():
            return self.tools.convert_document(f"Doc/{folder}/q.rtf",
                                               confirm=lambda _: "yes")

    def test_a_questionnaires_source_archives_at_the_doc_root(self) -> None:
        out = self.convert_inside("Questionnaires")
        self.assertIn("Doc/Archive/q.rtf", out)
        self.assertTrue((self.doc / "Archive" / "q.rtf").is_file())
        self.assertFalse((self.doc / "Questionnaires" / "Archive").exists(),
                         "a nested archive must never be created")
        self.assertTrue((self.doc / "Questionnaires" / "q.docx").is_file(),
                        "the readable copy stays beside the source")

    def test_a_technical_source_archives_at_the_doc_root(self) -> None:
        out = self.convert_inside("Technical")
        self.assertIn("Doc/Archive/q.rtf", out)
        self.assertTrue((self.doc / "Archive" / "q.rtf").is_file())
        self.assertFalse((self.doc / "Technical" / "Archive").exists())

    def test_a_top_of_doc_source_archives_as_before(self) -> None:
        """The other direction: the walk changes nothing at the top."""
        with stubbed_converter():
            out = self.tools.convert_document("Doc/report.rtf",
                                              confirm=lambda _: "yes")
        self.assertIn("Doc/Archive/report.rtf", out)
        self.assertTrue((self.doc / "Archive" / "report.rtf").is_file())

    def test_a_nested_source_hits_the_doc_root_collision(self) -> None:
        """The name check runs against the Doc root's archive too."""
        archive = self.doc / "Archive"
        archive.mkdir()
        (archive / "q.rtf").write_text("an older one")
        out = self.convert_inside("Questionnaires")
        self.assertIn("refusing", out)
        self.assertIn("already exists", out)
        self.assertTrue((self.doc / "Questionnaires" / "q.rtf").is_file())
        self.assertFalse((self.doc / "Questionnaires" / "Archive").exists())


class TestTheNameTakenRefusalComesBeforeTheYes(ConversionCase):
    """C11: everything refusable is refused before it is asked, and the
    refusal leaves a record. A typed yes is never spent on a conversion
    that cannot happen."""

    def setUp(self) -> None:
        super().setUp()
        archive = self.doc / "Archive"
        archive.mkdir()
        (archive / "report.rtf").write_text("an older one")

    def test_the_refusal_spends_no_yes(self) -> None:
        asked = []

        def yes(prompt: str) -> str:
            asked.append(prompt)
            return "yes"

        with stubbed_converter():
            out = self.tools.convert_document("Doc/report.rtf", confirm=yes)
        self.assertIn("refusing", out)
        self.assertIn("already exists", out)
        self.assertEqual([], asked, "the yes was asked before the refusal")
        self.assertTrue(self.source.is_file())
        self.assertFalse((self.doc / "report.docx").exists())

    def test_the_refusal_is_recorded(self) -> None:
        with stubbed_converter():
            self.tools.convert_document("Doc/report.rtf",
                                        confirm=lambda _: "yes")
        refused = [e for e in self.entries()
                   if e["kind"] == "not_converted"]
        self.assertEqual(1, len(refused))
        self.assertEqual("refused", refused[0]["outcome"])
        self.assertEqual("report.rtf", refused[0]["file"])
        self.assertIn("already exists", refused[0]["why"])

    def test_a_free_name_still_asks_and_converts(self) -> None:
        """The other direction: the moved check refuses only the
        collision, never a clean conversion."""
        (self.doc / "Archive" / "report.rtf").unlink()
        asked = []

        def yes(prompt: str) -> str:
            asked.append(prompt)
            return "yes"

        with stubbed_converter():
            out = self.tools.convert_document("Doc/report.rtf", confirm=yes)
        self.assertIn("converted", out)
        self.assertEqual(1, len(asked))
        self.assertTrue((self.doc / "Archive" / "report.rtf").is_file())


if __name__ == "__main__":
    unittest.main()
