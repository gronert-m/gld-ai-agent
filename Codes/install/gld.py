"""Per-user release installation and dispatch. Uses only the standard library.

Each release keeps its own code and environment. A single atomic state write
activates it after checks pass. Environments are never renamed: their scripts
can contain absolute paths. This module does not call the model gateway.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import traceback
import uuid

REPOSITORY = "https://github.com/gronert-m/gld-ai-agent.git"
CHANNEL = "gld-stable"
COMMANDS = {
    "wba-chat": "Codes/chatbot/launch.py",
    # The old name stays a command. It prints the harmonization-prep command
    # with the same arguments and runs nothing.
    "harmonization-readiness": "Codes/readiness/readiness_notice.py",
    "harmonization-prep": "Codes/readiness/run_harmonization_prep.py",
    "harmonization": "Codes/harmonization/harmonize.py",
    "harmonize-compare": "Codes/harmonization/harmonize_compare.py",
    "survey-board": "Codes/readiness/survey_board.py",
    "wba": "wba/wba.py",
}
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.-]+)?\Z")
MARKER = "GLD managed launcher v1"
# Scripts that an older GLD launcher can call. A launcher that names one of
# them belongs to GLD, so the install may replace it.
RETIRED_SCRIPTS = ("Codes/readiness/run_readiness.py",)


class InstallError(Exception):
    pass


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise InstallError(f"Cannot read {path}. No release was activated.") from None


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".gld-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            json.dump(data, out, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def run(argv, *, cwd=None, timeout=600):
    # Never echo pip/Git output: it can contain private index URLs or credentials.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never",
               PIP_NO_INPUT="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    try:
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        with subprocess.Popen([str(x) for x in argv], cwd=cwd, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8",
                              errors="replace", **flags) as process:
            try:
                stdout, _stderr = process.communicate(timeout=timeout)
            except BaseException:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                process.kill()
                process.communicate()
                raise
            returncode = process.returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InstallError(f"{Path(str(argv[0])).name} could not finish ({type(exc).__name__}).") from None
    if returncode:
        raise InstallError(f"{Path(str(argv[0])).name} failed (exit {returncode}). "
                           "Check GitHub access, the approved package index and application control.")
    return stdout.strip()


def git(*args, cwd=None):
    return run(["git", "-c", "core.autocrlf=false", *args], cwd=cwd)


def default_root():
    local = os.environ.get("LOCALAPPDATA")
    if sys.platform != "win32" or not local:
        raise InstallError("This installer is for Windows. Use 64-bit Python 3.12 or 3.13 approved by IT.")
    return Path(local) / "GLD"


def platform_check():
    if sys.version_info[:2] not in ((3, 12), (3, 13)) or struct.calcsize("P") != 8:
        raise InstallError("Use 64-bit Python 3.12 or 3.13 approved by IT.")
    if not shutil.which("git"):
        raise InstallError("Git is not on PATH. Install IT-approved Git and reopen PowerShell.")


def env_python(release):
    return release / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def release_dir(root, name):
    base = (root / "releases").resolve()
    path = (base / name).resolve()
    if path.parent != base or not name:
        raise InstallError("The saved release location is invalid.")
    return path


def current(root):
    return read_json(root / "current.json")


def verify_release(code):
    manifest = read_json(code / "release.json")
    if manifest.get("format") != 1 or not VERSION.fullmatch(str(manifest.get("version", ""))):
        raise InstallError("This is not a supported GLD release. Use the published gld-stable branch.")
    files = manifest.get("files", {})
    required = {*COMMANDS.values(), "install.py", "Codes/install/gld.py",
                "Codes/install/launcher.py", "Codes/install/probe.py",
                "Codes/install/requirements.lock"}
    if not isinstance(files, dict) or not required <= files.keys():
        raise InstallError("The release is incomplete.")
    for name, digest in files.items():
        path = code / name
        if not path.resolve().is_relative_to(code.resolve()) or path.is_symlink():
            raise InstallError("A release file points outside the release.")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise InstallError(f"Release file failed its check: {name}.")
    return manifest


class FileLock:
    """An OS lock; a dead process releases it without a manual lock-file cleanup."""
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = path.open("a+b")
        if os.fstat(self.handle.fileno()).st_size == 0:
            self.handle.write(b"0")
            self.handle.flush()
        self.handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            raise InstallError("GLD is busy. Finish the active command and try again.") from None

    def close(self):
        self.handle.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


@contextmanager
def maintenance(root):
    with FileLock(root / "gate.lock"):
        for lease in (root / "sessions").glob("*.lock"):
            with FileLock(lease):
                pass
            lease.unlink(missing_ok=True)
        yield


@contextmanager
def session(root):
    path = root / "sessions" / f"{os.getpid()}-{uuid.uuid4().hex}.lock"
    with FileLock(root / "gate.lock"):
        lock = FileLock(path)
        try:
            state = current(root)
        except BaseException:
            # The read of current.json can fail, for example on a missing
            # file. Close the session lock and remove its file here, because
            # the finally below does not run yet.
            lock.close()
            path.unlink(missing_ok=True)
            raise
    try:
        yield state
    finally:
        lock.close()
        path.unlink(missing_ok=True)


def log_event(root, action, **fields):
    # Fields are selected by code, never subprocess output or user settings.
    path = root / "logs" / "install.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("a", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(),
                                  "action": action, **fields}) + "\n")
    except OSError:
        print("Note: the local installation log could not be written.")


def smoke(release):
    output = run([env_python(release), release / "code/Codes/install/probe.py",
                  "--smoke"], timeout=300)
    result = json.loads(output)
    if result["problems"]:
        raise InstallError("Release checks failed: " + "; ".join(result["problems"]))
    atomic_json(release / "checks.json", result)
    return result


def prepare(root, source, bootstrap_python):
    manifest = verify_release(source)
    name = manifest["version"] + "-" + uuid.uuid4().hex[:8]
    release = release_dir(root, name)
    release.mkdir(parents=True)
    try:
        print(f"Preparing GLD {manifest['version']}.")
        # Use a local clone to keep the released Git identity without fetching
        # the development branch or its survey/history files onto a user's PC.
        git("clone", "--quiet", "--no-hardlinks", str(source), str(release / "code"))
        source_head = git("rev-parse", "HEAD", cwd=source)
        git("checkout", "--quiet", "--detach", source_head, cwd=release / "code")
        git("remote", "set-url", "origin", REPOSITORY, cwd=release / "code")
        verify_release(release / "code")
        print("Installing the pinned Python packages into GLD's own environment.")
        run([bootstrap_python, "-m", "venv", "--system-site-packages", release / "env"])
        # Local copies override the IT Python's public packages. The inherited
        # site keeps the private itsai library available; GLD never installs it.
        run([env_python(release), "-m", "pip", "install", "--ignore-installed",
             "--only-binary=:all:", "--no-deps", "-r",
             release / "code/Codes/install/requirements.lock"], timeout=1200)
        print(f"Checking the {len(COMMANDS)} commands and their runtime resources. No paid calls.")
        smoke(release)
        return name, manifest
    except BaseException:
        log_event(root, "prepare_failed", version=manifest["version"])
        # This path was created in this call and has never been activated.
        shutil.rmtree(release, ignore_errors=True)
        raise


def bat_text(python, bootstrap, command, *, forward_uninstall=True):
    for value in (str(python), str(bootstrap)):
        if any(c in value for c in ('"', '\r', '\n', '%')):
            raise InstallError("The Python or installation path cannot contain quotes, newlines or %. ")
    invocation = f'"{python}" "{bootstrap}" {command} %*'
    if command in ("harmonization", "harmonize-compare"):
        invocation = 'start "" /wait /b ' + invocation
    prefix = (f"@echo off\r\nrem {MARKER}\r\nchcp 65001 >nul\r\n"
              "setlocal DisableDelayedExpansion\r\n")
    if command == "gld" and forward_uninstall:
        # Invoking another BAT without CALL transfers control to it. The
        # helper is outside PATH and survives uninstall, so cmd never resumes
        # the gld.bat file that Python removes or restores.
        helper = Path(bootstrap).with_name("uninstall.bat")
        prefix += f'if /i "%~1"=="uninstall" "{helper}" %*\r\n'
    return prefix + f"{invocation}\r\nexit /b %ERRORLEVEL%\r\n"


def install_launchers(root, target, bootstrap_python):
    target.mkdir(parents=True, exist_ok=True)
    history_path = root / "launchers.json"
    old_history = history_path.read_bytes() if history_path.exists() else None
    history = read_json(history_path) if history_path.exists() else {}
    planned = {}
    before = {}
    helper = root / "uninstall.bat"
    before[helper] = helper.read_bytes() if helper.exists() else None
    planned[helper] = bat_text(bootstrap_python, root / "launcher.py", "gld",
                               forward_uninstall=False).encode("utf-8")
    for name in ["gld", *COMMANDS]:
        path = target / (name + ".bat")
        data = bat_text(bootstrap_python, root / "launcher.py", name).encode("utf-8")
        before[path] = path.read_bytes() if path.exists() else None
        if path.exists():
            previous = path.read_bytes()
            if MARKER.encode() not in previous:
                # Existing GLD launchers can be restored on uninstall. Do not
                # replace an unrelated program with the same command name.
                if b"setup_shortcuts" not in previous and not any(
                        p.rsplit("/", 1)[-1].encode() in previous
                        for p in (*COMMANDS.values(), *RETIRED_SCRIPTS)):
                    raise InstallError(f"{path.name} already belongs to another program.")
                history.setdefault(str(path), {"backup": previous.hex()})
        history.setdefault(str(path), {"backup": None})
        history[str(path)]["installed_sha256"] = hashlib.sha256(data).hexdigest()
        planned[path] = data
    try:
        atomic_json(history_path, history)
        for path, data in planned.items():
            path.write_bytes(data)
    except BaseException:
        for path, data in before.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(data)
        if old_history is None:
            history_path.unlink(missing_ok=True)
        else:
            history_path.write_bytes(old_history)
        raise


def configure(release, *, interactive=True, edit=False):
    argv = [str(env_python(release)), str(release / "code/Codes/install/probe.py"), "--configure"]
    if not interactive:
        argv.append("--non-interactive")
    if edit:
        argv.append("--edit")
    # Keep questions in the same terminal. No gateway token is requested here.
    result = subprocess.run(argv, check=False)
    return result.returncode


def doctor(root):
    state = current(root)
    release = release_dir(root, state["active"])
    manifest = verify_release(release / "code")
    smoke(release)
    result = json.loads(run([env_python(release), release / "code/Codes/install/probe.py", "--settings"]))
    print(f"GLD {manifest['version']} | source {manifest['source_commit'][:10]}")
    print("Software checks passed.")
    for issue in result["problems"]:
        print("Needs setup: " + issue)
    if not result["problems"]:
        print("Local setup is ready. Gateway access is checked when you start a command.")
    print("No model call was made.")
    return 2 if result["problems"] else 0


def activate(root, name, *, bootstrap_python, previous=None):
    atomic_json(root / "current.json", {"format": 1, "active": name,
                                        "previous": previous,
                                        "bootstrap_python": str(bootstrap_python)})


def update(root):
    with maintenance(root):
        state = current(root)
        old = release_dir(root, state["active"])
        previous = verify_release(old / "code")
        with tempfile.TemporaryDirectory(prefix="download-", dir=root) as scratch:
            source = Path(scratch) / "source"
            print("Checking the published GLD release.")
            git("clone", "--quiet", "--depth", "1", "--branch", CHANNEL, REPOSITORY, str(source))
            manifest = verify_release(source)
            if manifest["version"] == previous["version"]:
                if manifest != previous:
                    raise InstallError("A published version changed. Ask the maintainer for a new release number.")
                print(f"GLD {manifest['version']} is already installed.")
                return 0
            print(f"GLD {previous['version']} -> {manifest['version']}")
            for note in manifest.get("notes", []):
                print("  " + note)
            name, _ = prepare(root, source, state["bootstrap_python"])
        activate(root, name, bootstrap_python=state["bootstrap_python"], previous=state["active"])
        log_event(root, "update", version=manifest["version"])
        print(f"Updated to GLD {manifest['version']}. Use gld rollback to return to the previous release.")
    return 0


def rollback(root):
    with maintenance(root):
        state = current(root)
        if not state.get("previous"):
            raise InstallError("No previous release is available.")
        release = release_dir(root, state["previous"])
        manifest = verify_release(release / "code")
        smoke(release)
        activate(root, state["previous"], bootstrap_python=state["bootstrap_python"],
                 previous=state["active"])
        log_event(root, "rollback", version=manifest["version"])
        print(f"Restored GLD {manifest['version']}.")
    return 0


def uninstall(root):
    with maintenance(root):
        state = current(root)
        history = read_json(root / "launchers.json")
        for name, record in history.items():
            path = Path(name)
            if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == record["installed_sha256"]:
                if record["backup"] is None:
                    path.unlink()
                else:
                    path.write_bytes(bytes.fromhex(record["backup"]))
        # Windows cannot remove the interpreter that is running this command.
        # Deactivate now; provide one safe, explicit cleanup command on exit.
        (root / "current.json").unlink()
        log_event(root, "uninstall", release=state["active"])
        print("GLD commands were removed; previous launchers were restored where unchanged.")
        print("Your settings, survey work and development checkout are kept.")
        quoted = str(root / "releases").replace("'", "''")
        print("After this command ends, remove the unused code and environments with:")
        print(f"Remove-Item -LiteralPath '{quoted}' -Recurse -Force")
    return 0


def repair_launchers(root):
    """Register commands added since an older installer's last update."""
    if os.name != "nt":
        raise InstallError("On macOS, rerun Codes/chatbot/install_mac.py from the stable release.")
    with maintenance(root):
        state = current(root)
        verify_release(release_dir(root, state["active"]) / "code")
        target = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WindowsApps"
        install_launchers(root, target, state["bootstrap_python"])
    print("GLD command launchers refreshed. Settings and chat history were kept.")
    return 0


