"""Industry and occupation in the run (build B2, spec S7).

Added (2026-10-01, B2 new constructions, stage 3). The owner approved the B2
spec on 2026-09-30: "Yes approve", and for E4: "yes! industrycag10 can be
derived deterministically form _isic... it should also use the letters
mapped to cat10 correctly... Make sure that p and q letters are
industrycat10 == 10". The other owner rulings of S7: "Yes, a full match of
the codes set isic_version"; "if full match for two version, lets say 100%
match for isic3 and isic 3.1, just use the earlier version"; "yes! agree
only when detailed is not avialable" (the broad fallback); "yes also! the
card should show that" (the comparison with a broad column); "Why do we need
to see the codes for industry and occupation?" and then "Yes" (the short
classification card).

Every column, code, label and value in here is invented. The run tests use
the invented survey of the whole run (run_fixtures.py) with invented
industry and occupation columns, and an approved lstatus that the test puts
in the store of the run. One scripted runner answers every session, so no
model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import payload_builder  # noqa: E402
import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
from test_constructions import pad_proposal  # noqa: E402
from test_schema_catalog import base, classification, classification_fallback, source  # noqa: E402
import test_section_session as session_tests  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
TOOL = section_session.CLASSIFICATION_TOOL


def text_of(lines):
    return "\n".join(ESCAPE.sub("", line) for line in lines)


# ---------------------------------------------------------------------------
# the version rule (code_built.version_rule)
# ---------------------------------------------------------------------------

def padded(codes, *, width=4, revision="isic_4", variable="industrycat_isic"):
    """An approved two-digit proposal over the invented column RawCode, the
    source column and the approved result column."""
    proposal = pad_proposal(variable, width=width, column="RawCode")
    proposal["domain"]["target_revision"] = revision
    before = {"RawCode": list(codes)}
    approved = [executor.constructions.pad_two_digit(code, width)[0] for code in codes]
    return proposal, before, approved


class TheVersionRuleTests(unittest.TestCase):
    def test_one_full_match_sets_the_version(self):
        # 0114 is in isic_4 only; 8530 is in isic_3, isic_3.1 and isic_4.
        proposal, before, approved = padded([114, 8530, None, 114])
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved)
        self.assertEqual(("isic_4", "isic_4", None), (choice.version, choice.declared,
                                                      choice.flag))
        self.assertEqual("the 2 distinct codes fully match isic_4", choice.basis)

    def test_two_full_matches_give_the_earlier_version(self):
        # 1320 and 1421 are in isic_3 and isic_3.1, not in isic_4.
        proposal, before, approved = padded([1320, 1421])
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved)
        self.assertEqual("isic_3", choice.version)
        self.assertEqual("the 2 distinct codes fully match isic_3 and isic_3.1: the "
                         "earlier version", choice.basis)
        self.assertEqual("the version rule gives isic_3, and the industrycat_isic "
                         "proposal declares isic_4", choice.flag)

    def test_no_full_match_keeps_the_declared_version(self):
        proposal, before, approved = padded([114, 9999])
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved)
        self.assertEqual(("isic_4", None), (choice.version, choice.flag))
        self.assertEqual("no version fully matches the 2 distinct codes: the declared "
                         "isic_4", choice.basis)

    def test_two_digit_codes_never_set_the_version(self):
        # 4500 is "Construction" in isic_3 and isic_3.1 and motor-vehicle trade
        # in isic_4. A two-digit result keeps the declared version (B2-D9).
        proposal = classification_fallback("industrycat_isic", detail=2)
        proposal["construction"]["mapping"][0].update(source_codes=["45"], target="4500")
        choice = code_built.version_rule("industrycat_isic", proposal,
                                         {"raw_value": ["45"]}, ["4500"])
        self.assertEqual(("isic_4", None), (choice.version, choice.flag))
        self.assertIn("not 4-digit detail", choice.basis)
        # The other direction: a copy of 4-digit codes is tested.
        detailed = classification("industrycat_isic")
        choice = code_built.version_rule("industrycat_isic", detailed,
                                         {"raw_value": ["0114"]}, ["0114"])
        # CHANGED (2026-10-01, B3 short fixes, F5): "fully match" became "fully
        # matches" for one code. Owner: "On the short-fix: yes do them".
        # Reason: F5, one row, one code.
        self.assertEqual("the 1 distinct code fully matches isic_4", choice.basis)

    def test_a_section_letter_column_keeps_the_declared_version(self):
        # The letters A to Q are in isic_3, isic_3.1 and isic_4 with other
        # meanings (C is Mining in isic_3), so they never set the version (C1).
        proposal = classification_fallback("industrycat_isic", "section_letter")
        choice = code_built.version_rule("industrycat_isic", proposal,
                                         {"raw_value": ["A", "C", "P"]}, ["A", "C", "P"])
        self.assertEqual(("isic_4", None), (choice.version, choice.flag))
        self.assertIn("section letters", choice.basis)

    def test_a_width_of_three_keeps_the_declared_version(self):
        proposal, before, approved = padded([114, 853], width=3)
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved)
        self.assertEqual(("isic_4", None), (choice.version, choice.flag))
        self.assertEqual("the codes are padded to 3 digits, and the lists hold "
                         "4-digit codes: the declared isic_4", choice.basis)

    def test_the_isco_versions(self):
        # 1111 is in isco_2008 only; 5120 is in isco_1988 and isco_2008.
        proposal, before, approved = padded([1111, 5120], revision="isco_2008",
                                            variable="occup_isco")
        choice = code_built.version_rule("occup_isco", proposal, before, approved)
        self.assertEqual(("isco_2008", None), (choice.version, choice.flag))
        # 0120 is in isco_1968 only: the rule gives isco_1968 and flags it.
        proposal, before, approved = padded([120], revision="isco_2008",
                                            variable="occup_isco")
        choice = code_built.version_rule("occup_isco", proposal, before, approved)
        self.assertEqual("isco_1968", choice.version)
        self.assertIsNotNone(choice.flag)


class TheBroadMapTests(unittest.TestCase):
    def broad(self, column="Section", strategy="recode_or_standardize"):
        proposal = base("industrycat10")
        proposal["sources"] = [source(column, "provided_classification")]
        proposal["construction"] = {
            "strategy": strategy, "source_id": column,
            "mapping": [{"source_codes": ["A"], "target": 1, "evidence_refs": ["e1"]}],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "The invented sections."}
        return proposal

    def test_the_map_of_another_column_serves_the_comparison(self):
        detail = pad_proposal(column="RawCode")
        found = code_built.broad_map(self.broad(), detail)
        self.assertEqual(("Section", ({"source_codes": ["A"], "target": 1},)),
                         (found.source, found.mapping))
        self.assertEqual([{"source_codes": ["A"], "target": 1}],
                         code_built.model_map(self.broad(), "Section"))
        # The other direction: the detailed column itself, an unresolved
        # proposal and a copy give no comparison.
        self.assertIsNone(code_built.broad_map(self.broad("RawCode"), detail))
        unresolved = self.broad()
        unresolved["status"] = "unresolved"
        self.assertIsNone(code_built.broad_map(unresolved, detail))
        copied = self.broad()
        copied["construction"] = {"strategy": "direct_copy", "source_id": "Section"}
        self.assertIsNone(code_built.broad_map(copied, detail))
        self.assertIsNone(code_built.model_map(self.broad(), "Other"))

    def test_the_scope_of_the_detailed_proposal_with_its_parts(self):
        detail = pad_proposal(column="RawCode")
        detail["scope"]["applies_if"] = {"all": [
            {"input": {"gld_variable": "lstatus"}, "operator": "eq", "value": 1},
            {"input": {"source_id": "Worker"}, "operator": "eq", "value": 1}]}
        detail["sources"].append(source("Worker"))
        detail["dependencies"] = ["lstatus"]
        detail["dependency_revisions"] = {"lstatus": "a" * 64}
        parts = code_built.scope_of(detail)
        self.assertEqual(detail["scope"], parts["scope"])
        self.assertEqual([source("Worker")], parts["sources"])
        self.assertEqual((["lstatus"], {"lstatus": "a" * 64}),
                         (parts["dependencies"], parts["dependency_revisions"]))
        self.assertEqual(([], []), (parts["questions"], parts["bindings"]))


# ---------------------------------------------------------------------------
# the classification tool of the fill (section_session)
# ---------------------------------------------------------------------------

class TheFillToolTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.columns = {"hhid": [1, 1, 2, 2], "pid": [1, 2, 1, 2],
                        "Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1],
                        "district_name": ["Northside", "Southside", "Northside", ""],
                        "income": [111.0, 4510.0, float("nan"), 111.0]}

    def fill(self, variables, requests):
        build = geo.write_geo_payload(self, variables=variables)
        find = geo.batch_find()
        # CHANGED (2026-10-01, B3, R7): the shortlist of industrycat_isic
        # holds district_name too (it held only income). Owner: "Yes it
        # should accept only industry and occupation..." Reason: R7 refuses a
        # column that the find did not shortlist before the code guard runs,
        # so the column of names must be on the shortlist for the third call
        # of test_the_industry_batch_gets_the_tool_and_a_count_of_codes to
        # reach the code guard. The assertions do not change.
        find["shortlist"]["industrycat_isic"] = {"columns": ["income", "district_name"],
                                                 "question_ids": []}
        find["shortlist"] = {name: find["shortlist"][name] for name in variables}
        runners: list = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(variables), find=find,
            batch_id="b1", runner_factory=geo.factory(runners, requests),
            column_loader=lambda: self.columns)
        return runners[0]

    def call(self, column="income", width=4):
        return (TOOL, {"classification": "isic", "column": column, "width": width,
                       "documented_version": "isic_4"})

    def test_the_industry_batch_gets_the_tool_and_a_count_of_codes(self):
        runner = self.fill(("industrycat_isic", "urban"),
                           [[self.call()], [self.call()], [self.call("district_name")]])
        self.assertIn(TOOL, [tool["name"] for tool in runner.tools])
        self.assertIn("analyze_gld_classification", runner.system)
        reply = runner.replies[0][0]
        self.assertEqual(4, reply["width"])
        self.assertEqual({"nonmissing_cases": 3, "distinct_codes": 2,
                          "observed_lengths": [3, 4], "minimum_code": "111",
                          "maximum_code": "4510"}, reply["code_shape"])
        # The answer holds codes, list labels and counts: no other value of
        # the column reaches the model.
        self.assertNotIn("Northside", json.dumps(runner.replies))
        # A repeated call is no progress, and a column of names is refused.
        session = runner.dispatch.__self__
        self.assertEqual("refused", runner.replies[2][0]["status"])
        self.assertIn("not classification codes", runner.replies[2][0]["reason"])
        self.assertEqual(2, session.consecutive_no_progress)

    def test_the_geography_batch_has_no_tool(self):
        runner = self.fill(("subnatid1", "urban"), [[self.call()]])
        self.assertNotIn(TOOL, [tool["name"] for tool in runner.tools])
        self.assertNotIn("analyze_gld_classification", runner.system)
        # CHANGED (2026-10-02, document access): a call of a tool that the
        # request does not offer gets one refusal that names the tools of
        # the session, and it counts as no progress, as the failed call did.
        # Owner addition, 2026-10-02 ("Those fixes make sense, please
        # continue"): "A call of a tool that is not offered gets one plain
        # refusal that names the tools the session has".
        reply = runner.replies[0][0]
        self.assertEqual("refused", reply["status"])
        self.assertIn("This session does not offer that tool. Its tools are: ",
                      reply["reason"])
        self.assertIn("submit_variable_proposal", reply["reason"])
        self.assertNotIn(TOOL, reply["reason"])
        self.assertEqual(1, runner.dispatch.__self__.consecutive_no_progress)

    def test_the_counts_are_plain_whole_numbers(self):
        import numpy  # noqa: PLC0415

        counts = section_session.classification_counts(
            [numpy.float64(111.0), numpy.int64(111), "0111", None, float("nan"), ""])
        self.assertEqual({"111": 2, "0111": 1}, counts)
        self.assertTrue(all(type(value) is int for value in counts.values()))
        with self.assertRaises(section_session.SectionSessionError):
            section_session.classification_counts(["Alice"])


# ---------------------------------------------------------------------------
# the run of the industry and occupation agents
# ---------------------------------------------------------------------------

LSTATUS = [1, 3, 1, 3]


def policy(answers):
    """A key answer for each card prompt "<name> > ". A card with no answer
    left gets [k].

    CHANGED (2026-10-01, B4b item 15): the helper answered "reviewed" to the
    confirmation. The "Type reviewed" prompt is gone, so the helper now fails
    when it comes back. Owner, 2026-10-01: "Can we also remove the checker in
    the output? we dont need that". The spec: "The "Type reviewed" prompt goes
    away."
    """
    queues = {name: list(items) for name, items in answers.items()}
    lines: list[str] = []
    asked: list[str] = []

    def ask(prompt):
        if prompt.startswith("Type reviewed"):
            raise AssertionError("The Type reviewed prompt is gone (B4b item 15).")
        else:
            name = prompt.split(" ")[0]
            asked.append(name)
            queue = queues.get(name)
            answer = queue.pop(0) if queue else "k"
        lines.append(prompt + answer)
        # CHANGED (2026-10-26, screen layout): the guard against a run that
        # asks with no end counts the printed lines, and a card has more
        # lines now (a blank line before each block, one bullet for each
        # note and each route). It was 200 lines; it is 400. The number of
        # questions does not change.
        # CHANGED (2026-11-12, join of release 24): 800 lines. The card
        # spacing adds blank lines and wraps prose at 72 columns, so a run
        # with a review at its end prints 444 lines for 11 questions
        # (test_derived_card_talk). The number of questions does not change.
        if len(lines) > 800:
            raise AssertionError("The run asked too many questions.")
        return answer

    return ask, lines, asked


def with_lstatus(proposal, opening):
    """The scope lstatus == 1 with its pin from the opening (invented).

    CHANGED (2026-10-26, cards at the end): a payload of the whole run lists
    an lstatus with no approval yet as a deferred dependency. The scripted
    agent then sends no pin, as the task tells a model ("Do not invent
    dependency revisions"), and the transport writes the pin DRAFT. With an
    approved lstatus the pin comes from the opening, as before. This is a
    change of the scripted agent only; no assertion changed."""
    pins = opening["shared_payload"]["approved_dependencies"]
    proposal["scope"]["applies_if"] = {"input": {"gld_variable": "lstatus"},
                                       "operator": "eq", "value": 1}
    proposal["dependencies"] = ["lstatus"]
    proposal["dependency_revisions"] = (
        {"lstatus": pins["lstatus"]["result_revision"]} if "lstatus" in pins else {})
    return proposal


def industry_codes(opening, *, basis="documented", column="IndCode"):
    proposal = with_lstatus(pad_proposal("industrycat_isic", basis=basis,
                                         column=column), opening)
    return proposal


def occupation_codes(opening, *, revision="isco_2008"):
    proposal = with_lstatus(pad_proposal("occup_isco", column="OccCode"), opening)
    proposal["domain"]["target_revision"] = revision
    proposal["domain"]["inspection_request"]["reference_revisions"] = [revision]
    return proposal


def broad_recode(variable, column, mapping):
    proposal = base(variable)
    proposal["sources"] = [source(column, "provided_classification")]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": column,
                             "page": None, "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": column,
        "mapping": [{"source_codes": [code], "target": target, "evidence_refs": ["e1"]}
                    for code, target in mapping],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "The invented NSO sections to the GLD groups."}
    return proposal


class ClassificationRunCase(rf.RunCase):
    """The invented survey of the whole run with invented industry and
    occupation columns, and an approved lstatus in the store of the run.

    IndCode holds 3-digit and 4-digit codes with a lost leading zero (114 is
    0114). IndSection is an invented NSO section column (isic_4 letters), and
    OccCode holds 4-digit occupation codes. Rows 1 and 3 are employed."""

    extra = {"IndCode": [114, 4510, 8530, 4510],
             "IndSection": ["A", "", "P", ""],
             "OccCode": [1111, 9999, 5120, 9999]}

    def setUp(self):
        real = rf.payload_fixtures.PayloadBuilderTests.plant
        columns = dict(self.extra)

        def plant(case, *, extra_columns=None, **options):
            return real(case, extra_columns={**(extra_columns or {}), **columns},
                        **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "plant", plant):
            super().setUp()
        self.state = section_run.RunState()
        confirmation = plan_choices.confirmed_dataset_confirmation(self.survey)
        payload = payload_builder.build_and_persist_payload(
            self.survey, section="DEM", assigned_variables=("age",),
            confirmation=confirmation)
        self.state.approved.add("lstatus", list(LSTATUS), {
            "survey_id": "TST_2024_LFS", "input_revision": payload.input_revision,
            "shared_payload_sha256": "a" * 64,
            "result_revision": executor._result_revision(LSTATUS, "lstatus"),
            "approval_scope": "complete"})
        self.script = rf.RunScript()
        self.script.find_columns.update({
            "industrycat_isic": ["IndCode"], "industrycat10": ["IndSection"],
            "occup_isco": ["OccCode"]})
        self.script.proposals.update({
            "industrycat_isic": industry_codes,
            "industrycat10": lambda opening: broad_recode(
                "industrycat10", "IndSection", [("A", 1), ("P", 10)]),
            "occup_isco": occupation_codes,
        })

    def run_agent(self, section, answers):
        ask, lines, asked = policy(answers)
        screen = plan_page.Screen(say=lines.append, ask=ask)
        code = section_run.run_agent(self.survey, section, screen=screen,
                                     state=self.state,
                                     runner_factory=self.script.factory)
        return code, text_of(lines), asked

    def attempt(self, variable):
        pointer = json.loads((self.work / "variables" / variable
                              / "current.json").read_text())
        return self.work / pointer["attempt_ref"]

    def card(self, text, variable):
        """The card of one variable: from its title to its key prompt.

        CHANGED (2026-10-02, card titles): the title line is
        rf.plain_title([variable]), for example "Labour (IND) 3/4 -
        isic_version", and it ended "TST_2024_LFS - <variable>". Owner,
        2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
        variable?".

        CHANGED (2026-10-04, build D2b): the card of industrycat_isic or
        occup_isco holds its version too (the version pair), so its title
        names both and its key prompt is the prompt of the detailed
        variable. For a detailed variable or a version, the helper takes
        the pair card when the text has one, else the card of the one
        variable. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important"."""
        partner = schema_catalog.VERSION_PARTNERS.get(variable)
        detail = variable if variable in code_built.VERSION_OF else partner
        if detail in code_built.VERSION_OF:
            pair = f"\n{rf.plain_title([detail, code_built.VERSION_OF[detail]])}\n"
            if pair in text:
                start = text.index(pair) + 1
                return text[start:text.index(f"\n{detail} > ", start)]
        start = text.index(f"\n{rf.plain_title([variable])}\n") + 1
        return text[start:text.index(f"\n{variable} > ", start)]

    def task(self, variable):
        return json.loads((self.attempt(variable) / "task.json").read_text())


class TheIndustryRunTests(ClassificationRunCase):
    ANSWERS = {"industrycat_isic": ["a"], "isic_version": ["a"],
               "industrycat10": ["a"], "industrycat4": ["a"]}

    def test_the_version_and_the_derived_industrycat10_by_code(self):
        code, text, asked = self.run_agent("IND", self.ANSWERS)
        self.assertEqual("done", code, text)
        # CHANGED (2026-10-04, build D2b): isic_version is on the card of
        # industrycat_isic, and [a] there approves both, so no card asks
        # for isic_version. The list held "isic_version" after
        # "industrycat_isic". Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        self.assertEqual(["industry_orig", "industrycat_isic", "industrycat10",
                          "industrycat4"], asked)
        self.assertIn("isic_version approved", text)
        # The fill batch holds no version (B2 plan, section 4.2).
        fill = next(item for item in self.script.sessions
                    if item.get("kind") == "section_fill_task")
        # industry_orig is no_source here, so it leaves the batch too.
        self.assertEqual(["industrycat_isic", "industrycat10"],
                         [task["variable"] for task in fill["opening"]["tasks"]["variables"]])
        # The short classification card: the rule, the version with its
        # match share, and the codes outside the list (none here).
        card = self.card(text, "industrycat_isic")
        # CHANGED (2026-11-04, card spacing): the rule line wraps at 72
        # columns, so the test reads the words of the card with one space
        # between two words. It read the card text, where the rule was on
        # one line. Owner, 2026-11-04: "Need more white space in that card.
        # Its all packed text."
        self.assertIn("pad IndCode to 4 (documented: column label), first two "
                      "digits + 00", " ".join(card.split()))
        self.assertIn("version isic_4 (declared): 2 of 2 codes, 2 of 2 people", card)
        self.assertIn("every code is in the isic_4 list", card)
        self.assertIn("template line: industrycat_isic is blank where lstatus is not 1",
                      card)
        self.assertNotIn("classification_reference", card)
        # The version: code set it from the full match.
        # CHANGED (2026-10-04, build D2b): the version shows on the card of
        # industrycat_isic (the version pair). The test read the card of
        # isic_version: "computed by code", 'every row in scope gets "isic_4"
        # (ISIC Revision 4)' and "basis: the 2 distinct codes fully match
        # isic_4". The pair card states the same version and the same basis,
        # and the version attempt is still code-built. Owner, 2026-10-04:
        # "1 2 6 7 ... I think pretty much they are all important".
        card = self.card(text, "isic_version")
        self.assertTrue(card.startswith(rf.plain_title(["industrycat_isic",
                                                        "isic_version"])), card)
        self.assertNotIn("proposal: proposed", card)
        self.assertIn('version: "isic_4" (ISIC Revision 4), set by code from the codes',
                      card)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("* version basis  the 2 distinct codes fully match isic_4",
                      card)
        self.assertEqual("code_built", self.task("isic_version")["origin"])
        # The derived card: the same universe line as the detailed card, the
        # map of the version, and the comparison with the NSO section.
        card = self.card(text, "industrycat10")
        # CHANGED (2026-11-04, card spacing): the line wraps at 72 columns,
        # so the test reads the words with one space between two words. It
        # read the card text, where the line was whole. Owner, 2026-11-04:
        # "Need more white space in that card. Its all packed text."
        self.assertIn("industrycat10 from industrycat_isic (isic_4): division to "
                      "section to GLD group", " ".join(card.split()))
        # CHANGED (2026-10-02, one fact a line): "universe       lstatus == 1"
        # in place of "universe: lstatus == 1 · ... people asked". Owner,
        # 2026-10-02: "Card universe line two lines yes".
        # CHANGED (2026-10-08, the lstatus universe, check round 1): the test
        # asserted "universe       lstatus == 1". industrycat10 has the
        # template line "lstatus != 1", and the run has the approved lstatus,
        # so the universe line names the group with the lstatus label. The
        # scope of the proposal is the group, so no words follow. Owner,
        # 2026-10-08: "the universe for potential_lf and nlfreason should be
        # the out of labor force". The detailed card below has the same line.
        self.assertIn("universe       employed (lstatus = 1)", card)
        self.assertIn("compared with IndSection (the model's map): 2 agree, 0 give "
                      "another group, 0 not in the map", " ".join(card.split()))
        self.assertNotIn("broad fallback", card)
        detail = self.card(text, "industrycat_isic")
        universe = r"universe {7}.*\n.*(?:people|rows) asked +[\d,]+"
        self.assertEqual(re.search(universe, detail).group(0),
                         re.search(universe, card).group(0))
        task = self.task("industrycat10")
        self.assertEqual("code_built", task["origin"])
        self.assertTrue(task["model_attempt"])
        result = json.loads((self.attempt("industrycat10") / "result.json").read_text())
        self.assertEqual({"industrycat_isic", "isic_version", "lstatus"},
                         set(result["approved_inputs"]))
        # P (division 85 in isic_4) gives 10, and A gives 1.
        self.assertEqual([1, None, 10, None], self.state.approved.column("industrycat10"))
        # The automatic card follows its parent.
        self.assertIn("industrycat4", asked)

    def test_a_skipped_detailed_code_gives_the_broad_fallback(self):
        code, text, _asked = self.run_agent("IND", {"industrycat_isic": ["k"],
                                                    "industrycat10": ["a"]})
        self.assertEqual("done", code, text)
        card = self.card(text, "industrycat10")
        self.assertIn("broad fallback: no detailed code", card)
        self.assertIn("recode IndSection to industrycat10", card)
        self.assertIsNone(self.task("industrycat10").get("origin"))
        # CHANGED (2026-10-04, build D2b): [k] on the pair card skips the
        # version too, so isic_version has no "waits for industrycat_isic"
        # card. The test asserted that card. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        self.assertIn("isic_version skipped for now", text)
        self.assertEqual("skipped", section_run.proposal_review.outcome(
            self.attempt("isic_version")))
        self.assertNotIn("isic_version", self.state.approved)

    def test_a_skipped_version_gives_waits_for_isic_version(self):
        # CHANGED (2026-10-04, build D2b): [a] on the pair card approves the
        # version, so a version card exists only when code cannot set the
        # version. The test now makes code set none (version_proposal gives
        # None, as for an assembled isic_version and isic_version_src); the
        # version keeps its own card, and [k] there skips it. The answers
        # and the assertions do not change. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        with mock.patch.object(code_built, "version_proposal",
                               lambda *_args, **_kwargs: None):
            code, text, asked = self.run_agent("IND", {"industrycat_isic": ["a"],
                                                       "isic_version": ["k"]})
        self.assertEqual("done", code, text)
        card = self.card(text, "industrycat10")
        self.assertIn("waits for isic_version", card)
        self.assertNotIn("broad fallback", card)
        task = self.task("industrycat10")
        self.assertEqual(("waits_for", "isic_version"), (task["origin"], task["waits_for"]))
        # No model call for the waits card: the one fill ran before the cards.
        self.assertEqual(1, self.script.kinds().count("section_fill_task"))

    def test_a_changed_result_derives_again_with_the_model_map(self):
        code, _text, _asked = self.run_agent("IND", self.ANSWERS)
        self.assertEqual("done", code)
        first = self.attempt("industrycat10")
        # A rerun with a fresh store: the replay of the derived approval is
        # made to differ once, so the run writes "the approved result
        # changed" and code derives the variable again.
        lstatus = self.state.approved.identity("lstatus")
        self.state = section_run.RunState()
        self.state.approved.add("lstatus", list(LSTATUS), lstatus)
        real = section_run.approved_columns.adopt
        changed: list[str] = []

        def adopt(survey, payload, attempt, **options):
            if Path(attempt).parent.parent.name == "industrycat10" and not changed:
                changed.append(Path(attempt).name)
                return section_run.approved_columns.CHANGED, []
            return real(survey, payload, attempt, **options)

        with mock.patch.object(section_run.approved_columns, "adopt", adopt):
            code, text, asked = self.run_agent("IND", {"industrycat10": ["a"]})
        self.assertEqual("done", code, text)
        self.assertEqual([first.name], changed)
        self.assertEqual(["industrycat10"], asked)
        raw = self.card(text, "industrycat10")
        card = " ".join(raw.split())
        # CHANGED (2026-10-02, card cuts): "computed by code" on its own line,
        # with no "proposal: proposed". Owner, 2026-10-02: "Yes to the four
        # options in screen report".
        self.assertRegex(raw, r"(?m)^ {11}computed by code$")
        self.assertNotIn("proposal: proposed", raw)
        self.assertIn("compared with IndSection (the model's map): 2 agree", card)
        task = self.task("industrycat10")
        self.assertEqual(json.loads((first / "task.json").read_text())["model_attempt"],
                         task["model_attempt"])
        self.assertEqual("approved", section_run.proposal_review.outcome(
            self.attempt("industrycat10")))

    def test_a_disagreement_with_the_broad_column_is_counted(self):
        self.script.proposals["industrycat10"] = lambda opening: broad_recode(
            "industrycat10", "IndSection", [("A", 2)])
        code, text, _asked = self.run_agent("IND", self.ANSWERS)
        self.assertEqual("done", code, text)
        card = " ".join(self.card(text, "industrycat10").split())
        self.assertIn("flag compared with IndSection (the model's map): 0 agree, 1 "
                      "give another group, 1 not in the map", card)

    def test_an_undecided_width_flags_the_pad_direction_codes(self):
        self.script.proposals["industrycat_isic"] = lambda opening: industry_codes(
            opening, basis="undecided")
        code, text, _asked = self.run_agent("IND", self.ANSWERS)
        self.assertEqual("done", code, text)
        card = self.card(text, "industrycat_isic")
        self.assertIn("pad IndCode to 4 (undecided: column label)", card)
        # CHANGED (2026-10-01, B3 short fixes, F5): "1 codes" became "1 code".
        # Owner: "On the short-fix: yes do them". Reason: F5, one row, one code.
        self.assertIn("flag the pad direction decides the division of 1 code "
                      "(1 person): 114", card)


