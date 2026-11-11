import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac sandbox only")
def test_native_imports_keep_process_network_and_write_boundaries():
    here = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, str(here / "check_sandbox.py")],
                          capture_output=True, text=True, timeout=90,
                          env={**os.environ, "AZURE_CLIENT_SECRET": "synthetic-must-not-inherit"})
    assert done.returncode == 0, done.stdout + done.stderr
