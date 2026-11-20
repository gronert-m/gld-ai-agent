"""Tests for F2: a GFFS-aligned name is kept and filed, never renamed.

Both directions are proven: an aligned file keeps its name end to end, and
a name that only LOOKS aligned (wrong type, uppercase extension, dot in the
detail text, empty detail text) is renamed exactly as before.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import assemble
import run_read_path
from contracts import load_contracts


TS = "1970-01-01T00:00:00Z"
SURVEY = "GEO_2024_LFS"


def aligned(name, type_code, contracts, classification_version=None,
            ext=None, survey_id=SURVEY):
    if ext is None:
        ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return assemble.name_already_aligned(
        name, survey_id, type_code, classification_version, ext, contracts
    )


class TestNameAlreadyAligned(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_an_aligned_name_for_its_classified_type(self):
        self.assertTrue(
            aligned("GEO_2024_LFS_AR-AnnualReport2024.pdf", "annual_report", self.c)
        )

    def test_the_isic_token_is_the_prefix_and_its_dot_is_legal(self):
        self.assertTrue(aligned(
            "GEO_2024_LFS_ISIC-R3.1-CodeList.xlsx",
            "industry_classification_isic", self.c,
            classification_version="ISIC-R3.1-",
        ))

    def test_a_missing_classification_token_is_not_aligned(self):
        self.assertFalse(aligned(
            "GEO_2024_LFS_ISIC-R3.1-CodeList.xlsx",
            "industry_classification_isic", self.c,
        ))

    def test_a_name_that_lies_about_the_type_is_not_aligned(self):
        # The shape is perfect, but the file is classified questionnaire,
        # so the AR- prefix does not match the classified type's own prefix.
        self.assertFalse(
            aligned("GEO_2024_LFS_AR-AnnualReport2024.pdf", "questionnaire", self.c)
        )

    def test_a_wrong_survey_id_is_not_aligned(self):
        self.assertFalse(
            aligned("ALB_2024_LFS_AR-Report.pdf", "annual_report", self.c)
        )
        self.assertFalse(aligned(
            "GEO_2024_LFS_AR-Report.pdf", "annual_report", self.c,
            survey_id=None,
        ))

    def test_an_uppercase_extension_is_not_aligned(self):
        self.assertFalse(aligned(
            "GEO_2024_LFS_AR-Report.PDF", "annual_report", self.c, ext=".pdf"
        ))

    def test_an_extension_that_differs_from_intake_is_not_aligned(self):
        self.assertFalse(aligned(
            "GEO_2024_LFS_AR-Report.pdf", "annual_report", self.c, ext=".docx"
        ))

    def test_an_underscore_in_the_details_is_not_well_formed(self):
        self.assertFalse(
            aligned("GEO_2024_LFS_AR-Annual_Report.pdf", "annual_report", self.c)
        )

    def test_an_empty_remainder_after_the_prefix_is_not_aligned(self):
        self.assertFalse(
            aligned("GEO_2024_LFS_AR-.pdf", "annual_report", self.c)
        )

    def test_a_dot_in_the_remainder_is_not_aligned(self):
        self.assertFalse(
            aligned("GEO_2024_LFS_AR-V2.1Report.pdf", "annual_report", self.c)
        )

    def test_other_unknown_and_the_readme_are_never_aligned(self):
        self.assertFalse(
            aligned("GEO_2024_LFS_Other-01.pdf", "other", self.c)
        )
        self.assertFalse(
            aligned("GEO_2024_LFS_Q-Household.pdf", "unknown", self.c)
        )
        readme = self.c.readme_filename()
        self.assertFalse(
            aligned(readme, "other", self.c, ext=Path(readme).suffix.lower())
        )


class TestResolveBatchWithAlignedEntries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_the_language_pass_never_rebuilds_an_aligned_name(self):
        # CHANGED (2026-11-20, naming convention of the Doc folder): the codes
        # were "en" and "fr" and the French name ended in "-FR.docx". The
        # language list holds ISO 639-2 codes now, and the suffix is the code
        # in upper case. What the test asserts is the same.
        kept = "GEO_2024_LFS_Q-Household.docx"
        entries = [
            {
                "file_name": kept,
                "type_code": "questionnaire",
                "name": kept,
                "survey_id": SURVEY,
                "ext": ".docx",
                "language": "eng",
                "parts": {"type_code": "questionnaire", "descriptor": "Household",
                          "language": "eng"},
                "name_already_aligned": True,
                "sha256": "a" * 64,
            },
            {
                "file_name": "questionnaire_menages.docx",
                "type_code": "questionnaire",
                "name": kept,
                "survey_id": SURVEY,
                "ext": ".docx",
                "language": "fre",
                "parts": {"type_code": "questionnaire", "descriptor": "Household",
                          "language": "fre"},
                "sha256": "b" * 64,
            },
        ]
        out = assemble.resolve_batch(entries, self.c)
        self.assertEqual(out["final_names"][kept], kept)
        self.assertEqual(
            out["final_names"]["questionnaire_menages.docx"],
            "GEO_2024_LFS_Q-Household-FRE.docx",
        )
        self.assertEqual(out["collisions"], [])

    def test_the_aligned_twin_wins_the_base_name_in_hash_disambiguation(self):
        kept = "GEO_2024_LFS_AR-Report.pdf"
        entries = [
            {
                # Sorts FIRST, so without the priority rule its content
                # would keep the base name and the aligned file would
                # become the "-2" copy.
                "file_name": "AAA_report_copy.pdf",
                "type_code": "annual_report",
                "name": kept,
                "survey_id": SURVEY,
                "ext": ".pdf",
                "language": None,
                "parts": None,
                "sha256": "b" * 64,
            },
            {
                "file_name": kept,
                "type_code": "annual_report",
                "name": kept,
                "survey_id": SURVEY,
                "ext": ".pdf",
                "language": None,
                "parts": None,
                "name_already_aligned": True,
                "sha256": "a" * 64,
            },
        ]
        out = assemble.resolve_batch(entries, self.c)
        self.assertEqual(out["final_names"][kept], kept)
        self.assertEqual(
            out["final_names"]["AAA_report_copy.pdf"],
            "GEO_2024_LFS_AR-Report-2.pdf",
        )
        self.assertEqual(out["collisions"], [])


class TestAlignedReadPathEndToEnd(unittest.TestCase):
    """One fixture-mode run over a small survey built for the alignment cases."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    @staticmethod
    def response(name, type_code, destination, descriptor, certainty="sure",
                 blocking_flags=None):
        obj = {
            "current_file_name": name,
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": SURVEY,
            "type_code": type_code,
            "destination": destination,
            "descriptor": descriptor,
            "certainty": certainty,
            "evidence": [{"finding": "Read from the document body."}],
        }
        if blocking_flags is not None:
            obj["blocking_flags"] = blocking_flags
        return obj

    def run_survey(self, files, responses):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / f"{SURVEY}_V01_M" / "Doc"
            (doc / "Technical").mkdir(parents=True)
            (doc / "Technical" / self.c.readme_filename()).write_text(
                "Provenance.", encoding="utf-8"
            )
            for name in files:
                (doc / name).write_text(
                    "Text content for the alignment fixture.\n", encoding="utf-8"
                )
            result = run_read_path.run_read_path(
                doc, responses, self.c, "RUN_GFFS", TS
            )
            return {r["original_filename"]: r for r in result.rows}, result

    def test_an_aligned_file_with_a_null_descriptor_files_under_its_own_name(self):
        name = "GEO_2024_LFS_AR-AnnualReport2024.txt"
        rows, result = self.run_survey(
            [name],
            {name: self.response(name, "annual_report", "Technical", None)},
        )
        row = rows[name]
        self.assertTrue(row["name_already_aligned"])
        self.assertEqual(row["proposed_filename"], name)
        self.assertEqual(row["destination"], "Doc/Technical")
        # The descriptor rescue: the code did not fire, and the row says why.
        self.assertNotIn("descriptor_undeterminable", row["blocking_conditions"])
        self.assertEqual(
            row["suppressed_blocking"],
            [{"code": "descriptor_undeterminable", "why": "name_already_aligned"}],
        )
        self.assertEqual(row["recommended_action"], "auto_file")
        self.assertFalse(result.blocking.halt)

    def test_the_model_volunteered_flag_is_suppressed_by_the_same_rule(self):
        name = "GEO_2024_LFS_AR-AnnualReport2024.txt"
        flags = [{"code": "descriptor_undeterminable", "note": "no descriptor"}]
        rows, _ = self.run_survey(
            [name],
            {name: self.response(name, "annual_report", "Technical", None,
                                 blocking_flags=flags)},
        )
        row = rows[name]
        self.assertNotIn("descriptor_undeterminable", row["blocking_conditions"])
        self.assertEqual(
            row["suppressed_blocking"],
            [{"code": "descriptor_undeterminable", "why": "name_already_aligned"}],
        )
        self.assertEqual(row["recommended_action"], "auto_file")

    def test_the_certainty_gate_still_holds_for_an_aligned_high_risk_file(self):
        name = "GEO_2024_LFS_Q-Household.txt"
        rows, _ = self.run_survey(
            [name],
            {name: self.response(name, "questionnaire", "Questionnaires", None,
                                 certainty="review")},
        )
        row = rows[name]
        self.assertTrue(row["name_already_aligned"])
        self.assertEqual(row["proposed_filename"], name)
        self.assertNotIn("descriptor_undeterminable", row["blocking_conditions"])
        # High-risk type on "review" certainty: aligned or not, a person looks.
        self.assertEqual(row["recommended_action"], "needs_human")

    def test_a_wrong_type_aligned_shape_is_renamed_as_before(self):
        name = "GEO_2024_LFS_AR-Labour.txt"
        rows, _ = self.run_survey(
            [name],
            {name: self.response(name, "sampling", "Technical", "Frame")},
        )
        row = rows[name]
        self.assertFalse(row["name_already_aligned"])
        self.assertEqual(row["proposed_filename"], "GEO_2024_LFS_Sampling-Frame.txt")
        self.assertEqual(row["suppressed_blocking"], [])
        self.assertEqual(row["recommended_action"], "auto_file")

    def test_an_uppercase_extension_is_renamed_and_lowercased(self):
        name = "GEO_2024_LFS_AR-Notes.TXT"
        rows, _ = self.run_survey(
            [name],
            {name: self.response(name, "annual_report", "Technical", "Notes")},
        )
        row = rows[name]
        self.assertFalse(row["name_already_aligned"])
        self.assertEqual(row["proposed_filename"], "GEO_2024_LFS_AR-Notes.txt")

    def test_a_null_descriptor_without_alignment_still_routes_to_a_person(self):
        # The rescue is ONLY for aligned names; the plain case is unchanged.
        name = "annual_report_final.txt"
        rows, _ = self.run_survey(
            [name],
            {name: self.response(name, "annual_report", "Technical", None)},
        )
        row = rows[name]
        self.assertFalse(row["name_already_aligned"])
        self.assertIn("descriptor_undeterminable", row["blocking_conditions"])
        self.assertEqual(row["suppressed_blocking"], [])
        self.assertEqual(row["recommended_action"], "needs_human")


if __name__ == "__main__":
    unittest.main()
