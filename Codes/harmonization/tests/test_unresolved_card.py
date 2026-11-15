"""The unresolved card (build B1, R6) and the code labels of R7.

Added (2026-09-30, B1 run loop). The owner approved R6 and R7 on 2026-09-30:
"R1, R2, R3, R4, R6 and R7 "yes"". Spec R6: "One short card for every
unresolved case: WHAT; SOURCE when a column is named; one LOGIC line with
the reason; NOTES with the evidence that is missing; a flag mark; the keys
[s] and [k]. No [a] and no [c]."

The GEO run uses the synthetic assembly of the section run tests with a
scripted runner, so no model call and no network call happen. Every column,
code and label is invented.
"""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from unittest import mock  # noqa: E402

import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import questionnaire_extract  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_session  # noqa: E402
import survey_run  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_variable_executor import NAN, columns, run as execute  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import run_common  # noqa: E402
import test_draft_results as draft_tests  # noqa: E402
import test_proposal_review as lstatus_review  # noqa: E402
import test_section_run as run_tests  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402

# (origin, extra task fields, the LOGIC line)
CODE_CASES = (
    ("no_source", {}, "no source: the find found no column for this variable"),
    ("find_failed", {}, "the find failed, so no fill ran"),
    ("fill_failed", {}, "the fill gave no valid proposal"),
    ("waits_for", {"waits_for": "lstatus"}, "waits for lstatus"),
    # CHANGED (2026-10-01, B2 new constructions): B2 runs the closed
    # operations, so a calculation outside them waits for build D. Spec
    # decision E1: "The new constructions are a closed set of operations
    # that code runs." The line was "needs a calculation (build B2)".
    # CHANGED (2026-10-15, no plan labels): the line names no build of the
    # plan. Owner, 2026-10-15: "Please make sure that nothing says (build D)
    # or somethign int he runs". The two lines ended in "(build D)".
    ("cannot_run", {"strategy": "calculation_or_derivation"},
     "needs a calculation outside the closed operations (a later version of the app)"),
    ("cannot_run", {"strategy": "multi_question_construction"},
     "needs several questions (a later version of the app)"),
    ("result_changed", {}, "the approved result changed"),
)


@contextlib.contextmanager
def without_saved_find(survey, payload, section, origin):
    """For the origin find_failed, the saved find of the section is put
    aside while the block runs, and it comes back after it.

    Added (2026-10-03, hotfix, verifier round 1). A find_failed card with no
    decision now gets its fill in the next run when the find of its agent
    is saved (brief item 1b). Owner, 2026-10-03: "so its weird because find
    worked? and it still didnt save". A real find_failed card has no saved
    find, so the card test puts the saved find aside. The card and its
    LOGIC line stay as they were."""
    path = questionnaire_extract.find_path(
        questionnaire_extract._harmonization_root(Path(survey).resolve()),
        section, payload.revision)
    aside = path.with_name(path.name + ".aside")
    moved = origin == "find_failed" and path.exists()
    if moved:
        path.rename(aside)
    try:
        yield
    finally:
        if moved:
            aside.rename(path)


def calculation():
    """An invented subnatid1 calculation. Its schema allows it, but the
    runtime cannot run it in B1."""
    proposal = geo.subnatid1_recode()
    proposal["construction"] = {
        "strategy": "calculation_or_derivation",
        "expression": {"operator": "divide",
                       "arguments": [{"input": {"source_id": "Region"}},
                                     {"literal": 1}],
                       "parameters": []},
        "input_units": [{"input": {"source_id": "Region"},
                         "unit_or_format": "code"}],
        "evidence_refs": ["e1"], "explanation": "Invented calculation.",
    }
    return proposal


def model_unresolved(issue="No document explains the settlement codes.",
                     sources=True):
    """An invented unresolved model proposal of urban."""
    proposal = geo.urban_recode()
    if not sources:
        proposal["sources"] = []
        proposal["evidence"] = []
    proposal.update(status="unresolved", construction=None, domain=None)
    proposal["limitations"] = [{"affected_refs": [], "issue": issue,
                                "needed_evidence": "A codebook of Urban_Rural."}]
    return proposal


