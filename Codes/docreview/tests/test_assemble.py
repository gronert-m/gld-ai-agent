from __future__ import annotations

import unittest

import _support
_support.ensure_fixtures()

import assemble
from contracts import load_contracts

SURVEY = "GEO_2024_LFS"


class TestBuildName(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_questionnaire(self):
        parts = {"type_code": "questionnaire", "descriptor": "Household", "ext": ".pdf"}
        self.assertEqual(
            assemble.build_name(SURVEY, parts, self.c, ext=".pdf"),
            "GEO_2024_LFS_Q-Household.pdf",
        )

    def test_annual_report(self):
        parts = {"type_code": "annual_report", "descriptor": "Main", "ext": ".pdf"}
        self.assertEqual(
            assemble.build_name(SURVEY, parts, self.c, ext=".pdf"),
            "GEO_2024_LFS_AR-Main.pdf",
        )

    def test_isic_uses_version_token_as_prefix(self):
        parts = {"type_code": "industry_classification_isic", "descriptor": "CodeList",
                 "classification_version": "ISIC-R4-", "ext": ".pdf"}
        self.assertEqual(
            assemble.build_name(SURVEY, parts, self.c, ext=".pdf"),
            "GEO_2024_LFS_ISIC-R4-CodeList.pdf",
        )

    def test_isco_uses_version_token_as_prefix(self):
        parts = {"type_code": "occupation_classification_isco", "descriptor": "OccupationCodes",
                 "classification_version": "ISCO-2008-", "ext": ".pdf"}
        self.assertEqual(
            assemble.build_name(SURVEY, parts, self.c, ext=".pdf"),
            "GEO_2024_LFS_ISCO-2008-OccupationCodes.pdf",
        )

    def test_language_suffix(self):
        parts = {"type_code": "questionnaire", "descriptor": "Household", "language": "en", "ext": ".pdf"}
        self.assertEqual(
            assemble.build_name(SURVEY, parts, self.c, ext=".pdf", apply_language=True),
            "GEO_2024_LFS_Q-Household-EN.pdf",
        )

    def test_isic_r31_dot_token(self):
        parts = {"type_code": "industry_classification_isic", "descriptor": "CodeList",
                 "classification_version": "ISIC-R3.1-", "ext": ".pdf"}
        name = assemble.build_name(SURVEY, parts, self.c, ext=".pdf")
        self.assertEqual(name, "GEO_2024_LFS_ISIC-R3.1-CodeList.pdf")
        # the dot must be accepted by the well-formed check
        chk = assemble.check_name(name, "Technical", ".pdf", self.c)
        self.assertTrue(chk.well_formed)


class TestCheckName(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_all_pass(self):
        chk = assemble.check_name("GEO_2024_LFS_Q-Household.pdf", "Questionnaires", ".pdf", self.c)
        self.assertTrue(chk.well_formed)
        self.assertTrue(chk.ext_preserved)
        self.assertTrue(chk.destination_allowed)
        self.assertTrue(chk.all_pass)

    def test_ext_not_preserved(self):
        chk = assemble.check_name("GEO_2024_LFS_Q-Household.pdf", "Questionnaires", ".xlsx", self.c)
        self.assertFalse(chk.ext_preserved)
        self.assertFalse(chk.all_pass)

    def test_destination_not_allowed(self):
        chk = assemble.check_name("GEO_2024_LFS_Q-Household.pdf", "Programs", ".pdf", self.c)
        self.assertFalse(chk.destination_allowed)

    def test_not_well_formed(self):
        chk = assemble.check_name("random file name.pdf", "Technical", ".pdf", self.c)
        self.assertFalse(chk.well_formed)

    def test_accepts_doc_prefixed_destination(self):
        chk = assemble.check_name("GEO_2024_LFS_AR-Main.pdf", "Doc/Technical", ".pdf", self.c)
        self.assertTrue(chk.destination_allowed)


class TestResolveBatch(unittest.TestCase):
    def _entry(self, fn, type_code, name, ext=".pdf"):
        return {"file_name": fn, "type_code": type_code, "name": name, "survey_id": SURVEY, "ext": ext}

    def test_other_numbering_deterministic(self):
        proposed = [
            self._entry("b.pdf", "other", f"{SURVEY}_Other-PENDING.pdf"),
            self._entry("a.pdf", "other", f"{SURVEY}_Other-PENDING.pdf"),
            self._entry("c.pdf", "other", f"{SURVEY}_Other-PENDING.pdf"),
        ]
        out1 = assemble.resolve_batch(proposed)
        out2 = assemble.resolve_batch(list(reversed(proposed)))
        self.assertEqual(out1["other_numbering"], {"a.pdf": "Other-01", "b.pdf": "Other-02", "c.pdf": "Other-03"})
        self.assertEqual(out1["final_names"], out2["final_names"])
        self.assertEqual(out1["final_names"]["a.pdf"], "GEO_2024_LFS_Other-01.pdf")

    def test_collision_detected(self):
        proposed = [
            self._entry("GEO_2024_LFS_isic_codes.pdf", "industry_classification_isic",
                        f"{SURVEY}_ISIC-R4-CodeList.pdf"),
            self._entry("GEO_2024_LFS_isic_codes_v2.pdf", "industry_classification_isic",
                        f"{SURVEY}_ISIC-R4-CodeList.pdf"),
        ]
        out = assemble.resolve_batch(proposed)
        self.assertEqual(len(out["collisions"]), 1)
        collision = out["collisions"][0]
        self.assertEqual(collision["name"], "GEO_2024_LFS_ISIC-R4-CodeList.pdf")
        self.assertEqual(
            collision["files"],
            ["GEO_2024_LFS_isic_codes.pdf", "GEO_2024_LFS_isic_codes_v2.pdf"],
        )

    def test_no_collision(self):
        proposed = [
            self._entry("a.pdf", "annual_report", f"{SURVEY}_AR-A.pdf"),
            self._entry("b.pdf", "annual_report", f"{SURVEY}_AR-B.pdf"),
        ]
        out = assemble.resolve_batch(proposed)
        self.assertEqual(out["collisions"], [])

    # -- Other-## numbering continues past what is already filed -----------
    # Restarting at 01 on every run means the second incremental run containing
    # any 'other' file proposes a name that already exists, raises
    # target_filename_exists and halts the batch. Safe, but a dead end.
    def test_other_numbering_starts_at_one_on_an_empty_folder(self):
        out = assemble.resolve_batch(
            [self._entry("odd.pdf", "other", "")], existing_names={}
        )
        self.assertEqual(out["other_numbering"]["odd.pdf"], "Other-01")

    def test_other_numbering_continues_past_existing_files(self):
        existing = {
            "Doc/Technical": [f"{SURVEY}_Other-01.pdf", f"{SURVEY}_AR-Main.pdf"],
            "Doc/Questionnaires": [f"{SURVEY}_Other-02.pdf"],
        }
        out = assemble.resolve_batch(
            [self._entry("odd.pdf", "other", ""), self._entry("odder.pdf", "other", "")],
            existing_names=existing,
        )
        self.assertEqual(out["other_numbering"]["odd.pdf"], "Other-03")
        self.assertEqual(out["other_numbering"]["odder.pdf"], "Other-04")
        self.assertEqual(out["collisions"], [])

    def test_numbering_scans_both_destinations_as_one_sequence(self):
        self.assertEqual(
            assemble.highest_existing_other_index(
                {"Doc/Technical": [f"{SURVEY}_Other-07.pdf"],
                 "Doc/Questionnaires": [f"{SURVEY}_Other-03.pdf"]}
            ),
            7,
        )

    def test_a_plain_list_of_names_works_too(self):
        self.assertEqual(
            assemble.highest_existing_other_index([f"{SURVEY}_Other-12.pdf"]), 12
        )

    def test_names_that_are_not_other_files_are_ignored(self):
        self.assertEqual(
            assemble.highest_existing_other_index(
                [f"{SURVEY}_AR-Main.pdf", "Other-99-notours.txt", ""]
            ),
            0,
        )


if __name__ == "__main__":
    unittest.main()
