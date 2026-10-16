"""Put the launcher folders on the user's PATH, so the short command works.

The repo ships two launchers:

    Codes/readiness/harmonization-readiness[.bat]
    wba/wba[.bat]

They exist so the command reads as ``harmonization-readiness <survey>``
instead of ``python run_readiness.py <survey>``. But a shell only finds a
command in a folder on its PATH, and nothing put these two folders there, so
until now the short name only worked while standing in the folder.

This module adds them, once, on the user's own say-so. It is deliberately
careful, because PATH is the one setting that breaks every other program on
the machine when it is written badly:

  * On Windows it reads the USER PATH from the registry, never from
    ``os.environ``. The environment holds the system PATH and the user PATH
    already joined together, and writing that back into the user half copies
    the whole system PATH into it, which is how a machine ends up with a PATH
    too long to use.
  * It writes the value back with the type it had. A user PATH is normally
    REG_EXPAND_SZ, which is what makes ``%USERPROFILE%`` inside it expand.
    Writing it back as a plain string leaves those entries as dead text.
  * It never uses ``setx``, which silently truncates PATH at 1024 characters.
  * It writes the previous value to a file first, so a mistake is one copy
    and paste from being undone.
  * It adds nothing that is already there, and it removes nothing, ever.

On macOS and Linux, PATH is set by the shell profile instead, so it appends
one marked block to that file, after backing the file up.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path


def _is_yes(answer) -> str:
    """The pipeline's one rule for what counts as yes.

    Imported late: this module is the PATH installer and runs before the
    rest of the package is importable on some machines.
    """
    import sys as _sys  # noqa: PLC0415

    here = str(Path(__file__).resolve().parent)
    if here not in _sys.path:
        _sys.path.insert(0, here)
    try:
        import ui  # noqa: PLC0415

        return ui.is_yes(answer)
    except Exception:
        # CHANGED (2026-10-15, reply style): the copy of ui.YES_WORDS
        # and of ui.yes_text. A test keeps them equal.
        text = " ".join(str(answer or "").lower().replace(",", " ")
                        .split()).rstrip(".!, ")
        return text in {
            "y", "ye", "yes", "yeas", "yess", "yesss", "ys", "yse", "yes'",
            "yea", "yeah", "yeh", "yep", "yup", "yah", "yuh",
            "sure", "ok", "okay", "yes please"}

MARK_START = "# >>> gld harmonization-readiness >>>"
MARK_END = "# <<< gld harmonization-readiness <<<"
# The folder, relative to the repo root, and the launcher that proves it is
# the right folder. A folder without its launcher is never added.
LAUNCHERS = (
    (Path("Codes") / "readiness", "harmonization-readiness"),
    (Path("wba"), "wba"),
)


def repo_root() -> Path:
    """The repo root, found from this file: Codes/readiness/shortcut.py."""
    return Path(__file__).resolve().parent.parent.parent


def launcher_dirs(root: Path | None = None) -> list[Path]:
    """The folders that hold a launcher, skipping any that does not."""
    base = Path(root) if root is not None else repo_root()
    found: list[Path] = []
    for relative, launcher in LAUNCHERS:
        folder = base / relative
        if (folder / launcher).is_file() or (folder / f"{launcher}.bat").is_file():
            found.append(folder)
    return found


def _normalise(entry: str) -> str:
    """One PATH entry, comparable with another.

    Quotes and a trailing separator are noise. ``%USERPROFILE%`` is expanded
    for the comparison only, so an entry already written with a variable is
    recognised, and never for the value written back.
    """
    text = os.path.expandvars(entry.strip().strip('"'))
    text = text.rstrip("\\/") or entry.strip()
    return os.path.normcase(os.path.normpath(text)) if text else ""


def split_path(value: str) -> list[str]:
    return [part for part in value.split(os.pathsep) if part.strip()]


def missing_from(value: str, folders: list[Path]) -> list[Path]:
    """The folders not already in ``value``."""
    present = {_normalise(part) for part in split_path(value)}
    return [f for f in folders if _normalise(str(f)) not in present]


def on_current_path(folders: list[Path]) -> list[Path]:
    """The folders this very shell can already find a command in."""
    value = os.environ.get("PATH", "")
    present = {_normalise(part) for part in split_path(value)}
    return [f for f in folders if _normalise(str(f)) in present]


def _backup_dir() -> Path:
    from gld_settings import config_path  # noqa: PLC0415

    return config_path().parent


def _write_backup(name: str, text: str) -> Path:
    folder = _backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = folder / f"{name}.{stamp}.txt"
    counter = 2
    while path.exists():
        path = folder / f"{name}.{stamp}.{counter}.txt"
        counter += 1
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------


def read_user_path() -> tuple[str, int]:
    """The USER PATH from the registry, with the type it is stored as."""
    import winreg  # noqa: PLC0415

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return "", winreg.REG_EXPAND_SZ
    if not isinstance(value, str):
        raise RuntimeError("the user PATH in the registry is not text")
    return value, kind


def write_user_path(value: str, kind: int) -> None:
    """Write the USER PATH back, keeping the type it had."""
    import winreg  # noqa: PLC0415

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "Path", 0, kind, value)


def announce_change() -> None:
    """Tell running programs the environment changed.

    Explorer and anything started from it pick the new PATH up. A terminal
    that is already open does not, which is why the caller says to open a
    new one. A failure here changes nothing that matters.
    """
    try:
        import ctypes  # noqa: PLC0415

        ctypes.windll.user32.SendMessageTimeoutW(
            0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, None)
    except Exception:
        pass


def _install_windows(folders: list[Path]) -> list[str]:
    value, kind = read_user_path()
    missing = missing_from(value, folders)
    if not missing:
        return ["Both folders were already on your PATH. Nothing changed."]
    backup = _write_backup("path_before_shortcut", value)
    # Split without filtering here. A blank entry is part of the value the
    # user has, and this function promises to remove nothing. The guard
    # matters: "".split(sep) is [""], which would add a leading separator to
    # an empty PATH.
    parts = (value.split(os.pathsep) if value else [])
    parts += [str(f) for f in missing]
    write_user_path(os.pathsep.join(parts), kind)
    announce_change()
    return [
        f"Added to your PATH: {', '.join(str(f) for f in missing)}",
        f"Your PATH before this is saved at {backup}",
        "Close this terminal and open a new one, then the short command works.",
    ] + _other_copy_warning(missing)


def _other_copy_warning(added: list[Path]) -> list[str]:
    """Say so when another copy of the repo already answers the short command.

    PATH is searched in order, so a folder added at the end never wins
    against one already there. Somebody with two clones would otherwise
    change nothing and be told it worked.
    """
    lines: list[str] = []
    for folder in added:
        for _, launcher in LAUNCHERS:
            if not (folder / launcher).is_file() and not (
                    folder / f"{launcher}.bat").is_file():
                continue
            for entry in split_path(os.environ.get("PATH", "")):
                other = Path(os.path.expandvars(entry.strip().strip('"')))
                if _normalise(str(other)) == _normalise(str(folder)):
                    continue
                if (other / launcher).is_file() or (
                        other / f"{launcher}.bat").is_file():
                    lines.append(
                        f"NOTE: {other} already holds a {launcher} and comes "
                        "first on your PATH, so that copy will answer the "
                        "short command, not this one.")
    return lines


# ---------------------------------------------------------------------------
# macOS and Linux
# ---------------------------------------------------------------------------


def profile_path() -> Path:
    """The shell profile PATH belongs in on this machine."""
    shell = os.environ.get("SHELL", "")
    if "zsh" in shell:
        home = os.environ.get("ZDOTDIR") or str(Path.home())
        return Path(home) / ".zshrc"
    if "bash" in shell:
        return _bash_profile_path()
    return Path.home() / ".profile"


def _bash_profile_path() -> Path:
    """The file a bash shell on this platform actually reads.

    A terminal on macOS starts bash as a LOGIN shell, which reads the first
    of .bash_profile, .bash_login and .profile that exists and never reads
    .bashrc. A terminal on Linux starts a non-login shell, which reads
    .bashrc. Appending to a file that is already there matters too: creating
    .bash_profile beside an existing .profile stops bash reading .profile at
    all, which would silently disable whatever the user kept in it.
    """
    home = Path.home()
    if sys.platform != "darwin":
        return home / ".bashrc"
    for name in (".bash_profile", ".bash_login", ".profile"):
        if (home / name).is_file():
            return home / name
    return home / ".bash_profile"


def shell_is_known() -> bool:
    """True when this module knows which file the user's shell reads.

    fish reads neither ~/.profile nor the ``export`` line written into it, so
    promising that the short command now works would be false.
    """
    shell = os.environ.get("SHELL", "")
    if "zsh" in shell or "bash" in shell:
        return True
    return not shell or Path(shell).name in ("sh", "dash", "ksh")


def _install_posix(folders: list[Path]) -> list[str]:
    path = profile_path()
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    # Two ways a folder is already handled: this shell can already find it,
    # or the profile names it. Checking only for our own marker would add a
    # second copy to a PATH somebody set up by hand.
    missing = [
        folder for folder in missing_from(os.environ.get("PATH", ""), folders)
        if str(folder) not in text
    ]
    if not missing:
        return [f"Both folders are already on your PATH, or already named in "
                f"{path}. Nothing changed."]
    if MARK_START in text:
        return [
            f"{path} already carries the block this setup writes, and it "
            f"does not name {', '.join(str(f) for f in missing)}.",
            "That happens when the repo moved, or when this is a second "
            "copy of it. Edit the block in that file by hand, or delete it "
            "and run --configure again.",
        ]
    folders = missing
    joined = ":".join(str(f) for f in folders)
    block = (f"\n{MARK_START}\n"
             f'export PATH="$PATH:{joined}"\n'
             f"{MARK_END}\n")
    lines: list[str] = []
    if text:
        backup = _write_backup(f"{path.name}_before_shortcut", text)
        lines.append(f"Your {path.name} before this is saved at {backup}")
    path.write_text(text + block, encoding="utf-8")
    lines.insert(0, f"Added a PATH line to {path}")
    if shell_is_known():
        lines.append("Open a new terminal, then the short command works.")
    else:
        shell = os.environ.get("SHELL", "") or "unknown"
        lines.append(f"Your shell is {shell}, which may not read {path} and "
                     "may not understand the line written there. Open a new "
                     "terminal and check the short command before relying "
                     "on it.")
    lines.extend(_other_copy_warning(folders))
    return lines


# ---------------------------------------------------------------------------
# what configure() calls
# ---------------------------------------------------------------------------


def status_lines(folders: list[Path]) -> list[str]:
    if not folders:
        return ["No launcher was found beside this file, so there is nothing "
                "to add. Run --configure from inside the repo."]
    ready = on_current_path(folders)
    if len(ready) == len(folders):
        return ["You can already type the short command from anywhere."]
    return []


def install(folders: list[Path] | None = None) -> list[str]:
    """Put the launcher folders on the user's PATH. Returns what to print."""
    folders = launcher_dirs() if folders is None else folders
    if not folders:
        return ["No launcher was found beside this file; nothing was changed."]
    try:
        if sys.platform.startswith("win"):
            return _install_windows(folders)
        return _install_posix(folders)
    except Exception as exc:
        return [
            f"Could not change your PATH: {type(exc).__name__}: {exc}",
            "Nothing was changed. You can still run the tools by typing the "
            "folder in front of the command.",
        ]


def offer(confirm=None) -> list[str]:
    """Ask whether to add the folders, and do it on a typed yes.

    ``confirm`` is resolved here rather than in the signature, so a default
    bound at import time cannot outlive a test that replaces input().
    """
    confirm = input if confirm is None else confirm
    folders = launcher_dirs()
    already = status_lines(folders)
    if already:
        return already
    print("\nRight now you have to type the folder in front of the command:")
    print(r"    Codes\readiness\harmonization-readiness.bat "
          '"C:\\path\\to\\GEO_2024_LFS"')
    print("Adding these two folders to your PATH lets you type just")
    print("    harmonization-readiness \"C:\\path\\to\\GEO_2024_LFS\"")
    print("from any folder. It adds two entries and removes nothing, and the "
          "old value is saved first.")
    for folder in folders:
        print(f"    {folder}")
    answer = confirm("Type yes to add them to your PATH: ")
    if not _is_yes(answer):
        return ["Left your PATH alone."]
    return install(folders)
