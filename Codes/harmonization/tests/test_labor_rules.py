"""nlfreason, potential_lf and underemployment run in JOB (build D2a).

Owner, 2026-10-04: "1 2 6 7. Potential_lf shoud just be seeking but not
available or those not seeking but available. Underemployment should
basically be a question among the employed, who still want to work more
work. Nlfreason i think we talked about that. I think pretty much they are
all important". For nlfreason, owner, 2026-09-30: "start with why not
available to work, if those people who are available to work are not
looking for work, then we go and see what their reason was".

Each rule is tested in both directions on invented rows, with each code
written by hand in labor_fixtures: the people who get each code, and the
people who get no code (outside the universe, below the labor age, or with
a blank part). The checks are tested in both directions too: a correct
result passes, and a wrong result is found. Every column, code, label and
value is invented.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import checker_layer  # noqa: E402
import labor_fixtures as lf  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
from test_category_routes import RouteCase  # noqa: E402
from test_checker_layer import context  # noqa: E402
from test_schema_catalog import base  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402
from test_variable_card import pointer, write_json  # noqa: E402

LABOR = ("nlfreason", "potential_lf", "underemployment")
ROWS = {"potential_lf": lf.potential_lf_rows, "underemployment": lf.underemployment_rows,
        "nlfreason": lf.nlfreason_rows}


def execute(proposal, rows):
    """The executor with the approved lstatus, age and minlaborage of the
    run (schema_catalog.NEEDS), as the run gives them."""
    columns, approved, _expected = rows
    wanted = catalog.NEEDS[proposal["variable"]]
    dependencies = {name: approved[name] for name in proposal["dependencies"]}
    return executor.execute_variable(
        proposal, columns, column_types=lf.TYPES,
        dependency_columns=dependencies,
        dependency_revisions={name: "d" * 64 for name in dependencies},
        approved_columns={name: approved[name] for name in wanted
                          if name not in dependencies})


def check(variable, proposal, columns, approved, values):
    """The checker on a result, with the approved columns as the run gives
    them (trusted names in the context)."""
    after = {**columns, **approved, variable: list(values)}
    report = checker_layer.check_result(
        variable, dict(columns), after, proposal=proposal,
        context=context(len(values), approved_columns=sorted(approved)))
    return {item["check"]: item for item in report["findings"]}


class TheAgentTests(unittest.TestCase):
    """The three variables are in JOB, with the approved lstatus as parent."""

    def test_job_holds_the_three_after_lstatus(self):
        self.assertEqual(("nlfreason", "potential_lf", "underemployment"),
                         catalog.agent_variables("JOB")[-3:])
        order = [name for agent in catalog.AGENTS for name in agent.variables]
        for variable in LABOR:
            with self.subTest(variable=variable):
                self.assertEqual("JOB", catalog.agent_of(variable))
                self.assertGreater(order.index(variable), order.index("lstatus"))
                self.assertIn("lstatus", catalog.NEEDS[variable])
                self.assertIn(variable, catalog.ROUTE_VARIABLES)
        # The template lines of potential_lf and underemployment read age and
        # minlaborage, so those are parents too; nlfreason reads lstatus only.
        self.assertEqual(("age", "minlaborage", "lstatus"), catalog.NEEDS["potential_lf"])
        self.assertEqual(("age", "minlaborage", "lstatus"),
                         catalog.NEEDS["underemployment"])
        self.assertEqual(("lstatus",), catalog.NEEDS["nlfreason"])
        self.assertEqual({}, catalog.WAITING)

    def test_a_skipped_lstatus_makes_the_three_wait(self):
        store = approved_columns.ApprovedColumns()
        for variable in LABOR:
            with self.subTest(variable=variable):
                self.assertIn("lstatus", store.missing(variable))
        # The other direction: with the three parents approved, nothing waits.
        identity = {"survey_id": "S", "input_revision": {}, "shared_payload_sha256":
                    "a" * 64, "result_revision": "b" * 64,
                    "approval_scope": runtime.COMPLETE_APPROVAL_SCOPE}
        for name in ("age", "minlaborage", "lstatus"):
            store.add(name, [1], identity)
        for variable in LABOR:
            self.assertEqual([], store.missing(variable))

    def test_the_routes_run_and_the_fill_may_propose_them(self):
        self.assertEqual(list(LABOR), section_session.route_variables(list(LABOR)))


class TheContractTests(unittest.TestCase):
    """The rules are User decision statements with the owner's words."""

    def requirements(self, variable):
        contract = json.loads((catalog.ROOT / "contract schema"
                               / f"contract_{variable}.json").read_text())
        return {item["id"]: item for item in contract["x-gld"]["semantic_requirements"]}

    def test_each_rule_is_a_user_decision_with_the_owner_words(self):
        for variable, rule, words in (
                ("potential_lf", "search_xor_availability",
                 "Potential_lf shoud just be seeking but not available"),
                ("underemployment", "wish_alone",
                 "who still want to work more work"),
                ("nlfreason", "availability_first",
                 "start with why not available to work"),
                ("hsize", "count_by_code", "1 2 6 7")):
            with self.subTest(variable=variable):
                item = self.requirements(variable)[rule]
                self.assertEqual("User decision", item["source_heading"])
                self.assertIn(words, item["statement"])

    def test_the_owner_rule_replaces_the_old_availability_rule(self):
        requirements = self.requirements("underemployment")
        self.assertNotIn("desire_and_availability", requirements)
        self.assertIn("Availability is not required",
                      requirements["wish_alone"]["statement"])
        reasons = self.requirements("nlfreason")
        self.assertNotIn("reason_precedence", reasons)
        self.assertIn("eq null", reasons["availability_first"]["statement"])


