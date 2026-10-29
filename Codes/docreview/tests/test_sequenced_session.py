#!/usr/bin/env python3
"""Tests for the seven-phase doc-check session in run_full.

The contracts under test:

  * One provider serves the whole session. Every refresh inside the
    session is cached-only, so a re-read never bills a classification
    nobody consented to. A spy adapter counts every call and proves it.
  * The classify gate (phase 2): a conversion's new file is classified
    in the same session only after its own typed yes. Both answers are
    logged under the named gate question. The cost guard is compared
    before the question. A declined gate defers the file to the next
    run as a first-class "not yet classified" row, never a false block.
  * The full ladder in one session: convert, classify, archive, waive
    with a reason, the freed file's rename asked and approved, filed,
    and the closing state recorded.
  * A sentence asked once this session is never asked again.
  * The session recap: done and pending, from the session's own
    records; a declined action reads as still open; a settled survey
    says so.
  * The gate's classified count is measured AFTER the re-read: a
    file the packet builder skips stays a miss and is never claimed
    as classified.
  * The --max-model-calls flag reaches the read path, and the budget
    refusal exits 2 REFUSED.
"""
from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import _support  # noqa: E402

_support.ensure_clean_fixtures()

import classifier_config  # noqa: E402
import contracts as contracts_mod  # noqa: E402
import classify  # noqa: E402
import doc_check  # noqa: E402
import model_adapter  # noqa: E402
import response_provider  # noqa: E402
import run_full  # noqa: E402
import run_read_path  # noqa: E402
import ui  # noqa: E402

TS = "1970-01-01T00:00:00Z"
AR = "GEO_2024_LFS_annual_report.pdf"
AR_FILED = "GEO_2024_LFS_AR-Main.pdf"
Q = "GEO_2024_LFS_household_questionnaire.pdf"
Q_FILED = "GEO_2024_LFS_Q-Household.pdf"
SRC = "session_notes.src"
NOTES = "session_notes_2024.txt"
NOTES_FILED = "GEO_2024_LFS_Q-Notes.txt"
SRC2 = "field_log.src"
STUB = "field_log_2024.txt"


def live_yaml(cache_path: Path, max_files_per_run: int | None = None) -> str:
    """A live config YAML in the shape run_readiness writes."""
    prompt = (HERE.parent / "classifier_prompt.txt").resolve()
    lines = [
        "mode: live",
        "prompt:",
        f"  path: {json.dumps(str(prompt))}",
        "cache:",
        "  enabled: true",
        f"  responses_path: {json.dumps(str(cache_path))}",
        "model:",
        '  id: "claude-test"',
    ]
    if max_files_per_run is not None:
        lines += ["cost:", f"  max_files_per_run: {max_files_per_run}"]
    return "\n".join(lines) + "\n"


class AnswerAdapter:
    """Serves canned answers by file name, and counts every call.

    Any call it serves stands for money moved, so the call counts are
    the money assertions of this file.
    """

    def __init__(self, answers):
        self.answers = answers
        self.seen = []

    def classify(self, pkt):
        name = response_provider.packet_file_name(pkt)
        self.seen.append(name)
        return SimpleNamespace(obj=dict(self.answers[name]), valid=True)


def notes_answer() -> dict:
    return {
        "current_file_name": NOTES,
        "readability_status": "machine_readable",
        "survey_identifier_determined": True,
        "survey_identifier": "GEO_2024_LFS",
        "type_code": "questionnaire",
        "destination": "Questionnaires",
        "descriptor": "Notes",
        "language": None,
        "certainty": "sure",
        "evidence": [{"finding": "Session notes cover page."}],
    }


def fake_convertibles(doc_dir):
    """One convertible stand-in file: SRC becomes NOTES.

    The pair vanishes once the source leaves the top of Doc, exactly
    like the real converter list.
    """
    source = Path(doc_dir) / SRC
    if not source.is_file():
        return []
    return [(source, source.with_name(NOTES))]


def fake_convert(source, target, converter):  # noqa: ARG001 - interface
    Path(target).write_text(
        "Notes taken during the survey round.\n" * 40, encoding="utf-8")
    return ""


