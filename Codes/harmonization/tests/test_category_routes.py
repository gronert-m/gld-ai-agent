"""The routes of every category variable (2026-10-04).

Owner, 2026-10-04: "ok so that should be possible with any GLD variable..,
to build with several questions", "ok but isnt this just borrowing from the
code of lstatus rather than starting from scratch", then "yes do that, but
lets visualize first", and after the mockup: "ok that looks good".

Each attempt goes through the real executor, the real runtime with the
checker and the real persistence step. Every column, code, label and value
is invented (route_fixtures).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import route_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402
from test_variable_card import pointer, write_json  # noqa: E402

# CHANGED (2026-11-12, section 10): the five category variables of the
# second job follow, in the order of their policies. The list ended with
# unitwage. The loop of the route shape below reads their schemas too.
CATEGORY = ("urban", "male", "relationharm", "marital", "school", "literacy",
            "educat7", "lstatus", "potential_lf", "underemployment",
            "nlfreason", "empstat", "ocusec", "contract", "industrycat10",
            "occup", "unitwage",
            "empstat_2", "ocusec_2", "industrycat10_2", "occup_2", "unitwage_2")


def profile_columns() -> dict:
    """The invented categorical profile of the route columns."""
    def values(pairs):
        return [{"raw_value": code, "effective_value_label": label}
                for code, label in pairs]

    return {"columns": [
        {"variable": "e1", "kind": "numeric", "status": "enumerated",
         "values": values((("1.0", "Yes"), ("2.0", "No")))},
        {"variable": "e2", "kind": "numeric", "status": "enumerated",
         "values": values((("1.0", "Yes"), ("2.0", "No")))},
        {"variable": "e3", "kind": "numeric", "status": "enumerated",
         "values": values((("1.0", "Primary"), ("2.0", "Lower secondary"),
                           ("3.0", "Upper secondary"), ("4.0", "Post-secondary"),
                           ("5.0", "University")))},
    ]}


class RouteCase(unittest.TestCase):
    """Attempts of route proposals in an invented Work/harmonization."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.harmonization = Path(self.temporary.name) / "Work" / "harmonization"
        payload = self.harmonization / "payloads" / ("e" * 64)
        write_json(payload / "categorical-profiles.json", profile_columns())
        write_json(payload / "shared-section.json", {
            "survey": {"id": "SYNTHETIC_SCHEMA_EXAMPLE"},
            "categorical_profiles": {"ref": "categorical-profiles.json"},
            "questionnaires": {"documents": [], "files": []},
        })
        self.shared = payload / "shared-section.json"

    def attempt(self, proposal, before, *, name="a-1", display=None) -> Path:
        """One checked attempt, written by the real persistence step.
        ``display`` changes the executor display before it is saved."""
        variable = proposal["variable"]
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
        rows = len(next(iter(before.values())))
        before = {**before, "hhid": list(range(rows)), "pid": [1] * rows}
        types = {**rf.TYPES, "hhid": "numeric", "pid": "numeric"}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=types,
            categorical_profiles=profile_columns())
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable),
            approved_dependencies={}, questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": rows},
                "approved_columns": [],
            },
            executor=runtime_executor, column_types=types,
        )
        shown = dict(runtime_executor.last_execution.display)
        if display is not None:
            shown = display(shown)
        review.persist_checked_attempt(root, checked, execution_display=shown)
        self.checked = checked
        return root

    @staticmethod
    def screen(*answers):
        lines = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return plan_page.Screen(say=lines.append, ask=ask), lines

    def card(self, root) -> list[str]:
        screen, lines = self.screen()
        review.render_review(screen, root)
        return lines


def mockup_rows() -> dict:
    """Invented rows for every route of the mockup, the people outside the
    universe and the people whom no route fits."""
    rows = {"e1": [], "e2": [], "e3": [], "age": []}

    def add(e1, e2, e3, age=30.0, times=1):
        for _ in range(times):
            rows["e1"].append(e1)
            rows["e2"].append(e2)
            rows["e3"].append(e3)
            rows["age"].append(age)

    nan = rf.NAN
    add(2.0, nan, nan, times=3)          # route 1
    add(1.0, 2.0, 1.0, times=2)          # route 2
    add(1.0, 1.0, 1.0, times=2)          # route 3
    add(1.0, 1.0, 2.0)                   # route 4
    add(1.0, 2.0, 3.0)                   # route 5
    add(1.0, 1.0, 3.0, times=2)          # route 6
    add(1.0, 2.0, 4.0)                   # route 7
    add(1.0, 1.0, 5.0)                   # route 8
    add(1.0, 2.0, nan, times=2)          # Yes to E1, no E3
    add(nan, nan, nan)                   # no answer to E1
    add(1.0, nan, nan, age=4.0, times=2)  # outside the universe
    return rows