class TheEarlierVersionTests(ClassificationRunCase):
    # 1320 and 1421 are in isic_3 and isic_3.1 and not in isic_4. Their
    # two-digit codes 1300 and 1400 are in every one of the three lists.
    extra = {**ClassificationRunCase.extra, "IndCode": [1320, 4510, 1421, 4510],
             "IndSection": ["", "", "", ""]}

    def test_a_version_rule_that_differs_from_the_declared_flags_both(self):
        code, text, _asked = self.run_agent("IND", TheIndustryRunTests.ANSWERS)
        self.assertEqual("done", code, text)
        card = self.card(text, "isic_version")
        # CHANGED (2026-10-04, build D2b): the version is on the pair card,
        # so its line is 'version: "isic_3" (ISIC Revision 3), set by code
        # from the codes'; it was 'every row in scope gets "isic_3" (ISIC
        # Revision 3)' on the card of isic_version. The basis and the flag
        # stay. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        self.assertIn('version: "isic_3" (ISIC Revision 3), set by code from the codes',
                      card)
        # CHANGED (2026-10-04, build D2b): the line "version basis: ..." folds
        # on the pair card, so the basis is read from the card with its line
        # breaks joined; the words do not change.
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("basis the 2 distinct codes fully match isic_3 and isic_3.1: "
                      "the earlier version", " ".join(card.split()))
        self.assertIn("flag the version rule gives isic_3, and the industrycat_isic "
                      "proposal declares isic_4", " ".join(card.split()))
        self.assertIn("industrycat10 from industrycat_isic (isic_3)",
                      self.card(text, "industrycat10"))
        # Division 13 and 14 are section C (mining) in isic_3: group 2.
        self.assertEqual([2, None, 2, None], self.state.approved.column("industrycat10"))
        # The other direction: a rule that equals the declared version has no
        # flag (TheIndustryRunTests).
        self.assertIsNone(self.task("industrycat10").get("flag"))


