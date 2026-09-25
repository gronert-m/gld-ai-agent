"""Tests for the multi-questionnaire dimension. No model, no network.

A survey often has several questionnaires, so the encoder keeps one
index per encoded document. These tests prove the storage layout, the
migration of a legacy single index, the per-document --replace-index,
the candidate offer and the --state readiness handoff.

CHANGED (2026-09-25, harmonization-2): the tests of the variable
agent's slugged lookups, the review loop's [p] key, the brief's
questionnaire list and the section tool schemas left this file. The
harmonization-2 branch removed that code.

Every survey, document and answer in here is invented; see
qindex_fixtures.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import qindex_fakes as fakes  # noqa: E402
import qindex_fixtures as fixtures  # noqa: E402
import question_index as qi  # noqa: E402

REPO = HERE.parent.parent.parent

SECOND_DOCUMENT_NAME = "QRV_2020_LFS_Q-Person.pdf"


def no_ask(prompt):
    raise AssertionError(f"the step asked without a person: {prompt!r}")


class TwoDocumentCase(unittest.TestCase):
    """One temporary survey with two questionnaire PDFs."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.survey = self.root / fixtures.SURVEY
        self.first = (self.survey / "Doc" / "Questionnaires"
                      / fixtures.DOCUMENT_NAME)
        self.second = (self.survey / "Doc" / "Questionnaires"
                       / SECOND_DOCUMENT_NAME)
        fixtures.build_pdf(self.first)
        fixtures.build_blank_pdf(self.second, 2)
        self.out_dir = self.survey / "Work" / qi.HARMONIZATION_DIRNAME
        self.first_slug = qi.slugify(fixtures.DOCUMENT_NAME)
        self.second_slug = qi.slugify(SECOND_DOCUMENT_NAME)
        self.index_dir = self.out_dir / qi.INDEX_DIRNAME

    def slug_path(self, slug: str) -> Path:
        return self.index_dir / f"{slug}.json"

    def encode_first(self):
        adapter = fakes.FakeAdapter(
            [fakes.FakeResult(fixtures.answer_all_pages())])
        return qi.run_step(self.survey, document=self.first,
                           encode_flag=True, adapter=adapter)

    def encode_second(self):
        empty = {"language": "English", "entries": []}
        adapter = fakes.FakeAdapter([fakes.FakeResult(empty)])
        return qi.run_step(self.survey, document=self.second,
                           encode_flag=True, adapter=adapter)

    def write_report(self, rows):
        table = (self.survey / "Work" / "harmonization-readiness"
                 / "docreview" / "review_table.csv")
        table.parent.mkdir(parents=True, exist_ok=True)
        lines = ["original_filename,proposed_filename,type"]
        lines += [",".join(row) for row in rows]
        table.write_text("\n".join(lines) + "\n", encoding="utf-8")


class TestTwoDocumentStorage(TwoDocumentCase):
    def test_each_document_gets_its_own_slug_file_and_the_manifest(self):
        first = self.encode_first()
        self.assertEqual("encoded", first["status"])
        saved = self.slug_path(self.first_slug).read_bytes()

        second = self.encode_second()
        self.assertEqual("encoded", second["status"])
        # The second encode never touches the first index.
        self.assertEqual(saved, self.slug_path(self.first_slug).read_bytes())
        self.assertTrue(self.slug_path(self.second_slug).is_file())

        manifest = json.loads((self.index_dir / qi.MANIFEST_NAME)
                              .read_text(encoding="utf-8"))
        rows = {row["slug"]: row for row in manifest["documents"]}
        self.assertEqual({self.first_slug, self.second_slug}, set(rows))
        first_row = rows[self.first_slug]
        self.assertIn(fixtures.DOCUMENT_NAME, first_row["source"])
        self.assertEqual(3, first_row["pages"])
        self.assertEqual(4, first_row["entries"])
        self.assertTrue(first_row["encoded_utc"])

    def test_the_loader_returns_one_index_per_slug(self):
        self.encode_first()
        self.encode_second()
        indexes = qi.load_indexes(self.survey)
        self.assertEqual({self.first_slug, self.second_slug}, set(indexes))
        self.assertEqual(4, len(indexes[self.first_slug]["entries"]))
        self.assertEqual(0, len(indexes[self.second_slug]["entries"]))

    def test_a_slug_collision_gets_a_numbered_suffix(self):
        self.encode_first()
        # A different document whose name slugs the same as the first.
        other = self.root / "elsewhere" / fixtures.DOCUMENT_NAME
        fixtures.build_blank_pdf(other, 1)
        self.assertEqual(f"{self.first_slug}-2",
                         qi.slug_for(self.out_dir, other))


