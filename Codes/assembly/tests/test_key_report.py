"""The flags before every typed yes, the key report, and three measured rules.

The owner's rules for this change:

  * a flagged column in an accepted key is never hidden from the person,
    so every panel before a typed yes lists each flagged key column of
    the steps involved, with its flag and the model's reason;
  * "every key attempt carries the LLM's reason, and the report shows
    the whole path", so assembly-plan.md shows the universe, the test
    plan, the path and the flags of every dataset;
  * only measured facts block, so a same-name merge whose two sides share
    no value is left out, and the period column of an append comes from
    the model's universe role, with the block on fractional values;
  * survey data values never reach a model, a panel or a report.

Every test here failed at e12fc20, except the ones marked as a guard or
as the direction that must not block correct work. Both directions are
tested: a flag adds lines, and a key with no flag adds none.

No model and no network. The classification comes from a fake adapter,
the key agent is the scripted ``agent_fakes.GreedySearch``, and Stata is
the fake of ``stata_fakes`` or, in one test, real Stata behind a
skip-if-absent guard.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import assembly_fixtures as af  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_columns as kc  # noqa: E402
import key_tools  # noqa: E402
import link_fixtures as lf  # noqa: E402
import prep_tools  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402
import test_key_flags as tkf  # noqa: E402

STATA = stata_exec.find_stata_exe()
needs_stata = unittest.skipUnless(STATA, "Stata is not installed here")

FLAGGED_LABEL = "Value of the area"
PLAIN_LABEL = "Area code"


class FakeOutcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class FakeAdapter:
    """Answers the classification from a script. No model."""

    def __init__(self, answer):
        self.answer = answer

    def classify(self, packet):
        return FakeOutcome(json.loads(json.dumps(self.answer)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


class Quiet:
    """A ui that shows nothing."""

    def flat_table(self, *args, **kwargs):
        pass

    def footnotes(self, *args, **kwargs):
        pass

    def styled(self, *args, **kwargs):
        pass


class Keyboard:
    """A fake person at the keyboard who types one answer."""

    def __init__(self, answer: str = "yes"):
        self.answer = answer

    def __call__(self, prompt: str = "") -> str:
        return self.answer


class Panels:
    """Keeps every panel the pipeline shows before a typed yes."""

    def __init__(self, answer: bool = True):
        self.answer = answer
        self.shown: list[list[str]] = []

    def __call__(self, lines) -> bool:
        self.shown.append([str(line) for line in lines])
        return self.answer

    def text(self) -> str:
        return "\n".join("\n".join(panel) for panel in self.shown)


def run_prep(root: Path, survey: Path, stata: Path, answer: dict, *,
             universe=None, order=None, confirm=None, ask=None,
             stata_script=None, real_stata: bool = False,
             runner=None) -> dict:
    """The prep path on one survey: classify, find the keys, plan, run.

    The classification table is written too, so the prep chat can read
    it. ``stata_script`` runs the in-process fake Stata, ``real_stata``
    runs real Stata, and neither leaves Stata out.
    """
    out = Path(root) / f"out-{survey.name}"
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(answer))
    dc.write_reports(classification, out)
    reader = key_tools.DatasetReader(stata)
    session = key_agent.KeySession(reader, reader.names())
    runner = (runner(session) if runner else
              fakes.GreedySearch(session, universe=universe, order=order))
    if real_stata:
        stata_runner = stata_run.GuardedStata(survey, STATA,
                                              stata_dir=stata)
    elif stata_script is not None:
        stata_runner = stata_fakes.InProcessStata(Path(root) / "fake-stata",
                                                  stata_script)
    else:
        stata_runner = None
    printed = io.StringIO()
    with redirect_stdout(printed):
        result = assembly.run(
            survey.name, stata, out, classification, runner,
            records=records, confirm=confirm or (lambda lines: True),
            ask=ask, stata=stata_runner, reader=reader, session=session,
            ui=Quiet())
    return {"survey": survey, "stata": stata, "out": out, "result": result,
            "printed": printed.getvalue(), "reader": reader,
            "classification": classification}


def link_case(root: Path, label: str = FLAGGED_LABEL, **options) -> dict:
    """The "match" link case of link_fixtures, with one join label.

    With FLAGGED_LABEL the lookup's key column ``code`` carries the money
    flag on both sides: the key record of codes.dta keeps it with the
    scripted agent's reason, and the link carries it with the model's
    universe reason. With PLAIN_LABEL no key column carries a flag.
    """
    survey = lf.build_link_blocks(root, "match", label)
    return run_prep(root, survey, lf.link_blocks_stata_dir(survey),
                    lf.LNK_ANSWER, universe=tkf.LINK_UNIVERSE, **options)


def chat(built: dict) -> prep_tools.PrepTools:
    return prep_tools.PrepTools(built["survey"], metadata_dir=built["out"])


def gated_panel(call) -> str:
    """The lines one gated verb shows, with the typed answer no."""
    with mock.patch.object(prep_tools.ui, "gate_confirm",
                           return_value=False) as gate, \
            redirect_stdout(io.StringIO()):
        call()
    return "\n".join(gate.call_args.args[1])


CODE_ITEM = ("codes.dta, key column code: flag, the label says it is an "
             "amount of money")
AGENT_REASON = ("The model's reason: the scripted agent keeps it: the "
                "measured key needs it to identify a row.")
# The scripted agent's reason for each flagged column of the join it
# submits. New at 2026-09-19: the key agent submits the join, so a
# flagged join column carries the model's own reason for the flag.
JOIN_REASON = ("The model's reason: the scripted agent joins on it: the "
               "columns hold the same codes.")


# ---------------------------------------------------------------------------
# point 1: the flags before every typed yes
# ---------------------------------------------------------------------------


class TestThePipelinePanelsListTheFlags(unittest.TestCase):
    """The panel before each Stata run and each keep question list every
    flagged key column of the steps involved, with the flag and the
    model's reason. A key with no flag adds no line."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.panels = Panels(True)
        cls.flagged = link_case(root / "flagged", confirm=cls.panels,
                                ask=lambda prompt: "1 3", stata_script={})
        cls.plain_panels = Panels(True)
        cls.plain = link_case(root / "plain", PLAIN_LABEL,
                              confirm=cls.plain_panels,
                              ask=lambda prompt: "1 3", stata_script={})

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_both_runs_reach_the_save(self):
        """The guard: both plans run to the end, so the panels below are
        the panels of a whole run: the check run, the keep question and
        the final run."""
        for built, panels in ((self.flagged, self.panels),
                              (self.plain, self.plain_panels)):
            self.assertEqual("assembled", built["result"]["status"])
            self.assertEqual(2, len(panels.shown))

    def test_every_run_panel_lists_the_flags_and_the_reasons(self):
        for panel in self.panels.shown:
            text = "\n".join(panel)
            self.assertIn(assembly.FLAGS_HEAD, panel)
            self.assertIn(CODE_ITEM, text)
            self.assertIn(AGENT_REASON, text)
            # The join carries the flag on both sides, with the model's
            # reason for it.
            # CHANGED (2026-09-19). The code proposed the join as a link,
            # so the panel gave the model's universe reason. The key agent
            # submits the join now, and a flagged join column needs the
            # model's own reason for the flag, so the panel gives that.
            for dataset in (lf.LNK_PERSONS, lf.LNK_CODES):
                self.assertIn(f"{dataset}, join key column code of step 1: "
                              "flag, the label says it is an amount of "
                              "money", text)
            self.assertIn(JOIN_REASON, text)

    def test_the_keep_question_lists_the_flags_of_its_step(self):
        printed = self.flagged["printed"]
        question = printed[printed.index("Step 1. merge codes.dta"):]
        question = question[:question.index("Suggested:")]
        self.assertIn(assembly.FLAGS_HEAD.strip(), question)
        self.assertIn(CODE_ITEM, question)
        self.assertIn(AGENT_REASON, question)

    def test_a_key_with_no_flag_adds_no_line(self):
        """The direction that must not block correct work."""
        text = self.plain_panels.text() + self.plain["printed"]
        self.assertNotIn("Flagged key columns", text)
        self.assertNotIn("flag,", text)
        self.assertEqual([], assembly.flag_items(
            self.plain["result"], self.plain["result"]["keys"]))