class TheUnmatchedCodeTests(ClassificationRunCase):
    # The invented code 400 is 0400 with its lost leading zero: division 04,
    # which isic_4 does not have, so 0400 is not in the isic_4 list.
    extra = {**ClassificationRunCase.extra, "IndCode": [114, 4510, 400, 4510]}

    def test_a_code_outside_the_list_fails_and_the_card_lists_it(self):
        code, text, _asked = self.run_agent("IND", {"industrycat_isic": ["a", "k"]})
        self.assertEqual("done", code, text)
        card = self.card(text, "industrycat_isic")
        self.assertIn("version isic_4 (declared): 1 of 2 codes, 1 of 2 people", card)
        self.assertIn("codes not in the isic_4 list:", card)
        self.assertRegex(card, r"\n +0400 +1 person")
        self.assertNotIn("every code is in", card)
        self.assertRegex(card, r"classification reference")
        self.assertIn("A fail result cannot be approved.", text)
        # The code stays in the result (decision B2-D5).
        result = json.loads((self.attempt("industrycat_isic") / "result.json")
                            .read_text())
        self.assertEqual(0, result["diagnostics"]["unmapped_rows"])


class TheOccupationRunTests(ClassificationRunCase):
    def test_the_derived_occup_from_the_first_digit(self):
        code, text, asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "isco_version": ["a"], "occup": ["a"],
            "occup_skill": ["a"]})
        self.assertEqual("done", code, text)
        # CHANGED (2026-10-04, build D2b): isco_version is on the card of
        # occup_isco, so no card asks for it; the list held "isco_version".
        # The basis is on the pair card. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        self.assertEqual(["occup_orig", "occup_isco", "occup", "occup_skill"], asked)
        self.assertIn("isco_version approved", text)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("* version basis  the 2 distinct codes fully match isco_2008",
                      self.card(text, "isco_version"))
        card = self.card(text, "occup")
        self.assertIn("occup from the first digit of occup_isco (isco_2008)", card)
        # 1111 gives 1 and 5120 gives 5.
        self.assertEqual([1, None, 5, None], self.state.approved.column("occup"))

    def test_isco_1968_gives_the_unresolved_card(self):
        self.script.proposals["occup_isco"] = lambda opening: occupation_codes(
            opening, revision="isco_1968")
        # CHANGED (2026-10-01, B3, R2): the stand-in takes keywords too
        # (it took positional arguments only). Owner: "Yes, the documented
        # version wins!" Reason: version_step gives version_rule the
        # documented version as keywords. The assertions do not change.
        with mock.patch.object(code_built, "version_rule",
                               lambda *_args, **_kwargs: code_built.VersionChoice(
                                   "isco_1968", "isco_1968", "invented basis", None)):
            code, text, _asked = self.run_agent("OCC", {
                "occup_isco": ["a"], "isco_version": ["a"]})
        self.assertEqual("done", code, text)
        card = self.card(text, "occup")
        # CHANGED (2026-10-26, screen layout): a line wider than the block
        # wraps at its words, so the words are read with the line breaks
        # joined; the words do not change.
        self.assertIn("the first-digit rule holds for ISCO-88 and ISCO-08 only",
                      " ".join(card.split()))
        self.assertIn("proposal: unresolved", card)
        # CHANGED (2026-10-20, the derivation fallback): the origin is
        # derive_refused, and it was cannot_run. The agent gave no occup
        # proposal here (no_source), so the card is still unresolved, but its
        # NOTES no longer say "needed: A later version of the app", and its
        # [s] opens the conversation (test_derive_fallback.py). Owner,
        # 2026-10-20, issue 2: "Yes".
        self.assertEqual(section_run.DERIVE_REFUSED, self.task("occup")["origin"])
        self.assertNotIn("A later version of the app", card)


if __name__ == "__main__":
    unittest.main()
