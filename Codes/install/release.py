"""Export a clean runtime tree. This command never publishes or pushes it."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

from gld import COMMANDS, InstallError, VERSION, atomic_json, verify_release

# Markdown is also runtime data: the document classifier reads its prompt
# version ledger, and reference tools read procedures alongside the code.
RUNTIME_SUFFIXES = {".py", ".json", ".yaml", ".yml", ".do", ".ado", ".csv", ".txt", ".md"}
ROOT_FILES = {"install.py", "README.md", "SECURITY.md", "CHANGELOG.md", ".gitattributes", ".gitignore",
              "Codes/install/requirements.lock", "Codes/install/requirements.in",
              ".github/workflows/release-integrity.yml"}
DOCS = {"docs/windows-install.md", "docs/setup-guide.md", "docs/installer-dependencies.md",
        "Codes/harmonization/export-do.md", "docs/chatbot.md"}


def included(name):
    path = PurePosixPath(name)
    if any(p in {"tests", "fixtures", "__pycache__", "build_specs", "kb-changes"}
           or p.startswith(".") for p in path.parts):
        return name in ROOT_FILES
    if name in ROOT_FILES | DOCS:
        return True
    if name.startswith("Codes/chatbot/"):
        # The installed browser app must retain its scripts, style sheets,
        # templates and third-party license notices, not just Python files.
        return (path.suffix in RUNTIME_SUFFIXES | {".html", ".js", ".css", ".cjs", ".lock"}
                or path.name.endswith(("LICENSE", ".LICENSE")))
    if path.parts[0] in {"Codes", "wba"}:
        return path.suffix in RUNTIME_SUFFIXES
    if path.parts[0] == "skills":
        # Keep companion references, templates and helper scripts with each
        # procedure. wba's gld_skill tool reads this installed directory.
        return path.suffix in RUNTIME_SUFFIXES | {".sh"}
    if name.startswith("Environment Prepping/GLD Schema/"):
        return path.suffix in {".md", ".json", ".csv", ".py"}
    if path.parts[0] == "Environment Prepping" and len(path.parts) == 2:
        return path.suffix in {".yaml", ".json"} or path.name in {
            "merge_investigation_playbook.md", "GFFS_Structure_and_Naming_Convention.md",
            "Doc_Folder_Naming_Convention.md", "Where is this data from - ReadMe.txt",
            "ai_classifier_output.README.md"}
    return False


def source_bytes(repo, revision, name):
    return subprocess.check_output(["git", "-C", str(repo), "show", f"{revision}:{name}"],
                                   stderr=subprocess.DEVNULL)


def export(repo, output, version, notes=()):
    if not VERSION.fullmatch(version):
        raise InstallError("Use a release number such as 0.1.0 or 0.1.0-rc1.")
    if output.exists():
        raise InstallError("The output folder must not exist yet.")
    revision = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    names = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", revision],
                                    text=True).splitlines()
    selected = [name for name in names if included(name)]
    if not {*COMMANDS.values(), "install.py", "Codes/install/requirements.lock"} <= set(selected):
        raise InstallError("Commit the installer and lock file before exporting a release.")
    output.mkdir(parents=True)
    for name in selected:
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source_bytes(repo, revision, name))
    # Catalog builds read pinned historical pages. Copy only those exact bytes,
    # so a shallow release needs neither survey history nor development blobs.
    sources = json.loads((output / "Environment Prepping/GLD Schema/schema-sources.json").read_text())
    for variable, name in sources["files"].items():
        pin = sources.get("source_overrides", {}).get(variable, {}).get("commit", sources["source_commit"])
        if not re.fullmatch(r"[0-9a-f]{40}", pin):
            raise InstallError("A guidance source is not pinned to a full commit.")
        key = hashlib.sha256(f"{pin}:{name}".encode()).hexdigest()
        target = output / "Codes/install/guidance" / (key + ".md")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source_bytes(repo, pin, name))
    files = {p.relative_to(output).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(output.rglob("*")) if p.is_file()}
    atomic_json(output / "release.json", {"format": 1, "version": version,
                                          "source_commit": revision,
                                          "notes": list(notes), "files": files})
    verify_release(output)
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--note", action="append", default=[])
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    dirty = subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain"], text=True)
    if dirty:
        parser.error("Commit the intended changes first. Releases are exported from a clean commit.")
    count = export(repo, args.output, args.version, args.note)
    print(f"Exported {count} runtime files to {args.output}. Nothing was published.")
    print("Run the Windows release checks before publishing this tree to gld-stable.")


if __name__ == "__main__":
    main()
