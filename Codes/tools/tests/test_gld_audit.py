from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import classifications
import gld_audit
import gld_folders
from packs import gld_pack
from registry import ToolRegistry


class GldAuditToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary_directory.name)
        self.registry = ToolRegistry()
        gld_pack(self.registry, self.workspace)
        self.survey, self.master, self.harmonized, self.do_file = self._make_survey()

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_registers_the_three_gld_tools(self) -> None:
        names = {tool["name"] for tool in self.registry.schemas()}

        self.assertTrue(
            {
                "run_gld_audit",
                "audit_gld_variable_coding",
                "analyze_gld_classification",
            }
            <= names
        )

    def test_valid_folder_naming_and_documentation_bundle(self) -> None:
        result = gld_audit.run_gld_audit(workspace=self.workspace, 
            root="GFFS",
            checks=["folder_structure", "naming", "documentation"],
        )

        self.assertEqual(result["surveys_scanned"], 1)
        self.assertEqual(result["issues"], [])

    def test_finds_a_missing_required_folder(self) -> None:
        (self.harmonized / "Data" / "Additional Data").rmdir()

        result = gld_audit.run_gld_audit(workspace=self.workspace, 
            root="GFFS",
            checks=["folder_structure"],
        )

        codes = {issue["code"] for issue in result["issues"]}
        self.assertIn("missing_directory", codes)
        self.assertTrue(
            any("Additional Data" in issue["path"] for issue in result["issues"])
        )

    def test_traces_how_weight_is_coded(self) -> None:
        result = gld_audit.audit_gld_variable_coding(workspace=self.workspace, 
            root="GFFS",
            variable="weight",
        )

        self.assertEqual(result["summary"], {"coded": 1})
        report = result["results"][0]
        self.assertEqual(report["status"], "coded")
        self.assertEqual(report["operations"][0]["kind"], "generate")
        self.assertTrue(report["operations"][0]["inside_marker_block"])

    def test_distinguishes_a_placeholder_from_real_coding(self) -> None:
        placeholder = self.workspace / "placeholder.do"
        placeholder.write_text(
            "*<_weight_>\ngen double weight = .\nlabel var weight \"Sampling weight\"\n*</_weight_>\n",
            encoding="utf-8",
        )

        result = gld_audit.audit_gld_variable_coding(workspace=self.workspace, 
            root="placeholder.do",
            variable="weight",
        )

        self.assertEqual(result["results"][0]["status"], "placeholder_only")

    def test_finds_template_and_machine_path_problems(self) -> None:
        with self.do_file.open("a", encoding="utf-8") as handle:
            handle.write('\nlocal server "/Users/example/Downloads/GLD"\n')
            handle.write("* TODO replace this\n")
            handle.write("*<_unfinished_>\n")

        result = gld_audit.run_gld_audit(workspace=self.workspace, 
            root="GFFS",
            checks=["template_compliance", "hardcoded_paths"],
        )

        codes = {issue["code"] for issue in result["issues"]}
        self.assertIn("machine_specific_path", codes)
        self.assertIn("unresolved_placeholder", codes)
        self.assertIn("marker_mismatch", codes)

    def test_static_classification_review_captures_versions_and_features(self) -> None:
        result = gld_audit.run_gld_audit(workspace=self.workspace, 
            root="GFFS",
            checks=["classification_coding"],
        )

        report = result["classification_coding"][0]
        self.assertEqual(report["isic_version_value"], "isic_4")
        self.assertEqual(report["isco_version_value"], "isco_2008")
        self.assertEqual(report["variables"]["industrycat_isic"]["status"], "coded")
        self.assertEqual(report["variables"]["occup_isco"]["status"], "coded")
        self.assertTrue(report["features"]["isic_zero_padding_present"])

    def _audit_with_isic_version(self, token: str) -> set:
        text = self.do_file.read_text(encoding="utf-8")
        self.do_file.write_text(
            text.replace('gen strL isic_version = "isic_4"',
                         f'gen strL isic_version = "{token}"'),
            encoding="utf-8")
        result = gld_audit.run_gld_audit(workspace=self.workspace,
            root="GFFS",
            checks=["classification_coding"],
        )
        return {issue["code"] for issue in result["issues"]}

    def test_isic_3_1_is_written_with_a_dot(self) -> None:
        # The GLD manual (Survey & ID module) and the Q-check helper list
        # write isic_3.1, and so do 135 of the 144 GLD do-files that set it
        # (worldbank/gld main, 2026-09-30).
        self.assertNotIn("invalid_isic_version",
                         self._audit_with_isic_version("isic_3.1"))

    def test_isic_3_1_with_an_underscore_is_flagged(self) -> None:
        self.assertIn("invalid_isic_version",
                      self._audit_with_isic_version("isic_3_1"))

    def test_isic_match_sweep_restores_leading_zeros_and_flags_review(self) -> None:
        # CHANGED (2026-09-30, classification tool): the owner said "Yes the
        # flaw about first2 needs fixes." The format pad4 (pad to a fixed 4)
        # is now padded (pad to the code's full width), so the call gives
        # width=4 and reads the format padded. The assertions are the same:
        # 100 becomes 0100 and matches, 999 does not, and 2% unmatched
        # still asks for human review.
        helper = self.workspace / "isic_codes.txt"
        helper.write_text(
            "Code,Label,Version\n0100,Agriculture,isic_4\n0111,Crops,isic_4\n",
            encoding="utf-8",
        )

        result = classifications.analyze_gld_classification(workspace=self.workspace, 
            classification="isic",
            helper_path="isic_codes.txt",
            counts={"100": 98, "999": 2},
            documented_version="isic_4",
            width=4,
        )

        padded = next(
            row
            for row in result["candidate_sweep"]
            if row["version"] == "isic_4" and row["configuration"] == "padded"
        )
        self.assertEqual(padded["match_rate"], 50.0)
        self.assertTrue(padded["human_review"])
        self.assertTrue(result["decision_required"])

    def test_isco_match_sweep_tests_three_digit_trailing_zero(self) -> None:
        # CHANGED (2026-09-30, classification tool): the owner said "Yes the
        # flaw about first2 needs fixes." The format pad3t0 has the new name
        # group_plus_0. It is the same rule (pad to 3, then add "0"), and the
        # sweep tests it when the width is 3, here the longest code. The
        # assertion is the same.
        helper = self.workspace / "isco_codes.txt"
        helper.write_text(
            "Code,Label,Version\n1110,Managers,isco_2008\n2140,Engineers,isco_2008\n",
            encoding="utf-8",
        )

        result = classifications.analyze_gld_classification(workspace=self.workspace, 
            classification="isco",
            helper_path="isco_codes.txt",
            codes=["111", "214"],
        )

        match = next(
            row
            for row in result["candidate_sweep"]
            if row["version"] == "isco_2008"
            and row["configuration"] == "group_plus_0"
        )
        self.assertEqual(match["match_rate"], 100.0)

    def test_gld_roots_cannot_escape_the_workspace(self) -> None:
        result = json.loads(self.registry.execute(
            "run_gld_audit",
            {"root": "../outside"},
        ))

        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "ValueError")

    def test_summary_counts_every_issue_and_comes_before_the_lists(self) -> None:
        (self.harmonized / "Data" / "Additional Data").rmdir()
        (self.harmonized / "Work").rmdir()

        result = gld_audit.run_gld_audit(workspace=self.workspace,
            root="GFFS",
            checks=["folder_structure"],
            max_issues=1,
        )

        self.assertTrue(result["issues_truncated"])
        self.assertEqual(len(result["issues"]), 1)
        self.assertEqual(result["issues_found"], 2)
        self.assertEqual(result["summary"]["errors"], 2)
        keys = list(result)
        self.assertLess(keys.index("summary"), keys.index("issues"))

    def test_max_reports_caps_the_per_file_reports(self) -> None:
        second = self.harmonized / "Programs" / "second.do"
        second.write_text(self._valid_do_file(self.harmonized.name), encoding="utf-8")

        result = gld_audit.run_gld_audit(workspace=self.workspace,
            root="GFFS",
            checks=["variable_coding", "classification_coding"],
            max_reports=1,
        )

        self.assertTrue(result["reports_truncated"])
        self.assertEqual(len(result["variable_coding"]), 1)
        self.assertEqual(len(result["classification_coding"]), 1)

    def test_a_short_form_harmonized_folder_is_named_in_the_report(self) -> None:
        short = self.survey / "ARM_2024_LFS_V01_M_A_GLD"
        (short / "Programs").mkdir(parents=True)

        result = gld_audit.run_gld_audit(workspace=self.workspace,
            root="GFFS",
            checks=["folder_structure"],
        )

        flagged = [
            issue["path"]
            for issue in result["issues"]
            if issue["code"] == "unrecognised_gld_child"
        ]
        self.assertEqual(flagged, ["GFFS/ARM/ARM_2024_LFS/ARM_2024_LFS_V01_M_A_GLD"])

    def test_survey_context_names_the_container_not_a_misnamed_child(self) -> None:
        short = self.survey / "ARM_2024_LFS_V01_M_A_GLD" / "Programs"
        short.mkdir(parents=True)

        self.assertEqual(gld_folders.survey_context(short / "harm.do"), "ARM_2024_LFS")
        self.assertEqual(gld_folders.survey_context(self.do_file), "ARM_2024_LFS")
        self.assertIsNone(gld_folders.survey_context(self.workspace / "GFFS" / "x.do"))

    def test_the_short_harmonized_form_is_not_preferred(self) -> None:
        # Only a HARM_NAME folder is preferred; a short-form tree falls back
        # to every do-file under root, and both carry the container's name.
        container = self.workspace / "GFFS" / "BOL_2024_LFS"
        raw = container / "BOL_2024_LFS_V01_M" / "Programs"
        raw.mkdir(parents=True)
        (raw / "raw.do").write_text("gen weight = 2\n", encoding="utf-8")
        short = container / "BOL_2024_LFS_V01_M_A_GLD" / "Programs"
        short.mkdir(parents=True)
        (short / "harm.do").write_text("gen weight = 1\n", encoding="utf-8")

        result = gld_audit.audit_gld_variable_coding(workspace=self.workspace,
            root="GFFS/BOL_2024_LFS",
            variable="weight",
        )

        self.assertEqual(result["files_scanned"], 2)
        self.assertEqual({r["survey"] for r in result["results"]}, {"BOL_2024_LFS"})

    def _make_survey(self) -> tuple[Path, Path, Path, Path]:
        base = "ARM_2024_LFS"
        survey = self.workspace / "GFFS" / "ARM" / base
        master = survey / f"{base}_V01_M"
        harmonized = survey / f"{base}_V01_M_V01_A_GLD"
        for relative in (
            "Data/Original",
            "Data/Stata",
            "Doc/Questionnaires",
            "Doc/Technical",
            "Programs",
        ):
            (master / relative).mkdir(parents=True, exist_ok=True)
        for relative in (
            "Data/Harmonized",
            "Data/Additional Data",
            "Doc/Questionnaires",
            "Doc/Technical",
            "Programs",
            "Work",
        ):
            (harmonized / relative).mkdir(parents=True, exist_ok=True)

        questionnaire = f"{base}_Q-Main.pdf"
        for folder in (master, harmonized):
            (folder / "Doc" / "Questionnaires" / questionnaire).write_bytes(b"%PDF")
            (folder / "Doc" / "Technical" / "Where is this data from - ReadMe.txt").write_text(
                "Data access: other\n",
                encoding="utf-8",
            )

        do_file = harmonized / "Programs" / f"{harmonized.name}_ALL.do"
        do_file.write_text(self._valid_do_file(harmonized.name), encoding="utf-8")
        return survey, master, harmonized, do_file

    @staticmethod
    def _valid_do_file(harmonized_name: str) -> str:
        return f'''if "`c(username)'" == "wb510859" {{
    local server "C:/Users/`c(username)'/OneDrive - WBG/GLD - Current Contributors/510859_AS"
}}
else {{
    local server "C:/Users/`c(username)'/WBG/GLD - Current Contributors/510859_AS"
}}
local country "ARM"

*<_weight_>
gen double weight = raw_weight
label var weight "Sampling weight"
*</_weight_>

*<_isic_version_>
gen strL isic_version = "isic_4"
label var isic_version "Version of ISIC used"
*</_isic_version_>

*<_industrycat_isic_>
gen str4 industrycat_isic = ""
replace industrycat_isic = string(raw_industry, "%04.0f") if !missing(raw_industry)
replace industrycat_isic = substr(string(raw_industry, "%04.0f"), 1, 2) + "00" if grouped == 1
replace industrycat_isic = "" if lstatus != 1
label var industrycat_isic "ISIC code"
*</_industrycat_isic_>

*<_industrycat10_>
gen byte industrycat10 = .
replace industrycat10 = 1 if substr(industrycat_isic, 1, 2) == "01"
label var industrycat10 "Industry classification"
*</_industrycat10_>

*<_isco_version_>
gen strL isco_version = "isco_2008"
label var isco_version "Version of ISCO used"
*</_isco_version_>

*<_occup_isco_>
gen str4 occup_isco = ""
replace occup_isco = string(raw_occupation, "%03.0f") + "0" if !missing(raw_occupation)
replace occup_isco = "" if lstatus != 1
label var occup_isco "ISCO code"
*</_occup_isco_>

keep weight isic_version industrycat_isic industrycat10 isco_version occup_isco
order weight isic_version industrycat_isic industrycat10 isco_version occup_isco
compress
save "`path_output'/{harmonized_name}_ALL.dta", replace
'''


if __name__ == "__main__":
    unittest.main()
