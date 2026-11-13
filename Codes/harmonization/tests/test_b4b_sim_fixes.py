"""The faults that the free simulation of build B4b found (landing step L4).

Added (2026-10-01, B4b simulation fixes). The owner approved build B4b on
2026-10-01 ("yes approve"). The free simulation of landing step L4 found
four faults in it. Each fix makes B4b do what the owner approved:

* F1. band_midpoint (B4b item 17) reads the approved empstat, but the
  reference check refused a proposal that listed empstat in dependencies:
  "No condition, expression or derived_source uses these dependencies:
  empstat". On GEO this used the only repair of wage_no_compen.
* F2. "of which answered anyway" counted a filter column (Employed, which a
  printed filter of B8 reads), so the GEO wage cards showed 30,195 and
  37,605. The count must mean what its label says. Owner, 2026-09-30: "lets
  also show asked but outside the universe and show it under not asked".
* F3. Only the plan page of a first run gave the request maximum ("at most
  200 requests in all"). A resumed run gave none.
* F4. "codes used" cut a long column name ("G5_Type_of_employ..."), and the
  route table folded a column name in the middle ("G5_Type_of_emp",
  "loyment_sought"), against the owner's "no cut" items 20, 21 and 24:
  "can we just show as many lines".

Every survey, column, value and label in here is invented. No model call and
no network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import textwrap
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport as transport  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import survey_run  # noqa: E402
import test_approved_columns as tac  # noqa: E402
import test_band_midpoint as bands  # noqa: E402
import test_card_layout as layout  # noqa: E402
import test_payload_rebuild as rebuild  # noqa: E402
from test_schema_catalog import source  # noqa: E402

NAN = float("nan")
PIN = "e" * 64
UNUSED = "No condition, expression or derived_source uses these dependencies"


def listed(proposal: dict) -> dict:
    """The proposal with empstat in dependencies and no pins, as a model may
    send it."""
    proposal = copy.deepcopy(proposal)
    proposal["dependencies"] = [*proposal["dependencies"], "empstat"]
    proposal["dependency_revisions"] = {}
    return proposal


def empstat_scope(proposal: dict) -> dict:
    """The proposal with a scope that names the approved empstat. The
    condition reads the declared column, so empstat stays a dependency."""
    proposal = copy.deepcopy(proposal)
    proposal["scope"]["applies_if"] = {
        "input": {"gld_variable": "empstat"}, "operator": "in", "value": [1, 2]}
    proposal["dependencies"] = ["empstat"]
    proposal["dependency_revisions"] = {}
    return proposal


# ---------------------------------------------------------------------------
# F1. A band_midpoint proposal that lists empstat
# ---------------------------------------------------------------------------

class TheReferenceCheckTests(unittest.TestCase):
    """schema_catalog.validate_proposal with and without empstat."""

    def test_both_forms_are_accepted(self):
        proposal = bands.band_proposal()
        proposal["dependencies"] = ["empstat"]
        proposal["dependency_revisions"] = {"empstat": PIN}
        catalog.validate_proposal(proposal, available_columns={"wband"})
        # The other form: code reads the approved empstat all the same.
        catalog.validate_proposal(bands.band_proposal(), available_columns={"wband"})
        self.assertEqual(("empstat",), catalog.operation_reads(proposal))

    def test_an_unused_dependency_is_still_refused(self):
        # The other direction: the rule still stops a dependency that nothing
        # uses. On a band proposal, age is not read by the operation.
        proposal = bands.band_proposal()
        proposal["dependencies"] = ["empstat", "age"]
        proposal["dependency_revisions"] = {"empstat": PIN, "age": PIN}
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(proposal, available_columns={"wband"})
        self.assertIn(UNUSED + ": age.", str(caught.exception))
        self.assertNotIn("empstat", str(caught.exception))
        # A wage proposal with no operation does not read empstat, so a
        # listed empstat is refused there.
        exact = bands.band_proposal()
        exact["construction"] = {
            "strategy": "direct_copy", "source_id": "wband",
            "conversion": "lossless_numeric", "evidence_refs": ["e1"],
            "explanation": "Invented exact amount."}
        exact["dependencies"] = ["empstat"]
        exact["dependency_revisions"] = {"empstat": PIN}
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(exact)
        self.assertIn(UNUSED + ": empstat.", str(caught.exception))
        self.assertEqual((), catalog.operation_reads(exact))
        # An operation outside its variable reads nothing.
        moved = bands.band_proposal()
        moved["variable"] = "unitwage"
        self.assertEqual((), catalog.operation_reads(moved))


class TheTransportTests(unittest.TestCase):
    """The fill session: one saved form for both forms of the proposal."""

    def session(self, approved=("empstat",)):
        proposal = bands.band_proposal()
        return transport.ProposalDraftSession(
            expected_variable="wage_no_compen",
            proposal_schema=transport.load_output_schema("wage_no_compen"),
            available_columns=["wband"],
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            expected_dependency_revisions={name: PIN for name in approved},
        )

    @staticmethod
    def envelope(proposal):
        return {"variable": "wage_no_compen", "proposal": proposal}

    def test_both_forms_give_the_same_saved_proposal(self):
        left_out, _ = self.session().submit(self.envelope(bands.band_proposal()))
        named, _ = self.session().submit(
            self.envelope(listed(bands.band_proposal())))
        self.assertEqual(left_out, named)
        self.assertEqual(([], {}), (named["dependencies"],
                                    named["dependency_revisions"]))
        # The other direction: a condition reads the declared column, so
        # empstat stays, with the trusted pin.
        proposal, _ = self.session().submit(
            self.envelope(empstat_scope(bands.band_proposal())))
        self.assertEqual(["empstat"], proposal["dependencies"])
        self.assertEqual({"empstat": PIN}, proposal["dependency_revisions"])
        # Without an approval that proposal is still refused for repair.
        # CHANGED (2026-10-27, check audit): one message now names every
        # fault, so the refusal also names the dependency with no approved
        # result at /dependencies. The assertion was the one location
        # /dependency_revisions.
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            self.session(approved=()).submit(
                self.envelope(empstat_scope(bands.band_proposal())))
        self.assertEqual(("/dependency_revisions", "/dependencies"),
                         caught.exception.locations)
        self.assertIn(transport._UNAPPROVED_DEPENDENCY, str(caught.exception))

    def test_a_listed_empstat_without_an_approval_is_accepted(self):
        # A skipped empstat: the proposal is accepted with no repair, and the
        # run then gives "waits for empstat" (decision D3).
        proposal, _ = self.session(approved=()).submit(
            self.envelope(listed(bands.band_proposal())))
        self.assertEqual([], proposal["dependencies"])

    # CHANGED (2026-10-27, check audit): code writes the list of
    # dependencies from the proposal, so an unused name goes with no
    # refusal. The test was test_another_unused_dependency_is_refused, and it
    # asserted the refusal UNUSED + ": lstatus.". Owner, 2026-10-26: "Stop
    # being so anal."
    def test_another_unused_dependency_is_dropped(self):
        proposal = bands.band_proposal()
        proposal["dependencies"] = ["empstat", "lstatus"]
        accepted, _ = self.session(approved=("empstat", "lstatus")).submit(
            self.envelope(proposal))
        self.assertEqual(([], {}), (accepted["dependencies"],
                                    accepted["dependency_revisions"]))


class TheExecutorTests(unittest.TestCase):

    def test_the_operation_reads_a_declared_empstat(self):
        # A condition names empstat, so the column comes as a declared
        # dependency. Before, the operation gave "The approved empstat
        # column is unavailable".
        proposal = empstat_scope(bands.band_proposal())
        proposal["dependency_revisions"] = {"empstat": PIN}
        execution = executor.execute_variable(
            proposal, {"wband": [1, 2, 3, NAN]}, column_types={"wband": "numeric"},
            dependency_columns={"empstat": [1, 1, 3, 2]},
            dependency_revisions={"empstat": PIN})
        self.assertEqual([500.0, 1500.0, None, 0.0],
                         execution.result.after["wage_no_compen"])
        # The other form: the approved column, as before.
        execution = executor.execute_variable(
            bands.band_proposal(), {"wband": [1, 2, 3, NAN]},
            column_types={"wband": "numeric"},
            approved_columns={"empstat": [1, 1, 3, 2], "lstatus": [1, 1, 1, 1]})
        self.assertEqual([500.0, 1500.0, 2000.0, 0.0],
                         execution.result.after["wage_no_compen"])
        # With neither, the operation stops.
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "The approved empstat column is unavailable"):
            executor.execute_variable(
                bands.band_proposal(), {"wband": [1]},
                column_types={"wband": "numeric"},
                approved_columns={"lstatus": [1]})


class ThePromptTests(unittest.TestCase):

    def test_the_prompt_says_what_to_do_with_empstat(self):
        text = " ".join(section_session.FILL_PROMPT.read_text(encoding="utf-8").split())
        # CHANGED (2026-10-27, check audit): the runtime writes the list of
        # dependencies now, so the prompt says so. The assertion was "so
        # leave empstat out of `dependencies`. List it only when a condition
        # of the proposal uses it."
        self.assertIn("Code reads the approved empstat itself, and the runtime lists "
                      "empstat in `dependencies` only when a condition of the "
                      "proposal uses it.", text)


class TheWageRunTests(bands.WageRunCase):
    """The whole run on the invented job survey."""

    def wage_requests(self, script):
        return [item for item in script.sessions if item.get("section") == "WAGE"]

    def test_a_listed_empstat_gives_the_band_card(self):
        script = self.wage_script()
        script.proposals["wage_no_compen"] = lambda opening: listed(
            bands.run_band(opening))
        answers = tac.run_answers(empstat=["a"], wage_no_compen=["a"], unitwage=["a"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held, text)
        card = self.card_text(lines, "wage_no_compen")
        self.assertRegex(card, r'1 "Below 1,000" +0 to 1,000 +-> 500')
        self.assertRegex(card, r'3 "2,000 and over" +2,000 and over +-> 2,000')
        self.assertIn("wage_no_compen approved", text)
        self.assertIn("unitwage approved", text)
        # One fill request: no repair.
        wage = self.wage_requests(script)
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item["kind"] for item in wage])
        self.assertEqual(1, wage[1]["requests"])
        # The saved proposal leaves empstat out, and the result pins it as an
        # approved input.
        proposal = self.record("wage_no_compen", "proposal.json")
        self.assertEqual([], proposal["dependencies"])
        result = self.record("wage_no_compen", review.RESULT_RECORD)
        self.assertIn("empstat", result["approved_inputs"])

    def test_a_listed_empstat_that_is_skipped_waits(self):
        # Decision D3: with no approved empstat the wage card waits for
        # empstat, after one fill request and no repair.
        script = self.wage_script()
        script.proposals["wage_no_compen"] = lambda opening: listed(
            bands.run_band(opening))
        answers = tac.run_answers(empstat=["k"], wage_no_compen=["k"], unitwage=["k"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held, text)
        task = self.record("wage_no_compen", "task.json")
        self.assertEqual(("waits_for", "empstat"), (task["origin"], task["waits_for"]))
        self.assertIn("waits for empstat", text)
        wage = self.wage_requests(script)
        self.assertEqual(1, wage[1]["requests"])
        # CHANGED (2026-11-12, section 10): the WAGE fill was the last
        # session of the run. The find of the agent Secondary activity comes
        # after it now, so the test checks that every later session is a
        # session of SEC: the wage card still gets no repair.
        later = script.sessions[script.sessions.index(wage[1]) + 1:]
        self.assertEqual({"SEC"}, {item.get("section") for item in later})

    def test_a_condition_on_empstat_runs_and_passes_the_check(self):
        script = self.wage_script()
        script.proposals["wage_no_compen"] = lambda opening: empstat_scope(
            bands.run_band(opening))
        answers = tac.run_answers(empstat=["a"], wage_no_compen=["a"], unitwage=["a"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held, text)
        self.assertIn("wage_no_compen approved", text)
        proposal = self.record("wage_no_compen", "proposal.json")
        self.assertEqual(["empstat"], proposal["dependencies"])
        self.assertEqual("pass", self.finding("wage_no_compen", "mapping")["status"])


# ---------------------------------------------------------------------------
# F2. "of which answered anyway"
# ---------------------------------------------------------------------------

def filtered_band(construction=None) -> tuple[dict, dict]:
    """The GEO wage shape: a band question W1 whose printed filter reads the
    raw answer Employed, and the scope lstatus == 1. It gives the proposal
    and the columns of six invented people."""
    proposal = bands.band_proposal()
    proposal["sources"].append(source("Employed"))
    proposal["evidence"].append({"id": "e2", "kind": "questionnaire",
                                 "reference": "form:W1", "page": 1, "quote": None})
    proposal["questions"] = [{
        "id": "W1", "document_id": "form", "printed_id": "W1", "page": 1,
        "text_en": "What was your monthly earnings band?",
        "wording": "original_english", "response_type": "single_choice",
        "options": [{"code": code, "text_en": f"Band {code}"} for code in (1, 2, 3)],
        "universe": "Employees", "routing": None,
        "applies_if": {"input": {"source_id": "Employed"}, "operator": "eq",
                       "value": 1},
        "reference_period": "Last month", "evidence_refs": ["e2"]}]
    proposal["bindings"] = [{
        "question_id": "W1", "status": "matched", "source_ids": ["wband"],
        "code_map": [{"question_code": code, "source_id": "wband",
                      "stored_codes": [code]} for code in (1, 2, 3)],
        "explanation": "Invented."}]
    proposal["scope"]["applies_if"] = {
        "input": {"gld_variable": "lstatus"}, "operator": "eq", "value": 1}
    proposal["dependencies"] = ["lstatus"]
    proposal["dependency_revisions"] = {"lstatus": PIN}
    if construction is not None:
        proposal["construction"] = construction
    # Rows 0 and 1 are employed. Rows 2 to 5 are outside the universe; each
    # of rows 2, 3 and 4 answered the filter question, and row 3 also holds
    # a band code.
    columns = {"wband": [1, 2, NAN, 3, NAN, NAN],
               "Employed": [1, 1, 2, 2, 2, NAN]}
    return proposal, columns


def run_filtered(proposal, columns):
    return executor.execute_variable(
        proposal, columns, column_types={name: "numeric" for name in columns},
        dependency_columns={"lstatus": [1, 1, 3, 3, 2, 3]},
        dependency_revisions={"lstatus": PIN},
        approved_columns={"empstat": [1, 1, NAN, NAN, NAN, NAN]})


class TheAnsweredAnywayTests(unittest.TestCase):

    def test_a_filter_column_does_not_count(self):
        proposal, columns = filtered_band()
        result = run_filtered(proposal, columns)
        # Row 3 holds a band code outside the universe and counts. Rows 2
        # and 4 hold only the filter column Employed and do not count. The
        # old rule gave 3.
        self.assertEqual(4, result.display["out_of_scope_rows"])
        self.assertEqual(1, result.display["answered_anyway_rows"])

    def test_a_fixed_value_reads_no_column(self):
        # The unitwage shape: a fixed value with the band column and the
        # filter column as sources. No column gives its value, so nobody
        # outside the universe answered it. The old rule gave 3.
        proposal, columns = filtered_band()
        proposal["variable"] = "unitwage"
        proposal["domain"] = {"paired_amount_variable": "wage_no_compen",
                              "period_evidence_refs": ["e2"],
                              "missing_when_amount_missing": True}
        proposal["construction"] = {
            "strategy": "fixed_value_or_metadata", "value": 5,
            "context_basis": "W1 prints a monthly amount.",
            "evidence_refs": ["e2"], "explanation": "Invented."}
        result = executor.execute_variable(
            proposal, columns, column_types={name: "numeric" for name in columns},
            dependency_columns={"lstatus": [1, 1, 3, 3, 2, 3]},
            dependency_revisions={"lstatus": PIN})
        self.assertEqual(4, result.display["out_of_scope_rows"])
        self.assertEqual(0, result.display["answered_anyway_rows"])

    def test_the_column_of_a_copy_still_counts(self):
        # The other direction, as on the GEO unempldur cards: the copied
        # column holds a value outside the universe, so the row counts.
        proposal, columns = filtered_band()
        proposal["variable"] = "unempldur_l"
        proposal["domain"] = {}
        proposal["sources"] = [source("dur"), source("Employed")]
        proposal["questions"][0]["text_en"] = "How long have you looked for work?"
        proposal["bindings"][0]["source_ids"] = ["dur"]
        for link in proposal["bindings"][0]["code_map"]:
            link["source_id"] = "dur"
        proposal["scope"]["applies_if"]["value"] = 2
        proposal["construction"] = {
            "strategy": "direct_copy", "source_id": "dur",
            "conversion": "lossless_numeric", "evidence_refs": ["e1"],
            "explanation": "Invented."}
        columns = {"dur": [NAN, 3, NAN, 1, 2, NAN], "Employed": columns["Employed"]}
        result = executor.execute_variable(
            proposal, columns, column_types={name: "numeric" for name in columns},
            dependency_columns={"lstatus": [1, 1, 3, 3, 2, 3]},
            dependency_revisions={"lstatus": PIN})
        # Row 4 is the only person in the universe. Rows 1 and 3 hold a
        # duration outside it and count; Employed never counts.
        self.assertEqual(5, result.display["out_of_scope_rows"])
        self.assertEqual(2, result.display["answered_anyway_rows"])

    def test_the_value_columns(self):
        proposal, _columns = filtered_band()
        self.assertEqual({"wband"}, executor._value_columns(proposal))
        # A household key, a donor group and a period column give no value.
        fill = {"strategy": "recode_or_standardize", "source_id": "Region",
                "household_fill": {"key_source_ids": ["hh"],
                                   "rule": "single_household_value"},
                "donors": {"group_source_ids": ["sex"]}, "period_id": "QuarterNo"}
        self.assertEqual({"Region"}, executor._value_columns({"construction": fill}))
        # A route condition on a question gives the bound columns.
        routes = {"routes": [{"when": {"input": {"question_id": "W1"},
                                       "operator": "eq", "value": 1},
                              "questionnaire_when": {"input": {"question_id": "Q9"},
                                                     "operator": "eq", "value": 1},
                              "substitutes": [{"kind": "proxy", "questions": ["W1"],
                                               "source_ids": ["proxy_col"]}]}]}
        found = executor._value_columns({
            "construction": routes,
            "bindings": [{"question_id": "W1", "source_ids": ["wband"]},
                         {"question_id": "Q9", "source_ids": ["q9"]}]})
        self.assertEqual({"wband", "proxy_col"}, found)
        self.assertEqual(set(), executor._value_columns({"construction": None}))


# ---------------------------------------------------------------------------
# F3. The request maximum of a resumed run
# ---------------------------------------------------------------------------

class TheLimitTests(unittest.TestCase):

    def test_a_run_with_no_saved_work_has_the_first_maximum(self):
        agents = catalog.AGENTS
        self.assertEqual(session_limits.max_requests(agents),
                         session_limits.requests_left(agents, {}, ()))

    def test_each_agent_counts_what_it_still_needs(self):
        read = session_limits.MAX_READ_REQUESTS
        # CHANGED (2026-10-28, second look): each fill that the run can still
        # make also counts the user lens (2) and one second look with the
        # fill limit (session_limits.after_fill_requests), so ``fill`` is
        # the fill and what comes after it. It was MAX_FILL_REQUESTS alone.
        # Each assertion below keeps its form.
        fill = session_limits.MAX_FILL_REQUESTS + session_limits.after_fill_requests("GEO")
        ls = next(agent for agent in catalog.AGENTS if agent.code == "LS")
        geo = next(agent for agent in catalog.AGENTS if agent.code == "GEO")
        everything = {ls.code: ls.variables, geo.code: geo.variables}
        self.assertEqual(0, session_limits.requests_left([ls, geo], everything, ()))
        # GEO with a saved find makes its fill only, and with no saved find
        # its find and its fill.
        self.assertEqual(fill, session_limits.requests_left([geo], {}, {"GEO"}))
        self.assertEqual(read + fill, session_limits.requests_left([geo], {}, ()))
        # CHANGED (2026-10-05, option B): LS counts as every agent counts.
        # The lstatus session (2 x MAX_MODEL_REQUESTS_PER_ATTEMPT) is gone,
        # because the LS fill fills lstatus. The assertions were: LS with
        # only lstatus open makes the read and the session with no fill
        # (read + route), and LS with lstatus decided and a saved find makes
        # the fill only. The owner asked to "move lstatus onto the normal LS
        # fill with the coming routes".
        only_lstatus = {ls.code: tuple(name for name in ls.variables
                                       if name != "lstatus")}
        self.assertEqual(fill, session_limits.requests_left(
            [ls], only_lstatus, {ls.code}))
        # CHANGED (2026-10-07, cost): LS with no saved find counts its read
        # and one model find, because a read with no question is followed by
        # a find. The assertion was read + fill.
        self.assertEqual(read + read + fill, session_limits.requests_left(
            [ls], only_lstatus, ()))
        lstatus_done = {ls.code: ("lstatus",)}
        self.assertEqual(fill, session_limits.requests_left([ls], lstatus_done,
                                                            {ls.code}))


class ThePageTests(rebuild.PausedRunCase):
    """The plan page of the whole run."""

    def stripped(self, lines):
        return [line.strip() for line in lines]

    def test_a_resumed_run_shows_its_maximum(self):
        # The page of a first run does not change.
        code, lines, _held = self.front_door()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("requests in all", text)
        self.assertNotIn("in this run", text)
        self.first_run()
        code, lines, _held = self.front_door()
        self.assertEqual(0, code, "\n".join(lines))
        # SUR and DEM are decided, GEO has its find, and six agents never
        # ran: 10 + 6 * 20 = 130.
        # CHANGED (2026-10-05, option B): LS counts 20 as every agent counts
        # (its read and its fill). It counted 40 with the lstatus session
        # and its revision, and the sum was 10 + 5 * 20 + 40 = 150. The owner
        # asked to "move lstatus onto the normal LS fill with the coming
        # routes".
        # CHANGED (2026-10-07, cost): LS counts 30 (its read, one model find
        # after a read with no question, and its fill), so the sum is
        # 10 + 5 * 20 + 30 = 140. It was 130.
        # CHANGED (2026-10-08, JOB fill of 20): JOB counts 30 (its find and
        # its fill of 20), so the sum is 10 + 4 * 20 + 30 + 30 = 150. It was
        # 140. Owner, 2026-10-08: "how many variables do we have for JOB? I think
        # we should also incrase the request there", and the answer "20 for
        # JOB only".
        # CHANGED (2026-10-20, find limit): each find and the LS read count
        # 20, so GEO counts 10 (its fill), EDU, IND, OCC and WAGE count 30,
        # LS counts 50 and JOB counts 40: 10 + 4 * 30 + 50 + 40 = 220. It
        # was 150. Owner, 2026-10-20: "20* and tier 1 200".
        # CHANGED (2026-10-26, cards at the end): the first run made the
        # finds and the fills of all 9 agents before its first card, and
        # every open card holds its saved fill, so the resumed run makes no
        # request (resume_scan.filled). The assertion was "at most 220
        # requests", the finds and the fills of the agents that never ran.
        # The other direction keeps the maximum: with no saved WAGE payload,
        # WAGE counts its find (20) and its fill (10). Owner, 2026-10-26:
        # "all the variable cards would just happen in the end".
        self.assertIn(plan_page.NO_REQUEST_LEFT, self.stripped(lines))
        self.assertNotIn("requests in all", "\n".join(lines))
        (self.work / "payloads" / "current-WAGE.json").unlink()
        code, lines, _held = self.front_door()
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-10-28, second look): WAGE also counts the user lens (2)
        # and one second look (10) after its fill: 20 + 10 + 2 + 10 = 42. It
        # asserted "at most 30".
        self.assertIn("at most 42 requests for harmonization sessions in this run",
                      self.stripped(lines))

    def test_every_variable_decided_makes_no_request(self):
        ask, lines, _held = self.answers(*rf.card_answers())
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=rf.RunScript().factory)
        self.assertEqual(0, code, "\n".join(lines))
        code, lines, _held = self.front_door()
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn(plan_page.NO_REQUEST_LEFT, self.stripped(lines))

    def test_a_scan_that_fails_gives_the_first_maximum(self):
        self.first_run()
        with mock.patch.object(resume_scan, "scan", side_effect=RuntimeError("x")):
            code, lines, _held = self.front_door()
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn(plan_page.SAVED_RUN_LINE, "\n".join(lines))
        # CHANGED (2026-10-05, option B): the first maximum is 9 x 20 = 180.
        # It was 200 with the lstatus session (2 x 10).
        # CHANGED (2026-10-07, cost): 9 x 20 + 10 = 190, with the LS find
        # after a read with no question. It was 180.
        # CHANGED (2026-10-08, JOB fill of 20): 190 + 10 = 200, with the JOB
        # fill of 20. It was 190. Owner, 2026-10-08: "how many variables do we have for JOB? I think
        # we should also incrase the request there", and the answer "20 for
        # JOB only".
        # CHANGED (2026-10-20, find limit): 9 x (20 + 10) + 20 + 10 = 300,
        # with a find limit of 20 for each find and the LS read. It was 200.
        # Owner, 2026-10-20: "20* and tier 1 200".
        # CHANGED (2026-10-28, second look): 300 + 9 x 2 + (8 x 10 + 20) =
        # 418, with the user lens and the second look after each fill. It was
        # 300. Owner, 2026-10-28: "Yes, good Lets try to do everything".
        # CHANGED (2026-11-12, section 10): 460. It was 418. The agent
        # Secondary activity adds a find (20), a fill (10), the user lens (2)
        # and a second look (10).
        self.assertIn("at most 460 requests for harmonization sessions in this run", self.stripped(lines))


# ---------------------------------------------------------------------------
# F4. The whole column name
# ---------------------------------------------------------------------------

LONG = "G5_Type_of_employment_sought"


class TheColumnNameTests(layout.TheWholeLogicTests):
    """"codes used" on the lstatus card."""

    def legend_of(self, name, label):
        held = ({"columns": [{"variable": name, "variable_label": label}]},
                Path("shared-section.json"))
        with mock.patch.object(review, "_shared_payload", return_value=held):
            return review._codes_lines(self.shown, self.case.proposal,
                                       [(name, 1)], self.case.root)

    def test_a_long_name_shows_whole(self):
        lines = self.legend_of(LONG, "Type of desired workload")
        self.assertIn(f"{LONG} (Type of desired workload)", lines)
        self.assertFalse(any("..." in line for line in lines), lines)
        # The other direction: a short name keeps its line.
        self.assertIn("q1 (Worked last week)",
                      self.legend_of("q1", "Worked last week"))

    def test_a_name_with_no_room_puts_its_label_below(self):
        name = "A_very_long_invented_column_name_" * 2
        lines = self.legend_of(name, "An invented label")
        index = lines.index(name)
        self.assertEqual("  (An invented label)", lines[index + 1])
        self.assertTrue(all(len(line) <= review.COLUMN_LINE_ROOM for line in lines))

    # The tests of TheWholeLogicTests run once, in test_card_layout.py.
    test_the_column_line_names_its_variable_label = None
    # CHANGED (2026-10-08, card no cuts): the name of the test of the long
    # label changed in test_card_layout.py.
    test_a_long_label_wraps_inside_the_parentheses = None
    test_the_interpretation_shows_whole = None
    test_a_short_interpretation_keeps_its_lines = None
    test_a_long_chain_shows_whole = None


class TheRouteTableTests(unittest.TestCase):

    def cell_lines(self, text, width):
        lines = review._table_lines([text, "x"], [width, 3])
        return [line[3:3 + width].strip() for line in lines]

    def test_a_long_name_folds_after_an_underscore(self):
        pieces = self.cell_lines(f"{LONG} == 1 | {LONG} == 2", 16)
        self.assertEqual(f"{LONG} == 1 | {LONG} == 2", " ".join(pieces).replace(
            "_ ", "_"))
        for piece in pieces:
            # Each line ends at a space or after an underscore, never inside
            # a part of a name.
            self.assertTrue(piece.endswith(("_", "1", "|", "2", "==")), pieces)
        self.assertNotIn("G5_Type_of_emp", pieces)
        self.assertTrue(all(len(piece) <= 14 for piece in pieces), pieces)
        # The other direction: a text with no long word folds as textwrap
        # folds it.
        text = "A person without a job who looked for work and can start soon."
        lines = review._table_lines([text, "x"], [20, 3])
        cells = [line[3:23].rstrip() for line in lines]
        expected = textwrap.wrap(text, 18, subsequent_indent="  ",
                                 break_on_hyphens=False)
        self.assertEqual(expected, cells)

    def test_a_word_with_no_underscore_is_cut_at_the_width(self):
        # The word starts on the next line, and each line after the first
        # has 12 - 2 - 2 characters.
        pieces = self.cell_lines("x " + "A" * 30, 12)
        self.assertEqual(["x", "A" * 8, "A" * 8, "A" * 8, "A" * 6], pieces)


if __name__ == "__main__":
    unittest.main()
