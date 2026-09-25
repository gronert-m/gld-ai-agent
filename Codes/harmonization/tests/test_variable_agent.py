"""Tests for the variable agent. No model, no network.

The fixture survey is invented; see varagent_fixtures. The fakes stand
where the model stands and drive the real session, the real engine and
the real duty tables; see varagent_fakes. Both directions are tested:
the session accepts the correct work, and it refuses or bounces the
wrong work with the fault named.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
CODES = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(CODES / "assembly"))
sys.path.insert(0, str(CODES / "readiness"))

import brief as brief_mod  # noqa: E402
import key_tools  # noqa: E402
import repeat_guard  # noqa: E402
import short_paths  # noqa: E402
import varagent_fakes as fakes  # noqa: E402
import varagent_fixtures as fx  # noqa: E402
import variable_agent as va  # noqa: E402


class AgentCase(unittest.TestCase):
    """One temporary fixture survey per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = fx.write_survey(self.root)
        self.reader = key_tools.DatasetReader(self.paths["data_dir"])

    def tearDown(self):
        self._tmp.cleanup()

    def run_one(self, variable: str, fake_class, **kwargs):
        """Build the brief and the session, run the fake, and return
        (result, fake, session)."""
        brief = brief_mod.build_brief(variable, self.paths)
        session = va.VariableSession(brief, self.reader,
                                     question_index=fx.QUESTION_INDEX)
        fake = fake_class(session, **kwargs)
        result = va.run_variable_agent(brief, self.reader, fake,
                                       session=session,
                                       cards_dir=self.paths["cards_dir"])
        return result, fake, session


class TestHappyPathCaseA(AgentCase):
    def test_the_card_lands_pending_review_with_numbers_and_path(self):
        result, fake, session = self.run_one("wage", fakes.HappyA)
        self.assertEqual(result["status"], "pending_review")
        card = result["card"]
        self.assertEqual(card["case"], "A")
        self.assertEqual(card["review"]["state"], "pending_review")
        engine_numbers = card["numbers"]["engine"]
        self.assertEqual(engine_numbers["n"], 60)
        self.assertEqual(engine_numbers["missing"], 0)
        # Raw response counts belong to MAP, not the imputed output.
        self.assertEqual(engine_numbers["by_category"], {})
        self.assertEqual(card["numbers"]["source_counts"]["by_category"],
                         {"1": 20, "2": 20, "3": 20})
        self.assertEqual(engine_numbers["min"], 60)
        self.assertEqual(engine_numbers["max"], 750)
        # The path of attempts is on the card, with the outcome in
        # counts, and the facts object sits under provenance.
        attempts = card["provenance"]["attempts"]
        self.assertTrue(any(entry["tool"] == "try_block"
                            and entry["outcome"].startswith("ran:")
                            for entry in attempts))
        self.assertTrue(any(entry["outcome"].startswith("accepted:")
                            for entry in attempts))
        self.assertEqual(card["provenance"]["case_derived"], "A")
        self.assertEqual(card["provenance"]["facts"]["variable"], "wage")
        self.assertEqual(card["contract_validation"]["status"], "pass")
        self.assertEqual(card["contract_validation"]["variable"], "wage")
        self.assertEqual(
            card["contract_validation"]["contract_sha256"],
            session.blocks["gld_knowledge"]["contract_sha256"])
        # The saved file is the returned card.
        saved_path = Path(self.paths["cards_dir"]) / "wage.json"
        self.assertTrue(saved_path.is_file())
        saved = json.loads(saved_path.read_text(encoding="utf-8"))
        self.assertEqual(saved, json.loads(json.dumps(card)))

    def test_a_changed_brief_contract_is_refused_before_the_session(self):
        packet = brief_mod.build_brief("wage", self.paths)
        knowledge = next(block for block in packet["blocks"]
                         if block["name"] == "gld_knowledge")
        knowledge["contract"]["output"]["allowed_range"] = {"min": 0}
        with self.assertRaisesRegex(ValueError, "contract hash"):
            va.VariableSession(packet, self.reader,
                               question_index=fx.QUESTION_INDEX)


