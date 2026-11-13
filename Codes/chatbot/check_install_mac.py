"""Install and invoke a Mac release in an isolated home; no model calls."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Codes/install"))
from release import export


def main():
    if sys.platform != "darwin":
        raise SystemExit("This check requires macOS.")
    with tempfile.TemporaryDirectory(prefix="gld mac install ") as scratch:
        base = Path(scratch)
        if (ROOT / "release.json").exists():
            source = ROOT
        else:
            source = base / "release"
            export(ROOT, source, "0.0.0-mac-ci", ["Offline Mac installer check"])
            for args in (["init", "-b", "gld-stable"], ["add", "."],
                         ["-c", "user.name=GLD CI", "-c", "user.email=gld-ci@example.invalid", "commit", "-m", "CI release"]):
                subprocess.run(["git", "-C", str(source), *args], check=True, stdout=subprocess.DEVNULL)
        home = base / "home"
        home.mkdir()
        env = dict(os.environ, HOME=str(home), GLD_READINESS_CONFIG=str(home / ".gld-readiness/config.json"))
        subprocess.run([sys.executable, str(source / "Codes/chatbot/install_mac.py")], env=env, check=True)
        launcher = home / ".local/bin/wba-chat"
        result = subprocess.run([str(launcher), "--help"], env=env, capture_output=True, text=True, check=True)
        if "--sign-in" not in result.stdout or "--portable" not in result.stdout:
            raise SystemExit("The installed launcher did not expose the chat options.")
        print("Mac install and installed chat dispatch passed. No model calls.")


if __name__ == "__main__":
    main()
