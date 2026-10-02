#!/usr/bin/env python3
"""Tests for the settled-Doc promotion offer at the doc-check close.

The contracts under test, both directions:

  * A settled sitting offers once, and a yes copies with the filing
    discipline, verifies by sha256, logs one entry per file plus one
    summary entry, and the recap says Done. The master tree is
    byte-identical before and after: the promotion is a COPY, never a
    move.
  * A no logs a consent decline, the recap says pending, and the offer
    returns on the next settled run through the third interactive
    trigger in screen_and_ask.
  * A non-PROCEED close never offers. A run with ask=False (--live and
    --no-ask both set it) never becomes interactive for the promotion,
    so it never reaches the offer.
  * A different file at the target is held and reported while the rest
    still copy. A nested folder and a symlink never copy. Doc/Archive
    never copies. A target-only file survives byte-identical.
  * Missing and ambiguous _A_GLD siblings are refused with one plain
    sentence; --gld-dir chooses among several candidates.
  * An answer that never arrives (EOF, a run with no keyboard) is
    logged as skipped with the reason, never as a decline nobody made.
  * The summary log entry has its own kind, never "run", so the
    harmonization-prep gate cannot read it as a check state.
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

import _support  # noqa: E402,F401  (path setup)

import contracts as contracts_mod  # noqa: E402
import doc_check  # noqa: E402
import filing  # noqa: E402
import run_full  # noqa: E402
import ui  # noqa: E402

TS = "1970-01-01T00:00:00Z"
MASTER = "GEO_2024_LFS_V01_M"
GLD = "GEO_2024_LFS_V01_M_V01_A_GLD"
Q_FILED = "GEO_2024_LFS_Q-Household.pdf"


def hash_tree(root: Path) -> dict[str, str]:
    """Every file under ``root`` with its sha256, keyed by relative path."""
    from vendored import sha256_file

    return {p.relative_to(root).as_posix(): sha256_file(p)
            for p in sorted(root.rglob("*")) if p.is_file()}


class PromotionCase(unittest.TestCase):
    """A settled master survey beside a harmonized sibling."""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "out"
        self.metadata = self.tmp / "metadata"
        self.metadata.mkdir()
        self.master = self.tmp / MASTER
        self.doc = self.master / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        (self.doc / "Questionnaires" / Q_FILED).write_bytes(b"%PDF q pages")
        self.readme = self.contracts.readme_filename()
        (self.doc / "Technical" / self.readme).write_text(
            "From the NSO.", encoding="utf-8")
        self.gld = self.tmp / GLD
        self.gld.mkdir()
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def run_session(self, answers, ask=True, default=False, gld_dir=None):
        contracts = self.contracts

        def decide(result):
            return run_full.screen_and_ask(
                result, contracts, self.doc, ask=ask, default=default,
                out_dir=self.out, metadata_dir=self.metadata,
                gld_dir=gld_dir)

        seq = list(answers)
        asked_prompts: list[str] = []

        def confirm(prompt=""):
            if not seq:
                raise AssertionError(f"asked one question too many: {prompt!r}")
            asked_prompts.append(prompt)
            answer = seq.pop(0)
            if callable(answer):
                answer = answer()
            return answer

        buf = io.StringIO()
        with redirect_stdout(buf):
            bundle = run_full.run_full(
                self.doc, None, contracts, "PROMO", TS, live=default,
                decide_live=decide, out_dir=self.out, confirm_fn=confirm,
                metadata_dir=self.metadata, gld_dir=gld_dir)
        self.assertEqual([], seq, "the script left unplayed answers")
        return bundle, buf.getvalue(), asked_prompts

    def log_entries(self) -> list[dict]:
        path = self.metadata / "doc_log.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line
                in path.read_text().splitlines() if line.strip()]

    def screen_block(self):
        blob = json.loads((self.out / "doc_check_screen.json").read_text())
        return blob.get("promotion")


class TestYesCopiesAndLogs(PromotionCase):
    def test_settled_sitting_offers_and_yes_copies_verifies_and_logs(self):
        before = hash_tree(self.master)
        bundle, text, prompts = self.run_session(["y"])

        self.assertTrue(bundle["asked"])
        self.assertIn("The doc check is settled. Copy Doc into "
                      f"{GLD}/Doc? 2 file(s) to copy, 0 already there "
                      "and identical. Nothing in the master moves or "
                      "changes.", text)
        self.assertEqual(["  Copy them now? (y/n): "], prompts)

        # The copies landed, byte-identical to the source.
        self.assertEqual(
            hash_tree(self.doc), hash_tree(self.gld / "Doc"))
        # The master is read-only throughout: byte-identical after.
        self.assertEqual(before, hash_tree(self.master))

        promoted = [e for e in self.log_entries()
                    if e.get("kind") == "doc_promoted"]
        self.assertEqual(2, len(promoted))
        for entry in promoted:
            self.assertTrue(entry["verified"])
            self.assertEqual(64, len(entry["sha256"]))
            self.assertTrue(entry["to"].startswith(f"{GLD}/Doc/"))
        summaries = [e for e in self.log_entries()
                     if e.get("kind") == "doc_promotion"]
        self.assertEqual(1, len(summaries))
        self.assertEqual(2, summaries[0]["copied"])
        # The summary is NEVER a "run" entry: the harmonization-prep
        # gate reads the newest kind=="run" state and must not see it.
        self.assertNotEqual("run", summaries[0]["kind"])

        self.assertIn(f"copied the settled Doc into {GLD}/Doc "
                      "(2 file(s), verified).", bundle["recap"])
        block = self.screen_block()
        self.assertEqual("copied", block["outcome"])
        self.assertEqual(0, block["to_copy"])

    def test_second_run_after_the_copy_is_not_interactive(self):
        self.run_session(["y"])
        bundle, _, prompts = self.run_session([])
        self.assertFalse(bundle["asked"])
        self.assertEqual([], prompts)


class TestNoAndTheReturningOffer(PromotionCase):
    def test_no_logs_the_decline_and_the_offer_returns(self):
        bundle, text, _ = self.run_session(["n"])
        self.assertIn("not copied. The offer returns on the next "
                      "settled run.", text)
        self.assertEqual([], list((self.gld).rglob("*")))
        declines = [e for e in self.log_entries()
                    if e.get("kind") == "consent"
                    and e.get("question") == doc_check.PROMOTION_QUESTION]
        self.assertEqual(1, len(declines))
        self.assertEqual("no", declines[0]["answer"])
        self.assertEqual("declined", declines[0]["outcome"])
        self.assertIn(doc_check.PROMOTION_PENDING_REASON, bundle["recap"])
        self.assertEqual("declined", self.screen_block()["outcome"])
        self.assertGreater(self.screen_block()["to_copy"], 0)

        # The next settled run asks again: the third trigger makes an
        # already-settled survey interactive while the copy is owed.
        bundle, text, prompts = self.run_session(["y"])
        self.assertTrue(bundle["asked"])
        self.assertEqual(["  Copy them now? (y/n): "], prompts)
        self.assertTrue((self.gld / "Doc" / "Questionnaires"
                         / Q_FILED).is_file())

    def test_eof_is_logged_as_skipped_not_as_a_decline(self):
        def eof():
            raise EOFError

        bundle, _, _ = self.run_session([eof])
        self.assertEqual([], list(self.gld.rglob("*")))
        skipped = [e for e in self.log_entries()
                   if e.get("kind") == "doc_promotion"]
        self.assertEqual(1, len(skipped))
        self.assertEqual("skipped", skipped[0]["outcome"])
        self.assertEqual("no keyboard", skipped[0]["why"])
        self.assertEqual([], [e for e in self.log_entries()
                              if e.get("kind") == "consent"])
        self.assertIn(doc_check.PROMOTION_PENDING_REASON, bundle["recap"])


class TestTheOfferNeverFires(PromotionCase):
    def test_a_non_proceed_close_never_offers(self):
        # CHANGED (2026-10-01, no questionnaire is a flag): the fixture
        # made REVIEW by removing the only questionnaire. No questionnaire
        # is no longer a REVIEW reason. The owner: "we have to let the
        # agent decide where to look not impose that it should look for
        # the questionnaire". A Doc subfolder outside the GLD tree makes
        # REVIEW now, and the assertions do not change: REVIEW never
        # offers.
        (self.doc / "Extra").mkdir()
        (self.doc / "Extra" / "notes.pdf").write_bytes(b"%PDF extra")
        bundle, _, prompts = self.run_session([])
        self.assertEqual("REVIEW", bundle["state"])
        self.assertNotEqual("PROCEED", bundle["state"])
        self.assertFalse(bundle["asked"])
        self.assertEqual([], prompts)
        self.assertEqual([], list(self.gld.rglob("*")))

    def test_ask_false_never_reaches_the_offer(self):
        # --live and --no-ask both pass ask=False, so neither becomes
        # interactive and neither can reach the offer. This is the
        # structural exclusion; the keyboardless EOF case is above.
        bundle, _, prompts = self.run_session([], ask=False)
        self.assertFalse(bundle["asked"])
        self.assertEqual([], prompts)
        self.assertEqual([], list(self.gld.rglob("*")))


class TestWhatCopiesAndWhatHolds(PromotionCase):
    def test_a_different_file_at_the_target_is_held_and_the_rest_copy(self):
        target = self.gld / "Doc" / "Questionnaires" / Q_FILED
        target.parent.mkdir(parents=True)
        target.write_bytes(b"different bytes entirely")
        bundle, text, _ = self.run_session(["y"])
        self.assertIn("held, not copied: Questionnaires/" + Q_FILED
                      + ": a different file is already at the target",
                      text)
        # The held file is untouched and the other file still copied.
        self.assertEqual(b"different bytes entirely", target.read_bytes())
        self.assertTrue((self.gld / "Doc" / "Technical"
                         / self.readme).is_file())
        summary = [e for e in self.log_entries()
                   if e.get("kind") == "doc_promotion"][0]
        self.assertEqual(1, summary["copied"])
        self.assertEqual(1, summary["held"])

    def test_archive_nested_folders_and_symlinks_never_copy(self):
        archive = self.doc / "Archive"
        archive.mkdir()
        (archive / "old.pdf").write_bytes(b"superseded")
        nested = self.doc / "Questionnaires" / "nested"
        nested.mkdir()
        (nested / "inner.txt").write_text("nobody reviewed this")
        outside = self.tmp / "outside.txt"
        outside.write_text("bytes from outside the reviewed tree")
        (self.doc / "Technical" / "link.txt").symlink_to(outside)

        _, text, _ = self.run_session(["y"])
        self.assertIn("held, not copied: Questionnaires/nested: a nested "
                      "folder was not reviewed by the doc check", text)
        self.assertIn("held, not copied: Technical/link.txt: a symlink "
                      "is never followed or copied", text)
        copied = {p.relative_to(self.gld).as_posix()
                  for p in self.gld.rglob("*") if p.is_file()}
        self.assertEqual({f"Doc/Questionnaires/{Q_FILED}",
                          f"Doc/Technical/{self.readme}"}, copied)

    def test_a_waived_file_at_the_top_of_doc_copies_too(self):
        # Driven through offer_promotion directly: the fixture
        # classifier has no canned answer for a stray file, and the
        # waiver handling is the offer's own business either way.
        stray = self.doc / "annex_notes.txt"
        stray.write_text("the 2024 annex, accepted as it is")
        from vendored import sha256_file
        waivers_path = self.metadata / "waivers.json"
        waivers_path.write_text(json.dumps({
            "waivers": [{"target": "Doc/annex_notes.txt",
                         "sha256": sha256_file(stray),
                         "reason": "accepted as it is"}]}))
        session: dict = {}
        with redirect_stdout(io.StringIO()):
            run_full.offer_promotion(self.doc, waivers_path, None,
                                     confirm=lambda _: "y", log=None,
                                     session=session)
        landed = self.gld / "Doc" / "annex_notes.txt"
        self.assertTrue(landed.is_file())
        self.assertEqual(stray.read_bytes(), landed.read_bytes())
        # The waived source stays in the master: a copy, not a move.
        self.assertTrue(stray.is_file())

    def test_a_target_only_file_survives_byte_identical(self):
        extra = self.gld / "Doc" / "Technical" / "GLD_notes.txt"
        extra.parent.mkdir(parents=True)
        extra.write_text("written in the adaptation")
        _, text, _ = self.run_session(["y"])
        self.assertIn("in the adaptation only, left untouched: "
                      "Technical/GLD_notes.txt", text)
        self.assertEqual("written in the adaptation", extra.read_text())
        # Never treated as pending: the block counts it apart.
        block = self.screen_block()
        self.assertEqual(1, block["target_only"])
        self.assertEqual(0, block["to_copy"])


class TestDiscovery(PromotionCase):
    def test_a_missing_gld_folder_is_one_plain_line_and_no_trigger(self):
        shutil.rmtree(self.gld)
        # An already-settled survey with no sibling never turns
        # interactive for the promotion.
        bundle, _, prompts = self.run_session([])
        self.assertFalse(bundle["asked"])
        self.assertEqual([], prompts)
        # At an interactive close the offer is replaced by one plain
        # line naming what was looked for.
        session: dict = {}
        buf = io.StringIO()
        with redirect_stdout(buf):
            run_full.offer_promotion(self.doc, None, self.out,
                                     confirm=None, log=None,
                                     session=session)
        self.assertIn(f"looked for a sibling named {MASTER}_V##_A_GLD",
                      buf.getvalue())
        self.assertEqual({}, session)

    def test_two_candidates_refuse_and_gld_dir_chooses(self):
        second = self.tmp / "GEO_2024_LFS_V01_M_V02_A_GLD"
        second.mkdir()
        session: dict = {}
        buf = io.StringIO()
        with redirect_stdout(buf):
            run_full.offer_promotion(self.doc, None, self.out,
                                     confirm=None, log=None,
                                     session=session)
        text = buf.getvalue()
        self.assertIn("more than one harmonized folder matches", text)
        self.assertIn(GLD, text)
        self.assertIn("GEO_2024_LFS_V01_M_V02_A_GLD", text)
        self.assertIn("--gld-dir", text)
        self.assertEqual([], list(self.gld.rglob("*")))

        # --gld-dir picks one, and the copy lands there.
        bundle, text, _ = self.run_session(["y"], gld_dir=second)
        self.assertTrue(bundle["asked"])
        self.assertTrue((second / "Doc" / "Questionnaires"
                         / Q_FILED).is_file())
        self.assertEqual([], list(self.gld.rglob("*")))

    def test_a_misnamed_sibling_is_not_a_candidate(self):
        # The loose endswith rule would pick this folder up; the
        # full-match rule must not.
        shutil.rmtree(self.gld)
        (self.tmp / "CCC_2024_SURVEY_V01_M_A_GLD").mkdir()
        target, problem = doc_check.find_promotion_target(self.doc)
        self.assertIsNone(target)
        self.assertIn("no harmonized folder was found", problem)

    def test_a_non_master_parent_refuses(self):
        harmonized_doc = self.gld / "Doc"
        harmonized_doc.mkdir()
        target, problem = doc_check.find_promotion_target(harmonized_doc)
        self.assertIsNone(target)
        self.assertIn("is not a master (_M) folder", problem)

    def test_a_non_master_parent_closes_quietly(self):
        # run_readiness's doc_dir fallbacks can hand run_full a Doc
        # with no _M parent. The close says nothing about a promotion
        # there.
        plain = self.tmp / "some_survey"
        plain_doc = plain / "Doc"
        plain_doc.mkdir(parents=True)
        session: dict = {}
        buf = io.StringIO()
        with redirect_stdout(buf):
            run_full.offer_promotion(plain_doc, None, self.out,
                                     confirm=None, log=None,
                                     session=session)
        self.assertEqual("", buf.getvalue())
        self.assertEqual({}, session)


class TestTheCopyEngine(PromotionCase):
    def test_a_verification_mismatch_keeps_the_source_and_removes_the_copy(self):
        src = self.doc / "Questionnaires" / Q_FILED
        dst = self.gld / "Doc" / "Questionnaires" / Q_FILED

        def corrupting_copy(source, target):
            Path(target).write_bytes(b"corrupted in flight")

        with mock.patch("shutil.copyfile", corrupting_copy):
            with self.assertRaises(filing.VerificationError):
                doc_check.promotion_copy(src, dst)
        self.assertFalse(dst.exists())
        self.assertEqual(b"%PDF q pages", src.read_bytes())

    def test_a_locked_file_is_held_with_the_plain_sentence_and_the_rest_copy(self):
        manifest = doc_check.promotion_manifest(self.doc, self.gld, {})
        self.assertEqual(2, len(manifest.to_copy))
        locked_name = manifest.to_copy[0][2]
        real = doc_check.promotion_copy

        def sometimes_locked(src, dst):
            if Path(src).name == Path(locked_name).name:
                raise PermissionError(13, "locked", str(src))
            return real(src, dst)

        with mock.patch.object(doc_check, "promotion_copy",
                               sometimes_locked):
            summary = doc_check.run_promotion(manifest)
        self.assertEqual(1, len(summary["records"]))
        self.assertEqual(1, len(summary["held_now"]))
        shown, why = summary["held_now"][0]
        self.assertEqual(locked_name, shown)
        self.assertIn("is open in", why)
        self.assertIn("say yes again", why)


if __name__ == "__main__":
    unittest.main()
