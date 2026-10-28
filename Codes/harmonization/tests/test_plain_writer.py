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

CHANGED (2026-10-28, readable code): the tests of the second step
(TheSecondStepTests) check the 13 operations, the household fill outside
the GEO blocks and the head rule of relationharm (plain_writer_fixtures
.PLAIN_2): no mark and no flag, lines of at most 80 columns, the compiled
form of today in the golden plain-writer-today-2.json (written at 24da5783),
the plain golden plain-writer-plain-2.json, a writer fault that gives the
flag, the Stata limits, the helper names, the count of the periods with
egen, the cond() of a formula and of the sex rank, and the order of the
fill and the head rule after the universe clear.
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
        # CHANGED (2026-10-28, readable export): a flag has no final period,
        # as a comment of a GLD harmonizer. The test asserted that each
        # reason ends with ".". Owner, 2026-10-28: "Avoid ai sounding
        # comments or prose."
        for words in [*adapter._FLAG_WORDS.values(), adapter._FLAG_OTHER]:
            self.assertLessEqual(len(adapter._FLAG_HEAD + words), 80, words)
            self.assertFalse(words.endswith("."), words)

    def test_the_notes_come_first_then_the_flag_then_the_code(self):
        proposal = fx.too_many_numbers()
        proposal["limitations"] = [{"affected_refs": [], "issue": "Invented caveat.",
                                    "needed_evidence": "None."}]
        lines = construction(proposal, fx.NUMBER).splitlines()
        self.assertEqual("* Note: Invented caveat.", lines[0])
        self.assertTrue(lines[1].startswith(adapter._FLAG_HEAD), lines[1])
        self.assertTrue(lines[2].startswith("tempvar"), lines[2])
        # A plain block keeps the notes first too, with no flag.
        # CHANGED (2026-10-28, readable export): a copy has no comment, so the
        # code follows the note. The test asserted the comment "* whours is a
        # copy of hours" as the second line.
        proposal = fx.copy_of("whours", "hours")
        proposal["limitations"] = [{"affected_refs": [], "issue": "Invented caveat.",
                                    "needed_evidence": "None."}]
        lines = construction(proposal, fx.NUMBER).splitlines()
        self.assertEqual(["* Note: Invented caveat.", "confirm new variable whours"],
                         lines[:2])

    def test_a_kind_of_the_second_step_gets_the_plain_form(self):
        # CHANGED (2026-10-28, readable code): a household fill with a
        # universe, the head rule and an operation get the plain form now,
        # with no flag line. Before, this test asserted that they keep the
        # compiled form with no flag. The compiled form of each one stays
        # under test with _plain_lines patched to None.
        from test_household_fill import with_fill  # noqa: PLC0415
        import geo_fixtures as geo  # noqa: PLC0415
        filled = with_fill(geo.urban_recode())
        filled["sources"].append(fx.source("worked"))
        filled["scope"]["applies_if"] = fx.WORKED
        from test_template_adapter import calculation  # noqa: PLC0415
        for proposal, types in ((filled, {**fx.FILL_TYPES, "worked": "numeric"}),
                                (calculation(), {"raw_value": "numeric"}),
                                (fx.relationharm_recode(), fx.HEAD_TYPES)):
            with self.subTest(variable=proposal["variable"]):
                text = construction(copy.deepcopy(proposal), types)
                self.assertEqual([], compiled_marks(text), text)
                self.assertNotIn(adapter._FLAG_HEAD.strip(), text)
                with mock.patch.object(adapter, "_plain_lines", return_value=None):
                    compiled = construction(copy.deepcopy(proposal), types)
                self.assertTrue(compiled_marks(compiled))
                self.assertNotIn(adapter._FLAG_HEAD.strip(), compiled)

    def test_an_unresolved_proposal_keeps_its_placeholder(self):
        from test_schema_catalog import unresolved  # noqa: PLC0415
        text = construction(unresolved("whours"))
        # The note of the limitation of the fixture comes first.
        # CHANGED (2026-10-28, readable export): the comment reads "*
        # Unresolved: no approved code yet". It read "* Unresolved: no
        # construction approved; retain a missing placeholder."
        self.assertEqual(["* Unresolved: no approved code yet",
                          "generate double whours = ."],
                         text.splitlines()[1:3])
        self.assertNotIn(adapter._FLAG_HEAD.strip(), text)


