"""What a conversion leaves behind: the script, the report, the receipts.

The Stata side of the pipeline writes a do-file into ``Programs/`` and a run
summary into the metadata folder, so a harmonizer can read what happened and
run it again. A conversion that happens inside Python leaves nothing, and the
survey then holds ``.dta`` files no record explains.

This module is the missing half. After a conversion publishes its files it
writes four things:

    <master>/Programs/<master>_nesstar_to_stata.py   run the conversion again
    <metadata>/nesstar_conversion.json               the report, for a machine
    <metadata>/nesstar_conversion.md                 the report, for a person
    <metadata>/conversion_history.json               one appended run entry
    <metadata>/manual_conversions.json               one entry per output file

The last two are files other parts of the pipeline already read.
``conversion_history.json`` is the receipt ``run_readiness`` uses to stop
asking a question that is already answered. ``manual_conversions.json`` is the
only provenance record ``data_check`` reads, and it binds the claim to the
source file's sha256, so a corrected container voids the record by itself
instead of vouching for a file it no longer describes.

Nothing here destroys a file. A record that cannot be parsed is moved into
``.replaced/`` beside it and a fresh one is written, and the report says so.
"""
from __future__ import annotations

import getpass
import json
import os
import re
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

from safety import is_inside_workspace

RECORD_VERSION = 1
SCRIPT_SUFFIX = "_nesstar_to_stata.py"
REPORT_JSON = "nesstar_conversion.json"
REPORT_MD = "nesstar_conversion.md"
HISTORY_NAME = "conversion_history.json"
ATTESTATION_NAME = "manual_conversions.json"
REPLACED_DIRNAME = ".replaced"
# The line that marks a script as this tool's own output. A file carrying it
# is refreshed in place, because it holds nothing a person wrote. Anything
# else in that path is moved into .replaced/ first.
GENERATED_MARKER = 'GENERATED_BY = "convert_nesstar_to_dta"'

# Matches HISTORY_MAX_RUNS in Codes/datacheck/ensure_stata_inputs.py. The two
# writers append to one file and neither imports the other, because Codes/tools
# depends on nothing outside itself. Change both together.
HISTORY_MAX_RUNS = 200
READ_LIMIT_BYTES = 32 * 1024 * 1024
VERIFY_CHUNK_ROWS = 50_000
HASH_CHUNK_BYTES = 1024 * 1024
MAX_TEXT = 200


# ---------------------------------------------------------------------------
# small shared helpers, also used by the converter itself
# ---------------------------------------------------------------------------


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_of(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(HASH_CHUNK_BYTES), b""):
            digest.update(block)
    return digest.hexdigest()


def current_user() -> str:
    """The account that ran the conversion, or "unrecorded".

    A name is the point of a provenance record. getpass consults the
    environment first, which is fine here: the record says who the machine
    believed was working, and nothing is authorised by it.
    """
    try:
        return clean_text(getpass.getuser()) or "unrecorded"
    except Exception:
        return "unrecorded"


def clean_text(value: Any, limit: int = MAX_TEXT) -> str:
    """One line of printable text, short enough to put in a report.

    Dataset names, column names and file names come from outside the Bank. A
    control character among them can rewrite an already-printed terminal line,
    and a very long one can bury a report, so neither reaches a record.
    """
    text = " ".join(str(value).split())
    return "".join(ch for ch in text if ch.isprintable())[:limit]


