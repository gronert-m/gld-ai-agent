"""The saved profile of the assembled dataset (issue 36).

Added (2026-10-20, saved profile). Owner, 2026-10-19, after a long wait at
the payload build of a fresh run: "Whats going on here exactly why taking
too long". Owner, 2026-10-20: "Yes! no need to redo it...". The builder
keeps the column profile of the assembled dataset by its SHA-256 in
Work/harmonization/profile-cache, which --fresh does not move. An unchanged
dataset is not read again; a changed dataset gets a new profile. The step
line names the dataset and its size, and gives the time of the build.

The fixtures are the payload fixture of test_payload_builder and the whole
run of test_fresh_run. Every name, value and label is invented. No model
call and no network call happen.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import fresh_run  # noqa: E402
import payload_builder as builder  # noqa: E402
import plan_choices  # noqa: E402
import python_profiles  # noqa: E402
import section_run  # noqa: E402
import test_fresh_run as fresh  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402


class CountedReads:
    """Count the full reads of the profiler (python_profiles.read_dta)."""

    def __init__(self) -> None:
        self.count = 0
        self.real = python_profiles.read_dta

    def __call__(self, path):
        self.count += 1
        return self.real(path)

    def patch(self):
        return mock.patch.object(python_profiles, "read_dta", side_effect=self)


class SavedProfileCase(unittest.TestCase):
    def setUp(self) -> None:
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant()
        self.survey = self.case.survey
        self.dataset = self.case.dataset
        self.harmonization = self.case.work / "harmonization"
        self.cache = self.harmonization / builder.PROFILE_CACHE_FOLDER
        self.reads = CountedReads()

    def build(self, **options) -> builder.PayloadBuild:
        with self.reads.patch():
            return builder.build_and_persist_payload(
                self.survey, section="DEM", assigned_variables=("age",), **options)

    def saved_file(self) -> Path:
        sha = plan_choices.fingerprint(self.dataset)[1]
        return self.cache / f"{sha}.json"

    def change_dataset(self) -> None:
        """Write the dataset again with one invented age changed."""
        frame = self.case.frame()
        frame.loc[0, "age"] = 21
        payload_fixtures._write_dta(
            self.dataset, frame,
            labels={"hhid": "Household identifier", "pid": "Person line number",
                    "respondent_name": "Respondent name",
                    "digit_code": "Two-character response code",
                    "q_work": "Worked for pay or profit last week",
                    "age": "Age in completed years", "weight": "Person weight"},
            value_labels={"q_work": {1: "Yes", 2: "No"}})
        plan_choices.save_dataset(self.survey, self.dataset)


class TheSavedProfileTests(SavedProfileCase):

    def test_an_unchanged_dataset_is_not_read_again(self) -> None:
        first = self.build()
        self.assertEqual((1, "read"), (self.reads.count, first.profile))
        self.assertTrue(self.saved_file().is_file())
        second = self.build()
        self.assertEqual((1, "saved"), (self.reads.count, second.profile))
        # The same payload, byte for byte.
        self.assertEqual(first.revision, second.revision)
        self.assertEqual(first.shared_path.read_bytes(), second.shared_path.read_bytes())
        self.assertEqual(first.categorical_profiles_path.read_bytes(),
                         second.categorical_profiles_path.read_bytes())

    def test_after_fresh_the_saved_profile_stays_and_is_used(self) -> None:
        first = self.build()
        plan = fresh_run.scan(self.survey)
        self.assertNotIn(builder.PROFILE_CACHE_FOLDER, plan.entries)
        fresh_run.move(plan)
        self.assertFalse((self.harmonization / builder.PAYLOAD_FOLDER).exists())
        self.assertTrue(self.saved_file().is_file())
        again = self.build()
        self.assertEqual((1, "saved"), (self.reads.count, again.profile))
        self.assertEqual(first.revision, again.revision)

    def test_a_changed_dataset_gets_a_new_profile(self) -> None:
        """The other direction: a new hash reads the dataset again."""
        first = self.build()
        old = self.saved_file()
        self.change_dataset()
        new = self.saved_file()
        self.assertNotEqual(old, new)
        again = self.build()
        self.assertEqual((2, "read"), (self.reads.count, again.profile))
        self.assertNotEqual(first.revision, again.revision)
        self.assertTrue(old.is_file() and new.is_file())
        shared = json.loads(again.shared_path.read_text(encoding="utf-8"))
        age = next(column for column in shared["columns"] if column["variable"] == "age")
        self.assertEqual(21, age["min"])

    def test_a_profile_with_another_key_or_a_wrong_hash_is_not_used(self) -> None:
        self.build()
        path = self.saved_file()
        good = path.read_text(encoding="utf-8")
        record = json.loads(good)
        for change in ("row key", "content", "not json"):
            with self.subTest(change=change):
                if change == "row key":
                    other = dict(record, key=dict(record["key"], row_key=["hhid"]))
                    path.write_text(json.dumps(other), encoding="utf-8")
                elif change == "content":
                    other = dict(record, facts=dict(record["facts"], row_count=99))
                    path.write_text(json.dumps(other), encoding="utf-8")
                else:
                    path.write_text("{not json", encoding="utf-8")
                before = self.reads.count
                built = self.build()
                self.assertEqual((before + 1, "read"), (self.reads.count, built.profile))
                # The read writes the right profile again.
                self.assertEqual(json.loads(good), json.loads(path.read_text(encoding="utf-8")))

    def test_the_saved_profile_holds_no_free_text_value(self) -> None:
        self.build()
        text = self.saved_file().read_text(encoding="utf-8")
        for value in ("Alice", "Bob"):
            self.assertNotIn(value, text)
        record = json.loads(text)
        names = {entry["variable"]: entry for entry in record["categories"]}
        self.assertEqual("withheld", names["respondent_name"]["status"])
        self.assertEqual([], names["respondent_name"]["values"])
        # The row key columns keep no value and no summary.
        self.assertEqual("withheld", names["pid"]["status"])
        columns = {entry["variable"]: entry for entry in record["inventory"]}
        self.assertIsNone(columns["hhid"]["max"])

    def test_a_save_that_fails_does_not_stop_the_build(self) -> None:
        real = builder.file_retry.replace

        def held(source, target):
            if Path(target).parent.name == builder.PROFILE_CACHE_FOLDER:
                raise PermissionError("held")
            return real(source, target)

        with mock.patch.object(builder.file_retry, "replace", side_effect=held):
            built = self.build()
        self.assertEqual("read", built.profile)
        self.assertTrue(built.shared_path.is_file())
        self.assertFalse(self.saved_file().exists())
        self.assertEqual([], [path.name for path in self.cache.iterdir()])

    def test_a_linked_cache_folder_is_not_read_or_written(self) -> None:
        elsewhere = self.case.root / "elsewhere"
        elsewhere.mkdir()
        self.harmonization.mkdir(parents=True, exist_ok=True)
        self.cache.symlink_to(elsewhere, target_is_directory=True)
        self.build()
        self.build()
        self.assertEqual(2, self.reads.count)
        self.assertEqual([], list(elsewhere.iterdir()))

    def test_on_read_comes_only_before_a_full_read(self) -> None:
        calls: list[int] = []
        self.build(on_read=lambda: calls.append(self.reads.count))
        self.assertEqual([0], calls)
        self.build(on_read=lambda: calls.append(self.reads.count))
        self.assertEqual([0], calls)

    def test_the_profile_is_the_same_as_the_profile_of_a_full_read(self) -> None:
        """The saved inventory and categories equal what _profiles gives
        from the frame, with no label issues."""
        self.build()
        record = json.loads(self.saved_file().read_text(encoding="utf-8"))
        frame, metadata = python_profiles.read_dta(self.dataset)
        records = python_profiles._profile_frame(frame, metadata, self.dataset,
                                                 self.dataset.name)
        inventory, categories = builder._profiles(
            frame, metadata, records, row_key=["hhid", "pid"])
        self.assertEqual(inventory, record["inventory"])
        self.assertEqual(categories, record["categories"])
        self.assertEqual({"columns": [str(name) for name in frame.columns],
                          "row_count": 4, "key_missing": False,
                          "key_duplicated": False}, record["facts"])


class TheScopeTests(SavedProfileCase):
    """The checks of the scope give the same answers on the saved facts."""

    def test_a_repeated_row_key_still_stops_the_build_twice(self) -> None:
        """A dataset that fails the checks of the scope gets no saved
        profile, so each build reads it and stops with the same message."""
        self.case.plant(duplicate_key=True)
        for _try in range(2):
            with self.subTest(attempt=_try), \
                    self.assertRaisesRegex(builder.PayloadBuildError, "not unique"):
                self.build()
        self.assertEqual(2, self.reads.count)
        self.assertFalse(self.saved_file().exists())


class TheStepLineTests(fresh.FreshCase):
    """The step line names the dataset and its size, and the last line gives
    the time of the build and says when the saved profile was used."""

    def words(self) -> tuple[str, str]:
        dataset = self.survey / payload_fixtures.HARMONIZED / "Work" \
            / "harmonization-prep" / "assembly" / "assembled.dta"
        size = section_run.size_text(dataset.stat().st_size)
        return f"assembled.dta, {size}", size

    def test_a_first_run_shows_the_size_and_the_time_of_the_read(self) -> None:
        code, text = self.plain_run("yes", "yes", "no", *fresh.first_answers(),
                                    script=fresh.rf.RunScript())
        self.assertEqual(2, code, text)
        words, _size = self.words()
        self.assertIn(f"SUR, building the payload, {words}", text)
        self.assertIn(f"SUR, building the payload, reading {words}", text)
        self.assertRegex(text, r"SUR, building the payload, payload ready in \d+:\d\d,")
        self.assertNotIn("building the payload, reading the assembled dataset", text)
        # The later agents use the saved profile of the same dataset.
        self.assertIn("DEM, building the payload, payload ready in", text)
        self.assertIn("from the saved profile of assembled.dta", text)
        self.assertNotIn(f"DEM, building the payload, reading {words}", text)

    def test_after_fresh_no_agent_reads_the_dataset_again(self) -> None:
        self.first_run()
        self.assertEqual("moved", self.confirm("yes")[0].status)
        code, text = self.plain_run("yes", "yes", "no", *fresh.first_answers(),
                                    script=fresh.rf.RunScript())
        self.assertEqual(2, code, text)
        words, _size = self.words()
        self.assertIn(f"SUR, building the payload, {words}", text)
        self.assertNotIn("reading assembled.dta", text)
        self.assertRegex(text, r"SUR, building the payload, payload ready in \d+:\d\d, "
                               r"from the saved profile of assembled\.dta")


class TheSizeTests(unittest.TestCase):

    def test_the_size_words(self) -> None:
        self.assertEqual("512 bytes", section_run.size_text(512))
        self.assertEqual("1 byte", section_run.size_text(1))
        self.assertEqual("2 KB", section_run.size_text(2048))
        self.assertEqual("5 MB", section_run.size_text(5 * 1024 ** 2))
        self.assertEqual("1.2 GB", section_run.size_text(int(1.2 * 1024 ** 3)))

    def test_the_words_without_a_confirmation(self) -> None:
        self.assertEqual((section_run.PAYLOAD_ANY_DATASET,) * 2,
                         section_run._dataset_words(None))
        token = mock.Mock(path=Path("x") / "assembled.dta", bytes=3 * 1024 ** 2)
        self.assertEqual(("assembled.dta, 3 MB", "assembled.dta"),
                         section_run._dataset_words(token))
        self.assertTrue(re.fullmatch(r"[^\d]*", section_run.PAYLOAD_ANY_DATASET))


if __name__ == "__main__":
    unittest.main()
