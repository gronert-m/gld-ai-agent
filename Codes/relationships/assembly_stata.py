"""Compile a checked assembly plan into Stata and compare its actual output.

The compiler emits only fixed operations, names and label metadata. It never
copies respondent values into a do-file. Stata reads those values from the raw
files and derives activity slots at runtime. Reproductions use their own folder.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import pyreadstat

import assembly_plan as engine


class StataAssemblyError(ValueError):
    """An assembly compilation or verification failure without respondent data."""


def _path_literal(value: str | Path) -> str:
    text = str(value).replace("\\", "/")
    if any(c in text for c in ('"', "`", "$", "\n", "\r", "\x00")):
        raise StataAssemblyError("A folder or filename contains unsupported Stata literal characters")
    return '"' + text + '"'


def _expression(value: str, *, mata: bool = False) -> str:
    """Keep macro markers and delimiters out of Stata's source-code parser."""
    chunks, plain = [], []
    def flush():
        if plain:
            chunks.append('"' + "".join(plain) + '"')
            plain.clear()
    for char in str(value):
        if char in {'"', '`', '$', '\\'} or ord(char) < 32:
            flush()
            chunks.append(f"{'char' if mata else 'uchar'}({ord(char)})")
        else:
            plain.append(char)
    flush()
    return " + ".join(chunks) or '""'


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def _header(path: Path):
    try:
        return pyreadstat.read_dta(str(path), metadataonly=True,
                                  disable_datetime_conversion=True)[1]
    except UnicodeDecodeError:
        return pyreadstat.read_dta(str(path), metadataonly=True, encoding="WINDOWS-1252",
                                  disable_datetime_conversion=True)[1]


def _assert_keys(lines: list[str], keys: list[str], *, unique: bool = True) -> None:
    for key in keys:
        lines.append(f"quietly compress {key}")
        lines.append(f"assert !missing({key})")
    if unique:
        lines.append("isid " + " ".join(keys))


def _rename(lines: list[str], mapping: dict[str, str]) -> None:
    pairs = [(a, b) for a, b in mapping.items() if a != b]
    if pairs:
        lines.append("rename (" + " ".join(a for a, _ in pairs) + ") ("
                     + " ".join(b for _, b in pairs) + ")")


def _metadata(lines: list[str], header) -> None:
    """Apply authoritative metadata; value-label numbers are codebook metadata."""
    lines.extend(["label drop _all", "mata:"])
    for index, column in enumerate(header.column_names, 1):
        c = _expression(column, mata=True)
        label = (header.column_names_to_labels or {}).get(column) or ""
        fmt = (header.original_variable_types or {}).get(column) or ""
        lines.append(f"st_varlabel({c}, {_expression(label, mata=True)})")
        if fmt:
            lines.append(f"st_varformat({c}, {_expression(fmt, mata=True)})")
        values = (header.variable_value_labels or {}).get(column) or {}
        if values:
            name = f"gld_label_{index:04d}"
            pairs = sorted(values.items())
            nums = " \\ ".join(str(int(n)) if int(n) == n else repr(float(n)) for n, _ in pairs)
            labels = " \\ ".join(_expression(label, mata=True) for _, label in pairs)
            lines.append(f'st_vlmodify("{name}", ({nums}), ({labels}))')
            lines.append(f'st_varvaluelabel({c}, "{name}")')
        elif header.readstat_variable_types.get(column) != "string":
            lines.append(f'st_varvaluelabel({c}, "")')
    lines.append("end")


