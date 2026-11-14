"""The last-request notice (build B4b, item 28).

Added (2026-10-01, B4b item 28). Owner, 2026-10-01: "yes, i agree. i also
want a note in the card saying submitted on the last allowe request of the
fill". The spec: "On the last request that a session is allowed, when some
variables still have no proposal, the runtime adds one line to that request
for the model ... The person does not see this line. The request log line of
that request records "last_request_notice": true. Each card whose proposal
came from that request shows in NOTES: "submitted on the last allowed request
of the fill"."

Every limit comes from the constants of section_session, so the limit of
item 26 changes no test here. The runners are scripted: a local runner adds
queue_note and records the notes of each request. Every value is invented.
No model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402
import test_variable_card as variable_cards  # noqa: E402

FILL_LIMIT = section_session.MAX_FILL_REQUESTS
LSTATUS_LIMIT = section_session.MAX_MODEL_REQUESTS_PER_ATTEMPT
NOTICE = section_session.LAST_REQUEST_NOTICE
NOTE_LINE = "submitted on the last allowed request of the fill"
# A request that failed with a server error (the runner keeps each step as a
# list).
ERROR = ["error"]


def reads(count):
    """``count`` requests that each read a new set of columns (progress)."""
    names = [column["variable"] for column in geo.geo_columns()]
    sets = itertools.chain.from_iterable(
        itertools.combinations(names, size) for size in range(1, len(names) + 1))
    return [[("read_column_profiles", {"columns": list(chosen)})]
            for chosen in itertools.islice(sets, count)]


def searches(count):
    """``count`` requests that each search the questionnaire for a new text."""
    return [[("search_questionnaire", {"query": f"invented query {number}"})]
            for number in range(1, count + 1)]


class NoteRunner(geo.BatchRunner):
    """The scripted batch runner with the hook of the last-request notice.

    ``queue_note`` records the note and returns True. The notes go into the
    record of the next request (``carried``). A step ERROR is a request that
    failed with a server error and sends no call."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.queued: list[tuple[int, str]] = []
        self.pending: list[str] = []
        self.carried: dict[int, list[str]] = {}

    def queue_note(self, text):
        self.queued.append((self.requests, text))
        self.pending.append(text)
        return True

    def run_turn(self, text, *, retry_text=None):
        self.texts.append(text)
        for calls in self.script:
            if self.should_stop() or self.requests >= self.max_requests:
                break
            self.requests += 1
            self.carried[self.requests] = list(self.pending)
            self.pending.clear()
            if calls == ERROR:
                self.replies.append([])
                self.observer({"request_no": self.requests, "status": "error",
                               "tool_calls": [], "outcomes": [],
                               "error_type": "InternalServerError",
                               "elapsed_seconds": 0.1})
                continue
            outcomes, replies = [], []
            for name, arguments in calls:
                if self.should_stop():
                    replies.append({"status": "skipped"})
                    outcomes.append("skipped")
                    continue
                try:
                    reply = self.dispatch(name, arguments)
                except Exception as error:  # noqa: BLE001 - as the transport
                    replies.append({"status": "failed",
                                    "error": type(error).__name__})
                    outcomes.append("failed")
                    continue
                replies.append(json.loads(str(reply)))
                outcomes.append("dispatched")
            self.replies.append(replies)
            self.observer({
                "request_no": self.requests, "status": "completed",
                "input_tokens": self.tokens[0], "output_tokens": self.tokens[1],
                "tool_calls": [name for name, _ in calls], "outcomes": outcomes,
                "empty_reply": False, "elapsed_seconds": 0.1})
        return "done"


def note_factory(holder, requests, runner=NoteRunner):
    def build(_provider, system, tools, dispatch, *, observer=None):
        built = runner(system, tools, dispatch, observer, requests)
        holder.append(built)
        return built
    return build


def receipt(attempt: Path) -> dict:
    return json.loads((attempt / "acceptance.json").read_text())