class SessionCase(unittest.TestCase):
    """Drive run_full.run_full with a live-shaped provider and a script."""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "out"
        self.metadata = self.tmp / "metadata"
        self.metadata.mkdir()
        ui.force_plain()
        patches = [
            mock.patch.object(doc_check, "convertible_documents",
                              fake_convertibles),
            mock.patch.object(doc_check, "converter_for",
                              lambda suffix: ("fake-converter", "fake")),
            mock.patch.object(doc_check, "convert_one", fake_convert),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def survey(self, with_source=False, with_twin=False) -> Path:
        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        if with_source:
            (doc / SRC).write_bytes(b"legacy word-processor bytes")
        if with_twin:
            shutil.copyfile(doc / AR, doc / "Technical" / AR_FILED)
        return doc

    def live_stack(self, answers, max_files_per_run=None):
        config_path = self.tmp / "live_config.yaml"
        config_path.write_text(
            live_yaml(self.tmp / "answers.json", max_files_per_run),
            encoding="utf-8")
        config = classifier_config.load_classifier_config(config_path)
        adapter = AnswerAdapter(answers)
        provider = response_provider.LiveModelProvider(
            config, contracts=self.contracts, adapter=adapter)
        return provider, adapter, config

    def run_session(self, doc, provider, config, answers):
        contracts = self.contracts

        def decide(result):
            return run_full.screen_and_ask(
                result, contracts, doc, ask=True, default=False,
                out_dir=self.out, metadata_dir=self.metadata)

        asked: list[str] = []
        seq = list(answers)

        def confirm(prompt=""):
            if not seq:
                raise AssertionError(f"asked one question too many: {prompt!r}")
            asked.append(prompt)
            answer = seq.pop(0)
            if callable(answer):
                answer = answer()
            return answer

        buf = io.StringIO()
        with redirect_stdout(buf):
            bundle = run_full.run_full(
                doc, None, contracts, "SEQ", TS, live=False,
                config=config, provider=provider, decide_live=decide,
                out_dir=self.out, confirm_fn=confirm,
                metadata_dir=self.metadata)
        self.assertEqual([], seq, "the script left unplayed answers")
        return bundle, buf.getvalue(), asked

    def log_entries(self) -> list[dict]:
        path = self.metadata / "doc_log.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line
                in path.read_text().splitlines() if line.strip()]

    def consents(self, question: str) -> list[dict]:
        return [e for e in self.log_entries()
                if e.get("kind") == "consent"
                and e.get("question") == question]


_REAL_ACTION = contracts_mod.Contracts.blocking_action


def _routed_year_action(self, code):
    """The contract action of the year mismatch before 2026-10-27."""
    if code == "document_year_mismatch":
        return "route_to_human_review"
    return _REAL_ACTION(self, code)


