"""One approved assembled input shared by Python coding and Stata fidelity.

Raw files supply attribution metadata only. Execution reads the completed
assembly and explicitly allow-listed crosswalks, then applies the current
upstream cards, pending review included, in the stable template order (the
option-b ruling, 2026-09-24). Approval still gates the template do-file.
No candidate can select a raw respondent subset.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent / "readiness", HERE.parent / "assembly"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
import assembly
import key_tools
import prep_paths
import revisions
import survey_paths

DATASET = "assembled.dta"


def _durable_text(value) -> str:
    """A persisted path as text, through the durable-path helper."""
    readiness = Path(__file__).resolve().parents[1] / "readiness"
    if str(readiness) not in sys.path:
        sys.path.insert(0, str(readiness))
    try:
        import short_paths  # noqa: PLC0415
    except ImportError:
        return str(value)
    return short_paths.durable_text(str(value))


def file_fingerprint(path: Path) -> dict:
    before = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("an execution input changed while being fingerprinted")
    return {"sha256": digest.hexdigest(), "size": after.st_size}


def default_paths(survey) -> dict:
    work = prep_paths.work_folder(survey) / "harmonization"
    return {"survey_context": work / "survey_context.json", "question_index": work / "question_index.json",
            "cards_dir": work / "cards", "briefs": work / "briefs", "crosswalks": work / "crosswalks.json",
            "assembly_plan": prep_paths.prep_folder(survey) / "assembly-plan.json",
            "assembled": prep_paths.prep_folder(survey) / "assembly" / DATASET}


def _json(path):
    try:
        result = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"required execution metadata is unreadable: {Path(path).name}") from None
    if not isinstance(result, dict):
        raise ValueError("execution metadata must contain an object")
    return result


def _header(path):
    import pyreadstat
    try:
        return pyreadstat.read_dta(str(path), metadataonly=True, disable_datetime_conversion=True)[1]
    except UnicodeDecodeError:
        return pyreadstat.read_dta(str(path), metadataonly=True, disable_datetime_conversion=True, encoding="WINDOWS-1252")[1]


def _execution_frame(path):
    """Retain Stata's numeric missing tags without turning them into strings."""
    import engine
    import pandas as pd
    import pyreadstat
    options = {"user_missing": True, "disable_datetime_conversion": True}
    try:
        frame, meta = pyreadstat.read_dta(str(path), **options)
    except UnicodeDecodeError:
        frame, meta = pyreadstat.read_dta(str(path), encoding="WINDOWS-1252", **options)
    for column, tags in (meta.missing_user_values or {}).items():
        if meta.readstat_variable_types.get(column) == "string":
            continue
        encoded = {tag: engine.missing_code("." + tag) for tag in tags}
        frame[column] = pd.to_numeric(frame[column].map(lambda value: encoded.get(value, value)))
    # An integer column with missing rows comes back as an object
    # column of ints and nan, and the engine then reads it as a
    # string column (measured on the GEO 2024 assembly, 2026-09-24).
    # The file's own storage type says which columns are numeric.
    for column in frame:
        kind = meta.readstat_variable_types.get(column)
        if kind and kind != "string" \
                and frame[column].dtype == object:
            frame[column] = pd.to_numeric(frame[column],
                                          errors="coerce")
    return frame, meta