class TheFillNoticeTests(fill_tests.SectionFillCase):
    """Tests 1 to 5 and 7 on a scripted GEO fill."""

    def run_fill(self, requests, *, runner=NoteRunner, variables=geo.GEO):
        runners: list = []
        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=list(variables),
            find=geo.good_find(), batch_id="b1",
            runner_factory=note_factory(runners, requests, runner))
        return result, runners[0]

    def lines(self):
        lines: list[dict] = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            lines += [json.loads(line) for line in path.read_text().splitlines()]
        return lines

    def test_the_last_request_carries_the_notice_and_the_receipt_says_so(self):
        # Test 1.
        result, runner = self.run_fill(
            reads(FILL_LIMIT - 1) + [[geo.call("urban", geo.urban_recode())]],
            variables=["urban"])
        self.assertEqual(["urban"], list(result.accepted))
        self.assertEqual([(FILL_LIMIT - 1, NOTICE)], runner.queued)
        self.assertEqual([NOTICE], runner.carried[FILL_LIMIT])
        self.assertFalse(any(runner.carried[number]
                             for number in range(1, FILL_LIMIT)))
        lines = self.lines()
        self.assertEqual(FILL_LIMIT, len(lines))
        self.assertEqual([number == FILL_LIMIT for number in range(1, FILL_LIMIT + 1)],
                         [line.get("last_request_notice") is True for line in lines])
        self.assertEqual([False] * (FILL_LIMIT - 1),
                         ["last_request_notice" in line for line in lines[:-1]])
        self.assertIs(True, receipt(self.attempt("urban"))["last_request_notice"])

    def test_a_variable_of_the_request_before_has_no_key(self):
        # Test 2: subnatid1 is accepted on request L - 1 and urban on L.
        _result, runner = self.run_fill(
            reads(FILL_LIMIT - 2)
            + [[geo.call("subnatid1", geo.subnatid1_recode())],
               [geo.call("urban", geo.urban_recode())]])
        self.assertEqual([(FILL_LIMIT - 1, NOTICE)], runner.queued)
        self.assertNotIn("last_request_notice", receipt(self.attempt("subnatid1")))
        self.assertIs(True, receipt(self.attempt("urban"))["last_request_notice"])

    def test_a_fill_that_submits_everything_at_once_gets_no_notice(self):
        # Test 3.
        _result, runner = self.run_fill(
            [[geo.call("urban", geo.urban_recode()),
              geo.call("subnatid1", geo.subnatid1_recode())]])
        self.assertEqual([], runner.queued)
        self.assertFalse(any("last_request_notice" in line for line in self.lines()))
        for name in geo.GEO:
            self.assertNotIn("last_request_notice", receipt(self.attempt(name)))

    def test_no_notice_when_the_request_before_closes_the_last_variable(self):
        # Test 4: request L - 1 accepts the last open variable.
        _result, runner = self.run_fill(
            reads(FILL_LIMIT - 2)
            + [[geo.call("urban", geo.urban_recode()),
                geo.call("subnatid1", geo.subnatid1_recode())]])
        self.assertEqual([], runner.queued)
        self.assertEqual(FILL_LIMIT - 1, runner.requests)

    def test_a_failed_request_before_the_last_gets_no_notice(self):
        # Test 4: request L - 1 fails with a server error and the retry is
        # request L. No line and no receipt claims a notice (risk 17).
        result, runner = self.run_fill(
            reads(FILL_LIMIT - 2) + [ERROR, [geo.call("urban", geo.urban_recode())]],
            variables=["urban"])
        self.assertEqual(["urban"], list(result.accepted))
        self.assertEqual([], runner.queued)
        self.assertFalse(any("last_request_notice" in line for line in self.lines()))
        self.assertNotIn("last_request_notice", receipt(self.attempt("urban")))

    def test_an_unresolved_proposal_of_the_last_request_shows_the_line(self):
        # Test 5.
        self.run_fill(reads(FILL_LIMIT - 1)
                      + [[geo.call("urban", geo.urban_unresolved())]],
                      variables=["urban"])
        lines: list[str] = []
        review.render_review(plan_page.Screen(say=lines.append),
                             self.attempt("urban"))
        notes = next(line for line in lines if line.startswith("NOTES"))
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertEqual("NOTES      * " + NOTE_LINE, notes)

    def test_a_runner_with_no_hook_gets_no_notice(self):
        # Test 7: the other direction.
        result, _runner = self.run_fill(
            reads(FILL_LIMIT - 1) + [[geo.call("urban", geo.urban_recode())]],
            runner=geo.BatchRunner, variables=["urban"])
        self.assertEqual(["urban"], list(result.accepted))
        self.assertFalse(any("last_request_notice" in line for line in self.lines()))
        self.assertNotIn("last_request_notice", receipt(self.attempt("urban")))


