"""wage_no_compen from earnings bands (build B4b, item 17).

Added (2026-10-01, B4b item 17). The owner approved the B4b spec on
2026-10-01: "yes approve". Owner, 2026-10-01 (section 7, question 7): "Ok if
no exact amount then lets impute the wage_no_compen using the midpoint, for
the top band, just use the minimum". SPEC.md item 17: "wage_no_compen from
earnings bands: the midpoint, and the lower bound of the open top band; 0
for non-paid workers; unitwage takes the period of the band question. A
closed operation that code runs (as in B2, E1)."

Every band, code, label and value in here is invented. The run tests use
the invented survey of test_approved_columns.JobRunCase with two more
invented columns, and one scripted runner answers every session, so no
model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import approved_columns  # noqa: E402
import card_conversation  # noqa: E402
import constructions  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
import test_approved_columns as tac  # noqa: E402
from test_schema_catalog import base, source, wage_brackets  # noqa: E402

NAN = float("nan")
# The invented bands: 0 to 1,000, 1,000 to 2,000, and 2,000 and over.
BANDS = [{"source_codes": [1], "lower": 0, "upper": 1000},
         {"source_codes": [2], "lower": 1000, "upper": 2000},
         {"source_codes": [3], "lower": 2000, "upper": None}]
DOMAIN = {"currency": "TST", "monetary_scale": "Units",
          "amount_reference_unit": "Monthly", "paired_unit_variable": "unitwage",
          "job": "primary", "reference_family": "seven_day",
          "keep_valid_exact_amounts": True,
          "included_component_source_ids": ["wband"],
          "excluded_components_reason": "The invented survey has one band question."}


def band_proposal(column="wband", bands=None):
    """An invented wage_no_compen proposal from earnings bands."""
    proposal = base("wage_no_compen")
    proposal["sources"] = [source(column)]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": column,
                             "page": None, "quote": None}]
    proposal["domain"] = {**DOMAIN, "included_component_source_ids": [column]}
    proposal["construction"] = {
        "strategy": "imputation", "operation": "band_midpoint", "source_id": column,
        "bands": copy.deepcopy(BANDS if bands is None else bands),
        "evidence_refs": ["e1"],
        "explanation": "The invented survey prints earnings bands only.",
    }
    return proposal


class TheValueTests(unittest.TestCase):
    """constructions.band_value, one row at a time."""

    def test_the_values(self):
        self.assertEqual((500.0, False), constructions.band_value(1, BANDS, 1))
        self.assertEqual((1500.0, False), constructions.band_value(2.0, BANDS, 1))
        # The open top band gives its lower bound.
        self.assertEqual((2000.0, False), constructions.band_value(3, BANDS, 3))
        # A non-paid worker (empstat 2) gets 0, also with a blank band code.
        self.assertEqual((0.0, False), constructions.band_value(2, BANDS, 2))
        self.assertEqual((0.0, False), constructions.band_value(None, BANDS, 2))
        # A blank and a declared missing code stay missing.
        self.assertEqual((None, False), constructions.band_value(None, BANDS, 1))
        self.assertEqual((None, False), constructions.band_value(NAN, BANDS, 1))
        self.assertEqual((None, False), constructions.band_value(9, BANDS, 1, [9]))
        # The other direction: a code in no band is counted.
        self.assertEqual((None, True), constructions.band_value(7, BANDS, 1))
        self.assertEqual((None, True), constructions.band_value("1", BANDS, 1))


class TheBandCheckTests(unittest.TestCase):
    """The four problems of a band list stop the operation and give a
    repairable refusal (CHECKER K1)."""

    CASES = (
        ("two_bands", [{"source_codes": [1], "lower": 0, "upper": 10},
                       {"source_codes": [1.0, 2], "lower": 10, "upper": 20}],
         "A band code of wband is in two bands", "A band code is in two bands"),
        ("reversed", [{"source_codes": [1], "lower": 10, "upper": 5}],
         "A band of wband has its upper bound below its lower bound",
         "A band has its upper bound below its lower bound"),
        ("two_open", [{"source_codes": [1], "lower": 10, "upper": None},
                      {"source_codes": [2], "lower": 20, "upper": None}],
         "The bands of wband have more than one open top band",
         "The bands have more than one open top band"),
        ("open_not_top", [{"source_codes": [1], "lower": 0, "upper": 100},
                          {"source_codes": [2], "lower": 50, "upper": None}],
         "The open band of wband is not the top band",
         "The open band is not the top band"),
    )

    def test_each_problem_stops(self):
        approved = {"empstat": [1, 1]}
        for kind, bands, error, refusal in self.CASES:
            with self.subTest(kind=kind):
                proposal = band_proposal(bands=bands)
                with self.assertRaisesRegex(constructions.OperationError, error):
                    constructions.row_function(proposal, {"wband": [1, 2]},
                                               approved_columns=approved)
                with self.assertRaises(catalog.ProposalReferenceError) as caught:
                    catalog.validate_proposal(proposal, available_columns={"wband"})
                self.assertIn(refusal, str(caught.exception))
                self.assertTrue(all(location.startswith("/construction/bands/")
                                    for location in caught.exception.locations))

    def test_good_bands_pass(self):
        catalog.validate_proposal(band_proposal(), available_columns={"wband"})
        # A closed band that ends where the open band starts is the top band.
        self.assertIsNone(catalog.band_problem(BANDS))

    def test_the_approved_empstat_is_needed(self):
        with self.assertRaisesRegex(constructions.OperationError,
                                    "The approved empstat column is unavailable"):
            constructions.row_function(band_proposal(), {"wband": [1]},
                                       approved_columns={"lstatus": [1]})


class TheSchemaTests(unittest.TestCase):

    def test_a_band_proposal_validates(self):
        # CHECKER K1: on 8d8bdc8 the same proposal raised KeyError 'intervals'.
        catalog.validate_proposal(band_proposal(), available_columns={"wband"})

    def test_unitwage_refuses_the_shape(self):
        proposal = band_proposal()
        proposal["variable"] = "unitwage"
        proposal["domain"] = None
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(proposal, available_columns={"wband"})

    def test_an_interval_imputation_still_runs_the_interval_block(self):
        proposal = wage_brackets()
        proposal["construction"]["intervals"].append(
            {"source_code": 1, "lower": 200, "upper": 300, "evidence_refs": ["e1"]})
        with self.assertRaisesRegex(catalog.ProposalReferenceError,
                                    "Duplicate interval code"):
            catalog.validate_proposal(proposal)

    def test_the_registry_and_the_policies(self):
        operation = catalog.OPERATIONS["band_midpoint"]
        # CHANGED (2026-11-12, section 10): wage_no_compen_2 has the
        # operation too, as its primary counterpart. Its approved input is
        # empstat_2, the status of the second job.
        self.assertEqual(("imputation", ("wage_no_compen", "wage_no_compen_2"), False),
                         (operation.strategy, operation.variables, operation.code_only))
        self.assertEqual(("empstat",),
                         catalog.operation_inputs("band_midpoint", "wage_no_compen"))
        self.assertEqual(("empstat_2",),
                         catalog.operation_inputs("band_midpoint", "wage_no_compen_2"))
        # CHANGED (2026-10-05, the minimum ages from the data): the registry
        # also holds the code-only operation data_minimum, which reads the
        # approved age. Owner, 2026-10-05: "Use the data minimum". The
        # assertion held {"band_midpoint": ("empstat",)}. The entry of
        # band_midpoint does not change.
        self.assertEqual({"band_midpoint": ("empstat",), "data_minimum": ("age",)},
                         catalog.OPERATION_INPUTS)
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        # CHANGED (2026-10-08, the arithmetic operation): the policy of
        # wage_no_compen also lists the model operation arithmetic, after
        # band_midpoint in registry order; the assertion held
        # ["band_midpoint"]. The entry of band_midpoint does not change.
        # Owner, 2026-10-08: "We should expouse artihmetic operations for the
        # variables involving numbers, like wage".
        self.assertEqual(["band_midpoint", "arithmetic"],
                         policies["wage_no_compen"]["operations"])
        rule = next(item for item in policies["wage_no_compen"]["requirements"]
                    if item["id"] == "band_midpoint")
        self.assertEqual("User decision", rule["source_heading"])
        period = next(item for item in policies["unitwage"]["requirements"]
                      if item["id"] == "band_period")
        self.assertEqual("User decision", period["source_heading"])
        self.assertNotIn("operations", policies["unitwage"])


class TheInputTests(unittest.TestCase):
    """The approved empstat is an input of the operation (decision B4b-D7)."""

    def test_the_code_inputs(self):
        self.assertEqual(["empstat"], approved_columns.code_inputs(
            "wage_no_compen", band_proposal()))
        # The other direction: a copy of an exact amount reads no input.
        exact = base("wage_no_compen")
        self.assertEqual([], approved_columns.code_inputs("wage_no_compen", exact))
        self.assertEqual([], approved_columns.code_inputs("wage_no_compen", None))

    def test_the_store_names_empstat_when_it_has_no_approval(self):
        store = approved_columns.ApprovedColumns()
        self.assertEqual(["lstatus", "empstat"],
                         store.missing("wage_no_compen", band_proposal()))
        self.assertEqual(["lstatus"], store.missing("wage_no_compen", base("wage_no_compen")))

    def test_the_executor_gives_the_values(self):
        before = {"wband": [1, 2, 3, None, 9, 7]}
        proposal = band_proposal()
        proposal["sources"][0]["missing_codes"] = [9]
        execution = executor.execute_variable(
            proposal, before, column_types={"wband": "numeric"},
            approved_columns={"empstat": [1, 1, 1, 2, 1, 1],
                              "lstatus": [1, 1, 1, 1, 1, 1]})
        self.assertEqual([500.0, 1500.0, 2000.0, 0.0, None, None],
                         execution.result.after["wage_no_compen"])
        self.assertEqual(1, execution.display["unmapped_rows"])


class TheLogicTests(unittest.TestCase):

    def test_the_logic_line(self):
        self.assertEqual(
            "band_midpoint: the midpoint of each band of wband, the lower bound of "
            "the open top band, and 0 where empstat is 2 (non-paid)",
            proposal_review._operation_line(band_proposal()["construction"],
                                            "wage_no_compen"))

    def test_the_prompt_holds_the_paragraph(self):
        text = " ".join(section_session.FILL_PROMPT.read_text(encoding="utf-8").split())
        self.assertIn("wage_no_compen: keep a valid exact cash amount. When the survey "
                      "has only earnings bands and no exact amount, use the operation "
                      "`band_midpoint`.", text)
        self.assertIn("unitwage then takes the period of the band question: a fixed "
                      "value, with that question as evidence.", text)


# The page and the policy statement of each band rule, and the commit that
# each page was pinned to before landing step L2 of B4b.
BAND_PAGES = {
    "wage_no_compen": ("LAB/VAR-wage_no_compen.md", "band_midpoint",
                       "3e7c3da6d2e8f9a58bc14f48bad82fd532afbfc2"),
    "unitwage": ("LAB/VAR-unitwage.md", "band_period",
                 "b01a19839ebaf2536302f80a61e8eca653316109"),
}


def flat(text):
    return " ".join(text.split())


def band_statement(variable):
    policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
    return next(item["statement"] for item in policies[variable]["requirements"]
                if item["id"] == BAND_PAGES[variable][1])


def band_sections(variable, page_bytes):
    """The guidance sections that the contract of ``variable`` gets from
    this page. Landing step L2 pins the page to the landing commit, and
    load_guidance then reads the page with git show. Here git show gives
    page_bytes, so the sections are the ones that the pin gives."""
    sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
    with mock.patch.object(catalog.subprocess, "check_output",
                           return_value=page_bytes):
        _metadata, sections, _provenance = catalog.load_guidance(variable, sources)
    return sections


def holds_the_band_rule(variable, sections):
    return flat(band_statement(variable)) in flat(sections.get("Construction notes", ""))


class ThePageTests(unittest.TestCase):
    """The wage_no_compen and unitwage pages and their contracts say the same
    as the band rules.

    Added (2026-10-01, B4b item 17, verifier round 2). The build brief says:
    "A change to a policy statement changes the VAR page text in the same
    build, so that each page and its contract stay the same (the owner's VAR
    audit rule)". SPEC.md item 17: "wage_no_compen from earnings bands: the
    midpoint, and the lower bound of the open top band; 0 for non-paid
    workers; unitwage takes the period of the band question"."""

    def test_the_pages_hold_the_rules(self):
        for variable, (path, _rule, _pin) in BAND_PAGES.items():
            with self.subTest(variable=variable):
                page = (catalog.ROOT / path).read_text(encoding="utf-8")
                self.assertTrue(holds_the_band_rule(
                    variable, band_sections(variable, page.encode("utf-8"))))
                self.assertIn("| 2026-10-01 | 0.3 | Earnings bands:", page)
        # The rest of each page stays.
        wage = (catalog.ROOT / BAND_PAGES["wage_no_compen"][0]).read_text(encoding="utf-8")
        unit = (catalog.ROOT / BAND_PAGES["unitwage"][0]).read_text(encoding="utf-8")
        for page, kept in (
                (wage, "Set `wage_no_compen` to zero for non-paid employees "
                       "(`empstat = 2`)."),
                (wage, "gen double wage_no_compen = ."),
                (unit, "Use the period attached to the amount question, or the fixed "
                       "period stated in that question."),
                (unit, "gen byte unitwage = .")):
            with self.subTest(kept=kept):
                self.assertIn(kept, page)

    def test_the_pinned_pages_do_not_hold_the_rules(self):
        # The other direction: the page of each pin before L2 (the page that
        # the contract reads until landing step L2) fails the check.
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        for variable, (_path, _rule, pin) in BAND_PAGES.items():
            with self.subTest(variable=variable):
                old = subprocess.check_output(
                    ["git", "show", pin + ":" + sources["files"][variable]],
                    cwd=catalog.REPO)
                self.assertFalse(holds_the_band_rule(variable,
                                                     band_sections(variable, old)))
                self.assertNotIn(b"| 2026-10-01 | 0.3 |", old)

    def test_the_contracts_after_the_pin_say_the_same(self):
        # The contracts that the build gives when L2 pins the pages.
        import csv  # noqa: PLC0415
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        for variable, (path, rule, _pin) in BAND_PAGES.items():
            with self.subTest(variable=variable):
                with (catalog.ROOT / "construction-strategies.csv").open() as stream:
                    row = next(item for item in csv.DictReader(stream)
                               if item["gld_variable"] == variable)
                with mock.patch.object(catalog.subprocess, "check_output",
                                       return_value=(catalog.ROOT / path).read_bytes()):
                    metadata, sections, provenance = catalog.load_guidance(
                        variable, sources)
                contract, _output = catalog.build_pair(
                    variable, policies[variable], metadata, sections, provenance, row)
                knowledge = contract["x-gld"]
                self.assertTrue(holds_the_band_rule(variable, knowledge["guidance"]))
                requirement = next(item for item in knowledge["semantic_requirements"]
                                   if item["id"] == rule)
                self.assertIn(flat(requirement["statement"]),
                              flat(knowledge["guidance"]["Construction notes"]))