def _metadata_fingerprint(meta):
    # These are schema and labels, never observed respondent values.
    fields = ("column_names", "column_names_to_labels", "variable_value_labels",
              "readstat_variable_types", "original_variable_types", "variable_storage_width")
    def stable(value):
        if isinstance(value, dict):
            return {type(key).__name__ + ":" + str(key): stable(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [stable(item) for item in value]
        return value
    return revisions.fingerprint(stable({name: getattr(meta, name, None) for name in fields}))


def _validate_gld_knowledge(source, contract_validation):
    """Bind a saved card to the current GLD page and compiled contract."""
    if not isinstance(source, dict) or not source.get("path"):
        raise ValueError("the coding receipt has no durable GLD knowledge source")
    if not isinstance(contract_validation, dict):
        raise ValueError("the card has no binding-contract validation receipt")

    path = Path(source["path"])
    expected_file = {key: source.get(key) for key in ("sha256", "size")}
    before = file_fingerprint(path)
    if before != expected_file:
        raise ValueError("the GLD knowledge page changed since coding")

    # Compile from the current page rather than trusting either saved hash.
    # The relative module/name spelling is the stable source name written by
    # brief.build_brief on every platform.
    import variable_contract  # noqa: PLC0415
    source_name = f"{path.parent.name}/{path.name}"
    current = variable_contract.compile_page(path, source_name=source_name)
    after = file_fingerprint(path)
    if after != before:
        raise ValueError("the GLD knowledge page changed while it was checked")

    current_contract = variable_contract.contract_hash(current)
    current_source = current["provenance"]["source_sha256"]
    if contract_validation.get("source_name") != source_name:
        raise ValueError("the card's binding-contract source does not match its GLD page")
    if contract_validation.get("source_sha256") != current_source:
        raise ValueError("the card's binding-contract source hash is stale")
    if (source.get("contract_sha256") != current_contract
            or contract_validation.get("contract_sha256") != current_contract):
        raise ValueError("the card's binding-contract hash is stale or mismatched")


def validate_receipt(receipt, survey, *, upstream=(), assembled_path=None,
                     contract_validation=None):
    """Refuse a saved coding input whose assembly, metadata or approvals changed.

    ``contract_validation`` is the card's code-written binding receipt. A
    coding input that records a GLD knowledge page must match both that receipt
    and a fresh compilation of the current page.
    """
    if not isinstance(receipt, dict) or receipt.get("schema_version") != 1:
        raise ValueError("coding has no versioned input receipt; recompute and approve the card")
    payload = {key: value for key, value in receipt.items() if key != "input_revision"}
    if receipt.get("input_revision") != revisions.fingerprint(payload):
        raise ValueError("the coding input receipt changed outside its recorded revision")
    for name in ("questionnaire", "questionnaire_pdf", "candidates"):
        source = receipt.get(name)
        if source is None:
            continue
        if not isinstance(source, dict):
            raise ValueError("the coding evidence receipt has no durable source path")
        # A multi-questionnaire receipt maps document slugs to sources;
        # a single source carries its path directly.
        sources = [source] if source.get("path") else list(source.values())
        if not sources:
            raise ValueError("the coding evidence receipt has no durable source path")
        for one in sources:
            if not isinstance(one, dict) or not one.get("path"):
                raise ValueError("the coding evidence receipt has no durable source path")
            expected = {key: one.get(key) for key in ("sha256", "size")}
            if file_fingerprint(Path(one["path"])) != expected:
                raise ValueError("questionnaire or candidate evidence changed since coding")
    knowledge = receipt.get("gld_knowledge")
    if knowledge is not None:
        _validate_gld_knowledge(knowledge, contract_validation)
    elif contract_validation is not None:
        raise ValueError("the binding-contract receipt has no recorded GLD knowledge input")
    paths = default_paths(survey)
    assembled = Path(assembled_path) if assembled_path else paths["assembled"]
    if assembled.resolve() != paths["assembled"].resolve():
        raise ValueError("fidelity must use the approved assembled dataset")
    report = _json(paths["assembly_plan"])
    if (_approved_plan(report, assembled) != receipt.get("plan_fingerprint")
            or file_fingerprint(assembled) != receipt.get("assembly_fingerprint")):
        raise ValueError("the approved assembly differs from the coding input; recompute the card")
    raw_dir = survey_paths.find_stata_dir(Path(survey))
    if raw_dir is None:
        raise ValueError("source metadata folder is missing")
    metadata = {path.name: _metadata_fingerprint(_header(path)) for path in sorted(raw_dir.glob("*.dta"))}
    if metadata != receipt.get("source_metadata"):
        raise ValueError("source metadata changed since coding; recompute the card")
    inventory_path = paths["crosswalks"]
    allowed = []
    inventory_fingerprint = None
    if inventory_path.is_file():
        inventory_fingerprint = file_fingerprint(inventory_path)
        allowed = [_safe_name(row.get("dataset")) for row in _json(inventory_path).get("crosswalks") or []]
    if inventory_fingerprint != receipt.get("crosswalk_inventory"):
        raise ValueError(
            "the approved crosswalk inventory changed since coding")
    current_crosswalks = {name: file_fingerprint(raw_dir / name) for name in allowed}
    if current_crosswalks != receipt.get("crosswalks"):
        raise ValueError("the approved crosswalk inputs changed since coding")
    # The option-b ruling (2026-09-24): a changed or absent upstream
    # card no longer refuses here. revisions.stale_upstreams surfaces
    # a changed upstream in review, and the session replay skips an
    # absent upstream with a note. Fidelity keeps its own approval
    # gate in fidelity._current_inputs.
    return True


def _safe_name(value):
    if not isinstance(value, str) or not value or value in {".", ".."} or Path(value).name != value or any(c in value for c in ("\\", ":")):
        raise ValueError("dataset references must be local filenames")
    return value


def _approved_plan(report, path):
    final = (report.get("stata") or {}).get("final_run") or {}
    if (report.get("status") != "assembled" or (report.get("stata") or {}).get("status") != "saved"
            or final.get("ok") is not True or report.get("no_join") or report.get("incomplete")):
        raise ValueError("harmonization requires a completed, approved assembly save")
    digest = assembly.plan_fingerprint(report)
    if final.get("plan_fingerprint") != digest:
        raise ValueError("the assembly was saved for an older plan; rerun the approved assembly")
    stamp = report.get("prep_chat") or {}
    if stamp.get("do_file_fingerprint") and stamp["do_file_fingerprint"] != digest:
        raise ValueError("the assembly do-file no longer matches the approved plan")
    if any(step.get("operation") == "merge" and not assembly.step_keep(step) for step in report.get("steps") or []):
        raise ValueError("an assembly merge has no approved keep rule")
    if assembly.keep_problems(report, final):
        raise ValueError("assembly keep decisions do not match the successful final run")
    for saved in (report.get("saved"), final.get("saved")):
        if saved and Path(saved).resolve() != path.resolve():
            raise ValueError("the approved assembly receipt names a different saved dataset")
    if not report.get("saved") or not path.is_file():
        raise ValueError("the approved assembled dataset is missing")
    return digest


def _column_mapping(report, headers, columns):
    mapping = {}
    master = _safe_name(report.get("master"))
    if master not in headers:
        raise ValueError("the assembly master is absent from the source inventory")
    mapping[master] = {name: name for name in headers[master].column_names if name in columns}
    for step in sorted(report.get("steps") or [], key=lambda row: int(row["n"])):
        source = _safe_name(step.get("input"))
        if source not in headers:
            raise ValueError("an assembly input is absent from the source inventory")
        if source in mapping:
            raise ValueError("repeated assembly inputs need an explicit source-column mapping")
        if step.get("operation") not in {"merge", "append"}:
            raise ValueError("an unsupported assembly operation has no column mapping")
        rename = dict(assembly.renamed_keys(step)) if step["operation"] == "merge" else {}
        dropped = set(step.get("using_columns_dropped") or [])
        dropped.update(row["column"] for row in step.get("columns_not_filled") or [])
        mapping[source] = {name: rename.get(name, name) for name in headers[source].column_names
                           if name not in dropped and rename.get(name, name) in columns}
    return mapping


# The review states whose cards never replay into a coding session.
# The option-b ruling (2026-09-24): every other current card replays,
# pending included. Approval still gates the template do-file.
NON_REPLAY_STATES = {"agent_failed", "skipped", "retired"}


def _review_module():
    """The review module under its unique name. The plain name
    "review" belongs to Codes/docreview in a shared test process, so
    the loader imports by file path, as template_builder does."""
    import importlib.util  # noqa: PLC0415
    name = "harmonization_review"
    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(name, HERE / "review.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def _upstream(cards_dir, target):
    live = [card for card in revisions.load_current(cards_dir)
            if str((card.get("review") or {}).get("state") or "pending")
            not in NON_REPLAY_STATES]
    if target is None:
        excluded = set()
    elif isinstance(target, str):
        excluded = {target}
    else:
        excluded = {str(variable) for variable in target}
    while True:
        found = {card["variable"] for card in live if set((card.get("logic") or {}).get("depends_on") or []) & excluded}
        if found <= excluded:
            break
        excluded |= found
    import fidelity
    kept = [card for card in live if card["variable"] not in excluded]
    places = _review_module().template_places(kept)
    base = sorted(kept, key=lambda card: places[card["variable"]]["card"])
    # The stable template order is the base. fidelity.ordered keeps
    # that order and only moves a card whose depends_on requires it.
    # A dependency no kept card provides counts as satisfied here: its
    # block refuses at replay and the replay skips it with a note.
    provided = {str(card["variable"]) for card in base}
    absent = {str(dep) for card in base
              for dep in (card.get("logic") or {}).get("depends_on") or []
              if str(dep) not in provided}
    return fidelity.ordered(base, satisfied=absent)


class ExecutionReader:
    """Source metadata is readable, but only assembly/crosswalk frames execute."""
    def __init__(self, frame, meta, headers, crosswalk_paths):
        self._frame = frame
        self._meta = meta
        self._headers = headers
        self._crosswalk_paths = crosswalk_paths
        self._lookup_cache = {}
        self._derived_labels = {}
        self._derived_values = {}

    def names(self):
        return [DATASET, *sorted(self._crosswalk_paths)]

    def frame(self, name):
        if name == DATASET:
            return self._frame.copy(deep=True)
        if name not in self._crosswalk_paths:
            raise FileNotFoundError("execution can read only assembled.dta and approved crosswalks")
        if name not in self._lookup_cache:
            self._lookup_cache[name] = _execution_frame(self._crosswalk_paths[name])[0]
        return self._lookup_cache[name].copy(deep=True)

    def columns(self, name):
        if name == DATASET:
            labels = {**(self._meta.column_names_to_labels or {}), **self._derived_labels}
            return [(str(column), labels.get(column) or "") for column in self._frame]
        if name not in self._headers:
            raise FileNotFoundError("unknown source metadata handle")
        meta = self._headers[name]
        return [(column, (meta.column_names_to_labels or {}).get(column) or "") for column in meta.column_names]

    def labels(self, name):
        return dict(self.columns(name))

    def value_labels(self, name):
        meta = self._meta if name == DATASET else self._headers.get(name)
        if meta is None:
            raise FileNotFoundError("unknown source metadata handle")
        return {**deepcopy(meta.variable_value_labels or {}), **(deepcopy(self._derived_values) if name == DATASET else {})}

    def profile_inputs(self):
        """Materialized execution data and metadata, kept local to profiling."""
        from types import SimpleNamespace
        import pandas as pd
        meta = SimpleNamespace(**deepcopy(vars(self._meta)))
        meta.column_names = list(self._frame)
        meta.column_names_to_labels = dict(self.columns(DATASET))
        meta.variable_value_labels = self.value_labels(DATASET)
        for column in self._frame:
            if column not in meta.readstat_variable_types:
                kind = "double" if pd.api.types.is_numeric_dtype(self._frame[column]) else "string"
                meta.readstat_variable_types[column] = kind
                meta.original_variable_types[column] = "%12.0g" if kind == "double" else "%80s"
                meta.variable_storage_width[column] = 8 if kind == "double" else 80
            if column in self._derived_values:
                meta.variable_to_label[column] = "upstream_" + column
        import engine
        frame = self._frame.copy(deep=True)
        for column in frame:
            if pd.api.types.is_numeric_dtype(frame[column]):
                frame.loc[engine._is_missing(frame[column].to_numpy(dtype=float)), column] = float("nan")
        return frame, meta

    def storage_type(self, name, column):
        if name == DATASET and column not in self._meta.column_names:
            return str(self._frame[column].dtype)
        meta = self._meta if name == DATASET else self._headers[name]
        return key_tools._storage_types(meta, meta.column_names).get(column, "")

    def display_format(self, name, column):
        """Return one metadata format; never inspect an observation."""
        meta = self._meta if name == DATASET else self._headers[name]
        return str((meta.original_variable_types or {}).get(column) or "")

    def value_label_name(self, name, column):
        """Return the assigned label-set identity from file metadata."""
        meta = self._meta if name == DATASET else self._headers[name]
        return str((meta.variable_to_label or {}).get(column) or "")


@dataclass
class ExecutionContext:
    assembly_path: Path
    reader: ExecutionReader
    receipt: dict
    upstream_cards: list
    source_inventory: list
    crosswalks: list
    plan_path: Path
    _fingerprints: dict
    _source_metadata: dict
    dataset: str = DATASET
    # One sentence per current card whose block the engine refused
    # during replay. The card is skipped; the session still starts.
    replay_notes: tuple = ()

    def using(self, name):
        if name not in self.crosswalks:
            raise ValueError("the using file is not in the approved crosswalk inventory")
        return self.reader.frame(name)

    def resolve(self, dataset: str, variable: str, legend=None) -> str:
        source = (legend or {}).get(dataset, dataset)
        if source == self.dataset:
            if variable not in self.reader._frame:
                raise ValueError("candidate execution column does not exist")
            return variable
        if source in self.crosswalks:
            if variable not in dict(self.reader.columns(source)):
                raise ValueError("candidate crosswalk column does not exist")
            return variable
        mapped = (self.receipt["source_columns"].get(source) or {}).get(variable)
        if not mapped:
            raise ValueError(f"no approved assembly column mapping for {dataset}/{variable}; do not guess a renamed or omitted column")
        return mapped

    def profile_source(self, dataset, legend=None):
        """The actual table for a response profile: persons or a named lookup."""
        source = (legend or {}).get(dataset, dataset)
        if source in self.crosswalks:
            return source, self.reader._crosswalk_paths[source]
        return self.dataset, self.assembly_path

    def assert_unchanged(self):
        for path, expected in self._source_metadata.items():
            if _metadata_fingerprint(_header(Path(path))) != expected:
                raise ValueError("source metadata changed during the run")
        for path, expected in self._fingerprints.items():
            if file_fingerprint(Path(path)) != expected:
                raise ValueError("an approved assembly, upstream card, or crosswalk changed during the run")
        for card in self.upstream_cards:
            folder = self.receipt["cards_dir"]
            state = revisions.current_status(folder, card["variable"])
            if state and state.get("status") != "succeeded":
                raise ValueError("an approved upstream card was superseded during the run")


def _same_key_values(replayed, approved, row_key) -> bool:
    """True when the key columns hold the same values in the same order.

    engine.execute can return an integer key column as float64. The
    values still name the same rows, so a numeric column compares by
    value and not by dtype. An integer above 2**53 has no exact
    float64 form, so that case refuses instead of trusting the floats.
    """
    import numpy as np
    for column in row_key:
        left = replayed[column].to_numpy()
        right = approved[column].to_numpy()
        if left.dtype.kind in "iufb" and right.dtype.kind in "iufb":
            for values in (left, right):
                if values.dtype.kind in "iu" and values.size \
                        and np.abs(values).max() > 2 ** 53:
                    return False
            if not np.array_equal(left.astype(float),
                                  right.astype(float)):
                return False
        elif not np.array_equal(left, right):
            return False
    return True


def load(survey, *, cards_dir=None, target=None, crosswalks_path=None) -> ExecutionContext:
    import engine
    paths = default_paths(survey)
    plan_path, assembled = paths["assembly_plan"], paths["assembled"]
    before = {str(plan_path): file_fingerprint(plan_path)}
    report = _json(plan_path)
    plan_digest = _approved_plan(report, assembled)
    before[str(assembled)] = file_fingerprint(assembled)
    frame, meta = _execution_frame(assembled)
    final_counts = ((report.get("stata") or {}).get("final_run") or {}).get("final") or {}
    if final_counts.get("rows") is not None and int(final_counts["rows"]) != len(frame):
        raise ValueError("the assembled row count differs from the successful final run")
    row_key = list(report.get("append_key") or report.get("master_key") or [])
    if not row_key or any(column not in frame for column in row_key):
        raise ValueError("the approved assembly has no explicit final row identity")
    missing = frame[row_key].isna().any(axis=1)
    for column in row_key:
        if meta.readstat_variable_types.get(column) == "string":
            missing |= frame[column].eq("")
        else:
            missing |= engine._is_missing(frame[column].to_numpy(dtype=float))
    if missing.any() or frame.duplicated(row_key).any():
        raise ValueError("the approved assembly row identity is missing or not unique")
    raw_dir = survey_paths.find_stata_dir(Path(survey))
    if raw_dir is None:
        raise ValueError("source metadata folder is missing")
    headers = {path.name: _header(path) for path in sorted(raw_dir.glob("*.dta"))}
    source_metadata = {name: _metadata_fingerprint(meta) for name, meta in headers.items()}
    mapping = _column_mapping(report, headers, set(frame))
    inventory_path = Path(crosswalks_path) if crosswalks_path else paths["crosswalks"]
    allowed = []
    if inventory_path.is_file():
        before[str(inventory_path)] = file_fingerprint(inventory_path)
        inventory = _json(inventory_path)
        allowed = [_safe_name(row.get("dataset")) for row in inventory.get("crosswalks") or []]
        if DATASET in allowed:
            raise ValueError("a lookup filename collides with the assembled execution handle")
        if len(set(allowed)) != len(allowed):
            raise ValueError("crosswalk inventory repeats a dataset")
    crosswalk_paths = {name: raw_dir / name for name in allowed}
    for name, path in crosswalk_paths.items():
        if name not in headers or not path.is_file() or path.is_symlink():
            raise ValueError("an allow-listed crosswalk is absent or unsafe")
        before[str(path)] = file_fingerprint(path)
    reader = ExecutionReader(frame, meta, headers, crosswalk_paths)
    cards_dir = Path(cards_dir) if cards_dir else paths["cards_dir"]
    candidates = _upstream(cards_dir, target)
    upstream = []
    replay_notes = []
    for card in candidates:
        validate_receipt(
            (card.get("provenance") or {}).get("input_revision"), survey,
            upstream=candidates,
            contract_validation=card.get("contract_validation"))
        card_path = cards_dir / (card["variable"] + ".json")
        before[str(card_path)] = file_fingerprint(card_path)
        if revisions.fingerprint(_json(card_path)) != revisions.fingerprint(card):
            raise ValueError("a current upstream card changed while preparing execution")
        try:
            ran = engine.execute(reader._frame, card["logic"]["stata_block"], using=reader.frame, inventory=allowed)
        except engine.Refusal as refusal:
            before.pop(str(card_path), None)
            replay_notes.append(
                f"the upstream card for {card['variable']} was skipped "
                f"during replay, so its column is absent: {refusal.sentence}")
            continue
        if len(ran["frame"]) != len(frame) or not _same_key_values(ran["frame"], frame, row_key):
            raise ValueError("an upstream coding block changed the approved row identity")
        reader._frame = ran["frame"]
        reader._derived_labels.update(ran["labels"].get("variables") or {})
        for column, labelset in (ran["labels"].get("values") or {}).items():
            reader._derived_values[column] = deepcopy((ran["labels"].get("definitions") or {}).get(labelset) or {})
        upstream.append(card)
    receipt = {"schema_version": 1, "dataset": DATASET,
        "path": _durable_text(assembled.resolve()),
        "plan_fingerprint": plan_digest, "assembly_fingerprint": before[str(assembled)], "row_key": row_key,
        "rows": len(frame), "source_columns": mapping, "source_metadata": source_metadata,
        "cards_dir": _durable_text(cards_dir.resolve()),
        "upstream": [{"variable": card["variable"], "card_sha256": revisions.fingerprint(card)} for card in upstream],
        "crosswalk_inventory": before.get(str(inventory_path)),
        "crosswalks": {name: before[str(path)] for name, path in crosswalk_paths.items()}}
    receipt["input_revision"] = revisions.fingerprint(receipt)
    source_inventory = [{"dataset": name, "variable": column, "label": label}
                        for name in sorted(headers) for column, label in reader.columns(name)]
    context = ExecutionContext(assembled, reader, receipt, upstream, source_inventory, allowed, plan_path, before,
                               {str(raw_dir / name): digest for name, digest in source_metadata.items()},
                               replay_notes=tuple(replay_notes))
    context.assert_unchanged()
    return context