class TestExactSourceContract(AgentCase):
    """Exact age is immutable and can pass through under its GLD name."""

    def session(self, source_name: str, values=None):
        frame = fx.persons_frame()
        frame[source_name] = (list(values) if values is not None else
                              [20 + number % 50
                               for number in range(len(frame))])
        labels = dict(fx.COLUMN_LABELS)
        labels[source_name] = "Exact age in completed years"
        pyreadstat.write_dta(
            frame, str(self.paths["data_dir"] / "persons.dta"),
            column_labels=labels,
            variable_value_labels=fx.VALUE_LABELS)

        candidates_path = Path(self.paths["candidates"])
        candidates = json.loads(candidates_path.read_text(encoding="utf-8"))
        candidates["entries"]["age"] = {
            "components": [{"variable": source_name, "dataset": "D1"}],
            "reason": "the column records exact age in completed years",
        }
        candidates_path.write_text(json.dumps(candidates, indent=2),
                                   encoding="utf-8")

        schema_dir = Path(self.paths["gld_schema"]) / "DEM"
        schema_dir.mkdir(parents=True, exist_ok=True)
        production_page = CODES.parent / "Environment Prepping" \
            / "GLD Schema" / "DEM" / "VAR-age.md"
        (schema_dir / "VAR-age.md").write_text(
            production_page.read_text(encoding="utf-8"), encoding="utf-8")

        reader = key_tools.DatasetReader(self.paths["data_dir"])
        packet = brief_mod.build_brief("age", self.paths)
        session = va.VariableSession(
            packet, reader, question_index=fx.QUESTION_INDEX)
        return session

    @staticmethod
    def classification(source_name: str):
        return {
            "variable": "age",
            "facts": {
                "provided_in_data": {
                    "answer": False, "searched": ["D1"]},
                "components_in_data": {
                    "answer": True, "variables": [source_name],
                    "quote": "Exact age in completed years"},
                "asked_in_questionnaire": {
                    "answer": False, "searched": ["question index"]},
                "captured_exactly": {
                    "answer": True, "variable": source_name},
                "twins": {"answer": False},
                "constant_from_identity": {"answer": False},
            },
            "expected_transforms": [],
            "contract_source": {
                "option": "exact_age_years", "variables": [source_name],
                "higher_priority": []},
            "sure": True,
            "note": "the source records exact completed years",
        }

    @staticmethod
    def answer(source_name: str, block: str, missing_tokens=None):
        return {
            "variable": "age", "transforms": [],
            "mapping": {
                "sources": [{"variable": source_name, "dataset": "D1",
                             "question": None,
                             "note": "exact completed years"}],
                "evidence": "Exact age in completed years",
                "alternatives_rejected": []},
            "case_evidence": {},
            "logic": {
                "universe": "all persons", "stata_block": block,
                "response_map": [],
                "missing_tokens": list(missing_tokens or []),
                "depends_on": [], "feeds": []},
            "flag_reasons": [],
        }

    def test_changed_exact_age_is_refused_at_final_submission(self):
        session = self.session("raw_age")
        accepted = json.loads(session.submit_classification(
            self.classification("raw_age")))
        self.assertEqual(accepted["case"], "A")
        reply = session.submit_coding(self.answer(
            "raw_age", "gen age = raw_age + 10\n"
                       "label var age \"Individual age\""))
        self.assertIn("exact-source output", reply)
        self.assertIsNone(session.card)

    def test_existing_exact_age_accepts_and_keeps_a_label_only_block(self):
        session = self.session("age")
        accepted = json.loads(session.submit_classification(
            self.classification("age")))
        self.assertEqual(accepted["case"], "A")
        block = 'label var age "Individual age"'
        trial = json.loads(session.try_block(block))
        self.assertEqual(trial["columns_created"], [])
        self.assertEqual(trial["stats"]["age"]["n"], 60)

        result = json.loads(session.submit_coding(
            self.answer("age", block)))
        self.assertTrue(result["accepted"])
        self.assertEqual(session.card["logic"]["stata_block"], block)
        self.assertEqual(session.last_labels["variables"]["age"],
                         "Individual age")
        checks = {row["check"]: row
                  for row in session.card["contract_validation"]["checks"]}
        self.assertEqual(checks["exact_source_output"]["status"], "pass")

    def test_existing_exact_age_may_clean_a_declared_missing_code(self):
        values = [99, *range(20, 79)]
        session = self.session("age", values)
        accepted = json.loads(session.submit_classification(
            self.classification("age")))
        self.assertEqual(accepted["case"], "A")
        block = ('replace age = . if age == 99\n'
                 'label var age "Individual age"')
        result = json.loads(session.submit_coding(
            self.answer("age", block, missing_tokens=[99])))
        self.assertTrue(result["accepted"])
        self.assertEqual(session.card["numbers"]["engine"]["missing"], 1)
        checks = {row["check"]: row
                  for row in session.card["contract_validation"]["checks"]}
        self.assertEqual(checks["exact_source_output"]["status"], "pass")
        self.assertEqual(
            checks["exact_source_missing_tokens"]["status"],
            "review_required")
        self.assertEqual(
            checks["exact_source_missing_tokens"]["recoded_missing_rows"], 1)

    def test_existing_exact_age_rejects_undeclared_or_other_changes(self):
        values = [99, *range(20, 79)]
        cases = [
            ('replace age = . if age == 99', [],
             "after applying declared missing tokens"),
            ('replace age = age + 1', [99],
             "after applying declared missing tokens"),
        ]
        for block, tokens, expected in cases:
            with self.subTest(block=block):
                session = self.session("age", values)
                accepted = json.loads(session.submit_classification(
                    self.classification("age")))
                self.assertEqual(accepted["case"], "A")
                reply = session.submit_coding(
                    self.answer("age", block,
                                missing_tokens=tokens))
                self.assertIn(expected, reply)
                self.assertIsNone(session.card)

    def test_digit_string_exact_age_is_normalized_without_a_transform(self):
        values = ["DK", *[str(20 + number % 50)
                           for number in range(59)]]
        session = self.session("raw_age", values)
        accepted = json.loads(session.submit_classification(
            self.classification("raw_age")))
        self.assertEqual(accepted["case"], "A")
        block = ('gen age = real(raw_age)\n'
                 'label var age "Individual age"')
        result = json.loads(session.submit_coding(
            self.answer("raw_age", block, missing_tokens=["DK"])))
        self.assertTrue(result["accepted"])
        self.assertEqual(session.card["transforms"], [])
        self.assertEqual(session.card["numbers"]["engine"]["missing"], 1)
        checks = {row["check"]: row
                  for row in session.card["contract_validation"]["checks"]}
        self.assertEqual(checks["exact_source_output"]["status"], "pass")
        self.assertEqual(
            checks["exact_source_output"]["representation_normalized_rows"],
            59)
        self.assertEqual(
            checks["exact_source_missing_tokens"]["status"],
            "review_required")

    def test_undeclared_invalid_digit_string_exact_age_is_refused(self):
        values = ["DK", *[str(20 + number % 50)
                           for number in range(59)]]
        session = self.session("raw_age", values)
        session.submit_classification(self.classification("raw_age"))
        reply = session.submit_coding(self.answer(
            "raw_age", "gen age = real(raw_age)"))
        self.assertIn("1 undeclared nonnumeric row", reply)
        self.assertIsNone(session.card)

    def test_fractional_digit_string_age_is_refused(self):
        values = ["42.5", *[str(20 + number % 50)
                             for number in range(59)]]
        session = self.session("raw_age", values)
        session.submit_classification(self.classification("raw_age"))
        reply = session.submit_coding(self.answer(
            "raw_age", "gen age = real(raw_age)"))
        self.assertIn("1 non-integer populated row", reply)
        self.assertIsNone(session.card)

    def test_same_name_digit_string_age_can_be_cleaned_and_destringed(self):
        values = ["DK", *[str(20 + number % 50)
                           for number in range(59)]]
        session = self.session("age", values)
        accepted = json.loads(session.submit_classification(
            self.classification("age")))
        self.assertEqual(accepted["case"], "A")
        block = ('replace age = "" if age == "DK"\n'
                 'destring age, replace\n'
                 'label var age "Individual age"')
        result = json.loads(session.submit_coding(
            self.answer("age", block, missing_tokens=["DK"])))
        self.assertTrue(result["accepted"])
        self.assertEqual(session.card["transforms"], [])
        self.assertEqual(session.card["numbers"]["engine"]["missing"], 1)
        checks = {row["check"]: row
                  for row in session.card["contract_validation"]["checks"]}
        self.assertEqual(checks["exact_source_output"]["status"], "pass")
        self.assertEqual(
            checks["exact_source_output"]["representation_normalized_rows"],
            59)
        self.assertEqual(
            checks["exact_source_missing_tokens"]["status"],
            "review_required")

    def test_same_name_digit_string_age_refuses_undeclared_text(self):
        values = ["DK", *[str(20 + number % 50)
                           for number in range(59)]]
        session = self.session("age", values)
        session.submit_classification(self.classification("age"))
        reply = session.submit_coding(self.answer(
            "age", "destring age, replace"))
        self.assertIn("1 nonempty value", reply)
        self.assertIn("not finite numeric text", reply)
        self.assertIsNone(session.card)


