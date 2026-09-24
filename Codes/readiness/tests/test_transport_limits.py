"""Exercise real transport loops with fake HTTP clients; no model calls."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import readiness_chat as rc
from transport_control import BudgetExceeded, RequestControl, ToolResult


class FakeClient:
    def __init__(self, transport, *, answer_after=None, usage=None):
        self.transport = transport
        self.answer_after = answer_after
        self.calls = []
        self.options = []
        self.usage = usage
        self.responses = SimpleNamespace(create=self.create)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def with_options(self, **options):
        self.options.append(options)
        return self

    def create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        final = self.answer_after is not None and len(self.calls) >= self.answer_after
        if self.transport == "responses":
            call = SimpleNamespace(type="function_call", call_id=f"c{len(self.calls)}",
                                   name="read_page", arguments='{"page": 1}')
            return SimpleNamespace(id=f"r{len(self.calls)}", status="completed",
                                   output=[] if final else [call],
                                   output_text="done" if final else None, usage=self.usage)
        call = SimpleNamespace(id=f"c{len(self.calls)}", type="function",
                               function=SimpleNamespace(name="read_page", arguments='{"page": 1}'))
        call.model_dump = lambda: {"id": call.id, "type": "function", "function": {
            "name": call.function.name, "arguments": call.function.arguments}}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content="done" if final else "", tool_calls=[] if final else [call]))],
            usage=self.usage)


class TransportLimits(unittest.TestCase):
    def setUp(self):
        tally = mock.patch.object(rc, "_tally")
        tally.start()
        self.addCleanup(tally.stop)

    def run_transport(self, client, control, dispatch):
        if client.transport == "responses":
            state = {"input": [{"role": "user", "content": "begin"}],
                     "instructions": "rules", "mode": "server"}
            return rc.turn_responses(client, "fake", state, [], dispatch, control=control)
        return rc.turn_openai(client, "fake", [{"role": "user", "content": "begin"}],
                              [], dispatch, control=control)

    def test_cap_applies_inside_one_turn_and_counts_missing_usage(self):
        for transport in ("chat", "responses"):
            with self.subTest(transport=transport):
                client, control = FakeClient(transport), RequestControl()
                control.configure(max_requests=12)
                with self.assertRaisesRegex(BudgetExceeded, "model request budget"):
                    self.run_transport(client, control, lambda *args: "answer")
                self.assertEqual(12, len(client.calls))
                self.assertEqual(12, control.usage["requests"])
                self.assertTrue(all(o["max_retries"] == 0 for o in client.options))

    def test_deadline_is_checked_after_tools_before_next_request(self):
        for transport in ("chat", "responses"):
            with self.subTest(transport=transport):
                now = [10.0]
                client, control = FakeClient(transport), RequestControl()
                control.configure(max_requests=12, deadline=15, clock=lambda: now[0])
                def dispatch(*args):
                    now[0] = 16
                    return "answer"
                with self.assertRaisesRegex(BudgetExceeded, "time budget"):
                    self.run_transport(client, control, dispatch)
                self.assertEqual(1, len(client.calls))
                self.assertEqual({"max_retries": 0, "timeout": 5}, client.options[0])

    def test_finishing_in_tool_stops_transport_without_an_extra_request(self):
        for transport in ("chat", "responses"):
            with self.subTest(transport=transport):
                finished = [False]
                client, control = FakeClient(transport), RequestControl()
                control.configure(max_requests=12, should_stop=lambda: finished[0])
                def dispatch(*args):
                    finished[0] = True
                    return "accepted"
                self.assertIn("finished", self.run_transport(client, control, dispatch))
                self.assertEqual(1, len(client.calls))

    def test_sdk_retries_stay_disabled_without_a_session_budget(self):
        # A session without budgets (the owner removed them,
        # 2026-09-23) still never spends hidden SDK retries.
        for transport in ("chat", "responses"):
            with self.subTest(transport=transport):
                finished = [False]
                client, control = FakeClient(transport), RequestControl()
                control.configure(should_stop=lambda: finished[0])
                def dispatch(*args):
                    finished[0] = True
                    return "accepted"
                self.assertIn("finished",
                              self.run_transport(client, control, dispatch))
                self.assertEqual(1, len(client.calls))
                self.assertTrue(client.options)
                self.assertTrue(all(o["max_retries"] == 0
                                    for o in client.options))
                self.assertIsNone(control.limit)

    def test_pdf_bytes_survive_tool_result_and_reach_both_protocols(self):
        for transport in ("chat", "responses"):
            with self.subTest(transport=transport):
                doc = {"type": "input_file", "filename": "page-001.pdf",
                       "file_data": "data:application/pdf;base64,JVBERg=="}
                client = FakeClient(transport, answer_after=2)
                result = ToolResult("page 1 is attached", [doc])
                self.assertEqual("done", self.run_transport(client, RequestControl(),
                                                            lambda *args: result))
                messages = client.calls[1]["input" if transport == "responses" else "messages"]
                attachment = messages[-1]["content"][0]
                self.assertEqual("user", messages[-1]["role"])
                if transport == "chat":
                    self.assertEqual("file", attachment["type"])
                    attachment = attachment["file"]
                self.assertEqual(doc["file_data"], attachment["file_data"])
                self.assertEqual(doc["filename"], attachment["filename"])

    def test_two_built_runners_do_not_consume_one_anothers_allowance(self):
        clients = [FakeClient("responses", answer_after=1, usage=SimpleNamespace(
            input_tokens=17, output_tokens=5)) for _ in range(2)]
        with mock.patch.object(rc.wb_auth, "company_client", side_effect=clients), \
                mock.patch.object(rc.wb_auth, "company_model", return_value="fake"), \
                mock.patch.object(rc.gld_settings, "get", side_effect=lambda key, default=None: default):
            runners = [rc.build_runner("company", "rules", [], lambda *a: "ok") for _ in clients]
        for runner in runners:
            runner.configure_limits(max_requests=1)
        self.assertEqual("done", runners[0].run_turn("one"))
        self.assertEqual(0, runners[1].request_count())
        self.assertEqual("done", runners[1].run_turn("two"))
        for runner in runners:
            self.assertEqual({"requests": 1, "input_tokens": 17, "output_tokens": 5}, runner.usage())
            with self.assertRaises(BudgetExceeded):
                runner.run_turn("over budget")

    def test_document_from_earlier_tool_survives_interruption_and_resume(self):
        for transport in ("chat", "responses"):
            with self.subTest(transport=transport):
                client = FakeClient(transport, answer_after=2)
                create = client.create
                def reply(**kwargs):
                    response = create(**kwargs)
                    if len(client.calls) == 1:
                        if transport == "responses":
                            response.output.append(SimpleNamespace(type="function_call", call_id="interrupted",
                                name="interrupt", arguments="{}"))
                        else:
                            call = SimpleNamespace(id="interrupted", type="function",
                                function=SimpleNamespace(name="interrupt", arguments="{}"))
                            call.model_dump = lambda: {"id": "interrupted", "type": "function",
                                "function": {"name": "interrupt", "arguments": "{}"}}
                            response.choices[0].message.tool_calls.append(call)
                    return response
                if transport == "responses":
                    client.responses.create = reply
                else:
                    client.chat.completions.create = reply
                doc = {"type": "input_file", "filename": "page.pdf",
                       "file_data": "data:application/pdf;base64,JVBERg=="}
                def dispatch(name, args):
                    if name == "interrupt":
                        raise KeyboardInterrupt("interrupted after the PDF tool completed")
                    return ToolResult("the PDF is attached", [doc])
                with mock.patch.object(rc.wb_auth, "company_client", return_value=client), \
                        mock.patch.object(rc.wb_auth, "company_model", return_value="fake"), \
                        mock.patch.object(rc.gld_settings, "get", side_effect=lambda key, default=None:
                                          transport if key == "MAIFACTORY_API" else default):
                    runner = rc.build_runner("company", "rules", [], dispatch)
                runner.configure_limits(max_requests=2)
                with self.assertRaises(KeyboardInterrupt):
                    runner.run_turn("inspect the page")
                self.assertEqual(1, len(runner._control.pending_documents))
                self.assertEqual("done", runner.run_turn("continue"))
                self.assertEqual([], runner._control.pending_documents)
                self.assertEqual(2, runner.request_count())
                messages = client.calls[1]["input" if transport == "responses" else "messages"]
                part = messages[-1]["content"][0]
                if transport == "chat":
                    part = part["file"]
                self.assertEqual(doc["file_data"], part["file_data"])

    def test_failed_http_attempt_consumes_one_request_and_cannot_retry_past_limit(self):
        control = RequestControl()
        control.configure(max_requests=1)
        client = FakeClient("responses")
        client.responses.create = mock.Mock(side_effect=RuntimeError("HTTP failure"))
        with self.assertRaisesRegex(RuntimeError, "HTTP failure"):
            self.run_transport(client, control, lambda *args: "answer")
        with self.assertRaises(BudgetExceeded):
            self.run_transport(client, control, lambda *args: "answer")
        self.assertEqual(1, client.responses.create.call_count)


if __name__ == "__main__":
    unittest.main()
