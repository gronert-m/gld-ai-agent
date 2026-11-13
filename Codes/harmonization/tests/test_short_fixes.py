"""The short fixes F1 to F5 of build B3.

Added (2026-10-01, build B3). Owner: "On the short-fix: yes do them". The
B2 free simulation found these faults:

- F1: the industry_orig LOGIC ends a recode with "otherwise -> missing", but
  a recode with `unmapped: preserve_nonmissing_source` keeps the code.
- F2: the review line metadata_value shows where its text does not apply.
- F3: a new approval of the detailed parent must make the derived cards
  (industrycat10, isic_version, occup, isco_version) stale. This needed no
  code change: result.json `approved_inputs` pins the parent, and the stale
  rule D4 reads it. The tests prove it in both directions.
- F4: two prompt lines that stop repeated paid repairs.
- F5: "18 deferred by the plan", "1 row", "1 code" and "fully matches".

Every column, code, label and value in here is invented. One scripted runner
answers every session, so no model call and no network call happen. Each
rule is tested in both directions.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport as transport  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import survey_run  # noqa: E402
import test_classification_run as tc  # noqa: E402
from test_checker_layer import finding, result  # noqa: E402
from test_schema_catalog import base, classification  # noqa: E402
from test_variable_executor import industry_recode  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def logic(proposal):
    """The LOGIC lines of a variable card, with a root that has no payload."""
    screen = plan_page.Screen(say=lambda _line: None)
    return review._variable_logic_lines(screen, proposal, Path("unused"))


# ---------------------------------------------------------------------------
# F1: "otherwise -> keep the source code"
# ---------------------------------------------------------------------------

class TheRecodeOtherwiseTests(unittest.TestCase):
    def test_a_recode_that_keeps_an_unlisted_code_says_so(self):
        proposal = industry_recode()
        self.assertEqual("preserve_nonmissing_source",
                         proposal["construction"]["unmapped"])
        lines = logic(proposal)
        self.assertTrue(any(re.fullmatch(r"\s*otherwise\s+-> keep the source code", line)
                            for line in lines), lines)
        self.assertFalse(any("-> missing" in line for line in lines), lines)

    def test_a_recode_that_drops_an_unlisted_code_says_missing(self):
        # The other direction: missing_and_flag keeps "otherwise -> missing".
        for proposal in (geo.subnatid1_recode(),
                         industry_recode(unmapped="missing_and_flag")):
            with self.subTest(variable=proposal["variable"]):
                lines = logic(proposal)
                self.assertTrue(any(re.fullmatch(r"\s*otherwise\s+-> missing", line)
                                    for line in lines), lines)
                self.assertFalse(any("keep the source code" in line
                                     for line in lines), lines)


# ---------------------------------------------------------------------------
# F2: the review line metadata_value
# ---------------------------------------------------------------------------

def metadata_findings(report):
    return [item for item in report["findings"] if item["check"] == "metadata_value"]


class TheMetadataLineTests(unittest.TestCase):
    def test_the_dates_the_survey_and_icls_v_get_no_review_line(self):
        for variable, values in (("int_year", [2024, 2024]), ("int_month", [1, 2]),
                                 ("survey", ["LFS", "LFS"]),
                                 ("icls_v", ["ICLS-19", "ICLS-19"])):
            with self.subTest(variable=variable):
                self.assertEqual([], metadata_findings(result(variable, values)))

    def test_the_version_cards_keep_the_review_line_with_the_new_text(self):
        for variable, value in (("isic_version", "isic_4"),
                                ("isco_version", "isco_2008")):
            with self.subTest(variable=variable):
                found = finding(result(variable, [value, value]), "metadata_value")
                self.assertEqual("review", found["status"])
                self.assertNotIn("code shape", found["message"])
                self.assertIn("No checked document names the version.",
                              found["message"])

    def test_a_trusted_version_is_compared_and_a_wrong_one_fails(self):
        expected = {"metadata_expected": {"isic_version": "isic_4"}}
        found = finding(result("isic_version", ["isic_4", "isic_4"], ctx=expected),
                        "metadata_value")
        self.assertEqual("pass", found["status"])
        self.assertEqual(0, found["metrics"]["affected_rows"])
        found = finding(result("isic_version", ["isic_4", "isic_3"], ctx=expected),
                        "metadata_value")
        # CHANGED (2026-10-27, check audit): review with the count and the
        # documented value; it was "fail" (item CF-11, owner: "checks flag,
        # never block").
        self.assertEqual(("review", "isic_4"), (found["status"],
                                                found["metrics"]["documented"]))
        self.assertEqual(1, found["metrics"]["affected_rows"])

    def test_a_constant_with_a_trusted_value_still_counts_the_wrong_row(self):
        report = result("year", [2024, 2025], ctx={"metadata_expected": {"year": 2024}})
        self.assertEqual(1, finding(report, "metadata_value")["metrics"]["affected_rows"])


# ---------------------------------------------------------------------------
# F3: the derived cards pin their detailed parent
# ---------------------------------------------------------------------------

OCC_ANSWERS = {"occup_isco": ["a"], "isco_version": ["a"], "occup": ["a"],
               "occup_skill": ["a"]}
DERIVED = {"IND": ("industrycat_isic", ("isic_version", "industrycat10")),
           "OCC": ("occup_isco", ("isco_version", "occup"))}


class TheDerivedPinTests(tc.ClassificationRunCase):
    """F3 needs no code change. The result.json of each derived variable
    pins its detailed parent in `approved_inputs`, and the stale rule D4
    reads the pin when the run adopts a saved approval."""

    def first_run(self, section):
        answers = tc.TheIndustryRunTests.ANSWERS if section == "IND" else OCC_ANSWERS
        code, text, _asked = self.run_agent(section, answers)
        self.assertEqual("done", code, text)

    def rerun(self, section, *, change):
        """A rerun with a fresh store. With ``change``, the identity of the
        detailed parent gets an invented result_revision after its adopt.
        This stands for a new approval of the parent with another result."""
        parent = DERIVED[section][0]
        lstatus = self.state.approved.identity("lstatus")
        self.state = section_run.RunState()
        self.state.approved.add("lstatus", list(tc.LSTATUS), lstatus)
        store = self.state.approved
        real = section_run.approved_columns.adopt

        def adopt(survey, payload, attempt, **options):
            outcome = real(survey, payload, attempt, **options)
            if change and Path(attempt).parent.parent.name == parent \
                    and outcome[0] == section_run.approved_columns.ADDED:
                identity = store.identity(parent)
                identity["result_revision"] = "f" * 64
                store.add(parent, store.column(parent), identity)
            return outcome

        with mock.patch.object(section_run.approved_columns, "adopt", adopt):
            code, text, asked = self.run_agent(section, {})
        self.assertEqual("done", code, text)
        self.assertEqual([], asked)

    def test_each_derived_result_pins_its_detailed_parent(self):
        for section in ("IND", "OCC"):
            self.first_run(section)
            parent, derived = DERIVED[section]
            for variable in derived:
                with self.subTest(variable=variable):
                    pins = review.approved_inputs(self.attempt(variable))
                    self.assertIn(parent, pins)
                    self.assertEqual(self.state.approved.identity(parent)
                                     ["result_revision"], pins[parent])

    def test_a_new_approval_of_the_parent_makes_the_derived_cards_stale(self):
        for section in ("IND", "OCC"):
            with self.subTest(section=section):
                self.setUp()
                self.first_run(section)
                self.rerun(section, change=True)
                self.assertEqual(set(DERIVED[section][1]), self.state.approved.stale)

    def test_an_unchanged_parent_makes_nothing_stale(self):
        for section in ("IND", "OCC"):
            with self.subTest(section=section):
                self.setUp()
                self.first_run(section)
                self.rerun(section, change=False)
                self.assertEqual(set(), self.state.approved.stale)
                for variable in DERIVED[section][1]:
                    self.assertIn(variable, self.state.approved)


# ---------------------------------------------------------------------------
# F4: the two prompt rules
# ---------------------------------------------------------------------------

# CHANGED (2026-10-27, check audit): the rule asks for the citation and says
# that a proposal with no question gets a flag. It said "needs at least one
# verified question", which the runtime enforced with a refusal (item PC-11,
# owner: "checks flag, never block").
QUESTION_RULE = (
    'When a task has `questionnaire_requirements.policy` "required_if_available" '
    "and the survey has a questionnaire, cite at least one verified question in "
    "`questions` of a proposed or partial proposal. A proposal with no question "
    "gets a flag on the card. This holds for a fixed value too, for example "
    "ed_mod_age: cite the question or the printed filter that gives the value.")
# CHANGED (2026-10-28, stale texts): the second sentence was "The runtime
# refuses a list without every level." The runtime accepts a short list
# since the check audit (test_the_runtime_accepts_a_list_without_every_digit_level),
# and the check counts the digit matches only at the levels that the list
# names (specialized_checks, classification_digit_matches).
DIGIT_RULE = ("For a numeric code, set `domain.inspection_request.digit_levels` to "
              "[1, 2, 3, 4]. The runtime counts the code matches only at the "
              "levels in the list.")


def flat(text):
    return " ".join(text.split())


def ed_mod_age_fixed(questions):
    """An invented ed_mod_age fixed value with a questionnaire quote."""
    proposal = base("ed_mod_age")
    proposal["sources"] = []
    proposal["evidence"] = [{"id": "e1", "kind": "questionnaire",
                             "reference": "synthetic-form", "page": 1,
                             "quote": "Ask persons aged 15 and over"}]
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": 15,
        "context_basis": "The invented form asks the education module from age 15.",
        "evidence_refs": ["e1"], "explanation": "One printed filter."}
    proposal["questions"] = questions
    return proposal


INVENTED_QUESTION = {
    "id": "Q11", "document_id": "synthetic-form", "printed_id": "Q11", "page": 1,
    "text_en": "What is the highest level of education completed?",
    "wording": "original_english", "response_type": "single_choice",
    "options": [{"code": 1, "text_en": "None"}],
    "universe": "Persons aged 15 and over", "routing": None,
    "applies_if": {"always": True}, "reference_period": None, "evidence_refs": ["e1"]}


class ThePromptRuleTests(unittest.TestCase):
    def test_the_fill_prompt_holds_both_rules_for_every_tool_set(self):
        text = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        self.assertIn(QUESTION_RULE, flat(text))
        self.assertIn(DIGIT_RULE, flat(text))
        self.assertNotIn("\u2014", text)  # no em-dash
        tool = {"name": section_session.CLASSIFICATION_TOOL}
        for tools in ([tool], []):
            with self.subTest(tools=[item["name"] for item in tools]):
                shown = flat(section_session.prompt_for_tools(text, tools))
                self.assertIn(QUESTION_RULE, shown)
                self.assertIn(DIGIT_RULE, shown)
        # The rules come before the first proposal: both stand before the
        # passage of the classification tool and the industrycat10 paragraph.
        self.assertLess(flat(text).index(DIGIT_RULE),
                        flat(text).index("industrycat10 and occup: propose"))

    # CHANGED (2026-10-27, check audit): the refusal "Request numeric
    # classification matches at each digit level" is gone. The test was
    # test_the_runtime_refuses_a_list_without_every_digit_level. A short
    # list is a description; the check counts the digit matches of the
    # levels that the list names. Owner, 2026-10-26: "Stop being so anal."
    def test_the_runtime_accepts_a_list_without_every_digit_level(self):
        proposal = classification("occup_isco")
        self.assertEqual([1, 2, 3, 4],
                         proposal["domain"]["inspection_request"]["digit_levels"])
        catalog.validate_proposal(proposal)
        short = copy.deepcopy(proposal)
        short["domain"]["inspection_request"]["digit_levels"] = [2, 4]
        self.assertTrue(catalog.validate_proposal(short)["references_valid"])
        # The schema still refuses a digit level outside 1 to 4.
        wrong = copy.deepcopy(proposal)
        wrong["domain"]["inspection_request"]["digit_levels"] = [5]
        with self.assertRaises(Exception):
            catalog.validate_proposal(wrong)

    # CHANGED (2026-10-27, check audit): the test asserted the refusal
    # "requires verified questionnaire evidence". The rule gives a flag now
    # (item PC-11, owner: "checks flag, never block"): the validation keeps
    # the flag text in fill_flags, and the transport writes it as a
    # limitation. Both directions stay: a cited question, a task with no
    # questionnaire rule and a talk with the person give no flag.
    def test_a_fixed_value_with_no_question_gets_a_flag_when_the_task_requires_it(self):
        schema = transport.load_output_schema("ed_mod_age")
        found = transport._validate_candidate(
            ed_mod_age_fixed([]), available_columns=["raw_value"],
            proposal_schema=schema, require_questionnaire_evidence=True)
        self.assertEqual([transport.NO_QUESTION_FLAG], found["fill_flags"])
        # The other direction: one verified question gets no flag, and a
        # task with no questionnaire rule does not ask for one.
        found = transport._validate_candidate(
            ed_mod_age_fixed([dict(INVENTED_QUESTION)]), available_columns=["raw_value"],
            proposal_schema=schema, require_questionnaire_evidence=True)
        self.assertNotIn("fill_flags", found)
        found = transport._validate_candidate(
            ed_mod_age_fixed([]), available_columns=["raw_value"],
            proposal_schema=schema, require_questionnaire_evidence=False)
        self.assertNotIn("fill_flags", found)
        found = transport._validate_candidate(
            ed_mod_age_fixed([]), available_columns=["raw_value"],
            proposal_schema=schema, require_questionnaire_evidence=True,
            person_basis=True)
        self.assertNotIn("fill_flags", found)


# ---------------------------------------------------------------------------
# F5: wording
# ---------------------------------------------------------------------------

class TheWordingTests(unittest.TestCase):
    def test_the_summary_line_names_the_deferred_variables_of_the_plan(self):
        lines: list[str] = []
        with tempfile.TemporaryDirectory() as folder:
            survey = Path(folder) / "TST_2024_LFS"
            survey.mkdir()
            screen = plan_page.Screen(say=lines.append)
            survey_run.summary_line(screen, survey, section_run.RunState())
        text = [ESCAPE.sub("", line) for line in lines]
        # CHANGED (2026-11-12, section 10): 7 deferred. It was 18. The owner
        # restored the 11 second-job variables.
        self.assertTrue(text[0].endswith(", 7 deferred by the plan"), text)
        # CHANGED (2026-11-12, section 10): 7 deferred. It was 18. The owner
        # restored the 11 second-job variables.
        self.assertNotRegex(" ".join(text), r"7 deferred(?! by the plan)")
        # CHANGED (2026-10-04, build D2a): the waiting list is empty, so no
        # dim line names it, and the usage line is the last line. The test
        # asserted that the last line was "waiting for build D: hsize,
        # nlfreason, potential_lf, underemployment". Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all
        # important".
        self.assertNotIn("waiting for build", " ".join(text))
        self.assertEqual("      0 requests, 0 tokens", text[-1])

    def test_one_row_and_one_code(self):
        self.assertEqual("1 row", review._rows(1))
        self.assertEqual("1,234 rows", review._rows(1234))
        self.assertEqual("0 rows", review._rows(0))
        self.assertEqual("1 blank row", review._rows(1, "blank"))
        self.assertEqual("2 more rows", review._rows(2, "more"))
        self.assertEqual("1 code", review._codes(1))
        self.assertEqual("2 codes", review._codes(2))

    def test_the_version_basis_of_one_code_says_fully_matches(self):
        proposal, before, approved = tc.padded([114, None, 114])
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved)
        self.assertEqual("the 1 distinct code fully matches isic_4", choice.basis)
        # The other direction: two codes "fully match".
        proposal, before, approved = tc.padded([114, 8530])
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved)
        self.assertEqual("the 2 distinct codes fully match isic_4", choice.basis)
        # One code that matches two versions (1320 is in isic_3 and isic_3.1).
        proposal, before, approved = tc.padded([1320])
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved)
        self.assertEqual("the 1 distinct code fully matches isic_3 and isic_3.1: the "
                         "earlier version", choice.basis)


if __name__ == "__main__":
    unittest.main()