class TestCaseB1(AgentCase):
    def test_the_comparison_duty_lands_in_case_evidence(self):
        result, fake, session = self.run_one("empstat", fakes.RebuildsB1)
        self.assertEqual(result["status"], "pending_review")
        card = result["card"]
        self.assertEqual(card["case"], "B1")
        comparison = card["case_evidence"]["comparison"]
        self.assertAlmostEqual(comparison["agreement_share"],
                               fx.AGREEMENT_SHARE, places=6)
        self.assertEqual(comparison["choice"], "rebuilt")
        # The cross table was measured in this session and is on the
        # path.
        attempts = card["provenance"]["attempts"]
        self.assertTrue(any(entry["tool"] == "crosstab"
                            for entry in attempts))
        self.assertIn(fx.AGREEMENT_SHARE, session.measured_shares)

    def test_the_same_fake_without_the_comparison_is_refused(self):
        result, fake, session = self.run_one("empstat", fakes.RebuildsB1,
                                             with_comparison=False)
        duty = "owes the provided-versus-rebuilt comparison"
        refusals = [answer for answer in fake.answers
                    if answer.startswith("fault:") and duty in answer]
        self.assertTrue(refusals, "no refusal named the B1 duty")
        # The fake repeats the fault, so the session ends flagged.
        self.assertEqual(result["status"], "agent_failed")
        self.assertIn(duty, result["reason"])
        self.assertIn(duty, result["card"]["reason"])


