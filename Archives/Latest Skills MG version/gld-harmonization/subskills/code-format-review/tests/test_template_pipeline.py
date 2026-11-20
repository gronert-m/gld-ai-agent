from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from template_program import (  # noqa: E402
    ContractError,
    assemble_template,
    executable_fingerprint,
    format_presentation,
    immutable_targets,
    section_text,
    validate_tag_structure,
)


TEMPLATE = """<_Country_> placeholder </_Country_>
/*==============================================================================
0: GLD Harmonization Preamble
==============================================================================*/
/*%%
1: Setting up of program environment, dataset
%%*/
local server ""
local country ""
local year ""
local survey ""
local vermast ""
local veralt ""

/*%%
2: Survey & ID
%%*/
*<_hhid_> --- canonical trailing tag comment
    gen hhid = .
*</_hhid_>

*<_%KEEP SPECIAL_%>
keep helper
*</_%KEEP SPECIAL_%>

/*%%
6: Education
%%*/
*<_educat7_>
    gen educat7 = .
*</_educat7_>

*<_educat5_>
    gen educat5 = educat7
    recode educat5 (4 = 3) (5 = 4) (6 7 = 5)
*</_educat5_>

*<_educat4_>
    gen educat4 = educat7
    recode educat4 (2 3 4 = 2) (5 = 3) (6 7 = 4)
*</_educat4_>

*<_industrycat4_>
    gen industrycat4=.
*</_industrycat4_>

/*%%
9: Final steps
%%*/
*<_%KEEP_%>
    keep hhid educat7 educat5 educat4 industrycat4
*</_%KEEP_%>
"""


def payload() -> dict:
    return {
        "schema_version": "gld-harmonization-blocks-draft-1",
        "survey": {"countrycode": "TST", "year": 2020, "survey": "TEST"},
        "setup": {
            "server": "", "country": "TST", "year": "2020",
            "survey": "TEST", "vermast": "V01", "veralt": "V01",
        },
        "header_fields": {"Country": "Testland"},
        "database_assembly": "use raw, clear",
        "education_target": "educat7",
        "blocks": [
            {
                "target": "hhid",
                "code": ["gen hhid=raw_id // source id"],
                "note": "Constructed from the documented household identifier.",
            },
            {"target": "educat7", "code": "gen educat7=raw_ed"},
        ],
    }


class TemplatePrimitiveTests(unittest.TestCase):
    def test_assembly_preserves_structure_and_section9(self):
        result = assemble_template(TEMPLATE, payload())
        self.assertIn("<_Country_> Testland </_Country_>", result)
        self.assertIn('local country "TST"', result)
        self.assertIn("use raw, clear", result)
        self.assertIn("gen hhid=raw_id", result)
        self.assertIn(
            "* Note: Constructed from the documented household identifier.",
            result,
        )
        self.assertIn("*<_hhid_> --- canonical trailing tag comment", result)
        self.assertEqual(section_text(result, 9), section_text(TEMPLATE, 9))
        self.assertTrue(validate_tag_structure(result)["passed"])

    def test_setup_versions_require_v_prefix(self):
        value = payload()
        value["setup"]["vermast"] = "01"
        with self.assertRaisesRegex(ContractError, "V prefix"):
            assemble_template(TEMPLATE, value)

    def test_version_variables_are_template_derived(self):
        self.assertTrue({"vermast", "veralt"} <= immutable_targets("educat7"))

    def test_declared_source_collision_is_renamed_before_generated_code(self):
        value = payload()
        value["blocks"][0]["source_name_collision"] = {
            "action": "rename", "new_source_name": "hhid_source"
        }
        result = assemble_template(TEMPLATE, value)
        self.assertIn("rename hhid hhid_source\n", result)
        self.assertLess(result.index("rename hhid hhid_source"), result.index("gen hhid=raw_id"))

    def test_template_derived_target_is_rejected(self):
        value = payload()
        value["blocks"].append({"target": "industrycat4", "code": "gen industrycat4=1"})
        with self.assertRaises(ContractError):
            assemble_template(TEMPLATE, value)

    def test_educat5_target_redirects_educat4_to_immediate_parent(self):
        value = payload()
        value["education_target"] = "educat5"
        value["blocks"][1] = {"target": "educat5", "code": "gen educat5=raw_ed5"}
        result = assemble_template(TEMPLATE, value)
        self.assertIn("gen educat4 = educat5", result)
        self.assertIn("recode educat4 (2 3 = 2) (4 = 3) (5 = 4)", result)
        self.assertIn("gen educat7 = .", result)

    def test_duplicate_and_unclosed_tags_are_rejected(self):
        duplicate = TEMPLATE.replace("*<_hhid_>", "*<_hhid_>\n*</_hhid_>\n*<_hhid_>", 1)
        self.assertFalse(validate_tag_structure(duplicate)["passed"])
        with self.assertRaises(ContractError):
            assemble_template(duplicate, payload())
        unclosed = TEMPLATE.replace("*</_hhid_>", "", 1)
        self.assertFalse(validate_tag_structure(unclosed)["passed"])
        with self.assertRaises(ContractError):
            assemble_template(unclosed, payload())
        mismatched = TEMPLATE.replace("*</_hhid_>", "*</_educat7_>", 1)
        self.assertFalse(validate_tag_structure(mismatched)["passed"])
        with self.assertRaises(ContractError):
            assemble_template(mismatched, payload())

        hhid_block = (
            "*<_hhid_> --- canonical trailing tag comment\n"
            "    gen hhid = .\n"
            "*</_hhid_>\n\n"
        )
        missing_target = TEMPLATE.replace(hhid_block, "", 1)
        with self.assertRaises(ContractError):
            assemble_template(missing_target, payload())

    def test_comment_and_spacing_normalization_preserve_logic(self):
        before = '/* explanatory note */\ngen x=q1 // comment\nlocal u "https://example.org/a//b"\n'
        after = 'gen x = q1\nlocal u "https://example.org/a//b"\n'
        self.assertEqual(executable_fingerprint(before), executable_fingerprint(after))
        self.assertNotEqual(executable_fingerprint(before), executable_fingerprint("gen x=q2\n"))

    def test_compound_quotes_preserve_comment_markers_as_string_content(self):
        before = '''local note `"https://example.org/a//b /* text */"'
        gen x=q1 // trailing
        '''
        after = '''local note `"https://example.org/a//b /* text */"'
        gen x = q1
        '''
        self.assertEqual(executable_fingerprint(before), executable_fingerprint(after))
        with self.assertRaisesRegex(ContractError, "Unclosed"):
            executable_fingerprint('local note `"unfinished')

    def test_formatter_changes_only_authorized_interiors(self):
        candidate = assemble_template(TEMPLATE, payload())
        formatted, changes = format_presentation(
            candidate,
            TEMPLATE,
            {"hhid", "educat7"},
        )
        self.assertIn("gen hhid = raw_id // source id", formatted)
        self.assertIn(
            "* Note: Constructed from the documented household identifier.",
            formatted,
        )
        self.assertIn("*<_%KEEP SPECIAL_%>\nkeep helper\n*</_%KEEP SPECIAL_%>", formatted)
        self.assertIn("    gen industrycat4=.", formatted)
        self.assertIn("*<_hhid_> --- canonical trailing tag comment", formatted)
        self.assertEqual(section_text(formatted, 9), section_text(TEMPLATE, 9))
        self.assertEqual(executable_fingerprint(candidate), executable_fingerprint(formatted))
        self.assertEqual(changes["editable_targets"], ["educat7", "hhid"])


