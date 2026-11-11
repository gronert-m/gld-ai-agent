"""Launch GLD browser chat with the existing WBA gateway configuration."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import socket
import sys
import threading
import webbrowser

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("workspace", type=Path, nargs="?", default=Path.cwd())
    result.add_argument("--sign-in", choices=("app", "desktop"))
    result.add_argument("--port", type=int, default=8766)
    result.add_argument("--no-browser", action="store_true")
    result.add_argument("--portable", action="store_true", help="Use the WBA browser interface, including on Mac")
    result.add_argument("--state-dir", type=Path)
    result.add_argument("--pack", action="append", choices=("gld", "nesstar", "calc"))
    result.add_argument("--no-packs", action="store_true")
    return result


def reserve_port(preferred):
    if not 0 <= preferred <= 65535:
        raise ValueError("Port must be between 0 and 65535.")
    for port in ([0] if preferred == 0 else range(preferred, min(preferred + 100, 65536))):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", port))
            sock.listen(128)
            return sock
        except OSError:
            sock.close()
    raise RuntimeError("No available loopback port. Choose another --port.")


def main(argv=None):
    args = parser().parse_args(argv)
    workspace = args.workspace.expanduser().resolve()
    if not workspace.is_dir():
        raise SystemExit(f"Not a folder: {workspace}")
    if not 0 <= args.port <= 65535:
        raise SystemExit("Port must be between 0 and 65535.")
    sys.path.insert(0, str(REPO / "Codes/readiness"))
    if args.sign_in:
        os.environ["GLD_GATEWAY_SIGN_IN"] = args.sign_in
    import gld_settings
    import wb_auth
    # Configuration validation only; starting the server never falls back to
    # personal credentials or asks a terminal question behind the browser.
    wb_auth.sign_in_method()
    wb_auth.gateway_base_url()
    portable = args.portable or sys.platform != "darwin"
    state = (args.state_dir or Path(gld_settings.config_path()).parent / "chatbot" / ("portable" if portable else "mac")).expanduser().resolve()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        state.chmod(0o700)
    with reserve_port(args.port) as sock:
        port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        if portable:
            from portable import create_app
            app = create_app(workspace, state, origin=origin, packs=[] if args.no_packs else args.pack)
            url = origin + "/#" + app.state.manager.token
        else:
            if args.pack or args.no_packs:
                raise SystemExit("Pack selection uses --portable; the Mac interface has its own tool controls.")
            os.environ.update(CHAT_STATE_DIR=str(state), FILES_ROOT=str(workspace), PORT=str(port),
                              STUDIO_BOARDS_DIR=str(state / "studio-boards"), CHAT_REMOTE_HOST="")
            sys.path.insert(0, str(HERE / "mac"))
            from app import app
            url = origin + "/"
        import uvicorn
        print(f"GLD Chat: {url}\nWorkspace: {workspace}\nKeep this terminal open. Control-C stops the server.", flush=True)
        if not args.no_browser:
            timer = threading.Timer(1.5, webbrowser.open, args=(url,))
            timer.daemon = True
            timer.start()
        server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False, log_level="warning"))
        # Passing the socket works on Windows; fd= relies on POSIX fromfd.
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
