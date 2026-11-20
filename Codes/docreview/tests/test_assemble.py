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
        # CHANGED (2026-11-20, naming convention of the Doc folder): the code
        # was "en" and the name ended in "-EN.pdf". The language list holds
        # ISO 639-2 codes now, and the suffix is the code in upper case.
        parts = {"type_code": "questionnaire", "descriptor": "Household", "language": "eng", "ext": ".pdf"}
        self.assertEqual(
            assemble.build_name(SURVEY, parts, self.c, ext=".pdf", apply_language=True),
            "GEO_2024_LFS_Q-Household-ENG.pdf",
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


class TestHashDisambiguation(unittest.TestCase):
    """Two files that want one name: the bytes decide what happens.

    Different bytes are two DOCUMENTS, and a naming shortage is the
    batch's own problem to solve, so the second content gets a -2 name.
    Identical bytes are one document delivered twice, and choosing which
    copy to keep is a person's decision, so that stays a collision.
    """

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def entry(self, fn, sha, name="GEO_2024_LFS_AR-Main.pdf"):
        return {"file_name": fn, "type_code": "annual_report", "name": name,
                "survey_id": "GEO_2024_LFS", "ext": ".pdf", "language": None,
                "parts": {"type_code": "annual_report", "descriptor": "Main",
                          "language": None, "classification_version": None,
                          "ext": ".pdf"},
                "sha256": sha}

    def resolve(self, entries, existing=None):
        return assemble.resolve_batch(entries, self.c,
                                      existing_names=existing or {})

    def test_different_bytes_get_different_names_and_no_collision(self):
        out = self.resolve([self.entry("a.pdf", "aaa"),
                            self.entry("b.pdf", "bbb")])
        self.assertEqual("GEO_2024_LFS_AR-Main.pdf",
                         out["final_names"]["a.pdf"])
        self.assertEqual("GEO_2024_LFS_AR-Main-2.pdf",
                         out["final_names"]["b.pdf"])
        self.assertEqual([], out["collisions"])

    def test_the_renamed_name_is_still_well_formed(self):
        """A rescue into a different failure would be no rescue."""
        out = self.resolve([self.entry("a.pdf", "aaa"),
                            self.entry("b.pdf", "bbb")])
        result = assemble.check_name(out["final_names"]["b.pdf"],
                                     "Technical", ".pdf", self.c)
        self.assertTrue(result.well_formed)

    def test_identical_bytes_stay_one_collision(self):
        out = self.resolve([self.entry("a.pdf", "aaa"),
                            self.entry("b.pdf", "aaa")])
        self.assertEqual(1, len(out["collisions"]))
        self.assertEqual(["a.pdf", "b.pdf"], out["collisions"][0]["files"])

    def test_a_mixed_group_renames_the_pair_and_keeps_it_colliding(self):
        """Three files, two contents: the identical pair moves to its own
        -2 name TOGETHER and still collides there, because it is still a
        genuine duplicate; the lone content keeps the base name."""
        out = self.resolve([self.entry("a.pdf", "aaa"),
                            self.entry("b.pdf", "bbb"),
                            self.entry("c.pdf", "bbb")])
        self.assertEqual("GEO_2024_LFS_AR-Main.pdf",
                         out["final_names"]["a.pdf"])
        self.assertEqual(out["final_names"]["b.pdf"],
                         out["final_names"]["c.pdf"])
        self.assertEqual(1, len(out["collisions"]))
        self.assertEqual(["b.pdf", "c.pdf"], out["collisions"][0]["files"])

    def test_a_missing_hash_leaves_the_group_alone(self):
        """Guessing that unhashed files differ would rename a real
        duplicate apart and hide it. No hash, old behaviour."""
        second = self.entry("b.pdf", "")
        second["sha256"] = None
        out = self.resolve([self.entry("a.pdf", "aaa"), second])
        self.assertEqual(1, len(out["collisions"]))

    def test_a_taken_name_is_skipped_not_reused(self):
        out = self.resolve(
            [self.entry("a.pdf", "aaa"), self.entry("b.pdf", "bbb")],
            existing={"Technical": ["GEO_2024_LFS_AR-Main-2.pdf"]})
        self.assertEqual("GEO_2024_LFS_AR-Main-3.pdf",
                         out["final_names"]["b.pdf"])

    def test_the_outcome_is_deterministic(self):
        entries = [self.entry("b.pdf", "bbb"), self.entry("a.pdf", "aaa")]
        first = self.resolve(entries)
        second = self.resolve(list(reversed(entries)))
        self.assertEqual(first["final_names"], second["final_names"])


if __name__ == "__main__":
    unittest.main()