class ThePlainRuleTests(unittest.TestCase):
    def test_a_universe_test_on_a_blank_text_reads_as_a_blank(self):
        proposal = fx.copy_of("whours", "hours", scope=fx.FORM_BLANK, extra=("form",))
        text = construction(proposal, {"hours": "numeric", "form": "string"})
        # CHANGED (2026-10-28, readable export): the block has no line "*
        # Universe: ...", because the replace line shows the test. The test
        # asserted the line "* Universe: missing(form)".
        self.assertNotIn("* Universe", text)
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
        # CHANGED (2026-10-28, readable export): the comment reads "* 9 is a
        # missing code". It read "* raw_value == 9 is a declared missing
        # code, so it maps to no value".
        self.assertIn("* 9 is a missing code\n", text)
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
        # CHANGED (2026-10-28, readable export): no universe text goes into a
        # comment now, because the block has no line "* Universe: ...". The
        # test asserted the line "* Universe: the test on the line that
        # clears the other rows" for this test, and two comment lines for a
        # long universe. The unsafe text stays in the code line only.
        self.assertEqual([], [line for line in text.splitlines() if line.startswith("*")])
        self.assertIn('replace whours = . if !(form == "a/*b")\n', text)
        # A long universe text stays in the code line, and is never cut.
        scope = {"any": [{"input": {"source_id": "form"}, "operator": "eq",
                          "value": f"answer{number}"} for number in range(1, 7)]}
        proposal = fx.copy_of("whours", "hours", scope=scope, extra=("form",))
        text = construction(proposal, {"hours": "numeric", "form": "string"})
        self.assertEqual([], [line for line in text.splitlines() if line.startswith("*")])
        self.assertNotIn("...", text)
        self.assertIn('"answer6"', text)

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


TODAY_2_GOLDEN = GOLDEN / "plain-writer-today-2.json"
PLAIN_2_GOLDEN = GOLDEN / "plain-writer-plain-2.json"


