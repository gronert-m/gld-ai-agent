"""Tests of the fill session of a section (B4).

Added (2026-09-30, GEO section run). One conversation fills the variables of
a batch. Each variable has its own slot, with its own draft, repair budget
and attempt folder. The runners are scripted, and the proposal drafts use
the real ProposalDraftSession. No model call happens.

CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey,
so GEO has two variables. The batch tests keep three slots: the third slot
is the active variable survey (geo.BATCH), in place of subnatidsurvey.
"""
from __future__ import annotations

import copy
import itertools
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import proposal_transport  # noqa: E402
import section_session  # noqa: E402
import test_section_session as session_tests  # noqa: E402

REPAIR = proposal_transport.REPAIR_TOOL_NAME
SUBMIT = proposal_transport.TOOL_NAME


def read(columns):
    return ("read_column_profiles", {"columns": list(columns)})


class SectionFillCase(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.work = self.root / "Work" / "harmonization"
        self.build = geo.write_geo_payload(self, variables=geo.BATCH)

    def fill(self, requests, *, variables=geo.BATCH, find=None, **options):
        runners: list = []
        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=list(variables),
            find=find or geo.batch_find(), batch_id=options.pop("batch", "b1"),
            runner_factory=geo.factory(runners, requests), **options)
        return result, runners

    def attempt(self, variable, batch="b1"):
        return self.work / "variables" / variable / "attempts" / f"{batch}-{variable}"

    def three_good(self):
        return [geo.call("subnatid1", geo.subnatid1_recode()),
                geo.call("survey", geo.survey_unresolved()),
                geo.call("urban", geo.urban_recode())]


class PackingTests(unittest.TestCase):
    def test_the_packed_schemas_rebuild_each_schema(self):
        for names in (geo.GEO, ("lstatus", "age"), ("urban",)):
            with self.subTest(names=names):
                schemas = {name: proposal_transport.load_output_schema(name)
                           for name in names}
                packed = section_session.pack_output_schemas(schemas)
                for name in names:
                    self.assertEqual(schemas[name],
                                     section_session.unpack_output_schema(
                                         packed, name))
        schemas = {name: proposal_transport.load_output_schema(name)
                   for name in geo.GEO}
        packed = section_session.pack_output_schemas(schemas)
        full = len(json.dumps(schemas))
        self.assertLess(len(json.dumps(packed)), full)
        # The identity const differs, so it stays with each variable.
        self.assertNotIn("variable", packed["shared"]["properties"])
        self.assertEqual({"const": "urban"} | {},
                         {"const": packed["own"]["urban"]["properties"]
                          ["variable"]["const"]})

    def test_a_key_in_one_task_only_stays_with_that_task(self):
        first = {"type": "object", "title": "x",
                 "properties": {"a": {"type": "string"}, "b": {"const": 1}},
                 "$defs": {"d": {"type": "integer"}}}
        second = {"type": "object",
                  "properties": {"a": {"type": "string"}, "b": {"const": 2},
                                 "c": {"type": "null"}},
                  "$defs": {"d": {"type": "integer"}, "e": {"type": "string"}},
                  "required": ["a"]}
        packed = section_session.pack_output_schemas({"one": first,
                                                      "two": second})
        self.assertEqual({"type": "object",
                          "properties": {"a": {"type": "string"}},
                          "$defs": {"d": {"type": "integer"}}},
                         packed["shared"])
        self.assertEqual({"title": "x", "properties": {"b": {"const": 1}}},
                         packed["own"]["one"])
        self.assertEqual({"required": ["a"],
                          "properties": {"b": {"const": 2},
                                         "c": {"type": "null"}},
                          "$defs": {"e": {"type": "string"}}},
                         packed["own"]["two"])
        self.assertEqual(first, section_session.unpack_output_schema(packed, "one"))
        self.assertEqual(second, section_session.unpack_output_schema(packed, "two"))