WAGE_COLUMNS = {"emp": [1, 1, 1, 1], "wband": [1, 2, 2, 3]}


def run_band(opening):
    """The model's band proposal in the run, with the printed band question
    of the invented labor form as its questionnaire evidence."""
    document = opening["shared_payload"]["questionnaires"]["documents"][0]["id"]
    proposal = band_proposal()
    proposal["evidence"].append({"id": "e2", "kind": "questionnaire",
                                 "reference": f"{document}:W1", "page": 1,
                                 "quote": None})
    proposal["questions"] = [{
        "id": "W1", "document_id": document, "printed_id": "W1", "page": 1,
        "text_en": "What was your monthly earnings band?",
        "wording": "original_english", "response_type": "single_choice",
        "options": [{"code": 1, "text_en": "Below 1,000"},
                    {"code": 2, "text_en": "1,000 to 1,999"},
                    {"code": 3, "text_en": "2,000 and over"}],
        "universe": "Employed people", "routing": None,
        "applies_if": {"always": True}, "reference_period": "Last month",
        "evidence_refs": ["e2"]}]
    proposal["bindings"] = [{
        "question_id": "W1", "status": "matched", "source_ids": ["wband"],
        "code_map": [{"question_code": code, "source_id": "wband",
                      "stored_codes": [code]} for code in (1, 2, 3)],
        "explanation": "The invented column stores the printed bands."}]
    return proposal


