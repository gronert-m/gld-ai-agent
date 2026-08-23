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
    DENIED_COMMANDS_FILE,
    ContractError,
    assemble_template,
    denied_command_findings,
    executable_fingerprint,
    format_presentation,
    immutable_targets,
    load_denied_commands,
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


def block_payload(code: str, note: str = "") -> dict:
    """The standard payload with one hostile hhid block."""
    value = payload()
    value["blocks"][0] = {"target": "hhid", "code": code, "note": note}
    return value


class DeniedStataCommandTests(unittest.TestCase):
    """The denylist: what it blocks, what it must not block, what it cannot see.

    Read `template_program`'s module docstring first. This is defence in depth over a
    macro-expanding language, not a security boundary, and the tests at the end of this
    class are the honest half: they pin cases this scan does NOT catch, so nobody has to
    take the limitation on trust.
    """

    def assemble(self, value: dict) -> str:
        return assemble_template(TEMPLATE, value)

    # ---- it blocks ------------------------------------------------------

    def test_denied_commands_in_a_block_are_rejected_at_assembly(self):
        for code, expected in [
            ("shell rm -rf /", "shell"),
            ("erase \"raw.dta\"", "erase"),
            ("winexec notepad.exe", "winexec"),
            ("!rm -rf /", "!"),
            ("python: import os", "python"),
            ("mata: unlink(\"raw.dta\")", "mata"),
            ("cd \"/etc\"", "cd"),
            ("do \"other.do\"", "do"),
            ("#delimit ;", "#delimit"),
            ("outfile using \"/tmp/dump.txt\"", "outfile"),
            ("save \"/tmp/x.dta\"", "save"),
            ("save \"../x.dta\"", "save"),
        ]:
            with self.subTest(code=code):
                with self.assertRaises(ContractError) as caught:
                    self.assemble(block_payload(code))
                message = str(caught.exception)
                self.assertIn("Denied Stata command in block hhid", message)
                self.assertIn(expected, message)

    def test_a_stata_command_prefix_does_not_hide_the_command(self):
        # `capture erase "x.dta"` is ordinary Stata and a real accident path. Without
        # prefix skipping the head token is `capture` and this walks straight through.
        for code in (
            'capture erase "raw.dta"',
            'quietly shell rm -rf /',
            'cap noisily erase "raw.dta"',
            'bysort hhid: shell rm -rf /',
        ):
            with self.subTest(code=code):
                with self.assertRaisesRegex(ContractError, "Denied Stata command"):
                    self.assemble(block_payload(code))

    def test_the_note_is_scanned_with_the_code(self):
        with self.assertRaisesRegex(ContractError, "Denied Stata command in block hhid"):
            self.assemble(block_payload("gen hhid = raw_id", note="shell rm -rf /"))

    def test_database_assembly_is_scanned_too(self):
        value = payload()
        value["database_assembly"] = 'use raw, clear\nerase "raw.dta"'
        with self.assertRaisesRegex(ContractError, "Denied Stata command in database_assembly"):
            self.assemble(value)

    def test_unscannable_text_is_refused_rather_than_skipped(self):
        # An unbalanced quote cannot be lexed, so it cannot be scanned. Fail closed and
        # say why, instead of scanning raw text and inventing findings inside comments.
        with self.assertRaisesRegex(ContractError, "cannot be scanned for denied Stata commands"):
            self.assemble(block_payload('gen hhid = "unbalanced'))

    # ---- it must NOT block ----------------------------------------------

    def test_the_real_eighteen_block_fixture_triggers_nothing(self):
        """The mandatory false-block guard, against the repo's own real program."""
        support_path = Path(__file__).resolve().parents[4] / "gld-harmonization-pipeline" / "tests"
        self.assertTrue(
            (support_path / "support.py").exists(),
            f"The false-block guard's fixture moved: {support_path / 'support.py'} is gone. "
            "Re-point this test at REAL_BLOCKS; do not delete the guard.",
        )
        sys.path.insert(0, str(support_path))
        try:
            from support import REAL_BLOCKS  # noqa: E402
        finally:
            sys.path.remove(str(support_path))
        denied = load_denied_commands()
        self.assertEqual(len(REAL_BLOCKS), 18)
        for target, code in REAL_BLOCKS.items():
            with self.subTest(target=target):
                self.assertEqual(denied_command_findings(code, denied), [])

    def test_denied_words_that_are_not_commands_are_accepted(self):
        for code in [
            'gen hhid = raw_id\nlabel var hhid "shell of the household"',   # a label
            '/* erase the old file first */\ngen hhid = raw_id',            # block comment
            '* run this by hand later\ngen hhid = raw_id',                  # line comment
            'gen hhid = raw_id // copy from the roster',                    # trailing comment
            'generate copy_flag = 1\ngen hhid = raw_id',                    # denied word in a name
            'gen hhid = raw_id\nreplace hhid = . if cd == 1',               # denied word, not head
            'bysort hhid: gen n = _n\ngen hhid = raw_id',                   # a real prefix command
            'gen hhid = raw_id\nsave "hhid_step.dta"',                      # relative save
            'gen hhid = raw_id\nsave "`prefix\'_out.dta"',                  # macro-built save
            'gen hhid = raw_id\nexport delimited using "codes.csv"',        # relative export
            'gen hhid = raw_id ///\n    + 0',                               # a continuation
        ]:
            with self.subTest(code=code):
                self.assertIn("gen hhid = raw_id", self.assemble(block_payload(code)))

    def test_matching_is_case_sensitive_because_stata_is(self):
        # `Copy` is not the `copy` command, and notes are prose written by a model.
        self.assertIn(
            "* Note: Copy of the roster identifier.",
            self.assemble(block_payload("gen hhid = raw_id", note="Copy of the roster identifier.")),
        )

    # ---- what it does NOT catch, pinned rather than assumed ---------------

    def test_a_macro_built_command_is_NOT_caught(self):
        """Declared limitation. A token scan cannot see a command built at runtime."""
        code = 'local x "sh" + "ell"\n`x\' rm -rf /'
        self.assertIn("`x'", self.assemble(block_payload(code)))

    def test_a_macro_built_path_is_NOT_caught(self):
        """Declared limitation. `outdir' may be absolute at runtime; nothing here knows."""
        code = 'local outdir "/tmp"\nsave "`outdir\'/x.dta"'
        self.assertIn('save "`outdir\'/x.dta"', self.assemble(block_payload(code)))

    def test_a_continuation_line_is_over_rejected_and_that_is_deliberate(self):
        """Declared over-rejection: `///` is consumed with the comments, so the next
        physical line is scanned as its own command line. Reformat the block."""
        code = 'gen hhid = ///\n    copy\n'
        with self.assertRaisesRegex(ContractError, "Denied Stata command"):
            self.assemble(block_payload(code))

    # ---- the list is data, and the kill switch is emptying it ------------

    def test_emptying_the_data_file_disables_the_check_with_no_code_change(self):
        original = DENIED_COMMANDS_FILE.read_text(encoding="utf-8")
        try:
            DENIED_COMMANDS_FILE.write_text("[]\n", encoding="utf-8")
            self.assertEqual(load_denied_commands(), [])
            result = self.assemble(block_payload("shell rm -rf /"))
            self.assertIn("shell rm -rf /", result)
            # The rest of the payload contract is untouched by the kill switch.
            with self.assertRaisesRegex(ContractError, "tags or section dividers"):
                self.assemble(block_payload("*<_hhid_>"))
            with self.assertRaisesRegex(ContractError, "V prefix"):
                broken = block_payload("gen hhid = raw_id")
                broken["setup"]["vermast"] = "01"
                self.assemble(broken)
        finally:
            DENIED_COMMANDS_FILE.write_text(original, encoding="utf-8")
        self.assertEqual(DENIED_COMMANDS_FILE.read_text(encoding="utf-8"), original)
        self.assertTrue(load_denied_commands())

    def test_a_missing_or_malformed_list_fails_closed(self):
        # An empty array is the kill switch. A missing file is not: a guard must never
        # disappear because someone forgot to ship a data file.
        with tempfile.TemporaryDirectory() as directory:
            absent = Path(directory) / "denied_commands.json"
            with self.assertRaisesRegex(ContractError, "unreadable"):
                load_denied_commands(absent)
            absent.write_text('[{"command": "shell"}]', encoding="utf-8")
            with self.assertRaisesRegex(ContractError, "command and match"):
                load_denied_commands(absent)
            absent.write_text('{"denied": []}', encoding="utf-8")
            with self.assertRaisesRegex(ContractError, "must be a JSON array"):
                load_denied_commands(absent)