def _check_source_metadata(lines: list[str], header) -> None:
    """Stop if labels or types no longer describe the checked source version."""
    lines += ["quietly describe", f"assert r(k) == {len(header.column_names)}", "mata:"]
    for column in header.column_names:
        c = _expression(column, mata=True)
        is_string = header.readstat_variable_types.get(column) == "string"
        lines.append(f"assert(st_isstrvar({c}) == {int(is_string)})")
        label = (header.column_names_to_labels or {}).get(column) or ""
        fmt = (header.original_variable_types or {}).get(column) or ""
        lines.append(f"assert(st_varlabel({c}) == {_expression(label, mata=True)})")
        if fmt:
            lines.append(f"assert(st_varformat({c}) == {_expression(fmt, mata=True)})")
        if is_string:
            continue
        pairs = sorted(((header.variable_value_labels or {}).get(column) or {}).items())
        if pairs:
            nums = " \\ ".join(str(int(n)) if int(n) == n else repr(float(n)) for n, _ in pairs)
            labels = " \\ ".join(_expression(label, mata=True) for _, label in pairs)
            lines += ["gld_label_values = J(0,1,.)", 'gld_label_text = J(0,1,"")',
                      f"st_vlload(st_varvaluelabel({c}), gld_label_values, gld_label_text)",
                      f"assert(rows(gld_label_values) == {len(pairs)})",
                      f"assert(all(gld_label_values :== ({nums})))",
                      f"assert(all(gld_label_text :== ({labels})))"]
        else:
            binding = (header.variable_to_label or {}).get(column) or ""
            lines.append(f"assert(st_varvaluelabel({c}) == {_expression(binding, mata=True)})")
            if binding:
                lines.append(f"assert(!st_vlexists({_expression(binding, mata=True)}))")
    lines.append("end")


