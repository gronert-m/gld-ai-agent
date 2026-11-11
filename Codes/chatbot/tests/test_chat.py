from pathlib import Path
from types import SimpleNamespace as NS
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "Codes/readiness"), str(ROOT / "Codes/install"), str(ROOT / "Codes/readiness/tests")]
from check import BrowserChecks
from chat_protocol import chat_response, messages
from launch import parser, reserve_port
from wba_session import Session
import gld_settings
import wb_auth
import protocol_fakes
import release


class ProtocolChecks(unittest.TestCase):
    def test_parallel_call_output_mapping(self):
        result = messages([{"role": "user", "content": [{"type": "input_text", "text": "question"}]},
                           {"type": "function_call", "name": "read", "arguments": "{}", "call_id": "a"},
                           {"type": "function_call", "name": "search", "arguments": "{}", "call_id": "b"},
                           {"type": "function_call_output", "call_id": "a", "output": "one"},
                           {"type": "function_call_output", "call_id": "b", "output": "two"}])
        self.assertEqual(["user", "assistant", "tool", "tool"], [i["role"] for i in result])
        self.assertEqual(2, len(result[1]["tool_calls"]))

    def test_chat_adapter_preserves_calls_and_usage(self):
        completion = NS(id="reply", choices=[NS(finish_reason="tool_calls", message=NS(content="Checking",
            tool_calls=[NS(id="a", function=NS(name="read", arguments="{}"))]))],
            usage=NS(prompt_tokens=100, completion_tokens=20, total_tokens=120, prompt_tokens_details=NS(cached_tokens=10)))
        create = Mock(return_value=completion)
        result = chat_response(NS(chat=NS(completions=NS(create=create))), model="configured", input="hello", max_output_tokens=700,
            tools=[{"type": "function", "name": "read", "parameters": {"type": "object"}}])
        sent = create.call_args.kwargs
        self.assertEqual("configured", sent["model"])
        self.assertEqual(700, sent["max_completion_tokens"])
        self.assertEqual("read", sent["tools"][0]["function"]["name"])
        self.assertEqual("a", result.output[-1].model_dump()["call_id"])
        self.assertEqual(100, result.usage.input_tokens)
        self.assertEqual(10, result.usage.input_tokens_details.cached_tokens)
        self.assertEqual("completed", result.status)

    def test_unknown_multimedia_is_not_silently_discarded(self):
        with self.assertRaises(ValueError):
            messages([{"role": "user", "content": [{"type": "unknown"}]}])

    def test_wba_engine_uses_both_transports_and_real_file_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sample.txt").write_text("known content")
            for transport in ("chat", "responses"):
                with self.subTest(transport=transport):
                    factory = protocol_fakes.FakeChatCompletions if transport == "chat" else protocol_fakes.FakeResponses
                    client = factory([[('read_file', {'path': 'sample.txt'})], 'file found'])
                    events = []
                    with patch.object(wb_auth, "shared_client", return_value=client), \
                         patch.object(wb_auth, "company_model", return_value="configured-model"), \
                         patch.dict(os.environ, {"MAIFACTORY_API": transport, "MAIFACTORY_STATE": "client", "GLD_USAGE_LEDGER": str(root / "usage.jsonl")}):
                        session = Session(root, [], lambda kind, data: events.append((kind, data)),
                                          lambda _: "no", lambda *_: None, lambda: False)
                        self.assertEqual("file found", session.run("Read sample.txt"))
                        self.assertEqual(2, session.usage()["requests"])
                        self.assertTrue(any(e[0] == "tool" and e[1]["name"] == "read_file" for e in events))
                        self.assertIn("known content", json.dumps(client.requests))
                        self.assertIsNotNone(session.snapshot())

    def test_web_cli_is_available_without_authentication(self):
        import wba
        self.assertTrue(wba.build_parser().parse_args([".", "--web"]).web)
        self.assertEqual("desktop", parser().parse_args([".", "--sign-in", "desktop"]).sign_in)
        with self.assertRaises(ValueError):
            reserve_port(-1)

    def test_portable_journal_and_host_tools_in_both_protocols(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for protocol in ("chat", "responses"):
                source, target = root / (protocol + "-source"), root / (protocol + "-target")
                source.mkdir()
                (source / "file.txt").write_text("keep")
                factory = protocol_fakes.FakeChatCompletions if protocol == "chat" else protocol_fakes.FakeResponses
                client = factory([[('move_path', {'path': source.name, 'destination': target.name})],
                                  [('run_shell', {'command': 'echo host-ok'})], 'done'])
                with patch.object(wb_auth, "shared_client", return_value=client), \
                     patch.dict(os.environ, {"MAIFACTORY_API": protocol, "MAIFACTORY_STATE": "client",
                                             "GLD_USAGE_LEDGER": str(root / "usage.jsonl")}):
                    session = Session(root, [], lambda *_: None, lambda _: "yes", lambda *_: None,
                                      lambda: False, runtime_state=root.parent / (root.name + "-runtime"), host_enabled=True)
                    try:
                        self.assertEqual("done", session.run("Move the folder, then echo host-ok"))
                        self.assertTrue(target.is_dir())
                        self.assertFalse(source.exists())
                        self.assertIn("host-ok", json.dumps(client.requests))
                        self.assertIn('"operation_id"', json.dumps(session.files.events))
                    finally:
                        import shutil
                        shutil.rmtree(root.parent / (root.name + "-runtime"))

    def test_host_tools_not_available_without_user_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            client = protocol_fakes.FakeResponses([[('run_command', {'command': 'echo not-run'})], 'done'])
            with patch.object(wb_auth, "shared_client", return_value=client), \
                 patch.dict(os.environ, {"MAIFACTORY_API": "responses", "MAIFACTORY_STATE": "client",
                                         "GLD_USAGE_LEDGER": str(root / "usage.jsonl")}):
                session = Session(root, [], lambda *_: None, lambda _: "yes", lambda *_: None, lambda: False)
                session.run("hello")
                self.assertFalse(hasattr(session, "host"))
                self.assertIn("Legacy shell dispatch is disabled", json.dumps(client.requests))

    def test_portable_turn_does_not_follow_a_changed_gateway_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            client = protocol_fakes.FakeResponses(["should not be sent"])
            with patch.object(wb_auth, "shared_client", return_value=client), patch.dict(os.environ, {"MAIFACTORY_API": "responses"}):
                session = Session(Path(folder), [], lambda *_: None, lambda _: "no", lambda *_: None, lambda: False)
                with patch.dict(os.environ, {"MAIFACTORY_API": "chat"}):
                    with self.assertRaisesRegex(RuntimeError, "settings changed"):
                        session.run("private text")
                self.assertEqual([], client.requests)

    def test_release_includes_assets_and_excludes_local_state(self):
        for name in ("Codes/chatbot/web/index.html", "Codes/chatbot/mac/static/app.js", "Codes/chatbot/mac/static/style.css",
                     "Codes/chatbot/mac/static/lucide-LICENSE", "Codes/chatbot/mac/static/vendor/purify.js.LICENSE",
                     "Codes/chatbot/mac/studio/schema-studio.html", "Codes/chatbot/mac/browser-runtime/guard.cjs", "docs/chatbot.md"):
            self.assertTrue(release.included(name), name)
        for name in ("Codes/chatbot/mac/.env", "Codes/chatbot/mac/.local/chat.json", "Codes/chatbot/tests/test_chat.py"):
            self.assertFalse(release.included(name), name)


if __name__ == '__main__':
    unittest.main()
