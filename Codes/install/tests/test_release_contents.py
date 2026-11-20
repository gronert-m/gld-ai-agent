"""Check curated release bytes against committed runtime resources, without AI."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

INSTALL = Path(__file__).resolve().parents[1]
SOURCE = INSTALL.parents[1]
sys.path.insert(0, str(INSTALL))
import release


# These are runtime reader resources, not filenames inferred from arbitrary code
# strings. Loading and corruption checks belong to test_runtime_probe.py.
RUNTIME_ASSETS = (
    "Codes/docreview/classifier_config.yaml",
    "Codes/docreview/classifier_prompt.txt",
    "Codes/docreview/PROMPT_VERSIONS.md",
    "Environment Prepping/document_taxonomy.yaml",
    "Environment Prepping/gffs_folder_schema.yaml",
    "Environment Prepping/readability_statuses.yaml",
    "Environment Prepping/blocking_conditions.yaml",
    "Environment Prepping/languages.yaml",
    "Environment Prepping/classification_versions.yaml",
    "Environment Prepping/ai_classifier_output.schema.json",
    "Environment Prepping/review_table.yaml",
    "Environment Prepping/audit_log.yaml",
    "Environment Prepping/provenance_readme.yaml",
    "Environment Prepping/extraction_segment.yaml",
    "Environment Prepping/Where is this data from - ReadMe.txt",
    "Environment Prepping/GFFS_Structure_and_Naming_Convention.md",
    "Environment Prepping/Doc_Folder_Naming_Convention.md",
    "Environment Prepping/merge_investigation_playbook.md",
    "Environment Prepping/ai_classifier_output.README.md",
    "Codes/assembly/classification_vocabulary.yaml",
    "Codes/assembly/currency_names.yaml",
    "Codes/assembly/prompts/dataset-classification.md",
    "Codes/assembly/schemas/dataset-classification.schema.json",
    "Codes/docmap/docmap_blocks.py",
    "Codes/docmap/docmap_view.py",
    "Codes/docmap/prompts/document-blocks.md",
    "Codes/docmap/prompts/document-map.md",
    "Codes/docmap/schemas/document_map_answer.schema.json",
    "Codes/docmap/schemas/document_map.schema.json",
    "Codes/questionnaire_index/prompts/question-index.md",
    "Codes/questionnaire_index/schemas/question-index.schema.json",
    "Codes/varprofile/prompts/questionnaire-label-specialist.md",
    "Codes/varprofile/schemas/reviewed-labels.schema.json",
    "Codes/varprofile/schemas/questionnaire-label-proposals.schema.json",
    "Codes/tools/resources/isic_codes.txt",
    "Codes/tools/resources/isco_codes.txt",
    "Codes/tools/resources/NACE2_ISIC4.txt",
    "Codes/tools/resources/ISIC31_ISIC4.txt",
    "Codes/tools/resources/from_isco_88_to_isco_08_direct.txt",
    "Codes/harmonization/templates/GLD_Harmonization_Template.do",
    "Codes/harmonization/templates/template-source.json",
    "Codes/harmonization/compare_assessment.py",
    "Codes/harmonization/compare_session.py",
    "Codes/harmonization/prompts/reuse-assessment.md",
    "Codes/harmonization/schemas/reuse-assessment.schema.json",
    # Added (2026-10-15, reply style): the shared block of reply rules.
    "Codes/readiness/reply-rules.md",
)


class ReleaseContentsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="gld release contents ")
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.code = Path(cls.tmp.name) / "code"
        release.export(SOURCE, cls.code, "0.0.0-contents", ["Offline content regression."])
        cls.manifest = json.loads((cls.code / "release.json").read_text(encoding="utf-8"))
        cls.blobs = {}
        tree = subprocess.check_output([
            "git", "-C", str(SOURCE), "ls-tree", "-r", "-z",
            cls.manifest["source_commit"],
        ])
        for entry in tree.split(b"\0"):
            if entry:
                header, name = entry.split(b"\t", 1)
                _mode, kind, digest = header.split()
                if kind == b"blob":
                    cls.blobs[name.decode("utf-8")] = digest.decode("ascii")

    def assert_committed_resource(self, name):
        self.assertIn(name, self.blobs, f"Audited resource is not committed: {name}")
        self.assertIn(name, self.manifest["files"], f"Release omitted: {name}")
        path = self.code / name
        self.assertTrue(path.is_file(), f"Release file is absent: {name}")
        data = path.read_bytes()
        # Compare with Git's committed blob rather than the mutable checkout.
        blob = b"blob " + str(len(data)).encode("ascii") + b"\0" + data
        self.assertEqual(self.blobs[name], hashlib.sha1(blob).hexdigest(), name)
        self.assertEqual(self.manifest["files"][name], hashlib.sha256(data).hexdigest(), name)

    def test_all_tracked_skills_and_companions_keep_their_committed_bytes(self):
        expected = {name for name in self.blobs if name.startswith("skills/")}
        actual = {name for name in self.manifest["files"] if name.startswith("skills/")}
        self.assertTrue(any(name.endswith("/SKILL.md") for name in expected))
        self.assertTrue(any("/assets/" in name for name in expected))
        self.assertTrue(any("/references/" in name for name in expected))
        self.assertTrue(any("/scripts/" in name for name in expected))
        self.assertEqual(expected, actual, "Release skills must retain their companion files")
        for name in sorted(expected):
            with self.subTest(resource=name):
                self.assert_committed_resource(name)

    def test_audited_runtime_resources_keep_their_committed_bytes(self):
        for name in RUNTIME_ASSETS:
            with self.subTest(resource=name):
                self.assert_committed_resource(name)

    def test_the_language_list_ships_as_yaml_and_the_workbook_stays_in_the_source(self):
        # The doc check reads languages.yaml at run time. The workbook
        # language_schema.xlsx is its source, and make_languages.py converts
        # it, so the release needs the yaml and not the workbook.
        self.assert_committed_resource("Environment Prepping/languages.yaml")
        self.assert_committed_resource("Codes/docreview/make_languages.py")
        self.assertIn("Environment Prepping/language_schema.xlsx", self.blobs)
        self.assertNotIn("Environment Prepping/language_schema.xlsx", self.manifest["files"])

    def test_staged_profiler_helpers_are_complete(self):
        # build_profiles.stage_profiler copies both trees; Stata helpers call
        # the Python scripts by relative path when this bundled profiler is used.
        prefixes = ("Codes/Summarized Data/gld_var_profile/do/",
                    "Codes/Summarized Data/gld_var_profile/scripts/")
        expected = {name for name in self.blobs if name.startswith(prefixes)}
        self.assertTrue(any(name.endswith(".do") for name in expected))
        self.assertTrue(any(name.endswith(".py") for name in expected))
        for name in sorted(expected):
            with self.subTest(resource=name):
                self.assert_committed_resource(name)


if __name__ == "__main__":
    unittest.main()