class TestThePrepChatPanelsListTheFlags(unittest.TestCase):
    """set_assembly_step, set_merge_keep, write_assembly_do and
    run_assembly_do each list the flagged key columns of the steps
    involved before the typed yes. A key with no flag adds no line."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.flagged = link_case(root / "flagged")
        cls.plain = link_case(root / "plain", PLAIN_LABEL)
        cls.asm = run_prep(root / "asm", af.build(root / "asm"),
                           af.stata_dir(root / "asm" / af.SURVEY_NAME),
                           af.CLASSIFICATION_ANSWER)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def panels(self, built) -> dict[str, str]:
        tools = chat(built)
        out = {
            "set_merge_keep": gated_panel(
                lambda: tools.set_merge_keep(1, "1 3", confirm=Keyboard())),
            "write_assembly_do": gated_panel(
                lambda: tools.write_assembly_do(confirm=Keyboard())),
            "set_assembly_step": gated_panel(
                lambda: tools.set_assembly_step(
                    "set_key", lf.LNK_CODES, ["code"], confirm=Keyboard())),
        }
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value="/stand-in/stata"):
            out["run_assembly_do"] = gated_panel(
                lambda: tools.run_assembly_do(confirm=Keyboard()))
        return out

    def test_each_gated_panel_lists_the_flag_and_the_reason(self):
        for verb, text in self.panels(self.flagged).items():
            with self.subTest(verb=verb):
                self.assertIn(assembly.FLAGS_HEAD, text)
                self.assertIn(CODE_ITEM, text)
                self.assertIn(AGENT_REASON, text)

    def test_a_key_with_no_flag_adds_no_line(self):
        """The direction that must not block correct work."""
        for verb, text in self.panels(self.plain).items():
            with self.subTest(verb=verb):
                self.assertNotIn("Flagged key columns", text)
                self.assertNotIn("flag,", text)

    def test_a_key_the_chat_sets_shows_its_flag(self):
        """The chat keeps sex in the key of the appends. No model gave a
        reason for that flag, and the panel says so, on the slice and on
        the master that brings the column."""
        tools = chat(self.asm)
        text = gated_panel(lambda: tools.set_assembly_step(
            "set_key", "persons_feb.dta", ["hhid", "pid", "month", "sex"],
            confirm=Keyboard()))
        self.assertIn(assembly.FLAGS_HEAD, text)
        for dataset in ("persons_feb.dta", "persons_jan.dta"):
            self.assertIn(f"{dataset}, key column sex: flag, the name says "
                          "it is the sex of the person", text)
        self.assertIn("This chat sets the key, and no model gave a reason "
                      "for the flag.", text)

    def test_the_same_change_with_no_flagged_column_adds_no_line(self):
        """The direction that must not block correct work."""
        tools = chat(self.asm)
        text = gated_panel(lambda: tools.set_assembly_step(
            "set_key", "persons_feb.dta", ["hhid", "pid", "month"],
            confirm=Keyboard()))
        self.assertIn("CHANGE THE ASSEMBLY PLAN", text)
        self.assertNotIn("Flagged key columns", text)


# ---------------------------------------------------------------------------
# points 2 and 3: the report and the link flags
# ---------------------------------------------------------------------------


class TestTheReportShowsTheWholePath(unittest.TestCase):
    """assembly-plan.md shows, under each dataset, the universe table,
    the test plan, the path, and each flagged key column with its flag
    and the model's reason. assembly-plan.json carries the same."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.flagged = link_case(root / "flagged")
        cls.plain = link_case(root / "plain", PLAIN_LABEL)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def section(self, built, dataset: str) -> str:
        text = (built["out"] / assembly.MD_NAME).read_text()
        start = text.index(f"### `{dataset}`")
        end = text.find("\n### ", start + 1)
        return text[start:] if end < 0 else text[start:end]

    def test_each_dataset_has_its_universe_test_plan_and_path(self):
        record = next(k for k in self.flagged["result"]["keys"]
                      if k["dataset"] == lf.LNK_CODES)
        text = self.section(self.flagged, lf.LNK_CODES)
        for line in key_agent.universe_lines(record):
            self.assertIn(line, text)
        for line in key_agent.path_lines(record):
            self.assertIn(line, text)
        self.assertIn("| variable | role | the model's reason | flags |",
                      text)
        self.assertIn("Test plan:", text)
        self.assertIn("Path:", text)
        self.assertIn("measure_key code. Reason: ", text)
        # A blank line ends the table, so Markdown does not read the test
        # plan as a row of it.
        self.assertIn("|\n\nTest plan:", text)

    def test_the_flagged_key_column_sits_next_to_the_key(self):
        text = self.section(self.flagged, lf.LNK_CODES)
        self.assertIn("- Key: `code`, status `unique_primary_key_found`.",
                      text)
        self.assertIn("- " + CODE_ITEM, text)
        self.assertIn(AGENT_REASON, text)
        self.assertLess(text.index("- Key:"), text.index(CODE_ITEM))
        self.assertLess(text.index(CODE_ITEM),
                        text.index("Identification universe:"))

    def test_a_key_with_no_flag_says_none(self):
        """The direction that must not block correct work."""
        for dataset in (lf.LNK_PERSONS, lf.LNK_CODES):
            text = self.section(self.plain, dataset)
            self.assertIn("- Flagged key columns: none.", text)
            self.assertNotIn("flag,", text)

    def test_the_json_carries_the_path_the_test_plan_and_the_flags(self):
        """A guard. assembly-plan.json carried the key records at e12fc20
        already, and this test keeps it so."""
        blob = json.loads((self.flagged["out"]
                           / assembly.JSON_NAME).read_text())
        for record in blob["keys"]:
            self.assertTrue(record["path"], record["dataset"])
            self.assertTrue(record["test_plan"], record["dataset"])
            self.assertTrue(record["universe"], record["dataset"])
        codes = next(k for k in blob["keys"]
                     if k["dataset"] == lf.LNK_CODES)
        self.assertEqual(["code"], [row["column"] for row in codes["flags"]])
        self.assertTrue(codes["flags"][0]["model_reason"])

    def test_the_join_of_a_step_carries_its_flags(self):
        """CHANGED (2026-09-19). The flags were in step["link"], with the
        model's universe reason. A same-name join has no link now: the
        step carries the join the key agent submitted, and its flags
        carry the model's reason for each flag."""
        step = self.flagged["result"]["steps"][0]
        self.assertEqual([(lf.LNK_PERSONS, "code"), (lf.LNK_CODES, "code")],
                         [(row["dataset"], row["column"])
                          for row in step["join"]["flags"]])
        for row in step["join"]["flags"]:
            self.assertTrue(row["model_reason"])

    def test_the_step_note_shows_the_flags_of_the_join(self):
        """CHANGED (2026-09-19). The note gave the model's universe
        reason, and gives the model's reason for the flag now."""
        notes = " ".join(self.flagged["result"]["notes"])
        self.assertIn("The join key carries flags, and a flag never stops "
                      "a join: code in persons.dta: the label says it is an "
                      "amount of money", notes)
        self.assertIn("(the model's reason: the scripted agent joins on it",
                      notes)
        md = (self.flagged["out"] / assembly.MD_NAME).read_text()
        self.assertIn("The join key carries flags", md)

    def test_a_join_with_no_flag_adds_no_note(self):
        """The direction that must not block correct work.

        CHANGED (2026-09-19). It read step["link"]; it reads the join."""
        step = self.plain["result"]["steps"][0]
        self.assertEqual([], step["join"]["flags"])
        self.assertNotIn("The join key carries flags",
                         " ".join(self.plain["result"]["notes"]))