_ABSOLUTE_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|/)[^\s'\"]{2,}")


def safe_detail(exc: BaseException, *hide: Path, limit: int = 300) -> str:
    """One line describing a foreign exception, with no paths left in it.

    A message from the parser or from pandas routinely quotes the absolute
    path it was working on. That string goes into the model's context and
    into a report, so the folder layout of the machine would travel with it.
    The named folders are replaced first, and anything else shaped like an
    absolute path goes too.
    """
    text = f"{type(exc).__name__}: {exc}"
    for folder in hide:
        for form in {str(folder), str(Path(folder).resolve())}:
            if form:
                text = text.replace(form, "<folder>")
    text = _ABSOLUTE_PATH.sub("<path>", text)
    return clean_text(text, limit)


def md_cell(value: Any, limit: int = MAX_TEXT) -> str:
    """A value fit to sit inside a backtick span in a Markdown table.

    A dataset name comes from inside the container. A pipe in it opens new
    columns and forges a row, and a backtick ends the span, so a name could
    otherwise write a table row of its own with any counts it liked. Both
    are neutralised; the exact name stays in the JSON record.
    """
    text = clean_text(value, limit)
    return text.replace("|", "\\|").replace("`", "'")


def comment_safe(value: Any, limit: int = MAX_TEXT) -> str:
    """A value fit for a ``#`` line in generated code.

    clean_text already removes every newline and control character, which is
    what makes a comment unbreakable: the only character that can end a
    Python comment is a newline. Quotes and backslashes are left alone,
    because on a comment line they mean nothing. Nothing from a survey
    folder is ever interpolated anywhere else in a generated file.
    """
    return clean_text(value, limit)


def relative_to_workspace(path: Path, workspace: Path) -> str:
    """Name a path by where it sits under the workspace.

    The lexical position is tried first, so a symlink is named by its own
    place and never by its target. A path outside by both measures is refused,
    and the refusal carries no path.
    """
    for candidate in (path, path.resolve()):
        try:
            return candidate.relative_to(workspace).as_posix()
        except ValueError:
            continue
    raise ValueError(
        "A path sits outside the workspace; the tool refuses to report it."
    )


def back_up_existing(target: Path, workspace: Path) -> Path:
    """Move a file that is about to be replaced into ``.replaced/`` beside it.

    Nothing this tooling does destroys a file. The move is a rename on one
    filesystem, so the old file is never in two places or in none.
    """
    folder = target.parent / REPLACED_DIRNAME
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise RuntimeError(
            f"Unsafe backup folder: {REPLACED_DIRNAME} beside "
            f"{clean_text(target.name)} is not a plain directory"
        )
    folder.mkdir(exist_ok=True)
    if not is_inside_workspace(folder, workspace):
        raise RuntimeError("The backup folder resolves outside the workspace")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = folder / f"{target.name}.{stamp}"
    counter = 2
    while backup.exists():
        backup = folder / f"{target.name}.{stamp}.{counter}"
        counter += 1
    os.replace(target, backup)
    return backup


def _writable_inside(path: Path, workspace: Path) -> None:
    """Refuse a record path whose real folder is not inside the workspace."""
    parent = path.parent
    if parent.is_symlink() and not is_inside_workspace(parent, workspace):
        raise RuntimeError("A record folder resolves outside the workspace")
    parent.mkdir(parents=True, exist_ok=True)
    if not is_inside_workspace(parent, workspace):
        raise RuntimeError("A record folder resolves outside the workspace")
    if path.is_symlink():
        raise RuntimeError(f"Refusing to write through a symlink: {path.name}")


def _load_json_or_set_aside(
    path: Path, workspace: Path, notes: list[str]
) -> Any:
    """Read a JSON record, or move an unusable one aside and start fresh.

    The alternative is overwriting a file somebody may still need. A corrupt
    record is evidence of something, so it is kept and named.
    """
    if not path.exists():
        return None
    if path.is_symlink():
        raise RuntimeError(f"Refusing to write through a symlink: {path.name}")
    try:
        if path.stat().st_size > READ_LIMIT_BYTES:
            raise ValueError("larger than the read limit")
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        backup = back_up_existing(path, workspace)
        notes.append(
            f"{path.name} could not be read ({exc}); it was kept at "
            f"{relative_to_workspace(backup, workspace)} and a new one written."
        )
        return None


def _write_json(path: Path, blob: Any) -> None:
    path.write_text(json.dumps(blob, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# the record of one conversion
# ---------------------------------------------------------------------------


def build_config(
    *,
    workspace: Path,
    script_path: Path,
    source: Path,
    ddi: Path,
    output: Path,
    parser: str,
    parser_version: str,
    stata_format_version: int,
    published: list[dict[str, Any]],
    recorded_by: str,
) -> dict[str, Any]:
    """Everything needed to run this conversion again, and to check it.

    Paths are relative to the workspace, and the script finds the workspace
    from its own location, so the record survives the folder being moved or
    opened from another machine's drive letter. That is the one thing the
    Stata do-file cannot do: it writes absolute paths.
    """
    return {
        "record_version": RECORD_VERSION,
        "tool": "convert_nesstar_to_dta",
        "created_at_utc": now_utc_iso(),
        "recorded_by": recorded_by,
        "workspace_name": workspace.name,
        "base_from_script": _relative_walk_up(script_path.parent, workspace),
        "input_path": relative_to_workspace(source, workspace),
        "ddi_path": relative_to_workspace(ddi, workspace),
        "output_directory": relative_to_workspace(output, workspace),
        "source_sha256": sha256_of(source),
        "ddi_sha256": sha256_of(ddi),
        "parser": parser,
        "parser_version": clean_text(parser_version, 60),
        "stata_format_version": stata_format_version,
        "datasets": [
            {
                "dataset": clean_text(item["dataset"], 120),
                "path": item["path"],
                "rows": item["rows"],
                "columns": item["columns"],
                "sha256": item.get("sha256", ""),
                "column_names": [
                    clean_text(name, 60) for name in item["column_names"]
                ],
                "column_names_truncated": item["column_names_truncated"],
            }
            for item in published
        ],
    }


def _relative_walk_up(script_dir: Path, workspace: Path) -> str:
    """The hop from the script's folder back to the workspace root, as "..".

    os.path.relpath would do this, and it would also happily return a path
    that climbs above the workspace. The script folder is always inside, so
    counting the parts is exact and cannot produce anything else.
    """
    try:
        inside = script_dir.resolve().relative_to(workspace.resolve())
    except ValueError:
        # A symlinked Programs/ folder lands here. relative_to names both
        # absolute paths in its message, and that message would reach the
        # model, so it is replaced rather than passed on.
        raise RuntimeError(
            "The script folder resolves outside the workspace"
        ) from None
    depth = len(inside.parts)
    return "/".join([".."] * depth) if depth else "."


def write_records(
    *,
    workspace: Path,
    metadata_dir: Path | None,
    script_path: Path | None,
    config: dict[str, Any],
    master_folder: Path | None,
    tools_dir: Path,
    report_extra: dict[str, Any],
) -> dict[str, Any]:
    """Write every record for a finished conversion.

    The conversion has already published its files by the time this runs, so
    a failure here is reported and never raised: a report that says "the
    records could not be written" is useful, and an exception that hides
    published data is not.
    """
    written: dict[str, Any] = {}
    skipped: list[str] = []
    notes: list[str] = []
    errors: list[str] = []

    def attempt(name: str, action) -> None:
        try:
            written[name] = action()
        except Exception as exc:  # reported, never raised
            # safe_detail, not clean_text: an exception nobody anticipated
            # still quotes the absolute path it was working on, and this
            # string reaches the model and the report.
            errors.append(f"{name}: {safe_detail(exc, workspace)}")

    if script_path is not None:
        attempt("script", lambda: _write_script(
            workspace=workspace,
            script_path=script_path,
            config=config,
            tools_dir=tools_dir,
            notes=notes,
        ))
    else:
        skipped.append(
            "no conversion script: the output folder is not a GLD "
            "_V##_M/Data/Stata folder, so there is no Programs/ folder to "
            "put it in"
        )

    if metadata_dir is None:
        skipped.append(
            "no report, history or provenance entry: no metadata folder was "
            "given and none could be inferred from the survey layout"
        )
    else:
        script_rel = written.get("script")
        attempt("report_json", lambda: _write_report_json(
            workspace, metadata_dir, config, report_extra, script_rel))
        attempt("report_md", lambda: _write_report_md(
            workspace, metadata_dir, config, report_extra, script_rel))
        attempt("history", lambda: _append_history(
            workspace, metadata_dir, config, notes))
        if master_folder is None:
            skipped.append(
                "no provenance entry in manual_conversions.json: data-check "
                "resolves its paths against the raw _V##_M folder, and this "
                "output is not inside one"
            )
        else:
            attempt("attestation", lambda: _merge_attestation(
                workspace, metadata_dir, config, master_folder, notes))

    return {
        "ok": not errors,
        "written": written,
        "skipped": skipped,
        "notes": notes,
        "errors": errors,
    }


def _write_script(
    *,
    workspace: Path,
    script_path: Path,
    config: dict[str, Any],
    tools_dir: Path,
    notes: list[str],
) -> str:
    _writable_inside(script_path, workspace)
    text = render_script(config, tools_dir, script_path.name)
    if script_path.exists():
        current = script_path.read_text(encoding="utf-8", errors="replace")
        if current == text:
            return relative_to_workspace(script_path, workspace)
        # Every conversion records a fresh timestamp and fresh output hashes,
        # so an identical re-run still produces different text. Keeping a copy
        # each time would fill .replaced/ with generated files nobody wrote,
        # so only a file that is NOT one of ours is kept.
        if GENERATED_MARKER in current:
            notes.append(f"{script_path.name} was rewritten for this run.")
        else:
            backup = back_up_existing(script_path, workspace)
            notes.append(
                f"the file already at {script_path.name} was not written by "
                f"this tool; it was kept at "
                f"{relative_to_workspace(backup, workspace)}."
            )
    script_path.write_text(text, encoding="utf-8")
    return relative_to_workspace(script_path, workspace)


def _write_report_json(
    workspace: Path,
    metadata_dir: Path,
    config: dict[str, Any],
    report_extra: dict[str, Any],
    script_rel: str | None,
) -> str:
    path = metadata_dir / REPORT_JSON
    _writable_inside(path, workspace)
    _write_json(path, {**report_extra, "script": script_rel, "record": config})
    return relative_to_workspace(path, workspace)


def _write_report_md(
    workspace: Path,
    metadata_dir: Path,
    config: dict[str, Any],
    report_extra: dict[str, Any],
    script_rel: str | None,
) -> str:
    path = metadata_dir / REPORT_MD
    _writable_inside(path, workspace)
    lines = [
        "# Nesstar conversion",
        "",
        f"- Source container: `{md_cell(config['input_path'])}`",
        f"- DDI metadata: `{md_cell(config['ddi_path'])}`",
        f"- Written to: `{md_cell(config['output_directory'])}`",
        f"- Parser: `{md_cell(config['parser'])}` "
        f"`{md_cell(config['parser_version'], 60)}`",
        f"- Stata format: `{config['stata_format_version']}`",
        f"- Datasets converted: `{len(config['datasets'])}`",
        f"- Converted at: `{md_cell(config['created_at_utc'], 40)}`",
        f"- Confirmed by: `{md_cell(config['recorded_by'], 60)}`",
        "",
        "| Dataset | Stata file | Rows | Columns | Replaced a file |",
        "|---|---|---:|---:|---|",
    ]
    replaced = {
        item["path"]: item.get("replaced_existing_file")
        for item in report_extra.get("outputs", [])
    }
    for item in config["datasets"]:
        lines.append(
            f"| `{md_cell(item['dataset'], 120)}` | "
            f"`{md_cell(Path(item['path']).name, 120)}` | {int(item['rows'])} | "
            f"{int(item['columns'])} | "
            f"`{'yes' if replaced.get(item['path']) else 'no'}` |"
        )
    lines.extend([
        "",
        "## What to know about these files",
        "",
        "- Every value is text, so a code such as `0100` keeps its leading",
        "  zero. The harmonization do-file has to destring what it needs as",
        "  numbers.",
        "- Variable labels come from the DDI. Value labels do not, yet.",
        "- The container was read, never changed.",
    ])
    if script_rel:
        lines.extend([
            "",
            "## Running it again",
            "",
            "This script repeats the conversion, and checks the files against",
            "the record above when you pass `--verify-only`:",
            "",
            "```",
            f"python3 {md_cell(script_rel)} --verify-only",
            "```",
            "",
            "Paths inside it are relative to the survey folder, so it still",
            "works after the folder moves to another machine.",
        ])
    else:
        lines.extend([
            "",
            "## Running it again",
            "",
            "No conversion script was written, because the output folder is",
            "not a GLD `_V##_M/Data/Stata` folder. The record above holds",
            "every argument the conversion used.",
        ])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return relative_to_workspace(path, workspace)


def _append_history(
    workspace: Path,
    metadata_dir: Path,
    config: dict[str, Any],
    notes: list[str],
) -> str:
    """Append one run entry, in the shape ensure_stata_inputs.py writes.

    run_readiness reads the last entry to decide whether to ask the
    conversion question again, so the keys it reads have to be there:
    ``at_utc`` and a ``converted`` list. ``converter`` is added so a reader
    can tell which tool produced the entry.
    """
    path = metadata_dir / HISTORY_NAME
    _writable_inside(path, workspace)
    blob = _load_json_or_set_aside(path, workspace, notes)
    runs: list[Any] = []
    if isinstance(blob, dict) and isinstance(blob.get("runs"), list):
        runs = list(blob["runs"])
    elif blob is not None:
        notes.append(
            f"{HISTORY_NAME} held no run list; the new entry starts a fresh one."
        )

    converted = []
    for item in config["datasets"]:
        target = workspace / item["path"]
        record = {
            "source": config["input_path"],
            "target": item["path"],
            "target_exists": target.is_file(),
        }
        if record["target_exists"]:
            stat = target.stat()
            record["target_size_bytes"] = stat.st_size
            record["target_mtime_utc"] = datetime.fromtimestamp(
                stat.st_mtime, timezone.utc).isoformat()
        converted.append(record)

    runs.append({
        "at_utc": config["created_at_utc"],
        "status": "nesstar_converted",
        "returncode": 0,
        "converter": "nesstar",
        "converted": converted,
        "already_present_count": 0,
        "held_back_count": 0,
    })
    _write_json(path, {"runs": runs[-HISTORY_MAX_RUNS:]})
    return relative_to_workspace(path, workspace)


def _merge_attestation(
    workspace: Path,
    metadata_dir: Path,
    config: dict[str, Any],
    master_folder: Path,
    notes: list[str],
) -> str:
    """Record "this .dta came from that container" where data-check reads it.

    data_check resolves the paths in this file against the raw ``_V##_M``
    folder, not against this folder, so the entries are written that way. It
    also re-hashes the source on every run: ship a corrected container and
    the record voids itself instead of vouching for data nobody checked.

    Entries written by a person are kept exactly as they are. Only an entry
    this tool wrote for the same output file is replaced.
    """
    path = metadata_dir / ATTESTATION_NAME
    _writable_inside(path, workspace)
    blob = _load_json_or_set_aside(path, workspace, notes)
    existing: list[Any] = []
    wrapped = True
    if isinstance(blob, dict):
        raw = blob.get("manual_conversions")
        existing = list(raw) if isinstance(raw, list) else []
        if not isinstance(raw, list) and blob:
            notes.append(
                f"{ATTESTATION_NAME} had no manual_conversions list; the new "
                "entries start a fresh one."
            )
    elif isinstance(blob, list):
        existing, wrapped = list(blob), False
    elif blob is not None:
        notes.append(
            f"{ATTESTATION_NAME} was not a list or an object; the new entries "
            "start a fresh one."
        )

    source_under_master = _under(master_folder, workspace / config["input_path"])
    ours: list[dict[str, Any]] = []
    for item in config["datasets"]:
        produced = _under(master_folder, workspace / item["path"])
        ours.append({
            "stem": Path(item["path"]).stem,
            "produced": produced,
            "source_file": source_under_master,
            "source_sha256": config["source_sha256"],
            "tool": f"{config['parser']} {config['parser_version']}",
            "converted_by": config["recorded_by"],
            "converted_on": config["created_at_utc"][:10],
            "recorded_by_tool": config["tool"],
            "notes": (
                f"{item['rows']} rows, {item['columns']} columns, every value "
                "written as text; variable labels from the DDI, no value labels"
            ),
        })

    ours_paths = {entry["produced"] for entry in ours}
    kept = [
        entry
        for entry in existing
        if not (
            isinstance(entry, dict)
            and entry.get("recorded_by_tool") == config["tool"]
            and str(entry.get("produced") or entry.get("target") or "")
            in ours_paths
        )
    ]
    human_clash = sorted(
        str(entry.get("produced") or entry.get("target") or "")
        for entry in kept
        if isinstance(entry, dict)
        and not entry.get("recorded_by_tool")
        and str(entry.get("produced") or entry.get("target") or "") in ours_paths
    )
    if human_clash:
        notes.append(
            "a person had already recorded a conversion for "
            + ", ".join(clean_text(name) for name in human_clash)
            + "; that entry was left in place beside this one."
        )
    _write_json(path, {"manual_conversions": kept + ours} if wrapped
                else kept + ours)
    return relative_to_workspace(path, workspace)


def _under(base: Path, path: Path) -> str:
    """``path`` written relative to ``base``, or refused if it is not inside."""
    for candidate in (path, path.resolve()):
        try:
            return candidate.relative_to(base).as_posix()
        except ValueError:
            continue
    raise RuntimeError("A converted file sits outside the raw master folder")


# ---------------------------------------------------------------------------
# checking a conversion afterwards
# ---------------------------------------------------------------------------


def verify_outputs(base: Path, config: dict[str, Any]) -> dict[str, Any]:
    """Check every recorded .dta against what the conversion measured.

    Rows are counted in chunks rather than read at once, because a survey
    file can be larger than the memory of the machine checking it.
    """
    base = Path(base).resolve()
    datasets: list[dict[str, Any]] = []
    problems: list[str] = []
    recorded = config.get("datasets")
    if not isinstance(recorded, list):
        return {
            "ok": False,
            "checked": 0,
            "datasets": [],
            "problems": ["the record holds no list of datasets; it is not "
                         "a record this tool wrote"],
        }
    for item in recorded:
        if not isinstance(item, dict):
            problems.append("a dataset entry in the record is not an object")
            continue
        name = clean_text(item.get("dataset", ""), 120)
        result: dict[str, Any] = {
            "dataset": name,
            "path": item.get("path", ""),
            "exists": False,
            "rows_match": False,
            "columns_match": False,
            "labels_present": None,
            "unchanged_since_conversion": None,
        }
        target = base / str(item.get("path", ""))
        # The record travels in a file inside the survey, which anybody with
        # write access to the share can edit. A path that climbs out of the
        # survey is refused rather than read, so this can never become a way
        # to hash or measure a file elsewhere on the machine.
        if not is_inside_workspace(target, base):
            result["problem"] = "the recorded path is outside the survey folder"
            problems.append(f"{name}: the recorded path is outside the survey folder")
            datasets.append(result)
            continue
        if not target.is_file():
            result["problem"] = "the file is not there"
            problems.append(f"{name}: the file is not there")
            datasets.append(result)
            continue
        result["exists"] = True
        recorded = str(item.get("sha256") or "")
        if recorded:
            result["unchanged_since_conversion"] = sha256_of(target) == recorded
        try:
            rows, columns, labelled = _measure_stata(target)
        except Exception as exc:
            result["problem"] = f"the file could not be reopened: {clean_text(exc, 200)}"
            problems.append(f"{name}: the file could not be reopened")
            datasets.append(result)
            continue
        result["rows_found"] = rows
        result["columns_found"] = columns
        result["rows_match"] = rows == item.get("rows")
        result["columns_match"] = columns == item.get("columns")
        result["labels_present"] = labelled
        if not result["rows_match"]:
            problems.append(
                f"{name}: {rows} rows now, {item.get('rows')} when converted")
        if not result["columns_match"]:
            problems.append(
                f"{name}: {columns} columns now, "
                f"{item.get('columns')} when converted")
        datasets.append(result)

    return {
        "ok": not problems and bool(datasets),
        "checked": len(datasets),
        "datasets": datasets,
        "problems": problems,
    }


def _measure_stata(path: Path) -> tuple[int, int, int]:
    """Rows, columns, and how many variables still carry a label."""
    from pandas.io.stata import StataReader  # noqa: PLC0415

    with StataReader(path, convert_categoricals=False,
                     chunksize=VERIFY_CHUNK_ROWS) as reader:
        labels = reader.variable_labels()
        rows = 0
        columns: list[str] | None = None
        for chunk in reader:
            rows += len(chunk)
            if columns is None:
                columns = list(chunk.columns)
    if columns is None:  # a file with no observations yields no chunk
        columns = list(labels)
    labelled = sum(1 for value in labels.values() if str(value).strip())
    return rows, len(columns), labelled


# ---------------------------------------------------------------------------
# the generated script
# ---------------------------------------------------------------------------


def render_script(config: dict[str, Any], tools_dir: Path,
                  script_name: str) -> str:
    """The conversion script, with the record embedded as data.

    Every value in the record comes from outside the Bank: a dataset name, a
    column name, a file name. None of it is interpolated into code, and none
    of it reaches the docstring either, because a value holding a triple
    quote would end the docstring and turn the rest of the header into
    statements. The facts go on ``#`` lines, which only a newline can end and
    no value carries one. The record itself is one JSON document inside a raw
    string, and ``repr`` writes the single machine-specific path.
    """
    document = json.dumps(config, indent=2, ensure_ascii=True, sort_keys=True)
    if '"""' in document or document.rstrip().endswith("\\"):
        raise RuntimeError("The record cannot be embedded safely")
    facts = [
        ("container", config["input_path"]),
        ("DDI", config["ddi_path"]),
        ("written to", config["output_directory"]),
        ("parser", f"{config['parser']} {config['parser_version']}"),
        ("converted", config["created_at_utc"]),
        ("confirmed by", config["recorded_by"]),
        ("this script", script_name),
    ]
    header = "\n".join(
        f"#   {label:<14}{comment_safe(value, 300)}" for label, value in facts
    )
    datasets = "\n".join(
        f"#   {comment_safe(item['dataset'], 200)}"
        f"  ({item['rows']} rows, {item['columns']} columns)"
        for item in config["datasets"]
    ) or "#   none"
    return f'''#!/usr/bin/env python3
"""Convert a Nesstar container to Stata again, and check the result.

This file is generated by the GLD tools. Every conversion of this container
rewrites it, so put nothing here you want to keep. What it converted, and
where, is recorded in the comments and the RECORD below.

What the conversion does, in order:

  1. checks the container starts with the Nesstar NESSTART signature;
  2. reads the companion DDI XML for the dataset descriptions and the
     variable labels, refusing one that declares XML entities;
  3. asks the parser for a parquet copy of every dataset in the container;
  4. writes each one to Stata format 118, every value as text so that a code
     keeps any leading zero it came with, and attaches the DDI variable
     labels;
  5. reopens every file and checks its rows and columns before publishing;
  6. publishes nothing unless every dataset passed.

The container is read, never changed. An existing .dta is not replaced
unless you pass --overwrite, and a replaced file is kept in .replaced/.

Run it from anywhere:

    python3 <this file>                 convert again
    python3 <this file> --overwrite     convert again, replacing the files
    python3 <this file> --verify-only   check the files against the record

It needs the GLD tools folder, which differs from machine to machine. It
looks in --tools-dir, then the GLD_TOOLS_DIR environment variable, then the
folder recorded below. It also needs the parser:

    pip install "nesstar-converter>=1.0.7,<2"
"""
# ---------------------------------------------------------------------------
# what this script converted
#
{header}
#
# datasets:
{datasets}
# ---------------------------------------------------------------------------
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

GENERATED_BY = "convert_nesstar_to_dta"

RECORD = json.loads(r"""{document}""")

RECORDED_TOOLS_DIR = {str(tools_dir)!r}

DESCRIPTION = "Convert a Nesstar container to Stata again, and check it."


def find_tools(explicit: str | None) -> str:
    """The folder holding nesstar.py, or a message saying how to name it."""
    for candidate in (explicit, os.environ.get("GLD_TOOLS_DIR"),
                      RECORDED_TOOLS_DIR):
        if candidate and (Path(candidate) / "nesstar.py").is_file():
            return str(Path(candidate).resolve())
    sys.exit(
        "Cannot find the GLD tools folder (the one holding nesstar.py).\\n"
        f"Tried: {{RECORDED_TOOLS_DIR}}\\n"
        "Name it with --tools-dir, or set GLD_TOOLS_DIR."
    )


def find_base(explicit: str | None) -> Path:
    """The survey folder every recorded path is relative to."""
    if explicit:
        return Path(explicit).resolve()
    base = (Path(__file__).resolve().parent
            / RECORD["base_from_script"]).resolve()
    expected = RECORD["workspace_name"]
    if base.name != expected:
        sys.exit(
            f"This script expects to sit inside {{expected}}, but its folder "
            f"resolves to {{base.name}}.\\nIf the folder was renamed, name it "
            "with --base. If the script was copied elsewhere, run the copy "
            "that sits in the survey."
        )
    return base


def main() -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("--verify-only", action="store_true",
                        help="check the .dta files against the record and stop")
    parser.add_argument("--overwrite", action="store_true",
                        help="replace the .dta files, keeping the old ones "
                             "in .replaced/")
    parser.add_argument("--tools-dir", default=None,
                        help="the folder holding nesstar.py")
    parser.add_argument("--base", default=None,
                        help="the survey folder, if it was renamed")
    args = parser.parse_args()

    sys.path.insert(0, find_tools(args.tools_dir))
    import nesstar  # noqa: PLC0415

    base = find_base(args.base)
    if args.verify_only:
        result = nesstar.verify_from_record(base, RECORD)
    else:
        result = nesstar.rerun_from_record(base, RECORD,
                                           overwrite=args.overwrite)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''
