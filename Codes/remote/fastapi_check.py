"""Check if this laptop can install, run and reach a small FastAPI server.

    python fastapi_check.py
        Checks only. It installs nothing.
    python fastapi_check.py --install
        Also makes a separate, temporary Python environment, installs
        fastapi, uvicorn and websockets into it, runs a small server on
        127.0.0.1 and calls it. It deletes the environment at the end, so
        the Python packages of this user do not change.
    python fastapi_check.py --server=https://<test host>/health
        Also checks that this laptop can reach a hosted test server.

The mailbox command fastapi-check runs this file (watch_and_run.py). The
watcher gives a survey folder as the first argument. This check does not
read it.

The check sends no survey data and no sign-in. It masks any user name or
password in a proxy or package-index address before it prints it. It
writes fastapi_check_report.txt next to this file, except with
--no-report.
"""
import argparse
import json
import os
import platform
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
REPORT = HERE / "fastapi_check_report.txt"
PUBLIC_URLS = ("https://pypi.org/simple/fastapi/",
               "https://management.azure.com/")
PACKAGES = ("fastapi", "uvicorn", "websockets")
LINE = re.compile(r"^\[(PASS|FAIL|SKIP|INFO)\] ([^:]+): (.*)$")
RESULTS = []


def mask(text):
    """Hide a user name or password inside an address."""
    return re.sub(r"://[^/@\s]+@", "://***@", str(text))


def note(step, status, detail):
    detail = mask(detail)
    RESULTS.append((step, status, detail))
    print(f"[{status}] {step}: {detail}", flush=True)


def run(cmd, timeout=180):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


def tail(result, lines=3):
    return " | ".join((result.stderr or result.stdout).strip()
                      .splitlines()[-lines:])


def check_python():
    note("python", "INFO", f"{sys.version.split()[0]} on "
         f"{platform.platform()} ({sys.executable})")


def check_proxy():
    proxies = urllib.request.getproxies()
    if proxies:
        note("proxy", "INFO", json.dumps(proxies))
    else:
        note("proxy", "INFO", "no proxy is set for this user")


def check_package_index():
    config = run([sys.executable, "-m", "pip", "config", "list"])
    index = config.stdout.strip() or "the default index (pypi.org)"
    note("package index", "INFO", index.replace("\n", "; "))
    folder = tempfile.mkdtemp(prefix="fastapi_check_dl_")
    try:
        got = run([sys.executable, "-m", "pip", "download", "fastapi",
                   "--no-deps", "--quiet", "-d", folder])
        if got.returncode == 0:
            note("package index", "PASS", "pip can download fastapi")
        else:
            note("package index", "FAIL",
                 "pip cannot download fastapi: " + tail(got))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def issuer_of(url):
    host = urlparse(url).hostname
    context = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=15) as raw:
        with context.wrap_socket(raw, server_hostname=host) as tls:
            cert = tls.getpeercert()
    fields = dict(part[0] for part in cert.get("issuer", ()))
    return fields.get("organizationName") or fields.get("commonName") or "?"


def check_public_https():
    for url in PUBLIC_URLS:
        try:
            try:
                with urllib.request.urlopen(url, timeout=20) as reply:
                    code = reply.status
            except urllib.error.HTTPError as error:
                # An answer with an error code still proves that the
                # laptop reaches the host.
                code = error.code
            note("outbound HTTPS", "PASS", f"{url} answered {code}; "
                 f"certificate issued by {issuer_of(url)}")
        except (ssl.SSLError, urllib.error.URLError) as error:
            reason = getattr(error, "reason", error)
            if isinstance(reason, ssl.SSLCertVerificationError) or \
                    isinstance(error, ssl.SSLCertVerificationError):
                note("outbound HTTPS", "FAIL", f"{url}: the certificate "
                     "check failed. A proxy that inspects HTTPS is likely. "
                     "The package truststore makes Python use the Windows "
                     "certificate store.")
            else:
                note("outbound HTTPS", "FAIL", f"{url}: {reason}")
        except OSError as error:
            note("outbound HTTPS", "FAIL", f"{url}: {error}")


def venv_python(folder):
    scripts = "Scripts" if os.name == "nt" else "bin"
    name = "python.exe" if os.name == "nt" else "python"
    return Path(folder) / scripts / name