def run_unit(opening):
    """The fixed unitwage of the band question: 5 (monthly)."""
    proposal = run_band(opening)
    proposal["variable"] = "unitwage"
    proposal["sources"] = []
    proposal["bindings"] = []
    proposal["evidence"] = [proposal["evidence"][1]]
    proposal["domain"] = {"paired_amount_variable": "wage_no_compen",
                          "period_evidence_refs": ["e2"],
                          "missing_when_amount_missing": True}
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": 5,
        "context_basis": "The band question W1 prints a monthly amount.",
        "evidence_refs": ["e2"], "explanation": "The band question is monthly.",
    }
    return proposal


class WageRunCase(tac.JobRunCase):
    """The invented job survey with an empstat column and a band column. It
    holds no test."""

    def setUp(self):
        columns = {**tac.COLUMNS, **WAGE_COLUMNS}
        labels = {1: "Below 1,000", 2: "1,000 to 1,999", 3: "2,000 and over"}
        self.case = rf.payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns=columns,
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement",
                          "hours": "Hours worked last week",
                          "firm_lo": "Firm size, lower bound",
                          "firm_hi": "Firm size, upper bound",
                          "emp": "Status in employment",
                          "wband": "Monthly earnings band"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"},
                                "wband": labels})
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / rf.payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")

    def wage_script(self):
        script = self.script(
            empstat=lambda _opening: tac.job_copy("empstat", "emp"),
            wage_no_compen=run_band, unitwage=run_unit)
        script.find_columns.update({"empstat": ["emp"], "wage_no_compen": ["wband"],
                                    "unitwage": ["wband"]})
        return script

    def card_text(self, lines, variable):
        start = max(index for index, line in enumerate(lines)
                    if line.endswith(f" - {variable}"))
        end = next(index for index, line in enumerate(lines)
                   if index > start and line.startswith(f"{variable} >"))
        return "\n".join(lines[start:end])


