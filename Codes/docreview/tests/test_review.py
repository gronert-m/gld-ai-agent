from __future__ import annotations

import unittest

import _support
_support.ensure_fixtures()

from contracts import load_contracts
import review
import run_read_path


EXPECTED_COLUMNS = [
    "original_filename", "proposed_filename", "type", "destination", "certainty",
    "uncertain_fields", "readability_status", "blocking_conditions",
    "recommended_action", "evidence_summary",
]
REQUIRED_AUDIT_FIELDS = [
    "timestamp", "run_id", "survey_id", "folder_context", "file",
    "original_path", "action", "mode", "decided_by", "versions",
]
REQUIRED_VERSION_SUBFIELDS = [
    "taxonomy_version", "folder_schema_version", "blocking_conditions_version",
    "classification_versions_version", "languages_version",
]


class TestReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        cls.result = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, cls.c, "RUN1", "1970-01-01T00:00:00Z",
        )

    def test_columns_order_matches_contract(self):
        contract_cols = [c["field"] for c in self.c.raw["review_table"]["columns"]]
        self.assertEqual(contract_cols, EXPECTED_COLUMNS)
        header = self.result.render.markdown.splitlines()[0]
        cells = [c.strip() for c in header.strip("|").split("|")]
        self.assertEqual(cells, EXPECTED_COLUMNS)

    def test_one_row_per_intake_file(self):
        # markdown: 2 header lines + one row per file
        body = self.result.render.markdown.strip().splitlines()[2:]
        self.assertEqual(len(body), len(self.result.manifest.files))

    def test_audit_required_fields(self):
        for entry in self.result.render.audit_entries:
            for field in REQUIRED_AUDIT_FIELDS:
                self.assertIn(field, entry)
                self.assertIsNotNone(entry[field], f"{field} is None in {entry.get('file')}")
            for sub in REQUIRED_VERSION_SUBFIELDS:
                self.assertIn(sub, entry["versions"])

    def test_audit_dry_run_and_no_verification(self):
        for entry in self.result.render.audit_entries:
            self.assertEqual(entry["mode"], "dry_run")
            self.assertEqual(entry["verification"], "")
            self.assertEqual(entry["decided_by"], "auto")

    # CHANGED (2026-10-27, check audit): the test was
    # test_batch_stop_entry_present, and cases 7 and 8 halted the batch, so
    # the audit held a "blocked" entry. They hold only their own files now
    # (routed_to_human), and no batch stop entry is written.
    def test_no_batch_stop_entry_for_a_collision(self):
        actions = [e["action"] for e in self.result.render.audit_entries]
        self.assertNotIn("blocked", actions)
        by_file = {e["file"]: e["action"]
                   for e in self.result.render.audit_entries}
        self.assertEqual("routed_to_human",
                         by_file["GEO_2024_LFS_occupation_codes.pdf"])

    def test_action_mapping(self):
        by_file = {e["file"]: e for e in self.result.render.audit_entries if e["action"] != "blocked"}
        self.assertEqual(by_file["confident_but_wrong.pdf"]["action"], "filed")
        self.assertEqual(by_file["mystery_document.pdf"]["action"], "routed_to_human")

    def test_golden_deterministic(self):
        # Running again with the same injected run_id/timestamp is byte-identical.
        again = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, self.c, "RUN1", "1970-01-01T00:00:00Z",
        )
        self.assertEqual(again.render.markdown, self.result.render.markdown)
        self.assertEqual(again.render.csv, self.result.render.csv)
        self.assertEqual(again.render.audit_entries, self.result.render.audit_entries)


if __name__ == "__main__":
    unittest.main()
