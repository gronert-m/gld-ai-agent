"""Interpret how a survey's datasets relate, from metadata and documents.

The static relationships check measures value shapes and links what it
can prove. Some deliveries hide the key behind per-file names, and only
the survey's own documents say so. This module hands the survey's
METADATA and its ranked document excerpts to a model and asks for
hypotheses: which datasets merge or append, and on which key columns.

Everything here is a PROPOSAL, never an edge:

  * ``dataset_interpretation.json`` / ``.md``: the roles, every
    hypothesis verbatim, the documents shown and skipped, and the
    honest line for every drop.
  * The measurement path in dataset_relationships.py tests every
    hypothesis against the data. A hypothesis this module emits has
    proven nothing yet, and the sidecars say so.

The packet carries metadata only. Raw data values never enter it: the
column detail comes from one pyreadstat metadataonly read per dataset,
from dataset_relationships.json, and from variable_completeness.json
with the observed-value lists excluded. A test asserts the exclusion.

The model backend is the doc-review adapter stack, the same stack the
label step rides. Model calls are billable. The caller gates them
behind a typed yes or a recorded remote consent; this module never
asks. One call covers the whole survey, because a per-dataset chunk
cannot see a pair.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))
# Codes/varprofile and Codes/readiness are sibling roots.
# dataset_relationships.py inserts them the same way. The document
# extraction helpers and the answer cache are imported from the label
# step, not copied, so one fix serves both steps.
sys.path.insert(0, str(CODES / "varprofile"))
sys.path.insert(0, str(CODES / "readiness"))

import completeness  # noqa: E402
import label_sources  # noqa: E402
import propose_from_documents as label_step  # noqa: E402

SYSTEM_SENTENCE = (
    "You read one survey's metadata and document excerpts and return "
    "exactly one JSON object that matches the given schema, proposing "
    "dataset roles and key hypotheses only when the material supports "
    "them."
)

PROMPT_TEXT = """You interpret how the datasets of one labor force survey fit together.

An NSO produced this survey. The machine measured the datasets and
could not connect some of them. The survey's metadata and its own
documents follow. Your job is to find, in that material only, which
datasets merge or append and on which key columns.

The rules:

1. Use only the metadata and the document excerpts you are given. Do
   not use outside knowledge of other surveys, and do not invent a key
   because it seems plausible. A wrong key written confidently is worse
   than a gap.
2. Mark a hypothesis "sure" only when a document or a label states the
   relationship plainly. When you had to infer, mark it "unsure".
   There is no middle value.
3. Propose nothing when the material says nothing. An empty list is a
   correct answer.
4. left_key and right_key list the key columns in matching order:
   left_key[i] aligns with right_key[i]. Use each file's own column
   names, exactly as the metadata spells them.
5. "expected" is the merge cardinality the material states, or null
   when it states none. The measurement decides the real cardinality
   either way.
6. In evidence, name the document or the label and quote or closely
   paraphrase the line that supports the proposal. Keep it under 30
   words. A "sure" hypothesis without evidence is invalid.
7. Give every dataset a role: household file, person roster, lookup
   table, wave file, or unknown.
8. Return exactly one JSON object matching the schema below. No prose
   before or after it.

The output schema:

{{OUTPUT_SCHEMA}}

{{FILE_CONTEXT}}