class TheWageRunTests(WageRunCase):

    def test_the_band_card_and_the_unit_card(self):
        script = self.wage_script()
        answers = tac.run_answers(empstat=["a"], wage_no_compen=["a"], unitwage=["a"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held, text)
        card = self.card_text(lines, "wage_no_compen")
        flat = " ".join(card.split())
        self.assertIn("band_midpoint: the midpoint of each band of wband, the lower "
                      "bound of the open top band, and 0 where empstat is 2 "
                      "(non-paid)", flat)
        self.assertRegex(card, r'1 "Below 1,000" +0 to 1,000 +-> 500')
        self.assertRegex(card, r'2 "1,000 to 1,999" +1,000 to 2,000 +-> 1,500')
        self.assertRegex(card, r'3 "2,000 and over" +2,000 and over +-> 2,000')
        self.assertIn("wage_no_compen approved", text)
        # The approved empstat is an input of the result.
        result = self.record("wage_no_compen", proposal_review.RESULT_RECORD)
        self.assertIn("empstat", result["approved_inputs"])
        # The unitwage card passes the pair check.
        self.assertEqual("pass", self.finding("unitwage", "wage_unit_pair")["status"])
        self.assertIn("unitwage approved", text)

    def test_a_skipped_empstat_makes_the_wage_card_wait(self):
        # The other direction: with no approved empstat, the wage card waits
        # for empstat after the fill, and [s] on it gives the same card
        # (rule C6, CHECKER K2).
        # CHANGED (2026-10-20, the waiting cards): [s] on the waiting card
        # opens the talk in question mode, so an empty line ends the talk
        # before [k]. The agent's change request gets the plain line
        # WAITS_NO_CHANGE, and no change session and no second fill start.
        # The test asserted the note question, no request after the fill and
        # two wage_no_compen cards (the note wrote the same card again). Now
        # one question request follows the fill, and the card shows once.
        # Owner, 2026-10-20, issue 4 option A: "Yes do this".
        # CHANGED (2026-10-27, the card agent): the scripted agent answers
        # NOTE in text, because a change can run on a waiting card now. The
        # line WAITS_NO_CHANGE and question mode are gone, so the test
        # asserts the wait in the opening and no revision line. It asserted
        # WAITS_NO_CHANGE, the mode "question" and no change session. The
        # card shows once and keeps its origin, as before. Owner,
        # 2026-10-26: "Yes please" (one session).
        script = self.wage_script()
        script.talk_with = lambda opening, first: []
        answers = tac.run_answers(empstat=["k"],
                                  wage_no_compen=["s", tac.NOTE, "", "k"],
                                  unitwage=["k"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held, text)
        task = self.record("wage_no_compen", "task.json")
        self.assertEqual(("waits_for", "empstat"), (task["origin"], task["waits_for"]))
        self.assertIn("waits for empstat", text)
        self.assertNotIn(proposal_review._NOTE_PROMPT, text)
        self.assertNotIn(card_conversation.REVISED, text)
        # The WAGE find, one WAGE fill, then one question of the talk.
        wage = [item for item in script.sessions if item.get("section") == "WAGE"]
        self.assertEqual(["section_find_task", "section_fill_task",
                          "card_conversation_task"],
                         [item["kind"] for item in wage])
        self.assertEqual(1, wage[1]["requests"])
        self.assertNotIn("mode", wage[2]["opening"])
        self.assertEqual(["empstat"], wage[2]["opening"]["waits_for"]["parents"])
        self.assertIs(wage[2], script.sessions[-1])
        self.assertEqual(1, tac.boxes(lines).count("wage_no_compen"))


if __name__ == "__main__":
    unittest.main()
