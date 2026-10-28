#!/usr/bin/env python3
"""Tests for the yes-to-outcome chain in run_full.

The contracts under test:

  * A yes covers one sentence. Filing moves a file only under the exact
    name and destination the person approved, and a proposal the re-read
    changed or withdrew is said out loud and logged as not filed.
  * The audit log never claims ``action: filed`` about a file that did
    not move: a declined rename reads as skipped.
  * A rename question is not asked while the batch stays blocked,
    because filing would refuse the yes.
  * The failure paths keep the record: a filesystem fault at a refresh
    cannot cost the run entry, a failed filing still refreshes the
    recorded state, the failure-path agent reads a fresh offer list,
    and a waiver that fails to record leaves a log entry.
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
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import _support  # noqa: E402

_support.ensure_clean_fixtures()

import contracts as contracts_mod  # noqa: E402
import doc_check  # noqa: E402
import response_provider  # noqa: E402
import run_full  # noqa: E402
import ui  # noqa: E402

AR = "GEO_2024_LFS_annual_report.pdf"
AR_FILED = "GEO_2024_LFS_AR-Main.pdf"
Q = "GEO_2024_LFS_household_questionnaire.pdf"
Q_FILED = "GEO_2024_LFS_Q-Household.pdf"


class FakeLog:
    def __init__(self):
        self.entries = []

    def record(self, kind, **fields):
        self.entries.append({"kind": kind, **fields})

    def of_kind(self, kind):
        return [e for e in self.entries if e["kind"] == kind]


class FlippingProvider(response_provider.FixtureProvider):
    """A fixture provider whose answer changes from the second read on.

    A live model can answer a refresh differently than the first read.
    This provider models that flap at the same seam the live provider
    uses, per file, deterministically.
    """

    def __init__(self, responses, flips):
        super().__init__(responses)
        self._flips = dict(flips)
        self._counts: dict[str, int] = {}

    def get(self, packet):
        response = dict(super().get(packet))
        name = str(response.get("current_file_name") or "")
        count = self._counts.get(name, 0) + 1
        self._counts[name] = count
        if count >= 2 and name in self._flips:
            response.update(self._flips[name])
        return response


class CliCase(unittest.TestCase):
    """Run the real CLI on a copy of the clean fixture survey."""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def survey(self) -> Path:
        return _support.copy_clean_survey(self.tmp) / "Doc"

    def run_cli(self, doc: Path, extra: list[str], answers,
                responses: Path | None = None):
        """Scripted answers, one per prompt, in order.

        An answer may be a callable; it runs when its prompt appears and
        its return value is the typed answer. That is how a test changes
        the disk between a question and the filing. A script shorter
        than the prompts fails the test, which pins the prompt count.
        """
        out = self.tmp / "out"
        argv = ["--doc-dir", str(doc),
                "--responses", str(responses or _support.CLEAN_RESPONSES),
                "--out", str(out), "--run-id", "YESA",
                "--timestamp", "1970-01-01T00:00:00Z", *extra]
        asked: list[str] = []
        seq = list(answers)

        def fake_input(prompt=""):
            if not seq:
                raise AssertionError(f"asked one question too many: {prompt!r}")
            asked.append(prompt)
            answer = seq.pop(0)
            if callable(answer):
                answer = answer()
            return answer

        buf = io.StringIO()
        with mock.patch("builtins.input", fake_input), redirect_stdout(buf):
            code = run_full.main(argv)
        return code, buf.getvalue(), asked

    def log_entries(self) -> list[dict]:
        path = self.tmp / "out" / "doc_log.jsonl"
        return [json.loads(line) for line
                in path.read_text().splitlines() if line.strip()]

    def audit_entries(self) -> list[dict]:
        path = self.tmp / "out" / "doc_actions_YESA.log"
        return json.loads(path.read_text())


class InteractiveCase(CliCase):
    """Drive run_full.run_full directly, with an injected provider."""

    def run_interactive(self, doc: Path, provider, answers):
        """Scripted answers, one per prompt, in order.

        An answer may be a callable; it runs when its prompt appears and
        its return value is the typed answer. That is how a test changes
        the disk between two questions of one session.
        """
        out = self.tmp / "out"
        contracts = self.contracts

        def decide(result):
            return run_full.screen_and_ask(result, contracts, doc,
                                           ask=True, default=False,
                                           out_dir=out)

        seq = list(answers)

        def confirm(prompt=""):
            if not seq:
                raise AssertionError(f"asked one question too many: {prompt!r}")
            answer = seq.pop(0)
            if callable(answer):
                answer = answer()
            return answer

        buf = io.StringIO()
        with redirect_stdout(buf):
            bundle = run_full.run_full(
                doc, str(_support.CLEAN_RESPONSES), contracts, "YESA",
                "1970-01-01T00:00:00Z", live=False, provider=provider,
                decide_live=decide, out_dir=out, confirm_fn=confirm)
        return bundle, buf.getvalue()

    def twin_answers(self, doc: Path, *tail):
        """Answers that plant a filed byte-copy of the annual report at
        the agent question, then play ``tail``.

        The twin lands mid-session, so its archive offer joins the plan
        at the phase-6 rebuild, AFTER the phase-3 archives. The refresh
        that follows a phase-6 archive then runs after the rename
        approval, which is where a proposal can still drift away from an
        approved sentence. Planting the twin in setUp no longer models
        that: the seven-phase session re-reads after a phase-3 archive
        and rebuilds the plan, so the person would be asked about the
        drifted sentence instead. (Declared with the sequenced-session
        change; the assertions are unchanged.)
        """
        def plant_then_no():
            shutil.copyfile(doc / AR, doc / "Technical" / AR_FILED)
            return "no"

        return (plant_then_no, *tail)


class TestApprovedSentenceIsTheOnlyFiling(InteractiveCase):
    """Finding C6: a yes covers one sentence, not whatever a re-read
    proposes afterwards."""

    def test_a_drifted_proposal_is_dropped_said_and_logged(self):
        doc = self.survey()
        provider = FlippingProvider(
            json.loads(_support.CLEAN_RESPONSES.read_text()),
            {Q: {"descriptor": "Individual"}})
        # Agent no (planting the twin), archive yes, rename yes. The
        # approved sentence names Q-Household; the refresh after the
        # phase-6 archive proposes Q-Individual.
        bundle, text = self.run_interactive(
            doc, provider, self.twin_answers(doc, "yes", "yes"))
        # Nothing is filed under the unapproved name, and the source
        # stays in place.
        self.assertEqual([], bundle["filing"].records)
        self.assertTrue((doc / Q).is_file())
        self.assertFalse((doc / "Questionnaires"
                          / "GEO_2024_LFS_Q-Individual.pdf").exists())
        self.assertFalse((doc / "Questionnaires" / Q_FILED).exists())
        # The drop is said out loud, naming both sentences.
        self.assertIn(f"the approved rename of {Q} is not filed", text)
        self.assertIn(f"yes covered {Q_FILED} in Doc/Questionnaires", text)
        self.assertIn("GEO_2024_LFS_Q-Individual.pdf", text)
        # The drop is in the log as a not_filed record.
        not_filed = [e for e in self.log_entries()
                     if e.get("kind") == "not_filed"]
        self.assertEqual(1, len(not_filed))
        self.assertEqual("skipped", not_filed[0]["outcome"])
        self.assertEqual(Q, not_filed[0]["from"])
        self.assertIn("GEO_2024_LFS_Q-Individual.pdf", not_filed[0]["why"])
        # The audit does not claim the drifted row was filed.
        entry = next(e for e in bundle["audit_entries"]
                     if e.get("file") == Q)
        self.assertNotEqual("filed", entry["action"])
        self.assertEqual("skipped", entry["action"])
        self.assertEqual("", entry["to_name"])

    def test_an_unchanged_proposal_still_files(self):
        # The guard must not block correct work: with no drift, the
        # approved rename goes through unchanged.
        doc = self.survey()
        provider = FlippingProvider(
            json.loads(_support.CLEAN_RESPONSES.read_text()), {})
        bundle, text = self.run_interactive(
            doc, provider, self.twin_answers(doc, "yes", "yes"))
        self.assertTrue((doc / "Questionnaires" / Q_FILED).is_file())
        self.assertIn(f"done: filed {Q} as {Q_FILED}", text)


class TestWithdrawnApprovalIsSaidAndLogged(InteractiveCase):
    """Finding C5: an approved rename the refresh withdrew leaves a
    spoken line and a not_filed record, never silence."""

    def test_a_reclassified_row_is_said_and_logged(self):
        doc = self.survey()
        provider = FlippingProvider(
            json.loads(_support.CLEAN_RESPONSES.read_text()),
            {Q: {"certainty": "review"}})
        bundle, text = self.run_interactive(
            doc, provider, self.twin_answers(doc, "yes", "yes"))
        # The file stays, and the run says why.
        self.assertEqual([], bundle["filing"].records)
        self.assertTrue((doc / Q).is_file())
        self.assertIn(f"the approved rename of {Q} is not filed: the "
                      "re-read withdrew the proposal", text)
        not_filed = [e for e in self.log_entries()
                     if e.get("kind") == "not_filed"]
        self.assertEqual(1, len(not_filed))
        self.assertEqual("skipped", not_filed[0]["outcome"])
        self.assertEqual(Q, not_filed[0]["from"])
        self.assertIn("withdrew", not_filed[0]["why"])


class TestDeclinedRenameNeverReadsFiled(CliCase):
    """Finding C4: the audit may not claim ``filed`` about a declined
    rename that never moved."""

    def test_the_declined_entry_reads_skipped(self):
        doc = self.survey()
        code, text, asked = self.run_cli(doc, [], ("no", "yes", "no"))
        self.assertEqual(0, code)
        # The approved file moved; the declined one did not.
        self.assertTrue((doc / "Technical" / AR_FILED).is_file())
        self.assertTrue((doc / Q).is_file())
        by_file = {e.get("file"): e for e in self.audit_entries()}
        approved = by_file[AR]
        declined = by_file[Q]
        self.assertEqual("filed", approved["action"])
        self.assertEqual("passed", approved["verification"])
        self.assertEqual("skipped", declined["action"])
        self.assertEqual("", declined["verification"])
        self.assertEqual("", declined["to_name"])
        self.assertEqual("", declined["destination"])
        self.assertEqual("live", declined["mode"])


class TestBlockedRenamesAreNotAsked(CliCase):
    """Finding C7: after the halt-resolving archive is declined, no
    rename question collects a yes that filing must refuse.

    CHANGED (2026-10-27, check audit): a duplicate proposed name stopped
    the batch. It holds only its own files now, so this case no longer
    halts with the default contract. The guard stays for the codes that
    keep block_batch, so these tests run with the old action of the code
    and still prove the guard. The owner: "checks flag, never block"."""

    def setUp(self):
        super().setUp()
        import contracts as contracts_mod  # noqa: PLC0415

        real = contracts_mod.Contracts.blocking_action

        def action(contracts, code):
            if code == "duplicate_proposed_filename":
                return "block_batch"
            return real(contracts, code)

        patch = mock.patch.object(contracts_mod.Contracts, "blocking_action",
                                  action)
        patch.start()
        self.addCleanup(patch.stop)

    def responses_with_copy(self) -> Path:
        blob = json.loads(_support.CLEAN_RESPONSES.read_text())
        twin = dict(blob[Q])
        twin["current_file_name"] = "q_copy.pdf"
        blob["q_copy.pdf"] = twin
        path = self.tmp / "responses.json"
        path.write_text(json.dumps(blob), encoding="utf-8")
        return path

    def test_a_declined_archive_skips_the_rename_questions(self):
        doc = self.survey()
        shutil.copyfile(doc / Q, doc / "q_copy.pdf")
        responses = self.responses_with_copy()
        # Agent no, archive no. The rename questions must not follow:
        # a script this short fails the test if anything else is asked.
        code, text, asked = self.run_cli(doc, [], ("no", "no"),
                                         responses=responses)
        self.assertEqual(0, code)
        self.assertEqual(2, len(asked))
        self.assertIn("Spawn the doc-check agent?", asked[0])
        self.assertIn("Do this?", asked[1])
        self.assertIn("the batch is still blocked, so filing would "
                      "refuse this rename; not asked.", text)
        self.assertIn("Filing: NOTHING moved (batch halted).", text)
        # Nothing moved, and no yes was collected for a rename.
        self.assertTrue((doc / Q).is_file())
        self.assertTrue((doc / "q_copy.pdf").is_file())
        consents = [e for e in self.log_entries()
                    if e.get("kind") == "consent"]
        self.assertEqual([], [e for e in consents
                              if e.get("answer") == "yes"])

    def test_an_approved_archive_still_asks_the_renames(self):
        # The skip must not block correct work: a yes to the archive
        # resolves the halt, and the renames are asked as before.
        doc = self.survey()
        shutil.copyfile(doc / Q, doc / "q_copy.pdf")
        responses = self.responses_with_copy()
        code, text, asked = self.run_cli(
            doc, [], ("no", "yes", "yes", "yes"), responses=responses)
        self.assertEqual(0, code)
        self.assertEqual(4, len(asked))
        self.assertTrue((doc / "Questionnaires" / Q_FILED).is_file())
        self.assertTrue((doc / "Technical" / AR_FILED).is_file())


class TestRefreshSurvivesFilesystemFaults(CliCase):
    """Finding C2: a filesystem fault at the closing refresh must not
    cost the run and filed entries."""

    def test_an_oserror_at_the_closing_refresh_is_caught(self):
        doc = self.survey()
        real = run_full.run_read_path.run_read_path
        calls = {"n": 0}

        def flaky(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] > 1:
                raise PermissionError(
                    "[Errno 13] the sync client holds the folder")
            return real(*args, **kwargs)

        with mock.patch.object(run_full.run_read_path, "run_read_path",
                               flaky):
            code, text, asked = self.run_cli(doc, [], ("no", "yes", "yes"))
        # Both files were filed BEFORE the fault; the run must close
        # honestly on the last good read.
        self.assertEqual(0, code)
        self.assertEqual(2, calls["n"])
        self.assertTrue((doc / "Technical" / AR_FILED).is_file())
        self.assertTrue((doc / "Questionnaires" / Q_FILED).is_file())
        self.assertIn("the closing screen could not be refreshed", text)
        self.assertIn("the sync client holds the folder", text)
        entries = self.log_entries()
        kinds = [e.get("kind") for e in entries]
        self.assertIn("run", kinds)
        self.assertEqual(2, kinds.count("filed"))


class TestFailurePathAgentReadsAFreshOfferList(CliCase):
    """Finding C3: the failure-path agent offer rewrites
    proposed_actions.json before the spawn, so the agent never reads an
    offer this run already executed."""

    def test_the_spawn_time_file_omits_the_filed_action(self):
        doc = self.survey()

        def plant_then_yes():
            # The questionnaire's target appears between the yes and the
            # filing, so its filing fails mid-batch after the annual
            # report was filed.
            target = doc / "Questionnaires" / Q_FILED
            target.write_bytes(b"someone else's file")
            return "yes"

        captured = {}

        def fake_spawn(command, *args, **kwargs):
            path = self.tmp / "out" / "proposed_actions.json"
            captured["plan"] = json.loads(path.read_text())
            return SimpleNamespace(returncode=0)

        with mock.patch.object(run_full.subprocess, "run", fake_spawn):
            code, text, asked = self.run_cli(
                doc, [], ("no", "yes", plant_then_yes, "yes"))
        self.assertEqual(1, code)
        self.assertIn("plan", captured, "the agent was never spawned")
        files = [a.get("file") for a in captured["plan"]["actions"]]
        # The annual report was already filed by this run; the agent
        # must not be offered it again.
        self.assertNotIn(AR, files)
        # The failed questionnaire is still a live offer.
        self.assertIn(Q, files)


class TestFailedFilingLineIsASentence(CliCase):
    """Finding C8: the red line after a mid-batch filing failure prints
    the error sentence, never a Python dict."""

    def test_the_red_line_carries_the_error_sentence(self):
        doc = self.survey()
        report = run_full.filing_mod.FilingReport(
            mode="live", halted=False,
            failed={"from_name": AR, "original_path": "/tmp/somewhere",
                    "error": "the disk is full"},
            not_attempted=[Q])
        with mock.patch.object(run_full.filing_mod, "run_filing",
                               lambda *a, **k: report):
            code, text, asked = self.run_cli(
                doc, [], ("no", "yes", "yes", "no"))
        self.assertEqual(1, code)
        self.assertIn(f"action cannot be done: {AR}: the disk is full",
                      text)
        self.assertNotIn("{'from_name'", text)
        self.assertNotIn("original_path", text)


class TestFailedFilingStillRefreshesTheRecord(CliCase):
    """Finding C9: when the first approved filing fails and nothing else
    executed, the closing refresh still runs, so the recorded state and
    proposed_actions.json describe the disk."""

    def test_the_recorded_state_follows_the_disk(self):
        doc = self.survey()

        def plant_then_yes():
            # The annual report's target appears during its own question,
            # so the FIRST filing fails and zero files are filed.
            target = doc / "Technical" / AR_FILED
            target.write_bytes(b"someone else's file")
            return "yes"

        code, text, asked = self.run_cli(
            doc, [], ("no", plant_then_yes, "yes", "no"))
        self.assertEqual(1, code)
        # Nothing was filed and nothing else executed.
        self.assertTrue((doc / AR).is_file())
        self.assertTrue((doc / Q).is_file())
        # The closing screen ran again and saw the collision.
        # CHANGED (2026-10-27, check audit): the collision gave BLOCKED, and
        # no rename stood as an offer. It holds only the annual report now
        # (REVIEW), and the stale offer of that file left the plan.
        self.assertEqual(2, text.count("Doc check for GEO_2024_LFS:"))
        runs = [e for e in self.log_entries() if e.get("kind") == "run"]
        self.assertEqual(1, len(runs))
        self.assertEqual("REVIEW", runs[0]["state"])
        plan = json.loads((self.tmp / "out"
                           / "proposed_actions.json").read_text())
        self.assertEqual("REVIEW", plan["state"])
        renamed = [a.get("file") for a in plan["actions"]
                   if a.get("kind") == "rename"]
        self.assertNotIn(AR, renamed)


class TestFailedWaiverWriteIsLogged(unittest.TestCase):
    """Finding C13: a waiver that fails to record leaves a log record of
    the attempt, so the typed yes and its reason survive."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.doc = self.tmp / "THA_2003_LFS-Q1" / "Doc"
        self.doc.mkdir(parents=True)
        self.waivers = self.tmp / "THA_2003_LFS-Q1" / "metadata" / "waivers.json"
        self.waivers.parent.mkdir(parents=True)
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_corrupt_waivers_file_still_logs_the_attempt(self):
        target = self.doc / "old_year.pdf"
        target.write_bytes(b"survey bytes")
        self.waivers.write_text("this is not json", encoding="utf-8")
        rows = [{
            "original_filename": "old_year.pdf",
            "original_path": str(target),
            "recommended_action": "needs_human",
            "blocking_conditions": ["document_year_mismatch"],
            "evidence_summary": "",
        }]
        log = FakeLog()
        answers = iter(("w", "the year note is wrong"))
        with redirect_stdout(io.StringIO()):
            changed = run_full.ask_year_questions(
                lambda: rows, self.doc, self.waivers,
                lambda prompt="": next(answers), log, lambda: None)
        self.assertFalse(changed)
        self.assertEqual([], log.of_kind("waived"))
        attempts = log.of_kind("not_waived")
        self.assertEqual(1, len(attempts))
        self.assertEqual("failed", attempts[0]["outcome"])
        self.assertEqual("Doc/old_year.pdf", attempts[0]["file"])
        self.assertEqual("the year note is wrong", attempts[0]["reason"])
        self.assertIn("waivers.json", attempts[0]["why"])


if __name__ == "__main__":
    unittest.main()