def check_in_temporary_environment():
    """Install into a temporary environment and run the server checks
    there. The packages of this user do not change."""
    folder = tempfile.mkdtemp(prefix="fastapi_check_env_")
    try:
        made = run([sys.executable, "-m", "venv", folder], timeout=300)
        if made.returncode != 0:
            note("install", "FAIL", "python -m venv failed: " + tail(made))
            return
        python = str(venv_python(folder))
        got = run([python, "-m", "pip", "install", "--quiet",
                   "--disable-pip-version-check", *PACKAGES], timeout=900)
        if got.returncode != 0:
            note("install", "FAIL", "pip install failed: " + tail(got))
            return
        note("install", "PASS", ", ".join(PACKAGES) + " installed into a "
             "temporary environment")
        child = [python, str(Path(__file__).resolve()), "--no-report",
                 "--server-only"]
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        inner = subprocess.run(child, capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               timeout=300, env=env,
                               stdin=subprocess.DEVNULL)
        for line in inner.stdout.splitlines():
            match = LINE.match(line)
            if match:
                note(match.group(2), match.group(1), match.group(3))
        if inner.returncode not in (0, 1):
            note("local server", "FAIL", "the check in the temporary "
                 f"environment exited {inner.returncode}: "
                 + tail(inner, 5))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        note("install", "INFO", "the temporary environment is deleted")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def check_local_server():
    try:
        import fastapi
        import uvicorn
    except ImportError:
        note("local server", "SKIP", "fastapi or uvicorn is not installed. "
             "Run this check again with --install.")
        return
    app = fastapi.FastAPI()

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/echo")
    def echo(body: dict):
        return {"got": body}

    # FastAPI finds the WebSocket parameter by its type. The type must be
    # a real class here, so this file has no "from __future__ import
    # annotations".
    @app.websocket("/ws")
    async def ws(link: fastapi.WebSocket):
        await link.accept()
        await link.send_text("echo: " + await link.receive_text())
        await link.close()

    port = free_port()
    # 127.0.0.1 keeps the server on this laptop only. Windows does not ask
    # for a firewall rule for it.
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.1)
    if not server.started:
        note("local server", "FAIL", "uvicorn did not start in 20 seconds")
        return
    # A system proxy must not handle a call to this laptop.
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = f"http://127.0.0.1:{port}"
    try:
        with direct.open(base + "/health", timeout=10) as reply:
            note("local server", "PASS", f"GET /health gave "
                 f"{reply.read().decode()} (fastapi {fastapi.__version__}, "
                 f"uvicorn {uvicorn.__version__})")
        request = urllib.request.Request(
            base + "/echo", data=json.dumps({"x": 1}).encode(),
            headers={"Content-Type": "application/json"})
        with direct.open(request, timeout=10) as reply:
            note("local server", "PASS", f"POST /echo gave "
                 f"{reply.read().decode()}")
    except OSError as error:
        note("local server", "FAIL", f"the call to the local server failed:"
             f" {error}. Security software can block local servers.")
    check_local_websocket(port)
    server.should_exit = True
    thread.join(timeout=10)


def check_local_websocket(port):
    try:
        from websockets.sync.client import connect
    except ImportError:
        note("local websocket", "SKIP", "the package websockets is not "
             "installed. Run this check again with --install.")
        return
    address = f"ws://127.0.0.1:{port}/ws"
    try:
        try:
            link = connect(address, open_timeout=10, proxy=None)
        except TypeError:
            # Older websockets versions have no proxy parameter.
            link = connect(address, open_timeout=10)
        with link:
            link.send("hello")
            note("local websocket", "PASS",
                 f"the server answered '{link.recv(timeout=10)}'")
    except Exception as error:  # noqa: BLE001 - report every failure
        note("local websocket", "FAIL", f"{type(error).__name__}: {error}")


def check_server(url):
    started = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=30) as reply:
            body = " ".join(reply.read(200).decode(errors="replace").split())
            note("hosted server", "PASS", f"{url} answered {reply.status} "
                 f"in {time.monotonic() - started:.1f} s: {body}")
    except urllib.error.HTTPError as error:
        note("hosted server", "FAIL", f"{url} answered {error.code}")
    except (urllib.error.URLError, OSError) as error:
        note("hosted server", "FAIL",
             f"{url}: {getattr(error, 'reason', error)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", nargs="?",
                        help="ignored; the mailbox watcher gives a survey "
                             "folder here")
    parser.add_argument("--install", action="store_true",
                        help="check the server in a temporary environment "
                             "with fastapi, uvicorn and websockets")
    parser.add_argument("--server", help="the address of a hosted test "
                        "server to call")
    parser.add_argument("--no-report", action="store_true",
                        help="print only; write no report file")
    parser.add_argument("--server-only", action="store_true",
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.server_only:
        check_local_server()
    else:
        check_python()
        check_proxy()
        check_package_index()
        check_public_https()
        if args.install:
            check_in_temporary_environment()
        else:
            check_local_server()
    if args.server and not args.server_only:
        check_server(args.server)
    failed = sum(status == "FAIL" for _, status, _ in RESULTS)
    if not args.no_report:
        lines = [f"[{s}] {step}: {d}" for step, s, d in RESULTS]
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"The report is in {REPORT}")
    print(f"{failed} check(s) failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
