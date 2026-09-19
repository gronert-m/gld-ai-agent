"""Say what each dataset of one survey is, and which one is the master.

This is the first step of the assembly work. Before a person merges or
appends anything, they need a short table:

    dataset name | classification | position | note

The classification says what the dataset IS, in at most 20 characters:
``all-in-one`` for a survey delivered as one file, ``educ & labor`` for a
file that holds two modules, ``labor over-15`` for a labor module on the
over-15 sample, ``january-only`` for a month slice. The words come from
``classification_vocabulary.yaml``. A model picks the words; the code
checks them against the file and counts every word the file does not
hold, so a reader sees what the vocabulary is missing.

The position says which dataset is the MASTER (M), which ones are used
(U), and which ones are not relevant to GLD (X). The model says, for each
dataset, whether it is relevant to GLD and why, from what the dataset
holds: a dataset is not relevant when no GLD variable can come from it
and no merge needs it to join another relevant dataset. The model's
answer alone sets X. No word list and no rule in the code decides
relevance. An X dataset gets no key search and is not merged.

The master is computed here, in code, among the relevant datasets only,
and never asked of a model. The rule is Angelo's, it must give the same
answer on every run, and a model cannot promise that. In order:

  0. A survey file before a lookup, crosswalk or aggregate table, when
     the survey holds both kinds.
  a. An append case first. When two or more datasets are period slices
     of the same structure, the earliest period is the master, because
     the appends come before any merge.
  b. Otherwise the file that carries the sampling variables.
  c. Then the household level over the person level.
  d. Then the bigger sample, by rows.
  e. Then over-15 over under-15.
  f. Then the first file name, so the answer is stable.

Exactly one relevant dataset is the master, and every other relevant
dataset is U. When no dataset is relevant there is no master and no
plan. The master's note ends with the rule that chose it, in plain
words, and an X dataset's note ends with the model's reason.

ONE model call covers the whole survey, because a per-dataset call cannot
see that two files are slices of one another. The payload carries, per
dataset: the file name, the row count, the variable count, every variable
name with its label, the number of categories of every categorical
variable, and the profile's own facts about sampling variables, keys and
a period variable. A label that only repeats the variable name is sent
as no label (category_labels.is_real_variable_label). When the variable
and categories profile and the labels ran, a variable with no label in
the file carries the proposed label, marked "proposed from the
questionnaire, not in the file", and a categorical variable carries the
texts of its value labels, without the ones that only repeat their own
code. Value labels are metadata. NO data value ever enters the payload.
``payload_entry`` is an allow list, and a test greps the payload for two
sentinels that sit in the fixture's data cells.

Model calls are billable. The prep pipeline asks once, before this step
runs; this module never asks. The answer is cached on a hash of the exact
payload, so a second run on an unchanged survey costs nothing.

    python3 dataset_classification.py <survey folder> [--out DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import numbers
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

VOCABULARY_PATH = HERE / "classification_vocabulary.yaml"
PROMPT_PATH = HERE / "prompts" / "dataset-classification.md"
SCHEMA_PATH = HERE / "schemas" / "dataset-classification.schema.json"

SYSTEM_SENTENCE = (
    "You read the metadata of one survey's datasets and return exactly "
    "one JSON object that matches the given schema, saying what each "
    "dataset is, what it holds and whether it is relevant to GLD, for "
    "every file you were given and for no other file."
)

CACHE_NAME = "classification_answers.json"
JSON_NAME = "dataset-classification.json"
MD_NAME = "dataset-classification.md"
OUTPUT_NAMES = (JSON_NAME, MD_NAME)

# A note is one paragraph. A model that writes an essay is cut here, and
# the cut is visible, because a silent cut reads as a finished sentence.
MAX_NOTE_CHARS = 600
# About five concepts is what Angelo asked for. Fewer than three is thin
# enough to put the whole run in review.
MIN_CONCEPTS = 3
MAX_CONCEPTS = 8
# The value-label texts one categorical variable sends at most. A code
# list of several hundred occupations would fill the call on its own.
MAX_CATEGORY_TEXTS = 30
# The position of a dataset the model found not relevant to GLD.
NOT_RELEVANT = "X"
NO_RELEVANT_SENTENCE = ("no dataset is relevant to GLD, so there is no "
                        "master and no assembly plan")


# ---------------------------------------------------------------------------
# the vocabulary, the prompt and the schema
# ---------------------------------------------------------------------------


def load_vocabulary(path: Path | str | None = None) -> dict[str, Any]:
    """The word lists, read from the YAML file.

    Read every time rather than cached in a module constant, so a test
    can hand in its own file and an edit to the real one takes effect on
    the next run.
    """
    import yaml  # noqa: PLC0415

    text = Path(path or VOCABULARY_PATH).read_text(encoding="utf-8")
    raw = yaml.safe_load(text) or {}
    vocabulary = {
        "modules": [str(w) for w in raw.get("modules") or []],
        "subsets": [str(w) for w in raw.get("subsets") or []],
        "periods": [str(w) for w in raw.get("periods") or []],
        "period_patterns": [str(w) for w in raw.get("period_patterns") or []],
        "whole": [str(w) for w in raw.get("whole") or []],
        "structures": [str(w) for w in raw.get("structures") or []],
        "gld_concepts": [str(w) for w in raw.get("gld_concepts") or []],
        "join": str(raw.get("join") or " & "),
        "max_length": int(raw.get("max_length") or 20),
    }
    vocabulary["words"] = set(vocabulary["modules"] + vocabulary["subsets"]
                              + vocabulary["periods"] + vocabulary["whole"]
                              + vocabulary["structures"])
    return vocabulary


def render_vocabulary(vocabulary: dict[str, Any]) -> str:
    """The word lists as the prompt shows them."""
    lines = [
        "module words: " + ", ".join(vocabulary["modules"]),
        "subset words: " + ", ".join(vocabulary["subsets"]),
        "period words: " + ", ".join(vocabulary["periods"]),
        "a numbered round: " + ", ".join(vocabulary["period_patterns"]),
        "one whole survey: " + ", ".join(vocabulary["whole"]),
        "a table that is not a survey module: "
        + ", ".join(vocabulary.get("structures") or []),
        f'two modules join with "{vocabulary["join"]}"',
        f"the whole string is at most {vocabulary['max_length']} characters",
        "no word says whether a dataset is relevant to GLD: answer "
        "relevant and relevance_reason from what the dataset holds",
    ]
    return "\n".join(f"- {line}" for line in lines)


def load_prompt(vocabulary: dict[str, Any] | None = None) -> str:
    """The prompt with the vocabulary rendered into it.

    ``{{OUTPUT_SCHEMA}}`` and ``{{FILE_CONTEXT}}`` stay in the text: the
    adapter fills those two. Any other placeholder must be gone before
    the adapter sees it, or the adapter refuses to send the call.
    """
    vocabulary = vocabulary or load_vocabulary()
    text = PROMPT_PATH.read_text(encoding="utf-8")
    return text.replace("{{VOCABULARY}}", render_vocabulary(vocabulary))


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


CLASSIFICATION_SCHEMA = load_schema()

_ALLOWED_KEYS = {"file", "classification", "concepts", "note", "relevant",
                 "relevance_reason"}


def validate_classification(obj: Any) -> None:
    """Raise ValueError when the model's object does not fit the contract.

    Shape only. Whether the files are the right files is a second check,
    ``match_files``, because the two failures need different words.
    """
    if not isinstance(obj, dict) or set(obj) != {"datasets"}:
        raise ValueError("expected exactly one key: datasets")
    if not isinstance(obj["datasets"], list):
        raise ValueError("datasets must be a list")
    for item in obj["datasets"]:
        if not isinstance(item, dict):
            raise ValueError("each dataset must be an object")
        unknown = set(item) - _ALLOWED_KEYS
        if unknown:
            raise ValueError(f"unknown keys: {sorted(unknown)}")
        for field in ("file", "classification", "note", "relevance_reason"):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be a non-empty string")
        if not isinstance(item.get("relevant"), bool):
            raise ValueError("relevant must be true or false")
        concepts = item.get("concepts")
        if not isinstance(concepts, list) or not concepts:
            raise ValueError("concepts must be a non-empty list")
        if any(not isinstance(word, str) or not word.strip()
               for word in concepts):
            raise ValueError("every concept must be a non-empty string")


class ClassificationContracts:
    """The two contract hooks the adapter stack reads, nothing more."""

    raw = {"ai_classifier_schema": CLASSIFICATION_SCHEMA}

    @staticmethod
    def validate_classifier_output(obj: Any) -> None:
        validate_classification(obj)


def match_files(obj: dict, expected: list[str]) -> str:
    """"" when the answer covers exactly the files given, else the reason.

    An invented file name and a missing file are both refusals. A table
    that names a dataset the survey does not hold is wrong, and a table
    that silently drops one is worse: the person would assemble a survey
    without knowing a file was left out.
    """
    answered = [str(item.get("file") or "") for item in obj.get("datasets", [])]
    wanted = list(expected)
    unknown = sorted({name for name in answered if name not in wanted})
    missing = sorted({name for name in wanted if name not in answered})
    repeated = sorted({name for name in answered
                       if answered.count(name) > 1})
    problems = []
    if unknown:
        problems.append("the answer names " + ", ".join(unknown)
                        + ", which the survey does not hold")
    if missing:
        problems.append("the answer says nothing about " + ", ".join(missing))
    if repeated:
        problems.append("the answer names " + ", ".join(repeated)
                        + " more than once")
    return "; ".join(problems)


# ---------------------------------------------------------------------------
# the facts the profile already holds
# ---------------------------------------------------------------------------

# Names are matched whole and in lower case. The lists are deliberately
# short: a wrong sampling claim moves the master, and a missed one only
# sends the rule ladder one step further down.
PSU_NAMES = re.compile(
    r"^(psu|cluster|clust|ea|eacode|ea_code|ea_id|eaid|enumarea|enum_area"
    r"|segment|primary_sampling_unit)\d*$")
STRATA_NAMES = re.compile(r"^(strata|stratum|strat|stratid|strata_id)\d*$")
WEIGHT_NAMES = re.compile(
    r"^(weight|wgt|wt|pweight|pwgt|hhweight|hhwgt|popweight|fweight|sweight"
    r"|expfactor|exp_factor|expansion_factor)\d*$")
HHID_NAMES = re.compile(
    r"^(hhid|hh_id|householdid|household_id|idh|id_hogar|hogar|hhcode"
    r"|hh_no|hhno|hhnum|folio|clave_hogar)\d*$")
PID_NAMES = re.compile(
    r"^(pid|persid|pers_id|personid|person_id|indid|ind_id|individual_id"
    r"|idp|lineno|line_no|linenum|memberno|member_no|membno)\d*$")
PERIOD_NAMES = re.compile(
    r"^(month|mes|intmonth|int_month|survey_month|quarter|qtr|trimestre"
    r"|round|rnd|visit|wave|period|week|intweek|int_week)\d*$")
DEMOGRAPHIC_NAMES = re.compile(
    r"^(age|edad|sex|gender|sexo|relation|relat|relationharm|hhrelation"
    r"|marital|married|educat|educy|education|school)\d*$")

# A period variable with more distinct values than this is a date column,
# not a slice marker, and it must not decide an append order.
MAX_PERIOD_VALUES = 60


def _flag(names: list[str], pattern: re.Pattern[str]) -> list[str]:
    return [name for name in names if pattern.match(name.lower())]


def facts_from_profile_rows(file_name: str, rows: list[dict],
                            constant_values: dict[str, Any] | None = None,
                            value_labels: dict[str, dict] | None = None,
                            proposed: dict[str, str] | None = None
                            ) -> dict[str, Any]:
    """One dataset's record, from the profile rows python_profiles builds.

    The record holds everything the step needs. ``payload_entry`` decides
    which part of it a model is allowed to see; ``period_value`` is a data
    value and never crosses that line.

    ``constant_values`` maps a variable name to its single value in this
    file. The profile leaves the min and the max of a constant column
    empty, and the append rule needs that one value to put january before
    february. The caller reads it; nothing else does.

    A label that is empty or only repeats the variable name is no label.
    ``proposed`` maps a variable name to the label the label proposals
    supplied; it fills a variable with no label, and the column then
    carries ``label_mark``. A proposal that only repeats the name fills
    nothing. ``value_labels`` maps a variable name to its
    value labels, {code: text}, from the file header. Given, each
    categorical variable carries the texts, without the ones that only
    repeat their own code. The codes stay here.
    """
    varprofile = str(CODES / "varprofile")
    if varprofile not in sys.path:
        sys.path.insert(0, varprofile)
    import category_labels  # noqa: PLC0415
    from python_profiles import CATEGORICAL_TYPES  # noqa: PLC0415

    names = [str(row["variable"]) for row in rows]
    columns = []
    for row in rows:
        name = str(row["variable"])
        label = str(row.get("variable_label") or "")
        if not category_labels.is_real_variable_label(name, label):
            label = ""
        entry: dict[str, Any] = {"name": name, "label": label}
        said = str((proposed or {}).get(name) or "").strip()
        # A proposal that only repeats the name is no label either.
        if not label and category_labels.is_real_variable_label(name, said):
            entry["label"] = said
            entry["label_mark"] = category_labels.PROPOSED_MARK
        if row.get("rule_based_type") in CATEGORICAL_TYPES:
            entry["categories"] = int(row.get("distinct_nonmissing") or 0)
            if value_labels is not None:
                texts = category_texts(value_labels.get(name) or {})
                entry["category_labels"] = texts[:MAX_CATEGORY_TEXTS]
                if len(texts) > MAX_CATEGORY_TEXTS:
                    entry["category_labels_cut"] = (len(texts)
                                                    - MAX_CATEGORY_TEXTS)
        columns.append(entry)

    psu = _flag(names, PSU_NAMES)
    strata = _flag(names, STRATA_NAMES)
    weight = _flag(names, WEIGHT_NAMES)
    household = _flag(names, HHID_NAMES)
    person = _flag(names, PID_NAMES)
    period = _flag(names, PERIOD_NAMES)
    demographic = _flag(names, DEMOGRAPHIC_NAMES)

    by_name = {str(row["variable"]): row for row in rows}
    # Every period-named column is examined, and the constant one wins.
    # A file can carry a date column and a slice marker at the same time,
    # and reading only the first one loses the append without a word on
    # the screen. A column with more values than MAX_PERIOD_VALUES is a
    # date, so the search moves past it to the next candidate.
    period_variable = None
    period_constant = False
    period_value: Any = None
    moving: str | None = None
    for name in period:
        row = by_name[name]
        distinct = float(row.get("distinct_nonmissing") or 0)
        if distinct > MAX_PERIOD_VALUES:
            continue
        if distinct == 1:
            period_variable = name
            period_constant = True
            # The one value in the column. It is a data value: it orders
            # the append group in code, and it never enters the payload.
            period_value = (constant_values or {}).get(name)
            if period_value is None:
                try:
                    period_value = float(row.get("min"))
                except (TypeError, ValueError):
                    period_value = None
            break
        if moving is None:
            moving = name
    if period_variable is None:
        period_variable = moving

    return {
        "file": file_name,
        "rows": int(float(rows[0]["total_obs"])) if rows else 0,
        "variables": len(rows),
        "columns": columns,
        "variable_names": names,
        "facts": {
            "has_psu": bool(psu),
            "has_strata": bool(strata),
            "has_weight": bool(weight),
            "has_household_id": bool(household),
            "has_person_id": bool(person),
            "has_period": period_variable is not None,
            "period_is_constant": period_constant,
            "has_demographic_block": len(demographic) >= 2,
        },
        "period_variable": period_variable,
        "period_value": period_value,
    }


def category_texts(mapping: dict) -> list[str]:
    """The texts of one variable's value labels, in code order, without
    the ones that only repeat their own code. The codes are not returned.
    """
    varprofile = str(CODES / "varprofile")
    if varprofile not in sys.path:
        sys.path.insert(0, varprofile)
    import category_labels  # noqa: PLC0415

    texts: list[str] = []
    for code, text in (mapping or {}).items():
        said = " ".join(str("" if text is None else text).split())
        if not said or category_labels.is_value_as_label(code, said):
            continue
        if said not in texts:
            texts.append(said)
    return texts


def collect_facts(stata_dir: Path | str, *,
                  proposed: dict[str, dict[str, str]] | None = None,
                  categories: bool = False) -> list[dict[str, Any]]:
    """One record per .dta in the folder, in file name order.

    One read per dataset. The profile rows come from python_profiles,
    the code behind the agent's variable_profile tool and the profile
    workbook, so the facts here and the facts that tool shows cannot
    disagree.

    ``proposed`` is {dataset file name: {variable: label}}, the labels
    the label proposals supplied. ``categories`` adds the value-label
    texts of each categorical variable. harmonization-prep passes both
    when the variable and categories profile and the labels ran.
    """
    varprofile = str(CODES / "varprofile")
    if varprofile not in sys.path:
        sys.path.insert(0, varprofile)
    import python_profiles  # noqa: PLC0415

    records = []
    for path in sorted(Path(stata_dir).glob("*.dta")):
        frame, meta = python_profiles.read_dta(path)
        rows = python_profiles._profile_frame(frame, meta, path, path.name)
        constants = {}
        for name in _flag([str(c) for c in frame.columns], PERIOD_NAMES):
            values = frame[name].dropna().unique()
            if len(values) == 1:
                constants[name] = values[0]
        value_labels = (dict(getattr(meta, "variable_value_labels", None)
                             or {}) if categories else None)
        records.append(facts_from_profile_rows(
            path.name, rows, constants, value_labels=value_labels,
            proposed=(proposed or {}).get(path.name)))
        del frame
    return records


# ---------------------------------------------------------------------------
# the payload
# ---------------------------------------------------------------------------

# The allow list. A key not named here never reaches a model. Adding a
# key here is the one place a leak can be introduced, so the boundary
# test greps the built payload for the fixture's data sentinels.
PAYLOAD_KEYS = ("file", "rows", "variables", "columns", "facts")
PAYLOAD_COLUMN_KEYS = ("name", "label", "label_mark", "categories",
                       "category_labels", "category_labels_cut")
PAYLOAD_FACT_KEYS = ("has_psu", "has_strata", "has_weight",
                     "has_household_id", "has_person_id", "has_period",
                     "period_is_constant")


def payload_entry(record: dict[str, Any]) -> dict[str, Any]:
    """One dataset as the model sees it. Nothing else may be added.

    ``period_value`` is the value of a constant period column. It orders
    the append group in code and it is not here, because it is a data
    value. ``has_demographic_block`` is not here either: it serves the
    master rule and the model is told not to pick a master.
    """
    entry = {key: record[key] for key in PAYLOAD_KEYS if key in record}
    entry["columns"] = [
        {key: column[key] for key in PAYLOAD_COLUMN_KEYS if key in column}
        for column in record.get("columns", [])]
    entry["facts"] = {key: record.get("facts", {}).get(key)
                      for key in PAYLOAD_FACT_KEYS
                      if key in record.get("facts", {})}
    return entry


def build_payload(records: list[dict[str, Any]]) -> str:
    """The whole survey as one block of text, one call's worth."""
    return json.dumps([payload_entry(record) for record in records],
                      indent=2, sort_keys=True, default=str)


