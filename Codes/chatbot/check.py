"""Offline installed-runtime checks. No model, sign-in or network calls."""
from pathlib import Path
import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fastapi.testclient import TestClient
from portable import create_app, FINAL, Job, Manager
import wba_session

CONFIG = {"model": "offline-test", "sign_in": "app", "api": "responses", "gateway": "https://test.worldbank.org/", "team": "offline"}


class OfflineSession:
    def __init__(self, workspace, packs, emit, ask, panel, stopped, runtime_state=None, host_enabled=False):
        import wba
        self.tools = wba.WorkspaceTools(workspace)
        self.ask, self.panel, self.emit = ask, panel, emit
        self.chain = []

    def restore(self, chain):
        self.chain = chain or []

    def snapshot(self):
        return self.chain

    def run(self, text):
        self.chain.append(text)
        if text == "fail":
            raise RuntimeError("secret-must-not-appear")
        if text == "write":
            with wba_session.ui.prompt_bridge(self.ask, self.panel):
                self.emit("tool", {"name": "write_file", "status": "started"})
                return self.tools.write_file("draft.txt", "approved content")
        return "**Reply**: " + str(len(self.chain))

    def usage(self):
        return {"requests": 0, "input_tokens": 0, "output_tokens": 0}


class BrowserChecks(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="gld-chat-check-")
        self.root = Path(self.scratch.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.app = create_app(self.workspace, self.root / "state", origin="http://testserver", config=CONFIG,
                              session_factory=OfflineSession, packs=[])
        self.manager = self.app.state.manager
        self.client = TestClient(self.app)
        self.client.headers["Authorization"] = "Bearer " + self.manager.token

    def tearDown(self):
        self.manager.close()
        self.client.close()
        self.scratch.cleanup()

    def until(self, key, predicate):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            job = self.client.get("/api/tasks/" + key).json()
            if predicate(job):
                return job
            time.sleep(.01)
        self.fail("Task did not reach expected state")

    def send(self, text, chat_id=None):
        response = self.client.post("/api/messages", json={"text": text, "chat_id": chat_id})
        self.assertEqual(200, response.status_code, response.text)
        return response.json()

    def test_loopback_auth_and_assets(self):
        self.assertEqual(401, self.client.get("/api/status", headers={"Authorization": "bad"}).status_code)
        self.assertEqual(403, self.client.get("/api/status", headers={"Origin": "https://untrusted.invalid"}).status_code)
        self.assertEqual(403, self.client.get("/api/status", headers={"Host": "untrusted.invalid"}).status_code)
        for path in ("/", "/static/chat.js", "/static/style.css", "/vendor/markdown-it.js", "/vendor/purify.js"):
            response = self.client.get(path)
            self.assertEqual(200, response.status_code, path)
            self.assertEqual("no-store", response.headers["cache-control"])
            self.assertNotIn(self.manager.token, response.text)
        self.assertEqual(404, self.client.get("/api/chats/not-a-chat").status_code)
        self.assertEqual(400, self.client.post("/api/messages", json={"text": "  "}).status_code)

    def test_history_survives_restart_and_keeps_chain_private(self):
        first = self.send("hello")
        self.until(first["id"], lambda j: j["status"] in FINAL)
        second = self.send("remember", first["chat_id"])
        self.assertEqual("**Reply**: 2", self.until(second["id"], lambda j: j["status"] in FINAL)["answer"])
        transcript = self.client.get("/api/chats/" + first["chat_id"]).json()
        self.assertEqual(4, len(transcript["messages"]))
        self.assertNotIn("chain", transcript)
        restored = Manager(self.workspace, self.root / "state", [], OfflineSession, CONFIG)
        self.assertEqual(4, len(restored.read_chat(first["chat_id"])["messages"]))
        self.assertNotEqual(self.manager.token, restored.token)
        restored.close()

    def test_write_requires_matching_single_use_approval(self):
        task = self.send("write")
        waiting = self.until(task["id"], lambda j: j["status"] == "waiting")
        self.assertFalse((self.workspace / "draft.txt").exists())
        self.assertIn("draft.txt", "\n".join(waiting["approval"]["lines"]))
        self.assertEqual(409, self.client.post("/api/messages", json={"text": "race"}).status_code)
        path = "/api/tasks/" + task["id"] + "/answer"
        self.assertEqual(400, self.client.post(path, json={"approval_id": "wrong", "answer": "yes"}).status_code)
        response = {"approval_id": waiting["approval"]["id"], "answer": "yes"}
        self.assertEqual(200, self.client.post(path, json=response).status_code)
        self.until(task["id"], lambda j: j["status"] in FINAL)
        self.assertEqual("approved content", (self.workspace / "draft.txt").read_text())
        self.assertEqual(400, self.client.post(path, json=response).status_code)

    def test_denial_and_stop_never_write(self):
        for cancel in (False, True):
            task = self.send("write")
            waiting = self.until(task["id"], lambda j: j["status"] == "waiting")
            if cancel:
                self.client.post("/api/tasks/" + task["id"] + "/stop")
            else:
                self.client.post("/api/tasks/" + task["id"] + "/answer", json={"approval_id": waiting["approval"]["id"], "answer": "no"})
            self.until(task["id"], lambda j: j["status"] in FINAL)
            self.assertFalse((self.workspace / "draft.txt").exists())

    def test_failures_do_not_echo_gateway_secrets(self):
        task = self.send("fail")
        result = self.until(task["id"], lambda j: j["status"] in FINAL)
        self.assertEqual("failed", result["status"])
        self.assertNotIn("secret-must-not-appear", json.dumps(result))

    def test_interrupted_task_is_not_replayed(self):
        pending = Job("offline", "write")
        self.manager.save_job(pending)
        restored = Manager(self.workspace, self.root / "state", [], OfflineSession, CONFIG)
        self.assertEqual("interrupted", restored.job_view(pending.data["id"])["status"])
        self.assertFalse((self.workspace / "draft.txt").exists())
        restored.close()

    def test_profile_changes_require_new_chat(self):
        task = self.send("hello")
        self.until(task["id"], lambda j: j["status"] in FINAL)
        self.manager.config = {**CONFIG, "model": "other"}
        response = self.client.post("/api/messages", json={"text": "hello", "chat_id": task["chat_id"]})
        self.assertEqual(400, response.status_code)

    def test_live_config_change_is_checked_before_restoring_old_history(self):
        task = self.send("hello")
        self.until(task["id"], lambda j: j["status"] in FINAL)
        self.manager.read_configuration = lambda: {**CONFIG, "gateway": "https://other.worldbank.org/"}
        response = self.client.post("/api/messages", json={"text": "remember", "chat_id": task["chat_id"]})
        self.assertEqual(400, response.status_code)
        self.assertIsNone(self.manager.active)

    def test_prompt_bridge_is_scoped(self):
        ui = wba_session.ui
        with ui.prompt_bridge(lambda _: "yes", lambda *_: None):
            self.assertTrue(ui.gate_confirm("test", ["example"], input))
        with patch.object(ui, "_rich", return_value=None), patch("builtins.input", return_value="terminal"):
            self.assertEqual("terminal", ui.ask("test"))


if __name__ == "__main__":
    unittest.main()
