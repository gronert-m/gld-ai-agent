from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parents[1]
import sys
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import duplicate_agent
import duplicate_buckets


class BucketEngineTests(unittest.TestCase):
    def frame(self):
        return pd.DataFrame([
            {"hh": 1, "line": 1, "name": "Ana", "sex": 2, "age": 30,
             "wave": 1, "answer": 4},
            {"hh": 1, "line": 1, "name": "Ana", "sex": 2, "age": 30,
             "wave": 2, "answer": 5},
            {"hh": 2, "line": 1, "name": "Bo", "sex": 1, "age": 18,
             "wave": 1, "answer": 2},
            {"hh": 2, "line": 1, "name": "Cy", "sex": 1, "age": 18,
             "wave": 1, "answer": 3},
        ])

    def build(self, frame=None):
        frame = self.frame() if frame is None else frame
        return duplicate_buckets.build(
            frame, ["hh", "line"], [(name, name) for name in frame.columns],
            "people.dta")

    def test_local_scan_excludes_location_and_buckets_patterns(self):
        scan = self.build()
        self.assertEqual([], scan["roles"].get("location", []))
        self.assertEqual(2, len(scan["buckets"]))
        self.assertTrue(all("group_tokens" in bucket
                            for bucket in scan["buckets"]))

    def test_different_people_and_unclear_can_never_delete(self):
        frame = self.frame()
        scan = self.build(frame)
        for bucket in scan["buckets"]:
            signature = bucket["signature"]
            differs = signature.get("traits", {}).get("name") == "differ"
            duplicate_buckets.rule_bucket(
                frame, scan, bucket["bucket_id"],
                "different_people" if differs else "unclear",
                "sure" if differs else "unsure", "measured pair pattern")
        duplicate_buckets.finalize(frame, scan)
        self.assertEqual(4, scan["rows_after"])
        self.assertFalse(scan["identity_review_complete"])
        self.assertEqual(4, len(duplicate_buckets.apply(frame, scan)))

    def test_rotation_panel_requires_a_period_that_separates_rows(self):
        frame = self.frame().iloc[:2].copy()
        scan = self.build(frame)
        bucket = scan["buckets"][0]
        with self.assertRaisesRegex(ValueError, "still repeat"):
            duplicate_buckets.rule_bucket(
                frame, scan, bucket["bucket_id"], "rotation_panel", "sure",
                "test", ["sex"])
        duplicate_buckets.rule_bucket(
            frame, scan, bucket["bucket_id"], "rotation_panel", "sure",
            "wave distinguishes interviews", ["wave"])
        duplicate_buckets.finalize(frame, scan)
        self.assertTrue(scan["identity_review_complete"])

    def test_unsure_same_person_is_downgraded_to_unclear(self):
        frame = self.frame().iloc[:2].copy()
        scan = self.build(frame)
        ruling = duplicate_buckets.rule_bucket(
            frame, scan, scan["buckets"][0]["bucket_id"], "same_person",
            "unsure", "not enough evidence")
        self.assertEqual("unclear", ruling["type"])
        duplicate_buckets.finalize(frame, scan)
        self.assertEqual(2, scan["rows_after"])

    def test_open_group_is_the_only_raw_value_view(self):
        frame = self.frame()
        scan = self.build(frame)
        public = json.dumps(duplicate_buckets.public_inventory(scan))
        self.assertNotIn("Ana", public)
        group = scan["groups"][0]
        opened = duplicate_buckets.open_group(
            frame, scan, group["group_token"], ["name", "age"])
        self.assertTrue(any(row["name"] in {"Ana", "Bo", "Cy"}
                            for row in opened["rows"]))

    def test_sequence_is_stable_when_source_rows_are_reordered(self):
        frame = self.frame().iloc[2:].copy().reset_index(drop=True)
        mappings = []
        for candidate in (frame, frame.iloc[::-1].reset_index(drop=True)):
            scan = self.build(candidate)
            duplicate_buckets.rule_bucket(
                candidate, scan, scan["buckets"][0]["bucket_id"],
                "different_people", "sure", "names differ")
            duplicate_buckets.finalize(candidate, scan)
            out = duplicate_buckets.apply(candidate, scan)
            mappings.append(dict(zip(out["name"], out["dup_seq"])))
        self.assertEqual(mappings[0], mappings[1])

    def test_action_csv_and_stata_block_are_value_free_and_guarded(self):
        frame = self.frame().iloc[2:].copy().reset_index(drop=True)
        scan = self.build(frame)
        duplicate_buckets.rule_bucket(
            frame, scan, scan["buckets"][0]["bucket_id"],
            "different_people_twins", "sure", "same traits, different names")
        duplicate_buckets.finalize(frame, scan)
        record = {"dataset": "people.dta", "key": ["hh", "line"],
                  "resolved_key": ["hh", "line", "dup_seq"],
                  "rules": [{"rule": "bucket_actions"}],
                  "schema_version": 2, "bucket_resolution": scan,
                  "rows": 2, "rows_after": 2, "duplicates": 2,
                  "duplicate_groups": 1, "duplicates_after": 0,
                  "status": "resolved"}
        result = {"survey": "TEST", "status": "done", "datasets": [record]}
        with tempfile.TemporaryDirectory() as tmp:
            duplicate_agent.write_reports(result, Path(tmp))
            csv_text = next((Path(tmp) / "duplicate-actions").glob("*.csv")).read_text()
            self.assertNotIn("Bo", csv_text)
            entry = duplicate_agent.plan_entry(record)
            entry["n"] = 1
            code = "\n".join(duplicate_agent.do_lines(entry))
            self.assertEqual([], duplicate_agent.block_problems(code))
            self.assertIn("different_people_twins", code)