class SectionFillTests(SectionFillCase):
    def test_the_opening_has_no_column_list_and_no_pdf(self):
        _result, runners = self.fill([self.three_good()])
        runner = runners[0]
        opening = json.loads(runner.texts[0])
        # CHANGED (2026-10-07, small [s] context): the opening holds the part
        # "column_names" before "evidence": every column name once, as plain
        # strings, with no profile. The tool definitions listed the names
        # before, so the key list was without it. The rule of the test
        # stays: no column inventory with profiles ("columns"), and no
        # value (the sentinels below). Owner, 2026-10-06: "no thats fine...
        # we need descriptions".
        self.assertEqual(["message_type", "agent", "section", "shared_payload",
                          "tasks", "runtime", "column_names", "evidence"],
                         list(opening))
        self.assertEqual([column["variable"] for column in geo.geo_columns()],
                         opening["column_names"])
        self.assertEqual("section_fill_task", opening["message_type"])
        self.assertNotIn("columns", opening["shared_payload"])
        self.assertEqual(["Region", "Urban_Rural"],
                         [column["variable"]
                          for column in opening["evidence"]["columns"]])
        self.assertEqual("columns shown: 2 of 6",
                         opening["evidence"]["columns_shown"])
        self.assertNotIn(geo.CATEGORY_SENTINEL, runner.texts[0])
        self.assertNotIn(str(geo.MEAN_SENTINEL), runner.texts[0])
        self.assertEqual([], runner.documents)
        self.assertEqual("gld-GEO_2024_LFS-GEO", runner.cache_key)
        self.assertEqual(section_session.MAX_FILL_REQUESTS, runner.max_requests)
        # CHANGED (2026-10-01, B2 new constructions, stage 3): the system
        # prompt is the fill prompt for the tools of the request. Late
        # addition L4 of the B1 free simulation: "Name it only when the
        # request offers it". This batch offers neither
        # read_questionnaire_file nor analyze_gld_classification, so their
        # passages are gone. It was the text of the prompt file itself.
        # CHANGED (2026-10-05, option B): the fill prompt holds LS section
        # passages, which a GEO fill does not get (prompt_for_section), so
        # the expected text goes through prompt_for_section for GEO first.
        # It was the prompt for the tools only. The owner asked to "move
        # lstatus onto the normal LS fill with the coming routes".
        # CHANGED (2026-11-14, Fill procedure): the Fill prompt gets the
        # ordered steps of a batch after its first paragraph
        # (prompt_with_procedure). It was section-fill.md alone.
        self.assertEqual(section_session.prompt_for_tools(
            section_session.prompt_for_section(
                section_session.prompt_with_procedure(
                    section_session.FILL_PROMPT.read_text(encoding="utf-8")),
                "GEO", geo.BATCH),
            runner.tools), runner.system)
        self.assertNotIn("The labor-status agent (LS) fills", runner.system)
        self.assertNotIn("read_questionnaire_file", runner.system)
        self.assertNotIn("<!--", runner.system)
        # CHANGED (2026-10-02, document access): the sentence moved into a
        # tool block of read_questionnaire_pages (owner addition: the
        # prompts name only the tools that the request offers), so its line
        # breaks changed, and the block adds the image read (spec 3.9).
        # Owner, 2026-10-01: "if it's not machine readable, if it's a
        # scanned document, then that's when we have to really just go look
        # into it."
        self.assertIn("Use `search_questionnaire` and `read_questionnaire_pages` "
                      "to see a page.", " ".join(runner.system.split()))
        self.assertIn("Ask with `image` true to see the page itself",
                      " ".join(runner.system.split()))
        tasks = opening["tasks"]
        self.assertEqual(section_session.PACKING_RULE, tasks["packing_rule"])
        for name in geo.BATCH:
            self.assertEqual(
                proposal_transport.load_output_schema(name),
                section_session.unpack_output_schema(tasks["output_schemas"],
                                                     name))
        self.assertEqual(list(geo.BATCH), [task["variable"]
                                         for task in tasks["variables"]])
        self.assertEqual("Binary - Individual in urban area",
                         tasks["variables"][2]["contract"]["canonical_label"])
        # CHANGED (2026-10-05, hotfix of the strategy list): the batch holds
        # urban, a route variable, so the list is the four strategies, then
        # multi_question_construction. Before, it was the four strategies
        # only, and the prompt then refused the routes of urban. Owner,
        # 2026-10-05: "we should dadd that fo rall variables taht allow
        # multi_question_construction". The assertion is stricter: it also
        # names the route variable.
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES,
                          "multi_question_construction"],
                         opening["runtime"]["executable_strategies"])
        self.assertEqual(["urban"], opening["runtime"]["route_variables"])
        self.assertLess(len(runner.texts[0]), sum(
            len(json.dumps(proposal_transport.load_output_schema(name)))
            for name in geo.BATCH) + 60000)

    def test_one_reply_with_three_calls_saves_three_attempts(self):
        result, runners = self.fill([self.three_good()])
        self.assertEqual(1, runners[0].requests)
        self.assertEqual(sorted(geo.BATCH), sorted(result.accepted))
        self.assertEqual({}, result.failed)
        for name in geo.BATCH:
            attempt = self.attempt(name)
            self.assertEqual(attempt.resolve(), result.attempts[name].resolve())
            self.assertEqual({"task.json", "proposal.json", "acceptance.json"},
                             {path.name for path in attempt.iterdir()})
            task = json.loads((attempt / "task.json").read_text())
            self.assertEqual(("GEO", "b1", "section-fill", name,
                              self.build.revision),
                             (task["section"], task["section_batch"],
                              task["agent"], task["variable"],
                              task["payload_revision"]))
            current = json.loads((attempt.parent.parent / "current.json")
                                 .read_text())
            self.assertEqual(f"b1-{name}", current["attempt_id"])
            acceptance = json.loads((attempt / "acceptance.json").read_text())
            self.assertEqual(name, acceptance["variable"])
            proposal = json.loads((attempt / "proposal.json").read_text())
            self.assertEqual(name, proposal["variable"])
            self.assertEqual("GEO_2024_LFS", proposal["survey_id"])
        logs = list((self.work / "request-log").glob("*.jsonl"))
        lines = [json.loads(line) for line in
                 logs[0].read_text().splitlines()]
        self.assertEqual(1, len(lines))
        self.assertEqual(("section-fill", "GEO", "GEO", "b1"),
                         (lines[0]["agent"], lines[0]["section"],
                          lines[0]["variable"], lines[0]["attempt_id"]))
        # A reused batch id is refused and changes nothing.
        before = (self.attempt("urban") / "proposal.json").read_bytes()
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "already exists"):
            self.fill([self.three_good()])
        self.assertEqual(before,
                         (self.attempt("urban") / "proposal.json").read_bytes())

    def test_each_variable_has_its_own_repair_budget(self):
        bad = geo.urban_recode(urban_target=2)
        result, runners = self.fill([
            [geo.call("urban", bad),
             geo.call("subnatid1", geo.subnatid1_recode())],
            [(REPAIR, {"variable": "urban", "base_revision": 1, "patch": [
                {"op": "replace",
                 "path": "/construction/mapping/0/target", "value": 1}]}),
             geo.call("survey", geo.survey_unresolved())],
        ])
        replies = runners[0].replies
        self.assertEqual("repair_required", replies[0][0]["status"])
        self.assertEqual("accepted", replies[0][1]["status"])
        self.assertEqual("accepted", replies[1][0]["status"])
        self.assertEqual(sorted(geo.BATCH), sorted(result.accepted))
        session = runners[0].dispatch.__self__
        self.assertEqual(1, session.slots["urban"].repair_attempts)
        self.assertEqual(0, session.slots["subnatid1"].repair_attempts)
        self.assertEqual(0, session.slots["survey"].repair_attempts)
        self.assertIs(session.slots["urban"].draft.__class__,
                      proposal_transport.ProposalDraftSession)
        self.assertIsNot(session.slots["urban"].draft,
                         session.slots["subnatid1"].draft)
        saved = json.loads((self.attempt("urban") / "proposal.json").read_text())
        self.assertEqual(1, saved["construction"]["mapping"][0]["target"])

    def test_validation_uses_the_full_schema_of_each_variable(self):
        schemas = {name: proposal_transport.load_output_schema(name)
                   for name in geo.BATCH}
        packed = section_session.pack_output_schemas(schemas)
        from jsonschema import Draft7Validator

        bad = geo.urban_recode(urban_target=2)
        # The proposal fits the shared part of the packed form: the shared
        # properties with the shared definitions.
        shared_only = {"type": "object",
                       "properties": packed["shared"]["properties"],
                       "$defs": packed["shared"]["$defs"]}
        self.assertTrue(Draft7Validator(shared_only).is_valid(bad))
        # The own value definition of urban refuses the target 2.
        self.assertNotIn("value", packed["shared"]["$defs"])
        self.assertFalse(Draft7Validator(
            packed["own"]["urban"]["$defs"]["value"]).is_valid(2))
        result, runners = self.fill([[geo.call("urban", bad)]],
                                    variables=["urban"])
        reply = runners[0].replies[0][0]
        self.assertEqual("repair_required", reply["status"])
        self.assertIn("/construction/mapping/0/target", reply["locations"])
        self.assertEqual(["urban"], list(result.failed))
        slot = runners[0].dispatch.__self__.slots["urban"]
        self.assertEqual(schemas["urban"], slot.draft._proposal_schema)
        # The same proposal with the target 1 is accepted.
        result, _runners = self.fill([[geo.call("urban", geo.urban_recode())]],
                                     variables=["urban"], batch="b2")
        self.assertEqual(["urban"], list(result.accepted))

    def test_a_second_submission_of_an_accepted_variable_is_refused(self):
        result, runners = self.fill([
            [geo.call("urban", geo.urban_recode()),
             geo.call("urban", geo.urban_recode(urban_target=0))],
        ], variables=["urban", "subnatid1"])
        replies = runners[0].replies[0]
        self.assertEqual("accepted", replies[0]["status"])
        self.assertEqual({"status": "refused",
                          "reason": "This variable is already accepted."},
                         replies[1])
        saved = json.loads((self.attempt("urban") / "proposal.json").read_text())
        self.assertEqual(1, saved["construction"]["mapping"][0]["target"])
        self.assertEqual(["subnatid1"], list(result.failed))

    def test_a_variable_outside_the_batch_is_refused(self):
        result, runners = self.fill([
            [geo.call("lstatus", {"status": "partial"}),
             geo.call("urban", geo.urban_recode())]], variables=["urban"])
        replies = runners[0].replies[0]
        self.assertEqual({"status": "refused",
                          "reason": "This variable is not in this batch."},
                         replies[0])
        self.assertEqual("accepted", replies[1]["status"])
        self.assertEqual(["urban"], list(result.accepted))
        self.assertFalse((self.work / "variables" / "lstatus").exists())

    def test_the_batch_stops_at_the_request_limit(self):
        # CHANGED (2026-10-01, B4b item 26): renamed from
        # test_the_batch_stops_at_four_requests. Five column reads stopped at
        # 4. One constant of 10 is now the limit of every session, so the
        # script makes MAX_FILL_REQUESTS reads of new column sets (each one
        # progress) and one more, and the batch stops at the constant. The
        # other assertions do not change. Owner, 2026-10-01: "I think request
        # calls limits are problematic, we should limit it all to 10."
        columns = ("Region", "Urban_Rural", "income", "district_name")
        sets = [list(group) for size in range(1, len(columns) + 1)
                for group in itertools.combinations(columns, size)]
        limit = section_session.MAX_FILL_REQUESTS
        reads = [[read(names)] for names in sets[:limit + 1]]
        self.assertEqual(limit + 1, len(reads))
        result, runners = self.fill(reads)
        self.assertEqual(limit, runners[0].requests)
        self.assertEqual({}, result.accepted)
        for name in geo.BATCH:
            failure = json.loads((self.attempt(name) / "failure.json").read_text())
            self.assertEqual(("failed", "SectionSessionError", False),
                             (failure["status"], failure["error_type"],
                              failure["proposal_saved"]))
            self.assertEqual("The agent sent no proposal for this variable.",
                             failure["reason"])
            self.assertFalse((self.attempt(name) / "proposal.json").exists())

    def test_three_stalled_requests_stop_the_batch(self):
        same = [read(["Region"])]
        result, runners = self.fill([same] * 4 + [self.three_good()])
        # The first read is progress. The next three repeat it.
        self.assertEqual(4, runners[0].requests)
        session = runners[0].dispatch.__self__
        self.assertEqual(3, session.consecutive_no_progress)
        self.assertEqual({}, result.accepted)
        result, runners = self.fill([[("no_such_tool", {})]] * 4,
                                    batch="b2")
        self.assertEqual(3, runners[0].requests)

    def test_a_variable_with_no_proposal_is_recorded_as_failed(self):
        bad = geo.urban_recode(urban_target=2)
        result, _runners = self.fill([
            [geo.call("subnatid1", geo.subnatid1_recode()),
             geo.call("survey", geo.survey_unresolved()),
             geo.call("urban", bad)],
            [read(["income"])],
        ])
        self.assertEqual(["subnatid1", "survey"], sorted(result.accepted))
        self.assertEqual(["urban"], list(result.failed))
        failure = json.loads((self.attempt("urban") / "failure.json").read_text())
        self.assertIn("local schema", failure["reason"])
        self.assertEqual(result.failed["urban"][:300], failure["reason"][:300])
        self.assertFalse((self.attempt("subnatid1") / "failure.json").exists())
        self.assertNotIn('"target": 2', failure["reason"])

    def test_a_lost_chain_with_an_invalid_draft_is_blocked(self):
        holder = []
        bad = geo.urban_recode(urban_target=2)

        class LostRunner(geo.BatchRunner):
            def run_turn(self, text, *, retry_text=None):
                super().run_turn(text, retry_text=retry_text)
                self.after = retry_text()
                return "done"

        def factory(_provider, system, tools, dispatch, *, observer=None):
            holder.append(LostRunner(system, tools, dispatch, observer, [
                [geo.call("subnatid1", geo.subnatid1_recode()),
                 geo.call("urban", bad)]]))
            return holder[-1]

        with self.assertRaises(section_session.StateRecoveryBlocked):
            section_session.run_section_fill(
                self.root, self.build, section="GEO", variables=["subnatid1",
                                                                 "urban"],
                find=geo.good_find(), batch_id="b1", runner_factory=factory)
        # The accepted proposal stays, and each variable has its receipt.
        self.assertTrue((self.attempt("subnatid1") / "acceptance.json").is_file())
        self.assertFalse((self.attempt("urban") / "proposal.json").exists())
        failure = json.loads((self.attempt("urban") / "failure.json").read_text())
        self.assertEqual("StateRecoveryBlocked", failure["error_type"])
        # Without an invalid draft the opening comes again, and with every
        # variable closed the model is told to end the turn.
        _result, runners = self.fill([[geo.call("urban", geo.urban_recode())]],
                                     variables=["urban", "subnatid1"],
                                     batch="b2")
        session = runners[0].dispatch.__self__
        self.assertEqual(session._initial_text, session._rehydrate())
        _result, runners = self.fill([self.three_good()], batch="b3")
        self.assertIn("end this turn", runners[0].dispatch.__self__._rehydrate())

    def test_the_fill_prompt_holds_the_three_rules(self):
        text = " ".join(section_session.FILL_PROMPT.read_text(
            encoding="utf-8").split())
        self.assertIn("In the data logic a blank is its own value.", text)
        self.assertIn("`ne` and `not_in` are true on a blank.", text)
        self.assertIn("A question's printed skip rule is questionnaire logic.",
                      text)
        self.assertIn("A question that is missing from the data never blocks "
                      "a proposal.", text)
        self.assertIn("If the assembled data holds a column with the GLD name "
                      "of a variable, use `verified_gld_variable_retained` for "
                      "it.", text)
        self.assertIn("One call is one variable", text)
        self.assertNotIn("\u2014", text)

    # CHANGED (2026-10-27, check audit): the budget of one submission is
    # gone. The test was test_a_malformed_submission_closes_its_variable_at_once,
    # and it asserted that a malformed submission ends urban after 1 request
    # with "The agent sent no valid proposal for this variable." Now the
    # variable stays open, and the next submission is accepted. Owner,
    # 2026-10-26: "Stop being so anal."
    def test_a_malformed_submission_leaves_its_variable_open(self):
        result, runners = self.fill([
            [(SUBMIT, {"variable": "urban", "proposal": "not an object"}),
             geo.call("subnatid1", geo.subnatid1_recode()),
             geo.call("survey", geo.survey_unresolved())],
            [geo.call("urban", geo.urban_recode())],
        ])
        self.assertEqual(2, runners[0].requests)
        self.assertEqual("failed", runners[0].replies[0][0]["status"])
        self.assertEqual(["subnatid1", "survey", "urban"], sorted(result.accepted))
        self.assertNotIn("urban", result.failed)

    # CHANGED (2026-10-27, check audit): a variable is closed now only when
    # it is accepted or stopped. The test was
    # test_a_call_for_a_closed_variable_counts_as_no_progress with a
    # malformed submission that closed urban and the refusal "This variable
    # has no submission or repair left." The case is now a call for an
    # accepted variable, and the assertions keep their form.
    def test_a_call_for_a_closed_variable_counts_as_no_progress(self):
        closed = [geo.call("urban", geo.urban_recode())]
        again = [geo.call("urban", geo.urban_recode())]
        result, runners = self.fill([closed, again, again, again],
                                    variables=["urban", "subnatid1"])
        self.assertEqual(4, runners[0].requests)
        self.assertEqual({"status": "refused",
                          "reason": "This variable is already accepted."},
                         runners[0].replies[1][0])
        self.assertEqual(["urban"], sorted(result.accepted))
        self.assertEqual(["subnatid1"], sorted(result.failed))

    def test_three_malformed_submissions_stop_the_fill(self):
        # Added (2026-10-27, check audit): the guard of a stuck loop holds.
        # The same malformed submission three times in a row is no progress.
        bad = [(SUBMIT, {"variable": "urban", "proposal": "not an object"})]
        result, runners = self.fill([bad, bad, bad, bad, bad],
                                    variables=["urban"])
        self.assertEqual(3, runners[0].requests)
        self.assertEqual(["urban"], sorted(result.failed))
        self.assertEqual([], sorted(result.accepted))

    def test_review_feedback_needs_one_variable_and_reaches_the_opening(self):
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "exactly one variable"):
            self.fill([], review_feedback="Use the region names.")
        self.assertFalse((self.work / "variables").exists())
        _result, runners = self.fill(
            [[geo.call("urban", geo.urban_recode())]], variables=["urban"],
            review_feedback="Use the settlement labels.")
        opening = json.loads(runners[0].texts[0])
        self.assertEqual("Use the settlement labels.",
                         opening["human_review_feedback"])
        self.assertEqual("human_review_feedback", list(opening)[-1])
        self.assertEqual(["Urban_Rural"], [column["variable"] for column in
                                           opening["evidence"]["columns"]])
        task = json.loads((self.attempt("urban") / "task.json").read_text())
        self.assertEqual("Use the settlement labels.",
                         task["human_review_feedback"])
        self.assertNotIn("revision_of", task)
        self.assertEqual("Use the settlement labels.",
                         section_session.load_review_feedback(
                             self.attempt("urban"), variable="urban",
                             payload_revision=self.build.revision))


if __name__ == "__main__":
    unittest.main()