class TheSecondStepTests(unittest.TestCase):
    """Added (2026-10-28, readable code): the second step gives the plain
    form to the 13 operations, to a household fill outside the GEO blocks and
    to the head rule of relationharm (plain_writer_fixtures.PLAIN_2)."""

    def test_each_case_has_no_mark_and_no_flag(self):
        for name, build, types, extra in fx.PLAIN_2:
            with self.subTest(case=name):
                text = render_case(build, types, extra)
                self.assertEqual([], compiled_marks(text), text)
                self.assertNotIn(adapter._FLAG_HEAD.strip(), text)
                self.assertTrue(compiled_marks(compiled_case(build, types, extra)))

    def test_each_construction_line_fits_80_columns(self):
        for name, build, types, extra in fx.PLAIN_2:
            with self.subTest(case=name):
                proposal = build()
                context = trusted([proposal], column_types=types or None,
                                  available_columns=extra.get("available_columns"))
                context["proposal_schema"] = output_schema(proposal["variable"])
                for line in adapter.render_construction(proposal, **context).splitlines():
                    self.assertLessEqual(len(line), adapter._READABLE_WIDTH, line)

    def test_the_compiled_form_keeps_the_bytes_of_today(self):
        # The golden holds the block of today of each case, written at
        # 24da5783 before template_adapter.py changed. The compiled form
        # (_plain_lines patched to None) must keep each byte.
        golden = json.loads(TODAY_2_GOLDEN.read_text(encoding="utf-8"))
        self.assertEqual("24da5783", golden["commit"])
        self.assertEqual(len(fx.PLAIN_2), len(golden["blocks"]))
        rendered = {name: compiled_case(build, types, extra)
                    for name, build, types, extra in fx.PLAIN_2}
        self.assertEqual([], changed_blocks(golden["blocks"], rendered))
        # Each block of today was a compiled block with no flag.
        for name, text in golden["blocks"].items():
            self.assertTrue(compiled_marks(text), name)
            self.assertNotIn(adapter._FLAG_HEAD.strip(), text)

    def test_the_plain_blocks_keep_their_bytes(self):
        golden = json.loads(PLAIN_2_GOLDEN.read_text(encoding="utf-8"))["blocks"]
        rendered = {name: render_case(build, types, extra)
                    for name, build, types, extra in fx.PLAIN_2}
        self.assertEqual([], changed_blocks(golden, rendered))
        name = fx.PLAIN_2[0][0]
        rendered[name] = rendered[name].replace("worked == 1", "worked == 2", 1)
        self.assertEqual([name], changed_blocks(golden, rendered))

    def test_a_writer_fault_gives_the_compiled_form_with_the_flag(self):
        # A fault of any kind in the writer of an operation gives the
        # compiled form with the flag, and the render goes on.
        for fault in (AttributeError("invented"), IndexError("invented"),
                      ZeroDivisionError("invented")):
            with self.subTest(fault=type(fault).__name__):
                with mock.patch.object(adapter._Plain, "household_count",
                                       side_effect=fault):
                    text = construction(fx.household_count())
                code = [line for line in text.splitlines()
                        if not line.startswith("* Note:")]
                self.assertEqual(adapter._FLAG_HEAD + adapter._FLAG_OTHER, code[0])
                self.assertTrue(compiled_marks(text))
        # An operation with no plain writer gets its own flag words.
        with mock.patch.object(adapter._Plain, "operation",
                               side_effect=adapter._NotReadable("operation")):
            text = construction(fx.household_count())
        # CHANGED (2026-10-28, readable export): the words of the flag. They
        # were "the operation has no plain form."
        self.assertIn(adapter._FLAG_HEAD + "an operation with no readable form\n", text)

    def test_a_line_past_the_stata_limits_keeps_the_compiled_form(self):
        # A universe of 260 numbers passes the limit of 250 numbers of
        # _check_limits in the line that clears the other rows, so the block
        # of an operation keeps the compiled form with the flag.
        wide = {"input": {"source_id": "form"}, "operator": "in",
                "value": list(range(1, 261))}
        text = construction(fx.with_scope(fx.household_count(), wide, "form"),
                            {"form": "numeric"})
        code = text.splitlines()
        # CHANGED (2026-10-28, readable export): the words of the flag. They
        # were "too many numbers in one test."
        self.assertEqual(adapter._FLAG_HEAD + "more than 250 numbers in one condition",
                         code[0])
        self.assertTrue(compiled_marks(text))
        # The other direction: 200 numbers fit, so the block is plain.
        text = construction(fx.with_scope(fx.household_count(), {
            **wide, "value": list(range(1, 201))}, "form"), {"form": "numeric"})
        self.assertEqual([], compiled_marks(text), text)
        # A formula past the cost of one Stata expression keeps the compiled
        # form too (the plain limit of a formula).
        with self.assertRaisesRegex(adapter._NotReadable, "formula size"):
            adapter._plain_limits(" + ".join(["h1"] * 801), formula=True)

    def test_the_helper_names_get_a_number_and_go_in_the_last_line(self):
        name, build, types, extra = next(case for case in fx.PLAIN_2
                                         if "helper name" in case[0])
        proposal = build()
        context = trusted([proposal], column_types=types, **extra)
        context["proposal_schema"] = output_schema(proposal["variable"])
        text = adapter.render_construction(proposal, **context)
        self.assertIn("gen long _hh_row2 = _n\n", text, name)
        self.assertIn("sort _hh_row2\n", text)
        self.assertTrue(text.endswith("drop _hh_row2 _hh_first _hh_values\n"), text)
        # The head rule drops its eleven helpers in one line, folded at 80
        # columns.
        text = construction(fx.relationharm_recode(), fx.HEAD_TYPES)
        self.assertTrue(text.endswith(
            "drop _hh_row _member _known _heads _spouses _candidate _sex_rank "
            "_minus_age ///\n    _incomplete _no_pid _first\n"), text)

    def test_the_periods_are_counted_with_egen_and_no_stored_result(self):
        text = construction(fx.periods(), fx.WEIGHT_TYPES)
        self.assertIn("egen double _periods = total(_period_tag)\n", text)
        self.assertIn("gen double weight = wgt / _periods if !missing(wgt) & "
                      "wgt != -99\n", text)
        self.assertNotIn("= r(N)", text)
        self.assertNotIn("local ", text)

    def test_a_formula_keeps_its_cond_and_no_missing_inside_missing(self):
        text = construction(fx.arithmetic(), fx.HOURS_TYPES)
        self.assertIn("cond(!missing(h3), h3, 0)", text)
        self.assertNotIn("missing(missing(", text.replace(" ", ""))
        self.assertNotIn("!missing(cond(", text)
        text = construction(fx.arithmetic(fx.SMALLER, fx.WORKED), fx.HOURS_TYPES)
        self.assertIn("cond(((h1) >= .) | ((60.0) >= .), ., min(h1, 60.0))", text)
        self.assertIn("replace whours = . if !(worked == 1)\n", text)
        # The sex rank of the head rule keeps its cond().
        text = construction(fx.relationharm_recode(), fx.HEAD_TYPES)
        self.assertIn("gen byte _sex_rank = cond(male == 1, 0, cond(male == 0, 1, 2))\n",
                      text)

    def test_the_fill_and_the_head_rule_come_after_the_universe_clear(self):
        text = construction(fx.scoped_fill(), fx.FILL_SCOPE_TYPES)
        lines = text.splitlines()
        clear = lines.index("replace urban = . if !(!missing(Age) & Age >= 15)")
        self.assertLess(clear, lines.index("gen long _hh_row = _n"))
        self.assertIn("& _hh_values == 1 & !missing(Age) & Age >= 15 & !missing(hhid)",
                      text)
        text = construction(fx.relationharm_scoped(), fx.HEAD_TYPES)
        lines = text.splitlines()
        self.assertLess(lines.index("replace relationharm = . if !(inhh == 1)"),
                        lines.index("gen byte _member = inhh == 1 & !missing(hhid)"))
        # The routes of relationharm keep the head rule at the end of the
        # block, after the category routes.
        text = construction(fx.relationharm_routes(fx.INHH), fx.HEAD_TYPES)
        lines = text.splitlines()
        self.assertEqual("gen byte relationharm = .", lines[1])
        # CHANGED (2026-10-28, readable export): the first comment of the head
        # rule is "* One head per household". It was "* GLD house style: each
        # household (hhid) gets exactly one head."
        self.assertLess(lines.index("replace relationharm = . if !(inhh == 1)"),
                        lines.index("* One head per household"))
        self.assertEqual(["replace relationharm = 1 if _first", "sort _hh_row"],
                         lines[-4:-2])
        self.assertTrue(lines[-2].startswith("drop _hh_row _member"), lines[-2])

    def test_a_relationharm_route_that_the_category_form_refuses_gets_the_flag(self):
        proposal = fx.relationharm_routes()
        proposal["construction"]["routes"][0]["when"] = {
            "unresolved": True, "reason": "Invented undecided route."}
        text = construction(proposal, fx.HEAD_TYPES)
        self.assertEqual(adapter._FLAG_HEAD + adapter._FLAG_WORDS["unresolved"],
                         text.splitlines()[0])
        self.assertTrue(compiled_marks(text))