class TheCardNoteTests(unittest.TestCase):
    """Tests 1 and 2: the NOTES line of the variable card."""

    def setUp(self):
        self.case = variable_cards.VariableCardTests(
            methodName="test_a_copy_shows_one_line")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def card(self, notice):
        root = self.case.attempt(geo.urban_recode(), name=f"n-{notice}")
        if notice:
            path = root / "acceptance.json"
            record = json.loads(path.read_text())
            record["last_request_notice"] = True
            path.write_text(json.dumps(record))
        lines: list[str] = []
        review.render_review(plan_page.Screen(say=lines.append), root)
        return lines

    def test_the_note_is_the_first_notes_line(self):
        lines = self.card(True)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("NOTES      * " + NOTE_LINE, lines)

    def test_no_key_gives_no_line(self):
        lines = self.card(False)
        self.assertFalse(any(NOTE_LINE in line for line in lines))


class TheLstatusNoticeTests(unittest.TestCase):
    """Test 6: the lstatus session at its limit."""

    def setUp(self):
        self.case = session_tests.SectionSessionCase(
            methodName="test_questionnaire_search_and_exact_page_attachment")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.root / "Work" / "harmonization"

    def test_the_lstatus_session_gets_the_notice(self):
        runners: list = []
        requests = searches(LSTATUS_LIMIT - 1) + [[(
            "submit_variable_proposal",
            {"variable": "lstatus", "proposal": {"status": "partial"}})]]
        built = section_session.VariableAgentSession(allowed_row_units=section_session.LSTATUS_ROW_UNITS,
            shared_payload=self.case.shared, task_payload=self.case.task,
            questionnaire_paths={"labor-form": self.case.pdf},
            categorical_profiles=self.case.categories,
            proposal_path=self.work / "proposal.json",
            request_log_path=self.work / "requests.jsonl",
            attempt_id="attempt-1", runner_factory=note_factory(runners, requests),
            proposal_session_factory=lambda **_kwargs: session_tests.FakeDraft(),
            output_root=self.work)
        built.run()
        runner = runners[0]
        self.assertEqual([(LSTATUS_LIMIT - 1, NOTICE)], runner.queued)
        lines = [json.loads(line) for line in
                 (self.work / "requests.jsonl").read_text().splitlines()]
        self.assertEqual([number == LSTATUS_LIMIT
                          for number in range(1, LSTATUS_LIMIT + 1)],
                         ["last_request_notice" in line for line in lines])
        self.assertIs(True, json.loads((self.work / "acceptance.json").read_text())
                      ["last_request_notice"])


class TheScreenTests(rf.RunCase):
    """Test 8: the person never sees the notice."""

    def test_a_section_run_that_reaches_the_notice_shows_no_notice(self):
        script = rf.RunScript()
        runners: list = []

        class FillRunner(NoteRunner):
            def run_turn(self, text, *, retry_text=None):
                opening = json.loads(text)
                self.script = searches(FILL_LIMIT - 1) + [script.fill(opening)]
                return super().run_turn(text, retry_text=retry_text)

        def build(provider, system, tools, dispatch, *, observer=None):
            # CHANGED (2026-10-05, option B): the GEO fill prompt leaves out
            # the LS section passages (prompt_for_section), so the fixture
            # finds the fill runner by that text. This is a fixture change;
            # no assertion changed.
            # CHANGED (2026-11-14, Fill procedure): the Fill prompt gets the
            # ordered steps of a batch after its first paragraph
            # (prompt_with_procedure). The fixture finds the
            # fill runner by that text. No assertion changed.
            if system == section_session.prompt_for_tools(
                    section_session.prompt_for_section(
                        section_session.prompt_with_procedure(
                            section_session.FILL_PROMPT.read_text(
                                encoding="utf-8")),
                        "GEO"), tools):
                runner = FillRunner(system, tools, dispatch, observer, [])
                runners.append(runner)
                return runner
            return rf.ScriptedRunner(script, dispatch, observer)

        ask, lines, _held = self.answers("k", "k")
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=ask, runner_factory=build)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, len(runners))
        self.assertEqual([(FILL_LIMIT - 1, NOTICE)], runners[0].queued)
        self.assertNotIn(NOTICE, text)
        self.assertNotIn("This is the last request of this fill", text)
        # The cards of the two variables say where their proposals came from.
        self.assertEqual(2, text.count(NOTE_LINE))


if __name__ == "__main__":
    unittest.main()