def launch(root, command, arguments):
    with session(root) as state:
        release = release_dir(root, state["active"])
        # The stable bootstrap can race with a completed update. Re-enter the
        # selected interpreter before mounting any pipeline modules.
        if Path(sys.prefix).resolve() != (release / "env").resolve():
            return subprocess.call([str(env_python(release)),
                                    str(release / "code/Codes/install/gld.py"),
                                    "--root", str(root), command, *arguments])
        manifest = read_json(release / "code/release.json")
        print(f"GLD {manifest['version']} | {command}", flush=True)
        os.environ["GLD_INSTALL_ROOT"] = str(root)
        script = release / "code" / COMMANDS[command]
        sys.path.insert(0, str(script.parent))
        sys.argv = [str(script), *arguments]
        try:
            runpy.run_path(str(script), run_name="__main__")
        except Exception as exc:  # SystemExit and KeyboardInterrupt pass on.
            report_pipeline_error(root, manifest["version"], command, exc)
            return 1
    return 0


def error_words(exc):
    text = str(exc).strip()
    if isinstance(exc, (OSError, ValueError)) and text:
        return text
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def report_pipeline_error(root, version, command, exc):
    """Write the traceback of a pipeline error to an error file and say where.

    Added 2026-10-17 (owner's report): a run stopped with only
    "GLD: [Errno 22] Invalid argument", and the cause needed a second run
    by hand. The file is <root>/logs/error-YYYYMMDD-HHMMSS.txt, with no
    colon, which Windows refuses in a file name. The traceback holds code
    lines, file names and the error message that the screen also shows. It
    holds no local variables. If the file cannot be written, the traceback
    goes to stderr. A second error in the same second gets the name
    error-YYYYMMDD-HHMMSS-2.txt, and so on. Returns the path of the file,
    or None.
    """
    lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
    folder = Path(root) / "logs"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for number in range(1, 100):
            name = f"error-{stamp}.txt" if number == 1 else f"error-{stamp}-{number}.txt"
            try:
                # backslashreplace: an odd character in the traceback must
                # not become a second error.
                with (folder / name).open("x", encoding="utf-8", errors="backslashreplace",
                                          newline="\n") as out:
                    out.write(f"GLD {version} | {command}\n")
                    out.writelines(lines)
            except FileExistsError:
                continue
            path = folder / name
            break
        else:
            raise FileExistsError(f"error files of {stamp} already exist")
    except OSError as problem:
        sys.stderr.write("".join(lines))
        print(f"GLD: {error_words(exc)}", file=sys.stderr)
        print(f"The error file could not be written in {folder} ({problem}). "
              "The full error is above.", file=sys.stderr)
        return None
    print(f"GLD: {error_words(exc)}", file=sys.stderr)
    print(f"The full error is in {path}.", file=sys.stderr)
    return path


