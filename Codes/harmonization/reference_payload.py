"""The reference payload of a harmonization run, and the match record of a card.

Added (2026-11-12, reference payload). Owner, 2026-11-12: "if we give the
find agent or fill agent a new role, it will look at the harmonization from
the previous year, and that reference do file is used as a refernece to
harmonize the current/target survey".

The command harmonization does not change. At the start of a run, code looks
for the reference: the newest earlier year of the same country and survey
that has a GLD do-file and its harmonized .dta, at most 3 years before the
target. With no reference, the run is the run of before.

With a reference, this module gives the run four things. It makes no model
call and no network call.

- build reads the reference do-file as text (reference_reader) and makes the
  reference payload: one entry for each GLD variable that has a block. An
  entry holds the block with its notes, the helper lines, the lines that
  change an input, each input with its role and its profile in the reference
  year, and the run record of the reference year when there is one. The
  payload also holds the value of icls_v, isic_version and isco_version in
  the reference harmonized .dta.
- fallback_entries gives a variable whose Find failed or found no source the
  columns of the reference block that assembled.dta still holds, so the
  variable stays in the Fill.
- with_payload puts the entries of the variables of one Fill into its
  evidence.
- match_record makes the match record of one accepted proposal. The Fill
  agent gives the pairs, the judgment of the labels, the result and the note.
  Code adds the facts of the two profiles and the extent of the match.

A missing or invalid match record never blocks a proposal. The card then
says that the agent gave no match record.
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

HERE = Path(__file__).resolve().parent

FORMAT = "gld-reference-payload/1"
PAYLOAD_NAME = "reference-payload.json"
MATCH_NAME = "match-record.json"
SCHEMA_PATH = HERE / "schemas" / "match-record.schema.json"
# The key of the payload entries in the find of one Fill, the key of the same
# entries in the evidence of the Fill, and the optional submit argument.
FIND_KEY = "reference_payload"
EVIDENCE_KEY = "reference_harmonization"
MATCH_ARGUMENT = "reference_match"
# Owner, 2026-11-12: "the year is not more than 3 years ago".
MAX_YEARS = 3

MATCHES = ("same", "same_with_differences", "semantic", "none")
LABELS = ("same", "semantic", "different")
RESULTS = ("kept", "kept_with_changes", "not_used")
VERSION_RESULTS = ("same", "changed", "not_sure")
KEPT = ("kept", "kept_with_changes")
# The standard of a GLD variable and the constant that holds its version.
STANDARDS = (
    (re.compile(r"^(?:lstatus(?:_year)?|icls_v)$"), "ICLS", "icls_v"),
    (re.compile(r"^(?:industrycat_isic|industrycat10|industrycat4)(?:_2)?(?:_year)?$"),
     "ISIC", "isic_version"),
    (re.compile(r"^(?:occup_isco|occup)(?:_2)?(?:_year)?$"), "ISCO", "isco_version"),
)
VERSION_CONSTANTS = ("icls_v", "isic_version", "isco_version")
ROLE_ORDER = {"value": 0, "condition": 1, "helper": 2, "context": 3, "not_placed": 4}

NO_RUN_RECORDS = "The reference has no run records."
RUN_LINE = "The reference is {name}, {gap} {years} before the target."
USED_COLUMNS = (" The reference {name} used {columns} for this variable. This dataset "
                "does not have {them} with the same name and label.")
LEAD = {"kept": "Kept from {year}.", "kept_with_changes": "Kept from {year} with changes.",
        "not_used": "The code of {year} is not used."}
NOT_GIVEN = "The agent gave no match record for the reference {name}."
KEPT_WITHOUT_SAME = ("The agent kept the reference code, but the {standard} version check "
                     "gives {result}.")
NO_VERSION_CHECK = "The agent gave no version check."
VERSION_BY_CODE = ("Code set {constant} to {target} for this year. The reference has "
                   "{reference}.")
# CHANGED (2026-11-12, section 10): the agent said "kept", but code found a
# difference of type or codes in an input, so the result is kept_with_changes.
FORCED_CHANGES = ("The agent said kept, but {names} {verb} a difference of type or "
                  "codes. The result is kept with changes.")

# Added (2026-11-12, section 10): the first payload of the Fill of a
# second-job variable is the card of its primary counterpart in the same run.
# The keys mirror those of the reference of an earlier year, so the Fill can
# hold both payloads.
PRIMARY_FIND_KEY = "primary_payload"
PRIMARY_EVIDENCE_KEY = "primary_card"
# The record of the primary card that a second-job proposal was built from,
# beside its proposal.json. The card compares it with the primary card of now.
PRIMARY_NAME = "primary-card.json"
PRIMARY_DECISIONS = (("approval.json", "approved"), ("missing.json", "set to missing"),
                     ("skip.json", "skipped"))
# The fallback note of a match record against a primary card.
PRIMARY_LEAD = {"kept": "Same logic as {year}.",
                "kept_with_changes": "Same logic as {year}, with changes.",
                "not_used": "The logic of {year} is not used."}
PRIMARY_NONE = ("{variable}: the card of {primary} has no proposal ({state}). The fill "
                "runs as for a variable with no primary card.")
PRIMARY_BUILT = "Built from the {state} card of {primary}."
PRIMARY_CHANGED = ("The card of {primary} changed after this card was built from it. "
                   "Check that this card still follows the logic of {primary}.")


# ---------------------------------------------------------------------------
# the reference of a target survey
# ---------------------------------------------------------------------------


def find_reference(target: Path | str) -> dict[str, Any] | None:
    """The reference of a target survey folder, or None.

    Code reads the other survey folders of the country folder. A folder
    counts when it holds the same country and the same survey name, an
    earlier year at most MAX_YEARS before the target, a GLD do-file in
    Programs and the harmonized .dta of that do-file. The newest such year
    is the reference. A year with raw data only does not count."""
    import compare_gate  # noqa: PLC0415 - loaded only in a run
    import compare_inventory  # noqa: PLC0415

    survey = compare_inventory.resolve_survey(target)
    if survey is None:
        return None
    best: dict[str, Any] | None = None
    try:
        folders = sorted(survey.container.parent.iterdir())
    except OSError:
        return None
    for folder in folders:
        if folder == survey.container or folder.is_symlink() or not folder.is_dir():
            continue
        other = compare_inventory.resolve_survey(folder)
        if other is None or other.country.casefold() != survey.country.casefold() \
                or other.survey.casefold() != survey.survey.casefold():
            continue
        gap = survey.year - other.year
        if not 1 <= gap <= MAX_YEARS or (best is not None and other.year <= best["year"]):
            continue
        for gld in sorted(other.harmonized, key=compare_inventory._versions, reverse=True):
            do_file = compare_inventory.reference_do_file(gld)
            harmonized = compare_gate.harmonized_file(gld, do_file) if do_file else None
            if harmonized is None:
                continue
            master = compare_inventory.gld_folders.matching_master(gld, other.masters) \
                or (max(other.masters, key=compare_inventory._versions)
                    if other.masters else None)
            best = {"name": other.name, "year": other.year, "years_before": gap,
                    "survey_folder": str(other.container), "gld_folder": str(gld),
                    "do_file": str(do_file), "harmonized_dta": str(harmonized),
                    "raw_master": str(master) if master is not None else None}
            break
    return best


def run_line(payload: Mapping[str, Any]) -> str:
    """The line of the run page, for example "The reference is GMB_2023_LFS,
    2 years before the target."."""
    gap = int(payload["years_before"])
    return RUN_LINE.format(name=payload["reference_survey"], gap=gap,
                           years="year" if gap == 1 else "years")


