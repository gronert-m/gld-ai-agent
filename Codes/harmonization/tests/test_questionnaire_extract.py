"""Tests of the questionnaire read step, its quotes and the prompt cache.

Added (2026-09-29, questionnaire read). No network call and no model call
happen. Each check is tested in both directions: it accepts correct work
and it refuses a fault.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import questionnaire_extract as qx  # noqa: E402
import readiness_chat  # noqa: E402
import section_session  # noqa: E402
from test_checker_layer import proposal, result  # noqa: E402
import test_section_session as session_tests  # noqa: E402
from transport_control import RequestControl  # noqa: E402

MODEL_WORDS = "PRIVATE_EXTRACT_WORDS_5521"


def good_extract(document_id: str = "labor-form") -> dict:
    return {
        "questions": [{
            "id": "Q1", "document_id": document_id, "printed_id": "Q1",
            "page": 1, "text_en": "Did you work for pay last week?",
            "text_original": None, "wording": "original_english",
            "response_type": "single_choice",
            "options": [
                {"code": 1, "text_en": "Yes", "text_original": None},
                {"code": 2, "text_en": "No", "text_original": None},
            ],
            "universe": "Persons aged 15 and older", "routing": None,
            "reference_period": "last week",
        }],
        "labor_universe": {"document_id": document_id, "page": 1,
                           "text_original": None,
                           "text_en": "Persons aged 15 and older"},
    }


class ReadRunner:
    """A read-session model stand-in: one extract submission per request."""

    def __init__(self, dispatch, observer, submissions):
        self.dispatch = dispatch
        self.observer = observer
        self.submissions = list(submissions)
        self.documents = []
        self.replies = []
        self.requests = 0
        self.max_requests = None
        self.should_stop = None

    def configure_limits(self, *, max_requests, should_stop):
        self.max_requests = max_requests
        self.should_stop = should_stop

    def queue_documents(self, documents):
        self.documents.extend(dict(item) for item in documents)
        return len(documents)

    def run_turn(self, text, *, retry_text=None):
        for extract in self.submissions:
            if self.should_stop():
                break
            self.requests += 1
            self.replies.append(json.loads(self.dispatch(qx.TOOL_NAME, extract)))
            self.observer({"request_no": self.requests, "status": "completed",
                           "input_tokens": 10, "output_tokens": 5,
                           "cached_tokens": 4, "tool_calls": [qx.TOOL_NAME],
                           "outcomes": ["dispatched"], "empty_reply": False,
                           "elapsed_seconds": 0.1})
        return "done"

    def usage(self):
        return {"requests": self.requests}


class QuestionnaireExtractTests(unittest.TestCase):
    def setUp(self):
        # The fixture of the session tests: one two-page PDF and its payload.
        session_tests.SectionSessionCase.setUp(self)
        self.schema = qx.extract_schema(self.task["output"]["schema"])
        self.pages = section_session.questionnaire_page_counts(self.shared)

    def test_the_extract_check_accepts_a_good_extract_and_names_each_fault(self):
        self.assertEqual([], qx.validate_extract(
            good_extract(), self.schema, self.pages))
        unknown = good_extract("other-form")
        self.assertIn("/questions/0/document_id (unknown document id)",
                      qx.validate_extract(unknown, self.schema, self.pages))
        far = good_extract()
        far["questions"][0]["page"] = 3
        self.assertIn("/questions/0/page (page outside 1-2)",
                      qx.validate_extract(far, self.schema, self.pages))
        missing = good_extract()
        del missing["questions"][0]["text_en"]
        missing["questions"][0][MODEL_WORDS] = MODEL_WORDS
        found = qx.validate_extract(missing, self.schema, self.pages)
        self.assertIn("/questions/0 (required)", found)
        self.assertNotIn(MODEL_WORDS, json.dumps(found))

    def test_a_bad_extract_is_sent_again_whole_and_the_good_one_is_saved_once(self):
        bad = good_extract("other-form")
        runners = []
        told = []

        def factory(_provider, _system, tools, dispatch, *, observer=None):
            runners.append(ReadRunner(dispatch, observer, [bad, good_extract()]))
            runners[-1].tools = [tool["name"] for tool in tools]
            return runners[-1]

        work = self.root / "Work" / "harmonization"
        folder = self.root / "payload"
        folder.mkdir()
        (folder / "shared.json").write_text(json.dumps(self.shared))
        (folder / "task.json").write_text(json.dumps(self.task))
        payload = SimpleNamespace(revision="a" * 64,
                                  shared_path=folder / "shared.json",
                                  task_paths={"lstatus": folder / "task.json"})
        with mock.patch.object(qx, "_harmonization_root", return_value=work):
            extract = qx.read_or_load(
                self.root, payload, runner_factory=factory,
                status=lambda **fields: told.append(fields))
            self.assertEqual(good_extract(), extract)
            runner = runners[0]
            # CHANGED (reading by blocks): page tools stay available on attachments.
            self.assertEqual(["search_questionnaire", "read_questionnaire_pages",
                              qx.TOOL_NAME], runner.tools)
            self.assertEqual(qx.MAX_READ_REQUESTS, runner.max_requests)
            self.assertEqual(1, len(runner.documents))
            self.assertEqual(["repair_required", "accepted"],
                             [reply["status"] for reply in runner.replies])
            self.assertIn({"tokens": 15, "cached": 4}, told)
            saved = qx.extract_path(work, payload.revision)
            self.assertEqual(payload.revision, json.loads(
                saved.read_text())["payload_revision"])
            # A resumed run reuses the saved extract without a model request.
            again = qx.read_or_load(
                self.root, payload,
                runner_factory=mock.Mock(side_effect=AssertionError("paid")))
            self.assertEqual(extract, again)
            saved.write_text(json.dumps({"variable": "lstatus",
                                         "payload_revision": "b" * 64,
                                         "extract": extract}))
            with self.assertRaises(qx.SavedExtractError):
                qx.read_or_load(self.root, payload)

    def test_one_bad_question_leaves_the_read_and_the_rest_is_kept(self):
        # Added (2026-10-27, check audit): one bad item of the LS read no
        # longer refuses the whole read. The check drops it, the read is
        # accepted at the first request, and one dim line counts it. A read
        # whose only question is bad keeps the repair (the test above).
        # Owner, 2026-10-17: "checks flag, never block".
        mixed = good_extract()
        bad = dict(mixed["questions"][0], id="Q2", printed_id="Q2", page=3)
        mixed["questions"].append(bad)
        runners = []
        dims: list[str] = []

        def factory(_provider, _system, tools, dispatch, *, observer=None):
            runners.append(ReadRunner(dispatch, observer, [mixed]))
            return runners[-1]

        work = self.root / "Work" / "harmonization"
        folder = self.root / "payload"
        folder.mkdir()
        (folder / "shared.json").write_text(json.dumps(self.shared))
        (folder / "task.json").write_text(json.dumps(self.task))
        payload = SimpleNamespace(revision="a" * 64,
                                  shared_path=folder / "shared.json",
                                  task_paths={"lstatus": folder / "task.json"})
        with mock.patch.object(qx, "_harmonization_root", return_value=work):
            extract = qx.read_or_load(self.root, payload, runner_factory=factory,
                                      dim=dims.append)
        self.assertEqual(good_extract(), extract)
        self.assertEqual(["accepted"], [reply["status"] for reply in runners[0].replies])
        self.assertEqual(["The LS questionnaire read gave 1 item that the check "
                          "cannot use, so the check drops it: 1 question."], dims)

    def test_the_code_session_gets_the_extract_and_no_full_pdf(self):
        runners = []

        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            runners.append(session_tests.ScriptedRunner(
                dispatch, observer, lambda _d: None))
            return runners[-1]

        # CHANGED (2026-10-05, option B): the session is the generic
        # VariableAgentSession with the row-unit gate of lstatus. The class
        # LstatusSession is gone with the pilot loop; the extract in the
        # opening and the PDFs are the code of VariableAgentSession.
        def build(extract):
            return section_session.VariableAgentSession(
                allowed_row_units=section_session.LSTATUS_ROW_UNITS,
                shared_payload=self.shared, task_payload=self.task,
                questionnaire_paths={"labor-form": self.pdf},
                categorical_profiles=self.categories,
                proposal_path=self.root / "Work" / "harmonization" / "p.json",
                request_log_path=self.root / "Work" / "harmonization" / "r.jsonl",
                attempt_id="attempt-1", runner_factory=factory,
                output_root=self.root / "Work" / "harmonization",
                review_feedback="Check the search route.",
                prior_attempt={"proposal": {"status": "partial"}},
                questionnaire_extract=extract,
            )

        built = build(good_extract())
        self.assertEqual([], runners[0].documents)
        text = built._initial_text
        self.assertEqual(good_extract(),
                         json.loads(text)["questionnaire_extract"])
        order = [text.index(f'"{key}"') for key in (
            "shared_payload", "variable_task", "questionnaire_extract",
            "prior_attempt", "human_review_feedback")]
        self.assertEqual(sorted(order), order)
        build(None)
        self.assertEqual(1, len(runners[1].documents))

    def test_a_quote_that_matches_only_the_extract_is_counted(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 1, "i
        # think we need to fix them". F16: only questionnaire quotes are
        # counted. A column profile item is not a missing quote. The owner
        # ruled on group 2, "if little to no value, please just remove". R3:
        # the evidence_extract review line is gone. The count stays in the
        # metrics of the evidence check.
        texts = qx.page_texts(good_extract(), "labor-form", 1)
        self.assertIn("Persons aged 15 and older", texts)
        self.assertEqual([], qx.page_texts(good_extract(), "labor-form", 2))
        p = proposal()
        p["evidence"][0]["kind"] = "questionnaire"
        ref = p["evidence"][0]["reference"]
        # CHANGED (2026-10-27, check audit): the finding evidence of the
        # checker is gone, so its counts checked_quotes and
        # extract_matched_quotes are gone too. The page texts of the extract
        # above stay, and no quote gives a finding now. Owner, 2026-10-26:
        # "Stop being so anal."
        for quote in ("Page words here", "Did you work for pay", "Words found nowhere"):
            with self.subTest(quote=quote):
                p["evidence"][0]["quote"] = quote
                documents = {ref: ["Page words here.", *texts]}
                r = result("age", [20], p=p,
                           ctx={"evidence_documents": documents})
                checks = {item["check"] for item in r["findings"]}
                self.assertNotIn("evidence", checks)
                self.assertNotIn("evidence_extract", checks)

    # CHANGED (2026-10-05, option B): the test
    # test_a_failed_read_shows_one_flag_and_the_session_gets_the_full_pdfs is
    # gone. It checked the read inside lstatus_pilot.run: a failed read gave
    # one flag line, and the lstatus session got the full PDFs. The loop and
    # its session are gone; a failed read of LS now gives the find_failed
    # cards with the reason of the read (test_survey_run).


class PromptCacheTests(unittest.TestCase):
    def setUp(self):
        readiness_chat._PROMPT_CACHE_KEY["refused"] = False
        self.addCleanup(readiness_chat._PROMPT_CACHE_KEY.update,
                        {"refused": False})

    def test_a_refused_cache_key_is_dropped_once_and_the_request_counted(self):
        class Refused(Exception):
            status_code = 400

        sent = []

        def create(**kwargs):
            sent.append(dict(kwargs))
            if "extra_body" in kwargs and len(sent) == 1:
                raise Refused("Unrecognized request argument: prompt_cache_key")
            block = SimpleNamespace(type="output_text", text="ok")
            return SimpleNamespace(
                id=f"r{len(sent)}", status="completed", output_text="ok",
                output=[SimpleNamespace(type="message", content=[block])],
                usage=SimpleNamespace(
                    input_tokens=100, output_tokens=5,
                    input_tokens_details=SimpleNamespace(cached_tokens=64)))

        client = SimpleNamespace(responses=SimpleNamespace(create=create))
        control = RequestControl()
        records = []
        state = {"instructions": "x", "input": [{"role": "user", "content": "hi"}],
                 "previous_id": None, "pending_calls": []}
        self.assertEqual("ok", readiness_chat.turn_responses(
            client, "m", state, [], lambda *_: "", control=control,
            observer=records.append, prompt_cache_key="gld-GEO-lstatus"))
        self.assertEqual({"prompt_cache_key": "gld-GEO-lstatus"},
                         sent[0]["extra_body"])
        self.assertNotIn("extra_body", sent[1])
        self.assertEqual(2, control.usage["requests"])
        self.assertEqual(["error", "completed"],
                         [record["status"] for record in records])
        self.assertEqual(64, records[1]["cached_tokens"])
        # The refusal holds for the rest of the run.
        state["input"].append({"role": "user", "content": "again"})
        readiness_chat.turn_responses(
            client, "m", state, [], lambda *_: "", control=control,
            prompt_cache_key="gld-GEO-lstatus")
        self.assertNotIn("extra_body", sent[2])

    def test_a_kept_cache_key_is_sent_and_another_error_still_raises(self):
        class Broken(Exception):
            status_code = 500

        sent = []

        def create(**kwargs):
            sent.append(dict(kwargs))
            raise Broken("server error")

        client = SimpleNamespace(responses=SimpleNamespace(create=create))
        state = {"instructions": "x", "input": [], "previous_id": None,
                 "pending_calls": []}
        with self.assertRaises(Broken):
            readiness_chat.turn_responses(
                client, "m", state, [], lambda *_: "",
                control=RequestControl(), prompt_cache_key="k")
        self.assertEqual(1, len(sent))
        self.assertFalse(readiness_chat._PROMPT_CACHE_KEY["refused"])
        self.assertEqual("gld-GEO_2024_LFS-lstatus",
                         section_session.prompt_cache_key("GEO_2024_LFS",
                                                          "lstatus"))


if __name__ == "__main__":
    unittest.main()