The survey metadata and then the document excerpts follow.
"""

ROLE_VALUES = ("household file", "person roster", "lookup table",
               "wave file", "unknown")

# The model returns the hypothesis fields without "source". This module
# stamps source="interpretation" on every emitted hypothesis, so the
# stamp can never depend on the model writing it.
INTERPRETATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["roles", "hypotheses"],
    "properties": {
        "roles": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["dataset", "role", "evidence"],
                "properties": {
                    "dataset": {"type": "string"},
                    "role": {"enum": list(ROLE_VALUES)},
                    "evidence": {"type": "string"},
                },
            },
        },
        "hypotheses": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "left", "right", "left_key",
                             "right_key", "expected", "certainty",
                             "evidence"],
                "properties": {
                    "kind": {"enum": ["merge", "append"]},
                    "left": {"type": "string"},
                    "right": {"type": "string"},
                    "left_key": {"type": "array",
                                 "items": {"type": "string"}},
                    "right_key": {"type": "array",
                                  "items": {"type": "string"}},
                    "expected": {"enum": ["m:1", "1:1", None]},
                    "certainty": {"enum": ["sure", "unsure"]},
                    "evidence": {"type": "string"},
                },
            },
        },
    },
}

_ROLE_KEYS = {"dataset", "role", "evidence"}
_HYPOTHESIS_KEYS = {"kind", "left", "right", "left_key", "right_key",
                    "expected", "certainty", "evidence"}


def validate_interpretation(obj: Any) -> None:
    """Raise ValueError when the model's object breaks the structure.

    This is the STRUCTURAL layer only. A violation here refuses the
    whole answer through the adapter's repair path. Membership checks
    (the named files exist and are CONSIDER, the named columns exist,
    equal key arity) belong to the measurement path and are not asked
    here, on purpose: the measurement validates before any read.
    """
    if not isinstance(obj, dict) or set(obj) != {"roles", "hypotheses"}:
        raise ValueError("expected exactly two keys: roles and hypotheses")
    if not isinstance(obj["roles"], list):
        raise ValueError("roles must be a list")
    for item in obj["roles"]:
        if not isinstance(item, dict) or set(item) != _ROLE_KEYS:
            raise ValueError(
                "every role needs exactly dataset, role and evidence")
        if not isinstance(item["dataset"], str) or not item["dataset"]:
            raise ValueError("dataset must be a non-empty string")
        if item["role"] not in ROLE_VALUES:
            raise ValueError(f"role {item['role']!r} is not one of "
                             f"{list(ROLE_VALUES)}")
        if not isinstance(item["evidence"], str):
            raise ValueError("role evidence must be a string")
    if not isinstance(obj["hypotheses"], list):
        raise ValueError("hypotheses must be a list")
    for item in obj["hypotheses"]:
        if not isinstance(item, dict):
            raise ValueError("each hypothesis must be an object")
        unknown = set(item) - _HYPOTHESIS_KEYS
        if unknown:
            raise ValueError(f"unknown keys: {sorted(unknown)}")
        if item.get("kind") not in ("merge", "append"):
            raise ValueError("kind must be 'merge' or 'append'")
        for side in ("left", "right"):
            if not isinstance(item.get(side), str) or not item[side]:
                raise ValueError(f"{side} must be a non-empty string")
        for side in ("left_key", "right_key"):
            keys = item.get(side)
            if not isinstance(keys, list) or any(
                    not isinstance(k, str) or not k for k in keys):
                raise ValueError(
                    f"{side} must be a list of non-empty strings")
            if item["kind"] == "merge" and not keys:
                raise ValueError(f"a merge hypothesis needs {side}")
        if item.get("expected") not in ("m:1", "1:1", None):
            raise ValueError("expected must be 'm:1', '1:1' or null")
        if item.get("certainty") not in ("sure", "unsure"):
            raise ValueError("certainty must be 'sure' or 'unsure'")
        evidence = item.get("evidence")
        if not isinstance(evidence, str):
            raise ValueError("evidence must be a string")
        if item["certainty"] == "sure" and not evidence.strip():
            raise ValueError("a sure hypothesis must cite its evidence")


class InterpretationContracts:
    """The two contract hooks the adapter stack reads, nothing more."""

    raw = {"ai_classifier_schema": INTERPRETATION_SCHEMA}

    @staticmethod
    def validate_classifier_output(obj: Any) -> None:
        validate_interpretation(obj)


# ---------------------------------------------------------------------------
# documents
# ---------------------------------------------------------------------------

# This step's OWN hint table. It copies the label step's tokens and adds
# the words that name how files relate: sampling and design documents
# state the frame and the keys, instructions and concepts documents
# state the file layout, reports summarize both. The label step's
# DOC_HINTS dict itself is never touched.
DOC_HINTS = {
    **completeness.DOC_HINTS,
    "sampling": 4, "design": 4, "instruction": 3, "concepts": 3,
    "report": 2,
}
DOC_EXTENSIONS = completeness.DOC_EXTENSIONS
# A bare tabular file is data-shaped. It enters only when the doc check
# classified it as documentation, which the doc check does by filing it
# under the survey's Doc folder.
TABULAR_SUFFIXES = {".csv", ".xls", ".xlsx", ".xlsm"}

# The label step's budgets govern here too: 12 documents, 25,000
# characters each, 80,000 in total, applied by the shared gatherer.
MAX_DOCS = label_step.MAX_DOCS
MAX_CHARS_PER_DOC = label_step.MAX_CHARS_PER_DOC
MAX_TOTAL_DOC_CHARS = label_step.MAX_TOTAL_DOC_CHARS

MAX_META_CHARS_TOTAL = 40_000
# How many other-column entries one dataset keeps when the last trim
# step runs. The candidate key columns are never capped.
OTHER_COLUMNS_CAP = 60

CACHE_NAME = "interpretation_answers.json"
SIDECAR_JSON = "dataset_interpretation.json"
SIDECAR_MD = "dataset_interpretation.md"
OUTPUT_NAMES = (SIDECAR_JSON, SIDECAR_MD)


def find_documents(doc_root: Path,
                   metadata_dir: Path | None = None
                   ) -> tuple[list[dict], list[dict]]:
    """(candidates, refused) for this step, best-ranked first.

    A candidate is a hint-named document inside ``doc_root``. Two
    classes are refused with a note instead of ranked: any file under a
    Data directory, and a bare tabular file the doc check did not
    classify as documentation (the doc check files documentation under
    the survey's Doc folder). Files with no hint are skipped silently,
    like the label step's scan.
    """
    doc_root = Path(doc_root).resolve()
    metadata_dir = Path(metadata_dir).resolve() if metadata_dir else None
    root_is_doc = doc_root.name.lower() == "doc"
    found: list[dict] = []
    refused: list[dict] = []
    # An archived document is out of the run. The walk removes Data/Archive
    # and Doc/Archive before it lists them, so no archived file is a candidate.
    for path in label_sources.walk_unarchived(doc_root):
        if not path.is_file() or path.suffix.lower() not in DOC_EXTENSIONS:
            continue
        rel = path.relative_to(doc_root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if "variable_completeness" in rel.parts:
            continue
        if metadata_dir is not None and (
                metadata_dir == path.parent
                or metadata_dir in path.parents):
            # The survey's own reports and logs are outputs, not survey
            # documents, and must not feed the model back its own words.
            continue
        lowered = str(rel).lower()
        score = sum(weight for hint, weight in DOC_HINTS.items()
                    if hint in lowered)
        if not score:
            continue
        folders = {part.lower() for part in rel.parts[:-1]}
        if "data" in folders:
            refused.append({"file": str(rel),
                            "note": "under a Data directory; refused"})
            continue
        if (path.suffix.lower() in TABULAR_SUFFIXES
                and not root_is_doc and "doc" not in folders):
            refused.append({
                "file": str(rel),
                "note": ("a bare tabular file the doc check did not "
                         "classify as documentation; refused")})
            continue
        found.append({"file": str(rel), "score": score,
                      "size_bytes": path.stat().st_size})
    found.sort(key=lambda entry: (-entry["score"], -entry["size_bytes"],
                                  entry["file"]))
    return found[:25], refused


# ---------------------------------------------------------------------------
# the metadata block
# ---------------------------------------------------------------------------

# key_meta fields that are SHAPE statistics. Everything else stays out:
# "values" and "colliding" hold data values, and "max_int"/"min_int"
# are bounds computed from data values, so none of them may travel.
_KEY_META_FIELDS = ("ratio", "distinct", "nonmissing", "exact_unique",
                    "missing_keys", "float_typed", "zero_padded", "text",
                    "all_digits", "collision", "group")

VALUE_LABEL_PAIR_CAP = 10


def load_relationships(metadata_dir: Path) -> dict[str, Any]:
    """The static report this step builds on. Missing means the caller
    ran the steps out of order, and that is an error, not a status."""
    path = Path(metadata_dir) / "dataset_relationships.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} does not exist. Run the relationships check first; "
            "the interpretation reads its report.")
    return json.loads(path.read_text(encoding="utf-8"))


def load_completeness(metadata_dir: Path) -> list[dict[str, Any]]:
    """Every completeness summary, from BOTH layouts.

    One dataset puts the report at metadata/variable_completeness.json.
    Several datasets put one report per dataset under
    metadata/variable_completeness/. The same convention
    survey_board.completeness_cell reads. A summary that does not parse
    is skipped; completeness detail is advisory here.
    """
    metadata_dir = Path(metadata_dir)
    paths: list[Path] = []
    flat = metadata_dir / "variable_completeness.json"
    if flat.is_file():
        paths.append(flat)
    nested = metadata_dir / "variable_completeness"
    if nested.is_dir():
        paths.extend(sorted(nested.rglob("variable_completeness.json")))
    summaries: list[dict[str, Any]] = []
    for path in paths:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(value, dict):
            summaries.append(value)
    return summaries


def read_dataset_metadata(stata_dir: Path) -> dict[str, dict[str, Any]]:
    """One metadataonly read per dataset: labels, formats, value labels.

    Keyed by file name. The read never touches data values. A file that
    cannot be read gets a note instead of columns.
    """
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(Path(stata_dir).glob("*.dta")):
        try:
            import pyreadstat  # noqa: PLC0415

            _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
        except Exception as exc:  # noqa: BLE001 - one bad file is a note
            out[path.name] = {
                "note": f"metadata unreadable: {type(exc).__name__}: {exc}"}
            continue
        labels = dict(meta.column_names_to_labels or {})
        formats = dict(getattr(meta, "original_variable_types", None) or {})
        types = dict(getattr(meta, "readstat_variable_types", None) or {})
        value_labels = {
            name: {str(code): str(text) for code, text in mapping.items()}
            for name, mapping
            in (getattr(meta, "variable_value_labels", None) or {}).items()}
        out[path.name] = {
            "columns": [str(c) for c in meta.column_names],
            "labels": labels,
            "formats": formats,
            "types": types,
            "value_labels": value_labels,
        }
    return out


def _candidate_names(report: dict[str, Any]) -> set[str]:
    """Lowercased column names that deserve full detail: the key
    candidates the static check already talks about. Gathered across
    the survey; a name that is a candidate anywhere gets full detail
    everywhere, which errs toward showing the model more."""
    names: set[str] = set()

    def add(value: Any) -> None:
        if isinstance(value, str) and value:
            names.add(value.lower())

    for link in report.get("links") or []:
        on = link.get("on")
        if isinstance(on, list):
            for name in on:
                add(name)
        else:
            add(on)
        rename = link.get("rename") or {}
        add(rename.get("from"))
        add(rename.get("to"))
    for entry in report.get("searched_candidates") or []:
        for candidate in entry.get("candidates") or []:
            if isinstance(candidate, dict):
                add(candidate.get("in_a"))
                add(candidate.get("in_b"))
                add(candidate.get("stem"))
            else:
                add(candidate)
    for dataset in report.get("datasets") or []:
        for field in ("link_vars", "group_vars", "small_vars", "key_meta"):
            value = dataset.get(field)
            if isinstance(value, dict):
                for name in value:
                    add(name)
            elif isinstance(value, list):
                for name in value:
                    add(name)
    return names


def _completeness_by_dataset(summaries: list[dict[str, Any]]
                             ) -> dict[str, dict[str, dict[str, Any]]]:
    """dataset file name -> variable name (lowercase) -> its record."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for summary in summaries:
        name = Path(str(summary.get("dataset") or "")).name.lower()
        if not name:
            continue
        records = out.setdefault(name, {})
        for record in summary.get("variables") or []:
            variable = str(record.get("variable") or "")
            if variable:
                records[variable.lower()] = record
    return out


def _column_entry(column: str, dataset_meta: dict[str, Any],
                  record: dict[str, Any] | None, rows: int,
                  signal: str | None, key_meta: dict[str, Any] | None,
                  full: bool, level: int) -> dict[str, Any]:
    """One column for the packet, at one trim level.

    Levels: 0 full; 1 drops the value-label pairs; 2 drops the key_meta
    stats; 3 drops the labels of non-candidate columns; 4 is handled by
    the caller (it caps the non-candidate column list).
    """
    entry: dict[str, Any] = {"name": column}
    dtype = (dataset_meta.get("types") or {}).get(column)
    if dtype:
        entry["dtype"] = str(dtype)
    fmt = (dataset_meta.get("formats") or {}).get(column)
    if fmt:
        entry["format"] = str(fmt)
    label = (dataset_meta.get("labels") or {}).get(column)
    if not label and record is not None:
        label = record.get("variable_label")
    if label and (full or level < 3):
        entry["label"] = str(label)
    if signal:
        # The claim travels on every column, candidate or not, so the
        # model never proposes sex or a weight as a key part.
        entry["gld_signal"] = signal
    if not full:
        return entry
    pairs = (dataset_meta.get("value_labels") or {}).get(column) or {}
    if pairs:
        entry["value_labels_total"] = len(pairs)
        if level < 1:
            shown = sorted(pairs.items(), key=lambda kv: kv[0])
            entry["value_labels"] = [f"{code}: {text}"
                                     for code, text in shown
                                     [:VALUE_LABEL_PAIR_CAP]]
    if record is not None:
        distinct = record.get("distinct_values")
        if isinstance(distinct, int):
            entry["distinct_values"] = distinct
            if rows:
                entry["uniqueness_ratio"] = round(distinct / rows, 4)
    if key_meta and level < 2:
        stats = {field: key_meta[field] for field in _KEY_META_FIELDS
                 if field in key_meta}
        if stats:
            entry["key_meta"] = stats
    return entry


def build_metadata(report: dict[str, Any],
                   summaries: list[dict[str, Any]],
                   dataset_meta: dict[str, dict[str, Any]]
                   ) -> tuple[str, list[str]]:
    """(the metadata text, the trims applied to fit the budget).

    Candidate key columns carry full detail. The other columns carry
    name, dtype, format and label. When the block still exceeds
    MAX_META_CHARS_TOTAL, the trims apply in a fixed order and the
    sidecar names each one, so a reader knows what the model did not
    see. Data values never enter at any level.
    """
    candidates = _candidate_names(report)
    by_dataset = _completeness_by_dataset(summaries)

    def render(level: int) -> str:
        datasets_out: list[dict[str, Any]] = []
        for dataset in report.get("datasets") or []:
            name = str(dataset.get("name") or "")
            rows = int(dataset.get("rows") or 0)
            verdict = str(dataset.get("verdict") or "")
            entry: dict[str, Any] = {"file": name, "rows": rows,
                                     "verdict": verdict}
            if verdict != "CONSIDER":
                datasets_out.append(entry)
                continue
            meta = dataset_meta.get(name) or {}
            if meta.get("note"):
                entry["note"] = meta["note"]
            signals = {str(s.get("variable") or "").lower():
                       str(s.get("gld_target") or "")
                       for s in dataset.get("signals") or []
                       if isinstance(s, dict)}
            key_meta = dataset.get("key_meta") \
                if isinstance(dataset.get("key_meta"), dict) else {}
            records = by_dataset.get(name.lower(), {})
            columns: list[dict[str, Any]] = []
            others_shown = 0
            others_hidden = 0
            for column in meta.get("columns") or []:
                lower = column.lower()
                full = lower in candidates
                if not full and level >= 4:
                    if others_shown >= OTHER_COLUMNS_CAP:
                        others_hidden += 1
                        continue
                    others_shown += 1
                columns.append(_column_entry(
                    column, meta, records.get(lower), rows,
                    signals.get(lower) or None,
                    key_meta.get(column) or key_meta.get(lower),
                    full, level))
            entry["columns"] = columns
            if others_hidden:
                entry["columns_not_shown"] = others_hidden
            datasets_out.append(entry)
        block = {
            "datasets": datasets_out,
            "links_already_measured": [
                {key: link.get(key) for key in
                 ("a", "b", "on", "cardinality", "overlap")}
                for link in report.get("links") or []],
            "searched_candidates": report.get("searched_candidates") or [],
        }
        return json.dumps(block, indent=2, default=str)

    trim_names = ("value_label_pairs", "key_meta_stats",
                  "labels_of_other_columns", "other_columns_capped")
    text = render(0)
    level = 0
    while len(text) > MAX_META_CHARS_TOTAL and level < len(trim_names):
        level += 1
        text = render(level)
    return text, list(trim_names[:level])


def build_packet(survey_id: str, metadata_text: str,
                 documents: list[dict]) -> dict[str, Any]:
    """One packet for the whole survey. Dataset chunking is forbidden:
    a chunk cannot see a pair, so the survey travels whole."""
    doc_text = "\n\n".join(
        f"===== document: {doc['file']} =====\n{doc['text']}"
        for doc in documents)
    payload = ("## Survey metadata\n\n" + metadata_text
               + "\n\n## Document excerpts\n\n" + doc_text)
    return {
        "current_file_name": f"{survey_id}:interpretation",
        "payload_kind": "text",
        "content": {"label": "survey metadata and document excerpts",
                    "text": payload},
        "buildable": True,
        "file_hash": hashlib.sha256(payload.encode()).hexdigest(),
        "notes": [f"{len(documents)} documents"],
    }


# ---------------------------------------------------------------------------
# the cache and the adapter
# ---------------------------------------------------------------------------


def question_fingerprint() -> str:
    """A fingerprint of the prompt, the system sentence AND the schema,
    per the label doctrine: an edit to any of the three re-asks the
    packet once, because the question changed."""
    text = json.dumps([PROMPT_TEXT, SYSTEM_SENTENCE, INTERPRETATION_SCHEMA],
                      sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def cache_key(packet: dict, adapter: Any) -> str | None:
    payload_hash = packet.get("file_hash")
    if not payload_hash:
        return None
    raw = (f"{payload_hash}|{label_step.model_id_of(adapter)}|"
           f"{question_fingerprint()}")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_adapter(provider: str):
    """A live adapter for one backend, mirroring the label step's.
    Imports are deferred so the tests, which inject a fake, never touch
    the SDK or the gateway. The CallBudget is the same ceiling
    doc-review runs under: one packet plus the repair rounds, capped."""
    import dataclasses

    docreview = str(CODES / "docreview")
    if docreview not in sys.path:
        sys.path.insert(0, docreview)
    import classifier_config  # noqa: PLC0415
    import model_adapter  # noqa: PLC0415

    config = dataclasses.replace(classifier_config.default_config(),
                                 mode="live")
    budget = model_adapter.CallBudget(config.cost.max_total_model_calls)
    if provider == "wb_gateway":
        import gateway_adapter  # noqa: PLC0415
        import gld_settings  # noqa: PLC0415

        config = dataclasses.replace(
            config,
            model=dataclasses.replace(
                config.model, provider="wb_gateway",
                id=gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol")))

        class _GatewayInterpretAdapter(gateway_adapter.GatewayAdapter):
            def build_request(self, packet, history=()):
                request = super().build_request(packet, history)
                request["instructions"] = SYSTEM_SENTENCE
                return request

        return _GatewayInterpretAdapter(config, InterpretationContracts(),
                                        prompt_text=PROMPT_TEXT,
                                        budget=budget)

    class _InterpretAdapter(model_adapter.ModelAdapter):
        def build_request(self, packet, history=()):
            request = super().build_request(packet, history)
            request["system"] = SYSTEM_SENTENCE
            return request

    return _InterpretAdapter(config, InterpretationContracts(),
                             prompt_text=PROMPT_TEXT, budget=budget)


def _usage_of(outcome: Any) -> dict[str, Any]:
    """Tokens in and out for one call, from whatever the adapter
    reports. An adapter that reports nothing gets an honest marker,
    never invented zeros."""
    usage = getattr(outcome, "usage", None)
    if usage is None:
        return {"usage_reported": False}
    if hasattr(usage, "as_dict"):
        try:
            return dict(usage.as_dict())
        except Exception:  # noqa: BLE001 - usage is advisory
            return {"usage_reported": False}
    if isinstance(usage, dict):
        return dict(usage)
    out: dict[str, Any] = {}
    for name in ("input_tokens", "output_tokens",
                 "cache_read_input_tokens", "cache_creation_input_tokens"):
        value = getattr(usage, name, None)
        if isinstance(value, int):
            out[name] = value
    return out or {"usage_reported": False}


# ---------------------------------------------------------------------------
# the step
# ---------------------------------------------------------------------------

SKIP_SENTENCES = {
    "no_readable_documents": (
        "No document could be read, so the model was not asked. Zero "
        "billable calls were made. The shapes verdict stands."),
    "model_call_failed": (
        "The model call failed. No hypothesis was recorded and nothing "
        "was applied. The shapes verdict stands."),
    "model_output_invalid": (
        "The model's answer did not match the schema and was refused "
        "whole. No hypothesis was recorded. The shapes verdict stands."),
    "nothing_proposed": (
        "The model read the material and proposed nothing. An empty "
        "answer is a valid answer."),
}


def _hypothesis_words(item: dict[str, Any]) -> str:
    keys = "+".join(item.get("left_key") or []) or "no key"
    return (f"{item.get('kind')} {item.get('left')} with "
            f"{item.get('right')} on {keys}")


def _accept_hypotheses(returned: list[dict[str, Any]]
                       ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(kept, dropped). The hypotheses travel as returned, with the
    source stamp added. Only two drops happen here, each with an honest
    line: a file proposed against itself, and an exact duplicate of an
    earlier proposal. Membership belongs to the measurement path.
    """
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for item in returned:
        words = _hypothesis_words(item)
        if str(item.get("left", "")).lower() == \
                str(item.get("right", "")).lower():
            dropped.append({"hypothesis": words,
                            "note": "the proposal names one file on both "
                                    "sides; dropped"})
            continue
        fingerprint = (item.get("kind"), item.get("left"),
                       item.get("right"),
                       tuple(item.get("left_key") or []),
                       tuple(item.get("right_key") or []))
        if fingerprint in seen:
            dropped.append({"hypothesis": words,
                            "note": "an exact duplicate of an earlier "
                                    "proposal; dropped"})
            continue
        seen.add(fingerprint)
        kept.append({**item, "source": "interpretation"})
    return kept, dropped


def run_interpretation(stata_dir: Path, metadata_dir: Path,
                       adapter: Any, doc_root: Path) -> dict[str, Any]:
    """The whole interpretation step for one survey.

    The adapter is any object with ``classify(packet) -> outcome`` where
    the outcome has ``obj`` and ``valid``; the tests inject a fake, the
    pipeline passes a live one. Returns a dict whose keys include
    ``status`` (proposals_ready, nothing_proposed,
    no_readable_documents, model_call_failed or model_output_invalid),
    ``hypotheses``, ``calls_made`` and ``roles``. Writes the two
    sidecars itself, on every status, so an earlier run's proposals
    never outlive a run that produced none.
    """
    stata_dir = Path(stata_dir)
    metadata_dir = Path(metadata_dir)
    doc_root = Path(doc_root)
    remove_stale_outputs(metadata_dir)
    report = load_relationships(metadata_dir)
    summaries = load_completeness(metadata_dir)
    survey_id = str((summaries[0].get("survey") if summaries else None)
                    or doc_root.name)
    result: dict[str, Any] = {
        "survey": survey_id,
        "interpreted_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "nothing_proposed",
        "calls_made": 0,
        "cache_hits": 0,
        "calls": [],
        "documents_used": [],
        "documents_skipped": [],
        "metadata_chars": None,
        "metadata_trimmed": [],
        "roles": [],
        "hypotheses": [],
        "dropped": [],
        "counts": {"datasets": len(report.get("datasets") or []),
                   "proposed": 0, "sure": 0, "unsure": 0},
    }

    candidates, refused = find_documents(doc_root, metadata_dir)
    documents, skipped = label_step.gather_documents(doc_root, candidates)
    result["documents_used"] = [
        {key: doc[key] for key in ("file", "chars", "note")}
        for doc in documents]
    result["documents_skipped"] = refused + skipped
    if not documents:
        result["status"] = "no_readable_documents"
        _finish(result, metadata_dir)
        return result

    dataset_meta = read_dataset_metadata(stata_dir)
    metadata_text, trimmed = build_metadata(report, summaries, dataset_meta)
    result["metadata_chars"] = len(metadata_text)
    result["metadata_trimmed"] = trimmed
    packet = build_packet(survey_id, metadata_text, documents)

    cache = label_step.AnswerCache(metadata_dir / CACHE_NAME)
    answer_key = cache_key(packet, adapter)
    obj = cache.get(answer_key)
    if obj is not None:
        try:
            # A cached answer is checked against TODAY'S structure. An
            # answer stored under an older one is a miss, asked again.
            validate_interpretation(obj)
        except ValueError:
            obj = None
            cache.hits -= 1
    if obj is None:
        result["calls_made"] = 1
        try:
            outcome = adapter.classify(packet)
        except Exception as exc:  # a transport failure, refusal, or the cap
            # The adapter already retried what it could. The sidecars
            # record the failure and carry no hypothesis at all.
            result["status"] = "model_call_failed"
            result["errors"] = [f"{type(exc).__name__}: {exc}"]
            _finish(result, metadata_dir)
            return result
        result["calls"].append(_usage_of(outcome))
        if not getattr(outcome, "valid", False):
            # The adapter already spent its repair budget; a bad object
            # at this point is a stop, never something to keep half of.
            result["status"] = "model_output_invalid"
            result["errors"] = list(getattr(outcome, "errors", ()))
            _finish(result, metadata_dir)
            return result
        obj = outcome.obj
        try:
            # The adapter validated already; this re-check guards
            # against an adapter that did not (a fake, or a future bug).
            validate_interpretation(obj)
        except ValueError as exc:
            result["status"] = "model_output_invalid"
            result["errors"] = [str(exc)]
            _finish(result, metadata_dir)
            return result
        # Stored the moment it is paid for, never at the end of the run.
        cache.put(answer_key, obj,
                  str(packet.get("current_file_name") or ""))

    result["roles"] = list(obj.get("roles") or [])
    kept, dropped = _accept_hypotheses(list(obj.get("hypotheses") or []))
    result["hypotheses"] = kept
    result["dropped"] = dropped
    result["counts"]["proposed"] = len(kept)
    result["counts"]["sure"] = sum(
        1 for h in kept if h.get("certainty") == "sure")
    result["counts"]["unsure"] = sum(
        1 for h in kept if h.get("certainty") == "unsure")
    result["cache_hits"] = cache.hits
    result["attribution"] = adapter.attribution() \
        if hasattr(adapter, "attribution") else {}
    result["status"] = "proposals_ready" if kept else "nothing_proposed"
    _finish(result, metadata_dir)
    return result


def _finish(result: dict[str, Any], metadata_dir: Path) -> None:
    try:
        write_sidecars(result, metadata_dir)
    except OSError:
        remove_stale_outputs(metadata_dir)
        raise
    _record_runlog(result, metadata_dir)


def _record_runlog(result: dict[str, Any], metadata_dir: Path) -> None:
    """One runlog entry of kind ``interpretation``. The log must never
    stop the run; runlog.record already swallows its own failures, and
    this wrapper swallows the import too."""
    try:
        import runlog  # noqa: PLC0415

        status = result.get("status")
        counts = result.get("counts") or {}
        runlog.RunLog(metadata_dir, "data",
                      str(result.get("survey") or "")).record(
            "interpretation",
            outcome=("done" if status in ("proposals_ready",
                                          "nothing_proposed")
                     else str(status)),
            datasets=counts.get("datasets"),
            proposals=counts.get("proposed"),
            sure=counts.get("sure"),
            unsure=counts.get("unsure"),
            cache_hits=result.get("cache_hits"),
            calls=result.get("calls_made"))
    except Exception:  # noqa: BLE001 - a log must never stop the step
        pass


# ---------------------------------------------------------------------------
# the sidecars
# ---------------------------------------------------------------------------


def _write_atomic(path: Path, text: str) -> None:
    """Write whole or not at all. A reader that races the writer sees
    the old file or the new one, never a torn one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".part")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def remove_stale_outputs(metadata_dir: Path) -> list[str]:
    """Remove this step's sidecars from an earlier run. Returns what
    went. The pipeline calls this when a run declines or skips the
    step, so yesterday's proposals never read as today's. The folder
    itself is left alone."""
    metadata_dir = Path(metadata_dir)
    removed = []
    for name in OUTPUT_NAMES:
        path = metadata_dir / name
        if path.exists():
            path.unlink()
            removed.append(name)
    return removed


def write_sidecars(result: dict[str, Any],
                   metadata_dir: Path) -> dict[str, Path]:
    """dataset_interpretation.json and .md, written on every status.

    A failed or empty run overwrites what an earlier run wrote, which
    is the remove_stale_outputs doctrine applied by replacement: the
    sidecar on disk always describes the LAST run, and a failure
    sidecar carries zero hypotheses, never a partial answer.
    """
    metadata_dir = Path(metadata_dir)
    json_path = metadata_dir / SIDECAR_JSON
    _write_atomic(json_path, json.dumps(result, indent=2, default=str) + "\n")

    cell = lambda text: str(text).replace("|", "\\|")  # noqa: E731
    status = str(result.get("status") or "")
    counts = result.get("counts") or {}
    lines = [
        "# Dataset interpretation",
        "",
        "A model read the survey's metadata and its own documents and "
        "proposed how the datasets relate. Every hypothesis here is a "
        "proposal, not a fact: the measurement in the relationships "
        "check decides, and nothing here creates a merge.",
        "",
        f"- Survey: `{result.get('survey')}`",
        f"- Status: `{status}`",
        f"- Hypotheses: {counts.get('proposed', 0)} "
        f"({counts.get('sure', 0)} sure, {counts.get('unsure', 0)} unsure)",
        f"- Model calls: {result.get('calls_made', 0)}, "
        f"answered from cache: {result.get('cache_hits', 0)}",
        "",
    ]
    if status in SKIP_SENTENCES:
        lines += [SKIP_SENTENCES[status], ""]
    for error in result.get("errors") or []:
        lines.append(f"- error: {cell(error)}")
    if result.get("errors"):
        lines.append("")
    calls = result.get("calls") or []
    if calls:
        lines += ["## Calls", ""]
        for index, usage in enumerate(calls, start=1):
            if usage.get("usage_reported") is False:
                lines.append(f"- call {index}: the adapter reported no "
                             "token usage")
            else:
                lines.append(
                    f"- call {index}: {usage.get('input_tokens', 0)} "
                    f"tokens in, {usage.get('output_tokens', 0)} "
                    "tokens out")
        lines.append("")
    roles = result.get("roles") or []
    if roles:
        lines += ["## Roles", "",
                  "| Dataset | Role | Evidence |", "|---|---|---|"]
        for role in roles:
            lines.append(f"| `{cell(role.get('dataset'))}` | "
                         f"{cell(role.get('role'))} | "
                         f"{cell(role.get('evidence'))} |")
        lines.append("")
    hypotheses = result.get("hypotheses") or []
    if hypotheses:
        lines += ["## Hypotheses (unmeasured proposals)", "",
                  "| Kind | Left | Right | Left key | Right key | "
                  "Expected | Certainty | Evidence |",
                  "|---|---|---|---|---|---|---|---|"]
        for item in hypotheses:
            lines.append(
                f"| {cell(item.get('kind'))} | `{cell(item.get('left'))}` "
                f"| `{cell(item.get('right'))}` | "
                f"{cell(', '.join(item.get('left_key') or []))} | "
                f"{cell(', '.join(item.get('right_key') or []))} | "
                f"{cell(item.get('expected') or '')} | "
                f"{cell(item.get('certainty'))} | "
                f"{cell(item.get('evidence'))} |")
        lines.append("")
    if result.get("dropped"):
        lines += ["## Dropped from the model's answer", ""]
        for item in result["dropped"]:
            lines.append(f"- {cell(item.get('hypothesis'))}: "
                         f"{cell(item.get('note'))}")
        lines.append("")
    if result.get("metadata_trimmed"):
        lines += ["## Metadata trimmed to fit the budget", ""]
        for name in result["metadata_trimmed"]:
            lines.append(f"- {name}")
        lines.append("")
    if result.get("documents_used"):
        lines += ["## Documents the model was shown", ""]
        for doc in result["documents_used"]:
            note = f" ({doc['note']})" if doc.get("note") else ""
            lines.append(f"- `{doc['file']}`: {doc['chars']} characters"
                         f"{note}")
        lines.append("")
    if result.get("documents_skipped"):
        lines += ["## Documents skipped", ""]
        for doc in result["documents_skipped"]:
            lines.append(f"- `{doc['file']}`: {doc['note']}")
        lines.append("")
    md_path = metadata_dir / SIDECAR_MD
    _write_atomic(md_path, "\n".join(lines))
    return {"json": json_path, "md": md_path}