def logic(lines):
    """The text of the LOGIC block of the last card.

    CHANGED (2026-11-04, card spacing): the LOGIC line and the lines under
    it up to the first blank line, with one space between two words. The
    reason wraps at 72 columns now (proposal_review.PROSE_WIDTH). It was the
    LOGIC line alone. Owner, 2026-11-04: "Need more white space in that
    card. Its all packed text"."""
    start = [index for index, line in enumerate(lines) if line.startswith("LOGIC")][-1]
    held = [lines[start][11:]]
    for line in lines[start + 1:]:
        if not line.startswith(" " * 11) or not line.strip():
            break
        held.append(line)
    return " ".join(" ".join(held).split())


def title_of(variable):
    """The plain card title of one variable, for example "Geography (GEO)
    2/2 - urban".

    Added (2026-10-02, card titles). Owner, 2026-10-02: "can we remove GLD
    HARMONIZATIOn GHA 2025 QLFS in every variable?"."""
    return review.card_title([variable]).replace(" · ", " - ")


def card_of(lines, variable):
    """The lines of the last card of one variable, up to its decision.

    CHANGED (2026-10-02, card titles): a card starts at its title line
    (title_of), in place of a line "GLD HARMONIZATION - <survey> -
    <variable>"."""
    starts = [index for index, line in enumerate(lines) if line == title_of(variable)]
    part = lines[starts[-1]:]
    ends = [index for index, line in enumerate(part)
            if line.startswith(f"{variable} >")]
    return part[:ends[-1] + 1] if ends else part


class LogicLineTests(unittest.TestCase):
    def test_each_origin_has_its_line(self):
        proposal = unresolved("urban")
        for origin, fields, line in CODE_CASES:
            with self.subTest(origin=origin, **fields):
                self.assertEqual((line, False), review.unresolved_logic(
                    proposal, {"origin": origin, **fields}))

    def test_the_two_model_cases(self):
        codes = model_unresolved(review.CODES_UNREADABLE + " for Urban_Rural.")
        self.assertEqual(("the codes of Urban_Rural cannot be read", True),
                         review.unresolved_logic(codes, {}))
        other = model_unresolved()
        self.assertEqual(("the agent found no construction that runs today", False),
                         review.unresolved_logic(other, {}))
        # The words must start the issue.
        later = model_unresolved("The column is clear. " + review.CODES_UNREADABLE)
        self.assertFalse(review.unresolved_logic(later, {})[1])
        # A code attempt never takes the R7 line, even with the same words.
        self.assertEqual(("the fill gave no valid proposal", False),
                         review.unresolved_logic(codes, {"origin": "fill_failed"}))

    def test_every_strategy_that_cannot_run_names_a_build(self):
        runs = set(section_run.section_session.EXECUTABLE_STRATEGIES)
        for strategy in schema_catalog.STRATEGIES:
            if strategy in runs:
                continue
            with self.subTest(strategy=strategy):
                words, build = schema_catalog.STRATEGY_BUILDS[strategy]
                self.assertTrue(words and build)