class TheRuleTests(unittest.TestCase):
    """Each rule on invented rows, each code by hand (labor_fixtures)."""

    def test_potential_lf_gives_the_hand_codes(self):
        rows = lf.potential_lf_rows()
        values = execute(lf.potential_lf_routes(), rows).result.after["potential_lf"]
        self.assertEqual(rows[2], values)
        # Both directions: the two kinds of 1, both kinds of 0, and no code
        # for a blank part, for the people outside lstatus 3 and for the
        # people below the labor age.
        self.assertEqual([1, 1, 0, 0], values[:4])
        self.assertEqual([None] * 7, values[4:])

    def test_potential_lf_with_the_scope_on_the_approved_lstatus(self):
        rows = lf.potential_lf_rows()
        result = execute(lf.potential_lf_routes(scope=lf.OUTSIDE), rows)
        self.assertEqual(rows[2], result.result.after["potential_lf"])
        # Rows 7 and 8 have lstatus 1 and 2, row 9 a blank lstatus.
        self.assertEqual(3, result.display["out_of_scope_rows"])

    def test_underemployment_needs_the_wish_only(self):
        rows = lf.underemployment_rows()
        values = execute(lf.underemployment_routes(), rows).result.after["underemployment"]
        self.assertEqual(rows[2], values)
        # Row 0 wants more hours and cannot start them: 1 (owner's rule).
        self.assertEqual(1, values[0])
        self.assertEqual(0, values[2])
        self.assertEqual([None] * 5, values[3:])

    def test_underemployment_with_two_wish_questions(self):
        rows = lf.underemployment_rows()
        values = execute(lf.underemployment_routes(other_job=True),
                         rows).result.after["underemployment"]
        # U1 = Yes is enough; U1 = No and U3 = No give 0.
        self.assertEqual([1, 1, 0, None, None, None, None, None], values)

    def test_nlfreason_takes_the_availability_reason_first(self):
        rows = lf.nlfreason_rows()
        values = execute(lf.nlfreason_routes(), rows).result.after["nlfreason"]
        self.assertEqual(rows[2], values)
        # Row 1 has both reasons: the availability reason (4) wins.
        self.assertEqual(4, values[1])
        # Rows 2 to 4 were available: the reason for no job search.
        self.assertEqual([2, 5, 5], values[2:5])

    def test_the_search_first_order_gives_another_code(self):
        # The other direction: a proposal against the rule gives the search
        # reason (1, studying) to the person with both reasons. The route
        # order decides, so the card shows the order and the rule line.
        rows = lf.nlfreason_rows()
        values = execute(lf.nlfreason_routes(search_first=True),
                         rows).result.after["nlfreason"]
        self.assertEqual(1, values[1])
        self.assertNotEqual(rows[2], values)

    def test_the_template_lines_clear_the_people_outside_the_universe(self):
        # A proposal with no scope still gives no code outside lstatus 3:
        # the template line `replace potential_lf = . if lstatus != 3`.
        columns, approved, _expected = lf.potential_lf_rows()
        proposal = lf.potential_lf_routes()
        result = executor.execute_variable(proposal, columns, column_types=lf.TYPES,
                                           approved_columns=approved)
        self.assertIsNone(result.result.after["potential_lf"][7])
        # The other direction: with the template lines pending (no approved
        # lstatus), the employed person keeps the code of the route.
        pending = executor.execute_variable(proposal, columns, column_types=lf.TYPES)
        self.assertEqual(1, pending.result.after["potential_lf"][7])