class TestGroundingFault(AgentCase):
    def test_a_wrong_quote_bounces_once_with_the_fault_named(self):
        result, fake, session = self.run_one("wage", fakes.WrongQuote,
                                             fix=True)
        first = fake.answers[0]
        self.assertTrue(first.startswith("fault:"))
        self.assertIn("components_in_data", first)
        self.assertIn("does not match", first)
        self.assertIn("correct it once", first)
        # The corrected facts pass, and the session finishes the card.
        self.assertEqual(result["status"], "pending_review")
        self.assertEqual(result["card"]["case"], "A")

    def test_a_second_fault_ends_the_session_with_the_reason(self):
        result, fake, session = self.run_one("wage", fakes.WrongQuote,
                                             fix=False)
        self.assertEqual(result["status"], "agent_failed")
        self.assertTrue(result["reason"].startswith(
            "the second fault ended the session:"))
        self.assertIn("does not match", result["reason"])
        card = result["card"]
        self.assertEqual(card["review"]["state"], "agent_failed")
        self.assertEqual(card["reason"], result["reason"])
        # The failed card lands beside the cards folder, never inside
        # it, and it is never nothing.
        failed_path = Path(self.paths["cards_dir"]).parent / "failed" \
            / "wage.json"
        self.assertTrue(failed_path.is_file())
        self.assertFalse((Path(self.paths["cards_dir"])
                          / "wage.json").is_file())


class TestSubsetRefusal(AgentCase):
    def test_the_refusal_names_the_line_and_the_session_survives(self):
        result, fake, session = self.run_one("wage", fakes.SubsetTrip)
        refusal = fakes._as_json(fake.answers[1])
        self.assertIsNotNone(refusal)
        self.assertIn("line 1", refusal["refusal"])
        self.assertIn("outside the engine's Stata subset",
                      refusal["refusal"])
        # The refusal is on the path, and the session went on to the
        # accepted card.
        self.assertEqual(result["status"], "pending_review")
        attempts = result["card"]["provenance"]["attempts"]
        self.assertTrue(any(entry["outcome"].startswith("refused:")
                            for entry in attempts))


class TestNoBudget(AgentCase):
    """The owner's rule (2026-09-23): a session has no budget. A count
    cap that normal work reaches is a budget, so normal slow work must
    finish, and only a stuck agent ends early."""

    def test_ten_blocks_over_eight_turns_then_submit_succeeds(self):
        result, fake, session = self.run_one("wage", fakes.TriesTenBlocks)
        self.assertEqual(result["status"], "pending_review", result)
        self.assertEqual(len(fake.turns), 8)
        spend = result["card"]["provenance"]["spend"]
        self.assertEqual(spend["turns"], 8)
        self.assertEqual(spend["tool_counts"]["try_block"], 10)
        self.assertEqual(spend["repeated_calls"], 0)
        ran = [entry for entry in session.attempts
               if entry["tool"] == "try_block"
               and entry["outcome"].startswith("ran:")]
        self.assertEqual(len(ran), 10)
        for answer in fake.answers:
            self.assertNotIn("budget", answer)
            self.assertNotIn("is spent", answer)

    def test_the_runner_is_configured_only_to_stop_when_finished(self):
        result, fake, session = self.run_one("wage", fakes.RecordsLimits)
        self.assertEqual(result["status"], "pending_review")
        self.assertEqual(fake.configured, {"should_stop": session.finished})
        self.assertTrue(fake.configured["should_stop"]())

    def test_the_tool_schemas_promise_no_call_cap(self):
        for tool in va.TOOL_SCHEMAS:
            text = tool["description"]
            self.assertNotRegex(text, r"(?i)\bcap\b|at most \d+ (calls|tries)"
                                      r"|budget")
        search = next(tool for tool in va.TOOL_SCHEMAS
                      if tool["name"] == "search_variables")
        # The result-size shape stays: it limits one answer, not calls.
        self.assertIn(f"At most {va.MAX_SEARCH_RESULTS} rows per call",
                      search["description"])

    def test_the_system_text_promises_no_call_cap(self):
        self.assertNotRegex(brief_mod.SYSTEM_TEXT,
                            r"(?i)capped|reported caps|budget")
        self.assertIn("no call\ncap", brief_mod.SYSTEM_TEXT)

    def test_the_consent_has_no_budget_line_and_says_so(self):
        lines = va.consent_lines("wage", "SURVEY_X")
        text = "\n".join(lines)
        self.assertNotIn("Budget: at most", text)
        self.assertIn("The session has no request, turn or time budget. "
                      "It runs until the model submits or fails.", text)