# ---------------------------------------------------------------------------
# point 4: the measured block (iii) on a same-name merge
# ---------------------------------------------------------------------------


def build_same_name(root: Path, *, disjoint: bool) -> Path:
    """A household master and a person file that join on hhid.

    The master holds households 1001 to 1020. The person file holds
    persons of households 1001 to 1025, or of households 5001 to 5025
    when ``disjoint``: then no hhid is on both sides.
    """
    survey = Path(root) / "SAM_2026_LFS"
    stata = survey / "SAM_2026_LFS_V01_M" / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    first = 5001 if disjoint else 1001
    houses = [{"hhid": hhid, "psu": 1 + hhid % 5, "hh_size": 2}
              for hhid in range(1001, 1021)]
    people = [{"hhid": hhid, "pid": pid, "age": 20 + pid}
              for hhid in range(first, first + 25) for pid in (1, 2)]
    pyreadstat.write_dta(pd.DataFrame(houses), str(stata / "hh.dta"),
                         column_labels={"hhid": "Household identifier",
                                        "psu": "Primary sampling unit",
                                        "hh_size": "Household size"})
    pyreadstat.write_dta(pd.DataFrame(people), str(stata / "persons.dta"),
                         column_labels={"hhid": "Household identifier",
                                        "pid": "Person line number",
                                        "age": "Age in years"})
    return survey