def generate_do(plan: dict, result: dict, stata_dir: Path, output_dir: Path) -> str:
    """Return a standalone do-file reproducing a successful Python assembly.

    ``stata_dir`` and ``output_dir`` are the editable, possibly durable folder
    defaults in the script. Header reads use the checked result's active paths.
    The output folder must exist; datasets go only in its stata-reproduced child.
    """
    if result.get("status") != "assembled" or not result.get("outputs"):
        raise StataAssemblyError("Only a completed assembly can produce a reproduction do-file")
    names = [row["file"] for row in plan.get("files", [])]
    engine.validate_plan(plan, names)
    canonical = json.dumps(plan, sort_keys=True, ensure_ascii=False, allow_nan=False)
    if result.get("plan_sha256") != hashlib.sha256(canonical.encode()).hexdigest():
        raise StataAssemblyError("The assembly result does not belong to this plan")
    raw = Path(stata_dir).absolute()
    output_dir = Path(output_dir).absolute()
    destination = output_dir / "stata-reproduced"
    if destination.resolve() == raw.resolve() or destination.resolve().is_relative_to(raw.resolve()):
        raise StataAssemblyError("Stata reproduction must be outside the raw data directory")
    if destination.is_symlink():
        raise StataAssemblyError("Stata reproduction directory must not be a symlink")
    inventory = sorted(names)
    refs = {name: f"gld{index:03d}" for index, name in enumerate(inventory, 1)}
    refs.update({g["id"]: f"gld{len(inventory) + i:03d}" for i, g in enumerate(plan["groups"], 1)})
    outputs = {o["id"]: o for o in result["outputs"]}
    if set(outputs) != set(plan["outputs"]):
        raise StataAssemblyError("The assembly output inventory does not match the plan")
    checks = {g["id"]: g for g in result.get("groups", [])}
    v2 = plan.get("schema_version", 1) == 2
    flags = {name: f"gld_src{index:03d}" for index, name in enumerate(inventory, 1)
             if next(r for r in plan["files"] if r["file"] == name)["disposition"] == "include"} if v2 else {}
    columns, kinds = {}, {}
    # Active files may use a temporary Windows drive alias. The generated folder
    # macro may instead use a durable path supplied by the caller.
    active_raw = Path(result.get("stata_dir", stata_dir))
    lines = ["* Reproduce the checked GLD dataset assembly from unchanged source files.",
             "* Edit these two folders when moving the survey to another computer.",
             "version 16.0", "clear all", "set more off", "set varabbrev off",
             f"local gld_raw {_path_literal(raw)}", f"local gld_work {_path_literal(output_dir)}",
             'local gld_out "`gld_work\'/stata-reproduced"',
             'capture mkdir "`gld_out\'"',
             'capture erase "`gld_out\'/completed.txt"', 'cd "`gld_raw\'"',
             "* Refer to assembly-manifest.json and assembly-plan.md for source history and issues.",
             "* Only temporary intermediates and the separate reproduction folder are written.",
             "tempfile " + " ".join(refs.values()), ""]
    for name in inventory:
        path = active_raw / name
        if not path.is_file() or path.is_symlink():
            raise StataAssemblyError("A raw source is missing or unsafe")
        fp = result.get("source_fingerprints", {}).get(name, {})
        if fp.get("sha256") != _sha(path):
            raise StataAssemblyError("A raw source changed after the checked assembly")
        header = _header(path)
        columns[name] = list(header.column_names)
        kinds[name] = {c: "string" if header.readstat_variable_types.get(c) == "string" else "numeric"
                       for c in header.column_names}
        lines += [f"* Input {inventory.index(name) + 1}.", f"use {_path_literal(name)}, clear"]
        _check_source_metadata(lines, header)
        # Promote storage before coalescing/appending so Stata does not round
        # a wider numeric value or truncate a longer string from another source.
        for c, kind in kinds[name].items():
            lines.append(f"recast {'strL' if kind == 'string' else 'double'} {c}")
        if name in flags:
            col = flags[name]
            lines.append(f"generate byte {col} = 1")
            columns[name].append(col)
            kinds[name][col] = "numeric"
        lines += [f'save "`{refs[name]}\'", replace', ""]

    serial = 0
    def temporary(prefix: str) -> str:
        nonlocal serial
        serial += 1
        token = f"gt{serial:05d}"
        lines.append(f"temp{prefix} {token}")
        return token

    def prepared(ref: str, group: dict):
        lines.append(f'use "`{refs[ref]}\'", clear')
        mapping = group.get("renames", {}).get(ref, {})
        _rename(lines, mapping)
        cols = [mapping.get(c, c) for c in columns[ref]]
        types = {mapping.get(c, c): typ for c, typ in kinds[ref].items()}
        for col, values in group.get("tags", {}).items():
            lines.append(f"generate strL {col} = {_expression(values[ref])}")
            cols.append(col)
            types[col] = "string"
        return cols, types

    def fill_flags(cols):
        for flag in flags.values():
            if flag in cols:
                lines.append(f"replace {flag} = 0 if missing({flag})")

    for coverage in plan.get("coverage_checks", []):
        # A precombined-file shortcut is justified by record and value coverage,
        # not by its width. The omitted component is still read and checked.
        source, combined = coverage["component"], coverage["combined"]
        sk, tk = coverage["component_key"], coverage["combined_key"]
        mapping = {**dict(zip(sk, tk)), **coverage["columns"]}
        lines += ["* Confirm that the precombined file preserves its component.",
                  f'use "`{refs[combined]}\'", clear',
                  "keep " + " ".join(dict.fromkeys(mapping.values()))]
        _assert_keys(lines, tk)
        aliases = {}
        # Nonkey values are given temporary names before key alignment. This
        # permits a component name to differ from another combined-file column.
        for source_column, target_column in mapping.items():
            if source_column in sk:
                continue
            alias = temporary("var")
            lines.append(f"rename {target_column} `{alias}'")
            aliases[source_column] = alias
        _rename(lines, dict(zip(tk, sk)))
        prepared_target = temporary("file")
        lines += [f'save "`{prepared_target}\'", replace',
                  f'use "`{refs[source]}\'", clear', "keep " + " ".join(mapping)]
        _assert_keys(lines, sk)
        indicator = temporary("var")
        lines += [f'merge 1:1 {" ".join(sk)} using "`{prepared_target}\'", generate(`{indicator}\')',
                  f"assert `{indicator}' != 1"]
        for column, alias in aliases.items():
            lines.append(f"assert {column} == `{alias}' if `{indicator}' == 3 & !missing({column})")
        lines.append("")

    for index, group in enumerate(plan["groups"], 1):
        ident, operation, inputs = group["id"], group["operation"], group["inputs"]
        if ident not in checks:
            raise StataAssemblyError("A group is missing its checked execution result")
        check = checks[ident]
        lines += [f"* Step {index}: {operation}; {ident}."]
        if operation == "append":
            prepared_paths, cols, types = [], [], {}
            for ref in inputs:
                new, info = prepared(ref, group)
                for col in new:
                    if col not in cols:
                        cols.append(col)
                        types[col] = info[col]
                saved = temporary("file")
                lines.append(f'save "`{saved}\'", replace')
                prepared_paths.append(saved)
            lines.append(f'use "`{prepared_paths[0]}\'", clear')
            for saved in prepared_paths[1:]:
                lines.append(f'append using "`{saved}\'"')
            fill_flags(cols)
            _assert_keys(lines, group["row_key"])
        elif operation == "merge":
            left_cols, left_types = prepared(inputs[0], group)
            left = temporary("file")
            _assert_keys(lines, group["left_key"], unique=group["cardinality"] in {"1:1", "1:m"})
            lines.append(f'save "`{left}\'", replace')
            right_cols, right_types = prepared(inputs[1], group)
            _assert_keys(lines, group["right_key"], unique=group["cardinality"] in {"1:1", "m:1"})
            alignment = dict(zip(group["right_key"], group["left_key"]))
            _rename(lines, alignment)
            right_cols = [alignment.get(c, c) for c in right_cols]
            right_types = {alignment.get(c, c): t for c, t in right_types.items()}
            common = [c for c in left_cols if c in right_cols and c not in group["left_key"]]
            aliases = {}
            for c in common:
                alias = temporary("var")
                aliases[c] = alias
                lines.append(f"rename {c} `{alias}'")
            right = temporary("file")
            lines += [f'save "`{right}\'", replace', f'use "`{left}\'", clear']
            indicator = temporary("var")
            lines.append(f'merge {group["cardinality"]} {" ".join(group["left_key"])} using "`{right}\'", generate(`{indicator}\')')
            for number, label in ((1, "left_only"), (2, "right_only"), (3, "matched")):
                lines += [f"quietly count if `{indicator}' == {number}", f"assert r(N) == {int(check[label])}"]
            lines.append(f"assert {int(check['matched'])} > 0")
            if group.get("unmatched_policy") == "master":
                lines.append(f"drop if `{indicator}' == 2")
            for c, alias in aliases.items():
                if c in flags.values():
                    lines.append(f"replace {c} = max({c}, `{alias}')")
                else:
                    lines += [f"assert {c} == `{alias}' if !missing({c}) & !missing(`{alias}')",
                              f"replace {c} = `{alias}' if missing({c})"]
                lines.append(f"drop `{alias}'")
            lines.append(f"drop `{indicator}'")
            cols = list(dict.fromkeys(left_cols + right_cols))
            types = {**right_types, **left_types}
            fill_flags(cols)
        elif operation == "reshape":
            cols, types = prepared(inputs[0], group)
            ids, activity = group["id_keys"], group["activity_key"]
            varying = list(dict.fromkeys(group["values"] + activity))
            _assert_keys(lines, ids + activity)
            invariants = [c for c in cols if c not in ids + varying]
            for c in invariants:
                if c in flags.values():
                    maximum = temporary("var")
                    lines += [f"bysort {' '.join(ids)}: egen double `{maximum}' = max({c})",
                              f"replace {c} = `{maximum}'", f"drop `{maximum}'"]
                else:
                    lines.append(f"bysort {' '.join(ids)}: assert {c} == {c}[1]")
            slot = temporary("var")
            lines += [f"egen long `{slot}' = group({' '.join(activity)})",
                      f"quietly summarize `{slot}', meanonly",
                      f"assert r(max) == {int(check['slot_count'])}"]
            # Temporary stubs avoid Stata's 32-character limit even when raw
            # names are already long. Slot labels remain data, never script text.
            stubs = {c: f"_gldwide{n:04d}_" for n, c in enumerate(varying, 1)}
            if set(stubs.values()) & set(cols):
                raise StataAssemblyError("An internal reshape stub collides with a raw column")
            _rename(lines, stubs)
            lines.append(f"reshape wide {' '.join(stubs.values())}, i({' '.join(ids)}) j(`{slot}')")
            after, after_types = list(ids) + invariants, {c: types[c] for c in ids + invariants}
            for c in varying:
                for number in range(1, int(check["slot_count"]) + 1):
                    new = engine.reshape_name(c, number)
                    lines.append(f"rename {stubs[c]}{number} {new}")
                    after.append(new)
                    after_types[new] = types[c]
            cols, types = after, after_types
            _assert_keys(lines, ids)
        else:
            raise StataAssemblyError("Unsupported assembly operation")
        if group.get("row_key"):
            _assert_keys(lines, group["row_key"])
        lines.append(f"assert _N == {int(check['rows'])}")
        lines += [f'save "`{refs[ident]}\'", replace', ""]
        columns[ident], kinds[ident] = cols, types

    for spec in plan.get("output_specs", []):
        ident = spec["output"]
        keys = spec["person_key"] + spec["time_key"]
        population = temporary("file")
        for index, entry in enumerate(spec["population"]):
            lines.append(f'use "`{refs[entry["file"]]}\'", clear')
            lines.append("keep " + " ".join(entry["key"]))
            _assert_keys(lines, entry["key"], unique=False)
            _rename(lines, dict(zip(entry["key"], entry["output_key"])))
            for column, value in entry.get("constants", {}).items():
                if isinstance(value, str):
                    lines.append(f"generate strL {column} = {_expression(value)}")
                else:
                    lines.append(f"generate double {column} = {value!r}")
            if index:
                lines.append(f'append using "`{population}\'"')
            _assert_keys(lines, keys, unique=False)
            lines += ["duplicates drop", f'save "`{population}\'", replace']
        lines.append(f'use "`{refs[ident]}\'", clear')
        _assert_keys(lines, keys)
        match = temporary("var")
        lines += [f'merge 1:1 {" ".join(keys)} using "`{population}\'", generate(`{match}\')',
                  f"assert `{match}' == 3", f"drop `{match}'",
                  f'save "`{refs[ident]}\'", replace', ""]

    for ident in plan["outputs"]:
        output = outputs[ident]
        expected = Path(output["path"])
        if expected.is_symlink() or not expected.is_file() or _sha(expected) != output.get("sha256"):
            raise StataAssemblyError("A checked output is missing or changed")
        header = _header(expected)
        if list(header.column_names) != output["columns"] or header.number_rows != output["rows"]:
            raise StataAssemblyError("Output header disagrees with its assembly manifest")
        filename = Path(output["file"]).name
        _path_literal(filename)
        lines += [f'use "`{refs[ident]}\'", clear', f"assert _N == {int(output['rows'])}"]
        keys = output.get("row_key")
        if keys:
            _assert_keys(lines, keys)
        if set(columns[ident]) != set(output["columns"]):
            raise StataAssemblyError("Compiler column inventory disagrees with the checked output")
        lines += ["order " + " ".join(output["columns"]), "quietly describe",
                  f"assert r(k) == {len(output['columns'])}"]
        _metadata(lines, header)
        lines += [f'save "`gld_out\'/{filename}", replace', ""]
    lines += ["tempname gld_receipt", 'file open `gld_receipt\' using "`gld_out\'/completed.txt", write replace',
              'file write `gld_receipt\' "Assembly completed with all assertions passing." _n',
              "file close `gld_receipt'", 'display as result "Assembly completed; outputs are in `gld_out\'."', "exit 0", ""]
    return "\n".join(lines)