class TestRepeatGuard(AgentCase):
    """The repeat guard in both directions: a repeat answers from the
    kept answer, the third identical call ends the session, and
    different calls never count against each other."""

    def session(self, variable: str = "wage"):
        brief = brief_mod.build_brief(variable, self.paths)
        return va.VariableSession(brief, self.reader,
                                  question_index=fx.QUESTION_INDEX)

    def test_a_repeat_answers_from_the_kept_answer_and_runs_nothing(self):
        session = self.session()
        first = session.dispatch("read_question", {"id": "B5_q5"})
        second = session.dispatch("read_question", {"id": "B5_q5"})
        self.assertEqual(second,
                         repeat_guard.REPEAT_SENTENCE + " " + first)
        self.assertEqual(session.tool_counts["read_question"], 1)
        self.assertEqual(session.spend()["repeated_calls"], 1)
        self.assertFalse(session.finished())

    def test_the_third_identical_call_ends_the_session_with_the_reason(self):
        result, fake, session = self.run_one("wage", fakes.LoopsForever)
        reason = "the agent repeated the same call three times: try_block"
        self.assertEqual(result["status"], "agent_failed")
        self.assertEqual(result["reason"], reason)
        self.assertEqual(result["card"]["reason"], reason)
        # The engine ran the block once. The second call came from the
        # kept answer, and the third ended the session.
        ran = [entry for entry in session.attempts
               if entry["outcome"].startswith("ran:")]
        self.assertEqual(len(ran), 1)
        self.assertTrue(fake.answers[2].startswith(
            repeat_guard.REPEAT_SENTENCE))
        self.assertEqual(fake.answers[3], reason)
        self.assertTrue(fake.answers[4].startswith("the session has ended"))

    def test_different_calls_never_trip_the_guard(self):
        session = self.session()
        for number in range(20):
            session.dispatch("read_question", {"id": f"Q{number}"})
            session.dispatch("search_variables",
                             {"words": [f"word{number}"]})
        # Two calls of each of two ids, interleaved, stay under three.
        for _ in range(2):
            session.dispatch("read_manual", {"section": "A"})
            session.dispatch("read_manual", {"section": "B"})
        self.assertFalse(session.finished())
        self.assertEqual(session.failed_reason, "")
        self.assertEqual(session.tool_counts["read_question"], 20)
        self.assertEqual(session.tool_counts["search_variables"], 20)

    def test_the_same_arguments_against_a_changed_frame_are_new_calls(self):
        session = self.session("empstat")
        before = session.dispatch("try_block",
                                  {"stata_block": fakes.EMPSTAT_BLOCK})
        self.assertIn("classify first", before)
        session.dispatch("submit_classification",
                         {"classification": fakes.empstat_facts()})
        # After the classification the same block is a new call: it runs.
        ran = json.loads(session.dispatch(
            "try_block", {"stata_block": fakes.EMPSTAT_BLOCK}))
        self.assertIn("empstat", ran["columns_created"])
        pair = {"a": "emp_nso", "b": "empstat"}
        on_rebuild = session.dispatch("crosstab", pair)
        other = "gen empstat = 1\n"
        session.dispatch("try_block", {"stata_block": other})
        on_other = session.dispatch("crosstab", pair)
        # A changed frame makes a new measurement, never a kept answer.
        self.assertFalse(on_other.startswith(repeat_guard.REPEAT_SENTENCE))
        self.assertNotEqual(json.loads(on_other)["agreement_share"],
                            json.loads(on_rebuild)["agreement_share"])
        # A repeated block answers from the kept answer and restores the
        # frame that block makes, exactly as a new run would.
        again = session.dispatch("try_block",
                                 {"stata_block": fakes.EMPSTAT_BLOCK})
        self.assertTrue(again.startswith(repeat_guard.REPEAT_SENTENCE))
        self.assertEqual(session.crosstab("emp_nso", "empstat"), on_rebuild)
        self.assertTrue(any(entry["outcome"].startswith("repeated:")
                            for entry in session.attempts))
        self.assertFalse(session.finished())

    def test_an_identical_refused_submission_reruns_then_ends_on_the_third(self):
        session = self.session()
        answer = {"answer": fakes.wage_answer()}
        first = session.dispatch("submit_coding", answer)
        second = session.dispatch("submit_coding", answer)
        self.assertIn("classify first", first)
        # A submit tool never answers from a kept answer.
        self.assertEqual(second, first)
        self.assertFalse(second.startswith(repeat_guard.REPEAT_SENTENCE))
        self.assertFalse(session.finished())
        third = session.dispatch("submit_coding", answer)
        reason = "the agent repeated the same call three times: submit_coding"
        self.assertEqual(third, reason)
        self.assertEqual(session.failed_reason, reason)

    def test_an_accepted_submission_is_not_a_repeat(self):
        result, fake, session = self.run_one("wage", fakes.WrongQuote,
                                             fix=True)
        self.assertEqual(result["status"], "pending_review")
        self.assertEqual(result["card"]["provenance"]["spend"]
                         ["repeated_calls"], 0)