SAME_NAME_ANSWER = af.USING_ONLY_ROWS_ANSWER


class TestASameNameMergeWithNoSharedValueIsLeftOut(unittest.TestCase):
    """A same-name merge is measured before it becomes a step. When its
    two sides share no value, the join is refused with the status
    no_value_overlap, as a link is. A normal merge still plans.

    CHANGED (2026-09-19, every U dataset needs a join). The dataset was
    left out with no_value_overlap. The key agent submits the join now,
    submit_join refuses it with no_value_overlap, and the plan names the
    dataset in no_join with that attempt. The plan is incomplete."""

    def run_case(self, disjoint: bool) -> dict:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        survey = build_same_name(Path(tmp.name), disjoint=disjoint)
        return run_prep(Path(tmp.name), survey,
                        survey / "SAM_2026_LFS_V01_M" / "Data" / "Stata",
                        SAME_NAME_ANSWER)["result"]

    def test_a_disjoint_merge_is_left_out_with_no_value_overlap(self):
        result = self.run_case(disjoint=True)
        self.assertEqual("hh.dta", result["master"])
        self.assertEqual([], result["steps"])
        self.assertEqual([], result["left_out"])
        self.assertEqual(1, len(result["no_join"]))
        gone = result["no_join"][0]
        self.assertEqual("persons.dta", gone["dataset"])
        self.assertEqual(key_agent.NO_JOIN, gone["status"])
        self.assertEqual({key_agent.NO_OVERLAP},
                         {a["status"] for a in gone["attempts"]})
        self.assertIn("the two sides share no value of the join columns",
                      gone["reason"])
        self.assertIn("0 distinct combination(s) are on both sides",
                      gone["reason"])
        # CHANGED (2026-10-29, a dataset with no join is left out): the
        # status was "incomplete", and the do-file line started "* NO
        # JOIN.". persons.dta is left out, and the master alone may run.
        self.assertEqual("planned", result["status"])
        text = Path(result["do_file"]).read_text()
        self.assertIn("* persons.dta is left out: it has no join to the "
                      "master, status no_join", text)
        self.assertIn("no_value_overlap", json.dumps(gone["attempts"]))
        self.assertNotIn("merge 1:m hhid", text)

    def test_a_normal_merge_still_plans(self):
        """The direction that must not block correct work."""
        result = self.run_case(disjoint=False)
        self.assertEqual([("merge", "persons.dta", ["hhid"], "1:m")],
                         [(s["operation"], s["input"], s["key"],
                           s["expected"]) for s in result["steps"]])
        self.assertEqual([], result["left_out"])


