"""Exercise the actual loopback listener, including the Windows socket path."""
from pathlib import Path
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest

import httpx

HERE = Path(__file__).resolve().parents[1]


class ServerChecks(unittest.TestCase):
    def test_listener_skips_occupied_port_and_requires_browser_token(self):
        with tempfile.TemporaryDirectory(prefix="gld chat listener ") as folder, socket.socket() as occupied:
            root = Path(folder)
            workspace = root / "files"
            workspace.mkdir()
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            preferred = occupied.getsockname()[1]
            env = dict(os.environ, GLD_READINESS_CONFIG=str(root / "config.json"),
                       WB_TEAM_NAME="offline", MAIFACTORY_MODEL="offline-test", GLD_GATEWAY_SIGN_IN="app")
            log = root / "server.log"
            with log.open("w") as output:
                process = subprocess.Popen([sys.executable, str(HERE / "launch.py"), str(workspace),
                    "--portable", "--no-browser", "--port", str(preferred), "--state-dir", str(root / "state")],
                    env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 30
                found = None
                while time.monotonic() < deadline:
                    found = re.search(r"GLD Chat: (http://127\.0\.0\.1:(\d+))/#(\S+)", log.read_text())
                    if found:
                        break
                    if process.poll() is not None:
                        self.fail("The local server exited before listening.")
                    time.sleep(.05)
                self.assertIsNotNone(found, "The server did not report its address")
                origin, actual_port, token = found.groups()
                self.assertNotEqual(preferred, int(actual_port))
                with httpx.Client(base_url=origin, trust_env=False, timeout=2) as client:
                    while time.monotonic() < deadline:
                        try:
                            response = client.get("/")
                            break
                        except httpx.TransportError:
                            time.sleep(.05)
                    self.assertEqual(200, response.status_code)
                    self.assertEqual(401, client.get("/api/status").status_code)
                    headers = {"Authorization": "Bearer " + token}
                    status = client.get("/api/status", headers=headers)
                    self.assertEqual(200, status.status_code)
                    self.assertEqual("offline-test", status.json()["model"])
                    self.assertEqual(403, client.get("/api/status", headers={**headers, "Origin": "https://example.invalid"}).status_code)
                    self.assertEqual(200, client.get("/static/chat.js").status_code)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)


if __name__ == '__main__':
    unittest.main()