class TheBlankPartCheckTests(unittest.TestCase):
    """The check blank_part: a code that needs a blank answer gives review
    with its count.

    CHANGED (2026-10-27, check audit): it gave fail, and the tests asserted
    "fail" (item CF-07, owner: "checks flag, never block")."""

    def run_check(self, variable, proposal, rows):
        columns, approved, _expected = rows
        values = execute(proposal, rows).result.after[variable]
        return values, check(variable, proposal, columns, approved, values)

    def test_the_owner_rule_routes_pass(self):
        for variable, proposal in (("potential_lf", lf.potential_lf_routes()),
                                   ("underemployment", lf.underemployment_routes()),
                                   ("underemployment",
                                    lf.underemployment_routes(other_job=True))):
            with self.subTest(variable=variable):
                _values, found = self.run_check(variable, proposal, ROWS[variable]())
                self.assertEqual(("pass", 0), (found["blank_part"]["status"],
                                               found["blank_part"]["metrics"]
                                               ["affected_rows"]))

    def test_a_route_that_reads_a_blank_answer_gives_a_review(self):
        values, found = self.run_check(
            "potential_lf", lf.potential_lf_routes(blank_reads=True),
            lf.potential_lf_rows())
        # Row 4 searched and has a blank availability: P2 ne Yes gives 1.
        self.assertEqual(1, values[4])
        self.assertEqual(("review", 1), (found["blank_part"]["status"],
                                       found["blank_part"]["metrics"]["affected_rows"]))
        values, found = self.run_check(
            "underemployment", lf.underemployment_routes(blank_reads=True),
            lf.underemployment_rows())
        # Rows 3 (blank) and 4 (code 9) get 0 from U1 ne Yes.
        self.assertEqual([0, 0], values[3:5])
        self.assertEqual(("review", 2), (found["blank_part"]["status"],
                                       found["blank_part"]["metrics"]["affected_rows"]))

    def test_nlfreason_reads_a_blank_reason_on_purpose(self):
        # The search-reason routes test R1 eq null, so nlfreason has no
        # blank_part check.
        rows = lf.nlfreason_rows()
        _values, found = self.run_check("nlfreason", lf.nlfreason_routes(), rows)
        self.assertNotIn("blank_part", found)
        self.assertEqual("pass", found["labor_status_universe"]["status"])

    def test_the_universe_checks_find_a_value_outside(self):
        # An outside executor that keeps a value for an employed person.
        columns, approved, _expected = lf.potential_lf_rows()
        values = execute(lf.potential_lf_routes(), lf.potential_lf_rows()) \
            .result.after["potential_lf"]
        wrong = list(values)
        wrong[7] = 1
        found = check("potential_lf", lf.potential_lf_routes(), columns, approved, wrong)
        # CHANGED (2026-10-09, the lstatus group): the universe checks are
        # review lines with their counts, never a fail. Owner, 2026-10-09:
        # "not add a layer here that would block. Just flag that". The
        # assertion was "fail"; the count still finds the value outside.
        self.assertEqual(("review", 1), (found["labor_status_universe"]["status"],
                                         found["labor_status_universe"]["metrics"]
                                         ["affected_rows"]))
        columns, approved, _expected = lf.underemployment_rows()
        values = execute(lf.underemployment_routes(), lf.underemployment_rows()) \
            .result.after["underemployment"]
        found = check("underemployment", lf.underemployment_routes(), columns,
                      approved, values)
        self.assertEqual("pass", found["employed_universe"]["status"])
        wrong = list(values)
        wrong[5] = 1  # unemployed
        found = check("underemployment", lf.underemployment_routes(), columns,
                      approved, wrong)
        # CHANGED (2026-10-09, the lstatus group): the universe checks are
        # review lines with their counts, never a fail. Owner, 2026-10-09:
        # "not add a layer here that would block. Just flag that". The
        # assertion was "fail"; the count still finds the value outside.
        self.assertEqual(("review", 1), (found["employed_universe"]["status"],
                                         found["employed_universe"]["metrics"]
                                         ["affected_rows"]))