def _compare(expected: Path, actual: Path, keys: list[str] | None) -> list[str]:
    left, lm = pyreadstat.read_dta(str(expected), disable_datetime_conversion=True, user_missing=True)
    right, rm = pyreadstat.read_dta(str(actual), disable_datetime_conversion=True, user_missing=True)
    if list(left) != list(right) or len(left) != len(right):
        return ["Stata output differs in columns or row count"]
    order = keys or list(left)
    left = left.sort_values(order, kind="stable", na_position="last").reset_index(drop=True)
    right = right.sort_values(order, kind="stable", na_position="last").reset_index(drop=True)
    failures = []
    for column in left:
        equal = left[column].eq(right[column]) | (left[column].isna() & right[column].isna())
        if not equal.all():
            failures.append(f"Stata output differs in values for {column}")
        for field in ("column_names_to_labels", "variable_value_labels", "original_variable_types"):
            a = (getattr(lm, field) or {}).get(column) or ({} if field == "variable_value_labels" else "")
            b = (getattr(rm, field) or {}).get(column) or ({} if field == "variable_value_labels" else "")
            if a != b:
                failures.append(f"Stata output differs in {field} for {column}")
    return failures


def _batch_command(executable: str | Path, script: str | Path, *, platform: str | None = None) -> list[str]:
    # Windows /b waits for a confirmation dialog. /e exits unattended.
    return [str(executable), "/e" if (platform or os.name) == "nt" else "-b", "do", str(script)]


