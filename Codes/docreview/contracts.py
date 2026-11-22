"""Contract loader for the GLD document-review read path.

Loads the 11 frozen contracts from ``Environment Prepping/`` and exposes typed
lookups so that no enum, prefix, destination, or blocking code is ever
hard-coded in the read-path logic. Contracts are the single source of truth.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator


# The default contracts directory: the repo's "Environment Prepping" folder.
# Codes/docreview/contracts.py -> parents[2] == repo root.
DEFAULT_CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "Environment Prepping"

# The 11 frozen contract files this module depends on.
CONTRACT_FILES = {
    "document_taxonomy": "document_taxonomy.yaml",
    "gffs_folder_schema": "gffs_folder_schema.yaml",
    "readability_statuses": "readability_statuses.yaml",
    "blocking_conditions": "blocking_conditions.yaml",
    "languages": "languages.yaml",
    "classification_versions": "classification_versions.yaml",
    "ai_classifier_schema": "ai_classifier_output.schema.json",
    "review_table": "review_table.yaml",
    "audit_log": "audit_log.yaml",
    "provenance_readme": "provenance_readme.yaml",
    "extraction_segment": "extraction_segment.yaml",
}


class ContractError(RuntimeError):
    """Raised when a contract is missing, malformed, or internally inconsistent."""


class ClassifierValidationError(ValueError):
    """Raised when a classifier output object fails schema validation."""


@dataclass
class Contracts:
    contracts_dir: Path
    raw: dict[str, Any]
    _type_lookup: dict[str, dict[str, str]] = field(default_factory=dict)
    _unreadable_statuses: frozenset[str] = field(default_factory=frozenset)
    _all_statuses: frozenset[str] = field(default_factory=frozenset)
    _blocking_actions: dict[str, str] = field(default_factory=dict)
    _language_suffixes: dict[str, str] = field(default_factory=dict)
    _language_names: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _classification_tokens: frozenset[str] = field(default_factory=frozenset)
    _auto_file_risk: dict[str, str] = field(default_factory=dict)
    _auto_file_risk_levels: tuple[str, ...] = ()
    _never_auto_file: frozenset[str] = field(default_factory=frozenset)
    _destinations: tuple[str, ...] = ()
    _readme_filename: str = ""
    _validator: Draft202012Validator | None = None

    # ---- lookups -------------------------------------------------------
    def type_prefix_and_destination(self, type_code: str) -> tuple[str, str]:
        """Return (filename_prefix, destination) for a taxonomy type_code.

        Raises ContractError for a type_code the taxonomy does not define with
        both a prefix and a destination (e.g. the escape hatches unknown /
        unreadable, which carry no prefix). Fail loud, never guess.
        """
        entry = self._type_lookup.get(type_code)
        if entry is None:
            raise ContractError(f"Unknown type_code (not in document_taxonomy): {type_code!r}")
        if "filename_prefix" not in entry or "destination" not in entry:
            raise ContractError(
                f"type_code {type_code!r} has no filename_prefix/destination in the taxonomy"
            )
        return entry["filename_prefix"], entry["destination"]

    def has_prefix(self, type_code: str) -> bool:
        entry = self._type_lookup.get(type_code)
        return bool(entry and "filename_prefix" in entry and "destination" in entry)

    def auto_file_risk(self, type_code: str) -> str:
        """Return the taxonomy's auto_file_risk for a type_code ("low"/"high").

        The tiers are NOT written down here. Every taxonomy entry carries its
        own auto_file_risk and the level names come from the taxonomy's
        auto_file_risk_levels, so moving a type between tiers is a contract
        edit and never a code edit.

        Raises ContractError for a type_code the taxonomy does not define, and
        for the escape hatches the taxonomy marks auto_file: never, which carry
        no risk level because no risk level would make filing them safe.
        """
        risk = self._auto_file_risk.get(type_code)
        if risk is None:
            if type_code in self._never_auto_file:
                raise ContractError(
                    f"type_code {type_code!r} is marked auto_file: never in the "
                    "taxonomy and carries no risk level"
                )
            raise ContractError(f"No auto_file_risk for type_code: {type_code!r}")
        return risk

    def has_auto_file_risk(self, type_code: str) -> bool:
        return type_code in self._auto_file_risk

    def auto_file_risk_levels(self) -> tuple[str, ...]:
        return self._auto_file_risk_levels

    def type_codes(self) -> tuple[str, ...]:
        """Every type_code the taxonomy defines, standard types and hatches.

        Exposed so a caller that wants to sweep the whole taxonomy does not have
        to reach into ``raw`` and re-walk ``types`` plus ``escape_hatches``.
        """
        return tuple(self._type_lookup)

    def never_auto_file(self, type_code: str) -> bool:
        """True when the taxonomy says this type is never filed automatically.

        Today that is the unknown and unreadable escape hatches. An unrecognised
        type_code also answers True: a type the taxonomy does not define is not
        one the code may file on its own.
        """
        if type_code in self._never_auto_file:
            return True
        return type_code not in self._auto_file_risk

    def is_unreadable_status(self, status: str) -> bool:
        return status in self._unreadable_statuses

    def is_known_status(self, status: str) -> bool:
        return status in self._all_statuses

    def blocking_action(self, code: str) -> str:
        action = self._blocking_actions.get(code)
        if action is None:
            raise ContractError(f"Unknown blocking condition code: {code!r}")
        return action

    def blocking_codes(self) -> frozenset[str]:
        return frozenset(self._blocking_actions)

    def language_code(self, value: Any) -> str | None:
        """The language code on the list for a value the model gave, or None.

        The model names an ISO 639-2 code. Case and spaces at the ends do not
        matter, so " ENG" is eng. A value that is not on the list is no
        language: the caller treats the file as a file with no language.
        """
        if not isinstance(value, str):
            return None
        code = value.strip().lower()
        return code if code in self._language_suffixes else None

    def language_names(self, code: str) -> tuple[str, ...]:
        """The English names of a code on the list. Two rows can share a code."""
        return self._language_names.get(self.language_code(code) or "", ())

    def language_count(self) -> int:
        """The number of codes on the list."""
        return len(self._language_suffixes)

    def language_suffix(self, code: str) -> str:
        known = self.language_code(code)
        if known is None:
            raise ContractError(f"Unknown language code: {code!r}")
        return self._language_suffixes[known]

    def classification_tokens(self) -> frozenset[str]:
        return self._classification_tokens

    def destinations(self) -> tuple[str, ...]:
        return self._destinations

    def readme_filename(self) -> str:
        return self._readme_filename

    # ---- versions (for the audit "versions" block) ---------------------
    def version_of(self, key: str) -> Any:
        return self.raw[key].get("version")

    # ---- schema validation --------------------------------------------
    def validate_classifier_output(self, obj: Any) -> None:
        """Validate one classifier output object against the frozen schema.

        Returns None on success; raises ClassifierValidationError on failure.
        """
        assert self._validator is not None
        errors = sorted(self._validator.iter_errors(obj), key=lambda e: list(e.path))
        if errors:
            messages = "; ".join(f"{list(e.path)}: {e.message}" for e in errors)
            raise ClassifierValidationError(messages)


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = yaml.safe_load(handle)
    if not isinstance(value, dict):
        raise ContractError(f"Expected a mapping at top level of {path}")
    return value


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_contracts(contracts_dir: Path | str | None = None) -> Contracts:
    contracts_dir = Path(contracts_dir) if contracts_dir else DEFAULT_CONTRACTS_DIR
    if not contracts_dir.is_dir():
        raise ContractError(f"Contracts directory not found: {contracts_dir}")

    raw: dict[str, Any] = {}
    for key, filename in CONTRACT_FILES.items():
        path = contracts_dir / filename
        if not path.exists():
            raise ContractError(f"Missing contract file: {path}")
        raw[key] = _load_json(path) if filename.endswith(".json") else _load_yaml(path)

    contracts = Contracts(contracts_dir=contracts_dir, raw=raw)

    # --- taxonomy: types + escape hatches -> {type_code: entry} ---------
    taxonomy = raw["document_taxonomy"]
    type_lookup: dict[str, dict[str, str]] = {}
    for entry in list(taxonomy.get("types", [])) + list(taxonomy.get("escape_hatches", [])):
        code = entry.get("type_code")
        if not code:
            raise ContractError("A taxonomy entry is missing type_code")
        type_lookup[code] = entry
    contracts._type_lookup = type_lookup

    # --- per-type auto-file risk ----------------------------------------
    # The filing gate asks what a wrong choice COSTS for this type: a cheap
    # rename inside the same folder ("low") or a mistake that can silently
    # corrupt a harmonization ("high"). Both the level names and the per-type
    # assignment are read here so the gate never hard-codes a tier.
    risk_levels = tuple(taxonomy.get("auto_file_risk_levels", []) or ())
    if not risk_levels:
        raise ContractError("document_taxonomy declares no auto_file_risk_levels")
    contracts._auto_file_risk_levels = risk_levels

    auto_file_risk: dict[str, str] = {}
    never_auto_file: set[str] = set()
    for code, entry in type_lookup.items():
        if str(entry.get("auto_file", "")).strip() == "never":
            # unknown / unreadable: a person decides, whatever the certainty.
            never_auto_file.add(code)
            continue
        risk = entry.get("auto_file_risk")
        if risk is None:
            raise ContractError(
                f"type_code {code!r} has no auto_file_risk in the taxonomy"
            )
        if risk not in risk_levels:
            raise ContractError(
                f"type_code {code!r} has auto_file_risk {risk!r}, which is not "
                f"one of {list(risk_levels)}"
            )
        auto_file_risk[code] = risk
    contracts._auto_file_risk = auto_file_risk
    contracts._never_auto_file = frozenset(never_auto_file)

    # top-level destinations from the taxonomy, cross-checked with GFFS
    tax_destinations = tuple(taxonomy.get("destinations", []))
    if tuple(tax_destinations) != ("Questionnaires", "Technical"):
        raise ContractError(
            f"Unexpected taxonomy destinations: {tax_destinations!r} "
            "(expected [Questionnaires, Technical])"
        )
    contracts._destinations = tax_destinations

    # cross-check against gffs_folder_schema doc_filing_destinations
    gffs = raw["gffs_folder_schema"]
    gffs_dests = tuple(
        Path(d["path"]).name for d in gffs.get("doc_filing_destinations", [])
    )
    if gffs_dests != tax_destinations:
        raise ContractError(
            "Destinations disagree between taxonomy and GFFS schema: "
            f"{tax_destinations!r} vs {gffs_dests!r}"
        )

    # --- readability statuses -------------------------------------------
    statuses = raw["readability_statuses"].get("statuses", [])
    all_statuses = {s["code"] for s in statuses}
    # "unreadable" statuses are the four whose handling forces the file off the
    # automatic path (encrypted, corrupted, unsupported, empty). Read them from
    # the handling text rather than hard-coding the list.
    unreadable = {
        s["code"]
        for s in statuses
        if "counts as unreadable" in str(s.get("handling", "")).lower()
    }
    expected_unreadable = {"encrypted", "corrupted", "unsupported", "empty"}
    if unreadable != expected_unreadable:
        raise ContractError(
            f"Unreadable status set drifted from contract: {sorted(unreadable)}"
        )
    contracts._all_statuses = frozenset(all_statuses)
    contracts._unreadable_statuses = frozenset(unreadable)

    # --- blocking conditions --------------------------------------------
    blocking = {c["code"]: c["action"] for c in raw["blocking_conditions"].get("conditions", [])}
    allowed_actions = set(raw["blocking_conditions"].get("actions", []))
    for code, action in blocking.items():
        if action not in allowed_actions:
            raise ContractError(f"Blocking code {code!r} has unknown action {action!r}")
    contracts._blocking_actions = blocking

    # --- languages ------------------------------------------------------
    # make_languages.py writes this file from language_schema.xlsx. Each code
    # is three lower-case letters, and the suffix is the code in upper case.
    # A file that breaks this is a contract error, so a hand edit cannot give
    # a file name a suffix that the naming convention does not allow.
    suffixes: dict[str, str] = {}
    names: dict[str, tuple[str, ...]] = {}
    for entry in raw["languages"].get("languages", []) or []:
        code = str(entry.get("code", ""))
        if len(code) != 3 or not code.isascii() or not code.isalpha() or code != code.lower():
            raise ContractError(f"Language code {code!r} is not a three-letter ISO 639-2 code")
        if code in suffixes:
            raise ContractError(f"Language code {code!r} is listed twice")
        if entry.get("suffix") != f"-{code.upper()}":
            raise ContractError(
                f"Language code {code!r} has the suffix {entry.get('suffix')!r}, "
                f"not {'-' + code.upper()!r}")
        suffixes[code] = entry["suffix"]
        names[code] = tuple(str(n) for n in entry.get("names", []) or [])
    contracts._language_suffixes = suffixes
    contracts._language_names = names

    # --- classification version tokens ----------------------------------
    cv = raw["classification_versions"]
    tokens = set()
    for rev in cv.get("isic", {}).get("revisions", []):
        tokens.add(rev["token"])
    for ver in cv.get("isco", {}).get("versions", []):
        tokens.add(ver["token"])
    contracts._classification_tokens = frozenset(tokens)

    # --- ReadMe filename (from provenance_readme, cross-checked GFFS) ----
    readme_name = raw["provenance_readme"]["file"]["fixed_filename"]
    gffs_readme = (
        gffs.get("doc_naming", {})
        .get("Technical", {})
        .get("mandatory_file", {})
        .get("name")
    )
    if gffs_readme and gffs_readme != readme_name:
        raise ContractError(
            f"ReadMe filename disagrees between contracts: {readme_name!r} vs {gffs_readme!r}"
        )
    contracts._readme_filename = readme_name

    # --- schema validator (Draft 2020-12) -------------------------------
    schema = raw["ai_classifier_schema"]
    Draft202012Validator.check_schema(schema)
    contracts._validator = Draft202012Validator(schema)

    return contracts
