"""Read-only access to the pipeline's own code and documents.

The chat agent explains a report only as well as it knows the step that
wrote it. This module lets the agent read that step: the code under Codes,
the contracts under Environment Prepping, the wba agent, and the top-level
.md files (README, CHANGELOG, GLOSSARY and the rest). It never changes them.

Two tools:

  * read_pipeline_file(path, start_line, max_lines) gives the text of one
    file with line numbers and the total line count, so the agent can page.
    A folder path, or an empty path, lists what the tool can open there.
  * search_pipeline(text, glob) gives the files and the line numbers where
    a word, a name or a phrase appears, at most MAX_HITS hits.

Three rules shape every function:

  * ROOTED. The repository root is the folder that holds Codes. It comes
    from the location of this module. The survey and the model never set it.
  * REFUSED. The tools refuse a path outside the root, the runs/ mailbox,
    the gitignored run output folders such as Codes/docreview/out, hidden
    files and folders, compiled files, data files, binary files, and
    every file that holds a secret such as an API key or a token. Each
    refusal gives a short reason. A file that holds a secret is refused
    whole. It is not redacted, and the match is never printed.
  * READ-ONLY. Every file opens for reading only. Nothing here writes,
    renames or deletes, and no path from here goes to a writing tool.
"""
from __future__ import annotations

import fnmatch
import os
import re
import stat
from pathlib import Path

import household_guard
import row_values_guard
from short_paths import resolved as _plain_resolve

# The repository root is the folder that holds Codes. This file lives in
# Codes/readiness, so the root is two folders up. One spelling on both
# sides of every containment check: see short_paths.resolved.
CODES_DIR = _plain_resolve(Path(__file__)).parent.parent
REPO_ROOT = CODES_DIR.parent

# The folders the tools read. The top-level .md files are readable too.
AREAS = ("Codes", "Environment Prepping", "wba")
_AREAS_LOWER = {area.lower(): area for area in AREAS}

TEXT_EXTENSIONS = frozenset({
    ".py", ".md", ".txt", ".yaml", ".yml", ".json", ".do", ".ado", ".bat",
    ".ps1", ".sh", ".toml", ".cfg", ".ini",
})
# The formats the pipeline treats as data: survey_tools.DATA_EXTENSIONS and
# ensure_stata_inputs.DATA_EXTENSIONS, plus the other common data formats.
# .txt is in survey_tools' list, but here it is text, because the repository
# keeps prompts and requirements in .txt files and no data.
DATA_EXTENSIONS = frozenset({
    ".dta", ".sav", ".zsav", ".por", ".csv", ".tsv", ".tab", ".dat",
    ".xlsx", ".xlsm", ".xls", ".nesstar", ".parquet", ".feather",
    ".sas7bdat", ".xpt", ".rds", ".rdata", ".rda", ".sqlite", ".db",
    ".pkl", ".pickle", ".h5", ".hdf5",
})
COMPILED_EXTENSIONS = frozenset({
    ".pyc", ".pyo", ".pyd", ".so", ".dll", ".dylib", ".exe", ".class",
    ".o", ".obj",
})
KEY_EXTENSIONS = frozenset({".env", ".pem", ".key", ".p12", ".pfx", ".jks"})
KEY_NAME_PREFIXES = ("credentials", "secrets", "id_rsa", "id_dsa",
                     "id_ecdsa", "id_ed25519")