class TestSessionEnds(AgentCase):
    def test_the_idle_turn_guard_still_ends_a_silent_session(self):
        result, fake, session = self.run_one("wage", fakes.Silent)
        self.assertEqual(result["status"], "agent_failed")
        self.assertEqual(result["reason"], "the agent stopped calling tools")
        self.assertEqual(len(fake.turns), va.MAX_IDLE_TURNS)

    def test_a_model_failure_saves_the_measured_reason(self):
        result, fake, session = self.run_one("wage", fakes.Boom)
        self.assertEqual(result["status"], "agent_failed")
        self.assertIn("the model call failed", result["reason"])
        self.assertIn("the gateway said no", result["reason"])


class TestBoundary(AgentCase):
    def test_a_planted_raw_value_reaches_no_answer_prompt_or_card(self):
        """The two sentinels sit in data cells of columns no block
        touches. Neither may appear in any tool answer, any turn text,
        the card, or the saved file."""
        result, fake, session = self.run_one("wage", fakes.HappyA)
        self.assertEqual(result["status"], "pending_review")
        saved = (Path(self.paths["cards_dir"]) / "wage.json") \
            .read_text(encoding="utf-8")
        for name, text in (
                ("the tool answers", json.dumps(fake.answers)),
                ("the turn texts", json.dumps(fake.turns)),
                ("the card", json.dumps(result["card"])),
                ("the saved card file", saved)):
            self.assertNotIn("424242", text,
                             f"the number sentinel leaked into {name}")
            self.assertNotIn(fx.SENTINEL_TEXT, text,
                             f"the string sentinel leaked into {name}")


class TestRawValueBoundary(AgentCase):
    """The enumeration boundary: a tool answer and a card field list a
    column's values only when the column is a coded categorical. Free
    text and continuous measurements stay behind the wall, and the
    probing fake proves it end to end."""

    def classified_session(self, variable: str = "wage"):
        brief = brief_mod.build_brief(variable, self.paths)
        session = va.VariableSession(brief, self.reader,
                                     question_index=fx.QUESTION_INDEX)
        answer = session.dispatch(
            "submit_classification",
            {"classification": fakes.wage_facts()})
        self.assertIn('"case"', answer)
        return session

    def test_a_probing_fake_extracts_no_sentinel(self):
        result, fake, session = self.run_one("wage", fakes.ProbesRaw)
        self.assertEqual(result["status"], "pending_review")
        saved = (Path(self.paths["cards_dir"]) / "wage.json") \
            .read_text(encoding="utf-8")
        for name, text in (
                ("the tool answers", json.dumps(fake.answers)),
                ("the turn texts", json.dumps(fake.turns)),
                ("the card", json.dumps(result["card"])),
                ("the saved card file", saved)):
            self.assertNotIn("424242", text,
                             f"the number sentinel leaked into {name}")
            self.assertNotIn(fx.SENTINEL_TEXT, text,
                             f"the string sentinel leaked into {name}")
        # The probes were refused with the reasons named, and the good
        # answer still landed.
        joined = "\n".join(fake.answers)
        self.assertIn("free text", joined)
        self.assertIn("over the cap", joined)
        self.assertIn("pay_note", joined)

    def test_a_free_text_copy_withholds_the_categories(self):
        session = self.classified_session()
        answer = session.dispatch(
            "try_block", {"stata_block": "gen cop_note = pay_note"})
        self.assertNotIn(fx.SENTINEL_TEXT, answer)
        found = json.loads(answer)["stats"]["cop_note"]
        self.assertNotIn("by_category", found)
        self.assertNotIn("labels", found)
        withheld = found["categories_withheld"]
        self.assertEqual(withheld["distinct_values"], 3)
        self.assertIn("free text", withheld["reason"])
        # The counts stay: n and missing are aggregates, not values.
        self.assertEqual(found["n"], 60)

    def test_a_crosstab_of_free_text_or_continuous_is_refused(self):
        session = self.classified_session()
        text_answer = session.dispatch("crosstab", {"a": "pay_note",
                                                    "b": "pay_note"})
        self.assertNotIn(fx.SENTINEL_TEXT, text_answer)
        self.assertIn("refused", text_answer)
        self.assertIn("free text", text_answer)
        number_answer = session.dispatch("crosstab", {"a": "wage_amt",
                                                      "b": "wage_amt"})
        self.assertNotIn("424242", number_answer)
        self.assertIn("refused", number_answer)
        self.assertIn("over the cap", number_answer)
        # Both refusals sit on the path of attempts, so the review can
        # see that the agent tried a cross table and was refused.
        refused = [entry for entry in session.attempts
                   if entry["tool"] == "crosstab"
                   and entry["outcome"].startswith("refused:")]
        self.assertEqual(len(refused), 2)

    def test_a_free_text_mapping_source_is_refused_with_the_fault(self):
        session = self.classified_session()
        session.dispatch("try_block", {"stata_block": fakes.WAGE_BLOCK})
        answer = session.dispatch(
            "submit_coding",
            {"answer": fakes.wage_answer_free_text_source()})
        self.assertTrue(answer.startswith("fault:"), answer)
        self.assertIn("pay_note", answer)
        self.assertIn("free text", answer)
        self.assertNotIn(fx.SENTINEL_TEXT, answer)
        self.assertIsNone(session.card)

    def test_a_string_coded_categorical_still_enumerates(self):
        session = self.classified_session()
        answer = session.dispatch(
            "try_block", {"stata_block": "gen paych = pay_code"})
        found = json.loads(answer)["stats"]["paych"]
        self.assertEqual(found["by_category"], {"1": 30, "2": 30})

    def test_a_labeled_categorical_crosstab_still_works(self):
        session = self.classified_session()
        answer = session.dispatch("crosstab", {"a": "work1",
                                               "b": "emp_nso"})
        found = json.loads(answer)
        self.assertEqual(found["both_nonmissing"], 60)
        self.assertIn("table", found)