class TestTheChatCannotRestoreAMergeWithNoSharedValue(unittest.TestCase):
    """measure_plan applies the third measured block too. So the prep chat
    refuses a change that makes a merge match no row, before it asks for a
    yes, and the plan on disk stays as it was. At f9a7f2c the chat showed
    the panel and restored the disjoint merge. A change to a merge whose
    sides share values still reaches the typed yes."""

    def built(self, disjoint: bool) -> dict:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        survey = build_same_name(Path(tmp.name), disjoint=disjoint)
        return run_prep(Path(tmp.name), survey,
                        survey / "SAM_2026_LFS_V01_M" / "Data" / "Stata",
                        SAME_NAME_ANSWER)

    def change(self, built: dict, action: str) -> tuple[str, list]:
        asked = []

        def gate(title, lines, confirm):
            asked.append(title)
            return True

        with mock.patch.object(prep_tools.ui, "gate_confirm", gate), \
                redirect_stdout(io.StringIO()):
            answer = chat(built).set_assembly_step(
                action, "persons.dta", key=["hhid"], confirm=Keyboard("yes"))
        return answer, asked

    def test_restoring_a_disjoint_merge_is_refused_before_any_question(self):
        built = self.built(disjoint=True)
        plan_file = built["out"] / assembly.JSON_NAME
        before = plan_file.read_bytes()
        answer, asked = self.change(built, "restore")
        self.assertIn("refused: after that change a merge matches no row",
                      answer)
        self.assertIn("0 distinct values are on both sides", answer)
        self.assertIn("Nothing changed", answer)
        self.assertEqual([], asked)
        self.assertEqual(before, plan_file.read_bytes())
        self.assertNotIn("5001", answer)

    def test_a_merge_that_shares_values_still_reaches_the_yes(self):
        """The direction that must not block correct work: drop the normal
        merge, then restore it. Both changes reach the typed yes."""
        built = self.built(disjoint=False)
        dropped, asked = self.change(built, "drop")
        self.assertNotIn("refused", dropped)
        restored, asked_again = self.change(built, "restore")
        self.assertNotIn("refused", restored)
        self.assertEqual(["change the assembly plan"], asked)
        self.assertEqual(["change the assembly plan"], asked_again)


class TestAnEmptyUniverseReadsApartFromAMissingOne(unittest.TestCase):
    """The report's universe line and the reason agree. An empty list is
    an empty universe; no list at all is no universe. At f9a7f2c both
    read "no identification universe"."""

    def test_the_two_cases_read_apart(self):
        empty = {"dataset": "x.dta", "key": [],
                 "status": key_agent.NO_CANDIDATE, "universe": []}
        missing = {"dataset": "x.dta", "key": [],
                   "status": key_agent.NO_UNIVERSE}
        self.assertEqual(
            "The model submitted an empty identification universe.",
            key_agent.universe_lines(empty)[0])
        self.assertEqual("The model submitted no identification universe.",
                         key_agent.universe_lines(missing)[0])


# ---------------------------------------------------------------------------
# point 5: the period column comes from the universe role
# ---------------------------------------------------------------------------


def build_slices(root: Path, column: str, values, label: str) -> Path:
    """Two month slices of one person file, with one constant period
    column named ``column`` that holds ``values`` in the two slices."""
    survey = Path(root) / "PER_2026_LFS"
    stata = survey / "PER_2026_LFS_V01_M" / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    for word, value in zip(("january", "february"), values):
        rows = [{"hhid": hhid, "pid": pid, column: value, "age": 20 + pid}
                for hhid in range(1001, 1021) for pid in (1, 2)]
        pyreadstat.write_dta(pd.DataFrame(rows),
                             str(stata / f"persons_{word}.dta"),
                             column_labels={"hhid": "Household identifier",
                                            "pid": "Person line number",
                                            column: label,
                                            "age": "Age in years"})
    return survey


SLICES_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": f"persons_{word}.dta", "classification": f"labor {word}-only",
     "concepts": ["labor status", "household and person keys"],
     "note": f"The labor module for {word}."}
    for word in ("february", "january")]}


def slice_universe(column: str | None, role: str = kc.PERIOD) -> dict:
    rows = [("hhid", kc.HOUSEHOLD, "the label says household identifier"),
            ("pid", kc.PERSON_LINE, "the label says person line number")]
    if column:
        rows.append((column, role, "the label says the round of the survey"))
    return {f"persons_{word}.dta": fakes.universe_rows(rows)
            for word in ("january", "february")}