# Text shaped like an API key or a token. One match refuses the whole file.
# The kind is named in the refusal, and the matched text never is.
_SECRET_SHAPES = (
    ("a private key block",
     re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("an Anthropic or OpenAI API key",
     re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("a GitHub token",
     re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("an AWS access key",
     re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("a Google API key",
     re.compile(r"\bAIza[0-9A-Za-z_-]{30,}")),
    ("a Slack token",
     re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("a bearer token",
     re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}")),
    ("a Hugging Face token",
     re.compile(r"\bhf_[A-Za-z0-9]{20,}")),
    ("a JSON web token",
     re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    # A value of 20 or more characters that mixes letters and digits, given
    # to a name such as api_key, token, secret or password. The name can end
    # a longer name (HF_TOKEN, db_password). A variable name or a call
    # (os.environ["X"], {self._token}) has no such value, so code passes.
    ("an API key, a token or a password written as a value",
     re.compile(r"(?i)(?:api[_-]?key|subscription[_-]?key|secret[_-]?key|"
                r"client[_-]?secret|token|secret|password)"
                r"[\"']?\s*[:=]\s*"
                r"[\"']?(?=[A-Za-z0-9_+/=-]*[0-9])(?=[A-Za-z0-9_+/=-]*[A-Za-z])"
                r"[A-Za-z0-9_+/=-]{20,}")),
)

# The gitignored output folders inside the areas, as lowered parts. A tool
# run writes them from real surveys: Codes/docreview/out is the default
# --out of run_full.py and run_read_path.py. "*" matches one part at any
# depth below the prefix. Keep this list in step with the .gitignore files.
OUTPUT_FOLDERS = (
    ("codes", "docreview", "out"),
    ("codes", "summarized data", "*", "output"),
    ("codes", "summarized data", "*", "logs"),
)

# A path longer than this is refused before it reaches the file system.
MAX_PATH_CHARS = 1_000
MAX_FILE_BYTES = 2_000_000
DEFAULT_MAX_LINES = 200
MAX_LINES_PER_CALL = 500
MAX_LINE_CHARS = 2_000
MAX_HITS = 50
MAX_HIT_CHARS = 300
MAX_QUERY_CHARS = 200
MAX_LISTED = 200
# Room kept inside the text limit for the tags and the paging note.
_FRAME_CHARS = 600

_RUNS_REASON = ("runs/ is the remote-run mailbox. Its results come from real "
                "surveys, so this tool does not open it.")
_GIT_REASON = (".git is the repository's own store, not a document. This "
               "tool does not open it.")
_COMPILED_REASON = ("compiled files and __pycache__ are not source. Read the "
                    ".py file instead.")
_KEY_NAME_REASON = ("the name says it can hold a password or an API key "
                    "(.env, *.pem, *.key, credentials*, secrets* and the "
                    "like), so this tool does not open it.")
_OUTPUT_REASON = ("that folder holds run output, which comes from real "
                  "surveys (for example Codes/docreview/out), so this tool "
                  "does not open it.")
_AREA_REASON = ("this tool reads only Codes, Environment Prepping, wba and "
                "the .md files at the top of the repository.")


class Refused(Exception):
    """A path or a file the tools do not open. The message is the reason."""


# ---------------------------------------------------------------------------
# the rules
# ---------------------------------------------------------------------------


def _is_key_name(name: str) -> bool:
    lowered = name.lower().rstrip(" .")
    if lowered == ".env" or lowered.startswith(".env."):
        return True
    if Path(lowered).suffix in KEY_EXTENSIONS:
        return True
    return lowered.startswith(KEY_NAME_PREFIXES)


def _is_output_folder(lowered: list[str]) -> bool:
    """True if the lowered parts lie in or name a gitignored output folder."""
    for rule in OUTPUT_FOLDERS:
        fixed = [part for part in rule if part != "*"]
        if "*" not in rule:
            if lowered[:len(rule)] == list(rule):
                return True
            continue
        head = list(rule[:rule.index("*")])
        if lowered[:len(head)] == head and fixed[-1] in lowered[len(head):]:
            return True
    return False


def rule_refusal(parts: tuple[str, ...], is_dir: bool) -> str | None:
    """The reason the rules refuse this path relative to the root, or None.

    The rules look at names only. They never open a file.

    CHANGED (2026-10-03, household list): household-heads.csv is refused
    first, with household_guard.REFUSAL, wherever it is. The code-change
    tools read through these rules too. A file with another name whose
    first line is the header of the list is refused where it is read, in
    _load_text (guard round 2).
    """
    if not parts:
        return None
    if not is_dir and household_guard.named(parts[-1]):
        return household_guard.REFUSAL
    # CHANGED (2026-11-12, saved approved values): a file that holds row
    # values is refused by its folder, wherever the folder is.
    if not is_dir and row_values_guard.in_folder("/".join(parts)):
        return row_values_guard.REASON
    lowered = [part.lower() for part in parts]
    if lowered[0] == "runs":
        return _RUNS_REASON
    for part in parts:
        low = part.lower()
        if low == ".git":
            return _GIT_REASON
        if _is_key_name(part):
            return _KEY_NAME_REASON
        if part.startswith("."):
            return f"{part} is hidden. This tool does not open hidden files or folders."
        if low == "__pycache__":
            return _COMPILED_REASON
    if _is_output_folder(lowered):
        return _OUTPUT_REASON
    # "x.csv." and "x.csv " open as x.csv on Windows, so they count as .csv.
    suffix = "" if is_dir else Path(lowered[-1].rstrip(" .")).suffix
    if suffix in COMPILED_EXTENSIONS:
        return _COMPILED_REASON
    if suffix in DATA_EXTENSIONS:
        return (f"{suffix} is a data format. This tool reads code and "
                "documents, never data.")
    top_md = len(parts) == 1 and not is_dir and suffix == ".md"
    if lowered[0] not in _AREAS_LOWER and not top_md:
        return _AREA_REASON
    if suffix and suffix not in TEXT_EXTENSIONS:
        return (f"{suffix} is not a text type this tool reads. It reads "
                + ", ".join(sorted(TEXT_EXTENSIONS))
                + " and text files with no extension.")
    return None


def _root(root: Path | None) -> Path:
    return _plain_resolve(root if root is not None else REPO_ROOT)


def _requested_parts(raw: str) -> tuple[str, ...]:
    """The parts of a model-supplied path, or Refused."""
    text = str(raw if raw is not None else "").strip().replace("\\", "/")
    if "\x00" in text:
        raise Refused("the path holds a null character.")
    if len(text) > MAX_PATH_CHARS:
        raise Refused(f"the path is longer than {MAX_PATH_CHARS:,} characters.")
    if text.startswith(("/", "~")) or ":" in text:
        raise Refused("that is an absolute path. Give a path relative to the "
                      "repository root, for example Codes/readiness/README.md.")
    parts = tuple(part for part in text.split("/") if part not in ("", "."))
    if ".." in parts:
        raise Refused("the path climbs with '..'. Give a path relative to the "
                      "repository root, with no '..' in it.")
    return parts


def _locate(raw: str, root: Path) -> tuple[Path, tuple[str, ...]]:
    """The resolved path and its parts relative to the root, or Refused.

    The rules run on the path as asked and on the path it resolves to, so a
    link inside the repository cannot lead to runs/, .git, a data file or a
    key. A link that leaves the root is refused.
    """
    asked = _requested_parts(raw)
    try:
        target = _plain_resolve(root.joinpath(*asked))
    except (OSError, RuntimeError, ValueError) as exc:
        raise Refused(f"the path could not be resolved: {type(exc).__name__}.")
    if not target.is_relative_to(root):
        raise Refused("the path leaves the repository. A link that points "
                      "outside it is refused too.")
    real = target.relative_to(root).parts
    try:
        is_dir = target.is_dir()
    except OSError as exc:
        raise Refused(f"the path cannot be opened: {type(exc).__name__}.")
    for parts in (asked, real):
        reason = rule_refusal(parts, is_dir)
        if reason:
            raise Refused(reason)
    return target, real


def _secret_kind(text: str) -> tuple[str, int] | None:
    """The kind of key-shaped text in ``text`` and its line, never the text."""
    for kind, pattern in _SECRET_SHAPES:
        found = pattern.search(text)
        if found:
            return kind, text.count("\n", 0, found.start()) + 1
    return None


def _load_text(path: Path) -> str:
    """The text of one regular file, opened for reading only, or Refused."""
    try:
        info = path.stat()
    except OSError as exc:
        raise Refused(f"the file could not be read: {type(exc).__name__}.")
    if not stat.S_ISREG(info.st_mode):
        raise Refused("that is not a regular file.")
    if info.st_size > MAX_FILE_BYTES:
        raise Refused(f"the file holds {info.st_size:,} bytes, more than the "
                      f"{MAX_FILE_BYTES:,} this tool reads.")
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise Refused(f"the file could not be read: {type(exc).__name__}.")
    if len(data) > MAX_FILE_BYTES:
        raise Refused(f"the file holds more than the {MAX_FILE_BYTES:,} bytes "
                      "this tool reads.")
    if b"\x00" in data:
        raise Refused("the file is binary. This tool reads text only.")
    # CHANGED (2026-10-03, guard round 2): a file whose first line is the
    # header of the household list is refused, whatever its name. The check
    # reads no more bytes: it looks at the bytes read above.
    if household_guard.starts_with_header(data):
        raise Refused(household_guard.REFUSAL)
    # A copy of a values file with another name is refused by its first
    # line (2026-11-12). The check looks at the bytes read above.
    if row_values_guard.starts_with_record(data):
        raise Refused(row_values_guard.REASON)
    if not path.suffix:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise Refused("the file has no extension and is not UTF-8 text.")
    else:
        text = data.decode("utf-8-sig", errors="replace")
    found = _secret_kind(text)
    if found:
        kind, line = found
        raise Refused(f"the file holds text shaped like {kind} (line {line}). "
                      "This tool refuses the whole file and never shows the "
                      "text. Tell a person, so the secret is moved out of "
                      "the repository.")
    return text


def _rel_text(parts: tuple[str, ...]) -> str:
    return "/".join(parts)


def _tag_value(text: str) -> str:
    return text.replace('"', "'")


def _short(raw) -> str:
    """The asked path for a refusal, cut so a long path cannot fill it."""
    text = repr(str(raw if raw is not None else ""))
    return text if len(text) <= 200 else text[:200] + "...'"


def _cut(line: str, size: int) -> str:
    if len(line) <= size:
        return line
    return line[:size] + f" [line cut at {size} characters]"


# ---------------------------------------------------------------------------
# read_pipeline_file
# ---------------------------------------------------------------------------


def _whole(value, default: int, name: str) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise Refused(f"{name} must be a whole number, not {value!r}.")


def read_pipeline_file(path: str, start_line=1, max_lines=DEFAULT_MAX_LINES,
                       *, limit: int, root: Path | None = None) -> str:
    """One file of the pipeline repository, with line numbers, or a listing.

    ``limit`` is the caller's text limit. The answer never exceeds it.
    """
    base = _root(root)
    shown = _short(path)
    try:
        target, parts = _locate(path, base)
        try:
            is_dir = target.is_dir()
            exists = target.exists()
        except OSError as exc:
            raise Refused(f"the path cannot be opened: {type(exc).__name__}.")
        if is_dir:
            return _listing(target, parts, base, limit)
        if not exists:
            return (f"refused: there is no file {shown} in the repository. "
                    "Read its folder, or find the name with search_pipeline.")
        first = max(1, _whole(start_line, 1, "start_line"))
        count = min(max(1, _whole(max_lines, DEFAULT_MAX_LINES, "max_lines")),
                    MAX_LINES_PER_CALL)
        text = _load_text(target)
    except Refused as why:
        return f"refused: {shown}: {why}"
    rel = _rel_text(parts)
    lines = text.splitlines()
    total = len(lines)
    if total == 0:
        return f"{rel} is empty."
    if first > total:
        return (f"start_line {first} is past the end: {rel} has {total} "
                "lines.")
    width = len(str(total))
    budget = max(200, limit - _FRAME_CHARS)
    body: list[str] = []
    used = 0
    last = first - 1
    stopped_by_size = False
    for number in range(first, min(total, first + count - 1) + 1):
        row = f"{number:>{width}}| {_cut(lines[number - 1], MAX_LINE_CHARS)}"
        if body and used + len(row) + 1 > budget:
            stopped_by_size = True
            break
        if not body and len(row) > budget:
            row = row[:budget] + " [line cut at the text limit]"
        body.append(row)
        used += len(row) + 1
        last = number
    note = f"[lines {first}-{last} of {total}"
    if last < total:
        note += f"; read on with start_line={last + 1}"
    if stopped_by_size:
        note += "; this call stopped at the text limit"
    note += "]"
    header = (f'<pipeline_file path="{_tag_value(rel)}" lines="{first}-{last}" '
              f'total_lines="{total}">')
    return "\n".join([header, *body, "</pipeline_file>", note])


def _listing(folder: Path, parts: tuple[str, ...], root: Path,
             limit: int) -> str:
    """What the tools can open in one folder, one level deep."""
    rows: list[str] = []
    if not parts:
        for area in AREAS:
            if (root / area).is_dir() and not (root / area).is_symlink():
                rows.append(f"{area}/")
        for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if (child.suffix.lower() == ".md" and child.is_file()
                    and not child.is_symlink()
                    and rule_refusal((child.name,), False) is None):
                rows.append(child.name)
    else:
        for child in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if child.is_symlink():
                continue
            is_dir = child.is_dir()
            if rule_refusal(parts + (child.name,), is_dir) is not None:
                continue
            rel = _rel_text(parts + (child.name,))
            if is_dir:
                rows.append(f"{rel}/")
            elif child.is_file():
                rows.append(f"{rel}  ({child.stat().st_size:,} bytes)")
            if len(rows) >= MAX_LISTED:
                rows.append(f"... capped at {MAX_LISTED} entries")
                break
    name = _rel_text(parts) or "(the repository root)"
    text = "\n".join([f'<pipeline_folder path="{_tag_value(name)}">', *rows,
                      "</pipeline_folder>",
                      f"[{len(rows)} entries. Read a file by its path.]"])
    if len(text) > limit:
        text = text[:limit] + "\n[listing cut at the text limit]"
    return text


# ---------------------------------------------------------------------------
# search_pipeline
# ---------------------------------------------------------------------------


def _is_link(path: str) -> bool:
    is_junction = getattr(os.path, "isjunction", None)
    return os.path.islink(path) or bool(is_junction and is_junction(path))


def _walk(root: Path):
    """Every file the rules allow, as (relative text, parts, path), in order.

    Links are skipped, so a search never leaves the tree it walks.
    """
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if (child.suffix.lower() == ".md" and child.is_file()
                and not _is_link(str(child))
                and rule_refusal((child.name,), False) is None):
            yield child.name, (child.name,), child
    for area in AREAS:
        start = root / area
        if not start.is_dir() or _is_link(str(start)):
            continue
        for folder, dirnames, filenames in os.walk(start, followlinks=False):
            here = Path(folder)
            base_parts = here.relative_to(root).parts
            dirnames[:] = sorted(
                (name for name in dirnames
                 if not _is_link(os.path.join(folder, name))
                 and rule_refusal(base_parts + (name,), True) is None),
                key=str.lower)
            for name in sorted(filenames, key=str.lower):
                full = os.path.join(folder, name)
                if _is_link(full):
                    continue
                parts = base_parts + (name,)
                if rule_refusal(parts, False) is not None:
                    continue
                path = Path(full)
                if not _plain_resolve(path).is_relative_to(root):
                    continue
                yield _rel_text(parts), parts, path


def _glob_matcher(glob: str):
    pattern = str(glob or "").strip().replace("\\", "/").strip("/").lower()
    if pattern.startswith("./"):
        pattern = pattern[2:]
    if not pattern:
        return lambda rel: True
    if not any(ch in pattern for ch in "*?["):
        # A plain name is a folder or a file: everything under the folder,
        # or every file with that name.
        return lambda rel: (rel.lower() == pattern
                            or rel.lower().startswith(pattern + "/")
                            or rel.lower().rsplit("/", 1)[-1] == pattern)
    return lambda rel: (fnmatch.fnmatchcase(rel.lower(), pattern)
                        or fnmatch.fnmatchcase(rel.lower().rsplit("/", 1)[-1],
                                               pattern))


def search_pipeline(text: str, glob: str = "", *, limit: int,
                    root: Path | None = None) -> str:
    """Where a word, a name or a phrase appears in the pipeline repository.

    The match ignores case. The answer lists at most MAX_HITS hits, each
    with its line, and says how many more there are. A file that holds a
    secret is not searched, and the answer names it without any of
    its text. The search text is not repeated in the answer.
    """
    needle = str(text if text is not None else "").strip()
    if not needle:
        return "refused: give a word, a name or a phrase to search for."
    if len(needle) > MAX_QUERY_CHARS:
        return (f"refused: the search text is longer than {MAX_QUERY_CHARS} "
                "characters. Search for a shorter phrase.")
    if "\n" in needle or "\r" in needle:
        return ("refused: the search looks at one line at a time. Search for "
                "a phrase on one line.")
    base = _root(root)
    wanted = needle.casefold()
    matches = _glob_matcher(glob)
    hits: list[str] = []
    total = 0
    files_hit = 0
    with_keys: list[str] = []
    for rel, _parts, path in _walk(base):
        if not matches(rel):
            continue
        try:
            body = _load_text(path)
        except Refused as why:
            if "shaped like" in str(why):
                with_keys.append(rel)
            continue
        found_here = False
        for number, line in enumerate(body.splitlines(), start=1):
            if wanted in line.casefold():
                total += 1
                found_here = True
                if len(hits) < MAX_HITS:
                    hits.append(f"{rel}:{number}: "
                                + _cut(line.strip(), MAX_HIT_CHARS))
        files_hit += found_here
    notes: list[str] = []
    budget = max(200, limit - _FRAME_CHARS)
    shown: list[str] = []
    used = 0
    for row in hits:
        if used + len(row) + 1 > budget:
            break
        shown.append(row)
        used += len(row) + 1
    if total == 0:
        answer = ["No file the tool reads holds that text"
                  + (" under that glob." if str(glob or "").strip() else ".")]
    else:
        answer = [f'<pipeline_search hits="{total}" files="{files_hit}">',
                  *shown, "</pipeline_search>"]
        if len(shown) < total:
            notes.append(f"[showing {len(shown)} of {total} hits; narrow the "
                         "search with glob, for example "
                         "glob=\"Codes/readiness/*.py\"]")
    if with_keys:
        listed = ", ".join(with_keys[:10])
        more = f" and {len(with_keys) - 10} more" if len(with_keys) > 10 else ""
        notes.append(f"[not searched: {len(with_keys)} file(s) that hold text "
                     f"shaped like an API key or a token: {listed}{more}]")
    return "\n".join(answer + notes)


# ---------------------------------------------------------------------------
# the schemas
# ---------------------------------------------------------------------------

TOOL_NAMES = ("read_pipeline_file", "search_pipeline")


def tool_schemas() -> list[dict]:
    """The two tools in the chat's provider-neutral schema shape."""
    return [
        {
            "name": "read_pipeline_file",
            "description": (
                "Read one file of the pipeline's own repository: its code, "
                "its prompts and its documents, with line numbers and the "
                "total line count. Use it to explain what a step does and "
                "why, and quote the file and the line. The path is relative "
                "to the repository root, for example README.md, GLOSSARY.md, "
                "CHANGELOG.md or Codes/readiness/README.md. A folder path, "
                "or an empty path, lists what the tool can open there. It "
                "reads Codes, Environment Prepping, wba and the top-level "
                ".md files. It refuses runs/, run output folders such as "
                "Codes/docreview/out, hidden folders, compiled "
                "files, data files, binary files and any file that holds a "
                "secret such as an API key or a token. Read-only and free. "
                "It never changes a file."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "the file or the folder, "
                                            "relative to the repository "
                                            "root"},
                    "start_line": {"type": "integer",
                                   "description": "the first line to show; "
                                                  "default 1"},
                    "max_lines": {"type": "integer",
                                  "description": "how many lines to show; "
                                                 f"default {DEFAULT_MAX_LINES}, "
                                                 f"max {MAX_LINES_PER_CALL}"},
                },
                "required": ["path"],
            },
        },
        {
            "name": "search_pipeline",
            "description": (
                "Find where a word, a name or a phrase appears in the "
                "pipeline's own repository: each file and line number, with "
                "the line. The match ignores case. At most "
                f"{MAX_HITS} hits come back, with a note when there are "
                "more. glob narrows the files, for example *.md, "
                "Codes/readiness/*.py or Codes/assembly. It searches the "
                "same files read_pipeline_file reads. Read-only and free."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string",
                             "description": "the word, name or phrase, on "
                                            "one line"},
                    "glob": {"type": "string",
                             "description": "optional: a file pattern or a "
                                            "folder, relative to the "
                                            "repository root; * also "
                                            "matches across folders"},
                },
                "required": ["text"],
            },
        },
    ]