class RoutedYearCase(SessionCase):
    """CHANGED (2026-10-27, check audit): the contract flags a year
    mismatch now, and the file is filed under the folder year, so the year
    phase (phase 4) does not come with the default contract. The phase
    stays in the code for a contract that routes the year to a person. The
    two ladders run with that action, so they still test every phase. The
    owner: "checks flag, never block"."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(contracts_mod.Contracts, "blocking_action",
                                  _routed_year_action)
        patch.start()
        self.addCleanup(patch.stop)


class TestTheFullLadder(RoutedYearCase):
    """One session: convert yes, classify gate yes, archive yes, waive
    with a reason, the freed rename and the new file's rename approved,
    both filed, closing state recorded, recap told."""

    def test_the_ladder_runs_and_bills_each_file_exactly_once(self):
        doc = self.survey(with_source=True, with_twin=True)
        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        answers[Q] = dict(answers[Q], document_year_stated=2019)
        answers[NOTES] = notes_answer()
        provider, adapter, config = self.live_stack(answers)

        bundle, text, asked = self.run_session(
            doc, provider, config,
            ("no",                          # the agent offer
             "yes",                         # phase 1: convert SRC
             "yes",                         # phase 2: the classify gate
             "yes",                         # phase 3: archive the AR copy
             "w", "the round is reused",    # phase 4: waive the year
             "yes", "yes"))                 # phase 6: the two renames

        # The money rule: each classified file was billed exactly once.
        # AR and Q on the opening read, NOTES on the gate's yes. Every
        # refresh and the closing read were served from memory and disk.
        self.assertEqual(sorted(adapter.seen), sorted([AR, Q, NOTES]))

        # The gate question was asked with the count and the name.
        self.assertIn("1 file(s) are not classified yet: "
                      + NOTES, text)
        self.assertIn("billable model calls", text)
        gate = self.consents(doc_check.CLASSIFY_GATE_QUESTION)
        self.assertEqual(1, len(gate))
        self.assertEqual("yes", gate[0]["answer"])
        # runlog elides the default outcome "done"; its absence IS done.
        self.assertEqual("done", gate[0].get("outcome", "done"))

        # The disk: converted, archived, waived, filed.
        # CHANGED (2026-10-06, archive rule): both went to Doc/Archive. The
        # owner, 2026-10-04: "It should not create the Archive in Data or Doc
        # top folders". The converted SRC sat at the top of Doc, so it goes
        # to Doc/Technical/Archive (the owner chose "Doc/Technical/Archive").
        # The AR copy goes to the Archive of its filed copy, Doc/Technical.
        self.assertTrue((doc / "Technical" / "Archive" / SRC).is_file())
        self.assertTrue((doc / "Technical" / "Archive" / AR).is_file())
        self.assertFalse((doc / "Archive").exists())
        self.assertTrue((doc / "Questionnaires" / Q_FILED).is_file())
        self.assertTrue((doc / "Questionnaires" / NOTES_FILED).is_file())
        # The waiver record: read raw, because load_waivers only lists
        # files still at the top of Doc, and the cleared file has been
        # FILED by now. That move is the point of the ladder.
        entries = json.loads(
            (self.metadata / "waivers.json").read_text())["waivers"]
        self.assertEqual(1, len(entries))
        self.assertEqual(f"Doc/{Q}", entries[0]["target"])
        self.assertEqual("the round is reused", entries[0]["reason"])

        # The waiver-cleared row filed through the approved-sentence
        # pinning, and its audit entry names the waiver.
        entry = next(e for e in bundle["audit_entries"]
                     if e.get("file") == Q)
        self.assertEqual("filed", entry["action"])
        self.assertEqual("passed", entry["verification"])
        self.assertEqual("waiver-cleared", entry.get("decided_by"))

        # The closing state is recorded exactly as the closing screen
        # said it. record_run is the CLI's step, so the test calls it
        # the way main does.
        with redirect_stdout(io.StringIO()):
            run_full.record_run(self.out, bundle["result"],
                                bundle["state"], bundle["filing"], doc,
                                "SEQ", metadata_dir=self.metadata,
                                filed_rows=bundle["filed_rows"])
        runs = [e for e in self.log_entries() if e.get("kind") == "run"]
        self.assertEqual(1, len(runs))
        self.assertEqual(bundle["state"], runs[0]["state"])

        # The recap tells the whole story from the session's records.
        recap = bundle["recap"]
        self.assertIn(f"converted {SRC} to {NOTES}.", recap)
        self.assertIn("classified 1 file(s) after the billable yes.", recap)
        self.assertIn(f"archived {AR}.", recap)
        self.assertIn(f"waived {Q}.", recap)
        self.assertIn(f"filed {Q} as {Q_FILED}.", recap)
        self.assertIn(f"filed {NOTES} as {NOTES_FILED}.", recap)
        self.assertIn("empty.pdf", recap.split("Still pending:")[1])


class TestTheLadderOfNoes(RoutedYearCase):
    """The same survey with a no at every gate: each phase stops, each
    decline is logged, nothing changes on disk, and phase 6 never
    re-asks a sentence the session already asked."""

    def test_each_no_stops_its_phase_and_is_logged(self):
        doc = self.survey(with_source=True, with_twin=True)
        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        answers[Q] = dict(answers[Q], document_year_stated=2019)
        provider, adapter, config = self.live_stack(answers)

        bundle, text, asked = self.run_session(
            doc, provider, config,
            ("no",     # the agent offer
             "no",     # phase 1: decline the conversion
             "no",     # phase 3: decline the archive
             ""))      # phase 4: leave the year mismatch
        # Four questions and no more: the classify gate never armed
        # (nothing converted), and phase 6 skipped both sentences the
        # session already asked.
        self.assertEqual(4, len(asked))
        self.assertEqual([], self.consents(doc_check.CLASSIFY_GATE_QUESTION))
        self.assertEqual(sorted(adapter.seen), sorted([AR, Q]))

        # Nothing moved and nothing was recorded as done.
        self.assertTrue((doc / SRC).is_file())
        self.assertTrue((doc / AR).is_file())
        self.assertFalse((doc / "Archive").exists())
        # CHANGED (2026-10-06, archive rule): added, because the archive of
        # these moves is Doc/Technical/Archive now. The owner, 2026-10-04:
        # "It should be permitted to do that for Doc/Technical".
        self.assertFalse((doc / "Technical" / "Archive").exists())
        self.assertEqual([], bundle["filing"].records)

        declines = [e for e in self.log_entries()
                    if e.get("kind") == "consent"
                    and e.get("answer") == "no"]
        questions = " | ".join(str(e.get("question")) for e in declines)
        self.assertIn("Convert session_notes.src", questions)
        self.assertIn("holds the same bytes", questions)
        self.assertIn(f"year mismatch on {Q}", questions)

        # The recap lists the declined actions as still open.
        recap = bundle["recap"]
        self.assertIn("nothing changed.", recap)
        self.assertIn("declined this session, still open: Convert", recap)
        self.assertIn("declined this session, still open: "
                      f"{AR} holds the same bytes", recap)


class TestTheDeclinedGate(SessionCase):
    """A declined classify gate defers the new file to the next run:
    said plainly, logged under the gate question, carried as a
    first-class pending row, and never billed."""

    def test_a_no_defers_the_file_and_the_closing_read_stays_free(self):
        doc = self.survey(with_source=True)
        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        provider, adapter, config = self.live_stack(answers)

        bundle, text, asked = self.run_session(
            doc, provider, config,
            ("no",           # the agent offer
             "yes",          # phase 1: convert SRC
             "no",           # phase 2: decline the billable yes
             "no", "no"))    # phase 6: decline the two renames
        self.assertEqual(5, len(asked))

        # The decline is logged under the named question, and the money
        # never moved: two opening calls, nothing else, closing read
        # included.
        gate = self.consents(doc_check.CLASSIFY_GATE_QUESTION)
        self.assertEqual(1, len(gate))
        self.assertEqual("no", gate[0]["answer"])
        self.assertEqual("declined", gate[0]["outcome"])
        self.assertEqual(sorted(adapter.seen), sorted([AR, Q]))
        self.assertIn("The files wait for the next run.", text)

        # The closing read carries the file as a first-class pending
        # row: needs_human, no blocking code, the exact evidence
        # sentence, and no false batch stop.
        row = next(r for r in bundle["result"].rows
                   if r["original_filename"] == NOTES)
        self.assertEqual("needs_human", row["recommended_action"])
        self.assertEqual([], row["blocking_conditions"])
        self.assertEqual(classify.NOT_YET_CLASSIFIED,
                         row["evidence_summary"])
        self.assertFalse(bundle["result"].summary["halted"])

        recap = bundle["recap"]
        self.assertIn(f"{NOTES} is not classified yet; the billable yes "
                      "was declined this session.", recap)

    def gate_answer(self, word):
        """The consent of the classify gate after ``word``, and whether
        NOTES was billed. Added (2026-10-15, reply style, item 5)."""
        doc = self.survey(with_source=True)
        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        answers[NOTES] = notes_answer()
        provider, adapter, config = self.live_stack(answers)
        billed = ui.is_yes(word)
        # A billed file asks one more question in phase 6.
        more = ("no", "no", "no") if billed else ("no", "no")
        self.run_session(doc, provider, config, ("no", "yes", word) + more)
        gate = self.consents(doc_check.CLASSIFY_GATE_QUESTION)
        return gate[-1]["answer"], NOTES in adapter.seen

    def test_a_yes_word_at_the_gate_bills_the_file(self):
        # Added (2026-10-15, reply style, item 5): the classify gate takes
        # the one yes rule of ui.is_yes. It read only "yes". Owner,
        # 2026-10-15: "make sure that yes, y, yeah, yup, etc. is
        # recognized".
        self.assertEqual(("yes", True), self.gate_answer("sure"))

    def test_yes_no_at_the_gate_bills_nothing(self):
        # Added (2026-10-15, reply style, item 5): the other direction.
        self.assertEqual(("no", False), self.gate_answer("yes no"))


class TestTheGateCountsOnlyRealClassifications(SessionCase):
    """C8: the classified count comes from a second ``misses`` call
    after the consented re-read. Two files reach the gate; the packet
    builder skips one of them (too little text), so the misses list
    shrinks only partially. The recap must claim the one real
    classification and must never claim the skipped file."""

    def test_a_skipped_file_is_not_claimed_as_classified(self):
        doc = self.survey(with_source=True)
        (doc / SRC2).write_bytes(b"image-only legacy bytes")

        def two_convertibles(doc_dir):
            out = []
            for src, target in ((SRC, NOTES), (SRC2, STUB)):
                source = Path(doc_dir) / src
                if source.is_file():
                    out.append((source, source.with_name(target)))
            return out

        def convert_one_stub(source, target, converter):  # noqa: ARG001
            if Path(target).name == STUB:
                # 4 non-whitespace characters. The packet builder's
                # minimum is 40, so this converted file is skipped
                # before the classifier.
                Path(target).write_text("scan\n", encoding="utf-8")
                return ""
            return fake_convert(source, target, converter)

        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        answers[NOTES] = notes_answer()
        # STUB has no canned answer on purpose. The adapter raises on
        # any attempt to bill it, so a billed call fails the test.
        provider, adapter, config = self.live_stack(answers)

        with mock.patch.object(doc_check, "convertible_documents",
                               two_convertibles), \
                mock.patch.object(doc_check, "convert_one",
                                  convert_one_stub):
            bundle, text, asked = self.run_session(
                doc, provider, config,
                ("no",                  # the agent offer
                 "yes", "yes",          # phase 1: the two conversions
                 "yes",                 # phase 2: the classify gate
                 "no", "no", "no"))     # phase 6: decline the renames

        # The gate asked about both files, and the yes was typed.
        self.assertIn("2 file(s) are not classified yet", text)
        self.assertIn(NOTES, text)
        self.assertIn(STUB, text)
        gate = self.consents(doc_check.CLASSIFY_GATE_QUESTION)
        self.assertEqual(1, len(gate))
        self.assertEqual("yes", gate[0]["answer"])

        # The money rule: the re-read billed NOTES and never STUB.
        self.assertEqual(sorted(adapter.seen), sorted([AR, Q, NOTES]))

        # The closing rows carry the skipped file as needs_human.
        row = next(r for r in bundle["result"].rows
                   if r["original_filename"] == STUB)
        self.assertEqual("needs_human", row["recommended_action"])

        # Direction one: the recap claims the one real classification,
        # so the fix does not block correct work.
        recap = bundle["recap"]
        self.assertIn("classified 1 file(s) after the billable yes.",
                      recap)
        # Direction two: the recap never counts the skipped file.
        self.assertNotIn("classified 2 file(s)", recap)
        # The skipped file stays pending with its own reason. The yes
        # was typed, so the decline wording must not appear for it.
        pending = recap.split("Still pending:")[1]
        self.assertIn(STUB, pending)
        self.assertNotIn(f"{STUB} is not classified yet; the billable "
                         "yes was declined this session.", recap)


class TestTheGuardIsComparedBeforeTheQuestion(SessionCase):
    """A re-read the cost guard would refuse never collects a yes."""

    def test_over_the_limit_no_question_is_asked(self):
        doc = self.survey(with_source=True)
        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        provider, adapter, config = self.live_stack(
            answers, max_files_per_run=2)

        bundle, text, asked = self.run_session(
            doc, provider, config,
            ("no",           # the agent offer
             "yes",          # phase 1: convert SRC
             "no", "no"))    # phase 6: decline the two renames
        self.assertEqual(4, len(asked),
                         "the gate asked a question the guard refuses")
        self.assertIn("cost.max_files_per_run is 2", text)
        self.assertIn("No question is asked", text)
        self.assertEqual([], self.consents(doc_check.CLASSIFY_GATE_QUESTION))
        self.assertEqual(sorted(adapter.seen), sorted([AR, Q]))
        self.assertIn(f"{NOTES} is not classified yet", bundle["recap"])


class TestTheClosingReadIsFree(SessionCase):
    """R4: the closing read after a filing serves memory and disk."""

    def test_a_filing_session_bills_only_the_opening_read(self):
        doc = self.survey()
        answers = json.loads(_support.CLEAN_RESPONSES.read_text())
        provider, adapter, config = self.live_stack(answers)

        bundle, text, asked = self.run_session(
            doc, provider, config, ("no", "yes", "yes"))
        self.assertTrue((doc / "Technical" / AR_FILED).is_file())
        self.assertTrue((doc / "Questionnaires" / Q_FILED).is_file())
        self.assertEqual(sorted(adapter.seen), sorted([AR, Q]),
                         "the closing read must not bill a call")
        self.assertTrue(bundle["result"].summary["cached_only"])


class FixtureRecapCase(unittest.TestCase):
    """The recap in fixture mode, where every answer is free."""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "out"
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def run_session(self, doc, answers):
        contracts = self.contracts

        def decide(result):
            return run_full.screen_and_ask(result, contracts, doc,
                                           ask=True, default=False,
                                           out_dir=self.out)

        seq = list(answers)

        def confirm(prompt=""):
            if not seq:
                raise AssertionError(f"asked one question too many: {prompt!r}")
            return seq.pop(0)

        buf = io.StringIO()
        with redirect_stdout(buf):
            bundle = run_full.run_full(
                doc, str(_support.CLEAN_RESPONSES), contracts, "SEQ", TS,
                live=False, decide_live=decide, out_dir=self.out,
                confirm_fn=confirm)
        return bundle, buf.getvalue()

    def test_a_settled_session_says_so_and_keeps_the_gate_word(self):
        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        (doc / "empty.pdf").unlink()
        bundle, text = self.run_session(doc, ("no", "yes", "yes"))
        self.assertIn("Nothing is pending. The doc check is settled.",
                      bundle["recap"])
        # The recorded state keeps the exact word the harmonization-prep
        # gate string-matches.
        self.assertEqual("PROCEED", bundle["state"])

    def test_a_left_over_file_is_named_with_its_reason(self):
        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        bundle, text = self.run_session(doc, ("no", "yes", "yes"))
        recap = bundle["recap"]
        self.assertIn(f"filed {AR} as {AR_FILED}.", recap)
        self.assertIn("Still pending:", recap)
        pending = recap.split("Still pending:")[1]
        self.assertIn("empty.pdf", pending)

    def test_a_declined_rename_reads_as_still_open(self):
        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        bundle, text = self.run_session(doc, ("no", "no", "yes"))
        recap = bundle["recap"]
        self.assertIn(f"filed {Q} as {Q_FILED}.", recap)
        self.assertIn("declined this session, still open: "
                      f"Rename {AR}", recap)
        # One listing per matter: the declined step does not also stand
        # in the proposed list.
        self.assertNotIn(f"proposed: Rename {AR}", recap)


class TestMaxModelCallsThreading(unittest.TestCase):
    """The --max-model-calls flag reaches the provider through the read
    path, and the budget refusal exits 2 REFUSED."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def test_run_full_assigns_the_cap_to_the_provider(self):
        class StubProvider(response_provider.FixtureProvider):
            def __init__(self, responses):
                super().__init__(responses)
                self.cached_only = False
                self.max_model_calls = None

        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        provider = StubProvider(
            json.loads(_support.CLEAN_RESPONSES.read_text()))
        with redirect_stdout(io.StringIO()):
            run_full.run_full(
                doc, None, contracts_mod.load_contracts(), "SEQ", TS,
                live=False, provider=provider, max_model_calls=5)
        self.assertEqual(5, provider.max_model_calls)

    def test_main_threads_the_flag_into_the_read_path(self):
        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        captured: list = []
        real = run_read_path.run_read_path

        def spy(*args, **kwargs):
            captured.append(kwargs.get("max_model_calls"))
            return real(*args, **kwargs)

        out = self.tmp / "out"
        with mock.patch.object(run_full.run_read_path, "run_read_path",
                               spy), redirect_stdout(io.StringIO()):
            code = run_full.main(
                ["--doc-dir", str(doc),
                 "--responses", str(_support.CLEAN_RESPONSES),
                 "--out", str(out), "--run-id", "SEQ",
                 "--timestamp", TS, "--no-ask", "--max-model-calls", "3"])
        self.assertEqual(0, code)
        self.assertEqual(3, captured[0])

    def test_a_budget_refusal_exits_two_refused(self):
        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        out = self.tmp / "out"

        def refuse(*args, **kwargs):
            raise model_adapter.CallBudgetExceeded(
                "call budget: the run would exceed 0 model calls")

        err = io.StringIO()
        with mock.patch.object(run_full.run_read_path, "run_read_path",
                               refuse), redirect_stdout(io.StringIO()), \
                redirect_stderr(err):
            code = run_full.main(
                ["--doc-dir", str(doc),
                 "--responses", str(_support.CLEAN_RESPONSES),
                 "--out", str(out), "--run-id", "SEQ",
                 "--timestamp", TS, "--no-ask", "--max-model-calls", "0"])
        self.assertEqual(2, code)
        self.assertIn("REFUSED:", err.getvalue())
        self.assertIn("call budget", err.getvalue())


if __name__ == "__main__":
    unittest.main()
