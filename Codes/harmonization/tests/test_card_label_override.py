"""Offline card revisions retain a human-directed source-label override.

The survey, codes and messages are invented. The real card conversation,
transport, executor, checker and approval run with a scripted model runner.
"""
from __future__ import annotations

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
import payload_builder  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import section_run  # noqa: E402
import test_section_run as run_tests  # noqa: E402


MESSAGE = "Set urban from Urban_Rural: code 1 is urban and code 2 is rural."
WARNING = "Applied at your request. Source labels could not be verified"


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class CardLabelOverrideTests(unittest.TestCase):
    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        # Urban_Rural has observed codes but no dataset value labels.
        self.case.case.plant(
            extra_columns={"Region": [1, 2, 3, 2],
                           "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"}})

    def revise_and_pause(self):
        script = run_tests.Script()
        # The autonomous fill leaves the unknown interpretation unresolved.
        script.proposals["urban"] = geo.urban_unresolved
        # CHANGED (2026-10-27, the card agent): the unresolved urban card
        # starts the resolve turn at once. Its scripted agent sends nothing,
        # so the card stays, and MESSAGE then goes to the same session,
        # which submits the recode. The person directs the recode, so the
        # flag keeps "Applied at your request". The test read MESSAGE in the
        # opening and one request; the opening holds ``resolve`` now,
        # MESSAGE is the second message, and the talk makes two requests.
        # Owner, 2026-10-26: "Yes please" (on an unresolved card [s]
        # resolves it).
        script.talk_with = lambda opening, _first: (
            [] if "resolve" in opening
            else [geo.call("urban", geo.urban_recode())])
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. MESSAGE then
        # goes to the next box, and the checks are as before. Owner,
        # 2026-11-12: "it doesnt let me ask a question... it just
        # auto-prompts for me".
        code, lines = self.case.front_door(
            script, "yes", "a", "s", "", MESSAGE, None)
        self.assertEqual(2, code, "\n".join(lines))
        attempt = self.case.current("urban")
        self.assertIsNotNone(attempt)
        talks = run_tests.change_talks(script)
        self.assertEqual(1, len(talks))
        self.assertEqual("accepted", talks[0]["replies"][0]["status"])
        # CHANGED (2026-11-14, change result): the talk ends with an accepted
        # change. The agent then gets one more request that reads the new result.
        self.assertEqual(3, talks[0]["requests"])
        self.assertIn("resolve", talks[0]["opening"])
        self.assertEqual(MESSAGE, talks[0]["openings"][1]["text"])
        self.assertEqual("review", proposal_review.inspect_attempt(attempt).next_action)
        return attempt, lines

    def assert_warning_and_result(self, attempt: Path):
        proposal = read(attempt / "proposal.json")
        warnings = [item for item in proposal["limitations"]
                    if item["issue"].startswith(WARNING)]
        self.assertEqual(1, len(warnings))
        self.assertEqual(["Urban_Rural"], warnings[0]["affected_refs"])
        self.assertEqual([], proposal["questions"])
        self.assertEqual([], proposal["bindings"])
        self.assertEqual([[1], [2]], [row["source_codes"] for row in
                                    proposal["construction"]["mapping"]])
        checker = read(attempt / "checker.json")
        self.assertEqual("review", checker["status"])
        self.assertTrue(any(item["check"] == "limitations"
                            and item["status"] == "review"
                            for item in checker["report"]["findings"]))
        result = read(attempt / "result.json")
        distribution = result["summary"]["distribution"]
        counts = {row["code"]: row["rows"] for row in distribution}
        self.assertEqual(3, counts[1])
        self.assertEqual(1, counts[0])
        self.assertEqual(0, counts.get(None, 0))
        rendered = (attempt / "rendered-block.do").read_text(encoding="utf-8")
        self.assertIn("Urban_Rural", rendered)
        self.assertFalse((attempt / "approval.json").exists())

    def test_requested_recode_executes_warns_and_resumes_to_explicit_approval(self):
        attempt, lines = self.revise_and_pause()
        self.assert_warning_and_result(attempt)
        self.assertIn(WARNING, " ".join(" ".join(lines).split()))
        receipt = read(attempt / "acceptance.json")
        override = receipt["validation"]["source_label_override"]
        self.assertEqual("person_instruction", override["basis"])
        self.assertEqual(["no_label"], [item["kind"] for item in override["problems"]])
        self.assertEqual(["1", "2"], override["problems"][0]["codes"])
        proposal_before = (attempt / "proposal.json").read_bytes()
        receipt_before = (attempt / "acceptance.json").read_bytes()

        # No runner may be built on resume; [a] acknowledges the warning.
        code, resumed = self.case.run_section(None, "a")
        self.assertEqual(0, code, "\n".join(resumed))
        self.assertIn(WARNING, " ".join(" ".join(resumed).split()))
        approval = read(attempt / "approval.json")
        self.assertTrue(approval["review_acknowledged"])
        self.assertEqual("review", approval["checker_status"])
        self.assertEqual(proposal_before, (attempt / "proposal.json").read_bytes())
        self.assertEqual(receipt_before, (attempt / "acceptance.json").read_bytes())
        self.assertEqual("approve", proposal_review.inspect_attempt(attempt).decision)
        code, completed = self.case.run_section(None)
        self.assertEqual(0, code, "\n".join(completed))
        self.assertIn("0 requests, 0 tokens", "\n".join(completed))

    def test_recovered_receipt_and_carried_attempt_keep_the_warning(self):
        attempt, _lines = self.revise_and_pause()
        saved_proposal = read(attempt / "proposal.json")
        payload = self.case.payload()
        # Simulate interruption after proposal persistence but before receipt.
        for name in ("acceptance.json", "rendered-block.do", "result.json", "checker.json"):
            (attempt / name).unlink()
        state = section_run._execute_and_persist(
            self.case.survey, payload, attempt, section="GEO")
        self.assertEqual("review", state.next_action)
        self.assertEqual(saved_proposal, read(attempt / "proposal.json"))
        self.assert_warning_and_result(attempt)

        # A new document rebuilds the payload. Carry restamps the proposal
        # and re-creates acceptance, while preserving the evidence warning.
        run_tests.payload_fixtures._write_pdf(
            self.case.case.master / "Doc" / "Questionnaires" / "Extra form.pdf",
            title="Extra invented form")
        rebuilt = payload_builder.build_and_persist_payload(
            self.case.survey, section="GEO", assigned_variables=run_tests.GEO)
        self.assertNotEqual(payload.revision, rebuilt.revision)
        carried = section_run._carried_attempt(
            self.case.survey, rebuilt, attempt, section="GEO", variable="urban")
        self.assertIsNotNone(carried)
        self.assertNotEqual(attempt, carried)
        self.assertFalse((carried / "acceptance.json").exists())
        state = section_run._execute_and_persist(
            self.case.survey, rebuilt, carried, section="GEO")
        self.assertEqual("review", state.next_action)
        self.assert_warning_and_result(carried)
        lines = []
        proposal_review.render_review(plan_page.Screen(say=lines.append), carried)
        self.assertIn(WARNING, " ".join(" ".join(lines).split()))


if __name__ == "__main__":
    unittest.main()
