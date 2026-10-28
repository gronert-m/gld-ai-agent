"""Write-path (filing) tests.

Every test that touches disk operates on a COPY in a tempdir; the committed
fixtures are never modified. No network, no model call (fixture responses only).
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()
_support.ensure_clean_fixtures()

from contracts import load_contracts
from vendored import sha256_file
import filing as filing_mod
import run_full


def hash_tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


class TestFilingCleanFixture(unittest.TestCase):
    def test_live_run_files_and_renames_auto_file_documents(self):
        c = load_contracts()
        committed_before = hash_tree(_support.CLEAN_SURVEY)

        with tempfile.TemporaryDirectory() as base:
            survey_root = _support.copy_clean_survey(Path(base))
            doc = survey_root / "Doc"

            # Source auto_file documents present in Doc/ before the run.
            src_q = doc / "GEO_2024_LFS_household_questionnaire.pdf"
            src_ar = doc / "GEO_2024_LFS_annual_report.pdf"
            src_needs_human = doc / "empty.pdf"
            self.assertTrue(src_q.is_file())
            self.assertTrue(src_ar.is_file())
            q_hash = sha256_file(src_q)
            ar_hash = sha256_file(src_ar)
            needs_human_hash = sha256_file(src_needs_human)

            with tempfile.TemporaryDirectory() as out:
                bundle = run_full.run_full(
                    doc, _support.CLEAN_RESPONSES, c, "LIVE", "1970-01-01T00:00:00Z", live=True,
                )
                paths = run_full._write_outputs(
                    bundle["result"], bundle["audit_entries"], Path(out), "LIVE"
                )
                audit = __import__("json").loads(Path(paths["audit"]).read_text())

            # Targets: renamed and moved into the right subfolders.
            dst_q = doc / "Questionnaires" / "GEO_2024_LFS_Q-Household.pdf"
            dst_ar = doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
            self.assertTrue(dst_q.is_file(), "questionnaire not filed into Doc/Questionnaires")
            self.assertTrue(dst_ar.is_file(), "annual report not filed into Doc/Technical")

            # Content preserved through the move (byte-for-byte).
            self.assertEqual(sha256_file(dst_q), q_hash)
            self.assertEqual(sha256_file(dst_ar), ar_hash)

            # Originals are gone from Doc/.
            self.assertFalse(src_q.exists(), "original questionnaire still in Doc/")
            self.assertFalse(src_ar.exists(), "original annual report still in Doc/")

            # needs_human file untouched (same place, same content).
            self.assertTrue(src_needs_human.exists(), "needs_human file was moved")
            self.assertEqual(sha256_file(src_needs_human), needs_human_hash)

            # ReadMe untouched.
            readme = doc / "Technical" / c.readme_filename()
            self.assertTrue(readme.is_file())

            # Audit log: the two filed entries show verification passed, mode live.
            filed = [e for e in audit if e["action"] == "filed"]
            self.assertEqual(len(filed), 2)
            for e in filed:
                self.assertEqual(e["mode"], "live")
                self.assertEqual(e["verification"], "passed")
                self.assertIn(e["destination"], ("Doc/Questionnaires", "Doc/Technical"))
                self.assertTrue(e["to_name"].startswith("GEO_2024_LFS_"))
                self.assertNotEqual(e["from_name"], e["to_name"])

            # The needs_human entry is routed_to_human, not filed.
            routed = [e for e in audit if e["file"] == "empty.pdf"]
            self.assertEqual(len(routed), 1)
            self.assertEqual(routed[0]["action"], "routed_to_human")

            # The filing report verified both moves by hash.
            report = bundle["filing"]
            self.assertEqual(len(report.records), 2)
            for rec in report.records:
                self.assertTrue(rec["verified"])
                self.assertEqual(rec["from_hash"], rec["to_hash"])

        # The committed clean fixture is byte-for-byte unchanged.
        self.assertEqual(committed_before, hash_tree(_support.CLEAN_SURVEY))

    def test_dry_run_moves_nothing(self):
        c = load_contracts()
        with tempfile.TemporaryDirectory() as base:
            survey_root = _support.copy_clean_survey(Path(base))
            doc = survey_root / "Doc"
            before = hash_tree(survey_root)

            bundle = run_full.run_full(
                doc, _support.CLEAN_RESPONSES, c, "DRY", "1970-01-01T00:00:00Z", live=False,
            )

            # Nothing moved.
            self.assertEqual(before, hash_tree(survey_root))
            # Dry-run reports intended moves but verification stays empty.
            report = bundle["filing"]
            self.assertEqual(len(report.records), 2)
            self.assertEqual(report.filed_files, set())
            filed = [e for e in bundle["audit_entries"] if e["action"] == "filed"]
            self.assertEqual(len(filed), 2)
            for e in filed:
                self.assertEqual(e["mode"], "dry_run")
                self.assertEqual(e["verification"], "")


class TestReserveTarget(unittest.TestCase):
    def test_reserve_target_refuses_existing(self):
        with tempfile.TemporaryDirectory() as base:
            existing = Path(base) / "already_here.pdf"
            existing.write_bytes(b"content")
            with self.assertRaises(filing_mod.TargetExistsError):
                filing_mod.reserve_target(existing)

    def test_reserve_target_allows_free_path(self):
        with tempfile.TemporaryDirectory() as base:
            free = Path(base) / "free.pdf"
            # Should not raise.
            filing_mod.reserve_target(free)

    def test_file_one_never_overwrites(self):
        with tempfile.TemporaryDirectory() as base:
            src = Path(base) / "src.pdf"
            src.write_bytes(b"source content")
            dst = Path(base) / "dst.pdf"
            dst.write_bytes(b"existing target")
            with self.assertRaises(filing_mod.TargetExistsError):
                filing_mod.file_one(src, dst)
            # Both files intact, nothing overwritten.
            self.assertEqual(src.read_bytes(), b"source content")
            self.assertEqual(dst.read_bytes(), b"existing target")


class TestFileOneVerification(unittest.TestCase):
    def test_verification_failure_keeps_source(self):
        with tempfile.TemporaryDirectory() as base:
            src = Path(base) / "src.pdf"
            src.write_bytes(b"the real source bytes")
            dst = Path(base) / "sub" / "dst.pdf"

            # Simulate a corrupted copy: the temp file gets DIFFERENT content,
            # so the sha256 verification must fail.
            original_copy = filing_mod._copy_file

            def bad_copy(s: Path, tmp: Path) -> None:
                Path(tmp).write_bytes(b"corrupted different bytes")

            filing_mod._copy_file = bad_copy
            try:
                with self.assertRaises(filing_mod.VerificationError):
                    filing_mod.file_one(src, dst)
            finally:
                filing_mod._copy_file = original_copy

            # Source is NOT deleted.
            self.assertTrue(src.exists(), "source removed despite failed verification")
            self.assertEqual(src.read_bytes(), b"the real source bytes")
            # The bad destination was cleaned up (no partial left behind).
            self.assertFalse(dst.exists(), "bad destination left in place")

    def test_verification_success_moves_and_removes_source(self):
        with tempfile.TemporaryDirectory() as base:
            src = Path(base) / "src.pdf"
            payload = b"a genuine document payload"
            src.write_bytes(payload)
            dst = Path(base) / "sub" / "dst.pdf"

            record = filing_mod.file_one(src, dst)

            self.assertTrue(record["verified"])
            self.assertEqual(record["from_hash"], record["to_hash"])
            self.assertFalse(src.exists())
            self.assertTrue(dst.is_file())
            self.assertEqual(dst.read_bytes(), payload)


class TestTheSyncedDescriptorIsWritable(unittest.TestCase):
    """os.fsync maps to _commit on Windows, which rejects a read-only
    descriptor with [Errno 9] Bad file descriptor. POSIX allows fsync on
    a read-only fd, so every test here passed while the first real
    Windows filing moved nothing. This pins the writable-fd contract on
    the platforms that cannot feel the difference.
    """

    @unittest.skipIf(not hasattr(__import__("os"), "O_ACCMODE") or
                     __import__("sys").platform.startswith("win"),
                     "fcntl flag inspection is POSIX-only")
    def test_every_fsynced_descriptor_is_open_for_writing(self):
        import fcntl
        import os
        from unittest import mock

        seen: list[int] = []
        real_fsync = os.fsync

        def checking_fsync(fd):
            seen.append(fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE)
            return real_fsync(fd)

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "layout.xls"
            src.write_bytes(b"the bytes of a delivered layout file")
            dst = Path(tmp) / "Technical" / "THA_2003_LFS_DataLayout.xls"
            with mock.patch("os.fsync", checking_fsync):
                record = filing_mod.file_one(src, dst)
        self.assertTrue(record["verified"])
        self.assertTrue(seen, "file_one no longer fsyncs at all")
        for mode in seen:
            self.assertNotEqual(
                os.O_RDONLY, mode,
                "a read-only descriptor reached os.fsync; Windows _commit "
                "refuses that with EBADF and the filing halts")


def old_collision_contract():
    """The contract actions of the two collision codes before 2026-10-27.

    CHANGED (2026-10-27, check audit): duplicate_proposed_filename and
    target_filename_exists stopped the batch (block_batch). They hold only
    their own files now (route_to_human_review), so this fixture no longer
    halts with the default contract. The halt still exists for the codes
    that keep block_batch, such as readme_would_be_renamed. These tests run
    with the old actions, so they still prove that a halted batch files
    nothing. TestTheCollisionFilesTheRest shows the new default."""
    from unittest import mock  # noqa: PLC0415

    import contracts as contracts_mod  # noqa: PLC0415

    real = contracts_mod.Contracts.blocking_action

    def action(self, code):
        if code in ("duplicate_proposed_filename", "target_filename_exists"):
            return "block_batch"
        return real(self, code)

    return mock.patch.object(contracts_mod.Contracts, "blocking_action",
                             action)


class TestHaltingFixtureFilesNothing(unittest.TestCase):
    def setUp(self):
        patch = old_collision_contract()
        patch.start()
        self.addCleanup(patch.stop)

    def test_live_run_on_halting_fixture_moves_nothing(self):
        c = load_contracts()
        with tempfile.TemporaryDirectory() as base:
            # Copy the ORIGINAL halting fixture (duplicate name + pre-existing
            # target) and run a LIVE filing over the copy.
            dest_survey = Path(base) / "GEO_2024_LFS_V01_M"
            import shutil
            shutil.copytree(_support.SURVEY_ROOT, dest_survey)
            doc = dest_survey / "Doc"

            before = hash_tree(dest_survey)

            bundle = run_full.run_full(
                doc, _support.RESPONSES, c, "HALT", "1970-01-01T00:00:00Z", live=True,
            )

            # The batch halted, so filing moved NOTHING.
            self.assertTrue(bundle["result"].summary["halted"])
            self.assertTrue(bundle["filing"].halted)
            self.assertEqual(bundle["filing"].records, [])

            # The tree is byte-for-byte unchanged.
            self.assertEqual(before, hash_tree(dest_survey))

    def test_live_halted_audit_never_says_filed(self):
        """On a LIVE run that halts, NOTHING moved, so no audit entry may claim
        ``action: filed``. The would-be auto_file rows are recorded as
        ``blocked`` with the batch-stop reason and empty verification, and both
        the Doc tree and the committed fixtures stay byte-for-byte unchanged."""
        import json
        import shutil

        c = load_contracts()
        committed_before = hash_tree(_support.SURVEY_ROOT)

        with tempfile.TemporaryDirectory() as base:
            dest_survey = Path(base) / "GEO_2024_LFS_V01_M"
            shutil.copytree(_support.SURVEY_ROOT, dest_survey)
            doc = dest_survey / "Doc"
            before = hash_tree(dest_survey)

            with tempfile.TemporaryDirectory() as out:
                rc = run_full.main([
                    "--doc-dir", str(doc),
                    "--responses", str(_support.RESPONSES),
                    "--out", out,
                    "--run-id", "HALT",
                    "--live",
                ])
                # A halt is not a per-file failure: clean exit, outputs written.
                self.assertEqual(rc, 0)
                audit_path = Path(out) / "doc_actions_HALT.log"
                self.assertTrue(audit_path.is_file(), "audit log not written")
                audit = json.loads(audit_path.read_text())

            # NO entry may claim it was filed.
            filed = [e for e in audit if e["action"] == "filed"]
            self.assertEqual(filed, [], "halted live run wrongly recorded filed entries")

            # The would-be auto_file rows are blocked with the batch-stop reason
            # and empty verification (they carry a real from_name; the render's
            # own batch-stop entry has an empty from_name).
            downgraded = [
                e for e in audit
                if e["action"] == "blocked" and e["from_name"]
                and e["mode"] == "live"
            ]
            self.assertEqual(
                len(downgraded), 3,
                "the three auto_file rows should each be one blocked entry",
            )
            for e in downgraded:
                self.assertEqual(e["verification"], "")
                self.assertEqual(e["to_name"], "")
                self.assertEqual(e["destination"], "")
                self.assertTrue(
                    e["review_reason"].startswith("Batch halted:"),
                    f"blocked row lacks a batch-stop reason: {e['review_reason']!r}",
                )

            # The Doc tree is byte-for-byte unchanged.
            self.assertEqual(before, hash_tree(dest_survey))

        # The committed fixtures are byte-for-byte unchanged.
        self.assertEqual(committed_before, hash_tree(_support.SURVEY_ROOT))


class TestTheCollisionFilesTheRest(unittest.TestCase):
    """Added 2026-10-27 (check audit): with the default contract, a
    duplicate proposed name and a target name that exists hold only their
    own files. A live run files the other auto_file rows, and every file
    that was in Doc/Technical keeps its bytes. The owner: "checks flag,
    never block"."""

    def test_a_live_run_files_the_rest_and_overwrites_nothing(self):
        import shutil

        c = load_contracts()
        with tempfile.TemporaryDirectory() as base:
            dest_survey = Path(base) / "GEO_2024_LFS_V01_M"
            shutil.copytree(_support.SURVEY_ROOT, dest_survey)
            doc = dest_survey / "Doc"
            technical = {p.name: sha256_file(p)
                         for p in (doc / "Technical").iterdir()
                         if p.is_file()}
            bundle = run_full.run_full(
                doc, _support.RESPONSES, c, "REST", "1970-01-01T00:00:00Z",
                live=True)
            self.assertFalse(bundle["result"].summary["halted"])
            self.assertFalse(bundle["filing"].halted)
            self.assertTrue(bundle["filing"].records)
            for name in ("GEO_2024_LFS_isic_codes.pdf",
                         "GEO_2024_LFS_isic_codes_v2.pdf",
                         "GEO_2024_LFS_occupation_codes.pdf"):
                self.assertTrue((doc / name).is_file(), name)
            for name, digest in technical.items():
                self.assertEqual(digest,
                                 sha256_file(doc / "Technical" / name), name)


