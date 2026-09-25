"""Tests for the multi-questionnaire dimension. No model, no network.

A survey often has several questionnaires, so the block keeps one
index per encoded document. These tests prove the storage layout, the
migration of a legacy single index, the per-document --replace-index,
the readiness handoff, the slugged lookups of the variable agent, the
[p] key's document resolution, and the brief's questionnaire list.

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
             str(REPO / "Codes" / "harmonization" / "question_index.py"),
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


# ---------------------------------------------------------------------------
# the variable agent's slugged lookups
# ---------------------------------------------------------------------------


class _StubReader:
    def columns(self, name):
        raise FileNotFoundError(name)

    def value_labels(self, name):
        return {}

    def frame(self, name):
        raise FileNotFoundError(name)


class SessionCase(TwoDocumentCase):
    def make_session(self, indexes):
        import variable_agent as va

        brief = {"variable": "age", "survey": fixtures.SURVEY, "blocks": []}
        return va.VariableSession(brief, _StubReader(),
                                  question_index=indexes)

    def two_indexes(self):
        """Two encoded indexes with one shared question id, Q1."""
        self.encode_first()
        first = json.loads(self.slug_path(self.first_slug)
                           .read_text(encoding="utf-8"))
        shared = dict(fixtures.entry_q5())
        shared["id"] = "Q1"
        first["entries"] = list(first["entries"]) + [shared]

        second = {
            "survey": fixtures.SURVEY,
            "document": str(self.second),
            "source_fingerprint": qi.source_fingerprint(self.second),
            "language": "English", "pages": 2,
            "entries": [
                {**fixtures.entry_q5(), "id": "Q1",
                 "text": "Age of the person?"},
                {**fixtures.entry_q6(), "id": "P_q2"},
            ],
            "unread_pages": [], "doubtful": 0,
        }
        return {self.first_slug: first, self.second_slug: second}


class TestReadQuestion(SessionCase):
    def test_a_slugged_id_answers_from_that_document(self):
        session = self.make_session(self.two_indexes())
        answer = json.loads(session.read_question(
            f"{self.second_slug}:Q1"))
        self.assertEqual("Age of the person?", answer["text"])
        self.assertEqual(self.second_slug, answer["document"])

    def test_a_bare_unique_id_still_resolves(self):
        session = self.make_session(self.two_indexes())
        answer = json.loads(session.read_question("P_q2"))
        self.assertEqual("P_q2", answer["id"])
        self.assertEqual(self.second_slug, answer["document"])

    def test_a_bare_ambiguous_id_returns_the_candidates(self):
        session = self.make_session(self.two_indexes())
        answer = json.loads(session.read_question("Q1"))
        self.assertEqual("Q1", answer["ambiguous"])
        self.assertEqual({f"{self.first_slug}:Q1",
                          f"{self.second_slug}:Q1"},
                         set(answer["candidates"]))
        self.assertNotIn("text", answer)

    def test_a_single_document_answer_stays_as_before(self):
        indexes = self.two_indexes()
        session = self.make_session({self.first_slug:
                                     indexes[self.first_slug]})
        answer = json.loads(session.read_question("B4_q5"))
        self.assertEqual("B4_q5", answer["id"])
        self.assertNotIn("document", answer)


class TestReadPage(SessionCase):
    def test_a_slugged_page_reads_that_document(self):
        session = self.make_session(self.two_indexes())
        result = session.read_page(1, self.second_slug)
        self.assertEqual(SECOND_DOCUMENT_NAME,
                         json.loads(str(result))["document"])

    def test_without_a_slug_several_documents_refuse(self):
        session = self.make_session(self.two_indexes())
        answer = session.read_page(1)
        self.assertIn("2 questionnaires are encoded", answer)
        self.assertIn("name the document", answer)

    def test_one_document_needs_no_slug(self):
        indexes = self.two_indexes()
        session = self.make_session({self.first_slug:
                                     indexes[self.first_slug]})
        result = session.read_page(1)
        self.assertEqual(fixtures.DOCUMENT_NAME,
                         json.loads(str(result))["document"])

    def test_an_unknown_slug_is_refused_with_the_known_ones(self):
        session = self.make_session(self.two_indexes())
        answer = session.read_page(1, "no-such-document")
        self.assertIn("is not encoded", answer)
        self.assertIn(self.first_slug, answer)


# ---------------------------------------------------------------------------
# the review loop's [p] key
# ---------------------------------------------------------------------------


class PageKeyCase(TwoDocumentCase):
    def setUp(self):
        super().setUp()
        import simulate

        self.review = simulate._import_by_path(
            "harmonization_review", HERE.parent / "review.py")
        self.cards_dir = self.out_dir / "cards"
        self.cards_dir.mkdir(parents=True, exist_ok=True)

    def make_loop(self, opener):
        self.lines: list[str] = []
        return self.review.ReviewLoop(
            self.survey, cards_dir=self.cards_dir, opener=opener,
            say=self.lines.append, actor="the reviewer", legend={})

    @staticmethod
    def card_with_question(question):
        return {"variable": "age", "section": "demography",
                "mapping": {"sources": [{"variable": "age_raw",
                                         "question": question}]}}

    def test_a_sourced_slug_opens_the_right_documents_page(self):
        self.encode_first()
        self.encode_second()
        opened: list[Path] = []
        loop = self.make_loop(opened.append)
        loop._open_page(self.card_with_question(
            {"id": "B4_q5", "page": 1, "document": self.first_slug}))
        self.assertEqual(1, len(opened))
        self.assertEqual(f"{self.first_slug}-page-001.pdf", opened[0].name)
        self.assertTrue(opened[0].read_bytes().startswith(b"%PDF"))

    def test_a_slug_prefixed_id_also_names_the_document(self):
        self.encode_first()
        self.encode_second()
        opened: list[Path] = []
        loop = self.make_loop(opened.append)
        loop._open_page(self.card_with_question(
            {"id": f"{self.second_slug}:P_q1", "page": 1}))
        self.assertEqual(f"{self.second_slug}-page-001.pdf",
                         opened[0].name)

    def test_an_old_card_falls_back_to_the_single_document(self):
        self.encode_first()
        opened: list[Path] = []
        loop = self.make_loop(opened.append)
        loop._open_page(self.card_with_question({"id": "B4_q5", "page": 1}))
        self.assertEqual(1, len(opened))
        self.assertEqual(f"{self.first_slug}-page-001.pdf", opened[0].name)

    def test_an_old_card_with_several_documents_finds_the_holder(self):
        # CHANGED (2026-09-25): the mock (section 9.2) looks the cited
        # question id up in the encoded questionnaires and opens the
        # page when exactly one holds it. Only the first document holds
        # B4_q5 here, so its page opens. The old loop opened nothing
        # and said "2 questionnaires are encoded". The case where two
        # documents hold the id is in test_review_loop.TestPageLookup.
        self.encode_first()
        self.encode_second()
        opened: list[Path] = []
        loop = self.make_loop(opened.append)
        loop._open_page(self.card_with_question({"id": "B4_q5", "page": 1}))
        self.assertEqual(1, len(opened))
        self.assertEqual(f"{self.first_slug}-page-001.pdf", opened[0].name)
        self.assertTrue(any(line.startswith("Page 1 of ")
                            and line.endswith(" opens in your PDF viewer.")
                            for line in self.lines), self.lines)


# ---------------------------------------------------------------------------
# the brief's questionnaire list
# ---------------------------------------------------------------------------


class TestTheBriefList(unittest.TestCase):
    def test_the_brief_lists_both_documents(self):
        import brief as brief_mod
        import varagent_fixtures as fx

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = fx.write_survey(root)
            work = paths["question_index"].parent
            second = {
                "survey": fx.SURVEY,
                "document": "QRV_2021_LFS_Q-Person.pdf",
                "language": "English", "pages": 5,
                "entries": [
                    {"id": "P_q1", "block": "1", "number": "1", "page": 2,
                     "text": "Person question?", "options": [],
                     "universe": None, "goto": None,
                     "source": "page_model", "sure": True,
                     "continues_from": None}],
                "unread_pages": [], "doubtful": 0,
            }
            folder = work / qi.INDEX_DIRNAME
            folder.mkdir(parents=True)
            (folder / "qrv-2021-lfs-q-person.json").write_text(
                json.dumps(second), encoding="utf-8")

            built = brief_mod.build_brief("wage", paths)
            pack = next(block for block in built["blocks"]
                        if block["name"] == "evidence_pack")
            listed = {row["slug"]: row for row in pack["questionnaires"]}
            self.assertEqual({"qrv-2021-lfs-q-household",
                              "qrv-2021-lfs-q-person"}, set(listed))
            person = listed["qrv-2021-lfs-q-person"]
            self.assertEqual("QRV_2021_LFS_Q-Person.pdf",
                             person["document"])
            self.assertEqual(5, person["pages"])
            self.assertEqual(1, person["entries"])
            # The cited question still resolves, and its entry names
            # its document.
            cited = next(q for q in pack["questions"]
                         if q["id"] == "B5_q5")
            self.assertEqual("qrv-2021-lfs-q-household",
                             cited["document"])


if __name__ == "__main__":
    unittest.main()


class TestSectionToolSchemas(unittest.TestCase):
    """The section tools must advertise the document form of a page.

    The session body accepts "<document>:<page>", so the tool schema
    must accept a string, or the transport refuses the call before
    the body sees it.
    """

    def _read_page_tools(self):
        from Codes.harmonization import section_agent
        tools = []
        for table in (section_agent.CANDIDATE_TOOLS,
                      section_agent.AUDIT_TOOLS):
            for tool in table:
                if tool["name"] == "read_page":
                    tools.append(tool)
        return tools

    def test_the_page_argument_accepts_a_string(self):
        tools = self._read_page_tools()
        self.assertEqual(len(tools), 2)
        for tool in tools:
            kind = tool["input_schema"]["properties"]["page"]["type"]
            self.assertIn("string", kind, tool["name"])
            self.assertIn("integer", kind)

    def test_the_description_names_the_document_form(self):
        for tool in self._read_page_tools():
            self.assertIn('"<document>:<page>"', tool["description"])
