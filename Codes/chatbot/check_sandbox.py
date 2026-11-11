"""Verify native analysis imports without relaxing the sandbox's data boundary."""
import json
from pathlib import Path
import sys
import tempfile


CODE = '''
import ctypes, errno, os, socket, subprocess
def denied(function):
    try:
        function()
    except OSError as error:
        assert error.errno in (errno.EPERM, errno.EACCES), error
    else:
        raise AssertionError('Sandbox boundary failed')
denied(lambda: socket.create_connection(('127.0.0.1', 9), timeout=.2))
denied(lambda: socket.socket().bind(('127.0.0.1', 0)))
denied(lambda: subprocess.run(['/bin/echo', 'child'], check=True))
denied(os.fork)
libc = ctypes.CDLL(None, use_errno=True)
for pid, allowed in ((os.getpid(), True), (os.getppid(), False)):
    buffer = ctypes.create_string_buffer(65536)
    size = ctypes.c_size_t(len(buffer))
    mib = (ctypes.c_int * 3)(1, 49, pid)
    result = libc.sysctl(mib, 3, buffer, ctypes.byref(size), None, 0)
    assert (result == 0) == allowed
    if not allowed:
        assert ctypes.get_errno() in (errno.EPERM, errno.EACCES)
assert 'AZURE_CLIENT_SECRET' not in os.environ
assert 'OPENAI_API_KEY' not in os.environ
import pyarrow
print('Native imports work; network, subprocesses and parent inspection remain denied.')
'''


def main():
    if sys.platform != "darwin":
        return 0
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here / "mac"))
    from local_execution import ExecutionTools
    with tempfile.TemporaryDirectory(prefix="gld-sandbox-check-", dir="/private/tmp") as temporary:
        with ExecutionTools([], excluded=here, state=Path(temporary) / "state", mode="auto", allow_publish=False) as tools:
            if not tools.available:
                print(tools.unavailable_reason)
                return 1
            result = tools.run_python(CODE, duration_seconds=30)
            print(json.dumps({k: result.get(k) for k in ("ok", "status", "stdout", "stderr")}))
            return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