class TestFilingMidBatchFailure(unittest.TestCase):
    """A live filing run that fails on a file mid-batch must still leave an
    honest audit trail: the files filed before the failure stay recorded, the
    failing file gets one blocked/failed entry with the error, the remaining
    files are left in place, and the outputs are still written."""

    def test_live_mid_batch_failure_writes_audit_and_keeps_progress(self):
        c = load_contracts()
        committed_before = hash_tree(_support.CLEAN_SURVEY)

        with tempfile.TemporaryDirectory() as base:
            survey_root = _support.copy_clean_survey(Path(base))
            doc = survey_root / "Doc"

            # Auto_file order (from the clean fixture) is:
            #   1) GEO_2024_LFS_annual_report.pdf       -> Technical/...AR-Main.pdf
            #   2) GEO_2024_LFS_household_questionnaire.pdf -> Questionnaires/...Q-Household.pdf
            # We make the SECOND filing fail (a verification failure), so the
            # first is really filed and the second is left in place.
            src_ar = doc / "GEO_2024_LFS_annual_report.pdf"
            src_q = doc / "GEO_2024_LFS_household_questionnaire.pdf"
            self.assertTrue(src_ar.is_file())
            self.assertTrue(src_q.is_file())
            q_hash_before = sha256_file(src_q)

            real_file_one = filing_mod.file_one
            calls = {"n": 0}

            def flaky_file_one(source, dest):
                calls["n"] += 1
                if calls["n"] == 2:
                    # Simulate a real verification failure: raise WITHOUT moving
                    # the source, exactly as file_one leaves it on a bad copy.
                    raise filing_mod.VerificationError(
                        f"simulated verification failure for {Path(source).name}"
                    )
                return real_file_one(source, dest)

            filing_mod.file_one = flaky_file_one
            try:
                with tempfile.TemporaryDirectory() as out:
                    rc = run_full.main([
                        "--doc-dir", str(doc),
                        "--responses", str(_support.CLEAN_RESPONSES),
                        "--out", out,
                        "--run-id", "FAIL",
                        "--live",
                    ])
                    # Process exits nonzero to signal the failure, but only
                    # after writing outputs (no uncaught crash).
                    self.assertEqual(rc, 1)

                    audit_path = Path(out) / "doc_actions_FAIL.log"
                    md_path = Path(out) / "review_table.md"
                    self.assertTrue(audit_path.is_file(), "audit log not written")
                    self.assertTrue(md_path.is_file(), "review table not written")
                    audit = __import__("json").loads(audit_path.read_text())
            finally:
                filing_mod.file_one = real_file_one

            # The first file was actually filed and verified.
            dst_ar = doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
            self.assertTrue(dst_ar.is_file(), "first file was not actually filed")
            self.assertFalse(src_ar.exists(), "first file's source still present")

            filed = [e for e in audit if e["action"] == "filed"]
            self.assertEqual(len(filed), 1, "exactly one file should be recorded filed")
            self.assertEqual(filed[0]["file"], "GEO_2024_LFS_annual_report.pdf")
            self.assertEqual(filed[0]["mode"], "live")
            self.assertEqual(filed[0]["verification"], "passed")

            # The failing file: one blocked entry, verification failed, error set.
            blocked = [e for e in audit if e["action"] == "blocked"]
            self.assertEqual(len(blocked), 1, "failing file should have one blocked entry")
            self.assertEqual(blocked[0]["file"], "GEO_2024_LFS_household_questionnaire.pdf")
            self.assertEqual(blocked[0]["mode"], "live")
            self.assertEqual(blocked[0]["verification"], "failed")
            self.assertIn("simulated verification failure", blocked[0]["error"])

            # The failing file was left in place, unmoved and unchanged.
            self.assertTrue(src_q.exists(), "failing file's source was moved/removed")
            self.assertEqual(sha256_file(src_q), q_hash_before)
            dst_q = doc / "Questionnaires" / "GEO_2024_LFS_Q-Household.pdf"
            self.assertFalse(dst_q.exists(), "failing file landed at destination")

        # The committed clean fixture is byte-for-byte unchanged.
        self.assertEqual(committed_before, hash_tree(_support.CLEAN_SURVEY))

    def test_live_mid_batch_oserror_is_recorded_not_crashed(self):
        """A REAL I/O error (OSError: disk full / permission denied) mid-batch
        must be caught and recorded, not crash the process without an audit
        trail. This is the realistic failure the FilingError-only catch missed."""
        c = load_contracts()
        committed_before = hash_tree(_support.CLEAN_SURVEY)

        with tempfile.TemporaryDirectory() as base:
            survey_root = _support.copy_clean_survey(Path(base))
            doc = survey_root / "Doc"
            src_ar = doc / "GEO_2024_LFS_annual_report.pdf"
            src_q = doc / "GEO_2024_LFS_household_questionnaire.pdf"
            q_hash_before = sha256_file(src_q)

            real_file_one = filing_mod.file_one
            calls = {"n": 0}

            def flaky_file_one(source, dest):
                calls["n"] += 1
                if calls["n"] == 2:
                    # A plain OSError, not a FilingError: full disk / no perms.
                    raise OSError(28, "No space left on device")
                return real_file_one(source, dest)

            filing_mod.file_one = flaky_file_one
            try:
                with tempfile.TemporaryDirectory() as out:
                    rc = run_full.main([
                        "--doc-dir", str(doc),
                        "--responses", str(_support.CLEAN_RESPONSES),
                        "--out", out,
                        "--run-id", "IOERR",
                        "--live",
                    ])
                    # No uncaught crash: nonzero rc, but outputs were written.
                    self.assertEqual(rc, 1)
                    audit_path = Path(out) / "doc_actions_IOERR.log"
                    self.assertTrue(audit_path.is_file(), "audit log not written on OSError")
                    audit = __import__("json").loads(audit_path.read_text())
            finally:
                filing_mod.file_one = real_file_one

            # First file really filed; the OSError file recorded blocked/failed.
            self.assertTrue((doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").is_file())
            self.assertFalse(src_ar.exists())
            filed = [e for e in audit if e["action"] == "filed"]
            self.assertEqual(len(filed), 1)
            blocked = [e for e in audit if e["action"] == "blocked"]
            self.assertEqual(len(blocked), 1)
            self.assertEqual(blocked[0]["verification"], "failed")
            self.assertIn("No space left on device", blocked[0]["error"])
            # The failing file is untouched at its origin.
            self.assertTrue(src_q.exists())
            self.assertEqual(sha256_file(src_q), q_hash_before)

        self.assertEqual(committed_before, hash_tree(_support.CLEAN_SURVEY))


class TestRunFilingNotAttempted(unittest.TestCase):
    """When a mid-batch failure leaves later auto_file rows unattempted, they
    are reported honestly and mapped to 'skipped' in the audit (left in place,
    not moved)."""

    def test_files_after_failure_are_left_in_place_and_skipped(self):
        c = load_contracts()
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            doc_root = root / "survey"
            src_dir = doc_root / "Doc"
            src_dir.mkdir(parents=True)

            # Three auto_file sources; the SECOND one's filing will fail.
            names = ["a.pdf", "b.pdf", "c.pdf"]
            for n in names:
                (src_dir / n).write_bytes(f"payload-{n}".encode())

            rows = [
                {
                    "recommended_action": "auto_file",
                    "original_path": str(src_dir / n),
                    "original_filename": n,
                    "destination": "Doc/Technical",
                    "proposed_filename": f"filed_{n}",
                }
                for n in names
            ]

            real_file_one = filing_mod.file_one
            calls = {"n": 0}

            def flaky_file_one(source, dest):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise filing_mod.VerificationError("boom on second")
                return real_file_one(source, dest)

            filing_mod.file_one = flaky_file_one
            try:
                report = filing_mod.run_filing(
                    rows, blocking_halt=False, doc_root=doc_root, live=True
                )
            finally:
                filing_mod.file_one = real_file_one

            # First filed, second failed, third never attempted.
            self.assertEqual(report.filed_files, {"a.pdf"})
            self.assertIsNotNone(report.failed)
            self.assertEqual(report.failed["from_name"], "b.pdf")
            self.assertIn("boom on second", report.failed["error"])
            self.assertEqual(report.not_attempted, ["c.pdf"])

            # a filed (source gone, target present); b and c left in place.
            self.assertFalse((src_dir / "a.pdf").exists())
            self.assertTrue((doc_root / "Doc" / "Technical" / "filed_a.pdf").is_file())
            self.assertTrue((src_dir / "b.pdf").exists())
            self.assertTrue((src_dir / "c.pdf").exists())
            self.assertFalse((doc_root / "Doc" / "Technical" / "filed_c.pdf").exists())

            # build_audit maps the unattempted file to 'skipped'.
            base_entries = [
                {"action": "filed", "file": n, "verification": "", "mode": "dry_run",
                 "to_name": f"filed_{n}", "destination": "Doc/Technical", "error": "",
                 "review_reason": ""}
                for n in names
            ]
            audit = run_full.build_audit(base_entries, report, live=True)
            by_file = {e["file"]: e for e in audit}
            self.assertEqual(by_file["a.pdf"]["action"], "filed")
            self.assertEqual(by_file["a.pdf"]["verification"], "passed")
            self.assertEqual(by_file["b.pdf"]["action"], "blocked")
            self.assertEqual(by_file["b.pdf"]["verification"], "failed")
            self.assertEqual(by_file["b.pdf"]["error"], report.failed["error"])
            self.assertEqual(by_file["c.pdf"]["action"], "skipped")
            self.assertEqual(by_file["c.pdf"]["verification"], "")


class TestMalformedRowIsRecordedNotRaised(unittest.TestCase):
    """A bad auto_file row must not escape past the caller's report.

    Not reachable through the orchestrator today (an auto_file row requires
    every check to pass, which requires both fields), but if it ever were, an
    escaping exception would leave files already moved on this run renamed on
    disk with NO audit entry naming them. Nothing is lost either way; a move
    with no audit trail is the outcome this pipeline must not produce.
    """

    def test_missing_destination_stops_the_batch_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc_root = Path(tmp) / "Doc"
            (doc_root / "Technical").mkdir(parents=True)
            good = doc_root / "a.pdf"
            good.write_bytes(b"good")
            bad = doc_root / "b.pdf"
            bad.write_bytes(b"bad")

            rows = [
                {"original_path": str(good), "original_filename": "a.pdf",
                 "destination": "Doc/Technical",
                 "proposed_filename": "GEO_2024_LFS_AR-Main.pdf",
                 "recommended_action": "auto_file"},
                {"original_path": str(bad), "original_filename": "b.pdf",
                 "destination": "", "proposed_filename": "",
                 "recommended_action": "auto_file"},
            ]
            report = filing_mod.run_filing(rows, False, doc_root, live=True)

            self.assertEqual(len(report.records), 1)
            self.assertIsNotNone(report.failed)
            self.assertEqual(report.failed["from_name"], "b.pdf")
            self.assertIn("missing destination", report.failed["error"])
            # the file it could not place is still exactly where it was
            self.assertTrue(bad.exists())

    def test_the_caller_still_gets_a_report_it_can_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc_root = Path(tmp) / "Doc"
            (doc_root / "Technical").mkdir(parents=True)
            src = doc_root / "only.pdf"
            src.write_bytes(b"x")
            rows = [{"original_path": str(src), "original_filename": "only.pdf",
                     "destination": "Doc/Technical", "proposed_filename": "",
                     "recommended_action": "auto_file"}]
            report = filing_mod.run_filing(rows, False, doc_root, live=True)
            self.assertEqual(report.records, [])
            self.assertIsNotNone(report.failed)


if __name__ == "__main__":
    unittest.main()
