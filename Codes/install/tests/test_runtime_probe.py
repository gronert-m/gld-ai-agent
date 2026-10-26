"""Exercise real packaged readers without credentials, network or model calls."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parents[1]
SOURCE = HERE.parents[1]
sys.path.insert(0, str(HERE))
import gld
import probe
import release


class RuntimeProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.export_tmp = tempfile.TemporaryDirectory(prefix="gld real runtime export ")
        cls.base = Path(cls.export_tmp.name) / "code"
        # Use the release selector and real committed runtime files, including
        # the pinned guidance snapshots that a shallow install must read.
        release.export(SOURCE, cls.base, "0.0.0-probe", ["Local regression test."])
        # The test must exercise this working change before it is committed.
        shutil.copyfile(HERE / "probe.py", cls.base / "Codes/install/probe.py")
        for relative in ("Codes/harmonization/schemas/reuse-assessment.schema.json",
                         "Codes/harmonization/prompts/reuse-assessment.md"):
            target = cls.base / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / relative, target)
        cls.refresh_manifest(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls.export_tmp.cleanup()

    @staticmethod
    def refresh_manifest(code):
        manifest = gld.read_json(code / "release.json")
        manifest["files"] = {
            path.relative_to(code).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in code.rglob("*") if path.is_file() and path.name != "release.json"
        }
        gld.atomic_json(code / "release.json", manifest)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gld runtime é ")
        self.addCleanup(self.tmp.cleanup)
        self.code = Path(self.tmp.name) / "code"
        shutil.copytree(self.base, self.code)

    def problems(self):
        return probe.runtime_assets(self.code)

    def assert_problem(self, expected):
        problems = self.problems()
        self.assertTrue(problems, "Damaged runtime assets must fail the probe")
        self.assertIn(expected, "\n".join(problems))

    def test_real_export_live_config_and_prompt_render_without_provider(self):
        original_import = probe.importlib.import_module
        configs, renders, forbidden_calls = [], [], []

        def inspect_import(name):
            module = original_import(name)
            if name.endswith(".classifier_config"):
                load = module.load_classifier_config

                def record_config(path):
                    config = load(path)
                    configs.append(config)
                    return config

                module.load_classifier_config = record_config
            if name.endswith(".model_adapter"):
                render = module.ModelAdapter.render_prompt

                def record_render(adapter, packet):
                    self.assertIsNone(adapter._client)
                    self.assertEqual(adapter.budget.limit, 0)
                    result = render(adapter, packet)
                    renders.append(result)
                    return result

                module.ModelAdapter.render_prompt = record_render
                for attribute in ("classify", "_build_client"):
                    guard = Mock(side_effect=AssertionError("A runtime probe cannot call a model"))
                    setattr(module.ModelAdapter, attribute, guard)
                    forbidden_calls.append(guard)
            return module

        with patch.object(probe.importlib, "import_module", side_effect=inspect_import), \
             patch("socket.socket.connect", side_effect=AssertionError("No network")), \
             patch("urllib.request.urlopen", side_effect=AssertionError("No network")):
            self.assertEqual(self.problems(), [])
        self.assertEqual([config.mode for config in configs], ["live"])
        self.assertEqual(configs[0].prompt.path,
                         (self.code / "Codes/docreview/classifier_prompt.txt").resolve())
        self.assertEqual(len(renders), 1)
        stable, context = renders[0]
        self.assertIn("questionnaire", stable)
        self.assertIn("installation-check.txt", context)
        self.assertNotIn("{{TAXONOMY}}", stable)
        for guard in forbidden_calls:
            guard.assert_not_called()

    def test_missing_prompt_registry(self):
        (self.code / "Codes/docreview/PROMPT_VERSIONS.md").unlink()
        self.assert_problem("PROMPT_VERSIONS.md")

    def test_registry_without_active_version(self):
        (self.code / "Codes/docreview/PROMPT_VERSIONS.md").write_text(
            "# No attributed prompt versions\n", encoding="utf-8")
        self.assert_problem("has no row")

    def test_corrupt_registry_hash(self):
        path = self.code / "Codes/docreview/PROMPT_VERSIONS.md"
        data = path.read_text(encoding="utf-8")
        prompt_hash = hashlib.sha256(
            (self.code / "Codes/docreview/classifier_prompt.txt").read_bytes()).hexdigest()
        path.write_text(data.replace(prompt_hash, "0" * 64), encoding="utf-8")
        self.assert_problem("records sha256")

    def test_missing_and_changed_prompt(self):
        path = self.code / "Codes/docreview/classifier_prompt.txt"
        original = path.read_bytes()
        path.unlink()
        self.assert_problem("prompt.path does not exist")
        path.write_bytes(original + b"\nUnattributed prompt change\n")
        self.assert_problem("records sha256")

    def test_matching_ledger_does_not_hide_unrenderable_prompt(self):
        prompt = self.code / "Codes/docreview/classifier_prompt.txt"
        before = hashlib.sha256(prompt.read_bytes()).hexdigest()
        prompt.write_bytes(prompt.read_bytes() + b"\n{{MISSING_REFERENCE_BLOCK}}\n")
        ledger = self.code / "Codes/docreview/PROMPT_VERSIONS.md"
        ledger.write_text(ledger.read_text(encoding="utf-8").replace(
            before, hashlib.sha256(prompt.read_bytes()).hexdigest()), encoding="utf-8")
        self.assert_problem("unrendered placeholders")

    def test_every_classifier_contract_is_required(self):
        with probe._runtime_modules(self.code) as load:
            filenames = tuple(load("Codes.docreview.contracts").CONTRACT_FILES.values())
        for name in filenames:
            with self.subTest(contract=name):
                path = self.code / "Environment Prepping" / name
                original = path.read_bytes()
                try:
                    path.unlink()
                    self.assert_problem(name)
                finally:
                    path.write_bytes(original)

    def test_malformed_contracts_are_reported(self):
        for name in ("document_taxonomy.yaml", "ai_classifier_output.schema.json"):
            with self.subTest(contract=name):
                path = self.code / "Environment Prepping" / name
                original = path.read_bytes()
                try:
                    path.write_text("{ invalid", encoding="utf-8")
                    self.assert_problem("Document classifier contracts failed")
                finally:
                    path.write_bytes(original)

    def test_inconsistent_contracts_are_reported(self):
        path = self.code / "Environment Prepping/gffs_folder_schema.yaml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("Questionnaires", "WrongDestination"), encoding="utf-8")
        self.assert_problem("Destinations disagree")

    def test_missing_skill_catalog(self):
        shutil.rmtree(self.code / "skills")
        self.assert_problem("skills/*/SKILL.md")

    def test_pipeline_prompts_vocabularies_and_schemas_are_required(self):
        for relative in (
                "Codes/assembly/classification_vocabulary.yaml",
                "Codes/assembly/currency_names.yaml",
                "Codes/assembly/prompts/dataset-classification.md",
                "Codes/assembly/schemas/dataset-classification.schema.json",
                "Codes/docmap/prompts/document-map.md",
                "Codes/docmap/schemas/document_map_answer.schema.json",
                "Codes/docmap/schemas/document_map.schema.json",
                "Codes/questionnaire_index/prompts/question-index.md",
                "Codes/questionnaire_index/schemas/question-index.schema.json",
                "Codes/varprofile/schemas/reviewed-labels.schema.json",
                "Codes/varprofile/schemas/questionnaire-label-proposals.schema.json",
                "Codes/harmonization/schemas/reuse-assessment.schema.json",
                "Codes/harmonization/prompts/reuse-assessment.md"):
            with self.subTest(resource=relative):
                path = self.code / relative
                original = path.read_bytes()
                try:
                    path.unlink()
                    self.assert_problem(path.name)
                finally:
                    path.write_bytes(original)

    def test_empty_vocabulary_and_corrupt_output_schema(self):
        path = self.code / "Codes/assembly/classification_vocabulary.yaml"
        path.write_text("{}", encoding="utf-8")
        self.assert_problem("classification_vocabulary.yaml has no")
        path = self.code / "Codes/varprofile/schemas/reviewed-labels.schema.json"
        path.write_text('{"type": "invalid-json-schema-type"}', encoding="utf-8")
        self.assert_problem("reviewed-labels.schema.json failed (SchemaError)")

    def test_empty_skill(self):
        path = next((self.code / "skills").glob("*/SKILL.md"))
        path.write_text("", encoding="utf-8")
        self.assert_problem(path.relative_to(self.code).as_posix() + " is empty")

    def test_missing_reference_codes_and_damaged_crosswalk(self):
        path = self.code / "Codes/tools/resources/isic_codes.txt"
        path.unlink()
        self.assert_problem("isic_codes.txt")
        table = self.code / "Codes/tools/resources/NACE2_ISIC4.txt"
        table.write_bytes(table.read_bytes() + b"\n")
        self.assert_problem("NACE2_ISIC4.txt")

    def test_canonical_template_and_provenance_are_required(self):
        path = self.code / "Codes/harmonization/templates/template-source.json"
        original = path.read_bytes()
        path.unlink()
        self.assert_problem("template-source.json")
        path.write_bytes(original)
        template = self.code / "Codes/harmonization/templates/GLD_Harmonization_Template.do"
        template.write_bytes(template.read_bytes() + b"\n")
        self.assert_problem("differs from its source manifest")

    def test_checks_do_not_reuse_another_tree_or_cached_crosswalk(self):
        self.assertEqual(self.problems(), [])
        table = self.code / "Codes/tools/resources/NACE2_ISIC4.txt"
        table.write_bytes(b"damaged after the successful probe")
        self.assert_problem("NACE2_ISIC4.txt")

    def smoke(self, code):
        with patch.object(probe, "REPO", code), \
             patch.object(probe, "package_checks", return_value=([], {})), \
             patch.object(probe.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            return probe.smoke()

    def test_smoke_includes_runtime_readers(self):
        self.assertEqual(self.smoke(self.code)["problems"], [])
        (self.code / "Codes/docreview/PROMPT_VERSIONS.md").unlink()
        result = self.smoke(self.code)
        self.assertEqual(result["model_calls"], 0)
        self.assertIn("PROMPT_VERSIONS.md", "\n".join(result["problems"]))

    def test_manifest_valid_original_omission_stops_install_before_activation(self):
        # The original broken release had no ledger in its manifest. Its
        # checksums were valid; only exercising live startup reveals the gap.
        (self.code / "Codes/docreview/PROMPT_VERSIONS.md").unlink()
        self.refresh_manifest(self.code)
        gld.verify_release(self.code)
        local = Path(self.tmp.name) / "LocalAppData"
        root = local / "GLD"
        bin_dir = local / "Microsoft/WindowsApps"

        def fake_git(*args, **kwargs):
            if args[0] == "clone":
                shutil.copytree(Path(args[-2]), Path(args[-1]))
            return "a" * 40

        def fake_environment_run(args, **kwargs):
            if str(args[-1]) == "--smoke":
                return json.dumps(self.smoke(Path(args[1]).parents[2]))
            self.assertIn(args[2], ("venv", "pip"))
            return ""

        with patch.dict(os.environ, LOCALAPPDATA=str(local), PATH=str(bin_dir)), \
             patch.object(gld, "default_root", return_value=root), \
             patch.object(gld, "platform_check"), \
             patch.object(gld, "git", side_effect=fake_git), \
             patch.object(gld, "run", side_effect=fake_environment_run), \
             patch.object(gld, "activate") as activate, \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as errors:
            status = gld.install_main(self.code, ["--non-interactive"])
        self.assertEqual(status, 1)
        self.assertIn("PROMPT_VERSIONS.md", errors.getvalue())
        activate.assert_not_called()
        self.assertFalse((root / "current.json").exists())
        self.assertFalse(list((root / "releases").iterdir()))


if __name__ == "__main__":
    unittest.main()
