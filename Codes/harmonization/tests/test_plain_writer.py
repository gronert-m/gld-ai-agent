"""The plain form of a block: no tempvar, and the readable blocks keep their bytes.

Added (2026-10-28, readable code). Owner, 2026-10-26: "let's also figure out
a way to handle the to have like a readable code, because that's really
annoying to have all the temp var in there", and "why we cannot
automatically create readable version of the code". The plain writer
(template_adapter._plain_lines and _Plain) writes gen and replace ... if
lines on the GLD name. These tests check it in both directions:

- each plain case of plain_writer_fixtures.PLAIN has no tempvar and no
  backtick outside a string, and the check finds both in a compiled block
  and in a planted text;
- each readable block of today (plain_writer_fixtures.READABLE) keeps each
  byte of the golden plain-writer-readable.json, written at bd45face before
  template_adapter.py changed, and the check finds one changed byte;
- with _plain_lines patched to None, each plain case gives the compiled
  block of today (the golden plain-writer-compiled.json, written at
  bd45face), so the compiled form stays under test;
- the plain blocks keep the bytes of the golden plain-writer-plain.json;
- a block that does not fit keeps the compiled form with one flag line of
  at most 80 columns, after the notes and before the code, and the order of
  the notes, the flag and the code holds;
- the rules of the plain form: a universe test on "" reads as a blank, a
  declared missing code gets a comment line and no test, a helper name
  that the assembly holds gets a number, an unsafe universe text stays out
  of the comment, and a formula past the Stata limits keeps the compiled
  form.

The Stata runs of the same kinds are in test_plain_stata_parity.py. Every
column, code, label and value is invented. No model call and no network
call happen.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plain_writer_fixtures as fx  # noqa: E402
import template_adapter as adapter  # noqa: E402
from test_template_adapter import output_schema, render, trusted  # noqa: E402

GOLDEN = HERE / "golden"
COMPILED_GOLDEN = GOLDEN / "plain-writer-compiled.json"
PLAIN_GOLDEN = GOLDEN / "plain-writer-plain.json"
STRING = re.compile(r'"[^"]*"')


def compiled_marks(text: str) -> list[str]:
    """The marks of the compiled form in the code lines of ``text``: the
    word tempvar, and a backtick outside a string literal. A comment line
    and the text of a string literal hold no mark."""
    marks = []
    for line in text.splitlines():
        code = line.strip()
        if code.startswith("*"):
            continue
        bare = STRING.sub('""', code)
        if re.search(r"\btempvar\b", bare):
            marks.append("tempvar: " + code)
        if "`" in bare:
            marks.append("backtick: " + code)
    return marks


def changed_blocks(golden: dict, rendered: dict) -> list[str]:
    """The names whose rendered text differs from the golden in one byte or
    more, or that one of the two lacks."""
    return sorted(name for name in set(golden) | set(rendered)
                  if golden.get(name) != rendered.get(name))


def construction(proposal, types=None, **extra) -> str:
    """The construction lines only (render_construction), with no template
    text around them."""
    context = trusted([proposal], column_types=types or None)
    context["proposal_schema"] = output_schema(proposal["variable"])
    return adapter.render_construction(proposal, **context, **extra)


def render_case(build, types, extra) -> str:
    return render(build(), column_types=types or None, **extra)


def compiled_case(build, types, extra) -> str:
    with mock.patch.object(adapter, "_plain_lines", return_value=None):
        return render_case(build, types, extra)


def readable_blocks() -> dict:
    blocks = {}
    for name, build, types, context in fx.READABLE:
        with fx.readable_context(context):
            blocks[name] = render(build(), column_types=types)
    return blocks


class TheMarkTests(unittest.TestCase):
    def test_the_check_finds_a_tempvar_and_a_backtick_outside_a_string(self):
        self.assertEqual(["tempvar: tempvar gld_scope1"],
                         compiled_marks("tempvar gld_scope1"))
        self.assertEqual(["backtick: replace `x' = 1"],
                         compiled_marks("replace `x' = 1"))
        self.assertEqual([], compiled_marks('gen strL x = "a`b tempvar"'))
        self.assertEqual([], compiled_marks("* tempvar in a comment `x'"))
        self.assertEqual([], compiled_marks("gen double tempvars = 1"))

    def test_each_plain_case_has_no_mark_and_a_compiled_block_has_marks(self):
        for name, build, types, extra in fx.PLAIN:
            with self.subTest(case=name):
                text = construction(build(), types, **extra)
                self.assertEqual([], compiled_marks(text), text)
                self.assertNotIn(adapter._FLAG_HEAD.strip(), text)
                self.assertNotIn("cond(", text)
                with mock.patch.object(adapter, "_plain_lines", return_value=None):
                    compiled = construction(build(), types, **extra)
                self.assertTrue(compiled_marks(compiled), compiled)

    def test_each_plain_line_fits_80_columns(self):
        for name, build, types, extra in fx.PLAIN:
            with self.subTest(case=name):
                for line in construction(build(), types, **extra).splitlines():
                    self.assertLessEqual(len(line), adapter._READABLE_WIDTH, line)


class TheReadableBytesTests(unittest.TestCase):
    def test_each_readable_block_of_today_keeps_its_bytes(self):
        golden = json.loads((GOLDEN / "plain-writer-readable.json").read_text(
            encoding="utf-8"))
        self.assertEqual("bd45face", golden["commit"])
        rendered = readable_blocks()
        self.assertEqual(len(fx.READABLE), len(golden["blocks"]))
        self.assertEqual([], changed_blocks(golden["blocks"], rendered))
        for name, text in rendered.items():
            self.assertEqual([], compiled_marks(text), name)

    def test_the_check_finds_one_changed_byte(self):
        golden = json.loads((GOLDEN / "plain-writer-readable.json").read_text(
            encoding="utf-8"))["blocks"]
        rendered = readable_blocks()
        name = "lstatus routes with a universe"
        rendered[name] = rendered[name].replace("q1 == 1", "q1 == 2", 1)
        self.assertEqual([name], changed_blocks(golden, rendered))
        # A changed readable writer is found too.
        with mock.patch.object(adapter, "_ROUTE_WORDS",
                               {**adapter._ROUTE_WORDS, 1: "at work"}):
            changed = readable_blocks()
        self.assertIn("lstatus routes with a universe", changed_blocks(golden, changed))


class TheGoldenBlockTests(unittest.TestCase):
    def test_the_compiled_form_keeps_the_bytes_of_today(self):
        golden = json.loads(COMPILED_GOLDEN.read_text(encoding="utf-8"))
        self.assertEqual("bd45face", golden["commit"])
        cases = [*fx.PLAIN, *(case[:4] for case in fx.FALLBACK)]
        rendered = {name: compiled_case(build, types, extra)
                    for name, build, types, extra in cases}
        self.assertEqual([], changed_blocks(golden["blocks"], rendered))

    def test_the_plain_blocks_keep_their_bytes(self):
        golden = json.loads(PLAIN_GOLDEN.read_text(encoding="utf-8"))["blocks"]
        rendered = {name: render_case(build, types, extra)
                    for name, build, types, extra in fx.PLAIN}
        self.assertEqual([], changed_blocks(golden, rendered))
        rendered[fx.PLAIN[0][0]] += " "
        self.assertEqual([fx.PLAIN[0][0]], changed_blocks(golden, rendered))


class TheFallbackTests(unittest.TestCase):
    def test_a_block_that_does_not_fit_keeps_the_compiled_form_with_a_flag(self):
        for name, build, types, extra, words in fx.FALLBACK:
            with self.subTest(case=name):
                text = construction(build(), types, **extra)
                flag = adapter._FLAG_HEAD + words
                code = [line for line in text.splitlines()
                        if not line.startswith("* Note:")]
                self.assertEqual(flag, code[0])
                self.assertLessEqual(len(code[0]), 80)
                self.assertEqual(1, text.count(adapter._FLAG_HEAD))
                self.assertTrue(compiled_marks(text))
                # The compiled lines after the flag are the lines of today.
                with mock.patch.object(adapter, "_plain_lines", return_value=None):
                    compiled = construction(build(), types, **extra)
                self.assertEqual(compiled.splitlines(),
                                 [line for line in text.splitlines() if line != flag])

    def test_every_flag_line_fits_80_columns(self):
        for words in [*adapter._FLAG_WORDS.values(), adapter._FLAG_OTHER]:
            self.assertLessEqual(len(adapter._FLAG_HEAD + words), 80, words)
            self.assertTrue(words.endswith("."))

    def test_the_notes_come_first_then_the_flag_then_the_code(self):
        proposal = fx.too_many_numbers()
        proposal["limitations"] = [{"affected_refs": [], "issue": "Invented caveat.",
                                    "needed_evidence": "None."}]
        lines = construction(proposal, fx.NUMBER).splitlines()
        self.assertEqual("* Note: Invented caveat.", lines[0])
        self.assertTrue(lines[1].startswith(adapter._FLAG_HEAD), lines[1])
        self.assertTrue(lines[2].startswith("tempvar"), lines[2])
        # A plain block keeps the notes first too, with no flag.
        proposal = fx.copy_of("whours", "hours")
        proposal["limitations"] = [{"affected_refs": [], "issue": "Invented caveat.",
                                    "needed_evidence": "None."}]
        lines = construction(proposal, fx.NUMBER).splitlines()
        self.assertEqual(["* Note: Invented caveat.", "* whours is a copy of hours"],
                         lines[:2])

    def test_a_kind_of_later_keeps_the_compiled_form_with_no_flag(self):
        # A household fill with a universe, the head rule and an operation
        # keep the compiled form of today, with no flag line.
        from test_household_fill import with_fill  # noqa: PLC0415
        import geo_fixtures as geo  # noqa: PLC0415
        filled = with_fill(geo.urban_recode())
        filled["sources"].append(fx.source("worked"))
        filled["scope"]["applies_if"] = fx.WORKED
        text = construction(filled, {**fx.FILL_TYPES, "worked": "numeric"})
        self.assertTrue(compiled_marks(text))
        self.assertNotIn(adapter._FLAG_HEAD.strip(), text)
        from test_template_adapter import calculation  # noqa: PLC0415
        text = construction(calculation(), {"raw_value": "numeric"})
        self.assertTrue(compiled_marks(text))
        self.assertNotIn(adapter._FLAG_HEAD.strip(), text)

    def test_an_unresolved_proposal_keeps_its_placeholder(self):
        from test_schema_catalog import unresolved  # noqa: PLC0415
        text = construction(unresolved("whours"))
        # The note of the limitation of the fixture comes first.
        self.assertEqual(["* Unresolved: no construction approved; retain a missing "
                          "placeholder.", "generate double whours = ."],
                         text.splitlines()[1:3])
        self.assertNotIn(adapter._FLAG_HEAD.strip(), text)


class ThePlainRuleTests(unittest.TestCase):
    def test_a_universe_test_on_a_blank_text_reads_as_a_blank(self):
        proposal = fx.copy_of("whours", "hours", scope=fx.FORM_BLANK, extra=("form",))
        text = construction(proposal, {"hours": "numeric", "form": "string"})
        self.assertIn("* Universe: missing(form)\n", text)
        self.assertIn("replace whours = . if !(missing(form))\n", text)
        # The compiled form tests form == "" only on a form with a value, so
        # it is never true.
        with mock.patch.object(adapter, "_plain_lines", return_value=None):
            compiled = construction(proposal, {"hours": "numeric", "form": "string"})
        self.assertIn('cond((!missing(form)), (form == ""), 0)', compiled)

    def test_a_declared_missing_code_gets_a_comment_and_no_test(self):
        proposal = fx.recode_of("male", "raw_value", [((1,), 1), ((2, 9), 0)],
                                codes=[9])
        text = construction(proposal, fx.NUMBER)
        self.assertIn("* raw_value == 9 is a declared missing code, so it maps to no "
                      "value\n", text)
        self.assertIn("replace male = 0 if raw_value == 2\n", text)
        self.assertNotIn("raw_value == 9 |", text)
        # A row whose only code is declared missing gets no replace line.
        proposal = fx.recode_of("male", "raw_value", [((1,), 1), ((9,), 0)], codes=[9])
        text = construction(proposal, fx.NUMBER)
        self.assertNotIn("replace male = 0", text)

    def test_a_copy_keeps_the_guard_of_each_declared_missing_code(self):
        proposal = fx.copy_of("whours", "hours", codes=[98, 99])
        text = construction(proposal, fx.NUMBER)
        self.assertIn("gen double whours = hours if !missing(hours) & hours != 98 "
                      "& hours != 99\n", text)
        self.assertNotIn("confirm numeric variable hours", text)
        # With no trusted column type, the copy keeps the confirm line.
        text = construction(fx.copy_of("whours", "hours"))
        self.assertIn("confirm numeric variable hours\n", text)

    def test_a_helper_name_that_the_assembly_holds_gets_a_number(self):
        proposal = fx.copy_over("age", "age_orig")
        context = trusted([proposal], available_columns={"age", "_new_age"},
                          column_types={"age": "numeric"})
        context["proposal_schema"] = output_schema("age")
        text = adapter.render_construction(proposal, **context)
        self.assertIn("gen double _new_age2 = age if !missing(age)\n", text)
        self.assertTrue(text.endswith("drop age\nrename _new_age2 age\n"), text)

    def test_an_unsafe_universe_text_stays_out_of_the_comment(self):
        scope = {"input": {"source_id": "form"}, "operator": "eq", "value": "a/*b"}
        proposal = fx.copy_of("whours", "hours", scope=scope, extra=("form",))
        text = construction(proposal, {"hours": "numeric", "form": "string"})
        self.assertIn("* Universe: the test on the line that clears the other rows\n",
                      text)
        self.assertNotIn("* Universe: form", text)
        self.assertIn('replace whours = . if !(form == "a/*b")\n', text)
        # A long universe text folds over comment lines and is never cut.
        scope = {"any": [{"input": {"source_id": "form"}, "operator": "eq",
                          "value": f"answer{number}"} for number in range(1, 7)]}
        proposal = fx.copy_of("whours", "hours", scope=scope, extra=("form",))
        text = construction(proposal, {"hours": "numeric", "form": "string"})
        comment = [line for line in text.splitlines() if line.startswith("*")
                   and "copy" not in line and "clear" not in line]
        self.assertEqual(2, len(comment), comment)
        self.assertTrue(comment[1].startswith("*   "), comment)
        self.assertNotIn("...", text)
        self.assertIn('"answer6"', " ".join(comment))

    def test_a_test_past_the_stata_limits_keeps_the_compiled_form(self):
        # x 2, == 1 and the missing value . 2, which counts as one number.
        self.assertEqual((5, 1), adapter._stata_cost("x == ."))
        cost, numbers = adapter._stata_cost("!missing(a) & a != 99 & round(b, 5) > -2")
        # ! 1, missing( 3, a 2, & 1, a 2, != 1, 99 2, & 1, round( 2, b 2,
        # 5 2, > 1, - 1, 2 2.
        self.assertEqual(23, cost)
        self.assertEqual(3, numbers)
        wide = " | ".join(f"form == {number}" for number in range(1, 301))
        with self.assertRaises(adapter._NotReadable):
            adapter._plain_limits(wide)
        adapter._plain_limits(" | ".join(f"form == {number}" for number in range(1, 200)))
        with self.assertRaisesRegex(adapter._NotReadable, "formula size"):
            adapter._plain_limits(" + ".join(["a"] * 801), formula=True)
        adapter._plain_limits(" + ".join(["a"] * 800), formula=True)

    def test_the_routes_that_today_refuses_get_the_route_flag(self):
        from test_schema_catalog import lstatus_routing  # noqa: PLC0415
        proposal = lstatus_routing()
        proposal["construction"]["routes"][0]["assign"]["value"] = 2
        proposal["status"] = "proposed"
        proposal["limitations"] = []
        types = {"q1": "numeric", "q2": "numeric"}
        with mock.patch.object(adapter, "_readable_lines", return_value=None):
            text = construction(copy.deepcopy(proposal), types)
        self.assertEqual(adapter._FLAG_HEAD + adapter._FLAG_WORDS["routes"],
                         text.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