class _Reader:
    def __init__(self, path: Path, frame: pd.DataFrame):
        self._path = path
        self._frame = frame

    def frame(self, _dataset):
        return self._frame.copy()

    def path(self, _dataset):
        return self._path

    def columns(self, _dataset):
        return [(name, name) for name in self._frame.columns]

    def value_labels(self, _dataset):
        return {}

    def storage_type(self, _dataset, column):
        return "str20" if self._frame[column].dtype == object else "long"


class BucketSessionTests(unittest.TestCase):
    def session(self, directory: Path, frame: pd.DataFrame):
        path = directory / "people.dta"
        frame.to_stata(path, write_index=False, version=118)
        record = {"dataset": "people.dta", "key": ["hh", "line"],
                  "rows": len(frame), "duplicates": len(frame),
                  "duplicate_groups": 1}
        return duplicate_agent.DuplicateSession(
            _Reader(path, frame), [record], persist_dir=directory)

    def test_free_scan_finishes_exact_copy_only_without_an_agent(self):
        frame = pd.DataFrame([{"hh": 1, "line": 1, "age": 20},
                              {"hh": 1, "line": 1, "age": 20}])
        with tempfile.TemporaryDirectory() as tmp:
            session = self.session(Path(tmp), frame)
            session.prepare_local_scans()
            self.assertTrue(session.done("people.dta"))
            self.assertEqual(1, session.bucket_scans["people.dta"]["exact_copies"])
            self.assertTrue((Path(tmp) / duplicate_agent.JSON_NAME).is_file())

    def test_three_refusals_stop_and_an_accepted_ruling_is_checkpointed(self):
        frame = pd.DataFrame([{"hh": 1, "line": 1, "name": "Ana"},
                              {"hh": 1, "line": 1, "name": "Bea"}])
        with tempfile.TemporaryDirectory() as tmp:
            session = self.session(Path(tmp), frame)
            session.prepare_local_scans()
            for _ in range(3):
                session.submit_bucket_ruling(
                    "people.dta", "not-a-bucket", "different_people",
                    "sure", "test")
            self.assertTrue(session.should_stop())

            session.consecutive_refusals = 0
            session.stop_after_refusals = False
            bucket = session.bucket_scans["people.dta"]["buckets"][0]
            answer = session.submit_bucket_ruling(
                "people.dta", bucket["bucket_id"], "different_people",
                "sure", "The names conflict.")
            self.assertIn("accepted", answer)
            saved = json.loads((Path(tmp) / duplicate_agent.JSON_NAME).read_text())
            ruling = saved["datasets"][0]["bucket_resolution"]["buckets"][0]["ruling"]
            self.assertEqual("different_people", ruling["type"])

    def test_a_ruling_is_checkpointed_while_another_bucket_is_open(self):
        frame = pd.DataFrame([
            {"hh": 1, "line": 1, "name": "Ana", "sex": 2, "age": 30},
            {"hh": 1, "line": 1, "name": "Bea", "sex": 2, "age": 30},
            {"hh": 2, "line": 1, "name": "Cy", "sex": 1, "age": 18},
            {"hh": 2, "line": 1, "name": "Cy", "sex": 2, "age": 18},
        ])
        with tempfile.TemporaryDirectory() as tmp:
            session = self.session(Path(tmp), frame)
            session.prepare_local_scans()
            buckets = session.bucket_scans["people.dta"]["buckets"]
            self.assertGreaterEqual(len(buckets), 2)
            first = buckets[0]
            answer = session.submit_bucket_ruling(
                "people.dta", first["bucket_id"], "different_people",
                "sure", "The measured person traits conflict.")
            self.assertIn("Still open", answer)

            saved = json.loads(
                (Path(tmp) / duplicate_agent.JSON_NAME).read_text())
            saved_buckets = saved["datasets"][0]["bucket_resolution"]["buckets"]
            saved_first = next(bucket for bucket in saved_buckets
                               if bucket["bucket_id"] == first["bucket_id"])
            self.assertEqual("different_people",
                             saved_first["ruling"]["type"])
            self.assertTrue(any(bucket["ruling"] is None
                                for bucket in saved_buckets))


if __name__ == "__main__":
    unittest.main()
