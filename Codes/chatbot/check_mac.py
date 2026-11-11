"""Offline Mac runtime and shared gateway tests; never authenticate."""
from pathlib import Path
from types import SimpleNamespace
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import json

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "mac"), str(HERE), str(HERE.parents[1] / "Codes/readiness")]
import wb_auth
from worldbank_gateway import WorldBankGateway


class MacChecks(unittest.TestCase):
    def test_real_mac_tool_loop_on_both_gateway_protocols(self):
        from chat_protocol import Item
        from workspace_tools import WorkspaceTools
        for api in ("responses", "chat"):
            with self.subTest(api=api), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                files, state = root / "files", root / "state"
                files.mkdir()
                state.mkdir(mode=0o700)
                tools = WorkspaceTools(files, state, state, mode="auto")
                sent = []

                def create(**request):
                    sent.append(request)
                    self.assertEqual("configured-model", request["model"])
                    if api == "responses":
                        output = [Item(type="function_call", name="write_file", arguments=json.dumps({"path": "draft.txt", "content": "verified"}), call_id="write-1")] if len(sent) == 1 else []
                        return SimpleNamespace(id="response", output=output, output_text="Saved draft" if not output else "", status="completed", usage=None)
                    calls = [SimpleNamespace(id="write-1", function=SimpleNamespace(name="write_file", arguments=json.dumps({"path": "draft.txt", "content": "verified"})))] if len(sent) == 1 else []
                    return SimpleNamespace(id="chat", choices=[SimpleNamespace(finish_reason="tool_calls" if calls else "stop",
                        message=SimpleNamespace(tool_calls=calls, content=None if calls else "Saved draft"))], usage=None)

                client = SimpleNamespace(responses=SimpleNamespace(create=create), chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
                with patch.object(wb_auth, "shared_client", return_value=client), patch.dict(os.environ, {"MAIFACTORY_API": api, "MAIFACTORY_MODEL": "configured-model"}):
                    gateway = WorldBankGateway()
                    gateway.connect()
                    self.assertEqual("Saved draft", gateway.chat(None, "Create draft.txt", tools, lambda _: None))
                    self.assertEqual("verified", (files / "draft.txt").read_text())
                    self.assertEqual(2, len(sent))
                    second = sent[1].get("messages", sent[1].get("input"))
                    self.assertIn("write-1", json.dumps(second))
                    self.assertIn("verified", json.dumps(second))

    def test_app_and_desktop_share_wba_auth_and_configuration(self):
        for mode, api in (("app", "responses"), ("desktop", "chat")):
            with self.subTest(mode=mode), patch.dict(os.environ, {"GLD_GATEWAY_SIGN_IN": mode,
                    "MAIFACTORY_API": api, "MAIFACTORY_MODEL": "configured-model"}), \
                 patch.object(wb_auth, "shared_client", return_value=SimpleNamespace()) as shared:
                gateway = WorldBankGateway()
                gateway.connect()
                self.assertTrue(gateway.state["connected"])
                self.assertEqual("configured-model", gateway.model)
                self.assertEqual(api, gateway.api)
                self.assertIn(mode, gateway.state["message"])
                self.assertEqual(1, shared.call_count)
                gateway.close()

    def test_failure_has_no_fallback_or_secret_echo(self):
        with patch.object(wb_auth, "shared_client", side_effect=RuntimeError("secret-value")) as shared:
            gateway = WorldBankGateway()
            gateway.connect()
            self.assertFalse(gateway.state["connected"])
            self.assertNotIn("secret-value", gateway.state["message"])
            self.assertEqual(1, shared.call_count)
            self.assertIsNone(gateway.client)

    def test_closing_a_turn_does_not_close_the_shared_client(self):
        client = Mock()
        with patch.object(wb_auth, "shared_client", return_value=client):
            gateway = WorldBankGateway()
            gateway.connect()
            gateway.for_turn().close()
            client.close.assert_not_called()

    def test_gateway_change_requires_reconnect_before_model_request(self):
        client = Mock()
        with patch.object(wb_auth, "shared_client", return_value=client), patch.dict(os.environ, {"MAIFACTORY_MODEL": "model-a"}):
            gateway = WorldBankGateway()
            gateway.connect()
            with patch.dict(os.environ, {"MAIFACTORY_MODEL": "model-b"}):
                with self.assertRaisesRegex(RuntimeError, "Reconnect"):
                    gateway._response_client()
            client.responses.create.assert_not_called()

    def test_runtime_import_assets_and_gateway_isolation(self):
        with tempfile.TemporaryDirectory(prefix="gld-mac-check-") as scratch:
            root = Path(scratch)
            (root / "files").mkdir()
            with patch.dict(os.environ, {"FILES_ROOT": str(root / "files"), "CHAT_STATE_DIR": str(root / "state"),
                  "STUDIO_BOARDS_DIR": str(root / "boards"), "GLD_READINESS_CONFIG": str(root / "config.json"),
                  "CHAT_REMOTE_HOST": ""}), patch.object(wb_auth, "shared_client", side_effect=RuntimeError("offline check")):
                import app
                from fastapi.testclient import TestClient
                with TestClient(app.app) as client:
                    headers = {"Authorization": "Bearer " + app.TOKEN}
                    self.assertEqual(200, client.get("/api/status", headers=headers).status_code)
                    catalog = client.get("/api/gateways", headers=headers).json()
                    self.assertEqual(["worldbank"], [g["id"] for g in catalog["gateways"]])
                    self.assertNotEqual(200, client.post("/api/gateway", headers=headers, json={"gateway": "foundry"}).status_code)
                    for path in ("/", "/static/app.js", "/static/style.css"):
                        self.assertEqual(200, client.get(path).status_code)
                    self.assertTrue((HERE / "mac/studio/schema-studio.html").is_file())


if __name__ == "__main__":
    if sys.platform != "darwin":
        raise SystemExit("Mac runtime checks require macOS.")
    unittest.main()