AGE_6 = {"input": {"source_id": "age"}, "operator": "ge", "value": 6}


def mockup_proposal():
    proposal = rf.educat7_routes(scope=copy.deepcopy(AGE_6),
                                 sources=("e1", "e2", "e3", "age"))
    # The printed filter of E1, so the scope is a printed universe.
    proposal["questions"][0]["applies_if"] = copy.deepcopy(AGE_6)
    return proposal


class CategoryVariablesTests(unittest.TestCase):
    def test_the_category_variables_are_the_recodable_coded_variables(self):
        self.assertEqual(CATEGORY, catalog.CATEGORY_VARIABLES)
        self.assertEqual(CATEGORY, catalog.check_category_variables())
        self.assertNotIn("lstatus", catalog.ROUTE_VARIABLES)
        # CHANGED (2026-10-05, the number routes): ROUTE_VARIABLES holds the
        # three number route variables after the 16 category variables. It
        # had 16 names. Owner, 2026-10-05: "we should dadd that fo rall
        # variables taht allow multi_question_construction", and the choice
        # "Two steps".
        # CHANGED (2026-11-12, section 10): 25 names: 21 category variables
        # and 4 number route variables. It was 19: 16 and 3.
        self.assertEqual(25, len(catalog.ROUTE_VARIABLES))
        self.assertEqual(catalog.NUMBER_ROUTE_VARIABLES, catalog.ROUTE_VARIABLES[21:])

    def test_each_output_schema_has_the_route_shape_of_lstatus(self):
        lstatus = output_schema("lstatus")["$defs"]["route"]
        for variable in CATEGORY:
            with self.subTest(variable=variable):
                schema = output_schema(variable)
                route = schema["$defs"]["route"]
                # CHANGED (2026-10-04, addition D): the route of each
                # variable other than lstatus also has chain_source and
                # data_steps. lstatus keeps its route shape. Owner,
                # 2026-10-04: "if no questionnaire, then it should imply the
                # route based on the missing, or near missing responses".
                extra = (set() if variable == "lstatus"
                         else {"chain_source", "data_steps"})
                self.assertEqual(set(lstatus["properties"]) | extra,
                                 set(route["properties"]))
                self.assertEqual(lstatus["required"], route["required"])
                strategies = [shape["properties"]["strategy"].get("const")
                              for shape in schema["properties"]["construction"]["oneOf"]
                              if "properties" in shape]
                self.assertIn("multi_question_construction", strategies)

    def test_a_numeric_variable_keeps_its_routes_out_of_the_run(self):
        # CHANGED (2026-10-05, the number routes): wage_no_compen is a route
        # variable now (NUMBER_ROUTE_VARIABLES), so its routes run, and the
        # list below names it. The test asserted that wage_no_compen is not
        # in ROUTE_VARIABLES and that the list was ["educat7", "lstatus",
        # "urban"]. The numeric variable whose routes stay out of the run is
        # whours, whose policy allows no routes. Owner, 2026-10-05: "we
        # should dadd that fo rall variables taht allow
        # multi_question_construction", and the choice "Two steps".
        self.assertIn("wage_no_compen", catalog.ROUTE_VARIABLES)
        self.assertNotIn("whours", catalog.ROUTE_VARIABLES)
        # CHANGED (2026-10-05, option B): lstatus is a route variable of the
        # LS fill now, so the fill gives it the route rules. The list was
        # ["educat7", "urban"]. The owner asked to "move lstatus onto the
        # normal LS fill with the coming routes".
        self.assertEqual(["wage_no_compen", "educat7", "lstatus", "urban"],
                         section_session.route_variables(
                             ["wage_no_compen", "educat7", "lstatus", "urban",
                              "age", "whours"]))