class PipelineCliTests(unittest.TestCase):
    def test_pass_and_tamper_failure_is_non_destructive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template = root / "template.do"
            block_payload = root / "payload.json"
            candidate = root / "work" / "candidate.do"
            manifest = root / "work" / "manifest.json"
            production = root / "Programs" / "survey.do"
            template.write_text(TEMPLATE, encoding="utf-8")
            block_payload.write_text(json.dumps(payload()), encoding="utf-8")
            assemble = subprocess.run([
                sys.executable, str(SCRIPTS / "assemble_harmonization_program.py"),
                "--payload", str(block_payload), "--out", str(candidate),
                "--manifest", str(manifest), "--template-file", str(template),
            ], capture_output=True, text=True)
            self.assertEqual(assemble.returncode, 0, assemble.stderr)
            review_command = [
                sys.executable, str(SCRIPTS / "review_harmonization_program.py"),
                "--candidate", str(candidate), "--payload", str(block_payload),
                "--assembly-manifest", str(manifest),
                "--production-program", str(production), "--out-dir", str(root / "work"),
                "--survey-prefix", "TST_2020_TEST", "--template-file", str(template),
            ]
            review = subprocess.run(review_command, capture_output=True, text=True)
            self.assertEqual(review.returncode, 0, review.stderr)
            self.assertEqual(list(production.parent.glob("*.do")), [production])
            approved = production.read_text(encoding="utf-8")
            sidecar_path = root / "work" / "TST_2020_TEST_Format_Review.json"
            validator = SCRIPTS / "validate_format_review.py"
            validated = subprocess.run(
                [sys.executable, str(validator), str(sidecar_path), "--require-passed"],
                capture_output=True, text=True,
            )
            self.assertEqual(validated.returncode, 0, validated.stderr)
            production.write_text(approved + "\ngen tampered=1\n", encoding="utf-8")
            rejected = subprocess.run(
                [sys.executable, str(validator), str(sidecar_path), "--require-passed"],
                capture_output=True, text=True,
            )
            self.assertEqual(rejected.returncode, 2)
            production.write_text(approved, encoding="utf-8")
            candidate.write_text(candidate.read_text(encoding="utf-8") + "\ngen rogue=1\n", encoding="utf-8")
            failed = subprocess.run(review_command, capture_output=True, text=True)
            self.assertEqual(failed.returncode, 2)
            self.assertEqual(production.read_text(encoding="utf-8"), approved)
            sidecar = json.loads(sidecar_path.read_text())
            self.assertEqual(sidecar["status"], "failed")


if __name__ == "__main__":
    unittest.main()