class TestMigration(TwoDocumentCase):
    def to_legacy_layout(self):
        """Move the encoded slug file back to the legacy single path."""
        legacy = self.out_dir / qi.INDEX_NAME
        shutil.move(self.slug_path(self.first_slug), legacy)
        shutil.rmtree(self.index_dir)
        return legacy

    def test_a_legacy_index_moves_in_place_and_the_manifest_lists_it(self):
        self.encode_first()
        before = json.loads(self.slug_path(self.first_slug)
                            .read_text(encoding="utf-8"))
        legacy = self.to_legacy_layout()

        # The first run in the new layout does the migration; a rerun
        # over a complete index costs nothing.
        adapter = fakes.FakeAdapter([])
        result = qi.run_step(self.survey, document=self.first,
                             encode_flag=True, adapter=adapter, ask=no_ask)
        self.assertEqual("already_encoded", result["status"])
        self.assertEqual(0, adapter.calls)
        self.assertFalse(legacy.exists())
        after = json.loads(self.slug_path(self.first_slug)
                           .read_text(encoding="utf-8"))
        # No entry is lost: the count and a spot entry survive the move.
        self.assertEqual(len(before["entries"]), len(after["entries"]))
        by_id = {entry["id"]: entry for entry in after["entries"]}
        self.assertEqual("Age in completed years?", by_id["B4_q5"]["text"])
        manifest = json.loads((self.index_dir / qi.MANIFEST_NAME)
                              .read_text(encoding="utf-8"))
        self.assertEqual([self.first_slug],
                         [row["slug"] for row in manifest["documents"]])

    def test_the_loader_reads_a_legacy_file_without_moving_it(self):
        self.encode_first()
        legacy = self.to_legacy_layout()
        indexes = qi.load_indexes(self.survey)
        self.assertEqual([self.first_slug], sorted(indexes))
        self.assertEqual(4, len(indexes[self.first_slug]["entries"]))
        self.assertTrue(legacy.exists())


class TestReplacePerDocument(TwoDocumentCase):
    def test_replace_without_document_and_two_indexes_refuses(self):
        self.encode_first()
        self.encode_second()
        before = {path: path.read_bytes()
                  for path in self.index_dir.glob("*.json")}
        adapter = fakes.FakeAdapter([])
        result = qi.run_step(self.survey, encode_flag=True, adapter=adapter,
                             ask=no_ask, replace_index=True)
        self.assertEqual("needs_document", result["status"])
        self.assertIn("--replace-index needs --document", result["sentence"])
        self.assertIn("Nothing was archived", result["sentence"])
        self.assertEqual(0, adapter.calls)
        history = self.out_dir / qi.ENCODE_DIRNAME / "history"
        self.assertFalse(history.exists())
        for path, held in before.items():
            self.assertEqual(held, path.read_bytes())

    def test_the_cli_exits_1_on_that_refusal(self):
        # The refusal must reach the command line as exit 1. The run is
        # in-process with a stub wb_auth, so no auth path is touched.
        import types
        from unittest import mock

        self.encode_first()
        self.encode_second()
        stub = types.ModuleType("wb_auth")
        stub.team_name = lambda: "stub-team"
        stub.NO_TEAM_SENTENCE = "no team"
        screen = io.StringIO()
        argv = ["question_index.py", str(self.survey),
                "--replace-index", "--encode"]
        with mock.patch.dict(sys.modules, {"wb_auth": stub}), \
                mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(screen):
            with self.assertRaises(SystemExit) as caught:
                qi.main()
        self.assertEqual(1, caught.exception.code)
        self.assertIn("--replace-index needs --document",
                      screen.getvalue())

    def test_replace_with_document_archives_and_reencodes_only_it(self):
        self.encode_first()
        self.encode_second()
        first_bytes = self.slug_path(self.first_slug).read_bytes()
        self.second.write_bytes(self.second.read_bytes() + b"\n% revised\n")
        empty = {"language": "English", "entries": []}
        result = qi.run_step(self.survey, document=self.second,
                             encode_flag=True,
                             adapter=fakes.FakeAdapter(
                                 [fakes.FakeResult(empty)]),
                             replace_index=True)
        self.assertEqual("encoded", result["status"])
        history = list((self.out_dir / qi.ENCODE_DIRNAME
                        / "history").glob("*.json"))
        self.assertEqual(1, len(history))
        self.assertIn(self.second_slug, history[0].name)
        self.assertEqual(first_bytes,
                         self.slug_path(self.first_slug).read_bytes())