class RouteExecutionTests(unittest.TestCase):
    def test_educat7_routes_give_the_mockup_codes(self):
        result = executor.execute_variable(mockup_proposal(), mockup_rows(),
                                           column_types=rf.TYPES)
        values = result.result.after["educat7"]
        self.assertEqual([1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 7], values[:13])
        self.assertEqual([None] * 5, values[13:])
        display = result.display
        self.assertEqual([3, 2, 2, 1, 1, 2, 1, 1],
                         [item["count"] for item in display["route_counts"]])
        self.assertEqual(3, display["no_true_route_rows"])
        self.assertEqual(2, display["out_of_scope_rows"])
        self.assertEqual({"patterns": [
            {"answers": [["E1", 1], ["E2", 2]], "blank": "E3", "rows": 2},
            {"answers": [], "blank": "E1", "rows": 1}], "other_rows": 0},
            display["route_misses"])

    def test_text_coded_columns_give_the_marital_codes(self):
        proposal = rf.marital_text_routes()
        columns = {"mar": ["M", "S", "S", "W", "D", "", "X", "S"],
                   "cohab": ["", "Y", "N", "", "", "", "", ""]}
        result = executor.execute_variable(proposal, columns, column_types=rf.TYPES)
        self.assertEqual([1, 3, 2, 5, 4, None, None, None],
                         result.result.after["marital"])
        self.assertEqual({"patterns": [
            {"answers": [], "blank": "M1", "rows": 2},
            {"answers": [["M1", "S"]], "blank": "M2", "rows": 1}], "other_rows": 0},
            result.display["route_misses"])

    def test_the_universe_leaves_the_young_children_out(self):
        proposal = rf.school_universe_routes()
        columns = {"s1": [1.0, 2.0, 2.0, 1.0, 2.0], "s2": [rf.NAN, 1.0, 2.0, rf.NAN, rf.NAN],
                   "age_years": [9.0, 9.0, 9.0, 4.0, 15.0]}
        result = executor.execute_variable(proposal, columns, column_types=rf.TYPES)
        self.assertEqual([1, 1, 0, None, None], result.result.after["school"])
        self.assertEqual(1, result.display["out_of_scope_rows"])
        self.assertEqual(1, result.display["no_true_route_rows"])

    def test_a_proposal_of_another_variable_keeps_no_route_keys(self):
        proposal = rf.educat7_routes()
        proposal["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "e3",
            "mapping": [{"source_codes": [1], "target": 2, "evidence_refs": ["e1"]}],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "One question."}
        display = executor.execute_variable(
            proposal, rf.educat7_rows(10), column_types=rf.TYPES).display
        self.assertNotIn("route_counts", display)
        self.assertNotIn("route_misses", display)


class RouteReachTests(unittest.TestCase):
    def test_a_route_that_the_chain_cannot_reach_is_found(self):
        proposal = rf.school_universe_routes()
        # S2 is asked only if S1 is No, so "S1 = Yes -> S2 = Yes" is never
        # asked. A chain with two answers to S1 cannot be reached either.
        proposal["construction"]["routes"].append(rf.route(
            1, "never asked", rf.test("S1", 1), rf.test("S2", 1)))
        proposal["construction"]["routes"].append(rf.route(
            0, "two answers", rf.test("S1", 1), rf.test("S1", 2)))
        for item in proposal["construction"]["routes"]:
            item["assign"]["variable"] = "school"
        self.assertEqual([
            {"route": 4, "question": "S2", "reason": "not_asked"},
            {"route": 5, "question": "S1", "reason": "two_answers"}],
            checker_layer.unreachable_routes(proposal))

    def test_the_mockup_routes_can_all_be_reached(self):
        self.assertEqual([], checker_layer.unreachable_routes(mockup_proposal()))
        self.assertEqual([], checker_layer.unreachable_routes(rf.marital_text_routes()))
        self.assertEqual([], checker_layer.unreachable_routes(rf.school_universe_routes()))