class TestThePeriodColumnComesFromTheUniverse(unittest.TestCase):
    """The append key takes the period column only when the master's
    universe gives it the role period and no block stops it. No word
    list chooses it."""

    def plan(self, column, values, label, universe) -> dict:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        survey = build_slices(Path(tmp.name), column, values, label)
        return run_prep(Path(tmp.name), survey,
                        survey / "PER_2026_LFS_V01_M" / "Data" / "Stata",
                        SLICES_ANSWER, universe=universe)

    def test_a_period_column_no_word_list_knows_is_added(self):
        """"ronda" is not in dataset_classification.PERIOD_NAMES. The
        model calls it the period, so the append key carries it."""
        built = self.plan("ronda", (1, 2), "Round of the survey",
                          slice_universe("ronda"))
        result = built["result"]
        self.assertEqual("ronda", result["shared_period_column"])
        self.assertEqual(["hhid", "pid", "ronda"], result["append_key"])

    def test_the_same_column_with_another_role_is_not_added(self):
        """month is in PERIOD_NAMES. The model calls it an interview
        number, so it is not the period of the append."""
        built = self.plan("month", (1, 2), "Month of the interview",
                          slice_universe("month", kc.INTERVIEW))
        self.assertEqual("", built["result"]["shared_period_column"])
        self.assertEqual(["hhid", "pid"], built["result"]["append_key"])

    def test_a_period_column_the_model_left_out_is_not_added(self):
        """month is in PERIOD_NAMES, and at e12fc20 the name alone put it
        in the append key. The model left it out of the universe."""
        built = self.plan("month", (1, 2), "Month of the interview",
                          slice_universe(None))
        self.assertEqual("", built["result"]["shared_period_column"])
        self.assertEqual(["hhid", "pid"], built["result"]["append_key"])

    def test_a_named_period_column_with_the_role_is_added(self):
        """The direction that must not block correct work."""
        built = self.plan("month", (1, 2), "Month of the interview",
                          slice_universe("month"))
        self.assertEqual("month", built["result"]["shared_period_column"])
        self.assertEqual(["hhid", "pid", "month"],
                         built["result"]["append_key"])

    def test_a_fractional_period_column_is_refused(self):
        built = self.plan("month", (1.5, 2.5), "Month of the interview",
                          slice_universe("month"))
        result = built["result"]
        self.assertEqual("", result["shared_period_column"])
        self.assertEqual(["hhid", "pid"], result["append_key"])
        master = next(k for k in result["keys"]
                      if k["dataset"] == result["master"])
        row = next(r for r in master["universe"] if r["variable"] == "month")
        self.assertEqual(kc.FRACTIONAL_BLOCK,
                         kc.decide("month", "", profile={
                             "numeric": True, "fractional_values": 1}).block)
        self.assertTrue(row["block"])

    def test_the_block_holds_on_the_values_even_without_the_row_block(self):
        """A record written by hand, or by an older step, may carry no
        block in its row. decide_column reads the values again, so the
        fractional block still holds."""
        built = self.plan("month", (1.5, 2.5), "Month of the interview",
                          slice_universe("month"))
        keys = json.loads(json.dumps(built["result"]["keys"]))
        for record in keys:
            for row in record["universe"]:
                row["block"] = ""
        records = dc.collect_facts(built["stata"])
        plan = assembly.build_plan(built["classification"], keys, records,
                                   built["reader"])
        self.assertEqual("", plan["shared_period_column"])
        self.assertEqual(["hhid", "pid"], plan["append_key"])
        # The same record with a person's decision on month lifts it.
        for record in keys:
            for row in record["universe"]:
                if row["variable"] == "month":
                    row["person_decision"] = kc.PERSON_DECISION
        plan = assembly.build_plan(built["classification"], keys, records,
                                   built["reader"])
        self.assertEqual("month", plan["shared_period_column"])


# ---------------------------------------------------------------------------
# point 6: the status words
# ---------------------------------------------------------------------------


class TestTheStatusWords(unittest.TestCase):

    def test_no_universe_says_the_model_submitted_none(self):
        said = assembly.no_key_reason({"dataset": "a.dta", "key": [],
                                       "status": key_agent.NO_UNIVERSE})
        self.assertEqual("the model submitted no identification universe "
                         "for it, and no rule filled in", said)

    def test_an_empty_universe_is_not_called_refused(self):
        said = assembly.no_key_reason({
            "dataset": "a.dta", "key": [], "universe": [],
            "refused_before_measurement": [],
            "status": key_agent.NO_CANDIDATE})
        self.assertIn("submitted an empty identification universe", said)
        self.assertNotIn("refused", said)

    def test_a_blocked_universe_still_says_refused(self):
        """The direction that keeps the old words where they are true."""
        said = assembly.no_key_reason({
            "dataset": "a.dta", "key": [],
            "universe": [{"variable": "wage", "block": "fractional values"}],
            "refused_before_measurement": [{"column": "wage"}],
            "status": key_agent.NO_CANDIDATE})
        self.assertIn("refused as a key column before anything was "
                      "measured", said)
        self.assertIn("wage", said)

    def test_the_plan_reason_and_the_do_file_name_the_master_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = lf.build_tha(Path(tmp))
            built = run_prep(Path(tmp), survey, lf.tha_stata_dir(survey),
                             lf.THA_ANSWER,
                             runner=lambda session: fakes.Boom())
            result = built["result"]
            self.assertIn("no key was found for the master lfs461.dta, "
                          "status no_universe_from_model: the model "
                          "submitted no identification universe for it",
                          result["reason"])
            text = Path(result["do_file"]).read_text()
            self.assertIn("* There is no plan: no key was found for the "
                          "master lfs461.dta, status no_universe_from_model",
                          text)


# ---------------------------------------------------------------------------
# point 7: the prep chat's tools read the universe and name the flags
# ---------------------------------------------------------------------------


