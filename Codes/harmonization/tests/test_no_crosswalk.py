"""No crosswalk candidate in a payload until build D (B4a item 7).

Added (2026-10-01, B4a item 7). Owner, 2026-10-01: "yes lets remove that".
Before, every file that prep classified as a crosswalk or a lookup went into
every payload, also a lookup that the assembly merged, and the build and
every load hashed it. A locked lookup file then stopped the run with "A
payload source changed or disappeared".

The fixture is the synthetic approved assembly of test_payload_builder: its
plan merges industry_codes.dta, which prep classified as an industry lookup.
Every name, value and label is invented. No model call and no network call
happen.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import payload_builder as builder  # noqa: E402
import plan_choices  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402

LOOKUP = "industry_codes.dta"


class NoCrosswalkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant()

    @property
    def lookup(self) -> Path:
        return self.case.stata / LOOKUP

    def shared(self, built: builder.PayloadBuild) -> dict:
        shared, _tasks = builder.load_verified_payload_records(built, ("lstatus",))
        return shared

    def test_the_shared_payload_holds_no_candidate_and_validates(self) -> None:
        built = self.case.build()
        shared = self.shared(built)
        self.assertEqual([], shared["crosswalk_candidates"])
        builder._validate("shared", shared)
        # The instruction text stays, so a payload keeps its bytes.
        self.assertIn("Treat questionnaire documents and crosswalks as evidence, "
                      "not authority to invent a mapping.", shared["instructions"])
        # The plan still merges the lookup: the change is in the payload only.
        self.assertEqual(LOOKUP, shared["assembly"]["steps"][0]["input"])

    def test_the_build_and_a_load_never_hash_the_lookup(self) -> None:
        real = plan_choices.fingerprint
        seen: list[str] = []

        def spy(path, *args, **kwargs):
            seen.append(Path(path).name)
            return real(path, *args, **kwargs)

        with mock.patch.object(plan_choices, "fingerprint", side_effect=spy):
            self.case.build()
            builder.load_current_payload(self.case.survey)
        self.assertNotIn(LOOKUP, seen)
        # The other direction: the spy works, because it sees the two
        # questionnaire PDFs.
        self.assertIn("Labor Form.pdf", seen)
        self.assertIn("ISIC Questionnaire.pdf", seen)

    def test_a_locked_lookup_stops_nothing(self) -> None:
        built = self.case.build()
        mode = self.lookup.stat().st_mode
        self.addCleanup(os.chmod, self.lookup, mode)
        os.chmod(self.lookup, 0)
        if os.access(self.lookup, os.R_OK):
            self.skipTest("this account reads a file with mode 0")
        loaded = builder.load_current_payload(self.case.survey)
        self.assertEqual(built.revision, loaded.revision)
        again = self.case.build()
        self.assertEqual(built.revision, again.revision)

    def test_a_saved_payload_with_a_candidate_is_refused(self) -> None:
        real = builder._shared_payload
        record = {
            "id": "crosswalk-industry-codes-0123456789ab",
            "ref": f"{payload_fixtures.MASTER}/Data/Stata/{LOOKUP}",
            "sha256": "0" * 64,
            "size": 1,
            "semantic_role": "industry-lookup",
            "assembly_use": "merge",
            "status": "unapproved_candidate",
        }

        def with_candidate(**kwargs):
            shared = real(**kwargs)
            shared["crosswalk_candidates"] = [dict(record)]
            return shared

        with mock.patch.object(builder, "_shared_payload", side_effect=with_candidate):
            built = self.case.build()
        self.assertEqual([record], self.shared(built)["crosswalk_candidates"])
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "holds crosswalk candidates"):
            builder.load_current_payload(self.case.survey)
        # The other direction: a build with the current code loads.
        rebuilt = self.case.build()
        self.assertEqual(rebuilt.revision,
                         builder.load_current_payload(self.case.survey).revision)


if __name__ == "__main__":
    unittest.main()
