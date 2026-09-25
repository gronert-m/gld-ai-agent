"""Tests for the question index step. No model, no network.

Every step-level test injects the scripted fake adapter, so the tests
can prove what a live call cannot be asked to prove: that every page
goes out as a one-page PDF and never as extracted text, that a declined
consent sends nothing and writes nothing, that a failed call saves the
partial state, and that a rerun pays only for the unread pages. The
retry test uses the real adapter machinery with a scripted transport,
so the repair loop is the production one.

The fixture questionnaire and every answer in it are invented; see
qindex_fixtures.
"""
from __future__ import annotations

import base64
import contextlib
import io
import os
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import qindex_fakes as fakes  # noqa: E402
import qindex_fixtures as fixtures  # noqa: E402
import question_index as qi  # noqa: E402

REPO = HERE.parent.parent.parent


def no_ask(prompt):
    raise AssertionError(f"the step asked without a person: {prompt!r}")


def scripted_ask(answers):
    feed = iter(answers)
    return lambda prompt: next(feed)


class SurveyCase(unittest.TestCase):
    """One temporary survey folder per test, with the fixture PDF."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.survey = self.root / fixtures.SURVEY
        self.document = (self.survey / "Doc" / "Questionnaires"
                         / fixtures.DOCUMENT_NAME)
        fixtures.build_pdf(self.document)
        self.out_dir = self.survey / "Work" / qi.HARMONIZATION_DIRNAME
        # One index per document: the fixture document's slug file.
        self.index_path = (self.out_dir / qi.INDEX_DIRNAME
                           / (qi.slugify(fixtures.DOCUMENT_NAME) + ".json"))
        self.receipts_path = (self.out_dir / qi.ENCODE_DIRNAME
                              / qi.RECEIPTS_NAME)

    def read_index(self):
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def read_receipts(self):
        text = self.receipts_path.read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines() if line]

    def run_encoded(self, adapter=None, **kw):
        adapter = adapter or fakes.FakeAdapter(
            [fakes.FakeResult(fixtures.answer_all_pages())])
        result = qi.run_step(self.survey, document=self.document,
                             encode_flag=True, adapter=adapter, **kw)
        return result, adapter


class TestTheOneMode(SurveyCase):
    def test_the_named_constant_is_three_to_five(self):
        self.assertGreaterEqual(qi.PAGES_PER_CALL, 3)
        self.assertLessEqual(qi.PAGES_PER_CALL, 5)

    def test_a_text_layer_page_still_goes_as_a_one_page_pdf(self):
        from pypdf import PdfReader

        # The premise: page 1 of the fixture HAS a text layer. Without
        # this, the assertion below would prove nothing.
        page_text = PdfReader(str(self.document)).pages[0].extract_text()
        self.assertIn("Age in completed years", page_text)

        result, adapter = self.run_encoded()
        self.assertEqual("encoded", result["status"])
        self.assertEqual(1, adapter.calls)
        packet = adapter.packets[0]
        self.assertEqual(qi.KIND_PAGES, packet["payload_kind"])
        self.assertEqual([1, 2, 3], packet["page_selection"])
        parts = packet["pages"]
        self.assertEqual([1, 2, 3], [part["page"] for part in parts])
        for part in parts:
            data = base64.b64decode(part["base64"])
            self.assertTrue(data.startswith(b"%PDF"))
            self.assertEqual(1, len(PdfReader(io.BytesIO(data)).pages))
        # No code-extracted text anywhere in the packet, also for the
        # page whose text layer exists.
        self.assertNotIn("Age in completed years",
                         json.dumps(packet, default=str))

    def test_batches_follow_the_named_constant(self):
        blank = self.root / "blank.pdf"
        fixtures.build_blank_pdf(blank, 9)
        empty = {"language": "English", "entries": []}
        adapter = fakes.FakeAdapter([fakes.FakeResult(dict(empty))
                                     for _ in range(3)])
        result = qi.run_step(self.survey, document=blank,
                             encode_flag=True, adapter=adapter)
        self.assertEqual("encoded", result["status"])
        sent = [packet["page_selection"] for packet in adapter.packets]
        self.assertEqual([[1, 2, 3, 4], [5, 6, 7, 8], [9]], sent)


class TestTheConsent(SurveyCase):
    def test_declined_means_no_call_and_no_file(self):
        adapter = fakes.FakeAdapter([])
        result = qi.run_step(self.survey, document=self.document,
                             encode_flag=None, adapter=adapter,
                             ask=scripted_ask(["no"]))
        self.assertEqual("declined", result["status"])
        self.assertEqual(0, adapter.calls)
        self.assertFalse(self.index_path.exists())
        self.assertFalse((self.survey / "Work").exists())

    def test_a_typed_yes_runs(self):
        adapter = fakes.FakeAdapter(
            [fakes.FakeResult(fixtures.answer_all_pages())])
        result = qi.run_step(self.survey, document=self.document,
                             encode_flag=None, adapter=adapter,
                             ask=scripted_ask(["yes"]))
        self.assertEqual("encoded", result["status"])
        self.assertEqual(1, adapter.calls)

    def test_encode_flag_is_the_consent_and_asks_nothing(self):
        result, adapter = self.run_encoded(ask=no_ask)
        self.assertEqual("encoded", result["status"])
        self.assertEqual(1, adapter.calls)

    def test_no_encode_refuses_without_a_call(self):
        adapter = fakes.FakeAdapter([])
        result = qi.run_step(self.survey, document=self.document,
                             encode_flag=False, adapter=adapter,
                             ask=no_ask)
        self.assertEqual("refused", result["status"])
        self.assertEqual(0, adapter.calls)
        self.assertFalse(self.index_path.exists())

    def test_no_encode_exits_on_the_command_line(self):
        completed = subprocess.run(
            [sys.executable,
             str(REPO / "Codes" / "harmonization" / "question_index.py"),
             str(self.survey), "--no-encode"],
            capture_output=True, text=True, check=False,
            env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"})
        self.assertEqual(0, completed.returncode, completed.stderr)
        # CHANGED (2026-09-25): the words of the mock (section 18).
        self.assertIn("You gave --no-encode. The step made no model call.",
                      completed.stdout)
        self.assertFalse(self.index_path.exists())

    def test_the_consent_names_what_it_approves(self):
        lines = qi.consent_lines(self.document, 3, 3, 1, qi.PAGES_PER_CALL,
                                 backend="wb_gateway")
        text = "\n".join(lines)
        # CHANGED (2026-09-25): the yellow box of the mock (section 18)
        # replaces the old consent. The box holds three lines: the file
        # with its pages and model calls, where the pages go, and the
        # token estimate. The word billable is in the box title, so the
        # test reads the title from the screen of ask_consent.
        self.assertEqual(3, len(lines))
        self.assertIn(f"{fixtures.DOCUMENT_NAME} has 3 pages. It takes 1 "
                      "model call.", text)
        self.assertIn("about 12,000 tokens. That number is an estimate.",
                      text)
        self.assertIn("World Bank", text)
        screen = io.StringIO()
        with contextlib.redirect_stdout(screen):
            said = qi.ask_consent(lines, scripted_ask([""]))
        self.assertFalse(said, "Enter skips; it is never a yes")
        self.assertIn("billable step: encode the questionnaire",
                      screen.getvalue())
        # CHANGED (2026-09-25): the owner removed the lines on how the
        # model reads the pages and on the repair calls, the survey-data
        # sentence among them, so the test now proves they are gone.
        self.assertNotIn("No survey data is sent", text)
        self.assertNotIn("repair call", text)
        self.assertNotIn("no other render", text)
        # CHANGED (2026-09-25): a path never goes inside the box, so the
        # output file prints under it (output_line, tested below).
        self.assertNotIn("question_index", text)


class TestTheRunningLine(unittest.TestCase):
    """The start line names the file, colored only on a terminal."""

    class _Tty(io.StringIO):
        def isatty(self):
            return True

    def test_the_output_line_names_the_real_file(self):
        # CHANGED (2026-09-25): the output line prints under the box
        # (the mock, section 18). It still names the real file, and a
        # path inside a survey starts at its Work folder.
        self.assertEqual("Output: /w/question_index/main.json",
                         qi.output_line(Path("/w/question_index/main.json")))
        self.assertEqual(
            "Output: " + str(Path("Work/harmonization/question_index/"
                                  "main.json")),
            qi.output_line(Path("/s/GEO/Work/harmonization/question_index/"
                                "main.json")))

    def test_a_pipe_gets_plain_text(self):
        line = qi.running_line("Main.pdf", io.StringIO())
        self.assertEqual(
            'Now running questionnaire text encoding for "Main.pdf"...', line)

    def test_a_terminal_gets_cyan(self):
        with mock.patch.dict(os.environ, {"GLD_PLAIN": ""}):
            line = qi.running_line("Main.pdf", self._Tty())
        self.assertTrue(line.startswith("\x1b[36m"))
        self.assertIn('"Main.pdf"', line)

    def test_gld_plain_keeps_a_terminal_plain(self):
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "1"}):
            line = qi.running_line("Main.pdf", self._Tty())
        self.assertNotIn("\x1b[", line)


class TestTheAnswer(SurveyCase):
    def test_a_valid_answer_lands_as_given(self):
        result, _adapter = self.run_encoded()
        self.assertEqual("encoded", result["status"])
        index = self.read_index()
        self.assertEqual(fixtures.SURVEY, index["survey"])
        self.assertEqual(3, index["pages"])
        self.assertEqual(1, index["schema"])
        self.assertEqual([], index["unread_pages"])
        self.assertEqual("multi", index["language"])
        by_id = {entry["id"]: entry for entry in index["entries"]}
        # The skips land as printed: the option arrow, the entry jump,
        # and the universe line.
        q6 = by_id["B4_q6"]
        self.assertEqual("8", q6["options"][0]["goto"])
        self.assertNotIn("goto", q6["options"][1])
        q8 = by_id["B4_q8"]
        self.assertEqual("9", q8["goto"])
        self.assertEqual("10", q8["options"][1]["goto"])
        self.assertEqual("persons who worked", q8["universe"])
        self.assertEqual("all household members", by_id["B4_q5"]["universe"])

    def test_the_stitch_merges_the_split_question(self):
        result, _adapter = self.run_encoded()
        index = self.read_index()
        by_id = {entry["id"]: entry for entry in index["entries"]}
        self.assertNotIn("B4_q7_cont", by_id)
        q7 = by_id["B4_q7"]
        self.assertEqual("What kind of work did you do in the last "
                         "seven days?", q7["text"])
        self.assertEqual(2, q7["page"])
        self.assertFalse(q7["sure"])
        self.assertEqual(1, index["doubtful"])
        self.assertEqual(1, result["doubtful"])
        self.assertEqual(4, len(index["entries"]))

    def test_the_language_rule_in_both_directions(self):
        _result, _adapter = self.run_encoded()
        index = self.read_index()
        by_id = {entry["id"]: entry for entry in index["entries"]}
        # An English page's entries carry no _orig field.
        for entry_id in ("B4_q5", "B4_q6"):
            entry = by_id[entry_id]
            self.assertNotIn("text_orig", entry)
            self.assertNotIn("universe_orig", entry)
            for option in entry["options"]:
                self.assertNotIn("label_orig", option)
        # The Qorvish page's entries keep the printed wording beside
        # the English.
        q8 = by_id["B4_q8"]
        self.assertEqual("Where do you live?", q8["text"])
        self.assertEqual("Vor za bruk?", q8["text_orig"])
        self.assertEqual("Town", q8["options"][0]["label"])
        self.assertEqual("Tovna", q8["options"][0]["label_orig"])
        self.assertEqual("Zi verkann", q8["universe_orig"])

    def test_an_english_document_says_english(self):
        answer = {"language": "English",
                  "entries": [fixtures.entry_q5()]}
        adapter = fakes.FakeAdapter([fakes.FakeResult(answer)])
        result, _adapter = self.run_encoded(adapter=adapter)
        self.assertEqual("encoded", result["status"])
        self.assertEqual("English", self.read_index()["language"])

    def test_the_receipts_hold_one_line_per_call(self):
        result, _adapter = self.run_encoded()
        receipts = self.read_receipts()
        self.assertEqual(1, len(receipts))
        receipt = receipts[0]
        self.assertEqual([1, 2, 3], receipt["pages_sent"])
        self.assertEqual(qi.MODE, receipt["mode"])
        self.assertGreater(receipt["request_bytes"], 0)
        self.assertTrue(receipt["raw_answer"])
        self.assertEqual(0, receipt["retries"])
        self.assertIn("summary", result)

    def test_an_answer_a_fake_did_not_validate_is_refused(self):
        bad = fixtures.answer_all_pages()
        bad["entries"][0]["note"] = "an extra field"
        adapter = fakes.FakeAdapter([fakes.FakeResult(bad)])
        result, _adapter = self.run_encoded(adapter=adapter)
        self.assertEqual("stopped", result["status"])
        self.assertIn("did not fit the schema", result["sentence"])
        self.assertEqual([1, 2, 3], self.read_index()["unread_pages"])


class TestTheRepairLoop(SurveyCase):
    """The real adapter machinery, with a scripted transport."""

    def _adapter(self, raws):
        base = qi.gateway_adapter_class()
        import classifier_config  # noqa: PLC0415
        import model_adapter  # noqa: PLC0415

        class Scripted(base):
            def __init__(self, raws, *args, **kw):
                super().__init__(*args, **kw)
                self._raws = list(raws)
                self.requests = []

            def call_once(self, request):
                self.requests.append(request)
                return model_adapter.CallOutcome(
                    raw=self._raws.pop(0), usage=model_adapter.Usage(),
                    stop_reason="completed", truncated=False, latency_ms=1)

        return Scripted(raws, classifier_config.default_config(),
                        qi.QuestionContracts(),
                        prompt_text=qi.load_prompt())

    def _packet(self):
        from pypdf import PdfReader  # noqa: PLC0415

        reader = PdfReader(str(self.document))
        parts = qi.page_parts(reader, [1, 2, 3])
        return qi.build_packet(fixtures.SURVEY, self.document.name,
                               parts, 3)

    def test_an_invalid_answer_is_retried_and_the_repair_lands(self):
        bad = fixtures.answer_all_pages()
        bad["entries"][0]["note"] = "an extra field"
        good = fixtures.answer_all_pages()
        adapter = self._adapter([json.dumps(bad), json.dumps(good)])
        outcome = adapter.classify(self._packet())
        self.assertTrue(outcome.valid)
        self.assertEqual(2, len(adapter.requests))
        self.assertEqual(("initial", "repair"),
                         tuple(a.kind for a in outcome.attempts))
        self.assertEqual(1, outcome.repair_rounds)
        self.assertEqual(good, outcome.obj)

    def test_the_request_carries_the_pages_as_pdf_files(self):
        adapter = self._adapter([json.dumps(fixtures.answer_all_pages())])
        adapter.classify(self._packet())
        request = adapter.requests[0]
        self.assertEqual(qi.SYSTEM_SENTENCE, request["instructions"])
        content = request["input"][0]["content"]
        files = [part for part in content
                 if part.get("type") == "input_file"]
        self.assertEqual(3, len(files))
        self.assertEqual(["page_001.pdf", "page_002.pdf", "page_003.pdf"],
                         [part["filename"] for part in files])
        for part in files:
            self.assertTrue(part["file_data"].startswith(
                "data:application/pdf;base64,"))
        texts = " ".join(part.get("text", "") for part in content
                         if part.get("type") == "input_text")
        # The page's text layer is not in the prompt either.
        self.assertNotIn("Age in completed years", texts)


class TestTheResume(SurveyCase):
    def test_a_failed_call_saves_the_state_and_a_rerun_pays_the_rest(self):
        first = fakes.FakeAdapter([
            fakes.FakeResult(fixtures.answer_pages_1_2()),
            RuntimeError("the gateway timed out"),
        ])
        result = qi.run_step(self.survey, document=self.document,
                             encode_flag=True, adapter=first, per_call=2)
        self.assertEqual("stopped", result["status"])
        self.assertIn("failed after the retries", result["sentence"])
        self.assertEqual(2, first.calls)
        index = self.read_index()
        self.assertEqual([3], index["unread_pages"])
        self.assertEqual(3, len(index["entries"]))
        self.assertEqual("English", index["language"])
        receipts = self.read_receipts()
        self.assertEqual(2, len(receipts))
        self.assertIn("the gateway timed out", receipts[1]["error"])

        second = fakes.FakeAdapter(
            [fakes.FakeResult(fixtures.answer_page_3())])
        rerun = qi.run_step(self.survey, encode_flag=True, adapter=second,
                            per_call=2)
        self.assertEqual("encoded", rerun["status"])
        self.assertEqual(1, second.calls)
        self.assertEqual([3], second.packets[0]["page_selection"])
        index = self.read_index()
        self.assertEqual([], index["unread_pages"])
        self.assertEqual(4, len(index["entries"]))
        self.assertEqual("multi", index["language"])
        by_id = {entry["id"]: entry for entry in index["entries"]}
        # The stitch works across the failure boundary too.
        self.assertEqual("What kind of work did you do in the last "
                         "seven days?", by_id["B4_q7"]["text"])

    def test_a_duplicate_id_keeps_the_first_and_leaves_a_receipt(self):
        first = fakes.FakeAdapter([
            fakes.FakeResult(fixtures.answer_pages_1_2()),
            RuntimeError("the gateway timed out"),
        ])
        qi.run_step(self.survey, document=self.document, encode_flag=True,
                    adapter=first, per_call=2)
        repeat = fixtures.entry_q5()
        repeat["page"] = 3
        repeat["text"] = "A second reading of the same question."
        answer = {"language": "English",
                  "entries": [repeat, fixtures.entry_q8()]}
        second = fakes.FakeAdapter([fakes.FakeResult(answer)])
        rerun = qi.run_step(self.survey, encode_flag=True, adapter=second,
                            per_call=2)
        self.assertEqual("encoded", rerun["status"])
        by_id = {entry["id"]: entry for entry in
                 self.read_index()["entries"]}
        self.assertEqual("Age in completed years?", by_id["B4_q5"]["text"])
        self.assertEqual(1, by_id["B4_q5"]["page"])
        duplicates = [line for line in self.read_receipts()
                      if line.get("duplicate_id")]
        self.assertEqual(1, len(duplicates))
        self.assertEqual("B4_q5", duplicates[0]["duplicate_id"])
        self.assertEqual(1, duplicates[0]["kept_page"])
        self.assertEqual(3, duplicates[0]["dropped_page"])

    def test_a_complete_index_costs_nothing_on_a_rerun(self):
        _result, _adapter = self.run_encoded()
        adapter = fakes.FakeAdapter([])
        again = qi.run_step(self.survey, document=self.document,
                            encode_flag=None, adapter=adapter, ask=no_ask)
        self.assertEqual("already_encoded", again["status"])
        self.assertEqual(0, adapter.calls)


class TestFreshnessAndCheckpoints(SurveyCase):
    def test_replacing_pdf_bytes_under_same_name_refuses_cached_complete_index(self):
        self.run_encoded()
        saved = self.index_path.read_bytes()
        self.document.write_bytes(self.document.read_bytes() + b"\n% revised source\n")
        adapter = fakes.FakeAdapter([])
        result = qi.run_step(self.survey, document=self.document, encode_flag=True,
                             adapter=adapter, ask=no_ask)
        self.assertEqual("stale_index", result["status"])
        self.assertEqual(0, adapter.calls)
        self.assertEqual(saved, self.index_path.read_bytes())

    def test_a_new_named_pdf_encodes_into_its_own_slug_file(self):
        # The assertion changed with the one-index-per-document layout.
        # A different PDF is a different document, so it encodes into
        # its own slug file and the first index stays byte-identical.
        self.run_encoded()
        saved = self.index_path.read_bytes()
        different = self.root / "other.pdf"
        fixtures.build_blank_pdf(different, 2)
        empty = {"language": "English", "entries": []}
        result = qi.run_step(self.survey, document=different, encode_flag=True,
                             adapter=fakes.FakeAdapter(
                                 [fakes.FakeResult(empty)]), ask=no_ask)
        self.assertEqual("encoded", result["status"])
        self.assertEqual(saved, self.index_path.read_bytes())
        other = self.out_dir / qi.INDEX_DIRNAME / "other.json"
        self.assertTrue(other.is_file())

    def test_a_byte_identical_moved_source_updates_page_retrieval_without_reencoding(self):
        from questionnaire_pages import page_result

        self.run_encoded()
        moved = self.root / "moved.pdf"
        moved.write_bytes(self.document.read_bytes())
        self.document.unlink()
        result = qi.run_step(self.survey, document=moved, encode_flag=True,
                             adapter=fakes.FakeAdapter([]), ask=no_ask)
        self.assertEqual("already_encoded", result["status"])
        self.assertEqual(str(moved), self.read_index()["document"])
        self.assertEqual([1], json.loads(page_result(self.read_index(), 1))["attached_pages"])

    def test_prompt_and_schema_versions_invalidate_saved_index(self):
        self.run_encoded()
        for attribute in ("PROMPT_PATH", "SCHEMA_PATH"):
            with self.subTest(changed=attribute):
                changed = self.root / attribute
                changed.write_bytes(getattr(qi, attribute).read_bytes() + b"\n")
                with mock.patch.object(qi, attribute, changed):
                    result = qi.run_step(self.survey, document=self.document,
                                         encode_flag=True, adapter=fakes.FakeAdapter([]))
                self.assertEqual("stale_index", result["status"])

    def test_explicit_replacement_archives_old_index_after_consent(self):
        self.run_encoded()
        original = self.read_index()
        self.document.write_bytes(self.document.read_bytes() + b"\n% revised source\n")
        result, adapter = self.run_encoded(replace_index=True)
        self.assertEqual("encoded", result["status"])
        self.assertEqual(1, adapter.calls)
        history = list((self.out_dir / qi.ENCODE_DIRNAME / "history").glob("*.json"))
        self.assertEqual(1, len(history))
        self.assertEqual(original, json.loads(history[0].read_text()))
        self.assertNotEqual(original["source_fingerprint"], self.read_index()["source_fingerprint"])

    def test_abrupt_stop_keeps_paid_batch_and_resumes_only_unread_pages(self):
        fixture = self
        class Interrupted:
            calls = 0
            def classify(self, packet):
                self.calls += 1
                if self.calls == 1:
                    return fakes.FakeResult(fixtures.answer_pages_1_2())
                fixture.assertEqual([3], fixture.read_index()["unread_pages"])
                raise KeyboardInterrupt("simulated process interruption")
        with self.assertRaises(KeyboardInterrupt):
            qi.run_step(self.survey, document=self.document, encode_flag=True,
                        adapter=Interrupted(), per_call=2)
        second = fakes.FakeAdapter([fakes.FakeResult(fixtures.answer_page_3())])
        result = qi.run_step(self.survey, encode_flag=True, adapter=second, per_call=2)
        self.assertEqual("encoded", result["status"])
        self.assertEqual([[3]], [packet["page_selection"] for packet in second.packets])
        self.assertEqual([2, 3], self.read_index()["question_pages"]["B4_q7"])

    def test_retrieved_pdf_contains_all_pages_of_stitched_question(self):
        from pypdf import PdfReader
        from questionnaire_pages import page_result

        self.run_encoded()
        result = page_result(self.read_index(), 2)
        self.assertEqual([2, 3], json.loads(result)["attached_pages"])
        # The tool answer names the document, never the machine path.
        self.assertEqual(self.document.name, json.loads(result)["document"])
        self.assertNotIn(str(self.document.parent), str(result))
        self.assertEqual(2, len(result.documents))
        for part in result.documents:
            data = base64.b64decode(part["file_data"].split(",", 1)[1])
            self.assertTrue(data.startswith(b"%PDF"))
            self.assertEqual(1, len(PdfReader(io.BytesIO(data)).pages))
        # Reading the continuation page also supplies the start of its question.
        self.assertEqual([2, 3], json.loads(page_result(self.read_index(), 3))["attached_pages"])

    def test_page_pull_refuses_unavailable_changed_or_unversioned_source(self):
        from questionnaire_pages import page_result

        self.run_encoded()
        index = self.read_index()
        with self.assertRaisesRegex(ValueError, "outside"):
            page_result(index, 4)
        legacy = dict(index)
        legacy.pop("source_fingerprint")
        with self.assertRaisesRegex(ValueError, "unversioned"):
            page_result(legacy, 1)
        self.document.write_bytes(self.document.read_bytes() + b"\n% changed\n")
        with self.assertRaisesRegex(ValueError, "stale"):
            page_result(index, 1)
        self.document.unlink()
        with self.assertRaisesRegex(ValueError, "unavailable"):
            page_result(index, 1)


class TestTheBoundary(SurveyCase):
    def test_the_step_never_opens_a_dataset(self):
        class TrapModule(types.ModuleType):
            def __getattr__(self, name):
                raise AssertionError(
                    f"the step touched {self.__name__}.{name}")

        # A dataset sits right there, and the traps prove nothing reads
        # it: any pyreadstat attribute and pandas.read_stata both raise.
        stata = self.survey / "Data" / "Stata"
        stata.mkdir(parents=True)
        (stata / "decoy.dta").write_bytes(b"not a real dataset")

        def read_stata_trap(*args, **kw):
            raise AssertionError("the step called pandas.read_stata")

        saved = sys.modules.get("pyreadstat")
        sys.modules["pyreadstat"] = TrapModule("pyreadstat")
        try:
            import pandas  # noqa: PLC0415

            saved_read = pandas.read_stata
            pandas.read_stata = read_stata_trap
            try:
                result, _adapter = self.run_encoded()
            finally:
                pandas.read_stata = saved_read
        finally:
            if saved is None:
                sys.modules.pop("pyreadstat", None)
            else:
                sys.modules["pyreadstat"] = saved
        self.assertEqual("encoded", result["status"])
        self.assertTrue(self.index_path.exists())


class TestThePaths(SurveyCase):
    def test_no_output_names_a_drive_alias(self):
        import os  # noqa: PLC0415

        sys.path.insert(0, str(REPO / "Codes" / "readiness"))
        from short_paths import shown_as  # noqa: PLC0415

        alias = self.root / "Y"
        os.symlink(self.survey, alias)
        aliased_document = (alias / "Doc" / "Questionnaires"
                            / fixtures.DOCUMENT_NAME)
        adapter = fakes.FakeAdapter(
            [fakes.FakeResult(fixtures.answer_all_pages())])
        with shown_as(alias, self.survey):
            result = qi.run_step(self.survey, document=aliased_document,
                                 encode_flag=True, adapter=adapter)
        self.assertEqual("encoded", result["status"])
        texts = {
            "summary": result["summary"],
            "document": result["document"],
            "index": self.index_path.read_text(encoding="utf-8"),
            "receipts": self.receipts_path.read_text(encoding="utf-8"),
        }
        for where, text in texts.items():
            with self.subTest(where=where):
                self.assertNotIn(alias.as_posix() + "/", text)
        self.assertIn(self.survey.as_posix(),
                      self.read_index()["document"])


class TestTheDocument(SurveyCase):
    def write_report(self, rows):
        table = (self.survey / "Work" / "harmonization-readiness"
                 / "docreview" / "review_table.csv")
        table.parent.mkdir(parents=True, exist_ok=True)
        lines = ["original_filename,proposed_filename,type"]
        lines += [",".join(row) for row in rows]
        table.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_the_candidates_are_offered_and_a_number_chooses(self):
        self.write_report([
            ("household form.pdf", fixtures.DOCUMENT_NAME, "questionnaire"),
            ("report.pdf", "QRV_2020_LFS_AR-Main.pdf", "annual_report"),
        ])
        adapter = fakes.FakeAdapter(
            [fakes.FakeResult(fixtures.answer_all_pages())])
        result = qi.run_step(self.survey, encode_flag=None, adapter=adapter,
                             ask=scripted_ask(["1", "yes"]))
        self.assertEqual("encoded", result["status"])
        self.assertIn(fixtures.DOCUMENT_NAME, result["document"])

    def test_one_candidate_serves_a_run_with_no_person(self):
        self.write_report([
            ("household form.pdf", fixtures.DOCUMENT_NAME, "questionnaire"),
        ])
        adapter = fakes.FakeAdapter(
            [fakes.FakeResult(fixtures.answer_all_pages())])
        result = qi.run_step(self.survey, encode_flag=True, adapter=adapter,
                             ask=no_ask)
        self.assertEqual("encoded", result["status"])
        self.assertIn(fixtures.DOCUMENT_NAME, result["document"])

    def test_two_candidates_are_never_guessed_without_a_person(self):
        second = self.survey / "Doc" / "Questionnaires" / "QRV_Q-Person.pdf"
        second.write_bytes(self.document.read_bytes())
        self.write_report([
            ("a.pdf", fixtures.DOCUMENT_NAME, "questionnaire"),
            ("b.pdf", "QRV_Q-Person.pdf", "questionnaire"),
        ])
        adapter = fakes.FakeAdapter([])
        result = qi.run_step(self.survey, encode_flag=True, adapter=adapter,
                             ask=no_ask)
        self.assertEqual("needs_document", result["status"])
        self.assertEqual(0, adapter.calls)
        self.assertFalse(self.index_path.exists())

    def test_without_a_report_the_person_types_the_path(self):
        adapter = fakes.FakeAdapter(
            [fakes.FakeResult(fixtures.answer_all_pages())])
        result = qi.run_step(
            self.survey, encode_flag=None, adapter=adapter,
            ask=scripted_ask([str(self.document), "yes"]))
        self.assertEqual("encoded", result["status"])

    def test_a_document_that_is_not_a_pdf_is_refused(self):
        wrong = self.survey / "Doc" / "form.docx"
        wrong.parent.mkdir(parents=True, exist_ok=True)
        wrong.write_bytes(b"not a pdf")
        adapter = fakes.FakeAdapter([])
        result = qi.run_step(self.survey, document=wrong, encode_flag=True,
                             adapter=adapter)
        self.assertEqual("bad_document", result["status"])
        self.assertEqual(0, adapter.calls)


class TestTheSchema(unittest.TestCase):
    def test_a_good_entry_passes(self):
        qi.validate_answer(fixtures.answer_all_pages())

    def test_an_extra_field_fails(self):
        bad = fixtures.answer_all_pages()
        bad["entries"][0]["confidence"] = 0.9
        with self.assertRaises(ValueError):
            qi.validate_answer(bad)

    def test_a_wrong_source_fails(self):
        bad = fixtures.answer_all_pages()
        bad["entries"][0]["source"] = "scanned_page_model"
        with self.assertRaises(ValueError):
            qi.validate_answer(bad)

    def test_a_missing_field_fails(self):
        bad = fixtures.answer_all_pages()
        del bad["entries"][0]["universe"]
        with self.assertRaises(ValueError):
            qi.validate_answer(bad)

    def test_a_missing_language_fails(self):
        with self.assertRaises(ValueError):
            qi.validate_answer({"entries": []})

    def test_the_header_language(self):
        self.assertIsNone(qi.header_language([None]))
        self.assertEqual("English", qi.header_language(["English", None,
                                                        "English"]))
        self.assertEqual("multi", qi.header_language(["English", "Qorvish"]))


if __name__ == "__main__":
    unittest.main()