class RouteCardTests(RouteCase):
    def test_the_card_has_the_blocks_of_the_mockup(self):
        lines = self.card(self.attempt(mockup_proposal(), mockup_rows()))
        rule = next(index for index, line in enumerate(lines)
                    if line.startswith("-" * 68))
        labels = [line.split()[0] for line in lines[:rule]
                  if line[:1].isupper() and line.split()[0].isupper()]
        self.assertEqual(["GLD", "WHAT", "SOURCE", "UNIVERSE", "LOGIC", "NUMBERS",
                          "NOTES"], labels)
        self.assertIn("Education (EDU) 2/5 - educat7", lines)
        text = "\n".join(lines)
        self.assertIn("UNIVERSE   column age >= 6", text)
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"LOGIC      questionnaire\n")
        self.assertRegex(text, r"1   no education \(1\)\n +\* E1 = No\n")
        self.assertRegex(text, r"2   primary incomplete \(2\)\n +\* E1 = Yes, then E2 = No, "
                               r"then E3 = Primary\n")
        self.assertRegex(text, r"7   higher, not university \(6\)\n +\* E1 = Yes, then "
                               r"E3 = Post-secondary\n")
        self.assertRegex(text, r"otherwise   no education level")
        self.assertRegex(text, r"\n {11}data\n")
        self.assertRegex(text, r"1   educat7 = 1\n +\* e1 == 2\n")
        self.assertRegex(text, r"2   educat7 = 2\n +\* e1 == 1 & e2 == 2 & e3 == 1\n")
        self.assertRegex(text, r"otherwise   educat7 = \.")
        self.assertIn("codes used", text)
        self.assertRegex(text, r"e1   1 = Yes, 2 = No")
        self.assertRegex(text, r"e3   1 = Primary, 2 = Lower secondary, 3 = Upper "
                               r"secondary, 4 = Post-secondary,")
        self.assertIn("universe       column age >= 6", text)
        self.assertIn("people asked   16", text)
        self.assertRegex(text, r"No level \(no route fits\)\s+3\s+18\.8%")
        self.assertRegex(text, r"not asked \(outside the universe\)\s+2")
        # CHANGED (2026-10-08, the GLD column of the route table): each row of
        # the route table shows the GLD value after the result: the code and
        # its contract label, or ". missing". The header names "GLD educat7".
        # Owner, 2026-10-08: "tehre is the route in numbers, but we need to
        # also show how this maps to the GLD variable", and "Yes".
        self.assertRegex(text, r"route\s+result\s+GLD educat7\s+people")
        self.assertRegex(text, r"\n {11}1      no education +1 no education +3\n")
        self.assertRegex(text, r"-      no route fits +\. missing +3")
        self.assertIn("2 people said Yes to E1 and No to E2 but have no answer to E3",
                      text)
        self.assertIn("1 person has no answer to E1", text)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the NOTES mockup).
        self.assertIn("NOTES      * routes  8 from 3 questions (E1, E2, E3)", text)
        self.assertIn("Ready for your decision", text)
        # No respondent value and no MAP block: every stored label agrees.
        self.assertNotIn("MAP", text)

    def test_the_no_route_rows_are_counted_and_flagged(self):
        root = self.attempt(mockup_proposal(), mockup_rows())
        result = json.loads((root / "result.json").read_text())
        diagnostics = result["diagnostics"]
        self.assertEqual(3, diagnostics["no_true_route_rows"])
        self.assertEqual(3, sum(item["rows"] for item in
                                diagnostics["route_misses"]["patterns"]))
        self.assertEqual([1, 2, 3, 4, 5, 6, 7, 8],
                         [item["route"] for item in diagnostics["route_counts"]])

    def test_an_unreachable_route_gives_a_flag(self):
        proposal = rf.school_universe_routes()
        proposal["construction"]["routes"].append(rf.route(
            1, "never asked", rf.test("S1", 1), rf.test("S2", 1)))
        proposal["construction"]["routes"][-1]["assign"]["variable"] = "school"
        root = self.attempt(proposal, rf.school_rows(30))
        report = json.loads((root / "checker.json").read_text())["report"]
        finding = next(item for item in report["findings"]
                       if item["check"] == "route_reach")
        self.assertEqual("review", finding["status"])
        text = "\n".join(self.card(root))
        self.assertIn("route 4 cannot be reached: S2 is not asked after the "
                      "answers before it", text)
        # A review reads like a pass: the person can still approve.
        self.assertIn("Ready for your decision", text)

    def test_reachable_routes_give_a_pass_and_no_flag(self):
        root = self.attempt(rf.school_universe_routes(), rf.school_rows(30))
        report = json.loads((root / "checker.json").read_text())["report"]
        finding = next(item for item in report["findings"]
                       if item["check"] == "route_reach")
        self.assertEqual("pass", finding["status"])
        self.assertNotIn("cannot be reached", "\n".join(self.card(root)))

    def test_text_codes_show_in_the_card(self):
        columns = rf.marital_rows(30)
        text = "\n".join(self.card(self.attempt(rf.marital_text_routes(), columns)))
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the NOTES mockup).
        self.assertRegex(text, r'2   living together \(3\)\n +\* M1 = Single, then M2 = Yes\n')
        self.assertRegex(text, r'marital = 3\n +\* mar == "S" & cohab == "Y"\n')
        self.assertIn("* routes  5 from 2 questions (M1, M2)", text)

    def test_a_tampered_route_count_cannot_be_saved(self):
        def tamper(display):
            display = copy.deepcopy(display)
            display["route_counts"][0]["count"] += 0
            display["route_misses"]["other_rows"] += 1
            return display

        with self.assertRaises(review.ProposalReviewError):
            self.attempt(mockup_proposal(), mockup_rows(), display=tamper)

    def test_the_code_view_shows_the_readable_routes(self):
        root = self.attempt(mockup_proposal(), mockup_rows())
        block = (root / "rendered-block.do").read_text()
        self.assertIn("gen byte educat7 = .", block)
        # CHANGED (2026-10-28, readable export): the route comment starts the
        # label with a capital letter. It read "* Route 1: no education".
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        self.assertIn("* Route 1: No education", block)
        # E1 is asked at age 6 and over, so each route tests the age too.
        self.assertIn("replace educat7 = 1 if educat7 == . & !missing(age) & "
                      "age >= 6 & e1 == 2", block)
        self.assertIn("replace educat7 = . if !(!missing(age) & age >= 6)", block)
        self.assertNotIn("tempvar", block)