def profile() -> dict:
    """The invented categorical profile of the labor columns."""
    def values(pairs):
        return [{"raw_value": f"{code}.0", "effective_value_label": label}
                for code, label in pairs]

    return {"columns": [
        {"variable": name, "kind": "numeric", "status": "enumerated",
         "values": values(pairs)}
        for name, pairs in (("look", lf.YES_NO), ("avail", lf.YES_NO),
                            ("more_hours", lf.YES_NO), ("avail_more", lf.YES_NO),
                            ("why_na", lf.AVAILABILITY_REASONS),
                            ("why_ns", lf.SEARCH_REASONS))]}


class LaborCase(RouteCase):
    """Checked attempts with the approved columns of the run."""

    def setUp(self):
        super().setUp()
        payload = self.harmonization / "payloads" / ("e" * 64)
        write_json(payload / "categorical-profiles.json", profile())
        write_json(payload / "shared-section.json", {
            "survey": {"id": "SYNTHETIC_SCHEMA_EXAMPLE"},
            "categorical_profiles": {"ref": "categorical-profiles.json"},
            "questionnaires": {"documents": [], "files": []},
        })

    def labor_attempt(self, proposal, rows, name="a-1") -> Path:
        variable = proposal["variable"]
        columns, approved, _expected = rows
        root = self.harmonization / "variables" / variable / "attempts" / name
        write_json(root / "task.json", {
            "schema_version": "1.0", "variable": variable, "attempt_id": name,
            "shared_payload": pointer(self.shared, self.shared.relative_to(
                self.harmonization).as_posix()),
        })
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-04T12:00:00+00:00",
        })
        count = len(next(iter(columns.values())))
        before = {**columns, "hhid": [str(row) for row in range(count)],
                  "pid": [1] * count}
        wanted = {name: approved[name] for name in catalog.NEEDS[variable]}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=lf.TYPES, categorical_profiles=profile(),
            approved_columns=wanted)
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before, available_columns=set(before),
            expected_survey_id=proposal["survey_id"], expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable), approved_dependencies={},
            questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": count},
                "approved_columns": sorted(wanted),
            },
            executor=runtime_executor, column_types=lf.TYPES)
        review.persist_checked_attempt(
            root, checked, execution_display=runtime_executor.last_execution.display)
        return root


