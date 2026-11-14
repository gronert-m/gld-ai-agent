"""Python and Stata give the same rows for the household of one period.

Added (2026-11-04, rotation panel). Owner, 2026-11-03: "if rotation panel,
we need to code hhid and pid without the time component." In a rotation
panel hhid has no time part, so hsize counts, and the head rule of
relationharm ranks, the people with the same hhid and the same time part.
Python reads the trusted time parts (household_period) in the executor;
Stata builds the same key in a helper (constructions.period_key_lines and
template_adapter._Plain.period_key). The pid block ends with the check line
"capture noisily isid pid <time parts>, missok", which never stops the
do-file.

Set GLD_STATA_EXE to a Stata console executable. Each case runs the plain
form of the block and then the compiled form. The other direction: Python
rows that group by hhid alone fail in Stata. Every key, column and value is
invented.

CHANGED (2026-11-04, check round 1 of the build): the blocks read a time
part by its raw name. A GLD block of the same name (wave, year or
int_month, for example) can run first and replace the column. The export
then restores the raw column around the later block (export_do._compose).
The class TheExportRestoreTests runs the lines of the export in that order.
Before, the blocks read year_src for a time part named year, a name that
exists only when code built year.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import export_do  # noqa: E402
import proposal_executor as executor  # noqa: E402
import template_adapter  # noqa: E402
from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: E402
from test_household_head import relationharm_recode  # noqa: E402
from test_hsize_count import count_proposal  # noqa: E402
from test_keys import master  # noqa: E402
from test_keys_stata_parity import proposals  # noqa: E402
from test_run_stata_parity import run_stata  # noqa: E402
from test_template_adapter import both_forms, form_texts, render  # noqa: E402

NAN = float("nan")
PASSED = "ROTATION_PARITY_PASSED"

# Invented households of a rotation panel. hhid has no time part. Household
# h1 is in the quarters 1 and 12 with two people each time; h2 is in the
# quarter 1 with three people; h3 has a blank quarter in one row; one row
# has no hhid.
HHID = ["h1", "h1", "h1", "h1", "h2", "h2", "h2", "h3", "h3", ""]
QTR = [1.0, 1.0, 12.0, 12.0, 1.0, 1.0, 1.0, 2.0, NAN, 1.0]
# The text form of a quarter with mixed widths: "1" and "01" are one value.
TEXT_QTR = ["1", "01", "12", "12", "1", "1", "01", "2", "", "1"]
SIZES = [2, 2, 2, 2, 3, 3, 3, 1, None, None]
BY_HHID = [4, 4, 4, 4, 3, 3, 3, 2, 2, None]


def hsize_case(column: str, kind: str, *, wrong: bool = False) -> tuple[list[str], list]:
    """The lines of one hsize case and the Python rows."""
    values_of = QTR if kind == "numeric" else TEXT_QTR
    before = {column: values_of, "x": [1.0] * len(HHID)}
    period = [(column, 2)]
    proposal = count_proposal()
    values = executor.execute_variable(
        proposal, before, approved_columns={"hhid": HHID},
        column_types={column: kind, "x": "numeric"},
        household_period=period).result.after["hsize"]
    shown = BY_HHID if wrong else values
    block = render(proposal, column_types={"x": "numeric"}, available_columns={"x"},
                   household_period=period)
    data = {"hhid": HHID, "x": [1.0] * len(HHID), column: values_of}
    types = {"hhid": "string", "x": "numeric", column: kind}
    lines = [f"* case: hsize by hhid and {column} ({kind})",
             *setup_lines(data, types), block.rstrip("\n"),
             *assertion_lines("hsize", shown)]
    return lines, values


# The head rule: household p is in the quarters 1 and 2, with a head in each
# quarter. By hhid alone the rule would give the second head the code 5.
HEAD_SOURCE = {"rel": [1.0, 2.0, 1.0, 3.0, 3.0, 2.0], "QTR": [1.0, 1.0, 2.0, 2.0, 1.0, 1.0]}
HEAD_APPROVED = {"hhid": ["p", "p", "p", "p", "q", "q"],
                 "pid": ["p-1", "p-2", "p-1", "p-3", "q-1", "q-2"],
                 "male": [1.0, 0.0, 1.0, 0.0, 1.0, 0.0],
                 "age": [50.0, 48.0, 51.0, 20.0, 60.0, 59.0]}
HEAD_TYPES = {"rel": "numeric", "QTR": "numeric", "hhid": "string", "pid": "string",
              "male": "numeric", "age": "numeric"}


def head_case(*, wrong: bool = False) -> tuple[list[str], list]:
    proposal = relationharm_recode()
    period = [("QTR", 1)]
    execution = executor.execute_variable(
        proposal, HEAD_SOURCE, column_types={"rel": "numeric", "QTR": "numeric"},
        approved_columns=HEAD_APPROVED, household_period=[] if wrong else period)
    values = execution.result.after["relationharm"]
    block = render(proposal, column_types={"rel": "numeric", "QTR": "numeric"},
                   available_columns=set(HEAD_SOURCE), household_period=period)
    lines = ["* case: the head rule by hhid and QTR",
             *setup_lines({**HEAD_SOURCE, **HEAD_APPROVED}, HEAD_TYPES),
             block.rstrip("\n"), *assertion_lines("relationharm", values)]
    return lines, values


def pid_case(rows_repeat: bool) -> list[str]:
    """The pid block of a rotation panel with its check line. With
    ``rows_repeat`` one person repeats inside one quarter: isid prints its
    error, and the do-file goes on."""
    key = ["HH", "QTR", "LINE"]
    roles = {"HH": "household", "QTR": "period", "LINE": "person line"}
    columns = {"HH": [1.0, 1.0, 2.0, 1.0], "QTR": [1.0, 2.0, 1.0, 2.0],
               "LINE": [1.0, 1.0, 1.0, 1.0 if rows_repeat else 2.0]}
    types = {name: "numeric" for name in columns}
    import code_built  # noqa: PLC0415
    plan = code_built.key_plan([master(key, roles)], columns, types)
    proposal = proposals(key, roles, columns, types)["pid"]
    values = executor.execute_variable(proposal, columns,
                                       column_types=types).result.after["pid"]
    block = render(proposal, column_types=types, available_columns=set(columns),
                   household_period=list(plan.household_period))
    return [f"* case: pid with the check line, repeat {rows_repeat}",
            *setup_lines(columns, types), block.rstrip("\n"),
            *assertion_lines("pid", values)]


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class RotationPanelStataParityTests(unittest.TestCase):

    def test_python_and_stata_give_the_same_rows(self):
        lines, values = hsize_case("QTR", "numeric")
        self.assertEqual(SIZES, values)
        lines, values = hsize_case("QTR", "string")
        self.assertEqual(SIZES, values)
        _lines, heads = head_case()
        # Each quarter of household p keeps its own head. Household q has no
        # head, so its spouse becomes the head.
        self.assertEqual([1, 2, 1, 3, 3, 1], heads)
        text = ["clear all", "set more off"]
        # CHANGED (2026-11-04, check round 1 of the build): the case of a
        # time part named year moved to TheExportRestoreTests. It read
        # year_src here.
        for column, kind in (("QTR", "numeric"), ("QTR", "string")):
            text += both_forms(lambda: [*hsize_case(column, kind)[0],
                                        "label drop _all"])
        text += both_forms(lambda: [*head_case()[0], "label drop _all"])
        for repeat in (False, True):
            text += both_forms(lambda: [*pid_case(repeat), "label drop _all"])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        # The check line printed the repeat and did not stop the do-file.
        self.assertIn("capture noisily isid pid QTR, missok", output)
        self.assertIn("variables pid and QTR do not uniquely identify the observations",
                      output)

    def test_rows_by_hhid_alone_fail_in_stata(self):
        # The other direction: the rows of hhid alone are not the rows of
        # the household of one period.
        for build in (lambda: hsize_case("QTR", "numeric", wrong=True)[0],
                      lambda: head_case(wrong=True)[0]):
            for form, lines in form_texts(build):
                with self.subTest(form=form):
                    text = ["clear all", "set more off", *lines, f'display "{PASSED}"']
                    output = run_stata("\n".join(text) + "\n")
                    self.assertNotIn(f"\n{PASSED}\n", output)
                    self.assertIn("assertion is false", output)


# Added (2026-11-04, check round 1 of the build). A GLD block of the same name
# as the time part runs before hsize, the head rule and pid: it keeps the raw
# column under its alias and writes its own value. The export makes a raw
# copy of the column after the assembly, and it restores the raw column
# around each later block that reads the time part (export_do._compose).
# Each case takes the lines of the export in the order of the do-file.
EARLIER_VALUE = 7.0


def raw_name(column: str) -> str:
    """The name that the rename step of the export gives the raw ``column``."""
    return export_do.raw_renames((column,), template_adapter.Template.from_path())[column]


def earlier_record(column: str, alias: str, source: str) -> export_do.ExportRecord:
    """An invented GLD block of ``column`` that reads the raw column ``source``
    and writes its own value."""
    block = "\n".join([f"*<_{column}_>", f"clonevar {alias} = {source}",
                       *([f"drop {column}"] if source == column else []),
                       f"gen double {column} = {EARLIER_VALUE:g}", f"*</_{column}_>"])
    proposal = {"sources": [{"id": column, "kind": "raw_answer"}],
                "preserve_and_compare": {"preserved_names": [{"source_id": column,
                                                              "name": alias}]}}
    return export_do.ExportRecord(column, Path("/tmp/earlier"), None, "SUR", proposal, {},
                                  block, "r")


def export_lines(column: str, alias: str, later: export_do.ExportRecord,
                 raw_columns: tuple[str, ...], *, restore: bool = True) -> list[str]:
    """The lines that the export writes for ``later``: the rename step, the
    earlier block of ``column`` and the block of ``later``. CHANGED
    (2026-11-14, plain do-file): the rename step takes the place of the raw
    copy and of the restore lines. With ``restore`` False no rename runs,
    so the block of ``later`` reads the GLD value of ``column``, as a block
    with no restore did before."""
    template = template_adapter.Template.from_path()
    pending = dict.fromkeys(template.blocks, "skipped")
    renames = export_do.raw_renames(raw_columns, template) if restore else {}
    earlier = earlier_record(column, alias, renames.get(column, column))
    text = export_do._compose(template, (earlier, later), pending, raw_columns, [],
                              "use raw, clear", {}, renames=renames)

    def segment(start: str, end: str) -> list[str]:
        first = text.index(start)
        last = text.index(end, first)
        return text[first:text.index("\n", last)].splitlines()

    lines = segment(export_do.RENAME_COMMENT, f"rename {column} ") if restore else []
    lines += [*segment(f"*<_{column}_>", f"*</_{column}_>"),
              *segment(f"*<_{later.variable}_>", f"*</_{later.variable}_>")]
    self_check = [f"assert {column} == {EARLIER_VALUE:g}"]
    return [*lines, *self_check] if restore else lines


def hsize_export(column: str, alias: str, *, restore: bool = True) -> tuple[list[str], list]:
    """hsize by hhid and a time part that an earlier block replaced."""
    before = {column: QTR, "x": [1.0] * len(HHID)}
    period = [(column, 2)]
    proposal = count_proposal()
    values = executor.execute_variable(
        proposal, before, approved_columns={"hhid": HHID},
        column_types={column: "numeric", "x": "numeric"},
        household_period=period).result.after["hsize"]
    # CHANGED (2026-11-14, plain do-file): the export renders the block with
    # the renamed time part. With ``restore`` False the block reads the name
    # of the GLD block.
    shown = [(raw_name(column) if restore else column, 2)]
    block = render(proposal, column_types={"x": "numeric"}, available_columns={"x"},
                   household_period=shown, do_file=restore)
    later = export_do.ExportRecord("hsize", Path("/tmp/hsize"), None, "DEM", proposal, {},
                                   block, "r", inputs=("hhid",),
                                   render={"household_period": period})
    lines = [f"* case: hsize after the GLD block of {column}",
             *setup_lines({"hhid": HHID, column: QTR, "x": [1.0] * len(HHID)},
                          {"hhid": "string", column: "numeric", "x": "numeric"}),
             *export_lines(column, alias, later, (column, "x"), restore=restore),
             *assertion_lines("hsize", values)]
    return lines, values


def head_export(*, restore: bool = True) -> tuple[list[str], list]:
    """The head rule by hhid and wave, after the GLD block of wave."""
    source = {"rel": HEAD_SOURCE["rel"], "wave": HEAD_SOURCE["QTR"]}
    types = {"rel": "numeric", "wave": "numeric"}
    period = [("wave", 1)]
    proposal = relationharm_recode()
    values = executor.execute_variable(
        proposal, source, column_types=types, approved_columns=HEAD_APPROVED,
        household_period=period).result.after["relationharm"]
    # CHANGED (2026-11-14, plain do-file): the renamed time part.
    names = {"wave": raw_name("wave")} if restore else {}
    block = render(export_do._renamed_proposal(proposal, names),
                   column_types={names.get(k, k): v for k, v in types.items()},
                   available_columns={names.get(k, k) for k in source},
                   household_period=[(names.get(c, c), w) for c, w in period],
                   do_file=restore)
    later = export_do.ExportRecord("relationharm", Path("/tmp/head"), None, "DEM", proposal,
                                   {}, block, "r", inputs=("hhid", "pid", "male", "age"),
                                   render={"household_period": period})
    lines = ["* case: the head rule after the GLD block of wave",
             *setup_lines({**source, **HEAD_APPROVED},
                          {**HEAD_TYPES, "wave": "numeric"}),
             *export_lines("wave", "wave_raw", later, ("rel", "wave"), restore=restore),
             *assertion_lines("relationharm", values)]
    return lines, values


def pid_export(*, restore: bool = True) -> list[str]:
    """The pid block with its check line, after the GLD block of int_month.
    Each pid and raw month is one row, and the GLD month is one value."""
    key = ["HH", "int_month", "LINE"]
    roles = {"HH": "household", "int_month": "period", "LINE": "person line"}
    columns = {"HH": [1.0, 1.0, 2.0, 1.0], "int_month": [1.0, 2.0, 1.0, 2.0],
               "LINE": [1.0, 1.0, 1.0, 2.0]}
    types = {name: "numeric" for name in columns}
    import code_built  # noqa: PLC0415
    plan = code_built.key_plan([master(key, roles)], columns, types)
    assert plan.household_period == (("int_month", 1),), plan
    proposal = proposals(key, roles, columns, types)["pid"]
    values = executor.execute_variable(proposal, columns,
                                       column_types=types).result.after["pid"]
    # CHANGED (2026-11-14, plain do-file): the renamed time part.
    names = {"int_month": raw_name("int_month")} if restore else {}
    block = render(export_do._renamed_proposal(proposal, names),
                   column_types={names.get(k, k): v for k, v in types.items()},
                   available_columns={names.get(k, k) for k in columns},
                   household_period=[(names.get(c, c), w)
                                     for c, w in plan.household_period],
                   do_file=restore)
    later = export_do.ExportRecord("pid", Path("/tmp/pid"), None, "SUR", proposal, {}, block,
                                   "r", render={"household_period": list(plan.household_period)})
    return ["* case: pid after the GLD block of int_month",
            *setup_lines(columns, types),
            *export_lines("int_month", "int_month_raw", later, tuple(columns),
                          restore=restore),
            *assertion_lines("pid", values)]


REPEAT = "variables pid and int_month do not uniquely identify the observations"


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class TheExportRestoreTests(unittest.TestCase):
    """Added (2026-11-04, check round 1 of the build). The do-file reads the
    raw time part, as Python does, also when a GLD block of the same name
    ran first. The other direction: the block alone reads the GLD value and
    gives other rows."""

    def test_the_export_gives_the_python_rows(self):
        _lines, sizes = hsize_export("wave", "wave_raw")
        self.assertEqual(SIZES, sizes)
        text = ["clear all", "set more off"]
        # wave of a model block, and year of a model block with no year_src.
        for column, alias in (("wave", "wave_raw"), ("year", "year_model")):
            text += both_forms(lambda: [*hsize_export(column, alias)[0], "label drop _all"])
        text += both_forms(lambda: [*head_export()[0], "label drop _all"])
        text += both_forms(lambda: [*pid_export(), "label drop _all"])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        # CHANGED (2026-11-14, plain do-file): the check line reads the raw
        # month by its new name. It read int_month.
        self.assertIn(f"capture noisily isid pid {raw_name('int_month')}, missok", output)
        self.assertNotIn(REPEAT, output)

    def test_the_block_alone_reads_the_gld_value(self):
        for build in (lambda: hsize_export("wave", "wave_raw", restore=False)[0],
                      lambda: hsize_export("year", "year_model", restore=False)[0],
                      lambda: head_export(restore=False)[0]):
            for form, lines in form_texts(build):
                with self.subTest(form=form):
                    text = ["clear all", "set more off", *lines, f'display "{PASSED}"']
                    output = run_stata("\n".join(text) + "\n")
                    self.assertNotIn(f"\n{PASSED}\n", output)
                    self.assertIn("assertion is false", output)
        # The check line of pid reads the GLD month: it prints a repeat.
        text = ["clear all", "set more off", *pid_export(restore=False),
                f'display "{PASSED}"']
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-4000:])
        self.assertIn(REPEAT, output)


if __name__ == "__main__":
    unittest.main()