class TestThePrepChatToolsReadTheUniverse(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.flagged = link_case(root / "flagged")
        cls.asm = run_prep(root / "asm", af.build(root / "asm"),
                           af.stata_dir(root / "asm" / af.SURVEY_NAME),
                           af.CLASSIFICATION_ANSWER)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_describe_datasets_shows_the_universe_role_and_the_flags(self):
        blob = json.loads(chat(self.flagged).describe_datasets())
        by = {(entry["dataset"], column["column"]): column
              for entry in blob for column in entry["columns_shown"]}
        code = by[(lf.LNK_CODES, "code")]
        self.assertEqual(kc.GEOGRAPHY, code["role"])
        self.assertTrue(code["in_the_identification_universe"])
        self.assertIn("the label says it is an amount of money",
                      " ".join(code["flags"]))
        self.assertIn("the scripted agent keeps it", code["key_agent_reason"])
        self.assertEqual(kc.HOUSEHOLD, by[(lf.LNK_PERSONS, "hhid")]["role"])
        self.assertEqual([], by[(lf.LNK_PERSONS, "hhid")]["flags"])
        title = by[(lf.LNK_CODES, "title")]
        self.assertEqual("", title["role"])
        self.assertFalse(title["in_the_identification_universe"])

    def test_the_counting_tools_name_the_flagged_columns(self):
        tools = chat(self.flagged)
        answers = {
            "measure_key": json.loads(tools.measure_key(lf.LNK_CODES,
                                                        ["code"])),
            "compare_columns": json.loads(tools.compare_columns(
                lf.LNK_PERSONS, lf.LNK_CODES, "code")),
            "measure_link": json.loads(tools.measure_link(
                lf.LNK_PERSONS, ["code"], lf.LNK_CODES, ["code"])),
        }
        for name, answer in answers.items():
            with self.subTest(tool=name):
                rows = answer["flagged_columns"]
                self.assertTrue(rows)
                for row in rows:
                    self.assertEqual("code", row["column"])
                    self.assertIn("amount of money", " ".join(row["flags"]))
                self.assertIn("A flag never stops a column",
                              answer["flag_note"])
        self.assertEqual({lf.LNK_PERSONS, lf.LNK_CODES},
                         {row["dataset"] for row in
                          answers["measure_link"]["flagged_columns"]})

    def test_a_key_with_no_flag_names_none(self):
        """The direction that must not block correct work."""
        answer = json.loads(chat(self.flagged).measure_key(
            lf.LNK_PERSONS, ["hhid", "pid"]))
        self.assertTrue(answer["unique"])
        self.assertNotIn("flagged_columns", answer)

    def test_explain_duplicates_names_the_sampling_unit_of_the_universe(self):
        """The careful universe of hh.dta holds hhid, psu, strata and the
        area type. The answer names psu as the sampling unit and ranks
        universe columns only: hh_size is not in the universe."""
        answer = json.loads(chat(self.asm).explain_duplicates(
            "hh.dta", ["strata"]))
        self.assertEqual("psu",
                         answer["where_they_sit"]["sampling_unit_column"])
        ranked = {row["column"] for row in
                  answer["columns_that_would_split_them"]}
        self.assertTrue(ranked)
        self.assertLessEqual(ranked, {"hhid", "psu", "region"})

    def test_explain_duplicates_still_reads_a_key_outside_the_universe(self):
        """The direction that must not block correct work: the chat may
        measure a column the model left out, and the answer still comes."""
        answer = json.loads(chat(self.asm).explain_duplicates(
            "persons_jan.dta", ["hhid", "age"]))
        self.assertIn("duplicates", answer)
        self.assertIn("age", [row["column"] for row in
                              answer["flagged_columns"]])

    def test_the_prompt_and_the_descriptions_claim_no_refusal_by_words(self):
        schemas = {tool["name"]: tool["description"]
                   for tool in prep_tools.tool_schemas()}
        for name in ("measure_key", "explain_duplicates"):
            self.assertNotIn("refused in code", schemas[name])
            self.assertIn("A flag never stops a column", schemas[name])
        self.assertIn(kc.describe_rule(prep_chat=True),
                      prep_tools.SYSTEM_NOTE)
        self.assertNotIn("SAMPLING AND HOUSEHOLD IDENTIFICATION COLUMNS "
                         "ONLY", prep_tools.SYSTEM_NOTE)


# ---------------------------------------------------------------------------
# point 8: the small text fixes
# ---------------------------------------------------------------------------


class TestTheSmallTextFixes(unittest.TestCase):

    def test_rule_b_names_a_lookup_of_another_kind(self):
        for text in (kc.describe_rule(), kc.describe_allowed()):
            self.assertIn("or in the primary key of a lookup of another "
                          "kind", text)

    def test_the_quantity_flag_says_values_once(self):
        profile = {"numeric": True, "fractional_values": 0, "distinct": 80,
                   "digit_widths": 4, "range_fill": 0.01, "round_share": 0.9}
        reasons = [flag.reason for flag in kc.flags("q7", "", profile=profile)
                   if flag.kind == kc.QUANTITY_FLAG]
        self.assertEqual(1, len(reasons))
        self.assertTrue(reasons[0].startswith(
            "the values read as a continuous quantity"), reasons[0])
        self.assertNotIn("the values say its values", reasons[0])


# ---------------------------------------------------------------------------
# point 9: no survey data value reaches a new text
# ---------------------------------------------------------------------------


def plant_markers(stata: Path) -> None:
    """Put the two sentinels in DATA cells of both files of a link case.

    persons.dta gets ``pay``, whole-number amounts whose largest one is
    424242, and ``remark``, a text column with "SENTINEL_LEAK" in one row.
    codes.dta gets a remark as well. The labels say nothing of either.
    """
    for name in (lf.LNK_PERSONS, lf.LNK_CODES):
        path = stata / name
        frame, meta = pyreadstat.read_dta(str(path))
        labels = dict(zip(meta.column_names, meta.column_labels))
        frame["remark"] = [f"r{i}" for i in range(len(frame))]
        frame.loc[1, "remark"] = lf.SENTINEL_TEXT
        labels["remark"] = "Interviewer remark"
        if name == lf.LNK_PERSONS:
            frame["pay"] = [1000 + 37 * i for i in range(len(frame))]
            frame.loc[2, "pay"] = lf.SENTINEL_NUMBER
            labels["pay"] = "Monthly pay (pesos)"
        pyreadstat.write_dta(frame, str(path), column_labels=labels)


class TestNoMarkerReachesANewText(unittest.TestCase):
    """The sentinels sit in data cells. None of them reaches a panel, the
    report, the do-file or a chat answer, whatever the flags say."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        universe = json.loads(json.dumps(tkf.LINK_UNIVERSE))
        # The model puts the amount in the universe, so its flags reach
        # the universe table, describe_datasets and explain_duplicates.
        universe[lf.LNK_PERSONS].append(
            {"variable": "pay", "role": kc.INTERVIEW,
             "reason": "a whole number per person"})
        survey = lf.build_link_blocks(root, "match", FLAGGED_LABEL)
        stata = lf.link_blocks_stata_dir(survey)
        plant_markers(stata)
        cls.panels = Panels(True)
        cls.built = run_prep(root, survey, stata, lf.LNK_ANSWER,
                             universe=universe, confirm=cls.panels,
                             ask=lambda prompt: "1 3", stata_script={})
        tools = chat(cls.built)
        parts = [cls.panels.text(), cls.built["printed"],
                 (cls.built["out"] / assembly.MD_NAME).read_text(),
                 (cls.built["out"] / assembly.JSON_NAME).read_text(),
                 (cls.built["out"] / assembly.DO_NAME).read_text()]
        parts.append(gated_panel(
            lambda: tools.set_merge_keep(1, "1 3", confirm=Keyboard())))
        parts.append(gated_panel(
            lambda: tools.write_assembly_do(confirm=Keyboard())))
        parts.append(gated_panel(lambda: tools.set_assembly_step(
            "set_key", lf.LNK_CODES, ["code"], confirm=Keyboard())))
        with mock.patch.object(prep_tools.PrepTools, "_stata_exe",
                               return_value="/stand-in/stata"):
            parts.append(gated_panel(
                lambda: tools.run_assembly_do(confirm=Keyboard())))
        parts += [tools.describe_datasets(), tools.read_assembly_plan(),
                  tools.measure_key(lf.LNK_PERSONS, ["hhid", "pay"]),
                  tools.explain_duplicates(lf.LNK_PERSONS, ["hhid"]),
                  tools.explain_duplicates(lf.LNK_PERSONS, ["pay"]),
                  tools.compare_columns(lf.LNK_PERSONS, lf.LNK_CODES, "code"),
                  tools.measure_link(lf.LNK_PERSONS, ["code"], lf.LNK_CODES,
                                     ["code"])]
        cls.text = "\n".join(parts)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_new_texts_are_there(self):
        """The guard: the texts under test hold the flags, the path and
        the universe, so the grep below reads the new texts."""
        self.assertIn(assembly.FLAGS_HEAD, self.text)
        self.assertIn("## Keys", self.text)
        self.assertIn("Path:", self.text)
        self.assertIn("pay", self.text)
        self.assertIn("the label says it is an amount of money", self.text)

    def test_the_markers_are_in_the_data(self):
        """The guard: the grep is not blind."""
        frame, _ = pyreadstat.read_dta(str(self.built["stata"]
                                           / lf.LNK_PERSONS))
        self.assertEqual(lf.SENTINEL_NUMBER, int(frame["pay"].max()))
        self.assertIn(lf.SENTINEL_TEXT, set(frame["remark"]))

    def test_no_marker_reaches_any_text(self):
        """This test passes at e12fc20 too, where the texts held no flag
        line, no key section and no universe role. The guard
        test_the_new_texts_are_there fails there, so the grep here reads
        the new texts."""
        self.assertNotIn(lf.SENTINEL_TEXT, self.text)
        self.assertNotIn(str(lf.SENTINEL_NUMBER), self.text)


# ---------------------------------------------------------------------------
# point 9: the THA fixture end to end in real Stata
# ---------------------------------------------------------------------------


@needs_stata
class TestTheThaFixtureInRealStata(unittest.TestCase):
    """One whole run in real Stata: the check run, the keep rule, the
    final run and the save. The panel and the report section of
    lfs461.dta are the ones this change writes."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        survey = lf.build_tha(root)
        cls.panels = Panels(True)
        cls.built = run_prep(root, survey, lf.tha_stata_dir(survey),
                             lf.THA_ANSWER, confirm=cls.panels,
                             ask=lambda prompt: "1 2 3", real_stata=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_stata_saves_the_assembled_dataset(self):
        """A guard: the run reaches the save in real Stata."""
        result = self.built["result"]
        self.assertEqual("assembled", result["status"])
        self.assertTrue(Path(result["saved"]).is_file())
        self.assertEqual(2, len(self.panels.shown))

    def test_the_report_section_of_the_master(self):
        text = (self.built["out"] / assembly.MD_NAME).read_text()
        start = text.index(f"### `{lf.THA_MASTER_FILE}`")
        section = text[start:text.find("\n### ", start + 1)]
        self.assertIn("- Key: `ea hhno mem_no`, status "
                      "`unique_primary_key_found`.", section)
        self.assertIn("- Flagged key columns: none.", section)
        self.assertIn("| ea | sampling unit |", section)
        self.assertIn("Test plan:", section)
        self.assertIn("submit_key ea hhno mem_no. Reason: ", section)


if __name__ == "__main__":
    unittest.main()