def verify_do(plan: dict, result: dict, stata_dir: Path, output_dir: Path,
              stata_executable: str | Path, *, timeout: int = 300) -> dict:
    """Run Stata on synthetic or authorized data, returning only aggregate parity.

    Raw Stata logs remain local and are never returned in the report because a
    failed command could have printed data. Each verification uses a fresh folder
    and completion receipt, so a failed run cannot inherit a previous success.
    """
    report = {"status": "failed", "outputs": [], "issues": []}
    try:
        exe = Path(stata_executable)
        if not exe.is_file():
            raise StataAssemblyError("Stata executable was not found")
        root = Path(output_dir)
        root.mkdir(parents=True, exist_ok=True)
        if root.is_symlink():
            raise StataAssemblyError("Verification directory must not be a symlink")
        run = Path(tempfile.mkdtemp(prefix=".stata-verification-", dir=root))
        script = run / "verify.do"
        script.write_text(generate_do(plan, result, stata_dir, run), encoding="utf-8")
        report["verification_dir"] = str(run)
        env = dict(os.environ)
        env["STATATMP"] = str(run)
        options = {}
        if os.name == "nt":
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
            options.update(startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW)
        completed = subprocess.run(_batch_command(exe, script.name), cwd=run, env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=timeout, check=False, **options)
        receipt = run / "stata-reproduced" / "completed.txt"
        if completed.returncode or not receipt.is_file():
            raise StataAssemblyError("Stata did not complete all assembly assertions; inspect the local verification log")
        for output in result["outputs"]:
            if _sha(Path(output["path"])) != output["sha256"]:
                raise StataAssemblyError("A checked Python output changed during Stata verification")
            actual = run / "stata-reproduced" / Path(output["file"]).name
            if not actual.is_file():
                raise StataAssemblyError("Stata did not write every expected output")
            issues = _compare(Path(output["path"]), actual, output.get("row_key"))
            report["issues"].extend({"severity": "blocking", "message": text} for text in issues)
            report["outputs"].append({"id": output["id"], "path": str(actual),
                                      "rows": output["rows"], "matched": not issues})
        actual_sources = {p.name for p in Path(stata_dir).iterdir() if p.suffix.lower() == ".dta"}
        if actual_sources != set(result["source_fingerprints"]) or any(
                _sha(Path(stata_dir) / name) != fp["sha256"]
                for name, fp in result["source_fingerprints"].items()):
            raise StataAssemblyError("Raw source inventory or bytes changed during Stata verification")
        if not report["issues"]:
            report["status"] = "verified"
    except subprocess.TimeoutExpired:
        report["issues"].append({"severity": "blocking", "message": "Stata verification exceeded its time limit"})
    except StataAssemblyError as exc:
        report["issues"].append({"severity": "blocking", "message": str(exc)})
    except Exception as exc:
        report["issues"].append({"severity": "blocking", "message": f"{type(exc).__name__}: Stata verification failed; no respondent values are included"})
    return report