def build_packet(survey_id: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    """ONE packet for the whole survey.

    One call, not one per dataset: a per-dataset call cannot see that two
    files are month slices of one another, and that pair is exactly what
    the append rule needs named.
    """
    payload = build_payload(records)
    return {
        "current_file_name": f"{survey_id}:dataset-classification",
        "payload_kind": "text",
        "content": {"label": "dataset metadata", "text": payload},
        "buildable": True,
        "file_hash": hashlib.sha256(payload.encode()).hexdigest(),
        "notes": [f"{len(records)} dataset(s)"],
    }


# ---------------------------------------------------------------------------
# the model backend (doc-review's adapter stack)
# ---------------------------------------------------------------------------


def question_fingerprint(vocabulary: dict[str, Any] | None = None) -> str:
    """A fingerprint of everything the model is asked, apart from the
    payload. An edit to the prompt, the schema or the vocabulary re-asks
    every survey once, which is correct: the question changed."""
    text = json.dumps([load_prompt(vocabulary), SYSTEM_SENTENCE,
                       CLASSIFICATION_SCHEMA],
                      sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def model_id_of(adapter: Any) -> str:
    """Which model would answer. Read from the CONFIG, not from
    attribution(), because attribution is empty until the first call."""
    model = getattr(getattr(adapter, "config", None), "model", None)
    for field in ("model_id", "id"):
        value = getattr(model, field, None)
        if value:
            return str(value)
    try:
        return str((adapter.attribution() or {}).get("model_id") or "")
    except Exception:  # noqa: BLE001 - a missing id must not stop the run
        return ""


def cache_key(packet: dict, adapter: Any,
              vocabulary: dict[str, Any] | None = None) -> str | None:
    """The key for this survey's answer, or None when it cannot be cached.

    ``packet["file_hash"]`` is a sha256 of the exact text sent. A new
    dataset, a changed row count, a new variable or a new label all
    change it on their own, so no stale answer can be served.
    """
    payload_hash = packet.get("file_hash")
    if not payload_hash:
        return None
    raw = (f"{payload_hash}|{model_id_of(adapter)}"
           f"|{question_fingerprint(vocabulary)}")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AnswerCache:
    """The answer already paid for, on disk, for one survey.

    Nothing here may raise. A cache that can stop the run is worse than
    no cache: the run did the work and paid for it, and losing the note
    about it must not lose the work too.
    """

    def __init__(self, path: Path | str | None) -> None:
        self.path = Path(path) if path else None
        self.hits = 0
        self._entries: dict[str, Any] = {}
        if self.path is None or not self.path.is_file():
            return
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                self._entries = value
        except (OSError, ValueError):
            # A damaged cache is an empty cache, never a stopped run.
            self._entries = {}

    def get(self, key: str | None) -> dict | None:
        if not key:
            return None
        entry = self._entries.get(key)
        if isinstance(entry, dict) and isinstance(entry.get("obj"), dict):
            self.hits += 1
            return entry["obj"]
        return None

    def put(self, key: str | None, obj: dict, label: str = "") -> None:
        if not key or self.path is None:
            return
        self._entries[key] = {
            "obj": obj,
            "packet": label,
            "written_at": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"),
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_name(self.path.name + ".part")
            temp.write_text(json.dumps(self._entries, indent=2, default=str),
                            encoding="utf-8")
            temp.replace(self.path)
        except OSError:
            pass


def build_adapter(provider: str = "wb_gateway"):
    """A live adapter on the World Bank gateway, the only model route.

    Any other provider name raises ValueError before anything is built.
    Imports are deferred so the tests, which inject a fake, never touch the
    SDK or the gateway. The client is built at the first call, through
    wb_auth, which checks WB_TEAM_NAME and the gateway address first.
    """
    if provider != "wb_gateway":
        raise ValueError(f"unknown provider: {provider!r}. The only model "
                         "route is the World Bank gateway (wb_gateway).")
    import dataclasses  # noqa: PLC0415

    docreview = str(CODES / "docreview")
    if docreview not in sys.path:
        sys.path.insert(0, docreview)
    import classifier_config  # noqa: PLC0415
    import model_adapter  # noqa: PLC0415

    config = dataclasses.replace(classifier_config.default_config(),
                                 mode="live")
    budget = model_adapter.CallBudget(config.cost.max_total_model_calls)
    prompt_text = load_prompt()
    import gateway_adapter  # noqa: PLC0415

    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import gld_settings  # noqa: PLC0415

    config = dataclasses.replace(
        config,
        model=dataclasses.replace(
            config.model, provider="wb_gateway",
            id=gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol")))

    class _GatewayClassificationAdapter(gateway_adapter.GatewayAdapter):
        def build_request(self, packet, history=()):
            request = super().build_request(packet, history)
            request["instructions"] = SYSTEM_SENTENCE
            return request

    return _GatewayClassificationAdapter(
        config, ClassificationContracts(), prompt_text=prompt_text,
        budget=budget)


# ---------------------------------------------------------------------------
# the vocabulary check
# ---------------------------------------------------------------------------


def check_classification(text: str,
                         vocabulary: dict[str, Any]) -> dict[str, Any]:
    """What the model's classification string says, and what it invents.

    Returns ``{"text", "words", "unknown", "too_long"}``. An unknown word
    is KEPT: the vocabulary is a young list, and throwing a true word away
    because this file is short would hide the very thing Angelo wants to
    see. The word is counted and the note says it is the model's own.
    """
    cleaned = " ".join(str(text).split())
    join = vocabulary.get("join", " & ")
    patterns = [re.compile(p) for p in vocabulary.get("period_patterns", [])]
    known = {word.lower() for word in vocabulary.get("words", set())}
    words: list[str] = []
    for part in cleaned.split(join.strip() or "&"):
        words.extend(word for word in part.split() if word)
    unknown = [word for word in words
               if word.lower() not in known
               and not any(p.fullmatch(word.lower()) for p in patterns)]
    return {
        "text": cleaned,
        "words": words,
        "unknown": unknown,
        "too_long": len(cleaned) > int(vocabulary.get("max_length", 20)),
    }


def word_kind(word: str, vocabulary: dict[str, Any]) -> str:
    """Which list a classification word belongs to, or "" for none."""
    lowered = word.lower()
    for kind in ("modules", "subsets", "periods", "whole", "structures"):
        if lowered in {w.lower() for w in vocabulary.get(kind, [])}:
            return kind
    for pattern in vocabulary.get("period_patterns", []):
        if re.fullmatch(pattern, lowered):
            return "periods"
    return ""


# The order of the period scales, and where each word sits inside one.
_MONTHS = ["january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december"]


def period_key(word: str) -> tuple[str, int] | None:
    """(scale, position) for a period word, or None when it is not one.

    Two datasets are only period slices of one another when they use the
    SAME scale. A quarter and a month cannot be ordered against each
    other, and guessing an order would pick the wrong master silently.
    """
    lowered = str(word).lower()
    match = re.fullmatch(r"q([1-4])-only", lowered)
    if match:
        return "quarter", int(match.group(1))
    match = re.fullmatch(r"round-(\d+)", lowered)
    if match:
        return "round", int(match.group(1))
    match = re.fullmatch(r"([a-z]+)-only", lowered)
    if match and match.group(1) in _MONTHS:
        return "month", _MONTHS.index(match.group(1)) + 1
    return None


def period_value_key(value: Any) -> tuple[str, float] | None:
    """(scale, position) for the one value of a constant period column.

    The value comes out of the data, so it can be a number or text. A
    month stored as the word "April" sorts before "January" by its
    letters, which puts the wrong file first and prints a reason that is
    not true. The word is read as a month before anything is compared.
    Anything this function cannot place returns None, and the caller then
    claims no order at all.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, numbers.Number):
        number = float(value)
        # A missing or an infinite value orders nothing. min() would take
        # one of them and the answer would depend on the file order.
        return ("number", number) if math.isfinite(number) else None
    if isinstance(value, (bytes, bytearray)):
        try:
            value = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text.endswith("-only"):
        text = text[:-len("-only")]
    match = re.fullmatch(r"q([1-4])", text)
    if match:
        return "quarter", float(match.group(1))
    match = re.fullmatch(r"round[-_ ]?(\d+)", text)
    if match:
        return "round", float(match.group(1))
    for position, month in enumerate(_MONTHS, 1):
        if text == month or text == month[:3]:
            return "month", float(position)
    try:
        number = float(text)
    except ValueError:
        return None
    return ("number", number) if math.isfinite(number) else None


# ---------------------------------------------------------------------------
# the notes
# ---------------------------------------------------------------------------

_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def clean_note(note: str, variable_names: list[str],
               vocabulary: dict[str, Any]) -> tuple[str, list[str]]:
    """(the note without raw variable names, the names that were dropped).

    A note must name GLD concepts. A raw name such as ``b12a`` means
    nothing to the person who reads the table, so it goes. A raw name
    that is ALSO a GLD concept, ``age`` for one, stays: the word is the
    concept, and the dataset happening to spell its column that way is
    not a reason to lose it.
    """
    concepts = {word.lower() for word in vocabulary.get("gld_concepts", [])}
    raw = {name.lower() for name in variable_names} - concepts
    dropped: list[str] = []

    def replace(match: re.Match[str]) -> str:
        word = match.group(0)
        if word.lower() in raw:
            if word not in dropped:
                dropped.append(word)
            return ""
        return word

    text = _WORD_RE.sub(replace, " ".join(str(note).split()))
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    text = re.sub(r"\s+([)\]])", r"\1", text)
    text = re.sub(r"[ \t]+", " ", text).strip()
    text = re.sub(r"(^|(?<=[.;:] ))[,;:]+\s*", "", text)
    if len(text) > MAX_NOTE_CHARS:
        text = text[:MAX_NOTE_CHARS].rstrip() + " [note cut here]"
    return text, dropped


def clean_concepts(concepts: list[str], variable_names: list[str],
                   vocabulary: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(the concepts a person may read, the raw names that were dropped).

    Each concept is cleaned word by word, exactly as ``clean_note``
    cleans a note. The concepts are printed inside the dataset's own
    note, so a raw name that survives here reaches the same reader the
    note is cleaned for, and the drop note beneath the table then says a
    name went that is still on the screen. A concept that loses every
    word is dropped whole, because half a concept is not a concept.
    """
    kept: list[str] = []
    dropped: list[str] = []
    for concept in concepts:
        cleaned, gone = clean_note(str(concept), variable_names, vocabulary)
        for word in gone:
            if word not in dropped:
                dropped.append(word)
        if cleaned and cleaned not in kept:
            kept.append(cleaned)
    return kept[:MAX_CONCEPTS], dropped


# ---------------------------------------------------------------------------
# the master, computed in code
# ---------------------------------------------------------------------------


def append_groups(entries: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The groups of datasets that are period slices of one structure.

    Two ways in, both of which Angelo named. Either the classifications
    agree on the module and disagree on the period word, or a period
    COLUMN is constant in each file and holds a different value in each.
    A group needs two or more members and two or more distinct periods:
    two files that both say q1-only are not slices of one another.
    """
    groups: list[list[dict[str, Any]]] = []

    by_word: dict[tuple, list[dict]] = {}
    for entry in entries:
        key = period_key(entry.get("period_word") or "")
        if key is None:
            continue
        by_word.setdefault((entry["module_words"], key[0]), []).append(entry)
    for members in by_word.values():
        ranks = {period_key(m["period_word"])[1] for m in members}
        if len(members) >= 2 and len(ranks) >= 2:
            groups.append(sorted(members, key=lambda m: m["file"]))

    by_shape: dict[tuple, list[dict]] = {}
    for entry in entries:
        if not entry["facts"].get("period_is_constant"):
            continue
        if entry.get("period_value") is None:
            continue
        by_shape.setdefault(tuple(sorted(entry["variable_names"])),
                            []).append(entry)
    for members in by_shape.values():
        values = {m["period_value"] for m in members}
        if len(members) >= 2 and len(values) >= 2:
            candidate = sorted(members, key=lambda m: m["file"])
            if candidate not in groups:
                groups.append(candidate)
    return groups


def _word_rank(member: dict[str, Any]) -> tuple[str, float] | None:
    key = period_key(member.get("period_word") or "")
    return None if key is None else (key[0], float(key[1]))


def _value_rank(member: dict[str, Any]) -> tuple[str, float] | None:
    return period_value_key(member.get("period_value"))


def _earliest(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The members of one group that hold the earliest period.

    Two readers, the classification word first and the column value
    second. A reader is used only when it places EVERY member on ONE
    scale, because a month cannot be ordered against a quarter and text
    cannot be ordered against a number. When neither reader narrows the
    group, the members come back unchanged and the caller then claims no
    earliest period.
    """
    for rank_of in (_word_rank, _value_rank):
        ranked = [(rank_of(member), member) for member in members]
        if any(rank is None for rank, _ in ranked):
            continue
        if len({rank[0] for rank, _ in ranked}) != 1:
            continue
        best = min(rank[1] for rank, _ in ranked)
        keep = [member for rank, member in ranked if rank[1] == best]
        if len(keep) < len(members):
            return keep
    return list(members)


APPEND_SENTENCE = ("the appends come before any merge, and it holds the "
                   "earliest period")


def is_structural_table(entry: dict[str, Any]) -> bool:
    """A lookup, a crosswalk or an aggregate table, by its classification."""
    return bool(entry.get("structure_words"))


def rule_survey_file(entries: list[dict[str, Any]]) -> tuple[list[dict], str]:
    """Rule 0. A survey file before a lookup, crosswalk or aggregate table.

    A table holds one row per code or per group, so a plan that opened it
    first would merge the whole survey onto a list of codes. The rule
    narrows only when the survey holds both kinds.
    """
    keep = [entry for entry in entries if not is_structural_table(entry)]
    if not keep or len(keep) == len(entries):
        return entries, ""
    return keep, ("it is a survey file, and the lookup, crosswalk and "
                  "aggregate tables are joined onto it")


def rule_append(entries: list[dict[str, Any]]) -> tuple[list[dict], str]:
    """Rule a. The earliest period of the largest append group."""
    groups = append_groups(entries)
    if not groups:
        return entries, ""
    group = sorted(groups, key=lambda g: (-len(g), g[0]["file"]))[0]
    keep = _earliest(group)
    if len(keep) == len(group):
        # The group cannot be put in order, so there is no earliest
        # period to hold. The ladder goes on and the sentence is not
        # printed, because the reason would not be true.
        return entries, ""
    return keep, APPEND_SENTENCE


def carries_sampling(entry: dict[str, Any]) -> bool:
    """psu or strata, plus a weight or the demographic block."""
    facts = entry["facts"]
    return bool((facts.get("has_psu") or facts.get("has_strata"))
                and (facts.get("has_weight")
                     or facts.get("has_demographic_block")))


def rule_sampling(entries: list[dict[str, Any]]) -> tuple[list[dict], str]:
    """Rule b. The file that carries the sampling variables."""
    keep = [entry for entry in entries if carries_sampling(entry)]
    if not keep or len(keep) == len(entries):
        return entries, ""
    return keep, "it carries the sampling variables"


def is_household_level(entry: dict[str, Any]) -> bool:
    """A household file: it says so, or it keys households and not people."""
    if "household-only" in entry.get("module_words", ()) or \
            "household-only" in entry.get("subset_words", ()):
        return True
    facts = entry["facts"]
    return bool(facts.get("has_household_id") and not facts.get("has_person_id"))


def rule_household_level(entries: list[dict[str, Any]]) -> tuple[list[dict], str]:
    """Rule c. Household level before person level."""
    keep = [entry for entry in entries if is_household_level(entry)]
    if not keep or len(keep) == len(entries):
        return entries, ""
    return keep, "it is the household level file and the others are person level"


def rule_bigger_sample(entries: list[dict[str, Any]]) -> tuple[list[dict], str]:
    """Rule d. The most rows."""
    biggest = max(entry["rows"] for entry in entries)
    keep = [entry for entry in entries if entry["rows"] == biggest]
    if len(keep) == len(entries):
        return entries, ""
    return keep, "it holds the biggest sample"


def _age_rank(entry: dict[str, Any]) -> int:
    words = {word.lower() for word in entry.get("subset_words", ())}
    if "over-15" in words:
        return 0
    if "under-15" in words:
        return 2
    return 1


def rule_age_subset(entries: list[dict[str, Any]]) -> tuple[list[dict], str]:
    """Rule e. over-15 before under-15."""
    best = min(_age_rank(entry) for entry in entries)
    keep = [entry for entry in entries if _age_rank(entry) == best]
    if len(keep) == len(entries):
        return entries, ""
    sentence = ("it holds the over-15 sample" if best == 0
                else "it is not the under-15 sample")
    return keep, sentence + ", and over-15 comes before under-15"


def rule_first_file_name(entries: list[dict[str, Any]]) -> tuple[list[dict], str]:
    """Rule f. The first file name, so the answer is the same every run."""
    if len(entries) == 1:
        return entries, ""
    first = min(entries, key=lambda entry: entry["file"])
    return [first], ("it is the first file name, so the answer is the same "
                     "on every run")


MASTER_RULES = (rule_survey_file, rule_append, rule_sampling,
                rule_household_level, rule_bigger_sample, rule_age_subset,
                rule_first_file_name)


def master_reason(sentences: list[str]) -> str:
    """The master's last line, in plain words."""
    if not sentences:
        return "It is the master because it is the only dataset in the survey."
    return "It is the master because " + ", and then ".join(sentences) + "."


def choose_master(entries: list[dict[str, Any]]) -> tuple[str, str]:
    """(the master's file name, the reason in plain words).

    Exactly one master, always. The rules run in Angelo's order and each
    one only narrows; the last rule takes the first file name, so a tie
    cannot survive and two runs on one survey cannot disagree.
    """
    if not entries:
        return "", ""
    survivors = list(entries)
    sentences: list[str] = []
    for rule in MASTER_RULES:
        if len(survivors) == 1:
            break
        after, sentence = rule(survivors)
        if after and len(after) < len(survivors):
            survivors = after
            if sentence:
                sentences.append(sentence)
    return survivors[0]["file"], master_reason(sentences)


# ---------------------------------------------------------------------------
# the step
# ---------------------------------------------------------------------------


def _entry_words(check: dict[str, Any],
                 vocabulary: dict[str, Any]) -> dict[str, tuple]:
    """The classification words, split by which list they came from."""
    modules, subsets, periods, structures = [], [], [], []
    for word in check["words"]:
        kind = word_kind(word, vocabulary)
        if kind == "modules":
            modules.append(word.lower())
        elif kind == "subsets":
            subsets.append(word.lower())
        elif kind == "periods":
            periods.append(word.lower())
        elif kind == "whole":
            modules.append(word.lower())
        elif kind == "structures":
            structures.append(word.lower())
    return {"module_words": tuple(sorted(modules)),
            "subset_words": tuple(sorted(subsets)),
            "period_word": periods[0] if periods else "",
            "structure_words": tuple(sorted(structures))}


def classify(survey_id: str, records: list[dict[str, Any]], out_dir: Path,
             adapter: Any,
             vocabulary: dict[str, Any] | None = None) -> dict[str, Any]:
    """The whole step for one survey: one call, one table, numbered notes.

    The adapter is any object with ``classify(packet) -> result`` where
    the result has ``obj`` and ``valid``; the tests inject a fake and the
    pipeline passes a live one.
    """
    vocabulary = vocabulary or load_vocabulary()
    out_dir = Path(out_dir)
    result: dict[str, Any] = {
        "survey": survey_id,
        "classified_at_utc": datetime.now(timezone.utc).isoformat(),
        "datasets_seen": len(records),
        "rows": [],
        "notes": [],
        "master": None,
        "master_rule": "",
        "own_words": [],
        "over_length": [],
        "dropped_variable_names": {},
        "not_relevant": [],
        "cache_hits": 0,
        "errors": [],
    }
    if not records:
        result["status"] = "no_datasets"
        return result

    packet = build_packet(survey_id, records)
    cache = AnswerCache(out_dir / CACHE_NAME)
    key = cache_key(packet, adapter, vocabulary)
    obj = cache.get(key)
    if obj is not None:
        try:
            # A cached answer is checked against TODAY'S schema. An answer
            # stored under an older one is a miss and is asked again, which
            # is self-healing and costs one call.
            validate_classification(obj)
        except ValueError:
            obj = None
            cache.hits -= 1
    if obj is None:
        try:
            outcome = adapter.classify(packet)
        except Exception as exc:  # noqa: BLE001 - transport, refusal, or the cap
            result["status"] = "model_call_failed"
            result["errors"] = [f"{type(exc).__name__}: {exc}"]
            return result
        if not outcome.valid:
            result["status"] = "model_output_invalid"
            result["errors"] = list(getattr(outcome, "errors", ()))
            return result
        obj = outcome.obj
        try:
            # The adapter validated already; this re-check is the guard
            # against an adapter that did not (a fake, or a future bug).
            validate_classification(obj)
        except ValueError as exc:
            result["status"] = "model_output_invalid"
            result["errors"] = [str(exc)]
            return result
        problem = match_files(obj, [record["file"] for record in records])
        if problem:
            # Not cached. An answer about the wrong files is worth nothing
            # on a later run either.
            result["status"] = "answer_refused"
            result["errors"] = [problem]
            return result
        cache.put(key, obj, str(packet.get("current_file_name") or ""))
    else:
        problem = match_files(obj, [record["file"] for record in records])
        if problem:
            result["status"] = "answer_refused"
            result["errors"] = [problem]
            return result

    result["cache_hits"] = cache.hits
    answers = {str(item["file"]): item for item in obj["datasets"]}

    entries: list[dict[str, Any]] = []
    for record in records:
        answer = answers[record["file"]]
        check = check_classification(answer["classification"], vocabulary)
        note, dropped_note = clean_note(
            answer["note"], record["variable_names"], vocabulary)
        concepts, dropped_concepts = clean_concepts(
            answer["concepts"], record["variable_names"], vocabulary)
        why, dropped_why = clean_note(
            answer["relevance_reason"], record["variable_names"], vocabulary)
        dropped = dropped_note + [word for word in dropped_concepts
                                  + dropped_why if word not in dropped_note]
        dropped = list(dict.fromkeys(dropped))
        entry = {
            "file": record["file"],
            "rows": record["rows"],
            "facts": record["facts"],
            "variable_names": record["variable_names"],
            "period_value": record["period_value"],
            "classification": check["text"],
            "unknown": check["unknown"],
            "too_long": check["too_long"],
            "note": note,
            "concepts": concepts,
            "dropped": dropped,
            # The model's answer alone. No word and no rule changes it.
            "relevant": answer["relevant"] is True,
            "relevance_reason": why,
            **_entry_words(check, vocabulary),
        }
        entries.append(entry)

    # The master rule runs over the relevant datasets only. An X dataset
    # is never the master, and never U.
    relevant = [entry for entry in entries if entry["relevant"]]
    master, reason = choose_master(relevant)
    result["master"] = master or None
    result["master_rule"] = reason
    result["not_relevant"] = [
        {"dataset": entry["file"], "reason": entry["relevance_reason"]}
        for entry in entries if not entry["relevant"]]

    notes: list[str] = []
    extra: list[str] = []
    for position, entry in enumerate(entries, 1):
        parts = [entry["note"]] if entry["note"] else []
        if entry["concepts"]:
            parts.append("It holds these GLD concepts: "
                         + ", ".join(entry["concepts"]) + ".")
        for word in entry["unknown"]:
            parts.append(f'The word "{word}" is the model\'s own; the '
                         "vocabulary does not hold it.")
            result["own_words"].append({"dataset": entry["file"],
                                        "word": word})
        if entry["too_long"]:
            result["over_length"].append(entry["file"])
            parts.append("The classification is longer than the 20 "
                         "characters the vocabulary allows.")
        if entry["file"] == master:
            parts.append(reason)
        if not entry["relevant"]:
            parts.append(not_relevant_sentence(entry["relevance_reason"]))
        notes.append(" ".join(parts).strip())
        if entry["dropped"]:
            result["dropped_variable_names"][entry["file"]] = entry["dropped"]
            extra.append(
                f"{entry['file']}: the raw variable name(s) "
                + ", ".join(entry["dropped"])
                + " were dropped from note "
                + f"[{position}], because a note names GLD concepts.")
        result["rows"].append({
            "dataset": entry["file"],
            "classification": entry["classification"],
            "position": ("M" if entry["file"] == master else
                         "U" if entry["relevant"] else NOT_RELEVANT),
            "relevant": entry["relevant"],
            "relevance_reason": entry["relevance_reason"],
            "note": position,
        })
    result["notes"] = notes + extra
    result["thin_concepts"] = [entry["file"] for entry in entries
                               if len(entry["concepts"]) < MIN_CONCEPTS]
    if not relevant:
        result["no_relevant_dataset"] = True
    result["attribution"] = adapter.attribution() \
        if hasattr(adapter, "attribution") else {}
    result["status"] = "classified"
    result["review_reason"] = needs_review(result)
    return result


def not_relevant_sentence(reason: str) -> str:
    """The end of an X dataset's note: the model's reason, in one line."""
    said = " ".join(str(reason or "").split()).rstrip(".")
    return ("It is not relevant to GLD (X): "
            + (said or "the model's reason held only raw variable names")
            + ".")


def relevant_datasets(classification: dict[str, Any] | None,
                      names: list[str] | None = None) -> list[str]:
    """The datasets the assembly works on: every one that is not X.

    ``names`` are the datasets on disk. A dataset the classification does
    not name is kept, so an older table without the relevance answer
    leaves every dataset in.
    """
    rows = (classification or {}).get("rows") or []
    excluded = {str(row.get("dataset")) for row in rows
                if row.get("position") == NOT_RELEVANT}
    if names is None:
        names = [str(row.get("dataset")) for row in rows]
    return [name for name in names if name not in excluded]


def not_relevant(classification: dict[str, Any] | None) -> list[dict]:
    """[{"dataset", "reason"}] for every X dataset, in table order."""
    return [{"dataset": str(row.get("dataset")),
             "reason": str(row.get("relevance_reason") or "")}
            for row in (classification or {}).get("rows") or []
            if row.get("position") == NOT_RELEVANT]


def needs_review(result: dict[str, Any]) -> str:
    """Why a person should look at the table, or "" when nothing asks."""
    problems = []
    if result.get("no_relevant_dataset"):
        problems.append(NO_RELEVANT_SENTENCE)
    if result.get("own_words"):
        words = sorted({item["word"] for item in result["own_words"]})
        problems.append(f"{len(words)} word(s) outside the vocabulary: "
                        + ", ".join(words))
    if result.get("over_length"):
        problems.append(f"{len(result['over_length'])} classification(s) "
                        "longer than 20 characters")
    if result.get("dropped_variable_names"):
        problems.append(f"{len(result['dropped_variable_names'])} note(s) "
                        "held a raw variable name")
    if result.get("thin_concepts"):
        problems.append(f"{len(result['thin_concepts'])} dataset(s) with "
                        f"fewer than {MIN_CONCEPTS} concepts")
    return "; ".join(problems)


# ---------------------------------------------------------------------------
# the screen and the files
# ---------------------------------------------------------------------------

COLUMNS = ["dataset", "classification", "position", "note"]
JUSTIFY = {"position": "center", "note": "right"}
POSITION_STYLES = {"M": "bold", "U": "", NOT_RELEVANT: "dim"}


def render(result: dict[str, Any], ui: Any = None) -> None:
    """The table and the numbered notes, with the existing renderers."""
    if ui is None:
        readiness = str(CODES / "readiness")
        if readiness not in sys.path:
            sys.path.insert(0, readiness)
        import ui as ui_module  # noqa: PLC0415

        ui = ui_module
    rows = result.get("rows") or []
    if not rows:
        return
    cells = [[(row["dataset"], "bold"),
              row["classification"],
              (row["position"], POSITION_STYLES.get(row["position"], "")),
              f"[{row['note']}]"] for row in rows]
    ui.flat_table(COLUMNS, cells, justify=JUSTIFY)
    notes = result.get("notes") or []
    if notes:
        ui.footnotes(f"Notes ({len(notes)})", notes)


def _markdown(result: dict[str, Any]) -> str:
    """The same table and the same numbered notes, in Markdown."""

    def cell(text: Any) -> str:
        return " ".join(str(text).split()).replace("|", "\\|")

    lines = [
        "# Dataset classification",
        "",
        "One row per dataset. The position says which dataset is the "
        "master (M), which ones are used (U), and which ones are not "
        "relevant to GLD (X). The model says whether a dataset is "
        "relevant, and an X dataset's note gives its reason. X datasets "
        "get no key search and are not merged. The master is chosen by a "
        "rule in the code among the relevant datasets, not by a model, so "
        "two runs on one survey give the same answer.",
        "",
        f"- Survey: `{result.get('survey')}`",
        f"- Status: `{result.get('status')}`",
        f"- Master: `{result.get('master') or ''}`",
        "",
    ]
    if result.get("status") != "classified":
        for error in result.get("errors") or []:
            lines.append(f"- Refused: {cell(error)}")
        lines.append("")
        return "\n".join(lines)
    lines += ["| " + " | ".join(COLUMNS) + " |",
              "|" + "|".join(["---"] * len(COLUMNS)) + "|"]
    for row in result.get("rows") or []:
        lines.append(f"| `{cell(row['dataset'])}` | {cell(row['classification'])} "
                     f"| {cell(row['position'])} | [{row['note']}] |")
    lines.append("")
    notes = result.get("notes") or []
    if notes:
        lines += [f"## Notes ({len(notes)})", ""]
        for number, note in enumerate(notes, 1):
            lines.append(f"{number}. {cell(note)}")
        lines.append("")
    return "\n".join(lines)


def _durable(text: str) -> str:
    """``text`` with a live drive alias shown as the durable folder.

    The prep run may write through a short drive alias of its folder.
    A report outlives the alias, so it names the durable folder
    (short_paths.durable_text). Run on its own, without the readiness
    folder on the path, this module has no alias and changes nothing.
    """
    try:
        from short_paths import durable_text  # noqa: PLC0415
    except ImportError:
        return text
    return durable_text(text)


def write_reports(result: dict[str, Any], out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    json_path = out_dir / JSON_NAME
    json_path.write_text(_durable(json.dumps(result, indent=2, default=str)),
                         encoding="utf-8")
    written["json"] = json_path
    md_path = out_dir / MD_NAME
    md_path.write_text(_durable(_markdown(result)), encoding="utf-8")
    written["md"] = md_path
    return written


def remove_stale_outputs(out_dir: Path) -> list[str]:
    """Remove this step's files from an earlier run. Returns what went.

    The pipeline reuses one folder per survey on every run. A file from an
    earlier run would read as today's. The answer cache stays: it is the
    money already spent, and it is keyed on the payload.

    For a caller that runs this module on its own. The prep pipeline does
    the same removal with its own copy of the two file names, because it
    has to clear them even on a run where this module will not import.
    A test in Codes/readiness/tests holds the two name lists together.
    """
    out_dir = Path(out_dir)
    removed = []
    for name in OUTPUT_NAMES:
        path = out_dir / name
        if path.exists():
            path.unlink()
            removed.append(name)
    return removed


def run(survey: Path, stata_dir: Path, out_dir: Path, adapter: Any,
        vocabulary: dict[str, Any] | None = None, *,
        proposed: dict[str, dict[str, str]] | None = None,
        categories: bool = False) -> dict[str, Any]:
    """The whole step for one survey: classify, then write every output.

    ``proposed`` and ``categories`` go to collect_facts. harmonization-prep
    passes them when the variable and categories profile and the labels
    ran, so the one model call reviews the datasets with the proposed
    labels and the category texts.
    """
    records = collect_facts(stata_dir, proposed=proposed,
                            categories=categories)
    result = classify(Path(survey).name, records, out_dir, adapter,
                      vocabulary=vocabulary)
    write_reports(result, out_dir)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder whose datasets are classified")
    parser.add_argument("--stata-dir", type=Path, default=None,
                        help="the folder holding the .dta files; the default "
                             "is the survey's own Data/Stata")
    parser.add_argument("--out", type=Path, default=None,
                        help="where the outputs go; default is the survey folder")
    # One choice left. The option stays so a command line that already
    # says --provider wb_gateway keeps working.
    parser.add_argument("--provider", choices=("wb_gateway",),
                        default="wb_gateway",
                        help="the model route; the World Bank gateway is the "
                             "only one, and the call is billable")
    args = parser.parse_args()

    # Before any adapter is built: without the team name the gateway cannot
    # be reached, and there is no other route.
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import wb_auth  # noqa: PLC0415

    if not wb_auth.team_name():
        sys.exit(wb_auth.NO_TEAM_SENTENCE)

    stata_dir = args.stata_dir
    if stata_dir is None:
        readiness = str(CODES / "readiness")
        if readiness not in sys.path:
            sys.path.insert(0, readiness)
        from survey_paths import find_stata_dir  # noqa: PLC0415

        stata_dir = find_stata_dir(args.survey_dir)
    if stata_dir is None:
        sys.exit("no Data/Stata folder under the survey")
    out_dir = args.out or args.survey_dir
    adapter = build_adapter(args.provider)
    result = run(args.survey_dir, stata_dir, out_dir, adapter)
    render(result)
    print(f"{result.get('survey')}: {result['status']}, "
          f"master {result.get('master') or '(none)'}")
    if result.get("no_relevant_dataset"):
        print(NO_RELEVANT_SENTENCE[0].upper() + NO_RELEVANT_SENTENCE[1:] + ".")


if __name__ == "__main__":
    main()
