"""Each section keeps its own current payload pointer (B1).

Added (2026-09-30, GEO section run). A GEO build writes
payloads/current-GEO.json and leaves the LAB pointer payloads/current.json
unchanged. The lstatus run reads its own pointer as before. No model call
happens.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import payload_builder as builder  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402

# CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey.
GEO = ("subnatid1", "urban")


class SectionPayloadPointerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.plant()
        self.survey = self.fixture.survey
        self.payloads = self.fixture.work / "harmonization" / "payloads"

    def lab(self) -> builder.PayloadBuild:
        return builder.build_and_persist_lstatus_payload(self.survey)

    def geo(self) -> builder.PayloadBuild:
        return builder.build_and_persist_payload(
            self.survey, section="GEO", assigned_variables=GEO)

    def test_a_geo_build_keeps_the_lab_pointer(self):
        lab = self.lab()
        before = (self.payloads / "current.json").read_bytes()
        geo = self.geo()
        self.assertEqual(before, (self.payloads / "current.json").read_bytes())
        self.assertTrue((self.payloads / "current-GEO.json").is_file())
        loaded = builder.load_current_payload(self.survey)
        self.assertEqual(lab.revision, loaded.revision)
        self.assertEqual(["lstatus"], list(loaded.task_paths))
        loaded_geo = builder.load_current_payload(self.survey, section="GEO")
        self.assertEqual(geo.revision, loaded_geo.revision)
        self.assertEqual(list(GEO), list(loaded_geo.task_paths))
        self.assertNotEqual(lab.revision, geo.revision)

    def test_a_lab_build_keeps_the_geo_pointer(self):
        self.geo()
        before = (self.payloads / "current-GEO.json").read_bytes()
        self.lab()
        self.assertEqual(before,
                         (self.payloads / "current-GEO.json").read_bytes())
        self.assertEqual(list(GEO), list(builder.load_current_payload(
            self.survey, section="geo").task_paths))

    def test_a_pointer_of_another_section_is_refused(self):
        self.lab()
        self.geo()
        (self.payloads / "current-GEO.json").write_bytes(
            (self.payloads / "current.json").read_bytes())
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "belongs to another section"):
            builder.load_current_payload(self.survey, section="GEO")
        # The LAB pointer of the same bytes still loads.
        self.assertEqual(["lstatus"], list(
            builder.load_current_payload(self.survey).task_paths))
        (self.payloads / "current.json").write_bytes(
            (self.payloads / "current-GEO.json").read_bytes())
        self.geo()
        (self.payloads / "current.json").write_bytes(
            (self.payloads / "current-GEO.json").read_bytes())
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "belongs to another section"):
            builder.load_current_payload(self.survey)

    def test_no_geo_pointer_is_refused_and_lab_still_loads(self):
        lab = self.lab()
        with self.assertRaises(builder.PayloadBuildError):
            builder.load_current_payload(self.survey, section="GEO")
        self.assertEqual(lab.revision,
                         builder.load_current_payload(self.survey).revision)

    def test_an_unsafe_section_code_is_refused(self):
        for code in ("../x", "", "GEO/..", "1GEO"):
            with self.subTest(code=code), \
                    self.assertRaises(builder.PayloadBuildError):
                builder.current_name(code)
        self.assertEqual("current.json", builder.current_name("LAB"))
        self.assertEqual("current.json", builder.current_name("lab"))
        self.assertEqual("current-GEO.json", builder.current_name("GEO"))
        with self.assertRaises(builder.PayloadBuildError):
            builder.load_current_payload(self.survey, section="../x")


if __name__ == "__main__":
    unittest.main()
