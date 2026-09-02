"""Symlink confinement for the GLD audit tools.

The root argument was always confined. These tests cover the paths the walks
discover under the root: a symlink planted inside the workspace must not
carry the audit, or its report, outside.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from packs import gld_pack  # noqa: E402
from registry import ToolRegistry  # noqa: E402

SECRET = (
    'local server "/Users/victim/Downloads/GLD-SECRET"\n'
    "* TODO rotate the key OUTSIDE-TOKEN\n"
    "*<_weight_>\ngen double weight = secret_rhs\n*</_weight_>\n"
)
README = "Where is this data from - ReadMe.txt"


class SymlinkConfinementTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.workspace = tmp / "ws"
        self.workspace.mkdir()
        self.outside = tmp / "outside"
        self.outside.mkdir()
        (self.outside / "secret.do").write_text(SECRET, encoding="utf-8")
        harm = self.outside / "GEO_2024_LFS_V01_M_V01_A_GLD"
        (harm / "Programs").mkdir(parents=True)
        (harm / "Programs" / f"{harm.name}_ALL.do").write_text(SECRET, encoding="utf-8")
        master = self.outside / "PER_2024_LFS_V01_M"
        (master / "Doc" / "Questionnaires").mkdir(parents=True)
        (master / "Doc" / "Questionnaires" / "OUTSIDE_questionnaire.pdf").write_bytes(b"%PDF")
        (self.outside / "harm_out").mkdir()
        (self.outside / "harm_out" / "OUTSIDE_output.dta").write_bytes(b"x")
        (self.outside / "tech_out").mkdir()
        (self.outside / "tech_out" / README).write_text("Data access: other\n")
        (self.outside / "tech_out" / "OUTSIDE_note.docx").write_bytes(b"x")
        try:
            self._plant_symlinks(harm, master)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")
        self.registry = ToolRegistry()
        gld_pack(self.registry, self.workspace)

    def _plant_symlinks(self, harm: Path, master: Path) -> None:
        ws = self.workspace
        # a file symlink under a plain root
        (ws / "GFFS").mkdir()
        (ws / "GFFS" / "link.do").symlink_to(self.outside / "secret.do")
        # a harmonized child that is itself a symlink
        (ws / "GEO_2024_LFS").mkdir()
        (ws / "GEO_2024_LFS" / harm.name).symlink_to(harm)
        # a master child that is a symlink, beside a real harmonized folder
        per = ws / "PER_2024_LFS"
        (per / "PER_2024_LFS_V01_M_V01_A_GLD" / "Programs").mkdir(parents=True)
        (per / master.name).symlink_to(master)
        # a file symlink inside a real Programs folder
        arm = ws / "ARM_2024_LFS" / "ARM_2024_LFS_V01_M_V01_A_GLD"
        (arm / "Programs").mkdir(parents=True)
        (arm / "Programs" / f"{arm.name}_ALL.do").symlink_to(self.outside / "secret.do")
        # symlinked subfolders inside a real harmonized folder
        bol = ws / "BOL_2024_LFS" / "BOL_2024_LFS_V01_M_V01_A_GLD"
        (bol / "Data").mkdir(parents=True)
        (bol / "Doc").mkdir()
        (bol / "Data" / "Harmonized").symlink_to(self.outside / "harm_out")
        (bol / "Doc" / "Technical").symlink_to(self.outside / "tech_out")

    def _call(self, name: str, args: dict) -> tuple[dict, str]:
        text = self.registry.execute(name, args)
        return json.loads(text), text

    def assertNothingLeaked(self, text: str) -> None:
        self.assertNotIn("GLD-SECRET", text)
        self.assertNotIn("OUTSIDE", text)
        self.assertNotIn(str(self.outside), text)
        self.assertNotIn(str(self.outside.resolve()), text)

    def test_a_file_symlink_under_root_is_not_read(self) -> None:
        result, text = self._call(
            "audit_gld_variable_coding", {"root": "GFFS", "variable": "weight"}
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["files_scanned"], 0)
        self.assertNothingLeaked(text)

    def test_a_symlinked_harmonized_child_is_skipped(self) -> None:
        result, text = self._call(
            "run_gld_audit",
            {"root": "GEO_2024_LFS",
             "checks": ["folder_structure", "hardcoded_paths",
                        "template_compliance", "variable_coding"]},
        )
        self.assertTrue(result["ok"])
        self.assertNothingLeaked(text)
        # the container has no real child left, so it is not a survey at all
        self.assertEqual(result["surveys_scanned"], 0)
        self.assertEqual(result["variable_coding"], [])
        self.assertIn("no_survey_folders", {i["code"] for i in result["issues"]})

    def test_a_symlinked_master_child_is_skipped(self) -> None:
        result, text = self._call(
            "run_gld_audit",
            {"root": "PER_2024_LFS", "checks": ["folder_structure", "documentation"]},
        )
        self.assertTrue(result["ok"])
        self.assertNothingLeaked(text)
        self.assertEqual(result["surveys_scanned"], 1)
        self.assertIn("missing_master_folder", {i["code"] for i in result["issues"]})

    def test_a_file_symlink_inside_programs_is_not_read(self) -> None:
        result, text = self._call(
            "run_gld_audit",
            {"root": "ARM_2024_LFS",
             "checks": ["naming", "hardcoded_paths", "template_compliance",
                        "variable_coding"]},
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["surveys_scanned"], 1)
        self.assertNothingLeaked(text)
        # the only do-file is a link out, so the folder counts as having none
        self.assertIn("missing_harmonization_do_file",
                      {i["code"] for i in result["issues"]})

    def test_symlinked_subfolders_are_reported_missing_not_followed(self) -> None:
        result, text = self._call(
            "run_gld_audit",
            {"root": "BOL_2024_LFS",
             "checks": ["folder_structure", "naming", "documentation"]},
        )
        self.assertTrue(result["ok"])
        self.assertNothingLeaked(text)
        harm = "BOL_2024_LFS/BOL_2024_LFS_V01_M_V01_A_GLD"
        by_code = {}
        for issue in result["issues"]:
            by_code.setdefault(issue["code"], set()).add(issue["path"])
        self.assertIn(f"{harm}/Data/Harmonized", by_code["missing_directory"])
        self.assertIn(f"{harm}/Doc/Technical", by_code["missing_directory"])
        # the readme behind the link does not count; the path named is lexical
        self.assertIn(f"{harm}/Doc/Technical", by_code["provenance_readme_count"])

    def test_a_symlink_given_as_root_is_refused_without_echoing_the_target(self) -> None:
        (self.workspace / "rootlink").symlink_to(self.outside)
        result, text = self._call("run_gld_audit", {"root": "rootlink"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "ValueError")
        self.assertNotIn(str(self.outside.resolve()), text)
        result, _ = self._call(
            "audit_gld_variable_coding", {"root": "GFFS/link.do", "variable": "weight"}
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "ValueError")

    def test_a_real_do_file_next_to_the_symlink_is_still_audited(self) -> None:
        (self.workspace / "GFFS" / "real.do").write_text(SECRET, encoding="utf-8")
        result, text = self._call(
            "audit_gld_variable_coding", {"root": "GFFS", "variable": "weight"}
        )
        self.assertEqual(result["files_scanned"], 1)
        self.assertEqual(result["results"][0]["do_file"], "GFFS/real.do")
        self.assertIn("secret_rhs", text)

    def test_a_symlink_that_stays_inside_the_workspace_is_kept(self) -> None:
        (self.workspace / "GFFS" / "real.do").write_text(SECRET, encoding="utf-8")
        (self.workspace / "GFFS" / "inner.do").symlink_to(self.workspace / "GFFS" / "real.do")
        result, _ = self._call(
            "audit_gld_variable_coding", {"root": "GFFS", "variable": "weight"}
        )
        self.assertEqual(result["files_scanned"], 2)
        self.assertEqual({r["do_file"] for r in result["results"]},
                         {"GFFS/inner.do", "GFFS/real.do"})


if __name__ == "__main__":
    unittest.main()