class TheCardTests(LaborCase):
    def test_the_potential_lf_card_shows_the_routes_and_the_rule(self):
        root = self.labor_attempt(lf.potential_lf_routes(), lf.potential_lf_rows())
        text = "\n".join(self.card(root))
        self.assertIn("Labour (JOB) 10/11 - potential_lf", text)
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"1   searched, not available \(1\)\n +\* P1 = Yes, then "
                               r"P2 = No\n")
        self.assertRegex(text, r"potential_lf = 1\n +\* look == 1 & avail == 2\n")
        self.assertIn("rule: 1 = searched but not available, or available but did "
                      "not search;", text)
        self.assertIn("template line: potential_lf is blank where lstatus is not 3",
                      text)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the NOTES mockup).
        self.assertIn("* routes  4 from 2 questions (P1, P2)", text)
        self.assertIn("Ready for your decision", text)

    # CHANGED (2026-10-27, check audit): the test asserted "Approval is
    # unavailable for this result" and the fail line of blank_part. The
    # check gives review (item CF-07, owner: "checks flag, never block"),
    # so the card is ready for a decision and shows one flag line with the
    # count.
    def test_a_blank_part_flags_the_card(self):
        root = self.labor_attempt(lf.potential_lf_routes(blank_reads=True),
                                  lf.potential_lf_rows())
        text = "\n".join(self.card(root))
        self.assertNotIn("Approval is unavailable for this result", text)
        self.assertIn("Ready for your decision", text)
        self.assertIn("a code that needs a blank answer: 1 person",
                      " ".join(text.split()))

    def test_the_underemployment_and_nlfreason_cards(self):
        root = self.labor_attempt(lf.underemployment_routes(),
                                  lf.underemployment_rows())
        text = "\n".join(self.card(root))
        self.assertIn("Labour (JOB) 11/11 - underemployment", text)
        self.assertIn("availability is not needed", text)
        self.assertIn("Ready for your decision", text)
        root = self.labor_attempt(lf.nlfreason_routes(), lf.nlfreason_rows())
        text = "\n".join(self.card(root))
        self.assertIn("Labour (JOB) 9/11 - nlfreason", text)
        # The availability reason comes first; a search-reason route tests
        # that R1 is blank.
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"1   student \(not available\) \(1\)\n +\* R1 = In "
                               r"school or training\n")
        self.assertRegex(text, r"6   student \(did not search\) \(1\)\n +\* R1 is "
                               r"blank, then R2 = Studying\n")
        # CHANGED (2026-10-04, the D2a check, round 1): the line states the
        # owner's rule of 2026-09-30, "if those people who are available to
        # work are not looking for work, then we go and see what their reason
        # was". The old line "when it is blank, the reason for no job search"
        # gave that reason to every person with a blank availability reason,
        # and the rule check on the same card flagged them.
        # CHANGED (2026-11-04, card spacing): the rule wraps at 72 columns,
        # so the wrap points moved. The test reads the words with one space
        # between two words. It allowed a wrap only at the two places of the
        # old width. Owner, 2026-11-04: "Need more white space in that card.
        # Its all packed text."
        self.assertIn("rule: the reason for no availability first; the reason for no "
                      "job search only for a person who gave no reason for no "
                      "availability, could start work and did not look for work",
                      " ".join(text.split()))
        self.assertNotIn("when it is blank", text)
        self.assertIn("template line: nlfreason is blank where lstatus is not 3", text)
        self.assertIn("Ready for your decision", text)


    def test_a_recode_card_has_the_rule_line_before_the_template_line(self):
        # One reason question stays a recode (the routes build). The card of
        # the recode shows the same rule line, then the template line.
        proposal = base("nlfreason")
        proposal["sources"] = [{"id": "why_na", "kind": "raw_answer",
                                "missing_codes": []}]
        proposal["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "why_na",
            "mapping": [{"source_codes": [code], "target": gld, "evidence_refs": ["e1"]}
                        for code, gld in lf.AVAILABILITY_TO_GLD.items()],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "The invented survey asks one reason question."}
        lines = self.card(self.labor_attempt(proposal, lf.nlfreason_rows()))
        text = "\n".join(lines)
        rule = next(index for index, line in enumerate(lines) if "rule: the reason" in line)
        template = next(index for index, line in enumerate(lines)
                        if "template line: nlfreason is blank where lstatus" in line)
        self.assertLess(rule, template)
        # CHANGED (2026-10-26, screen layout): the note is a bullet, and its tag
        # stands in its column with no colon (the NOTES mockup), so both
        # directions look for "* routes  ". It was "routes: ".
        self.assertNotIn("* routes  ", text)
        self.assertNotIn("routes:", text)
        self.assertIn("Ready for your decision", text)


class TheRunGateTests(unittest.TestCase):
    def test_the_routes_of_the_three_run(self):
        import tempfile  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder:
            for build in (lf.potential_lf_routes, lf.underemployment_routes,
                          lf.nlfreason_routes):
                proposal = build()
                path = Path(folder) / proposal["variable"]
                path.mkdir()
                (path / "proposal.json").write_text(json.dumps(proposal))
                self.assertIsNone(section_run._cannot_run(path), proposal["variable"])

    def test_the_rule_lines(self):
        for variable in LABOR:
            self.assertTrue(review.labor_rule_lines(variable)[0].startswith("rule: "))
        self.assertEqual([], review.labor_rule_lines("empstat"))


if __name__ == "__main__":
    unittest.main()
