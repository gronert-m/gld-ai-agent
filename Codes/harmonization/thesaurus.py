"""The category thesaurus: approved raw labels and their GLD codes.

Added (2026-10-08, category thesaurus, step 1). Owner, 2026-10-08: "a
knowledge schema, where we have a list of all the raw source categories, and
then we have already like a predefined list and mappings. So when the agent
finds a category there from the raw source, it knows where to map, so it
doesn't have to figure it out", then "Yes so we have some kind of
thesaurus". The build spec is thesaurus-SPEC.md of 2026-10-08, steps 1a and
1b. The owner chose "Approved pairs only" and "No card change".

ROOT holds one file <variable>.json for each category variable with
approved entries, and the JSON Schema thesaurus.schema.json. The owner
approves every entry. At the start of a fill, code compares the folded value
label of each stored code of a shortlisted column with the folded labels of
the entries (fill_slice). The match is exact. A label is data: code never
reads the words of a label to choose a tool or a mode, and the agent judges
the meaning. The fill evidence gets the matches and their rules (RULES),
with no entry id and no source. The record of the attempt (USED_FILE) holds
the entry, its source and its approval.

A variable with no file, or with no match, adds nothing to the fill. So a
fill with no match keeps the bytes of its request: no evidence part, no
rule and no submit argument.

The answer key: a GLD do-file of the current survey is the answer key of
its fill (earlier_years.py). An entry whose every survey is the current
survey gives no match.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence
import unicodedata

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
# Codes/tools holds gld_folders. It goes at the end of the path, so a module
# of this folder keeps its name (as in compare_inventory.py).
_TOOLS = HERE.parent / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.append(str(_TOOLS))

from jsonschema import Draft7Validator  # noqa: E402

import gld_folders  # noqa: E402
import proposal_transport  # noqa: E402
import schema_catalog  # noqa: E402
import source_labels  # noqa: E402

# The folder of the entry files. A test points it at a temporary folder.
ROOT = schema_catalog.ROOT / "thesaurus"
# The schema stays at its place in the repository, so a test folder needs
# no copy of it.
SCHEMA_PATH = schema_catalog.ROOT / "thesaurus" / "thesaurus.schema.json"
# The record of an attempt, in the attempt folder.
USED_FILE = "thesaurus-used.json"
USED_SCHEMA_VERSION = "1"
# The optional argument of the submit tool and its limits, from its schema
# in proposal_transport.
CHANGES_KEY = proposal_transport.THESAURUS_CHANGES
MAX_CHANGES = proposal_transport._THESAURUS_CHANGES_SCHEMA["maxItems"]
MAX_REASON = (proposal_transport._THESAURUS_CHANGES_SCHEMA["items"]
              ["properties"]["reason"]["maxLength"])
# The value label sources of categorical_profiles.schema.json whose label is
# not a label of the survey. Such a label never matches.
NOT_A_LABEL = frozenset({"model_proposal_unsure", "missing", "conflict",
                         "rejected"})
# A combining mark goes only after a letter of these scripts. Another script
# keeps its marks, because they can change the word.
_FOLDED_SCRIPTS = ("LATIN", "GREEK", "CYRILLIC")
# The rules of the fill evidence part ``thesaurus``. They go with the
# matches, so a fill with no match gets no rule and keeps the bytes of its
# request. The fill prompt file does not change.
RULES = (
    "matches holds the matches of the category thesaurus for the variables "
    "of this fill. The thesaurus is a list of raw category labels with their "
    "GLD codes, and a GLD reviewer approved each entry.",
    "Code compares the value label of each stored code of a shortlisted "
    "column with the labels of the list. Before the comparison, code folds "
    "case, accents, spaces and punctuation. A match gives the column, the "
    "stored code, the label and the GLD code (gld_code).",
    "Use the GLD code of a match when the meaning of the label and the "
    "evidence of this survey agree with it. A code that you use needs no "
    "words.",
    "Use another code when the evidence of this survey shows that another "
    "code is correct. Give one reason for each such code in "
    "thesaurus_changes of the submit call.",
    "A match does not choose the source column. Choose the column, and map "
    "a stored code with no match, by the rules of the prompt.",
)
_SOURCE_WORDS = {
    "owner_rule": "an owner rule",
    "var_page": "a VAR page",
    "gld_manual": "the GLD manual",
}


# ---------------------------------------------------------------------------
# the fold
# ---------------------------------------------------------------------------


def _repair(text: str) -> str:
    """UTF-8 that a reader took as Windows-1252, repaired once. A text that
    does not encode or decode stays as it is."""
    try:
        return text.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def fold(text: Any, code: Any = None) -> str:
    """The folded form of a label. Two labels match when their folded forms
    are equal.

    The steps: repair UTF-8 that was read as Windows-1252; NFKC; remove a
    leading copy of ``code`` with a separator ("4. Apprentice", "4)
    Apprentice", "04 Apprentice"); remove the combining marks after a Latin,
    Greek or Cyrillic letter; fold the case; each character that is not a
    letter, a mark or a digit becomes a space; one space between words."""
    value = unicodedata.normalize("NFKC", _repair(str(text)))
    own = str(code).strip() if code is not None else ""
    if own:
        value = re.sub(r"^\s*0*" + re.escape(own)
                       + r"(?:\s*[.):\-]\s+|\s+(?=\w))", "", value, count=1)
    kept: list[str] = []
    base = ""
    for char in unicodedata.normalize("NFKD", value):
        if unicodedata.combining(char):
            if not base.startswith(_FOLDED_SCRIPTS):
                kept.append(char)
            continue
        base = unicodedata.name(char, "")
        kept.append(char)
    value = unicodedata.normalize("NFC", "".join(kept)).casefold()
    value = "".join(char if unicodedata.category(char)[0] in "LMN" else " "
                    for char in value)
    return " ".join(value.split())


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------


def _validator() -> Draft7Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft7Validator.check_schema(schema)
    return Draft7Validator(schema)


def contract_codes(variable: str) -> set[Any]:
    """The codes of x-gld.value_labels of the contract of ``variable``."""
    path = schema_catalog.ROOT / "contract schema" / f"contract_{variable}.json"
    contract = json.loads(path.read_text(encoding="utf-8"))
    return {item.get("value")
            for item in (contract.get("x-gld") or {}).get("value_labels") or []
            if isinstance(item, Mapping)}


def check(document: Any, file_name: str) -> list[str]:
    """The faults of one thesaurus file. An empty list means that it passes.

    A file fails on a schema fault, a variable that is not a category
    variable, a file name that is not <variable>.json, a GLD code that is not
    a code of the contract, a repeated id, a label that folds to nothing, or
    a folded label in two entries."""
    validator = _validator()
    errors = sorted(validator.iter_errors(document),
                    key=lambda error: [str(part) for part in error.absolute_path])
    if errors:
        return [f"schema: at {'/'.join(str(part) for part in error.absolute_path) or 'the top'}: "
                f"{error.message}" for error in errors]
    variable = document["variable"]
    if variable not in schema_catalog.CATEGORY_VARIABLES:
        return [f"{variable} is not a category variable"]
    faults = []
    if file_name != f"{variable}.json":
        faults.append(f"the file name is not {variable}.json")
    try:
        codes = contract_codes(variable)
    except (OSError, ValueError) as error:
        return [*faults, f"the contract of {variable} cannot be read: "
                         f"{type(error).__name__}"]
    ids: set[str] = set()
    owners: dict[str, str] = {}
    for entry in document["entries"]:
        name = entry["id"]
        if entry["gld_code"] not in codes:
            faults.append(f"{name}: {entry['gld_code']} is not a code of the "
                          f"contract of {variable}")
        if name in ids:
            faults.append(f"{name}: the id repeats")
        ids.add(name)
        for label in entry["labels"]:
            key = fold(label["text"])
            if not key:
                faults.append(f"{name}: the label \"{label['text']}\" folds to "
                              "nothing")
            elif key in owners and owners[key] != name:
                faults.append(f"{name}: the label \"{label['text']}\" is also "
                              f"in {owners[key]}")
            owners.setdefault(key, name)
    return faults


def _read(path: Path) -> tuple[Any, str | None, str | None]:
    """The document of a file, its sha256 and the fault of the read."""
    try:
        raw = path.read_bytes()
    except OSError as error:
        return None, None, f"the file cannot be read: {type(error).__name__}"
    digest = hashlib.sha256(raw).hexdigest()
    try:
        return json.loads(raw.decode("utf-8")), digest, None
    except (UnicodeDecodeError, ValueError) as error:
        return None, digest, f"the file is not JSON: {type(error).__name__}"


def entry_files() -> list[Path]:
    """The entry files of ROOT, by name: every JSON file but the schema."""
    if not ROOT.is_dir():
        return []
    return sorted(path for path in ROOT.glob("*.json")
                  if path.name != SCHEMA_PATH.name)


def check_all() -> dict[str, list[str]]:
    """The faults of each entry file of ROOT, by file name."""
    result: dict[str, list[str]] = {}
    for path in entry_files():
        document, _digest, fault = _read(path)
        result[path.name] = [fault] if fault else check(document, path.name)
    return result


# ---------------------------------------------------------------------------
# the lookup
# ---------------------------------------------------------------------------


def survey_key(name: Any) -> str:
    """The survey name without a final _Vnn_M (gld_folders.MASTER_NAME), for
    a comparison: GEO_2023_LFS for GEO_2023_LFS and GEO_2023_LFS_V01_M."""
    text = str(name or "").strip()
    found = gld_folders.MASTER_NAME.match(text)
    return found.group("base") if found else text


def _surveys(entry: Mapping[str, Any]) -> list[str]:
    seen = (entry.get("source") or {}).get("surveys") or []
    return [survey_key(item.get("survey")) for item in seen
            if isinstance(item, Mapping)]


def _answer_key(entry: Mapping[str, Any], current: str) -> bool:
    """True when every survey of the entry is the current survey. An entry
    with no survey (an owner rule, a page) always counts."""
    seen = _surveys(entry)
    return bool(seen) and all(item.casefold() == current.casefold()
                              for item in seen)


def source_words(entry: Mapping[str, Any], current: str) -> str:
    """The source of an entry in a few words, without the current survey."""
    source = entry.get("source") or {}
    kind = source.get("kind")
    if kind in _SOURCE_WORDS:
        return _SOURCE_WORDS[kind]
    others = sorted({item for item in _surveys(entry)
                     if item.casefold() != current.casefold()})
    span = others[0] if len(others) == 1 else f"{others[0]} to {others[-1]}"
    if kind == "card_approval":
        return f"the card of {span}" if len(others) == 1 else f"the cards of {span}"
    count = len(others)
    return f"{count} GLD do-file{'' if count == 1 else 's'} ({span})"


def _ref(path: Path) -> str:
    try:
        return path.resolve().relative_to(schema_catalog.REPO.resolve()).as_posix()
    except ValueError:
        return path.name


def _columns(evidence: Mapping[str, Any], variable: str) -> list[str]:
    shortlist = evidence.get("shortlist")
    entry = shortlist.get(variable) if isinstance(shortlist, Mapping) else None
    if not isinstance(entry, Mapping) or entry.get("no_source"):
        return []
    return list(dict.fromkeys(str(name) for name in entry.get("columns") or []))


def matches(variable: str, evidence: Mapping[str, Any],
            survey_id: Any) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """The matches of one variable and the record of the attempt.

    No file gives no match and no record. A file that fails the check gives
    no match and a record with ``skipped`` set to the first fault. A column
    whose categorical row is not enumerated never matches, so the privacy
    gate does not change. A value whose label source is in NOT_A_LABEL, or
    whose effective label is blank, never matches."""
    path = ROOT / f"{variable}.json"
    if not path.is_file():
        return [], None
    current = survey_key(survey_id)
    record: dict[str, Any] = {
        "schema_version": USED_SCHEMA_VERSION, "variable": variable,
        "survey": current, "file": {"ref": _ref(path), "sha256": None},
        "skipped": None, "matches": [], "changes": [],
    }
    document, digest, fault = _read(path)
    record["file"]["sha256"] = digest
    try:
        faults = [fault] if fault else check(document, path.name)
    except Exception as error:  # noqa: BLE001 - the fill runs with no match
        faults = [f"the check failed: {type(error).__name__}"]
    if faults:
        record["skipped"] = faults[0]
        return [], record
    index: dict[str, Mapping[str, Any]] = {}
    for entry in document["entries"]:
        if _answer_key(entry, current):
            continue
        for label in entry["labels"]:
            index[fold(label["text"])] = entry
    found: list[dict[str, Any]] = []
    done: set[tuple[str, str]] = set()
    categories = evidence.get("categories")
    categories = categories if isinstance(categories, Mapping) else {}
    for column in _columns(evidence, variable):
        row = categories.get(column)
        if not isinstance(row, Mapping) or row.get("status") != "enumerated":
            continue
        kind = row.get("kind")
        for value in row.get("values") or []:
            if not isinstance(value, Mapping) \
                    or value.get("value_label_source") in NOT_A_LABEL:
                continue
            text = value.get("effective_value_label")
            if not isinstance(text, str) or not text.strip():
                continue
            key = source_labels.stored_key(value.get("raw_value"), kind)
            entry = index.get(fold(text, key))
            if entry is None or (column, key) in done:
                continue
            done.add((column, key))
            match = {"column": column, "stored_code": key, "label": text,
                     "gld_code": entry["gld_code"]}
            found.append(match)
            record["matches"].append({
                **match, "entry": entry["id"],
                "source": source_words(entry, current),
                "approved": entry["approval"]["date"]})
    return found, record


def fill_slice(evidence: Mapping[str, Any], variables: Sequence[str],
               survey_id: Any) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """The slice of the fill evidence and the record of each variable.

    The slice is {"rules": RULES, "matches": {variable: [match, ...]}}, with
    one list for each variable with at least one match. With no match the
    slice is {}, and it adds nothing to the fill. A variable with a file has
    a record, also with no match."""
    found: dict[str, list[dict[str, Any]]] = {}
    records: dict[str, dict[str, Any]] = {}
    for variable in variables:
        items, record = matches(str(variable), evidence, survey_id)
        if items:
            found[str(variable)] = items
        if record is not None:
            records[str(variable)] = record
    part = {"rules": list(RULES), "matches": found} if found else {}
    return part, records


# ---------------------------------------------------------------------------
# the submit argument and the record
# ---------------------------------------------------------------------------


def _change(item: Any) -> dict[str, str] | None:
    """One valid item of thesaurus_changes, or None."""
    if not isinstance(item, Mapping) \
            or set(item) != {"column", "stored_code", "reason"}:
        return None
    column, code, reason = item["column"], item["stored_code"], item["reason"]
    if isinstance(code, (int, float)) and not isinstance(code, bool):
        code = source_labels.stored_key(code, "numeric")
    if not (isinstance(column, str) and column.strip()
            and isinstance(code, str) and code.strip()
            and isinstance(reason, str)
            and 1 <= len(reason.strip()) <= MAX_REASON):
        return None
    return {"column": column, "stored_code": code, "reason": reason.strip()}


def take_changes(arguments: Any) -> tuple[Any, list[dict[str, str]]]:
    """A copy of the submit arguments without CHANGES_KEY, and its valid
    items. A malformed list or item is dropped. It never refuses."""
    if not isinstance(arguments, Mapping) or CHANGES_KEY not in arguments:
        return arguments, []
    rest = {key: value for key, value in arguments.items() if key != CHANGES_KEY}
    items = arguments[CHANGES_KEY]
    if not isinstance(items, list) or len(items) > MAX_CHANGES:
        return rest, []
    valid = [change for change in map(_change, items) if change is not None]
    return rest, valid


def used(record: Mapping[str, Any],
         changes: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The record of an attempt for USED_FILE: the record of the lookup with
    the changes of the submit call."""
    result = copy.deepcopy(dict(record))
    result["changes"] = [dict(item) for item in changes]
    return result


def read_used(root: Path | str) -> dict[str, Any] | None:
    """The record of the attempt folder ``root``, or None for a missing or
    broken file."""
    path = Path(root) / USED_FILE
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(value, dict) \
            or value.get("schema_version") != USED_SCHEMA_VERSION \
            or not isinstance(value.get("matches"), list) \
            or not isinstance(value.get("changes"), list):
        return None
    return value