# ---------------------------------------------------------------------------
# the profiles
# ---------------------------------------------------------------------------


def _code(value: Any, numeric: bool) -> str:
    text = str(value)
    if numeric:
        try:
            number = float(text)
            if number == int(number):
                return str(int(number))
        except (ValueError, OverflowError):
            pass
    return text


def small_profile(row: Mapping[str, Any],
                  category: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The profile of one column for the payload and the match record: the
    name, the label, string or numeric, the profile type, the distinct count,
    and the codes with their value labels when the profiler lists them.

    ``row`` is a column row of the profiler (payload_builder._frame_profiles)
    and ``category`` is its categorical row. Both years use this form."""
    storage = str(row.get("storage_type") or "")
    found: dict[str, Any] = {
        "name": str(row.get("variable") or row.get("name") or ""),
        "label": str(row.get("variable_label") or ""),
        "type": "string" if storage.lower().startswith("str") else "numeric",
        "profile_type": str(row.get("rule_based_type") or ""),
        "categorical": bool(row.get("has_categorical_profile")),
        "distinct": int(row.get("distinct_nonmissing") or 0),
    }
    if isinstance(category, Mapping) and category.get("status") == "enumerated":
        numeric = category.get("kind") != "string"
        found["codes"] = [{"value": _code(item.get("raw_value"), numeric),
                           "label": str(item.get("value_label") or "")}
                          for item in category.get("values") or []
                          if isinstance(item, Mapping)]
    return found


def _read_columns(path: Path, names: list[str]):
    """Only the named columns of one .dta or .sav file."""
    import pyreadstat  # noqa: PLC0415
    import python_profiles  # noqa: PLC0415

    reader = pyreadstat.read_dta if path.suffix.lower() == ".dta" else pyreadstat.read_sav
    try:
        return reader(str(path), usecols=list(names), disable_datetime_conversion=True)
    except UnicodeDecodeError:
        return reader(str(path), usecols=list(names), disable_datetime_conversion=True,
                      encoding=python_profiles.FALLBACK_ENCODING)


def _file_key(text: str) -> str:
    return Path(str(text).replace("\\", "/")).name.casefold()


def reference_profiles(pairs: Iterable[Mapping[str, Any]],
                       data_files: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The profile of each raw input of the blocks, read from the raw files
    of the reference year with the profiler of Codes/varprofile.

    An input comes from the file that its block names, else from the first
    loaded file that holds it. A file that code cannot read gives no profile,
    and the payload then holds the input with its name and role only."""
    import compare_inventory  # noqa: PLC0415 - it puts Codes/varprofile on the path
    import payload_builder  # noqa: PLC0415
    import python_profiles  # noqa: PLC0415

    wanted: dict[str, set[str]] = {}
    for pair in pairs:
        for item in pair.get("source_variables") or []:
            hints = wanted.setdefault(item["name"], set())
            if item.get("data_file"):
                hints.add(_file_key(item["data_file"]))
    files = [row for row in data_files if row.get("found")]
    names_of: dict[str, set[str]] = {}
    for row in files:
        try:
            names_of[row["resolved_path"]] = set(compare_inventory.read_dataset(
                Path(row["resolved_path"]), "raw").names)
        except Exception:  # noqa: BLE001 - the file gives no profile
            names_of[row["resolved_path"]] = set()
    by_file: dict[str, list[str]] = {}
    for name, hints in wanted.items():
        holders = [row for row in files if name in names_of[row["resolved_path"]]]
        hinted = [row for row in holders
                  if hints & {_file_key(row["path"]), _file_key(row["resolved_path"])}]
        holder = (hinted or holders or [None])[0]
        if holder is not None:
            by_file.setdefault(holder["resolved_path"], []).append(name)
    found: dict[str, dict[str, Any]] = {}
    for path_text, names in by_file.items():
        path = Path(path_text)
        try:
            frame, meta = _read_columns(path, names)
            records = python_profiles._profile_frame(frame, meta, path, path.name)
            rows, categories = payload_builder._frame_profiles(frame, meta, records,
                                                               row_key=[])
        except Exception:  # noqa: BLE001 - the file gives no profile
            continue
        by_category = {str(item["variable"]): item for item in categories}
        for row in rows:
            name = str(row["variable"])
            found[name] = small_profile(row, by_category.get(name))
        del frame
    return found


def reference_versions(harmonized: Path | str) -> dict[str, Any]:
    """The value of icls_v, isic_version and isco_version in the reference
    harmonized .dta, for each constant that holds one value."""
    import pyreadstat  # noqa: PLC0415

    found: dict[str, Any] = {}
    try:
        _, meta = pyreadstat.read_dta(str(harmonized), metadataonly=True)
        names = [name for name in VERSION_CONSTANTS if name in meta.column_names]
        if not names:
            return found
        frame, _ = pyreadstat.read_dta(str(harmonized), usecols=names)
    except Exception:  # noqa: BLE001 - the payload then has no reference version
        return found
    for name in names:
        values = [value for value in frame[name].dropna().unique().tolist()
                  if str(value).strip()]
        if len(values) != 1:
            continue
        value = values[0]
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        found[name] = value if isinstance(value, (int, float, str)) else str(value)
    return found


# ---------------------------------------------------------------------------
# the run records of the reference year
# ---------------------------------------------------------------------------


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None


def run_records(gld_folder: Path | str) -> dict[str, dict[str, Any]]:
    """The run record of each GLD variable of the reference year that has a
    decision of the person: the decision, the explanation and the limitations
    of the proposal, the message that the person gave in the card
    conversation, and the do-file notes.

    The records are in Work/harmonization/variables of the reference GLD
    folder. A reference that an old do-file made by hand has none."""
    root = Path(gld_folder) / "Work" / "harmonization" / "variables"
    found: dict[str, dict[str, Any]] = {}
    try:
        folders = sorted(path for path in root.iterdir() if path.is_dir())
    except OSError:
        return found
    for folder in folders:
        pointer = _json(folder / "current.json")
        name = pointer.get("attempt_id") if isinstance(pointer, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            continue
        attempt = folder / "attempts" / name
        decision = next((label for file, label in (
            ("approval.json", "approved"), ("missing.json", "set to missing"),
            ("skip.json", "skipped")) if (attempt / file).is_file()), None)
        if decision is None:
            continue
        record: dict[str, Any] = {"decision": decision}
        proposal = _json(attempt / "proposal.json")
        if isinstance(proposal, dict):
            construction = proposal.get("construction")
            text = construction.get("explanation") if isinstance(construction, dict) else None
            if isinstance(text, str) and text.strip():
                record["explanation"] = text.strip()
            limits = [str(item.get("issue")).strip()
                      for item in proposal.get("limitations") or []
                      if isinstance(item, dict) and str(item.get("issue") or "").strip()]
            if limits:
                record["limitations"] = limits
        task = _json(attempt / "task.json")
        said = task.get("human_review_feedback") if isinstance(task, dict) else None
        if isinstance(said, str) and said.strip():
            record["person_message"] = said.strip()
        notes = _json(folder / "do-file-notes.json")
        listed = notes.get("notes") if isinstance(notes, dict) else None
        if isinstance(listed, list) and listed:
            record["do_file_notes"] = [str(note) for note in listed]
        found[folder.name] = record
    return found


# ---------------------------------------------------------------------------
# the payload
# ---------------------------------------------------------------------------


def _reader_folder(reference: Mapping[str, Any], text: str) -> dict[str, Any]:
    """The folder record that reference_reader reads: the do-file, the
    harmonized .dta and one row for each file that the do-file loads from
    the raw master of the reference."""
    import compare_inventory  # noqa: PLC0415
    import compare_logic  # noqa: PLC0415

    do_file = Path(reference["do_file"])
    master = Path(reference["raw_master"]) if reference.get("raw_master") else None
    files: list[dict[str, Any]] = []
    if master is not None and master.is_dir():
        logic = compare_logic.Logic(
            text, do_file, master,
            lambda path: compare_inventory.read_dataset(path, path.parent.name), ())
        for load in logic.loads:
            if load.tempfile:
                continue
            row: dict[str, Any] = {"path": load.path_text, "load_line": load.line,
                                   "command": load.command, "lookup": load.lookup,
                                   "found": load.path is not None}
            if load.path is not None:
                row["resolved_path"] = str(load.path)
            files.append(row)
    return {"id": reference["name"], "year": reference["year"],
            "do_file_path": str(do_file),
            "harmonized_dta_path": reference["harmonized_dta"],
            "survey_metadata": {"data_files": files, "variables": []}}


def _lines_text(numbers: Iterable[int], lines: Sequence[str], ends: Mapping[int, int],
                skip: Iterable[int] = ()) -> str:
    """The physical lines of the do-file with these numbers, in file order.
    A statement that continues on the next lines comes whole."""
    held: set[int] = set()
    for number in numbers:
        held.update(range(int(number), int(ends.get(int(number), number)) + 1))
    held -= set(skip)
    return "\n".join(lines[number - 1] for number in sorted(held)
                     if 0 < number <= len(lines))


def _inputs(pair: Mapping[str, Any], profiles: Mapping[str, Mapping[str, Any]],
            raw_found: bool) -> list[dict[str, Any]]:
    """The inputs of one block, one row for each name, with the role that
    decides the value first. With no raw file of the reference year, code
    cannot place a name, so each name that the block reads is an input with
    the role not_placed and no profile."""
    held: dict[str, dict[str, Any]] = {}
    for item in pair.get("source_variables") or []:
        name = item["name"]
        kept = held.get(name)
        if kept is None or ROLE_ORDER[item["role"]] < ROLE_ORDER[kept["role"]]:
            held[name] = {"name": name, "role": item["role"],
                          **({"via": item["via"]} if item.get("via") else {})}
    if not raw_found:
        for name in pair.get("unknown_names") or []:
            held.setdefault(name, {"name": name, "role": "not_placed"})
    for name, row in held.items():
        row["profile"] = copy.deepcopy(profiles[name]) if name in profiles else None
    return list(held.values())


def build(reference: Mapping[str, Any]) -> dict[str, Any]:
    """The reference payload of one reference (find_reference).

    Code reads the do-file as text and never runs it. An old do-file with no
    run record still gives its blocks."""
    import compare_logic  # noqa: PLC0415
    import reference_reader  # noqa: PLC0415

    do_file = Path(reference["do_file"])
    text = compare_logic.read_do_text(do_file)
    folder = _reader_folder(reference, text)
    reader = reference_reader.make_reader(folder, text=text)
    pairs = reference_reader.read_do_file(folder, reader=reader)
    for step in (reference_reader.place_names, reference_reader.later_lines,
                 reference_reader.find_cross_writes, reference_reader.find_input_changes,
                 reference_reader.place_helpers):
        pairs = step(pairs, folder, reader=reader)
    lines = text.splitlines()
    ends = {item.line.number: item.line.end for item in reader.parsed}
    files = folder["survey_metadata"]["data_files"]
    raw_found = any(row.get("found") for row in files)
    profiles = reference_profiles(pairs, files)
    records = run_records(reference["gld_folder"])
    variables: dict[str, Any] = {}
    for pair in pairs:
        if not pair.get("has_block"):
            continue
        variable = pair["gld_variable"]
        block = {number for first, last in pair.get("block_lines") or []
                 for number in range(int(first), int(last) + 1)}
        entry: dict[str, Any] = {"code_block": _lines_text(block, lines, {})}
        for key, numbers in (
                ("helper_lines", [number for helper in pair.get("helpers") or []
                                  for number in helper.get("lines") or []]),
                ("input_change_lines", [item["line"] for item
                                        in pair.get("input_change_lines") or []]),
                ("later_lines", pair.get("later_lines") or [])):
            held = _lines_text(numbers, lines, ends, skip=block)
            if held:
                entry[key] = held
        entry["inputs"] = _inputs(pair, profiles, raw_found)
        parents = list(pair.get("gld_parents") or [])
        if parents:
            entry["gld_parents"] = parents
        if variable in records:
            entry["run_record"] = records[variable]
        variables[variable] = entry
    return {
        "format": FORMAT,
        "reference_survey": reference["name"],
        "reference_year": int(reference["year"]),
        "years_before": int(reference["years_before"]),
        "do_file": do_file.name,
        "versions": reference_versions(reference["harmonized_dta"]),
        **({} if records else {"run_records": NO_RUN_RECORDS}),
        "variables": variables,
    }


def payload_path(harmonization_root: Path | str) -> Path:
    """Work/harmonization/reference-payload.json of the target."""
    return Path(harmonization_root) / PAYLOAD_NAME


def save(harmonization_root: Path | str, payload: Mapping[str, Any]) -> Path:
    path = payload_path(harmonization_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    held = path.with_name(path.name + ".tmp")
    held.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    os.replace(held, path)
    return path


def load(harmonization_root: Path | str) -> dict[str, Any] | None:
    """The saved payload of the target, or None."""
    found = _json(payload_path(harmonization_root))
    if not isinstance(found, dict) or found.get("format") != FORMAT \
            or not isinstance(found.get("variables"), dict):
        return None
    return found


# ---------------------------------------------------------------------------
# what the run takes from the payload
# ---------------------------------------------------------------------------


def _same_label(one: str, two: str) -> bool | None:
    import compare_typology  # noqa: PLC0415

    return compare_typology.same_label(one, two)


def same_columns(entry: Mapping[str, Any], columns: Mapping[str, str]) -> list[str]:
    """The inputs of one reference block that assembled.dta holds with the
    same name and the same label. ``columns`` gives the label of each column
    of assembled.dta. An input with an empty label on one side, or with no
    profile, counts by its name."""
    found: list[str] = []
    for item in entry.get("inputs") or []:
        name = item.get("name")
        if name not in columns or name in found:
            continue
        profile = item.get("profile")
        label = profile.get("label") if isinstance(profile, Mapping) else ""
        if _same_label(str(label or ""), str(columns[name] or "")) is not False:
            found.append(name)
    return found


def fallback_entries(payload: Mapping[str, Any], names: Iterable[str],
                     find: Mapping[str, Any] | None,
                     columns: Mapping[str, str]) -> dict[str, dict[str, Any]]:
    """One Find entry for each of ``names`` that has no source in ``find``
    and whose reference block has an input in assembled.dta.

    A name has no source when the find has no entry for it (a failed Find)
    or when its entry says no_source. Owner, 2026-11-12: "if you only have
    fill and fill uses the packet from find, and find does not run there,
    then fill does not run for that variable"."""
    shortlist = find.get("shortlist") if isinstance(find, Mapping) else None
    shortlist = shortlist if isinstance(shortlist, Mapping) else {}
    entries: dict[str, dict[str, Any]] = {}
    for name in names:
        held = shortlist.get(name)
        if isinstance(held, Mapping) and not held.get("no_source"):
            continue
        entry = (payload.get("variables") or {}).get(name)
        found = same_columns(entry, columns) if isinstance(entry, Mapping) else []
        if found:
            entries[name] = {"columns": found, "question_ids": []}
    return entries


def _listed(names: Sequence[str]) -> str:
    names = [str(name) for name in names]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def used_text(payload: Mapping[str, Any] | None, variable: str) -> str:
    """One sentence for the unresolved card of a variable with no reference
    input in this dataset: the columns that the reference used. "" when the
    run has no reference or the block reads no column."""
    entry = (payload.get("variables") or {}).get(variable) if payload else None
    names = [item["name"] for item in (entry or {}).get("inputs") or []]
    if not names:
        return ""
    one = len(names) == 1
    return USED_COLUMNS.format(
        name=payload["reference_survey"],
        columns=("the column " if one else "the columns ") + _listed(names),
        them="it" if one else "them")


def standard_of(variable: str) -> tuple[str, str] | None:
    """The standard of a GLD variable and the constant of its version, for
    example ("ISIC", "isic_version"), or None."""
    for pattern, standard, constant in STANDARDS:
        if pattern.match(variable):
            return standard, constant
    return None


def version_entry(payload: Mapping[str, Any], variable: str,
                  versions: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """The version check of one variable in the evidence of the Fill.

    For the labor status variables, the agent assesses the ICLS version. For
    the industry and occupation variables, code sets isic_version and
    isco_version from the codes of this year. When ``versions`` holds that
    value, code compares it with the reference version and gives the result
    same or changed. Else the agent assesses."""
    found = standard_of(variable)
    if found is None:
        return None
    standard, constant = found
    reference = (payload.get("versions") or {}).get(constant)
    check: dict[str, Any] = {"standard": standard, "reference_version": reference}
    target = (versions or {}).get(constant)
    if constant != "icls_v" and target is not None and reference is not None:
        same = str(target).strip().casefold() == str(reference).strip().casefold()
        check.update(target_version=target, result="same" if same else "changed",
                     evidence=VERSION_BY_CODE.format(constant=constant, target=target,
                                                     reference=reference))
    return check


def with_payload(find: Mapping[str, Any], payload: Mapping[str, Any] | None,
                 variables: Iterable[str], *, versions: Mapping[str, Any] | None = None,
                 fallback: Iterable[str] = ()) -> Mapping[str, Any]:
    """The find of one Fill with the payload entries of its variables under
    FIND_KEY. With no reference, or no entry, the find is the same object."""
    if payload is None:
        return find
    fallback = set(fallback)
    held: dict[str, Any] = {}
    for variable in variables:
        entry = (payload.get("variables") or {}).get(variable)
        if not isinstance(entry, Mapping):
            continue
        entry = copy.deepcopy(dict(entry))
        check = version_entry(payload, variable, versions)
        if check is not None:
            entry["version_check"] = check
        if variable in fallback:
            entry["columns_from_reference"] = True
        held[variable] = entry
    if not held:
        return find
    result = dict(find)
    result[FIND_KEY] = {
        "reference_survey": payload["reference_survey"],
        "reference_year": payload["reference_year"],
        **({"run_records": payload["run_records"]} if "run_records" in payload else {}),
        "variables": held,
    }
    return result


# ---------------------------------------------------------------------------
# the match record
# ---------------------------------------------------------------------------


def take_match(arguments: Any) -> tuple[Any, Any]:
    """A copy of the submit arguments without MATCH_ARGUMENT, and the value
    of that argument (None when the agent gave none). It never refuses."""
    if not isinstance(arguments, Mapping) or MATCH_ARGUMENT not in arguments:
        return arguments, None
    rest = {key: value for key, value in arguments.items() if key != MATCH_ARGUMENT}
    return rest, arguments[MATCH_ARGUMENT]


def _label_key(text: str) -> str:
    import compare_typology  # noqa: PLC0415

    return compare_typology.normalize(text)


def compare_codes(reference: Mapping[str, Any] | None,
                  target: Mapping[str, Any] | None) -> dict[str, list[Any]]:
    """The code facts of one pair of profiles.

    A lost code is a reference code that the target does not hold. An added
    code is a target code that the reference does not hold. A renumbered
    code has the same value label under another code. A relabeled code has
    the same code and another value label. A code of a renumbering is
    neither lost, added nor relabeled. Code compares only two profiles that
    both list their codes."""
    facts: dict[str, list[Any]] = {"lost": [], "added": [], "renumbered": [],
                                   "relabeled": []}
    if not reference or not target or "codes" not in reference or "codes" not in target:
        return facts
    ref = {str(item["value"]): str(item.get("label") or "") for item in reference["codes"]}
    tgt = {str(item["value"]): str(item.get("label") or "") for item in target["codes"]}
    by_label: dict[str, list[str]] = {}
    for code, label in ref.items():
        if label.strip():
            by_label.setdefault(_label_key(label), []).append(code)
    moved_from: set[str] = set()
    moved_to: set[str] = set()
    for code, label in tgt.items():
        if not label.strip() or _same_label(label, ref.get(code, "")) is True:
            continue
        hits = [hit for hit in by_label.get(_label_key(label), [])
                if hit != code and _same_label(tgt.get(hit, ""), label) is not True]
        if len(hits) == 1 and hits[0] not in moved_from:
            facts["renumbered"].append({"reference": hits[0], "target": code,
                                        "label": label})
            moved_from.add(hits[0])
            moved_to.add(code)
    facts["lost"] = [code for code in ref if code not in tgt and code not in moved_from]
    facts["added"] = [code for code in tgt if code not in ref and code not in moved_to]
    for code, label in tgt.items():
        if code not in ref or code in moved_to or code in moved_from:
            continue
        if ref[code].strip() and label.strip() and _same_label(ref[code], label) is False:
            facts["relabeled"].append({"code": code, "reference_label": ref[code],
                                       "target_label": label})
    return facts


def _pair_facts(reference: Mapping[str, Any] | None,
                target: Mapping[str, Any] | None) -> dict[str, Any]:
    """The facts that code reads from the two profiles of one pair."""
    def both(key: str) -> dict[str, Any]:
        one = reference.get(key) if reference else None
        two = target.get(key) if target else None
        return {"reference": one, "target": two,
                "same": one is not None and two is not None and one == two}

    distinct = both("distinct")
    return {"type": both("type"), "categorical": both("categorical"),
            "distinct_values": {"reference": distinct["reference"],
                                "target": distinct["target"]},
            "codes": compare_codes(reference, target)}


def _differs(facts: Mapping[str, Any]) -> bool:
    """True when the type, the categorical type or the codes of a pair
    differ. Two profiles that code cannot compare do not differ."""
    for key in ("type", "categorical"):
        held = facts[key]
        if held["reference"] is not None and held["target"] is not None \
                and not held["same"]:
            return True
    return any(facts["codes"].values())


_VALIDATOR: Any = None


def schema_errors(record: Any) -> list[str]:
    """The errors of one record against schemas/match-record.schema.json."""
    global _VALIDATOR
    if _VALIDATOR is None:
        from jsonschema import Draft202012Validator  # noqa: PLC0415

        _VALIDATOR = Draft202012Validator(
            json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    found = sorted(_VALIDATOR.iter_errors(record), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(str(part) for part in error.absolute_path) or '(top)'}: "
            f"{error.message}" for error in found]


def not_given(variable: str, reference_survey: str, problem: str) -> dict[str, Any]:
    """The record of a variable whose agent gave no valid match record."""
    return {"gld_variable": variable, "reference_survey": reference_survey,
            "given": False, "problem": problem}


def _given_problem(given: Any) -> str | None:
    """Why the part of the agent is not usable, or None."""
    if given is None:
        return "The submit call had no reference_match."
    if not isinstance(given, Mapping):
        return "reference_match is not an object."
    if given.get("result") not in RESULTS:
        return "reference_match has no valid result."
    inputs = given.get("inputs", [])
    if not isinstance(inputs, list):
        return "The inputs of reference_match are not a list."
    for item in inputs:
        if not isinstance(item, Mapping) or not isinstance(item.get("reference"), str) \
                or not item["reference"].strip():
            return "An input of reference_match names no reference input."
        if item.get("match") not in MATCHES:
            return f"The input {item['reference']} of reference_match has no valid match."
        if item.get("target") is not None and not isinstance(item.get("target"), str):
            return f"The target of the input {item['reference']} is not a column name."
    return None


def match_record(entry: Mapping[str, Any], given: Any,
                 target_profile: Callable[[str], Mapping[str, Any] | None], *,
                 variable: str, reference_survey: str,
                 reference_year: int | str | None = None,
                 lead: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The match record of one accepted proposal.

    ``entry`` is the payload entry of the variable in the evidence of the
    Fill. ``given`` is the reference_match of the submit call: the pairs,
    the judgment of each label, the match, the result, the version check and
    the note. ``target_profile`` gives the profile of one column of
    assembled.dta (small_profile), or None.

    Code fills the type, the categorical type, the distinct counts and the
    codes from the two profiles. It changes a match "same" to
    "same_with_differences" when the type or the codes differ. It sets the
    extent: full when every input is "same", partial when at least one input
    matches, else none. A part of the agent that is missing or not valid
    gives the record of not_given, and nothing stops.

    CHANGED (2026-11-12, section 10): code changes a "kept" of the agent to
    kept_with_changes when it moved the match of an input away from "same",
    and the record gets a flag. ``lead`` gives the note when the agent gave
    none (PRIMARY_LEAD for a primary card, where ``reference_year`` is the
    name of the primary variable)."""
    problem = _given_problem(given)
    if problem is not None:
        return not_given(variable, reference_survey, problem)
    profiles = {item["name"]: item.get("profile") for item in entry.get("inputs") or []}
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    listed = [dict(item) for item in given.get("inputs") or []]
    listed += [{"reference": name, "target": None, "match": "none"}
               for name in profiles
               if name not in {item["reference"] for item in listed}]
    for item in listed:
        name = item["reference"].strip()
        if name in seen:
            continue
        seen.add(name)
        target = item.get("target")
        target = target.strip() if isinstance(target, str) and target.strip() else None
        match = item["match"]
        tgt = target_profile(target) if target is not None and match != "none" else None
        if tgt is None:
            target, match = None, "none"
        ref = profiles.get(name)
        facts = _pair_facts(ref if isinstance(ref, Mapping) else None, tgt)
        if match == "same" and _differs(facts):
            match = "same_with_differences"
        label = item.get("label") if item.get("label") in LABELS else None
        if target is None:
            label = "different"
        elif label is None:
            same = _same_label(str((ref or {}).get("label") or ""),
                               str(tgt.get("label") or ""))
            label = "same" if same is True else "different"
        items.append({"reference": name, "target": target, "match": match,
                      "name": "same" if target == name else "changed",
                      "label": label, **facts})
    result = given["result"]
    flags: list[str] = []
    # CHANGED (2026-11-12, section 10): an input whose match code moved from
    # "same" to "same_with_differences" means that the logic does not apply
    # as it is, so a "kept" of the agent becomes kept_with_changes.
    forced = [item["reference"] for item in items
              if item["match"] == "same_with_differences"
              and next((said["match"] for said in listed
                        if said["reference"].strip() == item["reference"]), None) == "same"]
    if result == "kept" and forced:
        result = "kept_with_changes"
        flags.append(FORCED_CHANGES.format(names=_listed(forced),
                                           verb="has" if len(forced) == 1 else "have"))
    if not items:
        extent = "full" if result == "kept" else "none"
    elif all(item["match"] == "same" for item in items):
        extent = "full"
    else:
        extent = "partial" if any(item["match"] != "none" for item in items) else "none"
    version = None
    planned = entry.get("version_check")
    if isinstance(planned, Mapping):
        said = given.get("version_check")
        said = said if isinstance(said, Mapping) else {}
        if planned.get("result") in VERSION_RESULTS:
            outcome, evidence = planned["result"], str(planned.get("evidence") or "")
        elif said.get("result") in VERSION_RESULTS:
            outcome = said["result"]
            evidence = str(said.get("evidence") or "").strip() or NO_VERSION_CHECK
        else:
            outcome, evidence = "not_sure", NO_VERSION_CHECK
        version = {"standard": planned.get("standard"),
                   "reference_version": planned.get("reference_version"),
                   "result": outcome, "evidence": evidence}
        if result in KEPT and outcome != "same":
            flags.append(KEPT_WITHOUT_SAME.format(standard=planned.get("standard"),
                                                  result=outcome.replace("_", " ")))
    note = given.get("note")
    note = " ".join(note.split()) if isinstance(note, str) else ""
    if not note:
        note = (lead or LEAD)[result].format(year=reference_year or "the reference year")
    record = {"gld_variable": variable, "reference_survey": reference_survey,
              "inputs": items, "version_check": version, "extent": extent,
              "result": result, "note": note,
              **({"flags": flags} if flags else {})}
    errors = schema_errors(record)
    if errors:
        return not_given(variable, reference_survey,
                         "The match record did not pass its schema: " + errors[0])
    return record


def read_record(attempt: Path | str) -> dict[str, Any] | None:
    """The match record of an attempt folder, or None when it has none or
    the file does not pass the schema."""
    found = _json(Path(attempt) / MATCH_NAME)
    if not isinstance(found, dict) or schema_errors(found):
        return None
    return found


def _codes_words(codes: Sequence[Any]) -> tuple[str, str]:
    codes = [str(code) for code in codes]
    return ("Code " if len(codes) == 1 else "Codes ") + _listed(codes), \
        "is" if len(codes) == 1 else "are"


def differences(item: Mapping[str, Any]) -> list[str]:
    """One short sentence for each difference of one input of a match record.
    A difference of type always gives a sentence."""
    ref, tgt = item["reference"], item["target"]
    if item["match"] == "none" or tgt is None:
        return [f"No column of this year matches the reference input {ref}."]
    found: list[str] = []
    if item["name"] == "changed":
        found.append(f"The reference input {ref} is {tgt} in this year.")
    kind = item["type"]
    if kind["reference"] is not None and kind["target"] is not None and not kind["same"]:
        found.append(f"{ref} is {kind['reference']} in the reference, and {tgt} is "
                     f"{kind['target']} in this year.")
    held = item["categorical"]
    if held["reference"] is not None and held["target"] is not None and not held["same"]:
        found.append(f"{ref} is categorical in the reference only." if held["reference"]
                     else f"{tgt} is categorical in this year only.")
    if item["label"] == "semantic":
        found.append(f"The label of {tgt} has the meaning of the reference label, in "
                     "other words.")
    elif item["label"] == "different":
        found.append(f"The label of {tgt} differs from the reference label.")
    codes = item["codes"]
    if codes["lost"]:
        words, verb = _codes_words(codes["lost"])
        found.append(f"{words} of the reference {verb} not in this year.")
    if codes["added"]:
        words, verb = _codes_words(codes["added"])
        found.append(f"{words} of {tgt} {verb} new in this year.")
    for moved in codes["renumbered"]:
        found.append(f"Code {moved['reference']} of the reference is code "
                     f"{moved['target']} in this year.")
    if codes["relabeled"]:
        words, verb = _codes_words([row["code"] for row in codes["relabeled"]])
        found.append(f"{words} of {tgt} {'has' if verb == 'is' else 'have'} another "
                     "label in this year.")
    return found


def card_lines(record: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The NOTES lines of one match record: ("note", text) or ("flag",
    text). The note comes first, then the extent, each difference, the
    version check and the flags."""
    if record.get("given") is False:
        return [("flag", NOT_GIVEN.format(name=record.get("reference_survey")))]
    lines = [("note", str(record["note"])),
             ("note", f"Extent of the match with {record['reference_survey']}: "
                      f"{record['extent']}.")]
    for item in record["inputs"]:
        lines += [("note", text) for text in differences(item)]
    check = record.get("version_check")
    if check:
        text = f"{check['standard']} version check: {check['result'].replace('_', ' ')}."
        if str(check.get("evidence") or "").strip():
            text += " " + str(check["evidence"]).strip()
        lines.append(("note", text))
    lines += [("flag", str(text)) for text in record.get("flags") or []]
    return lines


# ---------------------------------------------------------------------------
# the primary card of a second-job variable (section 10)
# ---------------------------------------------------------------------------
# Added (2026-11-12, section 10). Owner, 2026-11-12: "the fill session would
# use the information from find, those variables, and apply the same logic
# that is used by the fill agent in the primary. So I think we need to give
# it the variable cards from the primary as a first step". The reference of
# a second-job variable is the card of its primary counterpart in this run,
# in place of a block of an earlier year. The match record, its schema and
# its NOTES lines are those of the earlier year.

# The parts of a proposal that hold its logic. The fingerprint reads only
# these, so a copy of the same proposal (a carry, a reopen, an approval)
# keeps it, and a new logic changes it.
LOGIC_KEYS = ("sources", "construction", "scope", "domain")


def _primary_attempt(root: Path, primary: str) -> Path | None:
    """The current attempt folder of a variable of this run, or None."""
    folder = root / "variables" / primary
    pointer = _json(folder / "current.json")
    name = pointer.get("attempt_id") if isinstance(pointer, dict) else None
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        return None
    attempt = folder / "attempts" / name
    return attempt if attempt.is_dir() else None


def _logic_of(attempt: Path | None) -> tuple[str, dict[str, Any] | None]:
    """The state of a primary card and its proposal, or None when the card
    has no proposal: no attempt, no proposal.json, an unresolved proposal,
    or a card that the person set to missing."""
    if attempt is None:
        return "no card", None
    state = next((label for file, label in PRIMARY_DECISIONS
                  if (attempt / file).is_file()), "draft")
    proposal = _json(attempt / "proposal.json")
    if not isinstance(proposal, dict):
        return ("unresolved" if state == "draft" else state), None
    if proposal.get("status") == "unresolved" or not proposal.get("construction"):
        return ("unresolved" if state in {"draft", "skipped"} else state), None
    if state == "set to missing":
        return state, None
    return state, proposal


def fingerprint(proposal: Mapping[str, Any] | None) -> str | None:
    """The hash of the logic of one proposal (LOGIC_KEYS), or None."""
    if proposal is None:
        return None
    import hashlib  # noqa: PLC0415

    held = {key: proposal.get(key) for key in LOGIC_KEYS}
    text = json.dumps(held, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def primary_entry(root: Path | str, variable: str) -> dict[str, Any] | None:
    """The entry of one second-job variable for its Fill: the card of its
    primary counterpart in this run, or None for a variable with no
    counterpart.

    The entry holds the state of the card (approved, draft, skipped), the
    sources, the construction with its code mapping, the scope, the domain,
    the limitations, the person message and the do-file notes, and one input
    for each source column. The Fill session adds the profile of each input
    from assembled.dta. A card with no proposal gives ``proposal`` None and
    no input, and its Fill is the normal Fill."""
    import schema_catalog  # noqa: PLC0415

    primary = schema_catalog.SECOND_JOB.get(variable)
    if primary is None:
        return None
    root = Path(root)
    attempt = _primary_attempt(root, primary)
    state, proposal = _logic_of(attempt)
    entry: dict[str, Any] = {"primary_variable": primary, "state": state,
                             "attempt": attempt.name if attempt is not None else None,
                             "fingerprint": fingerprint(proposal)}
    if proposal is None:
        entry["proposal"] = None
        entry["inputs"] = []
        return entry
    entry["proposal"] = {key: copy.deepcopy(proposal.get(key))
                         for key in (*LOGIC_KEYS, "dependencies", "limitations")}
    task = _json(attempt / "task.json")
    said = task.get("human_review_feedback") if isinstance(task, dict) else None
    if isinstance(said, str) and said.strip():
        entry["person_message"] = said.strip()
    notes = _json(root / "variables" / primary / "do-file-notes.json")
    listed = notes.get("notes") if isinstance(notes, dict) else None
    if isinstance(listed, list) and listed:
        entry["do_file_notes"] = [str(note) for note in listed]
    names: list[str] = []
    for item in proposal.get("sources") or []:
        name = item.get("id") if isinstance(item, Mapping) else None
        if isinstance(name, str) and name and name not in names:
            names.append(name)
    entry["inputs"] = [{"name": name, "role": "value", "profile": None} for name in names]
    return entry


def with_primary(find: Mapping[str, Any], root: Path | str,
                 variables: Iterable[str]) -> tuple[Mapping[str, Any], list[str]]:
    """The find of one Fill with the primary card of each second-job
    variable under PRIMARY_FIND_KEY, and one line for each variable whose
    primary card has no proposal. A batch with no second-job variable gives
    the same object and no line."""
    held: dict[str, Any] = {}
    lines: list[str] = []
    for variable in variables:
        entry = primary_entry(root, variable)
        if entry is None:
            continue
        held[variable] = entry
        if entry["proposal"] is None:
            lines.append(PRIMARY_NONE.format(variable=variable,
                                             primary=entry["primary_variable"],
                                             state=entry["state"]))
    if not held:
        return find, lines
    result = dict(find)
    result[PRIMARY_FIND_KEY] = {"variables": held}
    return result, lines


def primary_record(variable: str, entry: Mapping[str, Any]) -> dict[str, Any]:
    """The record of the primary card that a proposal was built from
    (PRIMARY_NAME)."""
    return {"gld_variable": variable, **{key: entry.get(key) for key in (
        "primary_variable", "state", "attempt", "fingerprint")}}


def primary_changed(attempt: Path | str) -> bool:
    """True when the attempt of a second-job variable was built from a
    primary card whose logic is not the logic of the primary card of now.
    An attempt with no record gives False."""
    attempt = Path(attempt)
    record = _json(attempt / PRIMARY_NAME)
    if not isinstance(record, dict) or not isinstance(record.get("primary_variable"), str):
        return False
    # The attempt is <root>/variables/<variable>/attempts/<id>.
    root = attempt.parents[3] if len(attempt.parents) > 3 else attempt
    _state, proposal = _logic_of(_primary_attempt(root, record["primary_variable"]))
    return fingerprint(proposal) != record.get("fingerprint")


def primary_lines(attempt: Path | str) -> list[tuple[str, str]]:
    """The NOTES lines of the primary card of one attempt: the card that it
    was built from, and a flag when that card changed after."""
    record = _json(Path(attempt) / PRIMARY_NAME)
    if not isinstance(record, dict) or not isinstance(record.get("primary_variable"), str):
        return []
    primary = record["primary_variable"]
    lines = [("note", PRIMARY_BUILT.format(state=record.get("state") or "draft",
                                           primary=primary))]
    if primary_changed(attempt):
        lines.append(("flag", PRIMARY_CHANGED.format(primary=primary)))
    return lines