def install_main(source, argv=None):
    parser = argparse.ArgumentParser(description="Install the GLD Windows commands for this user.")
    parser.add_argument("--non-interactive", action="store_true", help="Keep settings; report missing setup without questions.")
    args = parser.parse_args(argv)
    try:
        root = default_root()
        platform_check()
        if any(p.lower().startswith("onedrive") for p in root.resolve().parts):
            raise InstallError("Install GLD outside OneDrive.")
        target = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WindowsApps"
        if str(target).casefold().rstrip("\\/") not in {
                p.casefold().rstrip("\\/") for p in os.environ.get("PATH", "").split(os.pathsep)}:
            raise InstallError("The user WindowsApps folder is not on PATH. Ask IT to restore that PATH entry.")
        root.mkdir(parents=True, exist_ok=True)
        bootstrap_python = str(Path(getattr(sys, "_base_executable", sys.executable)).resolve())
        with maintenance(root):
            if (root / "current.json").exists():
                print("GLD is already installed. Use gld update for a new release.")
                return 0
            name, manifest = prepare(root, source, bootstrap_python)
            release = release_dir(root, name)
            shutil.copyfile(release / "code/Codes/install/launcher.py", root / "launcher.py")
            activate(root, name, bootstrap_python=bootstrap_python)
            try:
                install_launchers(root, target, bootstrap_python)
            except BaseException:
                (root / "current.json").unlink(missing_ok=True)
                raise
            log_event(root, "install", version=manifest["version"])
        print(f"The {len(COMMANDS)} GLD commands are installed.")
        status = configure(release, interactive=not args.non_interactive)
        print('Next: harmonization-prep "C:\\path\\to\\survey"')
        print("Use gld doctor to check setup, and gld update when you want a new release.")
        return status
    except (InstallError, OSError, ValueError) as exc:
        print(f"Setup stopped: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("Setup stopped. Run install.py again, or gld configure if commands were installed.")
        return 130


def main(argv=None):
    parser = argparse.ArgumentParser(description="Manage your GLD installation.")
    parser.add_argument("--root", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("command", nargs="?", default="gld")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    try:
        root = args.root or default_root()
        if args.command in COMMANDS:
            return launch(root, args.command, args.arguments)
        words = args.arguments if args.command == "gld" else [args.command, *args.arguments]
        command = words[0] if words else "--help"
        if command in ("--help", "-h", "help"):
            print("gld --version | doctor | configure | update | repair | rollback | uninstall")
            return 0
        if len(words) > 1:
            raise InstallError("Unexpected arguments. Run gld --help.")
        if command == "update":
            return update(root)
        if command == "rollback":
            return rollback(root)
        if command == "uninstall":
            return uninstall(root)
        if command == "repair":
            return repair_launchers(root)
        with session(root) as state:
            release = release_dir(root, state["active"])
            if command == "--version":
                manifest = read_json(release / "code/release.json")
                print(f"GLD {manifest['version']} | source {manifest['source_commit']}")
                return 0
            if command == "doctor":
                return doctor(root)
            if command == "configure":
                return configure(release, edit=True)
        raise InstallError("Unknown command. Run gld --help.")
    except (InstallError, OSError, ValueError) as exc:
        print(f"GLD: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