class TestTheCandidateOffer(TwoDocumentCase):
    def test_the_offer_marks_an_already_encoded_document(self):
        self.encode_first()
        self.write_report([
            ("a.pdf", fixtures.DOCUMENT_NAME, "questionnaire"),
            ("b.pdf", SECOND_DOCUMENT_NAME, "questionnaire"),
        ])
        empty = {"language": "English", "entries": []}
        adapter = fakes.FakeAdapter([fakes.FakeResult(empty)])
        answers = iter(["2", "yes"])
        screen = io.StringIO()
        with contextlib.redirect_stdout(screen):
            result = qi.run_step(
                self.survey, encode_flag=None, adapter=adapter,
                ask=lambda prompt: next(answers))
        self.assertEqual("encoded", result["status"])
        text = screen.getvalue()
        # CHANGED (2026-09-25): the list of the mock (section 18) puts
        # two spaces after the number, with no period.
        self.assertIn("doc-review filed these questionnaires:", text)
        self.assertIn(f"1  {fixtures.DOCUMENT_NAME} (encoded)", text)
        self.assertIn(f"2  {SECOND_DOCUMENT_NAME}\n", text)


class TestEncodedState(TwoDocumentCase):
    def state_cli(self):
        return subprocess.run(
            [sys.executable,
             str(REPO / "Codes" / "questionnaire_index" / "question_index.py"),
             str(self.survey), "--state"],
            capture_output=True, text=True, check=False,
            env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"})

    def test_pending_and_ready_paths_with_exit_codes(self):
        self.write_report([
            ("a.pdf", fixtures.DOCUMENT_NAME, "questionnaire"),
            ("b.pdf", SECOND_DOCUMENT_NAME, "questionnaire"),
        ])
        self.encode_first()
        state = qi.encoded_state(self.survey)
        self.assertEqual([fixtures.DOCUMENT_NAME, SECOND_DOCUMENT_NAME],
                         state["filed"])
        self.assertEqual([self.first_slug], state["encoded"])
        self.assertEqual([SECOND_DOCUMENT_NAME], state["pending"])

        pending = self.state_cli()
        self.assertEqual(1, pending.returncode, pending.stderr)
        self.assertIn(f"{fixtures.DOCUMENT_NAME}: encoded", pending.stdout)
        self.assertIn(f"{SECOND_DOCUMENT_NAME}: pending", pending.stdout)
        # CHANGED (2026-09-25): plain words with no internal name
        # ("index"), and the count of all filed questionnaires.
        self.assertIn("Not ready: 1 of 2 filed questionnaires is not "
                      "encoded yet.", pending.stdout)

        self.encode_second()
        state = qi.encoded_state(self.survey)
        self.assertEqual([], state["pending"])
        ready = self.state_cli()
        self.assertEqual(0, ready.returncode, ready.stderr)
        # CHANGED (2026-09-25): the new words of the pending line.
        self.assertNotIn("Not ready", ready.stdout)

    def test_a_partial_index_still_counts_as_pending(self):
        self.write_report([
            ("a.pdf", fixtures.DOCUMENT_NAME, "questionnaire"),
        ])
        adapter = fakes.FakeAdapter([
            fakes.FakeResult(fixtures.answer_pages_1_2()),
            RuntimeError("the gateway timed out"),
        ])
        qi.run_step(self.survey, document=self.first, encode_flag=True,
                    adapter=adapter, per_call=2)
        state = qi.encoded_state(self.survey)
        self.assertEqual([fixtures.DOCUMENT_NAME], state["pending"])
        self.assertEqual([], state["encoded"])


if __name__ == "__main__":
    unittest.main()