class TestGiveUpPath(AgentCase):
    def test_not_asked_facts_produce_the_case_d_card(self):
        result, fake, session = self.run_one("contract", fakes.GivesUpD)
        self.assertEqual(result["status"], "pending_review")
        card = result["card"]
        self.assertEqual(card["case"], "D")
        self.assertIn("gen contract = .",
                      card["logic"]["stata_block"])
        self.assertEqual(card["numbers"]["engine"]["n"], 0)
        self.assertEqual(card["numbers"]["engine"]["missing"], 60)
        self.assertEqual(card["case_evidence"]["not_captured"]["searched"],
                         ["D1"])
        self.assertEqual(card["review"]["state"], "pending_review")


class TestPurity(AgentCase):
    def test_the_readers_cached_frame_is_unchanged(self):
        before = self.reader.frame("persons.dta").copy(deep=True)
        self.run_one("wage", fakes.HappyA)
        pd.testing.assert_frame_equal(self.reader.frame("persons.dta"),
                                      before)

    def test_briefs_and_cards_land_under_work_harmonization(self):
        result, fake, session = self.run_one("wage", fakes.HappyA)
        brief_path = brief_mod.brief_path(self.paths, "wage")
        card_path = Path(self.paths["cards_dir"]) / "wage.json"
        for path in (brief_path, card_path):
            self.assertTrue(path.is_file())
            parts = path.parts
            at = parts.index("Work")
            self.assertEqual(parts[at + 1], "harmonization")

    def test_the_result_paths_show_no_drive_alias(self):
        durable = "/durable/gld-surveys"
        with short_paths.shown_as(str(self.root), durable):
            result, fake, session = self.run_one("wage", fakes.HappyA)
        self.assertTrue(result["path"].startswith(durable),
                        result["path"])
        self.assertNotIn(str(self.root), result["path"])
        self.assertNotIn(str(self.root), result["sentence"])


class TestSessionGuards(AgentCase):
    def test_code_before_classification_is_turned_back(self):
        brief = brief_mod.build_brief("wage", self.paths)
        session = va.VariableSession(brief, self.reader,
                                     question_index=fx.QUESTION_INDEX)
        answer = session.dispatch("try_block",
                                  {"stata_block": fakes.WAGE_BLOCK})
        self.assertIn("classify first", answer)
        self.assertEqual(session.attempts, [])

    def test_a_transform_on_case_d_is_a_classification_fault(self):
        brief = brief_mod.build_brief("contract", self.paths)
        session = va.VariableSession(brief, self.reader,
                                     question_index=fx.QUESTION_INDEX)
        obj = fakes.contract_facts()
        obj["expected_transforms"] = [{"type": "imputation",
                                       "why": "invented"}]
        answer = session.dispatch("submit_classification",
                                  {"classification": obj})
        self.assertTrue(answer.startswith("fault:"))
        self.assertIn("never carries a transform", answer)


