from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1]
REPO = SKILL.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SKILL / "scripts"))

import run_pipeline  # noqa: E402
from gld_pipeline.common import load_json  # noqa: E402
from validate_pipeline_output import validate_packet  # noqa: E402


PINNED_TEMPLATE_SHA256 = "62ed702a6b7bfb278768cf26326aa24daf300ed95c2f6a606ec7da7660bbdc26"
TEMPLATE_DERIVED = {
    "educat5", "educat4",
    "industrycat4", "industrycat4_2", "industrycat4_year", "industrycat4_2_year",
    "occup_skill", "occup_skill_2", "occup_skill_year", "occup_skill_2_year",
    "laborincome",
}


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def reviewed_survey(base: Path) -> tuple[Path, Path]:
    root = base / "TST_2025_DEMO" / "TST_2025_DEMO_V01_M_V01_A_GLD"
    work1 = root / "Work" / "1 - Metadata Comparison"
    work2 = root / "Work" / "2 - Identification"
    work1.mkdir(parents=True)
    work2.mkdir(parents=True)
    (work1 / "TST_2025_DEMO_Metadata_Comparison.md").write_text(
        "# Metadata Comparison\n\n## 6. Review Approval\n\n"
        "- Status: approve\n- Reviewer: Pipeline Test\n"
        "- Explanation: Reviewed for the pinned-template test.\n",
        encoding="utf-8",
    )
    write_json(work1 / "TST_2025_DEMO_Metadata_Comparison.json", {
        "meta": {"country": "TST", "year": "2025", "survey": "DEMO"},
        "units": [],
    })
    write_json(work1 / "TST_2025_DEMO_source_data_schema.json", {
        "schema_version": "source-data-schema-draft-1",
        "survey": {"countrycode": "TST", "year": "2025", "survey": "DEMO"},
        "units": [],
    })
    (work2 / "TST_2025_DEMO_Identification_Report.md").write_text(
        "# Identification Report\n\n## Review Approval\n\n"
        "- Status: approve\n- Reviewer: Pipeline Test\n"
        "- Explanation: Reviewed for the pinned-template test.\n",
        encoding="utf-8",
    )
    write_json(work2 / "TST_2025_DEMO_Identification_Decisions.json", {
        "schema_version": "gld-identification-draft-1",
        "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
        "ids": {}, "weights": {}, "geo_significance": {},
        "education": {"highest_safe_target": "educat7"},
        "migration": {}, "ind_occ_class": {}, "lstatus": {},
        "survey_structure": {},
        "user_review_items": [],
    })
    command = base / "stata_command.json"
    write_json(command, {
        "argv": [
            sys.executable,
            str((FIXTURES / "stub_stata.py").resolve()),
            "{program}",
            "{survey_root}",
        ]
    })
    return root, command


def arguments(root: Path, command: Path, base: Path) -> argparse.Namespace:
    (base / "empty-corpus").mkdir(parents=True, exist_ok=True)
    return argparse.Namespace(
        survey_root=str(root),
        stata_command_json=str(command),
        template_file=str(FIXTURES / "GLD_Harmonization_Template.pinned.do"),
        production_program=None,
        corpus_root=str(base / "empty-corpus"),
        archive_root=str(base / "unused-archive"),
        series_root=str(base),
    )


def complete_mapping() -> list[dict[str, object]]:
    schema = load_json(REPO / "gld-schema" / "gld_schema_seed.yaml")
    return [
        {
            "target": target,
            "block": "canonical GLD target",
            "sources": [],
            "universe": "not applicable in execution fixture",
            "confidence": "high",
        }
        for target in schema["variable_order"]
        if target not in TEMPLATE_DERIVED
    ]


class PinnedTemplateEndToEndTests(unittest.TestCase):
    def test_full_steps_3_to_6_with_real_pinned_template_on_python_313(self) -> None:
        self.assertEqual(sys.version_info[:2], (3, 13))
        template = FIXTURES / "GLD_Harmonization_Template.pinned.do"
        normalized = template.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        self.assertEqual(hashlib.sha256(normalized.encode("utf-8")).hexdigest(), PINNED_TEMPLATE_SHA256)

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, command = reviewed_survey(base)
            args = arguments(root, command, base)

            summary, first_exit = run_pipeline.run(args)
            self.assertIsNone(summary)
            self.assertEqual(first_exit, 3)
            task_path = next(
                path for path in (root / "Work" / "Pipeline" / "Agent Tasks").glob("step3_*.json")
                if not path.name.endswith("_response.json")
            )
            task = load_json(task_path)
            self.assertIn(template.resolve(), {Path(item["path"]) for item in task["inputs"]})
            write_json(Path(task["response_path"]), {
                "schema_version": "gld-step3-agent-response-1.0",
                "task_id": task["task_id"],
                "mapping": {
                    "schema_version": "gld-harmonization-mapping-draft-1",
                    "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
                    "variables": complete_mapping(),
                    "user_review_items": [],
                },
                "block_payload": {
                    "schema_version": "gld-harmonization-blocks-draft-1",
                    "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
                    "setup": {
                        "server": "", "country": "TST", "year": "2025",
                        "survey": "DEMO", "vermast": "V01", "veralt": "V01",
                    },
                    "education_target": "educat7",
                    "blocks": [],
                },
            })

            summary, second_exit = run_pipeline.run(args)
            self.assertEqual(second_exit, 0)
            assert summary is not None
            self.assertFalse(summary["execution_failed"])
            self.assertEqual(summary["stages"]["step3"]["status"], "completed")
            self.assertEqual(summary["stages"]["step4"]["status"], "not_applicable")
            self.assertTrue(summary["stages"]["step5"]["advance_to_step_6"])
            self.assertFalse(summary["stages"]["step6"]["execution_failed"])
            validate_packet(Path(summary["outputs"]["summary_json"]))
            self.assertTrue(Path(summary["outputs"]["report_md"]).is_file())
            self.assertTrue(Path(summary["outputs"]["workbook"]).is_file())


if __name__ == "__main__":
    unittest.main()