# ---------------------------------------------------------------------------
# the voice of the comments (2026-10-28, readable export)
# ---------------------------------------------------------------------------
#
# Added (2026-10-28, readable export). Owner, 2026-10-28, about the comment
# "* educat7 from EduLevel: a code with no row stays missing": "Ok pls dont
# sound AI like this one is so bas: a code with no row stays missing. Avoid
# ai sounding comments or prose." A comment that code writes reads like a
# comment that a GLD harmonizer types: short, a capital letter first, no
# final period, and none of the shapes below. The "* Note:" lines keep their
# words, so the check skips them.

BANNED_COMMENTS = (
    ("a sentence about rows", re.compile(r"\brows?\b", re.I)),
    ("so it maps to no value", re.compile(r"\bso it maps to no value\b", re.I)),
    ("GLD house style", re.compile(r"\bGLD house style\b", re.I)),
    ("The candidates:", re.compile(r"\bThe candidates:", re.I)),
    ("is a copy of", re.compile(r"\bis a copy of\b", re.I)),
    ("<variable> from <column>: <rule>", re.compile(r"^\*\s+\w+ from \w+:")),
    ("universe test", re.compile(r"\buniverse test\b", re.I)),
    ("a stock word", re.compile(
        r"\b(delv\w*|leverag\w*|utiliz\w*|harness\w*|robust|seamless\w*|crucial\w*|"
        r"pivotal|paramount|landscape|realm|unlock\w*|empower\w*|elevat\w*|"
        r"streamlin\w*|foster\w*|holistic\w*|synerg\w*|showcas\w*|underscor\w*|"
        r"worth noting|serves as|plays a \w+ role)\b", re.I)),
    ("an em-dash", re.compile("\u2014")),
)