class PipelineCliTests(unittest.TestCase):
    def test_a_denied_command_is_rejected_at_both_seams_and_writes_nothing(self):
        """One implementation, enforced twice, with no edit to the reviewer.

        `validate_payload` is reachable only through `assemble_template`, and both the
        assembler and the reviewer call `assemble_template`. To reach the reviewer's call
        at all, the candidate has to exist -- so the denied candidate is built with the
        kill switch on, the switch is put back, and the reviewer is asked to approve it.
        """
        denied_payload = payload()
        denied_payload["blocks"][0] = {"target": "hhid", "code": "shell rm -rf /"}
        original = DENIED_COMMANDS_FILE.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template = root / "template.do"
            payload_file = root / "payload.json"
            candidate = root / "work" / "candidate.do"
            manifest = root / "work" / "manifest.json"
            production = root / "Programs" / "survey.do"
            template.write_text(TEMPLATE, encoding="utf-8")
            payload_file.write_text(json.dumps(denied_payload), encoding="utf-8")
            assemble_command = [
                sys.executable, str(SCRIPTS / "assemble_harmonization_program.py"),
                "--payload", str(payload_file), "--out", str(candidate),
                "--manifest", str(manifest), "--template-file", str(template),
            ]

            # Seam 1: the assembler.
            blocked = subprocess.run(assemble_command, capture_output=True, text=True)
            self.assertEqual(blocked.returncode, 2)
            self.assertIn("Denied Stata command in block hhid", blocked.stderr)
            self.assertIn("shell", blocked.stderr)
            self.assertFalse(candidate.exists(), "a rejected payload must never reach a file")
            self.assertFalse(manifest.exists())

            try:
                DENIED_COMMANDS_FILE.write_text("[]\n", encoding="utf-8")
                allowed = subprocess.run(assemble_command, capture_output=True, text=True)
                self.assertEqual(allowed.returncode, 0, allowed.stderr)
                self.assertIn("shell rm -rf /", candidate.read_text(encoding="utf-8"))
            finally:
                DENIED_COMMANDS_FILE.write_text(original, encoding="utf-8")

            # Seam 2: the reviewer, unedited, with the same candidate and manifest.
            production.parent.mkdir(parents=True, exist_ok=True)
            production.write_text("* the approved program\n", encoding="utf-8")
            review = subprocess.run([
                sys.executable, str(SCRIPTS / "review_harmonization_program.py"),
                "--candidate", str(candidate), "--payload", str(payload_file),
                "--assembly-manifest", str(manifest),
                "--production-program", str(production), "--out-dir", str(root / "work"),
                "--survey-prefix", "TST_2020_TEST", "--template-file", str(template),
            ], capture_output=True, text=True)
            self.assertEqual(review.returncode, 2)
            self.assertEqual(
                production.read_text(encoding="utf-8"), "* the approved program\n",
                "the production program must be untouched by a failed review",
            )
            sidecar = json.loads((root / "work" / "TST_2020_TEST_Format_Review.json").read_text())
            self.assertEqual(sidecar["status"], "failed")
            self.assertFalse(sidecar["promotion"]["promoted"])
            self.assertTrue(
                any("Denied Stata command" in violation for violation in sidecar["violations"]),
                sidecar["violations"],
            )
        self.assertEqual(DENIED_COMMANDS_FILE.read_text(encoding="utf-8"), original)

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






