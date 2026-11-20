"""Find which read of assembled.dta works with the installed GLD release.

    python read_check.py <survey folder> [--out <folder>]

The mailbox command read-check runs this file (watch_and_run.py). The
watcher gives the survey folder and an --out folder inside the result.

The command finds the newest installed release under %LOCALAPPDATA%\\GLD
and the assembled.dta of the survey with the finders of calc_check.py. It
reads the file in place and makes no copy. Each step runs in its own
worker with the Python of the release: python -B read_check.py --worker
<spec.json>, with stdin DEVNULL. The steps:

raw  a check of the header text from the raw bytes, with the standard
     library only. It never reads the data section.
1    pyreadstat.read_dta(path, metadataonly=True), default encoding.
2    the same with encoding="latin1", then with encoding="cp1252". The
     latin1 worker also makes the second list of the bad text.
3    pyreadstat.read_dta of the 3 columns with apply_value_formats=False,
     with the default encoding (the read of calc_child.load), then latin1,
     then cp1252.
4    pandas.read_stata of the 3 columns, then with
     convert_categoricals=False.
5a   python_profiles.read_dta of the release, the read of count_where and
     cross_tabulate (run_common._load_columns). It reads all columns.
5b   the same two pyreadstat calls as 5a, on the 3 columns.
6    pyreadstat.read_dta of all columns, only if read 3 with the default
     encoding failed.

The limits: a worker gets READ_LIMIT_SECONDS (300 s). After that the
parent ends the worker and goes on. After TOTAL_LIMIT_SECONDS (20 minutes)
each later step is skipped. A failed or stopped step does not stop the
next step.

The output holds only statuses, times, row and column counts, versions,
exception types, the parts of a Unicode error (codec, byte, position,
reason), code places (file name, line, function), variable names, part
names, counts and byte values in hex. The parent keeps only the keys of
an allowed list from each worker line, so no label text, no value label
and no data value reaches the console or read_check.json.

Exit 0: the steps ran (a failed read is a result). Exit 1: no release, no
assembled.dta, a temporary folder that could not be deleted, or a fault
of the command.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import struct
import subprocess
import sys
import tempfile
import time
import traceback
import warnings
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
# The watcher starts this file without -B. This flag keeps the import of
# calc_check from writing a .pyc file into the mailbox checkout.
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import calc_check as check  # noqa: E402 - the finders and the worker runner

CHECK_VERSION = 1
TEMP_NAME = "gld-read-check"
JSON_NAME = "read_check.json"
READ_LIMIT_SECONDS = 300.0
TOTAL_LIMIT_SECONDS = 20 * 60.0
COLUMNS = check.COLUMNS
# The JSON holds at most MAX_PARTS bad parts. The console shows at most
# SHOWN_PARTS. A worker line holds at most BATCH parts.
MAX_PARTS = 5000
SHOWN_PARTS = 60
BATCH = 200
PART_NAMES = ("name", "variable label", "value labels")
# The steps in their order: (id, what, kind, options).
READS = (
    ("raw", "raw header check (standard library)", "raw", {}),
    ("1", "read 1: pyreadstat header only, default encoding", "meta", {}),
    ("2-latin1", "read 2: pyreadstat header only, latin1", "meta",
     {"encoding": "latin1", "second_list": True}),
    ("2-cp1252", "read 2: pyreadstat header only, cp1252", "meta",
     {"encoding": "cp1252"}),
    ("3", "read 3: pyreadstat 3 columns, default encoding", "columns", {}),
    ("3-latin1", "read 3: pyreadstat 3 columns, latin1", "columns",
     {"encoding": "latin1"}),
    ("3-cp1252", "read 3: pyreadstat 3 columns, cp1252", "columns",
     {"encoding": "cp1252"}),
    ("4", "read 4: pandas.read_stata 3 columns", "pandas", {}),
    ("4-no-categoricals",
     "read 4: pandas.read_stata 3 columns, convert_categoricals=False",
     "pandas", {"convert_categoricals": False}),
    ("5a", "read 5a: python_profiles.read_dta of the release, all columns",
     "profiles", {}),
    ("5b", "read 5b: the same two pyreadstat calls, 3 columns",
     "profiles_columns", {}),
    ("6", "read 6: pyreadstat all columns, default encoding", "all", {}),
)
READ_IDS = tuple(r[0] for r in READS)
# The reads of the header only. A failure there is always in the header.
HEADER_ONLY = ("1", "2-latin1", "2-cp1252")
# The frames of pyreadstat 1.3.3 that give the part of the file:
# (function, line) -> (stage, part).
PYREADSTAT_PARTS = {
    ("handle_metadata", 456): "data label",
    ("handle_variable", 513): "variable name",
    ("handle_variable", 547): "variable label",
    ("handle_variable", 556): "format",
    ("handle_value_label", 775): "value label",
    ("handle_note", 843): "note",
    ("convert_readstat_to_python_value", 334): "text value",
}
HEADER_FUNCTIONS = ("handle_metadata", "handle_variable",
                    "handle_value_label", "handle_note")
DATA_FUNCTIONS = ("convert_readstat_to_python_value",)
PARTS_VERSION = "1.3.3"


def temp_root() -> Path:
    """The temporary folder of the command: %TEMP%\\gld-read-check. It
    holds only the spec files of the workers."""
    return Path(tempfile.gettempdir()) / TEMP_NAME


# ---------------------------------------------------------------------------
# the allowed list of the worker lines
# ---------------------------------------------------------------------------

_HEX = re.compile(r"^0x[0-9A-F]{2}$")
_CODE_POINT = re.compile(r"^U\+[0-9A-F]{4,6}$")
_CODEC = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_REASON = re.compile(r"^[A-Za-z0-9 ()<>,.'_-]{1,80}$")
_PLAIN = re.compile(r"^[A-Za-z0-9 ,.:;()'_<>-]{1,200}$")
_ENCODING = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
# A variable name: a plain Stata name, or "#<number>" and the bytes of
# the name with each other byte as \xNN. "#<number>" alone is a variable
# whose name the raw check could not read.
_NAME = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]{0,127}"
                   r"|#\d{1,6}(?: (?:[A-Za-z0-9_]|\\x[0-9a-f]{2}){1,129})?)$")
_STATA_TYPE = re.compile(r"^(?:byte|int|long|float|double|strL|str\d{1,4}"
                         r"|unknown)$")
_READSTAT_TYPE = re.compile(r"^[a-z0-9]{1,12}$")
RAW_PARTS = ("header", "map", "variable_types", "varnames", "formats",
             "value_label_names", "variable_labels", "characteristics",
             "value_labels")


def _list_of(rule, most: int):
    def check_list(value):
        if not isinstance(value, list):
            return None
        kept = []
        for item in value[:most]:
            got = rule(item)
            if got is not None:
                kept.append(got)
        return kept
    return check_list


def _unicode(value):
    """The parts of a Unicode error. Each part has its own form."""
    if not isinstance(value, dict):
        return None
    rules = {"kind": check._choice(("decode", "encode", "translate")),
             "codec": check._text(_CODEC), "byte": check._text(_HEX),
             "code_point": check._text(_CODE_POINT),
             "start": check._integer, "end": check._integer,
             "reason": check._text(_REASON)}
    kept = {}
    for key, rule in rules.items():
        if key in value:
            got = rule(value[key])
            if got is not None:
                kept[key] = got
    return kept or None


def _types(rule):
    def check_types(value):
        if not isinstance(value, dict):
            return None
        kept = {name: rule(value[name]) for name in COLUMNS if name in value}
        return {k: v for k, v in kept.items() if v is not None}
    return check_types


def _part(value):
    """One bad part: [variable name, part, count, first bad byte]."""
    if not isinstance(value, list) or len(value) != 4:
        return None
    name, part, count, byte = value
    if not (isinstance(name, str) and _NAME.match(name)):
        return None
    if part not in PART_NAMES:
        return None
    if check._integer(count) is None or count < 1:
        return None
    if not (isinstance(byte, str) and _HEX.match(byte)):
        return None
    return [name, part, count, byte]


_COUNT = check._integer
_CALL = {"read": check._choice(READ_IDS), "seconds": check._number,
         "status": check._choice(("ok", "failed")),
         "rows": _COUNT, "columns": _COUNT,
         "error": check._text(check._TYPE), "unicode": _unicode,
         "message": check._text(_PLAIN),
         "places": _list_of(check._text(check._PLACE), 6),
         "warnings": _list_of(check._text(check._TYPE), 10),
         "columns_present": _COUNT}
_TRY = {"read": check._choice(READ_IDS),
        "encoding": check._text(_ENCODING),
        "status": check._choice(("ok", "failed")),
        "error": check._text(check._TYPE), "seconds": check._number}
_LIB = {"python": check._text(check._VERSION),
        "pyreadstat": check._text(check._VERSION),
        "pandas": check._text(check._VERSION),
        "numpy": check._text(check._VERSION),
        "seconds": check._number}
_META = {"file_encoding": check._text(_CODEC), "rows": _COUNT,
         "columns": _COUNT, "file_label_length": _COUNT,
         "types": _types(check._text(_READSTAT_TYPE))}
_RAW = {"release": _COUNT, "read_as": _COUNT, "older": check._flag,
        "byteorder": check._choice(("LSF", "MSF")), "K": _COUNT,
        "N": _COUNT, "data_label_bytes": _COUNT, "data_label_bad": _COUNT,
        "types": _types(check._text(_STATA_TYPE)),
        "formats_bad": _COUNT, "set_names_bad": _COUNT,
        "value_label_sets": _COUNT, "unused_sets": _COUNT,
        "unused_set_labels_bad": _COUNT, "characteristics": _COUNT,
        "notes_bad": _COUNT, "other_characteristics_bad": _COUNT,
        "unreadable": _list_of(check._choice(RAW_PARTS), len(RAW_PARTS))}
_PARTS = {"source": check._choice(("raw", "latin1")),
          "items": _list_of(_part, BATCH)}
_PARTS_TOTAL = {"source": check._choice(("raw", "latin1")),
                "total": _COUNT, "strings": _COUNT, "variables": _COUNT}
RC_EVENTS = {"rc_call": _CALL, "rc_try": _TRY, "rc_lib": _LIB,
             "rc_meta": _META, "rc_raw": _RAW, "rc_parts": _PARTS,
             "rc_parts_total": _PARTS_TOTAL}
# The parent of calc_check keeps only the event names of EVENT_KEYS, so
# the names of this command go into that list at import.
check.EVENT_KEYS.update(RC_EVENTS)


def clean_event(raw) -> dict | None:
    return check.clean_event(raw)


# ---------------------------------------------------------------------------
# the workers, as the parent sees them
# ---------------------------------------------------------------------------

def worker_popen(inner=subprocess.Popen):
    """A Popen for calc_check.run_worker that starts this file and not
    calc_check.py. The other arguments stay the same."""
    def popen(argv, **kwargs):
        argv = list(argv)
        argv[2] = str(HERE)
        return inner(argv, **kwargs)
    return popen


def run_one(python: str, spec: dict, temp: Path, limit: float, number: int,
            inner=subprocess.Popen) -> dict:
    return check.run_worker(python, spec, temp, limit, number,
                            popen=worker_popen(inner))


def unicode_message(error: str | None, parts: dict) -> str | None:
    """The message of a Unicode error, built again from its parts in the
    form of CPython."""
    if not parts:
        return None
    codec = parts.get("codec", "?")
    reason = parts.get("reason", "?")
    start, end = parts.get("start"), parts.get("end")
    kind = parts.get("kind")
    if not isinstance(start, int) or not isinstance(end, int):
        return f"'{codec}' codec: {reason}"
    if kind == "decode":
        if end == start + 1 and parts.get("byte"):
            return (f"'{codec}' codec can't decode byte "
                    f"{parts['byte'].lower()} in position {start}: {reason}")
        return (f"'{codec}' codec can't decode bytes in position "
                f"{start}-{end - 1}: {reason}")
    verb = "encode" if kind == "encode" else "translate"
    lead = f"'{codec}' codec can't {verb}" if kind == "encode" \
        else "can't translate"
    if end == start + 1 and parts.get("code_point"):
        point = int(parts["code_point"][2:], 16)
        shown = (f"'\\x{point:02x}'" if point <= 0xFF else
                 f"'\\u{point:04x}'" if point <= 0xFFFF else
                 f"'\\U{point:08x}'")
        return f"{lead} character {shown} in position {start}: {reason}"
    return (f"{lead} characters in position {start}-{end - 1}: {reason}")


def stage_of(read_id: str, places: list, pyreadstat_version: str | None,
             failed: bool) -> tuple:
    """(stage, part) of a failure. The stage is header, data or unknown.
    The part comes only with pyreadstat 1.3.3, whose lines are known."""
    if not failed:
        return None, None
    function, line = None, None
    if places:
        match = re.match(r"^.*, line (\d+) in ([\w.<>]+)$", places[-1])
        if match:
            line = int(match.group(1))
            function = match.group(2).rsplit(".", 1)[-1]
    part = None
    if pyreadstat_version == PARTS_VERSION:
        part = PYREADSTAT_PARTS.get((function, line))
    if read_id in HEADER_ONLY or function in HEADER_FUNCTIONS:
        return "header", part
    if function in DATA_FUNCTIONS:
        return "data", part
    return "unknown", part


def summarize(read: tuple, run: dict) -> dict:
    """The record of one step from its worker lines."""
    read_id, what, kind, _options = read
    events = run["events"]
    call = check._last(events, "rc_call")
    error = check._last(events, "error")
    lib = check._first(events, "rc_lib") or {}
    record: dict = {"read": read_id, "what": what, "kind": kind,
                    "worker_seconds": run["seconds"],
                    "worker_exit": run["exit"]}
    if lib:
        record["versions"] = {k: lib[k] for k in ("pyreadstat", "pandas",
                                                  "numpy") if k in lib}
        if "seconds" in lib:
            record["import_seconds"] = lib["seconds"]
    if call:
        for key in ("seconds", "rows", "columns", "places", "warnings",
                    "columns_present"):
            if key in call:
                record[key] = call[key]
        if call.get("status") == "failed":
            record["status"] = "failed"
            record["error_type"] = call.get("error")
            if call.get("unicode"):
                record["unicode"] = call["unicode"]
                record["message"] = unicode_message(call.get("error"),
                                                    call["unicode"])
            elif call.get("message"):
                record["message"] = call["message"]
        elif call.get("status") == "ok":
            record["status"] = "ok"
    tries = [{k: e[k] for k in ("encoding", "status", "error", "seconds")
              if k in e} for e in events if e["event"] == "rc_try"]
    if tries:
        record["tries"] = tries
    if kind == "raw" and check._first(events, "rc_raw"):
        record["status"] = "ok"
    if run["stopped"]:
        record["status"] = "stopped"
        record["note"] = f"stopped at {run['limit']:g} s"
    elif "status" not in record:
        record["status"] = "failed"
        record["error_type"] = (error or {}).get("type") or \
            run.get("stderr_type")
        record["note"] = "no read line" if not record["error_type"] \
            else "the worker failed before the read"
    if record["status"] == "failed" and call and \
            call.get("status") == "failed":
        stage, part = stage_of(read_id, record.get("places") or [],
                               (record.get("versions") or {}).get(
                                   "pyreadstat"), True)
        record["stage"] = stage
        if part:
            record["part"] = part
    return record


def skipped(read: tuple, why: str) -> dict:
    read_id, what, kind, _options = read
    return {"read": read_id, "what": what, "kind": kind,
            "status": "skipped", "note": why}


def collect_parts(events: list, source: str) -> dict | None:
    """The bad parts of one source from the worker lines, at most
    MAX_PARTS."""
    items: list = []
    total = None
    for event in events:
        if event.get("source") != source:
            continue
        if event["event"] == "rc_parts":
            room = MAX_PARTS - len(items)
            items.extend((event.get("items") or [])[:max(room, 0)])
        elif event["event"] == "rc_parts_total":
            total = event
    if total is None:
        return None
    return {"total": total.get("total"), "strings": total.get("strings"),
            "variables": total.get("variables"), "items": items}


# ---------------------------------------------------------------------------
# the lines and the tables
# ---------------------------------------------------------------------------

def read_line(record: dict) -> str:
    what, status = record["what"], record["status"]
    if status == "skipped":
        return f"{what}: skipped, {record.get('note')}"
    if status == "stopped":
        return f"{what}: {record.get('note')}"
    seconds = check.number(record.get("seconds"), 3)
    if status == "ok":
        parts = [f"ok in {seconds} s"]
        if isinstance(record.get("rows"), int):
            parts.append(f"{record['rows']:,} rows x "
                         f"{record.get('columns')} columns")
        if record.get("columns_present") is not None:
            parts.append(f"{record['columns_present']} of the 3 columns "
                         f"present")
        if record.get("tries"):
            parts.append("calls: " + ", ".join(
                f"{t.get('encoding')} {t.get('status')}"
                + (f" ({t['error']})" if t.get("error") else "")
                for t in record["tries"]))
        if record.get("warnings"):
            parts.append("warnings " + ", ".join(record["warnings"]))
        return f"{what}: " + "; ".join(parts)
    parts = [f"failed in {seconds} s" if record.get("seconds") is not None
             else "failed", record.get("error_type") or "?"]
    if record.get("message"):
        parts[-1] += f": {record['message']}"
    if record.get("note"):
        parts.append(record["note"])
    if record.get("stage"):
        parts.append(f"stage {record['stage']}"
                     + (f" ({record['part']})" if record.get("part") else ""))
    if record.get("places"):
        parts.append(f"at {record['places'][-1]}")
    if record.get("tries"):
        parts.append("calls: " + ", ".join(
            f"{t.get('encoding')} {t.get('status')}"
            + (f" ({t['error']})" if t.get("error") else "")
            for t in record["tries"]))
    return f"{what}: " + "; ".join(parts)


TABLE_HEAD = ["read", "status", "seconds", "worker", "rows x columns",
              "error", "stage"]


def table_row(record: dict) -> list:
    shape = ""
    if isinstance(record.get("rows"), int):
        shape = f"{record['rows']:,} x {record.get('columns')}"
    stage = record.get("stage") or ""
    if record.get("part"):
        stage += f" ({record['part']})"
    return [record["read"], record["status"],
            check.number(record.get("seconds"), 3),
            check.number(record.get("worker_seconds"), 2), shape,
            record.get("error_type") or (record.get("note") or ""
                                         if record["status"] != "ok"
                                         else ""),
            stage]


def count_text(value) -> str:
    """A count with a comma for each thousand, as in the read lines."""
    if isinstance(value, int) and not isinstance(value, bool):
        return f"{value:,}"
    return check.number(value, 0)


# The three text parts of the bad text list, and the raw parts that each
# one needs.
TEXT_PARTS = (("the names", ("varnames",)),
              ("the variable labels", ("variable_labels",)),
              ("the value labels", ("value_label_names", "value_labels")))


def text_parts_read(payload: dict) -> tuple | None:
    """(read, not read): the text parts that the raw check read and the
    parts that it did not read. None if the raw check gave no list."""
    if (payload.get("bad_text") or {}).get("raw") is None:
        return None
    raw = (payload.get("file") or {}).get("raw") or {}
    unreadable = set(raw.get("unreadable") or [])
    if raw.get("older") or raw.get("release") is None or \
            unreadable & {"header", "map"}:
        return (), tuple(name for name, _needs in TEXT_PARTS)
    read, missed = [], []
    for name, needs in TEXT_PARTS:
        (missed if unreadable & set(needs) else read).append(name)
    return tuple(read), tuple(missed)


def and_list(names) -> str:
    names = list(names)
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def file_lines(payload: dict) -> list:
    """The facts about the file, from the raw header and from a read that
    works."""
    lines = []
    raw = (payload.get("file") or {}).get("raw") or {}
    if raw.get("older"):
        lines.append(f"Stata format {raw.get('release')} (older than 117). "
                     f"The raw check reads only its release number.")
    elif raw.get("release") is not None:
        read_as = (f", read as {raw['read_as']}"
                   if raw.get("read_as") not in (None, raw.get("release"))
                   else "")
        lines.append(
            f"Stata format {raw['release']}{read_as} (byte order "
            f"{raw.get('byteorder')}), {raw.get('K')} variables, "
            f"{count_text(raw.get('N'))} rows, data label "
            f"{raw.get('data_label_bytes')} bytes (header).")
        if raw.get("types"):
            lines.append("Types of the 3 columns (header): " + ", ".join(
                f"{k} {v}" for k, v in raw["types"].items()) + ".")
    else:
        lines.append("The raw check could not read the release number.")
    if raw.get("unreadable"):
        lines.append("The raw check could not read these parts: "
                     + ", ".join(raw["unreadable"]) + ".")
    meta = (payload.get("file") or {}).get("pyreadstat")
    if meta:
        encoding = meta.get("file_encoding") or "none"
        lines.append(
            f"pyreadstat ({meta.get('from')}): file_encoding {encoding}, "
            f"{count_text(meta.get('rows'))} rows, "
            f"{meta.get('columns')} columns, file_label "
            f"{meta.get('file_label_length')} characters.")
        if meta.get("types"):
            lines.append("readstat types of the 3 columns: " + ", ".join(
                f"{k} {v}" for k, v in meta["types"].items()) + ".")
    else:
        lines.append("No header read of pyreadstat worked, so pyreadstat "
                     "gives no file facts.")
    return lines


def bad_text_lines(payload: dict) -> list:
    bad = payload.get("bad_text") or {}
    raw_list = bad.get("raw")
    raw = (payload.get("file") or {}).get("raw") or {}
    lines = []
    if raw.get("older"):
        return ["The raw check does not test an older format. It makes no "
                "statement about the names, the variable labels and the "
                "value labels."]
    found = text_parts_read(payload)
    if raw_list is None or found is None:
        lines.append("The raw check gave no list of bad text.")
    else:
        read, missed = found
        total = raw_list.get("total") or 0
        if read:
            scope = f" of {and_list(read)}" if missed else ""
            lines.append(f"{total} parts in "
                         f"{raw_list.get('variables') or 0} variables hold "
                         f"{raw_list.get('strings') or 0} strings that are "
                         f"not valid UTF-8 (raw bytes){scope}.")
        if missed:
            lines.append(f"The raw check did not read {and_list(missed)}. "
                         f"It makes no statement about them.")
        items = raw_list.get("items") or []
        if items:
            lines.append(check.ascii_table(
                ["variable", "part", "bad strings", "first bad byte"],
                [[str(x) for x in item] for item in items[:SHOWN_PARTS]]))
            if total > SHOWN_PARTS:
                lines.append(f"The console shows {SHOWN_PARTS} of {total}. "
                             f"The JSON holds up to {MAX_PARTS}.")
    if raw.get("release") is not None and not raw.get("older"):
        lines.append(
            f"Counts only: data label {raw.get('data_label_bad', '-')} bad; "
            f"formats {raw.get('formats_bad', '-')} bad; names of label "
            f"sets {raw.get('set_names_bad', '-')} bad; "
            f"{raw.get('value_label_sets', '-')} label sets, of which "
            f"{raw.get('unused_sets', '-')} no variable uses, with "
            f"{raw.get('unused_set_labels_bad', '-')} bad labels; "
            f"{raw.get('characteristics', '-')} characteristics, with "
            f"{raw.get('notes_bad', '-')} bad notes and "
            f"{raw.get('other_characteristics_bad', '-')} other bad ones.")
        if isinstance(raw.get("release"), int) and raw["release"] <= 117:
            lines.append("Format 117 and older store text as Latin-1, so "
                         "bytes that are not UTF-8 are correct there.")
    same = bad.get("same")
    if same is True:
        lines.append("The list from the latin1 read is the same.")
    elif same is False:
        lines.append("The list from the latin1 read is different: "
                     f"{(bad.get('latin1') or {}).get('total')} parts. "
                     "The JSON holds both lists.")
    else:
        lines.append("The latin1 read gave no list, so no second list.")
    return lines


def short_lines(payload: dict) -> list:
    reads = [r for r in payload["reads"] if r["read"] != "raw"]
    works = [r["read"] for r in reads if r["status"] == "ok"]
    fails = [f"{r['read']} ({r.get('error_type') or '?'}"
             + (f", {r['stage']}" if r.get("stage") else "")
             + (f", {r['part']}" if r.get("part") else "") + ")"
             for r in reads if r["status"] == "failed"]
    stopped = [r["read"] for r in reads if r["status"] == "stopped"]
    skipped_ = [r["read"] for r in reads if r["status"] == "skipped"]
    lines = [f"The reads that work: {', '.join(works) or 'none'}.",
             f"The reads that fail: {', '.join(fails) or 'none'}."]
    if stopped:
        lines.append(f"The reads stopped at the limit: {', '.join(stopped)}.")
    if skipped_:
        lines.append(f"The reads skipped: {', '.join(skipped_)}.")
    raw_list = (payload.get("bad_text") or {}).get("raw")
    found = text_parts_read(payload)
    if raw_list is None or found is None:
        lines.append("The raw check gave no list of bad text.")
    else:
        read, missed = found
        if raw_list.get("items"):
            names = []
            for name, part, _count, _byte in raw_list["items"]:
                entry = f"{name} {part}"
                if entry not in names:
                    names.append(entry)
            shown = names[:10]
            more = f" and {len(names) - 10} more" if len(names) > 10 else ""
            lines.append("The bad text is in: " + ", ".join(shown) + more
                         + ".")
        elif read:
            lines.append(f"The raw check found no bad text in "
                         f"{and_list(read)}.")
        if missed:
            lines.append(f"The raw check did not read {and_list(missed)}. "
                         f"It makes no statement about them.")
    raw = (payload.get("file") or {}).get("raw") or {}
    if raw.get("notes_bad"):
        lines.append(f"{raw['notes_bad']} notes of the file are not valid "
                     f"UTF-8.")
    if raw.get("data_label_bad"):
        lines.append("The data label is not valid UTF-8.")
    return lines


# ---------------------------------------------------------------------------
# read_check.json
# ---------------------------------------------------------------------------

def write_json(out: Path | None, payload: dict) -> None:
    """Write read_check.json into ``out`` with an atomic replace. An error
    of the file system goes to the caller."""
    if out is None:
        return
    out.mkdir(parents=True, exist_ok=True)
    scratch = out / (JSON_NAME + ".tmp")
    scratch.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    os.replace(scratch, out / JSON_NAME)


def _write_failed(out: Path, payload: dict, exc: OSError) -> int:
    count = payload.get("json_write_failures", 0) + 1
    payload["json_write_failures"] = count
    payload["json_write_error"] = type(exc).__name__
    try:
        (out / (JSON_NAME + ".tmp")).unlink()
    except OSError:
        pass
    return count


def save_json(out: Path | None, payload: dict) -> bool:
    """Write read_check.json after a step. A failed write does not stop
    the check. The next step writes the whole JSON again."""
    if out is None:
        return True
    try:
        write_json(out, payload)
        return True
    except OSError as exc:
        if _write_failed(out, payload, exc) == 1:
            check.say(f"{JSON_NAME} could not be written "
                      f"({type(exc).__name__}). The check goes on. The next "
                      f"step tries again.")
        return False


def save_json_last(out: Path, payload: dict) -> bool:
    """The last write, with calc_check.WRITE_TRIES tries."""
    for attempt in range(check.WRITE_TRIES):
        if attempt:
            time.sleep(check.WRITE_PAUSE_SECONDS * attempt)
        try:
            write_json(out, payload)
            return True
        except OSError as exc:
            _write_failed(out, payload, exc)
    check.say(f"{JSON_NAME} could not be written into {out} "
              f"({payload.get('json_write_error')}, {check.WRITE_TRIES} "
              f"tries). The console below shows the JSON.")
    return False


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------

def _spec(read: tuple, release: dict, dataset: Path) -> dict:
    read_id, _what, kind, options = read
    spec = {"kind": kind, "read": read_id, "dataset": str(dataset),
            "columns": COLUMNS, "tools": release["tools"],
            "varprofile": release["varprofile"]}
    spec.update(options)
    return spec


def _status_of(payload: dict, read_id: str) -> str | None:
    for record in payload["reads"]:
        if record["read"] == read_id:
            return record["status"]
    return None


def _note_facts(payload: dict, record: dict, run: dict) -> None:
    """Keep the facts and the bad parts that a worker sent."""
    events = run["events"]
    facts = payload["file"]
    raw = check._first(events, "rc_raw")
    if raw is not None and record["read"] == "raw":
        facts["raw"] = {k: v for k, v in raw.items()
                        if k not in ("event", "t", "at")}
        payload["bad_text"]["raw"] = collect_parts(events, "raw")
    meta = check._first(events, "rc_meta")
    if meta is not None and facts.get("pyreadstat") is None:
        facts["pyreadstat"] = {"from": record["read"], **{
            k: v for k, v in meta.items() if k not in ("event", "t", "at")}}
    if record["read"] == "2-latin1":
        payload["bad_text"]["latin1"] = collect_parts(events, "latin1")
    lib = check._first(events, "rc_lib") or {}
    for key in ("python", "pyreadstat", "pandas", "numpy"):
        if key in lib and key not in payload["versions"]:
            payload["versions"][key] = lib[key]


def run_reads(release: dict, dataset: Path, temp: Path, payload: dict,
              out: Path | None, began: float, read_limit: float,
              total_limit: float, reads: tuple = READS) -> None:
    for number_, read in enumerate(reads, start=1):
        read_id, what = read[0], read[1]
        if check.now() - began >= total_limit:
            record = skipped(read, f"the total limit of {total_limit:g} s")
            payload["total_limit_hit"] = True
        elif read_id == "6" and _status_of(payload, "3") != "failed":
            state = _status_of(payload, "3")
            record = skipped(read, "read 3 worked" if state == "ok" else
                             f"read 3 did not fail ({state or 'not run'})")
        else:
            check.say(f"start: {what}")
            run = run_one(release["python"], _spec(read, release, dataset),
                          temp, read_limit, number_)
            record = summarize(read, run)
            _note_facts(payload, record, run)
        payload["reads"].append(record)
        payload["seconds"] = round(check.now() - began, 3)
        check.say(read_line(record))
        save_json(out, payload)
    bad = payload["bad_text"]
    raw_list, latin1 = bad.get("raw"), bad.get("latin1")
    if raw_list is not None and latin1 is not None:
        bad["same"] = (raw_list["items"] == latin1["items"]
                       and raw_list["total"] == latin1["total"])


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("survey", nargs="?", help="the survey folder")
    parser.add_argument("--out", help=f"the folder for {JSON_NAME}")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv=None, *, read_limit: float = READ_LIMIT_SECONDS,
         total_limit: float = TOTAL_LIMIT_SECONDS,
         reads: tuple = READS) -> int:
    args = parse(argv)
    if args.worker:
        return worker_main(args.worker)
    if not args.survey:
        check.say("read-check: give the survey folder.")
        return 1
    began = check.now()
    survey = Path(args.survey)
    out = Path(args.out) if args.out else None
    temp = temp_root()
    payload: dict = {
        "command": "read-check", "version": CHECK_VERSION,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "machine": {"platform": platform.platform(),
                    "watcher_python": platform.python_version()},
        "limits": {"read_seconds": read_limit, "total_seconds": total_limit},
        "temp_folder": str(temp), "release": None, "dataset": None,
        "versions": {}, "reads": [], "file": {"raw": None,
                                              "pyreadstat": None},
        "bad_text": {"raw": None, "latin1": None, "same": None},
        "total_limit_hit": False, "seconds": None, "temp_deleted": None,
        "exit": None,
    }
    check.say(f"read-check {CHECK_VERSION}: which reads of assembled.dta "
              f"work. No data value, no label text and no value label is "
              f"shown.")
    code = 1
    try:
        if not check.delete_folder(temp):
            check.say(f"read-check stopped: a leftover temporary folder "
                      f"could not be deleted: {temp}")
        else:
            temp.mkdir(parents=True)
            code = _check(survey, out, temp, payload, began, read_limit,
                          total_limit, reads)
    except Exception as exc:  # noqa: BLE001 - a fault of the command
        payload["fault"] = type(exc).__name__
        check.say(f"read-check stopped: a fault of the command "
                  f"({type(exc).__name__}).")
        code = 1
    finally:
        deleted = check.delete_folder(temp)
        payload["temp_deleted"] = deleted
        if not deleted:
            check.say(f"The temporary folder could not be deleted: {temp}")
            code = 1
        else:
            check.say(f"The temporary folder is deleted: {temp}")
        payload["seconds"] = round(check.now() - began, 3)
        payload["exit"] = code
        saved = save_json_last(out, payload) if out is not None else False
    if out is not None and saved:
        check.say(f"The JSON is in {out / JSON_NAME}")
    elif out is not None or payload["reads"]:
        check.say("")
        check.say(f"{JSON_NAME}:")
        check.say(json.dumps(payload, indent=1))
    return code


def _check(survey: Path, out: Path | None, temp: Path, payload: dict,
           began: float, read_limit: float, total_limit: float,
           reads: tuple) -> int:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        check.say("read-check stopped: LOCALAPPDATA is not set, so there is "
                  "no installed release to find.")
        return 1
    found = check.find_release(Path(local) / "GLD")
    release = found["chosen"]
    payload["release"] = found
    for entry in found["candidates"]:
        state = ("complete" if entry["complete"]
                 else "missing " + ", ".join(entry["missing"]))
        check.say(f"release folder {entry['name']} "
                  f"(version {entry['version'] or '?'}): {state}")
    if release is None:
        check.say(f"read-check stopped: no installed release with calc.py, "
                  f"calc_child.py and its env python under {found['root']}.")
        return 1
    varprofile = Path(release["folder"]) / "code" / "Codes" / "varprofile"
    profiles = varprofile / "python_profiles.py"
    release["varprofile"] = str(varprofile)
    release["python_profiles_py_sha256_16"] = check.file_hash(profiles)
    check.say(f"release: {release['folder']}")
    check.say(f"version: {release['version'] or '?'}; active in "
              f"current.json: {found['active'] or 'none'}"
              + ("" if release["is_active"] else " (not the chosen folder)"))
    check.say(f"python: {release['python']}")
    check.say(f"python_profiles.py "
              f"{release['python_profiles_py_sha256_16'] or 'missing'} "
              f"(SHA-256, first 16 hex)")
    if not survey.is_dir():
        check.say(f"read-check stopped: no survey folder at {survey}.")
        return 1
    where = check.find_dataset(survey)
    path = where["path"]
    payload["dataset"] = {k: v for k, v in where.items() if k != "path"}
    if path is None:
        searched = ("the search found none" if where["search_complete"]
                    else f"the search stopped at "
                         f"{check.SEARCH_LIMIT_SECONDS:g} s and found none")
        check.say(f"read-check stopped: no assembled.dta in the survey "
                  f"folder; {searched}.")
        return 1
    size = path.stat().st_size
    payload["dataset"].update(place=check.place_in(path, survey), bytes=size)
    check.say(f"dataset: {check.place_in(path, survey)}, {size:,} bytes"
              + ("" if where["usual_place"]
                 else f" (not in the usual place; {where['matches']} found, "
                      "the newest is used)"))
    check.say(f"The file is read in place. No copy is made. Limit of a "
              f"read: {read_limit:g} s. Total limit: {total_limit:g} s.")
    save_json(out, payload)
    run_reads(release, path, temp, payload, out, began, read_limit,
              total_limit, reads)
    check.say("")
    check.say("The reads (seconds; worker = the whole worker with its "
              "imports):")
    check.say(check.ascii_table(TABLE_HEAD, [table_row(r) for r in
                                             payload["reads"]]))
    if payload["versions"]:
        check.say("Versions in the release environment: " + ", ".join(
            f"{k} {v}" for k, v in payload["versions"].items()) + ".")
    check.say("")
    check.say("The file:")
    for line in file_lines(payload):
        check.say(line)
    check.say("")
    check.say("The header text that is not valid UTF-8:")
    for line in bad_text_lines(payload):
        check.say(line)
    check.say("")
    check.say("In short:")
    for line in short_lines(payload):
        check.say(line)
    return 0


# ---------------------------------------------------------------------------
# the raw header check (standard library only)
# ---------------------------------------------------------------------------

class RawError(Exception):
    """A part of the header that the raw check cannot read."""


# release: (K bytes, N bytes, label length bytes, name, format,
# variable label)
LAYOUT = {117: (2, 4, 1, 33, 49, 81),
          118: (2, 8, 2, 129, 57, 321),
          119: (4, 8, 2, 129, 57, 321)}
READ_AS = {120: 118, 121: 119}
TYPE_NAMES = {65526: "double", 65527: "float", 65528: "long", 65529: "int",
              65530: "byte", 32768: "strL"}
# A section larger than this is not a header section.
SECTION_LIMIT = 1 << 30


def first_bad(text: bytes) -> str | None:
    """None for valid UTF-8, or the first bad byte in hex."""
    try:
        text.decode("utf-8")
        return None
    except UnicodeDecodeError as exc:
        return f"0x{text[exc.start]:02X}"


def cstr(field: bytes) -> bytes:
    return field.split(b"\0", 1)[0]


def show_name(number: int, raw: bytes) -> str:
    """A plain Stata name as it is. Any other name as "#<number> " and its
    bytes, with each byte that is not a letter, a digit or "_" as \\xNN."""
    if re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]{0,127}", raw):
        return raw.decode("ascii")
    shown = "".join(chr(b) if (chr(b).isascii() and (chr(b).isalnum()
                                                     or b == 0x5F))
                    else f"\\x{b:02x}" for b in raw[:129])
    return f"#{number} {shown}" if shown else f"#{number}"


def _expect(buf: bytes, at: int, tag: bytes) -> int:
    if buf[at:at + len(tag)] != tag:
        raise RawError(tag.decode("ascii"))
    return at + len(tag)


def _header(head: bytes) -> dict:
    """The facts of the header and the map. Raises RawError."""
    at = _expect(head, 0, b"<stata_dta>")
    at = _expect(head, at, b"<header>")
    at = _expect(head, at, b"<release>")
    release = int(head[at:at + 3])
    at = _expect(head, at + 3, b"</release>")
    layout = LAYOUT.get(READ_AS.get(release, release))
    if layout is None:
        return {"release": release, "layout": None}
    kb, nb, lb, name_w, format_w, label_w = layout
    at = _expect(head, at, b"<byteorder>")
    order = head[at:at + 3].decode("ascii", "replace")
    if order not in ("LSF", "MSF"):
        raise RawError("byteorder")
    big = "big" if order == "MSF" else "little"
    at = _expect(head, at + 3, b"</byteorder>")
    at = _expect(head, at, b"<K>")
    k = int.from_bytes(head[at:at + kb], big)
    at = _expect(head, at + kb, b"</K>")
    at = _expect(head, at, b"<N>")
    n = int.from_bytes(head[at:at + nb], big)
    at = _expect(head, at + nb, b"</N>")
    at = _expect(head, at, b"<label>")
    size = int.from_bytes(head[at:at + lb], big)
    data_label = head[at + lb:at + lb + size]
    at = _expect(head, at + lb + size, b"</label>")
    at = _expect(head, at, b"<timestamp>")
    stamp = head[at]
    at = _expect(head, at + 1 + stamp, b"</timestamp>")
    at = _expect(head, at, b"</header>")
    return {"release": release, "layout": layout, "order": order, "big": big,
            "K": k, "N": n, "data_label": data_label, "map_at": at,
            "names": (name_w, format_w, label_w)}


def raw_check(path: str, columns: list) -> dict:
    """The facts and the bad parts of the header text, from the raw bytes.
    The text stays inside this function. Only names, part names, counts
    and byte values in hex leave it."""
    report: dict = {"unreadable": [], "parts": [], "strings": 0}
    with open(path, "rb") as handle:
        head = handle.read(4096)
        handle.seek(0, os.SEEK_END)
        file_size = handle.tell()
        if not head.startswith(b"<stata_dta>"):
            if head and 102 <= head[0] <= 115:
                report.update(release=head[0], older=True)
            else:
                report["unreadable"].append("header")
            return report
        try:
            info = _header(head)
        except (RawError, ValueError, IndexError):
            report["unreadable"].append("header")
            return report
        release = info["release"]
        report["release"] = release
        if info["layout"] is None:
            report["unreadable"].append("header")
            return report
        if release in READ_AS:
            report["read_as"] = READ_AS[release]
        k, big = info["K"], info["big"]
        name_w, format_w, label_w = info["names"]
        report.update(byteorder=info["order"], K=k, N=info["N"],
                      data_label_bytes=len(info["data_label"]),
                      data_label_bad=int(first_bad(info["data_label"])
                                         is not None))
        order = ">" if big == "big" else "<"
        try:
            at = _expect(head, info["map_at"], b"<map>")
            offsets = struct.unpack(order + "14Q", head[at:at + 112])
        except (RawError, struct.error):
            report["unreadable"].append("map")
            return report

        def read_at(start: int, tag: bytes, size: int):
            if size > SECTION_LIMIT or not 0 <= start or \
                    start + len(tag) + size > file_size:
                return None
            handle.seek(start)
            got = handle.read(len(tag) + size)
            if not got.startswith(tag) or len(got) < len(tag) + size:
                return None
            return got[len(tag):]

        def section(index: int, tag: bytes, size: int, name: str,
                    other: int | None = None):
            got = read_at(offsets[index], tag, size)
            if got is None and other is not None:
                got = read_at(other, tag, size)
            if got is None:
                report["unreadable"].append(name)
            return got

        def between(index: int, name: str):
            start, end = offsets[index], offsets[index + 1]
            if not 0 <= start <= end <= file_size or \
                    end - start > SECTION_LIMIT:
                report["unreadable"].append(name)
                return None
            handle.seek(start)
            return handle.read(end - start)

        type_block = section(2, b"<variable_types>", 2 * k, "variable_types")
        name_block = section(3, b"<varnames>", name_w * k, "varnames")
        format_block = section(5, b"<formats>", format_w * k, "formats")
        set_block = section(6, b"<value_label_names>", name_w * k,
                            "value_label_names")
        # Stata 13 writes 0 into the map for the variable labels of a
        # format 117 file. The section then comes right after the closing
        # tag of the value label names. pandas uses the same place.
        after_sets = (offsets[6] + len(b"<value_label_names>") + name_w * k
                      + len(b"</value_label_names>")
                      if release == 117 else None)
        label_block = section(7, b"<variable_labels>", label_w * k,
                              "variable_labels", after_sets)
        char_block = between(8, "characteristics")
        value_block = between(11, "value_labels")

    def cut(block, width):
        if block is None:
            return None
        return [cstr(block[i * width:(i + 1) * width]) for i in range(k)]

    names = cut(name_block, name_w)
    formats = cut(format_block, format_w)
    sets = cut(set_block, name_w)
    labels = cut(label_block, label_w)
    if type_block is not None and names is not None:
        types = struct.unpack(order + f"{k}H", type_block)
        wanted = {c.encode("ascii"): c for c in columns}
        report["types"] = {}
        for raw_name, code in zip(names, types):
            if raw_name in wanted:
                report["types"][wanted[raw_name]] = (
                    TYPE_NAMES.get(code) or (f"str{code}" if 1 <= code <= 2045
                                             else "unknown"))
    if formats is not None:
        report["formats_bad"] = sum(first_bad(x) is not None
                                    for x in formats)
    tables = _value_labels(value_block, name_w, order, report)
    used = set(sets or [])
    if sets is not None or tables is not None:
        set_names = {x for x in (sets or []) if x} | set(tables or {})
        report["set_names_bad"] = sum(first_bad(x) is not None
                                      for x in set_names)
    if tables is not None:
        report["value_label_sets"] = len(tables)
        unused = [name for name in tables if name not in used]
        report["unused_sets"] = len(unused)
        report["unused_set_labels_bad"] = sum(
            first_bad(x) is not None for name in unused
            for x in tables[name])
    _characteristics(char_block, name_w, order, report)
    for i in range(k):
        raw_name = names[i] if names is not None else None
        shown = show_name(i + 1, raw_name) if raw_name is not None \
            else f"#{i + 1}"
        if raw_name is not None:
            byte = first_bad(raw_name)
            if byte:
                report["parts"].append([shown, "name", 1, byte])
        if labels is not None:
            byte = first_bad(labels[i])
            if byte:
                report["parts"].append([shown, "variable label", 1, byte])
        if sets is not None and tables is not None and sets[i]:
            hits = [first_bad(x) for x in tables.get(sets[i], [])]
            hits = [h for h in hits if h]
            if hits:
                report["parts"].append([shown, "value labels", len(hits),
                                        hits[0]])
    report["strings"] = sum(item[2] for item in report["parts"])
    return report


def _value_labels(block, name_w: int, order: str, report: dict):
    """The label tables: set name -> [label bytes]. None if the section
    cannot be read."""
    if block is None:
        return None
    tables: dict = {}
    try:
        at = _expect(block, 0, b"<value_labels>")
        while block[at:at + 5] == b"<lbl>":
            (size,) = struct.unpack(order + "I", block[at + 5:at + 9])
            name = cstr(block[at + 9:at + 9 + name_w])
            start = at + 9 + name_w + 3
            table = block[start:start + size]
            count, text_len = struct.unpack(order + "II", table[:8])
            offs = struct.unpack(order + f"{count}I",
                                 table[8:8 + 4 * count])
            text = table[8 + 8 * count:8 + 8 * count + text_len]
            tables[name] = [cstr(text[o:]) for o in offs if o < len(text)]
            at = _expect(block, start + size, b"</lbl>")
        _expect(block, at, b"</value_labels>")
    except (RawError, struct.error):
        report["unreadable"].append("value_labels")
        return None
    return tables


def _characteristics(block, name_w: int, order: str, report: dict) -> None:
    """Counts of the characteristics and of the bad ones. A note is a
    characteristic of _dta with the name note<number>."""
    if block is None:
        return
    total = notes_bad = other_bad = 0
    try:
        at = _expect(block, 0, b"<characteristics>")
        while block[at:at + 4] == b"<ch>":
            (size,) = struct.unpack(order + "I", block[at + 4:at + 8])
            body = block[at + 8:at + 8 + size]
            owner = cstr(body[:name_w])
            name = cstr(body[name_w:2 * name_w])
            contents = cstr(body[2 * name_w:])
            total += 1
            bad = any(first_bad(x) for x in (owner, name, contents))
            if bad and owner == b"_dta" and re.fullmatch(rb"note\d+", name):
                notes_bad += 1
            elif bad:
                other_bad += 1
            at = _expect(block, at + 8 + size, b"</ch>")
        _expect(block, at, b"</characteristics>")
    except (RawError, struct.error):
        report["unreadable"].append("characteristics")
        return
    report.update(characteristics=total, notes_bad=notes_bad,
                  other_characteristics_bad=other_bad)


def latin1_parts(meta) -> list:
    """The bad parts from a read with encoding="latin1". Each string goes
    back to its bytes with .encode("latin1") and is tested as UTF-8."""
    def back(text) -> bytes:
        if not isinstance(text, str):
            return b""
        try:
            return text.encode("latin1")
        except UnicodeEncodeError:
            return text.encode("utf-8")
    parts = []
    labels = list(meta.column_labels or [])
    to_set = meta.variable_to_label or {}
    tables = meta.value_labels or {}
    for i, name in enumerate(meta.column_names):
        raw_name = back(name)
        shown = show_name(i + 1, raw_name)
        byte = first_bad(raw_name)
        if byte:
            parts.append([shown, "name", 1, byte])
        label = labels[i] if i < len(labels) else None
        byte = first_bad(back(label)) if label else None
        if byte:
            parts.append([shown, "variable label", 1, byte])
        texts = tables.get(to_set.get(name), {}) or {}
        hits = [first_bad(back(t)) for t in texts.values()]
        hits = [h for h in hits if h]
        if hits:
            parts.append([shown, "value labels", len(hits), hits[0]])
    return parts


# ---------------------------------------------------------------------------
# the worker (runs with the Python of the release)
# ---------------------------------------------------------------------------

def emit(event: str, **fields) -> None:
    """One line for the parent, by calc_check.emit."""
    check.emit(event, **fields)


def send_parts(source: str, parts: list) -> None:
    for start in range(0, min(len(parts), MAX_PARTS), BATCH):
        emit("rc_parts", source=source, items=parts[start:start + BATCH])
    emit("rc_parts_total", source=source, total=len(parts),
         strings=sum(item[2] for item in parts),
         variables=len({item[0] for item in parts}))


def places(tb) -> list:
    """The last 6 frames: base file name, line and function. No local
    value."""
    kept = []
    for frame in traceback.extract_tb(tb)[-6:]:
        name = os.path.basename(frame.filename or "?") or "?"
        kept.append(f"{name}, line {frame.lineno or 0} in {frame.name}")
    return kept


def describe(exc: BaseException) -> dict:
    """The type, the code places and, for a Unicode error, its parts. The
    text of the object stays here."""
    fields: dict = {"error": type(exc).__name__,
                    "places": places(exc.__traceback__)}
    try:
        if isinstance(exc, UnicodeDecodeError):
            parts = {"kind": "decode", "codec": exc.encoding,
                     "start": exc.start, "end": exc.end,
                     "reason": exc.reason}
            if 0 <= exc.start < len(exc.object):
                parts["byte"] = f"0x{exc.object[exc.start]:02X}"
            fields["unicode"] = parts
        elif isinstance(exc, (UnicodeEncodeError, UnicodeTranslateError)):
            parts = {"kind": ("encode" if isinstance(exc, UnicodeEncodeError)
                              else "translate"),
                     "start": exc.start, "end": exc.end,
                     "reason": exc.reason}
            if isinstance(exc, UnicodeEncodeError):
                parts["codec"] = exc.encoding
            if 0 <= exc.start < len(exc.object):
                parts["code_point"] = f"U+{ord(exc.object[exc.start]):04X}"
            fields["unicode"] = parts
        elif isinstance(exc, UnicodeError):
            text = str(exc)
            if _PLAIN.match(text):
                fields["message"] = text
    except Exception:  # noqa: BLE001 - the type name is enough then
        pass
    return fields


def _shape(result) -> dict:
    frame = result[0] if isinstance(result, tuple) else result
    shape = getattr(frame, "shape", None)
    if isinstance(shape, tuple) and len(shape) == 2:
        return {"rows": int(shape[0]), "columns": int(shape[1])}
    return {}


def attempt(read_id: str, call, shape=_shape):
    """Run one read call and send one rc_call line. Gives the result, or
    None after a failure."""
    began = time.perf_counter()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            result = call()
            failure = None
        except Exception as exc:  # noqa: BLE001 - described, not shown
            result, failure = None, exc
    fields: dict = {"read": read_id,
                    "seconds": round(time.perf_counter() - began, 4),
                    "warnings": sorted({w.category.__name__
                                        for w in caught})[:10]}
    if failure is None:
        fields["status"] = "ok"
        try:
            fields.update(shape(result))
        except Exception:  # noqa: BLE001
            pass
    else:
        fields["status"] = "failed"
        fields.update(describe(failure))
    emit("rc_call", **fields)
    return result


def _import(*names: str) -> dict:
    """Import the libraries and send their versions."""
    import importlib  # noqa: PLC0415
    began = time.perf_counter()
    modules = {name: importlib.import_module(name) for name in names}
    versions = {}
    for name in ("pyreadstat", "pandas", "numpy"):
        module = modules.get(name) or sys.modules.get(name)
        if module is not None:
            versions[name] = str(getattr(module, "__version__", "") or "?")
    emit("rc_lib", python=platform.python_version(),
         seconds=round(time.perf_counter() - began, 4), **versions)
    return modules


def _encoding(spec: dict) -> dict:
    return {"encoding": spec["encoding"]} if spec.get("encoding") else {}


def _meta_facts(meta, columns: list) -> dict:
    types = meta.readstat_variable_types or {}
    rows = meta.number_rows
    return {"file_encoding": meta.file_encoding,
            "rows": rows if isinstance(rows, int) else None,
            "columns": meta.number_columns,
            "file_label_length": len(meta.file_label or ""),
            "types": {c: types.get(c) for c in columns if c in types}}


def work_raw(spec: dict) -> None:
    report = attempt(spec["read"], lambda: raw_check(spec["dataset"],
                                                     spec["columns"]),
                     shape=lambda r: {})
    if report is None:
        return
    parts = report.pop("parts")
    report.pop("strings", None)
    emit("rc_raw", **report)
    send_parts("raw", parts)


def _import_reader() -> object:
    """Import pyreadstat and pandas before the timed call. pyreadstat 1.3.3
    imports pandas inside its first read_dta call. Without this import the
    seconds of the read hold the import of pandas."""
    return _import("pyreadstat", "pandas")["pyreadstat"]


def work_meta(spec: dict) -> None:
    pyreadstat = _import_reader()
    path = spec["dataset"]
    got = attempt(spec["read"], lambda: pyreadstat.read_dta(
        path, metadataonly=True, **_encoding(spec)),
        shape=lambda r: {"rows": r[1].number_rows,
                         "columns": r[1].number_columns}
        if isinstance(r[1].number_rows, int) else
        {"columns": r[1].number_columns})
    if got is None:
        return
    meta = got[1]
    emit("rc_meta", **_meta_facts(meta, spec["columns"]))
    if spec.get("second_list"):
        send_parts("latin1", latin1_parts(meta))


def work_columns(spec: dict) -> None:
    pyreadstat = _import_reader()
    attempt(spec["read"], lambda: pyreadstat.read_dta(
        spec["dataset"], usecols=spec["columns"], apply_value_formats=False,
        **_encoding(spec)))


def work_pandas(spec: dict) -> None:
    pandas = _import("pandas")["pandas"]
    options = {}
    if spec.get("convert_categoricals") is False:
        options["convert_categoricals"] = False
    attempt(spec["read"], lambda: pandas.read_stata(
        spec["dataset"], columns=spec["columns"], **options))


def _spy(pyreadstat, read_id: str):
    """A wrapper of pyreadstat.read_dta that sends one line per call: the
    encoding, ok or the exception type, and the seconds."""
    real = pyreadstat.read_dta

    def spy(*args, **kwargs):
        began = time.perf_counter()
        encoding = kwargs.get("encoding") or "default"
        try:
            out = real(*args, **kwargs)
        except Exception as exc:
            emit("rc_try", read=read_id, encoding=encoding, status="failed",
                 error=type(exc).__name__,
                 seconds=round(time.perf_counter() - began, 4))
            raise
        emit("rc_try", read=read_id, encoding=encoding, status="ok",
             seconds=round(time.perf_counter() - began, 4))
        return out
    return real, spy


def _profiles(spec: dict):
    """python_profiles of the release, from <release>/code/Codes/varprofile
    first in sys.path."""
    import importlib  # noqa: PLC0415
    sys.path.insert(0, spec["varprofile"])
    return importlib.import_module("python_profiles")


def work_profiles(spec: dict) -> None:
    """Read 5a: python_profiles.read_dta(Path(path)), as
    run_common._load_columns calls it."""
    pyreadstat = _import_reader()
    real, spy = _spy(pyreadstat, spec["read"])
    columns = spec["columns"]
    present: dict = {}

    def call():
        profiles = _profiles(spec)
        pyreadstat.read_dta = spy
        try:
            frame, meta = profiles.read_dta(Path(spec["dataset"]))
        finally:
            pyreadstat.read_dta = real
        present["n"] = sum(c in frame.columns for c in columns)
        return frame, meta
    attempt(spec["read"], call,
            shape=lambda r: {**_shape(r), "columns_present": present["n"]})


def work_profiles_columns(spec: dict) -> None:
    """Read 5b: the two pyreadstat calls of python_profiles.read_dta, with
    usecols=<3 columns>."""
    pyreadstat = _import_reader()
    _real, spy = _spy(pyreadstat, spec["read"])
    columns = spec["columns"]
    path = str(Path(spec["dataset"]))
    present: dict = {}

    def call():
        try:
            fallback = getattr(_profiles(spec), "FALLBACK_ENCODING",
                               "WINDOWS-1252")
        except Exception:  # noqa: BLE001 - the constant of release 25
            fallback = "WINDOWS-1252"
        try:
            frame, meta = spy(path, usecols=columns,
                              disable_datetime_conversion=True)
        except UnicodeDecodeError:
            frame, meta = spy(path, usecols=columns, encoding=fallback,
                              disable_datetime_conversion=True)
        present["n"] = sum(c in frame.columns for c in columns)
        return frame, meta
    attempt(spec["read"], call,
            shape=lambda r: {**_shape(r), "columns_present": present["n"]})


def work_all(spec: dict) -> None:
    pyreadstat = _import_reader()
    attempt(spec["read"], lambda: pyreadstat.read_dta(
        spec["dataset"], apply_value_formats=False))


WORKERS = {"raw": work_raw, "meta": work_meta, "columns": work_columns,
           "pandas": work_pandas, "profiles": work_profiles,
           "profiles_columns": work_profiles_columns, "all": work_all}


def worker_main(spec_path: str) -> int:
    """Run one step. The worker takes its own folder out of sys.path, so a
    module of the release cannot meet a module of this folder."""
    with open(spec_path, encoding="utf-8") as handle:
        spec = json.load(handle)
    here = os.path.normcase(os.path.realpath(HERE.parent))
    sys.path[:] = [p for p in sys.path
                   if os.path.normcase(os.path.realpath(p or ".")) != here]
    emit("worker", python=platform.python_version(),
         executable=sys.executable)
    try:
        WORKERS[spec["kind"]](spec)
    except BaseException as exc:  # noqa: BLE001 - only the type name goes
        emit("error", type=type(exc).__name__)
        return 1
    emit("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