def generated_comments(text: str) -> list[str]:
    """The comment lines that code wrote into construction lines: each line
    that starts with "*", but not a "* Note:" line or its folded "*   "
    lines."""
    found, note = [], False
    for line in text.splitlines():
        code = line.strip()
        if not code.startswith("*"):
            note = False
            continue
        if code.startswith(adapter.NOTE_FIRST + adapter.NOTE_WORD):
            note = True
            continue
        if note and code.startswith(adapter.NOTE_NEXT):
            continue
        note = False
        found.append(code)
    return found


def comment_faults(text: str) -> list[str]:
    """The faults of the generated comments of ``text``: a banned shape, a
    first letter that is no capital (a digit or a quote may start a code),
    and a final period."""
    faults = []
    for comment in generated_comments(text):
        faults += [f"{name}: {comment}" for name, pattern in BANNED_COMMENTS
                   if pattern.search(comment)]
        if comment.startswith(adapter.NOTE_NEXT):
            continue
        words = comment[1:].strip()
        if not (words[:1].isupper() or words[:1].isdigit() or words[:1] == '"'):
            faults.append("no capital letter first: " + comment)
        if words.endswith("."):
            faults.append("a final period: " + comment)
    return faults


def case_lines(build, types, extra) -> str:
    """The construction lines of one case, with its own assembly columns."""
    proposal = build()
    context = trusted([proposal], column_types=types or None,
                      available_columns=extra.get("available_columns"))
    context["proposal_schema"] = output_schema(proposal["variable"])
    other = {key: value for key, value in extra.items() if key != "available_columns"}
    return adapter.render_construction(proposal, **context, **other)


def every_case() -> dict[str, str]:
    """The construction lines of every case of READABLE, PLAIN, PLAIN_2 and
    FALLBACK, and of the compiled form of each one."""
    cases = [*((name, build, types, {}, context) for name, build, types, context
               in fx.READABLE),
             *((name, build, types, extra, None) for name, build, types, extra in fx.PLAIN),
             *((name, build, types, extra, None) for name, build, types, extra
               in fx.PLAIN_2),
             *((name, build, types, extra, None) for name, build, types, extra, _words
               in fx.FALLBACK)]
    texts = {}
    for name, build, types, extra, context in cases:
        with fx.readable_context(context):
            texts[name] = case_lines(build, types, extra)
            with mock.patch.object(adapter, "_plain_lines", return_value=None):
                texts[name + " (compiled)"] = case_lines(build, types, extra)
    return texts


class TheCommentVoiceTests(unittest.TestCase):
    def test_no_generated_comment_has_a_banned_shape(self):
        texts = every_case()
        self.assertEqual(2 * (len(fx.READABLE) + len(fx.PLAIN) + len(fx.PLAIN_2)
                              + len(fx.FALLBACK)), len(texts))
        for name, text in texts.items():
            with self.subTest(case=name):
                self.assertEqual([], comment_faults(text), text)
        # The cases hold the comments of the steps that are not plain from the
        # code, so the check reads real comments.
        comments = {line for text in texts.values() for line in generated_comments(text)}
        for kept in ("* One head per household", "* Divide wgt by the number of "
                     "periods in quarter", "* Household size: people with the same hhid",
                     "* Year of the date in IntDate", "* First two digits of the ISIC code",
                     "* 9 is a missing code", "* Route 1: Employed",
                     "* Fill missing urban from the household (hhid)",
                     "* No head: the spouse becomes the head, else the first in the "
                     "ranking"):
            self.assertIn(kept, comments)

    def test_the_check_finds_each_banned_shape(self):
        # The other direction: an invented comment of each shape, and the
        # comments of before, are faults. A "* Note:" line is not checked.
        planted = ["* clear the rows outside the universe",
                   '* the code "" of raw_value is a blank, so it maps to no value',
                   "* GLD house style: each household (hhid) gets exactly one head.",
                   "* The candidates: the heads, else the spouses",
                   "* whours is a copy of hours",
                   "* educat7 from EduLevel: a code with no row stays missing",
                   "* Universe test of the block",
                   "* We leverage the code map", "* One head \u2014 always"]
        for line in planted:
            with self.subTest(line=line):
                self.assertTrue(comment_faults(line), line)
        self.assertEqual(["no capital letter first: * route 1: employed"],
                         comment_faults("* route 1: employed"))
        self.assertEqual(["a final period: * Route 1: Employed."],
                         comment_faults("* Route 1: Employed."))
        self.assertEqual([], comment_faults("* Note: a code with no row stays missing."))
        self.assertEqual([], comment_faults('* 99 is a missing code\n* "NA" is a missing code'))

    def test_a_label_keeps_a_column_name_and_loses_a_final_period(self):
        names = {"q1", "age"}
        self.assertEqual("Employed", adapter._capital("employed", names))
        self.assertEqual("Higher, not university",
                         adapter._capital("higher, not university", names))
        self.assertEqual("q1 is 1", adapter._capital("q1 is 1", names))
        self.assertEqual("age 15 and over", adapter._capital("age 15 and over", names))
        self.assertEqual("Band Below 1,000", adapter._capital("band Below 1,000.", names))


