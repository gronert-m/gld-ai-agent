"""The saved values of the approved result columns, one file for each variable.

Added (2026-11-12, saved approved values). The export computed every
approved result again (the replay), in the draft step and one more time in
the Stata check. On a large survey that was most of the time of the export.
Owner, 2026-11-12, about the skip of the replay of an unchanged variable:
"Yes, i tink #1 is an important thing to do". The first build stopped at the
rule of spec R5 (approved_columns.py): "No row value goes to disk." The
owner then got four choices and answered "C": "At approval, code saves the
values of the variable in the Work folder. The export loads them and
computes nothing for an unchanged variable." So the owner changed rule R5
for this one purpose.

The file is Work/harmonization/approved-values/<variable>.jsonl. It stays on
the computer, next to assembled.dta, which holds all the raw data already.
No code sends it to a model, to a log upload or to the mailbox results, and
no record, log or screen line holds a value of it.

No model tool returns the content of a file of this folder. The file is a
text file outside a Data folder, so the data rule of inspect_file did not
gate it. Codes/readiness/row_values_guard.py is the one rule for the tools
(holds_row_values): it knows a values file by the folder and by its first
line. A test keeps FOLDER the same in the two modules.

A values file goes when its approval goes. forget() and forget_variable()
remove the file of a variable when the person sets the card to missing or
skips it. A fresh run deletes nothing, so set_aside() moves the files of
the variables that it sets aside to the archive folder of that run, with
the cards of their approvals. save() removes a temporary file that an
earlier write left.

The file has three lines of JSON:

1. The record: the variable, the attempt, the approval identity (with the
   result_revision), the fingerprint of the code that computes results, the
   other inputs of the computation, the row count and the SHA-256 of lines
   2 and 3.
2. The kind of each value, so that each value comes back exactly: the
   Python or numpy type, the kind of a missing value and the text of a
   blank string.
3. The values, as the JSON list that gives the result_revision
   (proposal_executor._result_revision). So one SHA-256 of this line tells
   that the values are the approved result.

JSON is in the standard library, it keeps a number and a text exactly, and a
column of 200,000 rows loads in some hundredths of a second. A typed format
(parquet, npy) cannot hold one column with numbers, text and missing values
of different types together.

A file that does not load, or that does not agree with the approval of
today, is never an error. The caller computes the variable again, as before
this change.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import file_retry  # noqa: E402
import proposal_executor  # noqa: E402
import run_common  # noqa: E402

FOLDER = "approved-values"
SUFFIX = ".jsonl"
SCHEMA_VERSION = "1.0"
# A temporary file of the folder that is older than this is a file of a
# write that stopped. save() removes it. A write of today is much shorter.
OLD_TEMPORARY_SECONDS = 3600
# The dim line of a write that failed. The run and the export go on.
NOT_SAVED = ("The values of {variable} were not saved ({reason}). The next "
             "export computes them again.")
# The dim line of the draft step.
USED = "{count} used saved values"
COMPUTED = "{count} computed again"

_NUMPY_FLOATS = ("float16", "float32", "float64")
_NUMPY_NAMES = (*_NUMPY_FLOATS, "int8", "int16", "int32", "int64",
                "uint8", "uint16", "uint32", "uint64", "str_")
_TYPES: dict[type, str] = {type(None): "none", bool: "bool", int: "int",
                           float: "float", str: "str"}
_TYPES.update({getattr(np, name): "np." + name for name in _NUMPY_NAMES})
_FLOATS = frozenset({"float", *("np." + name for name in _NUMPY_FLOATS)})
_TEXTS = frozenset({"str", "np.str_"})
_INTEGERS = frozenset({"int", *("np." + name for name in _NUMPY_NAMES
                                if "int" in name)})
_PANDAS_MISSING = {"NAType": "pd.NA", "NaTType": "pd.NaT"}


class _NotExact(Exception):
    """The column holds a value that the file cannot keep exactly."""


def count_line(used: int, computed: int) -> str:
    """The dim line of the draft step: how many variables used their saved
    values and how many were computed again."""
    def variables(count: int) -> str:
        return f"{count} variable" if count == 1 else f"{count} variables"
    return (f"Approved results: {USED.format(count=variables(used))}, "
            f"{COMPUTED.format(count=variables(computed))}.")


# ---------------------------------------------------------------------------
# the fingerprint of the code that computes results
# ---------------------------------------------------------------------------

_code: str | None = None


def _code_files(repo: Path) -> list[Path]:
    """The files that decide a result: the Python files of the executor and
    of the folders that it imports, the do-file template, the schemas of the
    records and of the payload, and the GLD schema."""
    codes = repo / "Codes"
    schema = repo / "Environment Prepping" / "GLD Schema"
    found = [path for folder in ("harmonization", "readiness", "varprofile", "assembly")
             for path in (codes / folder).glob("*.py")]
    found += [path for folder in ("templates", "schemas", "payload_schemas")
              for path in (codes / "harmonization" / folder).glob("*")
              if path.is_file()]
    for folder in (schema, schema / "contract schema", schema / "output schema"):
        found += [path for path in folder.glob("*")
                  if path.is_file() and path.suffix in {".json", ".csv"}]
    return sorted(found)


def _fingerprint(repo: Path) -> str:
    """The fingerprint of the code of the tree ``repo``."""
    digest = hashlib.sha256()
    release = repo / "release.json"
    if release.is_file():
        digest.update(b"release\0" + release.read_bytes())
    else:
        for path in _code_files(repo):
            digest.update(path.relative_to(repo).as_posix().encode("utf-8") + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    # The import is here, so the fingerprint is the same before and after
    # the first read of assembled.dta in a process.
    try:
        import pandas  # noqa: PLC0415
    except ImportError:
        pandas = None
    digest.update(json.dumps([list(sys.version_info[:3]), np.__version__,
                              getattr(pandas, "__version__", "")]).encode("utf-8"))
    return digest.hexdigest()


def code_fingerprint() -> str:
    """The fingerprint of the code that computes results, read one time for
    each process.

    An installed release has release.json, which lists the SHA-256 of every
    file of the release, so its bytes are the fingerprint. A checkout has no
    release.json, so the fingerprint comes from the files of _code_files.
    The versions of Python, numpy and pandas are in it too, because they
    take part in the computation. A new release or a changed file gives a
    new fingerprint, and then every variable is computed again one time."""
    global _code
    if _code is None:
        _code = _fingerprint(HERE.parents[1])
    return _code


# ---------------------------------------------------------------------------
# one column to bytes and back
# ---------------------------------------------------------------------------

def _kind(value: Any, plain: Any) -> str:
    """The kind of one value. ``plain`` is its JSON form
    (proposal_executor._json_scalar): a missing value is None there, and a
    number with no decimals is an integer. The kind keeps what that form
    loses."""
    name = _TYPES.get(type(value))
    if name is None:
        kind = type(value)
        if kind.__module__.startswith("pandas.") and kind.__name__ in _PANDAS_MISSING:
            return _PANDAS_MISSING[kind.__name__]
        raise _NotExact
    if plain is None and value is not None:
        if name in _TEXTS:
            return name + "=" + str(value)
        if name in _FLOATS and value != value:
            return name + ":nan"
        raise _NotExact
    if name in _FLOATS:
        return name + ":-0" if plain == 0 and math.copysign(1.0, value) < 0 else name
    if name in _INTEGERS and plain != value:
        # The JSON form of the result goes through a float, so an integer
        # above 2**53 can lose its last digits there. The kind keeps them.
        return name + "=" + str(int(value))
    return name


def _type(name: str) -> Callable[[Any], Any]:
    if name in {"int", "float", "str"}:
        return {"int": int, "float": float, "str": str}[name]
    if name.startswith("np.") and name[3:] in _NUMPY_NAMES:
        return getattr(np, name[3:])
    raise ValueError(name)


def _maker(kind: str) -> Callable[[Any], Any] | None:
    """The function that gives the value of one kind from its JSON form, or
    None when the JSON form is the value."""
    if kind in {"none", "bool", "int", "str"}:
        return None
    if kind in _PANDAS_MISSING.values():
        import pandas  # noqa: PLC0415 - only a column with a pandas missing value

        fixed = pandas.NA if kind == "pd.NA" else pandas.NaT
    elif "=" in kind:
        # A blank text or a large integer: the kind holds the value.
        name, _mark, text = kind.partition("=")
        if name not in _TEXTS and name not in _INTEGERS:
            raise ValueError(kind)
        fixed = _type(name)(text if name in _TEXTS else int(text))
    elif ":" in kind:
        name, _mark, mark = kind.partition(":")
        if name not in _FLOATS or mark not in {"nan", "-0"}:
            raise ValueError(kind)
        fixed = _type(name)("nan" if mark == "nan" else -0.0)
    else:
        return _type(kind)
    return lambda _plain: fixed


def _encode(values: Sequence[Any], variable: str) -> tuple[bytes, bytes]:
    """(the line of the kinds, the line of the values) of one column."""
    scalar = proposal_executor._json_scalar
    kinds: dict[str, int] = {}
    rows: list[int] = []
    plain: list[Any] = []
    for value in values:
        form = scalar(value, variable)
        rows.append(kinds.setdefault(_kind(value, form), len(kinds)))
        plain.append(form)
    first = json.dumps({"kinds": list(kinds), "rows": rows if len(kinds) > 1 else None},
                       separators=(",", ":")).encode("ascii")
    second = json.dumps(plain, ensure_ascii=False, allow_nan=False,
                        separators=(",", ":")).encode("utf-8")
    return first, second


def _decode(first: bytes, second: bytes) -> list[Any]:
    """The column of the two lines of _encode, each value exactly."""
    kinds = json.loads(first)
    plain = json.loads(second)
    makers = [_maker(kind) for kind in kinds["kinds"]]
    rows = kinds["rows"]
    if not isinstance(plain, list):
        raise ValueError("values")
    if rows is None:
        if len(makers) > 1 or (plain and not makers):
            raise ValueError("kinds")
        make = makers[0] if makers else None
        return plain if make is None else [make(value) for value in plain]
    if len(rows) != len(plain) or (rows and min(rows) < 0):
        raise ValueError("rows")
    return [value if makers[row] is None else makers[row](value)
            for row, value in zip(rows, plain)]


def _revision(second: bytes, variable: str) -> str:
    """The result_revision of the values line. The bytes are those that
    proposal_executor._result_revision reads value by value."""
    digest = hashlib.sha256()
    digest.update(b'{"values":' + second + b',"variable":'
                  + json.dumps(variable).encode("utf-8") + b"}")
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# the file of one variable
# ---------------------------------------------------------------------------

def path_of(survey: Path, variable: str) -> Path:
    return run_common._harmonization_root(Path(survey)) / FOLDER / (variable + SUFFIX)


def _record(survey: Path, variable: str, attempt: Path, identity: Mapping[str, Any],
            inputs: Mapping[str, Any]) -> dict[str, Any]:
    """The record of the approval of today, without the parts of the file
    (the row count and the SHA-256 of the lines)."""
    root = run_common._harmonization_root(Path(survey))
    return {
        "schema_version": SCHEMA_VERSION,
        "variable": variable,
        "attempt": Path(attempt).absolute().relative_to(root.absolute()).as_posix(),
        "identity": dict(identity),
        "result_revision": identity.get("result_revision"),
        "code": code_fingerprint(),
        "inputs": json.loads(json.dumps(inputs, sort_keys=True)),
    }


def inputs(pins: Mapping[str, Any], household_period: Sequence[Any] = ()) -> dict[str, Any]:
    """The inputs of one computation for save() and load(): the result
    revision of each approved input, and the time parts of a rotation panel
    (code_built.household_period_for)."""
    return {"pins": dict(pins),
            "household_period": [list(part) for part in household_period]}


def _same(found: Any, wanted: Mapping[str, Any]) -> bool:
    return isinstance(found, dict) \
        and {key: found.get(key) for key in wanted} == dict(wanted)


def save(survey: Path, variable: str, attempt: Path, values: Sequence[Any],
         identity: Mapping[str, Any], inputs: Mapping[str, Any], *,
         rewrite: bool = True) -> str:
    """Write the approved values of one variable. A file of an earlier
    approval is replaced.

    ``inputs`` holds what the computation read apart from the raw data, the
    payload and the proposal: the pins of the approved inputs and the time
    parts of a rotation panel. ``rewrite`` False leaves a file whose record
    is the record of this approval as it is, so a resume does not write
    every file again.

    It returns "" or the dim line of a write that failed. It never raises
    for a file or a value: a column that the file cannot keep exactly gets
    no file, and the export computes that variable again."""
    target: Path | None = None
    temporary = ""
    try:
        root = run_common._harmonization_root(Path(survey))
        target = path_of(survey, variable)
        run_common._reject_link_components(target, root)
        record = _record(survey, variable, attempt, identity, inputs)
        if not rewrite and target.is_file():
            with target.open("rb") as stream:
                head = stream.readline()
            try:
                if _same(json.loads(head), record):
                    return ""
            except ValueError:
                pass
        first, second = _encode(values, variable)
        if _revision(second, variable) != identity.get("result_revision"):
            return ""
        record["rows"] = len(values)
        record["body_sha256"] = hashlib.sha256(first + b"\n" + second).hexdigest()
        head = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")
        target.parent.mkdir(parents=True, exist_ok=True)
        _remove_old_temporary(target.parent)
        descriptor, temporary = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(head + b"\n" + first + b"\n" + second + b"\n")
        file_retry.replace(temporary, target)
        return ""
    except (OSError, run_common.RunError) as error:
        reason = type(error).__name__
    except (_NotExact, proposal_executor.ProposalExecutionError, TypeError,
            ValueError, ArithmeticError, LookupError, AttributeError):
        # The column holds a value that the file cannot keep exactly.
        reason = ""
    if temporary:
        try:
            file_retry.remove(temporary)
        except OSError:
            pass
    return NOT_SAVED.format(variable=variable, reason=reason) if reason else ""


def _remove_old_temporary(folder: Path) -> None:
    """Remove the temporary files that an earlier write left in the folder.

    A write that the system stops leaves ".<variable>.jsonl.<letters>.tmp",
    and it can hold values. Only a file older than OLD_TEMPORARY_SECONDS
    goes, so a write of another process that runs now keeps its file."""
    try:
        limit = time.time() - OLD_TEMPORARY_SECONDS
        for path in folder.glob(".*" + SUFFIX + ".*.tmp"):
            if path.is_file() and not path.is_symlink() \
                    and path.stat().st_mtime < limit:
                file_retry.remove(path)
    except OSError:
        pass


def forget(attempt: Path | str) -> None:
    """Remove the values file of the variable of one attempt.

    The caller saved a decision with no result on this attempt: the person
    set the card to missing or skipped it. The values of the approval of
    before then have no use, so they do not stay on the disk. The attempt is
    Work/harmonization/variables/<variable>/attempts/<id>. Another path
    does nothing. A file that does not go is no error: load() gives it to no
    export, because its record names another approval."""
    try:
        root = Path(attempt).absolute()
        if len(root.parents) < 4 or root.parents[2].name != "variables":
            return
        target = root.parents[3] / FOLDER / (root.parents[1].name + SUFFIX)
        if target.is_file() and not target.is_symlink():
            file_retry.remove(target)
    except (OSError, ValueError):
        pass


def forget_variable(survey: Path, variable: str) -> None:
    """Remove the values file of one variable of the survey, as forget()
    does. An automatic card calls it, because its record folder has another
    place than the attempt of a model card."""
    try:
        target = path_of(survey, variable)
        if target.is_file() and not target.is_symlink():
            file_retry.remove(target)
    except (OSError, ValueError, run_common.RunError):
        pass


def set_aside(work: Path | str, archive: Path | str,
              variables: Sequence[str] | None = None) -> None:
    """Move the values files of a run that starts again to its archive.

    ``work`` is Work/harmonization and ``archive`` is the archive folder of
    the fresh run. The files go to <archive>/approved-values, so the folder
    of the run holds no values of an approval that moved away, and a move of
    the archive back gives the run its values again. The fresh run deletes
    nothing, and this function deletes nothing. ``variables`` None moves
    every file of the folder, also a temporary file. A list moves the files
    of these variables. A file that does not move stays, and that is no
    error: load() gives it to no export. The tool guard knows the files in
    the archive too, by the name of the folder."""
    try:
        folder = Path(work) / FOLDER
        target = Path(archive) / FOLDER
        if folder.is_symlink() or not folder.is_dir() or target.is_symlink():
            return
        found = sorted(folder.iterdir()) if variables is None \
            else [folder / (name + SUFFIX) for name in variables]
        for path in found:
            if path.is_file() and not path.is_symlink():
                target.mkdir(parents=True, exist_ok=True)
                file_retry.rename(path, target / path.name)
    except OSError:
        pass


def load(survey: Path, variable: str, attempt: Path, identity: Mapping[str, Any],
         inputs: Mapping[str, Any]) -> list[Any] | None:
    """The saved values of one variable, or None when they are not the
    result of this approval with the inputs and the code of today.

    The values come back only when all of these hold:

    - The file loads.
    - Its record names this attempt and this approval identity. The
      identity holds assembled.dta and the payload.
    - Its record names these inputs and the code of today.
    - Its lines have the SHA-256 of the record.
    - The values line gives the result_revision of the approval.

    Any other case gives None, with no message and no error."""
    try:
        target = path_of(survey, variable)
        run_common._reject_link_components(
            target, run_common._harmonization_root(Path(survey)))
        if not target.is_file():
            return None
        head, first, second = target.read_bytes().split(b"\n")[:3]
        record = json.loads(head)
        if not _same(record, _record(survey, variable, attempt, identity, inputs)):
            return None
        if record.get("body_sha256") != hashlib.sha256(first + b"\n" + second).hexdigest():
            return None
        if _revision(second, variable) != identity.get("result_revision"):
            return None
        values = _decode(first, second)
        return values if len(values) == record.get("rows") else None
    except (OSError, ValueError, TypeError, LookupError, AttributeError,
            ArithmeticError, run_common.RunError):
        return None