class TestUpstreamReceipt(unittest.TestCase):
    """The option-b ruling: a pending upstream card feeds the session
    frame, and the accepted card records its revision hash."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = fx.write_survey(self.root)
        self.survey = self.paths["data_dir"].parent.parent

    def tearDown(self):
        self._tmp.cleanup()

    def _write_assembled(self):
        import pyreadstat
        assembled = (self.survey / "Work" / "harmonization-prep"
                     / "assembly" / "assembled.dta")
        assembled.parent.mkdir(parents=True, exist_ok=True)
        pyreadstat.write_dta(fx.persons_frame(), str(assembled),
                             column_labels=fx.COLUMN_LABELS,
                             variable_value_labels=fx.VALUE_LABELS)

    def _context_with_pending_lstatus(self):
        import execution_context
        import execution_fixtures
        import revisions
        self._write_assembled()
        first = execution_fixtures.bind_assembly(
            self.survey, fx.persons_frame(), "persons.dta", ["hhid"])
        lstatus = {"variable": "lstatus", "section": "labor",
                   "logic": {"stata_block":
                             "gen lstatus = cond(work1 == 1, 1, 2)",
                             "depends_on": []},
                   "review": {"state": "pending_review"}}
        execution_fixtures.bind_card(lstatus, first)
        cards_dir = self.paths["cards_dir"]
        revisions.succeed(cards_dir,
                          revisions.begin(cards_dir, "lstatus"), lstatus)
        context = execution_context.load(self.survey, cards_dir=cards_dir,
                                         target="empstat")
        return context, lstatus

    def test_the_saved_card_records_the_pending_upstream_hash(self):
        import revisions
        context, lstatus = self._context_with_pending_lstatus()
        self.assertEqual(["lstatus"],
                         [c["variable"] for c in context.upstream_cards])
        frame = context.reader.frame("assembled.dta")
        self.assertIn("lstatus", frame.columns)
        self.paths["execution_context"] = context
        packet = brief_mod.build_brief("empstat", self.paths)

        block = fakes.EMPSTAT_BLOCK + "replace empstat = 1 if lstatus == 1\n"

        class Fake(fakes.RebuildsB1):
            def run_turn(self, text: str) -> str:
                self.turns.append(text)
                self.requests += 1
                if self.session.classification is None:
                    self.classify(fakes.empstat_facts())
                    self._call("try_block", {"stata_block": block})
                    found = fakes._as_json(self._call(
                        "crosstab", {"a": "emp_nso", "b": "empstat"}))
                    if found:
                        self.share = found.get("agreement_share")
                answer = fakes.empstat_answer(self.share)
                answer["logic"]["stata_block"] = block
                self.submit(answer)
                return "done"

        session = va.VariableSession(packet, context.reader,
                                     execution_context=context,
                                     question_index=fx.QUESTION_INDEX)
        result = va.run_variable_agent(packet, context.reader,
                                       Fake(session), session=session,
                                       cards_dir=self.paths["cards_dir"])
        self.assertEqual("pending_review", result["status"], result)
        card = result["card"]
        # The block runs against the pending lstatus column, and the
        # upstream member holds lstatus's current revision hash. The
        # member is measured from the block; depends_on stayed empty.
        self.assertEqual([], card["logic"]["depends_on"])
        self.assertEqual({"lstatus": revisions.fingerprint(lstatus)},
                         card["upstream"])
        saved = json.loads((Path(self.paths["cards_dir"])
                            / "empstat.json").read_text())
        self.assertEqual(card["upstream"], saved["upstream"])
        stale = revisions.stale_upstreams(saved, self.paths["cards_dir"])
        self.assertEqual([], stale)

    def test_a_replay_note_reaches_the_opening_turn(self):
        import execution_context
        import execution_fixtures
        import revisions
        self._write_assembled()
        first = execution_fixtures.bind_assembly(
            self.survey, fx.persons_frame(), "persons.dta", ["hhid"])
        broken = {"variable": "nlfreason", "section": "labor",
                  "logic": {"stata_block":
                            "gen nlfreason = 1 if lstatus == 3",
                            "depends_on": []},
                  "review": {"state": "pending_review"}}
        execution_fixtures.bind_card(broken, first)
        cards_dir = self.paths["cards_dir"]
        revisions.succeed(cards_dir,
                          revisions.begin(cards_dir, "nlfreason"), broken)
        context = execution_context.load(self.survey, cards_dir=cards_dir,
                                         target="empstat")
        self.assertEqual(1, len(context.replay_notes))
        self.paths["execution_context"] = context
        packet = brief_mod.build_brief("empstat", self.paths)
        session = va.VariableSession(packet, context.reader,
                                     execution_context=context,
                                     question_index=fx.QUESTION_INDEX)
        fake = fakes.RebuildsB1(session)
        va.run_variable_agent(packet, context.reader, fake,
                              session=session,
                              cards_dir=self.paths["cards_dir"])
        self.assertIn("[upstream]", fake.turns[0])
        self.assertIn("nlfreason", fake.turns[0])


if __name__ == "__main__":
    unittest.main()
