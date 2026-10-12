"""Verify one generated export locally before publishing its exact bytes.

The assembly and final program run in Stata's guarded scratch folder. The
generated output-directory setup and final save are removed; the runner
owns both scratch saves. Validation-only row and key columns survive the
final keep so sorting cannot hide row mismatches. Reports contain counts
and column names, never data values.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Mapping
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import stata_exec  # noqa: E402

ROW_TOKEN = "_gld_export_row"
ASSEMBLY_END = "* GLD_EXPORT_ASSEMBLY_END"
FINAL_KEEP = "* GLD_EXPORT_FINAL_KEEP"
FINAL_SAVE = "* GLD_EXPORT_FINAL_SAVE"
OUTPUT_SETUP_BEGIN = "* GLD_EXPORT_OUTPUT_SETUP_BEGIN"
OUTPUT_SETUP_END = "* GLD_EXPORT_OUTPUT_SETUP_END"


class ExportVerificationError(ValueError):
    """The export cannot be verified or safely published."""

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.details = details or {}


def _get(result: Any, name: str, default=None):
    return result.get(name, default) if isinstance(result, Mapping) else getattr(result, name, default)


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _report_path(result) -> Path:
    return Path(_get(result, "path")).with_suffix(".verification.json")


def _snapshots(result, text: str) -> dict[str, str]:
    """Pin the candidate, its manifest, approved data, inputs and decisions."""
    import template_locals

    paths = {Path(_get(result, "path")), Path(_get(result, "dataset_path")),
             Path(_get(result, "manifest_path"))}
    folders, problem = template_locals.folders(text)
    # The export has no prep local; path_in_stata still expands normally.
    raw = folders.get("path_in_stata")
    if not raw:
        raise ExportVerificationError("The generated input directory cannot be resolved.")
    plan = _get(result, "plan", {}) or {}
    names = [plan.get("master"), *(s.get("input") for s in plan.get("steps", []))]
    for name in names:
        if name:
            source = (Path(raw) / str(name)).resolve()
            if not source.is_relative_to(Path(raw).resolve()):
                raise ExportVerificationError("An assembly input escapes its input directory.")
            paths.add(source)
    if any(not p.is_file() or p.is_symlink() for p in paths):
        raise ExportVerificationError("A verification input is missing or is a symbolic link.")
    snapshots = {str(p.absolute()): _sha(p) for p in sorted(paths)}
    # Absence is a decision input too: a new pointer or a revoked skip must
    # invalidate the export even when all included approvals are unchanged.
    for path in _get(result, "control_paths", ()):
        path = Path(path)
        if _get(result, "report_path") and path == Path(_get(result, "report_path")):
            continue
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ExportVerificationError("An export control file is not a regular file.")
        snapshots[str(path.absolute())] = _sha(path) if path.is_file() else "absent"
    return snapshots


def _validation_code(text: str, row_key: tuple[str, ...] = (),
                     output_dirs: tuple[Path, ...] = ()) -> tuple[str, str]:
    """Modify only exact generated markers, leaving the candidate untouched."""
    if output_dirs:
        expected = "\n".join([OUTPUT_SETUP_BEGIN,
            *[f'capture mkdir "{Path(directory).as_posix()}"' for directory in output_dirs],
            OUTPUT_SETUP_END])
        if (text.count(expected) != 1 or text.count(OUTPUT_SETUP_BEGIN) != 1
                or text.count(OUTPUT_SETUP_END) != 1):
            raise ExportVerificationError("The generated output-directory setup changed.")
        text = text.replace(expected, "* Output directories are not created during verification.", 1)
    elif OUTPUT_SETUP_BEGIN in text or OUTPUT_SETUP_END in text:
        raise ExportVerificationError("The generated output-directory setup has no pinned directories.")
    lines = text.splitlines()
    markers = [line.strip() for line in lines]
    for marker in (ASSEMBLY_END, FINAL_KEEP, FINAL_SAVE):
        if markers.count(marker) != 1:
            raise ExportVerificationError("The candidate lacks unique generated validation markers.")
    assembly, keep, save = (markers.index(m) for m in (ASSEMBLY_END, FINAL_KEEP, FINAL_SAVE))
    if not assembly < keep < save or keep + 1 >= len(lines) or save + 1 >= len(lines):
        raise ExportVerificationError("The generated validation markers are out of order.")
    if not lines[keep + 1].lstrip().startswith("keep ") or "///" in lines[keep + 1]:
        raise ExportVerificationError("The generated final keep is not one complete command.")
    if lines[save + 1].strip() != 'save "`path_output\'/`out_file\'", replace':
        raise ExportVerificationError("The generated final save has changed.")
    key_tokens = [f"_gld_export_k{i}" for i in range(len(row_key))]
    if any(token in text for token in [ROW_TOKEN, *key_tokens]):
        raise ExportVerificationError("The candidate already uses the validation row token.")
    if not row_key or any(not re.fullmatch(r"[^\W\d]\w*", key) for key in row_key):
        raise ExportVerificationError("A valid stable assembly row key is required.")
    prefix = "\n".join(lines[:assembly]) + "\n"
    lines[keep + 1] += " " + " ".join([ROW_TOKEN, *key_tokens])
    lines[save + 1] = "* Final save supplied by the isolated verification runner."
    lines[assembly + 1:assembly + 1] = [f"generate long {ROW_TOKEN} = _n", *(
        f"clonevar {token} = {key}" for key, token in zip(row_key, key_tokens))]
    final = "\n".join(lines) + "\n"
    # Both runs must pass the existing disk-write and command guard before
    # Stata starts. A second save or any unmarked output is never rewritten.
    if stata_exec.lint(prefix) or stata_exec.lint(final):
        raise ExportVerificationError("The generated export fails the Stata execution guard.")
    return prefix, final


def _read(path: Path):
    import pyreadstat
    return pyreadstat.read_dta(str(path), apply_value_formats=False,
                              disable_datetime_conversion=True, user_missing=True)


def _missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        return bool(math.isnan(value))
    except (TypeError, ValueError):
        return False


def _cell(value: Any):
    return ("missing",) if _missing(value) else ("value", value)


def _align(expected, actual, keys: tuple[str, ...]) -> list[int]:
    """Map actual assembly rows to approved rows by a unique, stable key."""
    if not keys or any(k not in expected or k not in actual for k in keys):
        raise ExportVerificationError("A shared stable assembly row key is required.")
    if len(expected) != len(actual):
        raise ExportVerificationError("The compact assembly has a different row count.")
    def index(frame):
        rows = [tuple(_cell(v) for v in row) for row in frame[list(keys)].itertuples(index=False, name=None)]
        if len(set(rows)) != len(rows):
            raise ExportVerificationError("The assembly row key is not unique; alignment is unverified.")
        return rows
    approved, generated = index(expected), index(actual)
    lookup = {key: row for row, key in enumerate(approved)}
    if set(approved) != set(generated):
        raise ExportVerificationError("The compact assembly has different row keys.")
    return [lookup[key] for key in generated]


def _compare_assembly(expected, actual, expected_meta, actual_meta, keys) -> list[int]:
    if list(expected.columns) != list(actual.columns):
        raise ExportVerificationError("The compact assembly has different columns or column order.")
    mapping = _align(expected, actual, tuple(keys))
    for name in expected.columns:
        values = expected[name].tolist()
        if any(_cell(values[row]) != _cell(value)
               for row, value in zip(mapping, actual[name].tolist())):
            raise ExportVerificationError(f"The compact assembly differs in column {name}.")
    for field in ("readstat_variable_types", "column_names_to_labels", "variable_value_labels"):
        if getattr(expected_meta, field, None) != getattr(actual_meta, field, None):
            raise ExportVerificationError(f"The compact assembly has different {field} metadata.")
    return mapping


def _same_result(expected, actual, storage: str) -> bool:
    if _missing(expected):
        return _missing(actual) or (storage == "string" and actual == "")
    if isinstance(expected, str):
        return isinstance(actual, str) and expected == actual
    if _missing(actual) or isinstance(actual, str):
        return False
    try:
        left, right = float(expected), float(actual)
    except (TypeError, ValueError):
        return False
    if storage == "float":
        import struct
        left = struct.unpack("f", struct.pack("f", left))[0]
    return left == right or (math.isfinite(left) and math.isfinite(right)
                             and abs(left - right) <= 8 * math.ulp(left))


def _compare_final(expected: Mapping[str, list], actual, meta,
                   approved, keys: tuple[str, ...], aliases: Mapping[str, str],
                   alias_values: Mapping[str, list] | None = None) -> dict:
    if ROW_TOKEN not in actual or len(actual) != len(approved):
        raise ExportVerificationError("The final dataset lost its validation row identity.")
    tokens = actual[ROW_TOKEN].tolist()
    if any(_missing(v) or not float(v).is_integer() for v in tokens):
        raise ExportVerificationError("The final validation row identity is invalid.")
    rows = [int(v) - 1 for v in tokens]
    if set(rows) != set(range(len(approved))) or len(set(rows)) != len(rows):
        raise ExportVerificationError("The final dataset changed or duplicated assembly rows.")
    key_tokens = [f"_gld_export_k{i}" for i in range(len(keys))]
    if any(token not in actual for token in key_tokens):
        raise ExportVerificationError("The final dataset lost its stable assembly key.")
    keyed = actual[key_tokens].rename(columns=dict(zip(key_tokens, keys)))
    mapping = _align(approved, keyed, keys)
    types = getattr(meta, "readstat_variable_types", {})
    for name, values in expected.items():
        if len(values) != len(approved):
            raise ExportVerificationError(f"The replay has a different row count for {name}.")
        if name not in actual:
            if all(_missing(v) or v == "" for v in values):
                continue
            raise ExportVerificationError(f"The final dataset is missing approved variable {name}.")
        if any(not _same_result(values[row], value, types.get(name, ""))
               for row, value in zip(mapping, actual[name].tolist())):
            raise ExportVerificationError(f"The final dataset differs from approved replay for {name}.")
    for alias, raw in aliases.items():
        source = (alias_values or {}).get(alias)
        if source is None and raw in approved:
            source = approved[raw].tolist()
        if source is None or len(source) != len(approved):
            raise ExportVerificationError("A preserved raw-column alias is missing.")
        if alias not in actual:
            if all(_missing(v) or v == "" for v in source):
                continue
            raise ExportVerificationError("A preserved raw-column alias is missing.")
        if any(not _same_result(source[row], value, types.get(alias, ""))
               for row, value in zip(mapping, actual[alias].tolist())):
            raise ExportVerificationError(f"The preserved raw-column alias {alias} changed.")
    return {"rows": len(rows), "variables_compared": len(expected),
            "aliases_compared": len(aliases)}


def _alias_values(result, replay: Mapping[str, list], approved) -> dict[str, list]:
    """Preservation reads the same approved-input overlay as its owning block."""
    values = {}
    for alias, source in (_get(result, "aliases", {}) or {}).items():
        owners = [record for record in _get(result, "records", ())
                  if any(entry.get("name") == alias for entry in
                         ((_get(record, "proposal", {}) or {}).get("preserve_and_compare", {})
                          or {}).get("preserved_names", []))]
        if len(owners) == 1 and source in _get(owners[0], "inputs", ()):
            if source not in replay:
                raise ExportVerificationError("A preserved alias needs an unavailable approved input.")
            values[alias] = list(replay[source])
        elif source in approved:
            values[alias] = approved[source].tolist()
        else:
            raise ExportVerificationError("A preserved alias source cannot be replayed.")
    return values


def _run(result, code: str, exe: str, scratch: str, filename: str) -> Path:
    import template_locals
    folders, _ = template_locals.folders(code)
    run = stata_exec.run_guarded(
        Path(_get(result, "survey")), code, exe, scratch_name=scratch,
        data_roots=[Path(folders["path_in_stata"]).parent],
        result_dta=filename, timeout_seconds=1200)
    changed = run.get("inventory_diff") or {}
    if (run.get("refused") or run.get("timed_out") or run.get("error")
            or run.get("r_codes") or not run.get("result_dta")
            or run.get("exit") not in (None, 0)
            or any(changed.get(k) for k in ("added", "removed", "changed"))):
        details = {key: run.get(key) for key in
                   ("log_path", "staged_do", "r_codes", "timed_out", "refused", "exit")}
        raise ExportVerificationError(
            "Stata did not complete isolated export verification; inspect its scratch log.",
            details=details)
    return Path(run["result_dta"])


def _write_report(result, report: dict) -> None:
    _report_path(result).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    human = _get(result, "report_path")
    if not human:
        return
    path = Path(human)
    text = path.read_text(encoding="utf-8")
    text = text.replace("Stata verification has not run.", "Stata verification is recorded below.")
    start, end = "<!-- export-verification -->", "<!-- /export-verification -->"
    section = [start, "## Verification", "", f"Status: **{report['status']}**.", "",
               report["reason"], "", f"[Verification record]({_report_path(result).as_posix()})"]
    log = (report.get("stata") or {}).get("log_path")
    if log:
        section += ["", f"[Stata log]({Path(log).as_posix()})"]
    section += [end]
    if start in text and end in text:
        begin, finish = text.index(start), text.index(end) + len(end)
        text = text[:begin] + "\n".join(section) + text[finish:]
    else:
        text = text.rstrip() + "\n\n" + "\n".join(section) + "\n"
    path.write_text(text, encoding="utf-8")


def verify_export(result, stata_exe: str | None = None) -> dict:
    """Compare isolated Stata outputs with the approved assembly and replay."""
    report = {"status": "failed", "reason": "Verification did not finish.",
              "path": str(_report_path(result))}
    try:
        candidate = Path(_get(result, "path"))
        text = candidate.read_text(encoding="utf-8")
        manifest = json.loads(Path(_get(result, "manifest_path")).read_text(encoding="utf-8"))
        digest = _sha(candidate)
        if manifest.get("candidate_sha256") != digest:
            raise ExportVerificationError("The candidate differs from its generated manifest.")
        if manifest.get("dataset_sha256") != _sha(Path(_get(result, "dataset_path"))):
            raise ExportVerificationError("The approved assembly differs from the generated manifest.")
        report["candidate_sha256"] = digest
        before = _snapshots(result, text)
        controls = manifest.get("control_sha256", {})
        human = str(Path(_get(result, "report_path")).absolute()) if _get(result, "report_path") else ""
        if any(before.get(path) != digest for path, digest in controls.items() if path != human):
            raise ExportVerificationError("An export selection input changed after generation.")
        keys = tuple(_get(result, "row_key", ()))
        prefix, final_code = _validation_code(text, keys, tuple(_get(result, "output_dirs", ())))
        exe = stata_exe if stata_exe is not None else stata_exec.find_stata_exe()
        if not exe or not Path(exe).is_file():
            report.update(status="unavailable", reason="A local Stata executable is unavailable.")
        else:
            import export_do
            expected_values = export_do.replay_export(result)
            if set(expected_values) != set(_get(result, "included", ())):
                raise ExportVerificationError("Approved replay does not cover every included variable.")
            approved, approved_meta = _read(Path(_get(result, "dataset_path")))
            if any(str(c).startswith("_gld_export_") for c in approved):
                raise ExportVerificationError("The input already contains the validation row token.")
            scratch = "export_verify_" + uuid.uuid4().hex
            assembly_path = _run(result, prefix, str(exe), scratch, "assembly.dta")
            assembled, assembled_meta = _read(assembly_path)
            _compare_assembly(approved, assembled, approved_meta, assembled_meta, keys)
            final_path = _run(result, final_code, str(exe), scratch, "final.dta")
            final, final_meta = _read(final_path)
            compared = _compare_final(expected_values, final, final_meta, approved, keys,
                                      _get(result, "aliases", {}) or {},
                                      _alias_values(result, expected_values, approved))
            if before != _snapshots(result, text):
                raise ExportVerificationError("An export input changed during verification.")
            report.update(status="passed", reason="Assembly and approved variable values match.",
                          inputs=before, assembly_path=str(assembly_path),
                          final_path=str(final_path), **compared)
    except ExportVerificationError as error:
        report["reason"] = str(error)
        if error.details:
            report["stata"] = error.details
    except Exception as error:  # A missing dependency or unsupported replay is unverified.
        report["reason"] = f"Export verification could not finish ({type(error).__name__})."
    _write_report(result, report)
    return report


def publish_export(result) -> Path:
    """Publish the exact verified bytes without replacing an existing program."""
    if _get(result, "status") != "ready_for_verification":
        raise ExportVerificationError("The export is a draft with unresolved variables; it remains in Work.")
    candidate = Path(_get(result, "path"))
    try:
        report = json.loads(_report_path(result).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ExportVerificationError("The candidate has no successful verification record.") from None
    candidate_bytes = candidate.read_bytes()
    text = candidate_bytes.decode("utf-8")
    if (report.get("status") != "passed"
            or report.get("candidate_sha256") != hashlib.sha256(candidate_bytes).hexdigest()
            or report.get("inputs") != _snapshots(result, text)):
        raise ExportVerificationError("The candidate or its inputs changed; verify this candidate again.")
    target = Path(_get(result, "programs_path"))
    survey = Path(_get(result, "survey")).resolve()
    if target.parent.name != "Programs" or not target.resolve().is_relative_to(survey):
        raise ExportVerificationError("The publication path must be inside this survey's Programs folder.")
    if any(p.is_symlink() for p in [target, *target.parents] if p.is_relative_to(survey)):
        raise ExportVerificationError("The publication path contains a symbolic link.")
    if target.parent.exists() and any(p.name.casefold() == target.name.casefold()
                                      for p in target.parent.iterdir()):
        raise ExportVerificationError("Programs already contains this program; publication will not overwrite it.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".export-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(candidate_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        if report.get("inputs") != _snapshots(result, text):
            raise ExportVerificationError("An export input changed during publication; verify again.")
        # A hard link publishes atomically and fails if the destination exists.
        os.link(temporary, target)
    except FileExistsError:
        raise ExportVerificationError("The program appeared during publication; nothing was overwritten.") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target