class RouteGateTests(unittest.TestCase):
    def test_the_fill_offers_routes_to_the_category_variables_only(self):
        self.assertEqual("multi_question_construction", section_session.ROUTE_STRATEGY)
        self.assertNotIn("multi_question_construction",
                         section_session.EXECUTABLE_STRATEGIES)
        self.assertEqual(["school", "educat7"],
                         section_session.route_variables(
                             ["ed_mod_age", "school", "educat_orig", "educat7"]))
        self.assertEqual([], section_session.route_variables(["subnatid1", "survey"]))

    def test_the_fill_prompt_says_when_to_use_routes(self):
        prompt = (HERE.parent / "prompts" / "section-fill.md").read_text()
        self.assertIn("runtime.route_variables", prompt)
        self.assertIn("two or more questions", prompt)
        self.assertIn("A value that one question gives stays a recode.", prompt)
        find = (HERE.parent / "prompts" / "section-find.md").read_text()
        self.assertIn("list every question that the value", find)


class RunnableRouteTests(unittest.TestCase):
    """The runnable gate of the run (section_run._cannot_run) for routes."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def attempt(self, proposal):
        folder = Path(self.folder.name) / proposal["variable"]
        folder.mkdir()
        (folder / "proposal.json").write_text(json.dumps(proposal))
        return folder

    def test_the_routes_of_a_category_variable_run(self):
        self.assertIsNone(section_run._cannot_run(self.attempt(mockup_proposal())))
        self.assertIsNone(section_run._cannot_run(self.attempt(rf.marital_text_routes())))

    def test_the_routes_of_another_variable_still_cannot_run(self):
        # CHANGED (2026-10-05, the number routes): the variable is whours. It
        # was wage_no_compen, whose routes run now. whours allows no routes.
        # Owner, 2026-10-05: "we should dadd that fo rall variables taht allow
        # multi_question_construction", and the choice "Two steps".
        proposal = copy.deepcopy(mockup_proposal())
        proposal["variable"] = "whours"
        strategy, _sources, logic = section_run._cannot_run(self.attempt(proposal))
        self.assertEqual("multi_question_construction", strategy)
        self.assertIsNone(logic)
        # CHANGED (2026-10-15, no plan labels): the second part was "build D".
        # Owner, 2026-10-15: "Please make sure that nothing says (build D) or
        # somethign int he runs".
        self.assertEqual(("several questions", "a later version of the app"),
                         catalog.STRATEGY_BUILDS["multi_question_construction"])
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_variable(proposal, mockup_rows(), column_types=rf.TYPES)