# ---------------------------------------------------------------------------
# three small fixes (2026-10-28, readable export)
# ---------------------------------------------------------------------------


class TheWrapTests(unittest.TestCase):
    """Added (2026-10-28, readable export): a line that fits the width stays
    one line. The loop used the limit of a broken line (the width less "
    ///") also for the last part, so a line of 77 to 80 columns broke."""

    def test_a_line_that_fits_the_width_stays_one_line(self):
        for size in (76, 77, 78, 79, 80):
            text = "replace x = 1 if " + "a" * (size - len("replace x = 1 if "))
            with self.subTest(size=size):
                self.assertEqual(size, len(text))
                self.assertEqual([text], adapter._wrap(text))
        line = "replace firmsize_u = f2 if firmsize_u == . & f1 == 1 & !missing(f2) & f2 != 9999"
        self.assertEqual(80, len(line))
        self.assertEqual([line], adapter._wrap(line))

    def test_a_line_past_the_width_still_breaks(self):
        line = ("replace firmsize_u = f2 if firmsize_u == . & f1 == 1 & !missing(f2) "
                "& f2 != 99999")
        self.assertEqual(81, len(line))
        lines = adapter._wrap(line)
        self.assertEqual(2, len(lines))
        self.assertTrue(lines[0].endswith(" ///"))
        self.assertTrue(lines[1].startswith("    "))
        self.assertTrue(all(len(part) <= 80 for part in lines), lines)
        self.assertEqual(line, " ".join(part.removesuffix(" ///").strip() for part in lines))
        # A rest line of 4 spaces and 76 columns is 80 columns, so it stays one
        # line after a break too.
        words = "replace x = 1 if " + " & ".join(["abcdefgh == 1"] * 10)
        for part in adapter._wrap(words):
            self.assertLessEqual(len(part), 80, part)


class TheDatePartTests(unittest.TestCase):
    """Added (2026-10-28, readable export): the plain block of a date part
    has the type check of the compiled block, and it clears the local
    _format at its end."""

    def test_the_plain_block_has_the_type_check_of_the_compiled_block(self):
        for build in (fx.date_year, fx.date_month):
            with self.subTest(case=build.__name__):
                source = build()["construction"]["source_id"]
                lines = construction(build(), fx.DATE_TYPES).splitlines()
                check = f"confirm numeric variable {source}"
                self.assertEqual(1, lines.count(check))
                self.assertLess(lines.index(check),
                                lines.index(f"local _format : format {source}"))
                with mock.patch.object(adapter, "_plain_lines", return_value=None):
                    compiled = construction(build(), fx.DATE_TYPES).splitlines()
                self.assertEqual(1, compiled.count(check))

    def test_the_plain_block_clears_the_local_at_its_end(self):
        for build in (fx.date_year, fx.date_month):
            with self.subTest(case=build.__name__):
                lines = construction(build(), fx.DATE_TYPES).splitlines()
                self.assertEqual('local _format ""', lines[-1])
                self.assertEqual(1, sum(line.startswith("local _format") and
                                        line != 'local _format ""' for line in lines))
        # The other direction: no other operation clears a local, because no
        # other plain block defines one.
        text = construction(fx.periods(), fx.WEIGHT_TYPES)
        self.assertNotIn("local ", text)


if __name__ == "__main__":
    unittest.main()
