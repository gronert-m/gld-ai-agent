"""The retry question lists LS after an extract with no question (2026-10-07).

Added (2026-10-07, the later list, results group, item f). The later list:
"The retry question misses LS when the read gives an extract with no
question and the model find then fails." The run builds the LS find from
the extract only when the extract holds a question. Else the LS find is the
model find from the column index. resume_scan.failed_finds counted any
saved extract as a saved find, so a failed model find after an empty
extract left the LS cards with no retry. Now an extract counts only when it
holds a question, and the retry of LS is then the model find (``read``
False), not a questionnaire read.

Every question, column and value is invented. One scripted runner answers
every session, so no model call and no network call happen. Each rule is
tested in both directions.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import payload_builder  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
from test_retry_question import LS, RetryCase  # noqa: E402

# CHANGED (2026-10-20, find limit): the line names the find limit of 20
# (session_limits.find_requests). It named 10. Owner, 2026-10-20: "20* and
# tier 1 200".
ONE_FIND = "Billable: 1 find of at most 20 requests, then the fill of its cards."


def empty_read(script):
    """The read of the script gives a valid extract with no question."""
    def read(opening):
        document = opening["questionnaires"][0]["document_id"]
        held = rf.extract(document)
        held["questions"] = []
        return [("submit_questionnaire_extract", held)]
    script.read = read
    return script


class TheRecordTests(unittest.TestCase):
    """The saved record of an extract holds it under "extract"."""

    def test_a_question_with_an_id_counts(self):
        import json  # noqa: PLC0415
        import tempfile  # noqa: PLC0415

        import resume_scan  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "extract.json"
            cases = (
                ({"variable": "lstatus", "extract": rf.extract("q")}, True),
                ({"variable": "lstatus", "extract": {**rf.extract("q"),
                                                     "questions": []}}, False),
                ({"variable": "lstatus", "extract": {"questions": [{"id": ""}]}},
                 False),
                # A record that the run cannot read stops the run there, so
                # it counts as saved, as before.
                ({"variable": "lstatus"}, True),
                ([], True),
            )
            for record, expected in cases:
                with self.subTest(record=record):
                    path.write_text(json.dumps(record), encoding="utf-8")
                    self.assertIs(expected, resume_scan._extract_has_questions(path))
            path.write_text("{not json", encoding="utf-8")
            self.assertTrue(resume_scan._extract_has_questions(path))


class TheEmptyExtractTests(RetryCase):

    def first_empty_run(self):
        """LS: the read gives an extract with no question, then the model
        find fails, and the cards wait with no answer."""
        rf.approve_age(self)
        script = empty_read(rf.RunScript())
        script.find_fail = {"LS"}
        ask, lines, _held = self.answers()
        code = section_run.run(self.survey, section="LS", say=lines.append, ask=ask,
                               runner_factory=script.factory)
        self.assertIn(code, (0, section_run.REVIEW_PENDING), "\n".join(lines))
        self.assertEqual(["questionnaire_read_task", "section_find_task"],
                         script.kinds())
        return script

    def test_ls_is_listed_after_an_empty_extract(self):
        self.first_empty_run()
        payload = payload_builder.load_current_payload(self.survey, section="LS")
        self.assertIsNotNone(qx.saved_extract(self.survey, payload, *self.ls_inputs(
            payload)))
        found = self.failed("LS")
        self.assertEqual(1, len(found))
        self.assertEqual(("LS", LS, False),
                         (found[0].code, found[0].variables, found[0].read))

    def test_yes_runs_one_model_find_and_no_read(self):
        self.first_empty_run()
        script = rf.RunScript()
        # The model find of the retry names the invented column q_work for
        # the three LS variables, so the fill of the three cards runs.
        script.find_columns = {"age": ["age"], **{name: ["q_work"] for name in LS}}
        code, lines, _prompts, _held = self.rerun("LS", "yes", script=script)
        text = "\n".join(lines)
        self.assertIn(ONE_FIND, lines, text)
        self.assertNotIn("questionnaire read", text)
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        self.assertIn(code, (0, section_run.REVIEW_PENDING), text)
        fill = script.sessions[1]["opening"]
        self.assertEqual(sorted(LS), sorted(
            task["variable"] for task in fill["tasks"]["variables"]))
        self.assertEqual((), self.failed("LS"))

    def test_a_saved_find_or_an_extract_with_a_question_is_left_to_the_refill(self):
        # The other direction: an extract with a question, or a saved model
        # find, refills the cards with no question.
        self.first_empty_run()
        payload = payload_builder.load_current_payload(self.survey, section="LS")
        good = rf.RunScript()
        qx.find_or_load(self.survey, payload, section="LS",
                        runner_factory=good.factory, say=lambda text: None)
        self.assertEqual(["section_find_task"], good.kinds())
        self.assertEqual((), self.failed("LS"))

    def ls_inputs(self, payload):
        shared, tasks, _categorical, _assigned = section_run._verified_records(
            payload, "LS")
        return shared, tasks["lstatus"]


if __name__ == "__main__":
    unittest.main()