class UnresolvedCardRunTests(unittest.TestCase):
    """The cards in a GEO run of the synthetic assembly."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def code_attempt(self, origin, **fields):
        """A new unresolved attempt from code for urban, as the run writes it."""
        return section_run._unresolved_attempt(
            self.case.survey, self.case.payload(), "urban", section="GEO",
            origin=origin, reason="Invented reason.", **fields)

    def test_each_code_origin_gets_the_short_card(self):
        code, _lines = self.case.front_door(run_tests.Script(), "yes", "a", None)
        self.assertEqual(2, code)
        for origin, fields, line in CODE_CASES:
            with self.subTest(origin=origin, **fields):
                attempt = self.code_attempt(origin, **fields)
                # CHANGED (2026-10-03, hotfix, verifier round 1): the
                # find_failed card runs with no saved find
                # (without_saved_find). Before, the saved find stayed, and
                # the card was shown. Now a saved find refills that card
                # (brief item 1b). The asserted card does not change.
                with without_saved_find(self.case.survey, self.case.payload(),
                                        "GEO", origin):
                    code, lines = self.case.run_section(None, "k")
                text = "\n".join(lines)
                self.assertEqual(0, code, text)
                self.assertEqual(line, logic(lines))
                self.assertIn("proposal: unresolved", text)
                # No column is named, so the card has no SOURCE block.
                self.assertFalse(any(item.startswith("SOURCE") for item in lines))
                self.assertNotIn("NUMBERS", text)
                self.assertNotIn("CHECKER", text)
                # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
                # short tag stands in its column with no colon (the approved NOTES
                # mockup).
                # CHANGED (2026-11-04, card spacing): the note wraps at 72
                # columns after its bullet, so the test reads the words with
                # one space between two words.
                self.assertIn("* needed " + section_run._NEEDED[origin],
                              " ".join(text.split()))
                self.assertIn("* limit   Invented reason.", text)
                self.assertIn(review.UNRESOLVED_FLAG, text)
                self.assertIn("[s] spawn agent (billable)   [k] skip", text)
                self.assertNotIn("[a]", text)
                self.assertNotIn("[c]", text)
                # [k] saves skip.json and counts as unresolved.
                self.assertTrue((attempt / review.SKIP_RECORD).is_file())
                self.assertEqual("unresolved", review.outcome(attempt))
                self.assertIn("GEO: 1 approved, 0 skipped, 1 unresolved, 0 open", text)
                task = json.loads((attempt / "task.json").read_text())
                self.assertEqual(origin, task["origin"])
                for key, value in fields.items():
                    self.assertEqual(value, task[key])

    def test_a_refused_approve_saves_nothing(self):
        code, _lines = self.case.front_door(run_tests.Script(), "yes", "a", None)
        self.assertEqual(2, code)
        attempt = self.code_attempt("no_source")
        code, lines = self.case.run_section(None, "a", "c", None)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn("An unresolved card cannot be approved.", text)
        self.assertFalse(any((attempt / name).exists()
                             for name in review.DECISION_RECORDS))
        self.assertEqual("open", review.outcome(attempt))
        self.assertIn("GEO: 1 approved, 0 skipped, 0 unresolved, 1 open", text)

    def test_a_skip_of_a_normal_card_counts_as_skipped(self):
        code, lines = self.case.front_door(run_tests.Script(), "yes", "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        attempt = self.case.current("urban")
        self.assertEqual("skipped", review.outcome(attempt))
        self.assertEqual("approved", review.outcome(self.case.current("subnatid1")))
        self.assertIn("GEO: 1 approved, 1 skipped, 0 unresolved, 0 open", text)

    def test_a_calculation_gets_the_cannot_run_card_with_no_execution(self):
        script = run_tests.Script()
        script.proposals["subnatid1"] = calculation
        code, lines = self.case.front_door(script, "yes", "k", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-01, B2 new constructions): the words of build D.
        # Spec decision E1: "The new constructions are a closed set of
        # operations that code runs." A subnatid1 calculation has no
        # operation, so it still gets the cannot_run card (B2 plan, R3). The
        # longer limit folds onto two card lines, so the test reads the card
        # with its line breaks as spaces.
        # CHANGED (2026-10-15, no plan labels): the two lines name no build
        # of the plan. They said "(build D)" and "which build D runs". Owner,
        # 2026-10-15: "Please make sure that nothing says (build D) or
        # somethign int he runs".
        flat = " ".join(text.split())
        self.assertIn("needs a calculation outside the closed operations (a later "
                      "version of the app)", flat)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("limit The proposal needs a calculation outside the closed "
                      "operations, which a later version of the app runs.", flat)
        self.assertNotIn("build D", flat)
        attempt = self.case.current("subnatid1")
        task = json.loads((attempt / "task.json").read_text())
        self.assertEqual(("cannot_run", "calculation_or_derivation"),
                         (task["origin"], task["strategy"]))
        # The model attempt stays as it is, with its proposal and no
        # execution, so build B2 can use it.
        model = attempt.parent / task["model_attempt"]
        self.assertNotEqual(model, attempt)
        kept = json.loads((model / "proposal.json").read_text())
        self.assertEqual("calculation_or_derivation", kept["construction"]["strategy"])
        self.assertFalse((model / review.RENDERED_BLOCK).exists())
        self.assertFalse((model / review.LOCAL_FAILURE_RECORD).exists())
        # The card names the column of the model proposal.
        card = card_of(lines, "subnatid1")
        self.assertTrue(any(line.startswith("SOURCE") for line in card))
        self.assertIn("Region", "\n".join(card))
        self.assertEqual("unresolved", review.outcome(attempt))
        # A recode of the same run executes as before.
        self.assertIn("urban approved", text)
        self.assertEqual("approved", review.outcome(self.case.current("urban")))
        self.assertIn("GEO: 1 approved, 0 skipped, 1 unresolved, 0 open", text)

    def test_the_codes_case_names_the_column_and_flags_it(self):
        script = run_tests.Script()
        script.proposals["urban"] = lambda: model_unresolved(
            review.CODES_UNREADABLE + ": no document explains Urban_Rural.")
        code, lines = self.case.front_door(script, "yes", "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual("the codes of Urban_Rural cannot be read", logic(lines))
        self.assertTrue(any(line.startswith("SOURCE") for line in card_of(lines, "urban")))
        self.assertIn(review.CODES_FLAG, text)
        self.assertNotIn(review.UNRESOLVED_FLAG, text)
        self.assertEqual("unresolved", review.outcome(self.case.current("urban")))

    def test_another_model_unresolved_proposal_gets_the_other_line(self):
        script = run_tests.Script()
        script.proposals["urban"] = lambda: model_unresolved(sources=False)
        code, lines = self.case.front_door(script, "yes", "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual("the agent found no construction that runs today",
                         logic(lines))
        self.assertIn(review.UNRESOLVED_FLAG, text)
        self.assertNotIn(review.CODES_FLAG, text)
        self.assertFalse(any(line.startswith("SOURCE") for line in card_of(lines, "urban")))

    def test_a_long_reason_shows_whole_and_wrapped_on_the_card(self):
        # Added (2026-11-14, card text has no limit). Owner, 2026-11-14: "No
        # text cut please, no interruptions, none of these rules of this
        # nature. Card text should flow to no limit." The reason of 900
        # characters and more is INVENTED.
        words = [f"invented{index:03d}" for index in range(75)] + ["end."]
        reason = " ".join(words)
        self.assertGreaterEqual(len(reason), 900)
        code, _lines = self.case.front_door(run_tests.Script(), "yes", "a", None)
        self.assertEqual(2, code)
        attempt = section_run._unresolved_attempt(
            self.case.survey, self.case.payload(), "urban", section="GEO",
            origin="fill_failed", reason=reason)
        with without_saved_find(self.case.survey, self.case.payload(), "GEO",
                                "fill_failed"):
            code, lines = self.case.run_section(None, "k")
        self.assertEqual(0, code, "\n".join(lines))
        proposal = json.loads((attempt / "proposal.json").read_text())
        self.assertEqual(reason, proposal["limitations"][0]["issue"])
        card = card_of(lines, "urban")
        # The card shows the whole reason, in order, on more than one line.
        self.assertIn("* limit " + reason, " ".join(" ".join(card).split()))
        held = [line for line in card if "invented" in line]
        self.assertGreater(len(held), 5)
        # Each line wraps at the card width, and no word is cut.
        self.assertTrue(all(len(line) <= review.LINE_LIMIT for line in card))
        tokens = [token for line in held for token in line.split()]
        self.assertEqual(words, [token for token in tokens if token in words])
        self.assertEqual(len(words), len([token for token in tokens
                                          if token.startswith("invented") or token == "end."]))

    def test_the_stored_reasons_keep_the_whole_text_and_small_counts_stay_hidden(self):
        # Added (2026-11-14, card text has no limit). The texts are INVENTED.
        reason = " ".join(f"invented{index:03d}" for index in range(80))
        self.assertGreater(len(reason), 900)
        # The whole text: failure.json keeps the whole reason, because the card shows it.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "task.json").write_text("{}", encoding="utf-8")
            section_session._section_failure(
                root, root, attempt_id="a1", variable="urban", status="failed",
                error_type="SectionSessionError", reason=reason)
            stored = json.loads((root / "failure.json").read_text(encoding="utf-8"))
        self.assertEqual(reason, stored["reason"])
        # The whole text: the last check message of a session keeps the whole text.
        slot = mock.Mock(_error_counts=[], last_check_message=None)
        section_session.VariableAgentSession._note_check_failure(
            slot, section_session.SectionSessionError(reason))
        self.assertEqual(reason, slot.last_check_message)
        # The whole text: a known error with a long message gives its whole message.
        self.assertEqual(reason, run_common._safe_error(
            section_session.SectionSessionError(reason)))
        # The protection holds: an error of another type still gives the safe line, with no text.
        self.assertEqual("The labor-status run failed safely (TypeError).",
                         run_common._safe_error(TypeError(reason)))
        # The protection holds: the rule of 30 people still hides a small count: 3 INVENTED
        # people with code 2 give no count of code 2.
        drafts = draft_tests.drafts_of(weight=[1.0] * 63, age=[30] * 63,
                                       minlaborage=[15] * 63)
        record = draft_tests.dr.summary("lstatus", [1] * 30 + [2] * 3 + [3] * 30,
                                        drafts)
        self.assertNotIn(2, [row["code"] for row in record["codes"]])
        self.assertNotIn(3, [row["count"] for row in record["codes"]])


class UnresolvedLstatusCardTests(unittest.TestCase):
    def test_an_unresolved_lstatus_gets_the_short_card(self):
        case = lstatus_review.ProposalReviewTests(
            methodName="test_persisted_result_is_aggregate_only_and_restart_safe")
        case.setUp()
        self.addCleanup(case.tearDown)
        case.proposal = unresolved("lstatus")
        lstatus_review.write_json(case.root / "proposal.json", case.proposal)
        lstatus_review.write_json(case.root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": "lstatus",
            "proposal": lstatus_review.pointer(case.root / "proposal.json"),
            "validation": {"schema_valid": True, "references_valid": True},
            "accepted_at_utc": "2026-09-30T12:00:00+00:00",
        })
        review.persist_checked_attempt(case.root, case.checked(
            "blocked", [None] * 5))
        screen, lines = case.screen("a", "k")
        decision = review.review_attempt(case.root, screen=screen)
        text = "\n".join(lines)
        # CHANGED (2026-10-02, card titles): the title is "Labour (LS) 2/3 -
        # lstatus", and it was "GLD HARMONIZATION - <survey> - labor status".
        self.assertIn("Labour (LS) 2/3 - lstatus", lines)
        # CHANGED (2026-10-04, lstatus fix A3, F26): the WHAT line comes
        # from the contract, as on every card. The assertion was
        # review._WHAT ("Labor status (GLD: 1 employed, 2 unemployed, 3
        # outside the labor force)"), which is gone. Owner, 2026-10-04:
        # "yes" to "card fixes now".
        # CHANGED (2026-11-04, card spacing): the WHAT line wraps at 74
        # columns, so the test reads the words with one space between two
        # words. It read the screen text, where the line was whole.
        self.assertIn(review._what_line("lstatus"), " ".join(text.split()))
        self.assertIn("Labor status (7-day ref period)", text)
        self.assertIn("proposal: unresolved", text)
        self.assertEqual("the agent found no construction that runs today",
                         logic(lines))
        self.assertNotIn("UNIVERSE", text)
        self.assertNotIn("NUMBERS", text)
        self.assertIn("An unresolved card cannot be approved.", text)
        self.assertEqual("skip", decision.decision)
        self.assertEqual("unresolved", review.outcome(case.root))


class OutcomeTests(unittest.TestCase):
    def test_a_failed_attempt_skip_is_unresolved_and_an_open_attempt_is_open(self):
        case = lstatus_review.ProposalReviewTests(
            methodName="test_persisted_result_is_aggregate_only_and_restart_safe")
        case.setUp()
        self.addCleanup(case.tearDown)
        self.assertEqual("open", review.outcome(case.root))
        review.persist_failed_attempt(
            case.root, stage="execution",
            error=runtime.ProposalConstructionError("Invented failure."))
        self.assertEqual("open", review.outcome(case.root))
        review.save_skip(case.root)
        self.assertEqual("unresolved", review.outcome(case.root))


class SameNameExecutorTests(unittest.TestCase):
    """An unresolved proposal of a variable whose raw column has its name.

    Added (2026-10-01, B1 run loop, verifier round 2). An unresolved
    proposal has no construction, so no construction replaces the raw
    column. Its result is a missing column, and a person cannot approve it.
    """

    def test_an_unresolved_proposal_over_a_raw_column_gives_missing_rows(self):
        before = {**columns(), "urban": [1.0, 0.0, NAN, 1.0, 0.0]}
        result = execute(unresolved("urban"), before)
        self.assertEqual([None] * 5, result.result.after["urban"])
        lstatus = executor.execute_lstatus(
            unresolved("lstatus"), {"q1": [1, 2, 1], "lstatus": [1, 3, 1]})
        self.assertEqual([None] * 3, lstatus.result.after["lstatus"])

    def test_a_construction_over_a_raw_column_still_needs_retention_or_an_alias(self):
        # The other direction: test_variable_executor.py and
        # test_proposal_executor.py hold the same refusal.
        before = {**columns(), "urban": [1.0, 0.0, NAN, 1.0, 0.0]}
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "existing urban input"):
            execute(geo.urban_recode(), before)


class SameNameCase(rf.RunCase):
    """The invented survey of the whole run and the checks of one short
    card. It holds no test.

    Added (2026-10-01, B1 run loop, verifier round 2)."""

    def current(self, variable):
        pointer = json.loads((self.work / "variables" / variable
                              / "current.json").read_text())
        return self.work / pointer["attempt_ref"]

    def section(self, section, *answers, runner_factory=None):
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section=section, say=lines.append,
                               ask=ask, runner_factory=(runner_factory
                                                        or rf.RunScript().factory))
        self.assertEqual([], held, "\n".join(lines))
        return code, lines

    def card(self, lines, variable):
        """The lines of the last card of one variable, from its box up to
        its decision.

        CHANGED (2026-10-02, card titles): the box is the card title of the
        variable (title_of). The lstatus box said "labor status"; it says
        "Labour (LS) 2/3 - lstatus" now, so the argument ``box`` is gone."""
        starts = [index for index, line in enumerate(lines)
                  if line == title_of(variable)]
        self.assertTrue(starts, variable)
        part = lines[starts[-1]:]
        end = next(index for index, line in enumerate(part)
                   if line.startswith(f"{variable} >"))
        return "\n".join(part[:end + 1])

    def assert_short_card(self, lines, variable, line):
        card = self.card(lines, variable)
        self.assertNotIn("local failure", card)
        self.assertEqual(line, logic(card.splitlines()))
        self.assertIn("proposal: unresolved", card)
        self.assertIn(review.UNRESOLVED_FLAG, card)
        self.assertIn("[s] spawn agent (billable)   [k] skip", card)
        self.assertNotIn("[a]", card)
        attempt = self.current(variable)
        self.assertIsNone(review.inspect_attempt(attempt).failure_stage)
        self.assertEqual("unresolved", review.outcome(attempt))
        # The do-file safety stays: the saved block is one Stata comment,
        # so it never replaces the raw column.
        block = (attempt / review.RENDERED_BLOCK).read_text()
        self.assertTrue(all(row.startswith("*") for row in block.splitlines()
                            if row.strip()), block)
        return attempt


# CHANGED (2026-10-01, B2 new constructions): the SUR agent holds 14
# variables (B2 plan, R7). Its first cards are the constants card (5 members
# on this fixture), the countrycode card from the fill, and the keys_unclear
# cards of hhid and pid (the fixture writes no unique-id-findings.json). Each
# SUR run below first answers these 4 cards with [k]. The SUR line then
# counts 5 skipped constants and 9 unresolved cards. B1 had 6 SUR variables
# and the line "SUR: 0 approved, 0 skipped, 6 unresolved, 0 open".
SUR_FIRST = ("k", "k", "k", "k")
SUR_LINE = "SUR: 0 approved, 5 skipped, 9 unresolved, 0 open"


class SameNameUnresolvedTests(SameNameCase):
    """The unresolved card of a variable whose raw column has its name.

    Added (2026-10-01, B1 run loop, verifier round 2). Spec R6: "One short
    card for every unresolved case". The invented survey of the whole run
    has the raw columns weight and age. The Stata template refuses an
    unresolved block over an existing column, so before this fix each card
    from code of weight was a local failure card, and its LOGIC reason was
    lost. The run now keeps the Stata block of an unresolved proposal as one
    comment, because a person cannot approve that card."""

    def test_the_no_source_card_of_a_raw_weight_is_the_short_card(self):
        # SUR: wave, int_year, int_month, weight, weight_q and survey. [a] on
        # the weight card is refused, then [k].
        code, lines = self.section("SUR", *SUR_FIRST, "k", "k", "k", "a", "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        attempt = self.assert_short_card(
            lines, "weight", "no source: the find found no column for this variable")
        # The other direction: the card cannot be approved, and the checker
        # result is not one that an approval accepts.
        refused = lines.index("weight > a")
        self.assertIn("An unresolved card cannot be approved.", lines[refused + 1])
        self.assertFalse((attempt / review.APPROVAL_RECORD).exists())
        checker = json.loads((attempt / review.CHECKER_RECORD).read_text())
        self.assertNotIn(checker["report"]["status"], {"pass", "review"})
        self.assertIn(SUR_LINE, text)

    def test_each_code_origin_with_a_raw_weight_gets_the_short_card(self):
        code, lines = self.section("SUR", *SUR_FIRST, "k", "k", "k", "k", "k", "k")
        self.assertEqual(0, code, "\n".join(lines))
        payload = section_run._load_or_build_payload(self.survey, section="SUR")
        for origin, fields, line in CODE_CASES:
            with self.subTest(origin=origin, **fields):
                section_run._unresolved_attempt(
                    self.survey, payload, "weight", section="SUR", origin=origin,
                    reason="Invented reason.", **fields)
                # CHANGED (2026-10-03, hotfix, verifier round 1): the
                # find_failed card runs with no saved find
                # (without_saved_find), because a saved find now refills it
                # (brief item 1b). The asserted card does not change.
                with without_saved_find(self.survey, payload, "SUR", origin):
                    code, lines = self.section("SUR", "k",
                                               runner_factory=rf.refuse)
                text = "\n".join(lines)
                self.assertEqual(0, code, text)
                self.assert_short_card(lines, "weight", line)
                # CHANGED (2026-10-26, screen layout): each note is a bullet,
                # and a short tag stands in its column with no colon.
                self.assertIn("* limit   Invented reason.", text)
                self.assertIn(SUR_LINE, text)

    def test_a_model_unresolved_proposal_with_a_raw_weight_gets_the_short_card(self):
        # A model proposal that is unresolved takes the same path as a card
        # from code. Its card names the column.
        def weight(_opening):
            proposal = unresolved("weight")
            proposal["sources"] = [{"id": "weight", "kind": "raw_answer",
                                    "missing_codes": []}]
            proposal["evidence"] = [{"id": "e1", "kind": "profile",
                                     "reference": "weight", "page": None,
                                     "quote": None}]
            return proposal

        script = rf.RunScript()
        script.find_columns["weight"] = ["weight"]
        script.proposals["weight"] = weight
        code, lines = self.section("SUR", *SUR_FIRST, "k", "k", "k", "k", "k", "k",
                                   runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        self.assert_short_card(lines, "weight",
                               "the agent found no construction that runs today")
        self.assertIn("SOURCE", self.card(lines, "weight"))

    def test_a_construction_over_a_raw_column_still_gets_the_failure_card(self):
        # The other direction: only an unresolved proposal keeps its Stata
        # block as a comment. A model copy that replaces the raw age with no
        # retention and no preserved name still stops at the template.
        def overwrite(_opening):
            proposal = rf.age_retained()
            proposal["construction"] = {
                "strategy": "direct_copy", "source_id": "age",
                "conversion": "identity", "evidence_refs": ["e1"],
                "explanation": "Copy the invented age."}
            return proposal

        script = rf.RunScript()
        script.proposals["age"] = overwrite
        # CHANGED (2026-10-04, build D2a): six answers, one for each DEM card
        # (hsize waits for hhid here and gets [k]). It had five. A fixture
        # change; no assertion changed. Owner, 2026-10-04: "1 2 6 7".
        code, lines = self.section("DEM", "k", "k", "k", "k", "k", "k",
                                   runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn("local failure", self.card(lines, "age"))
        self.assertEqual("execution", review.inspect_attempt(
            self.current("age")).failure_stage)


class SameNameLstatusTests(SameNameCase):
    """The lstatus card from code with a raw column lstatus.

    Added (2026-10-01, B1 run loop, verifier round 2). The lstatus card from
    code runs through lstatus_pilot._execute_and_persist and the lstatus
    executor. The invented raw column lstatus is the only change to the
    survey of the whole run."""

    def setUp(self):
        real = rf.payload_fixtures.PayloadBuilderTests.plant

        def plant(case, *, extra_columns=None, **options):
            return real(case, extra_columns={**(extra_columns or {}),
                                             "lstatus": [1, 3, 1, 3]}, **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests,
                               "plant", plant):
            super().setUp()

    def test_the_waits_for_card_of_lstatus_is_the_short_card(self):
        # D3: [k] on age, so lstatus waits for age, and no lstatus session
        # runs.
        script = rf.RunScript()
        ask, lines, held = self.answers(*rf.card_answers(skip_age=True))
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        attempt = self.assert_short_card(lines, "lstatus", "waits for age")
        self.assertEqual(attempt, self.current("lstatus"))
        task = json.loads((attempt / "task.json").read_text())
        self.assertEqual(("waits_for", "age"), (task["origin"], task["waits_for"]))
        self.assertNotIn("harmonization_specialist_task", script.kinds())


def marital(source="Marital", code_map=True):
    """An invented marital recode with a question and a code map."""
    proposal = geo.base("marital")
    proposal["sources"] = [geo.source(source)]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": source,
                             "page": None, "quote": None}]
    proposal["questions"] = [{
        "id": "D2", "document_id": "synthetic-form", "printed_id": "D2", "page": 1,
        "text_en": "What is your marital status?", "wording": "original_english",
        "response_type": "single_choice",
        "options": [{"code": 1, "text_en": "widowed"}, {"code": 2, "text_en": "married"}],
        "universe": "All members", "routing": None, "applies_if": {"always": True},
        "reference_period": None, "evidence_refs": ["e1"]}]
    links = [{"question_code": code, "source_id": source, "stored_codes": [code]}
             for code in (1, 2)] if code_map else []
    proposal["bindings"] = [{"question_id": "D2", "status": "matched",
                             "source_ids": [source], "code_map": links,
                             "explanation": "Invented."}]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": source,
        "mapping": [{"source_codes": [stored], "target": target,
                     "evidence_refs": ["e1"]}
                    for stored, target in ((1, 5), (2, 1), (3, 2))],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "Invented."}
    return proposal


class CodeMapLabelTests(unittest.TestCase):
    """Spec R7: "When a source column has no value labels, the recode table
    on the card shows the label from the proposal's code map, with its
    question, for example `1 "widowed" (D2) -> 5 (Widowed)`."
    """

    def setUp(self):
        self.case = card_tests.VariableCardTests(
            methodName="test_a_copy_shows_one_line")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def logic_rows(self, proposal, name):
        before = {**columns(), "Marital": [1.0, 2.0, 3.0, 1.0, float("nan")]}
        with mock.patch.dict(card_tests.TYPES, {"Marital": "numeric"}):
            root = self.case.attempt(proposal, name=name, before=before)
        lines = self.case.card(root)
        start = next(index for index, line in enumerate(lines)
                     if line.startswith("LOGIC"))
        end = next(index for index in range(start + 1, len(lines))
                   if not lines[index].startswith(" ") or not lines[index].strip())
        return [line[11:] for line in lines[start:end]]

    def test_a_code_without_a_dataset_label_takes_the_code_map_label(self):
        rows = self.logic_rows(marital(), "m-1")
        self.assertEqual("recode Marital to marital", rows[0])
        self.assertEqual('  1 "widowed" (D2)  -> 5 (widowed)', rows[1])
        self.assertEqual('  2 "married" (D2)  -> 1 (married)', rows[2])
        # A code with no code map entry stays "(no label)".
        self.assertEqual("  3 (no label)      -> 2 (never married)", rows[3])

    def test_with_no_code_map_every_code_stays_without_a_label(self):
        rows = self.logic_rows(marital(code_map=False), "m-2")
        self.assertEqual(["  1 (no label)  -> 5 (widowed)",
                          "  2 (no label)  -> 1 (married)",
                          "  3 (no label)  -> 2 (never married)"], rows[1:4])

    def test_a_dataset_label_is_kept(self):
        # Region has dataset labels in the invented profile, so the code map
        # label does not replace them. The GEO cards do not change.
        # CHANGED (2026-10-02, every category in LOGIC): the table lists the
        # observed code 99 "Other" of the profile too, with its target
        # missing, so the stored column is one character wider. Owner,
        # 2026-10-02: "all the source variable categories should be shown
        # and mapped to missing rather than hiding them in 'otherwise'". The
        # labels of the rows do not change.
        rows = self.logic_rows(marital("Region"), "m-3")
        self.assertEqual('  1 "Alpha"   -> 5 (widowed)', rows[1])
        self.assertEqual('  3 "Gamma"   -> 2 (never married)', rows[3])
        self.assertEqual('  99 "Other"  -> missing', rows[4])

    def test_an_unmatched_binding_gives_no_label(self):
        proposal = marital()
        proposal["bindings"][0]["status"] = "uncertain"
        rows = self.logic_rows(proposal, "m-4")
        self.assertEqual("  1 (no label)  -> 5 (widowed)", rows[1])

    def test_the_fill_prompt_holds_the_two_rules(self):
        prompt = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        self.assertIn('"' + review.CODES_UNREADABLE + '"', prompt)
        self.assertIn("A stored code that no document explains stays missing.", prompt)
        self.assertIn("List that column in `sources`", prompt)


if __name__ == "__main__":
    unittest.main()
