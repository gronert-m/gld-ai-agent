"""Invented GEO fixtures for the section tests (2026-09-30, GEO section run).

Every survey, column, label and value in here is invented. The module gives
one GEO payload with its manifest on disk, a find result, valid GEO
proposals built on test_schema_catalog.base, and a scripted batch runner.
No model call and no network call happen.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import payload_builder  # noqa: E402
from test_schema_catalog import base, source, unresolved  # noqa: E402
from test_section_session import REVISION, _shared_sha  # noqa: E402

# CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
# "I think we should leave subnatidsurvey missing for now because that
# requires looking into the official report to determine how they
# disaggregated the results." GEO has two active variables.
GEO = ("subnatid1", "urban")
# A fill batch with three slots, for the tests of the batch mechanics. The
# third variable is the active string variable survey (not a GEO variable).
BATCH = ("subnatid1", "survey", "urban")
SURVEY_ID = "GEO_2024_LFS"
# A category value of an enumerated string column. It must never reach the
# column index, a location or a saved file of the find.
CATEGORY_SENTINEL = "SENTINEL_PLACE_4471"
# The mean of a numeric column. The index must not show it.
MEAN_SENTINEL = 7319.25


def _column(name, label, storage, distinct, *, value_labels="",
            reviewed=None, mean=None, kind="categorical"):
    return {
        "variable": name, "variable_label": label,
        "effective_variable_label": reviewed or label,
        "reviewed_variable_label": reviewed,
        "storage_type": storage, "display_format": "%8.0g",
        "value_label_name": value_labels, "total_obs": 100,
        "nonmissing": 100, "missing": 0, "distinct_nonmissing": distinct,
        "mean": mean, "min": None if mean is None else 1.0,
        "max": None if mean is None else 20000.0,
        "rule_based_type": kind, "classification_reason": "invented",
        "review_flag": "none", "has_categorical_profile": True,
    }


def geo_columns() -> list[dict]:
    return [
        _column("hhid", "Household identifier", "long", 50, kind="identifier"),
        _column("pid", "Person line number", "byte", 8, kind="identifier"),
        _column("Region", "Region of residence", "byte", 3,
                value_labels="region_lbl", reviewed="Region (reviewed)"),
        _column("Urban_Rural", "Type of settlement", "byte", 2,
                value_labels="settlement_lbl"),
        _column("district_name", "District name", "str20", 2),
        _column("income", "Monthly income", "double", 90,
                mean=MEAN_SENTINEL, kind="continuous"),
    ]


def geo_categories() -> dict:
    def value(code, label, n, kind="numeric"):
        return {"raw_value": code, "value_label": label,
                "effective_value_label": label, "n_obs": n,
                "value_kind": kind}

    return {
        "schema_version": "1.2", "survey_id": SURVEY_ID,
        "input_revision": REVISION,
        "columns": [
            {"variable": "hhid", "kind": "numeric", "distinct_nonmissing": 50,
             "status": "withheld",
             "withheld_reason": "row_identifier_values_not_enumerated",
             "values": []},
            {"variable": "Region", "kind": "numeric", "distinct_nonmissing": 3,
             "status": "enumerated", "withheld_reason": None,
             "values": [value("1", "Alpha", 40), value("2", "Beta", 35),
                        value("3", "Gamma", 25)]},
            {"variable": "Urban_Rural", "kind": "numeric",
             "distinct_nonmissing": 2, "status": "enumerated",
             "withheld_reason": None,
             "values": [value("1", "Urban", 60), value("2", "Rural", 40)]},
            {"variable": "district_name", "kind": "string",
             "distinct_nonmissing": 2, "status": "enumerated",
             "withheld_reason": None,
             "values": [value(CATEGORY_SENTINEL, "", 50, "string"),
                        value("Other place", "", 50, "string")]},
        ],
    }


def geo_shared(case, *, variables=GEO, questionnaires=True) -> dict:
    """The GEO shared payload of a SectionSessionCase fixture."""
    shared = json.loads(json.dumps(case.shared))
    shared["section"] = "GEO"
    shared["assigned_variables"] = list(variables)
    shared["columns"] = geo_columns()
    if not questionnaires:
        shared["questionnaires"] = {"source": "filed_documents",
                                    "documents": []}
    return shared


def write_geo_payload(case, *, variables=GEO, questionnaires=True,
                      shared=None, categories=None) -> payload_builder.PayloadBuild:
    """Write one GEO payload revision with its manifest, as the builder does.

    Each artifact has the builder's JSON form (sorted keys, indent 2, a final
    newline), so the file hashes equal the pointers of the tasks.
    """
    shared = shared or geo_shared(case, variables=variables,
                                  questionnaires=questionnaires)
    categories = categories or geo_categories()
    shared["categorical_profiles"] = {"ref": "categorical-profiles.json",
                                      "sha256": _shared_sha(categories)}
    shared_sha = _shared_sha(shared)
    artifacts = {
        payload_builder.SHARED_NAME: payload_builder._json_bytes(shared),
        payload_builder.CATEGORIES_NAME: payload_builder._json_bytes(categories),
    }
    has_questionnaires = bool(shared["questionnaires"].get("documents"))
    for variable in variables:
        contract, output = payload_builder._schema_packet(variable)
        task = payload_builder._task_payload(
            survey_id=SURVEY_ID, section="GEO", variable=variable,
            input_revision=REVISION, shared_sha=shared_sha,
            contract=contract, output=output, dependencies={},
            has_questionnaires=has_questionnaires)
        artifacts[f"tasks/{variable}.json"] = payload_builder._json_bytes(task)
    records = {ref: payload_builder._artifact_record(data)
               for ref, data in sorted(artifacts.items())}
    revision = payload_builder._sha256(payload_builder._canonical_bytes(records))
    manifest = {"schema_version": "1.0", "revision": revision,
                "artifacts": records}
    root = case.root / "Work" / "harmonization" / "payloads" / revision
    for ref, data in artifacts.items():
        (root / ref).parent.mkdir(parents=True, exist_ok=True)
        (root / ref).write_bytes(data)
    (root / payload_builder.MANIFEST_NAME).write_bytes(
        payload_builder._json_bytes(manifest))
    return payload_builder.PayloadBuild(
        revision=revision, root=root,
        shared_path=root / payload_builder.SHARED_NAME,
        categorical_profiles_path=root / payload_builder.CATEGORIES_NAME,
        reviewed_labels_path=root / payload_builder.REVIEWED_LABELS_NAME,
        task_paths={variable: root / "tasks" / f"{variable}.json"
                    for variable in variables},
        input_revision=copy.deepcopy(REVISION),
        available_columns=tuple(column["variable"]
                                for column in shared["columns"]),
    )


def question(qid="Q10", page=1, document_id="labor-form"):
    return {
        "id": qid, "document_id": document_id, "printed_id": qid,
        "page": page, "text_en": "In which region do you live?",
        "text_original": None, "wording": "original_english",
        "response_type": "single_choice",
        "options": [{"code": 1, "text_en": "Alpha", "text_original": None},
                    {"code": 2, "text_en": "Beta", "text_original": None}],
        "universe": "All households", "routing": None,
        "reference_period": None,
    }


def good_find(document_id="labor-form") -> dict:
    return {
        "questions": [question("Q10", 1, document_id),
                      question("Q11", 2, document_id)],
        "shortlist": {
            "subnatid1": {"columns": ["Region"], "question_ids": ["Q10"]},
            "urban": {"columns": ["Urban_Rural"], "question_ids": ["Q11"]},
        },
    }


NO_SOURCE_REASON = "No column names the settlement type."


def no_source(find, variable="urban", reason=NO_SOURCE_REASON) -> dict:
    """The find with one variable marked no_source (the find is changed)."""
    find["shortlist"][variable] = {"no_source": True, "reason": reason}
    return find


def batch_find(document_id="labor-form") -> dict:
    """The find of the three-slot batch: good_find and a survey entry.

    survey is no_source, so the fill evidence shows the GEO columns only."""
    find = good_find(document_id)
    find["shortlist"]["survey"] = {"no_source": True,
                                   "reason": "No column names the survey type."}
    return find


def _evidence(column):
    return [{"id": "e1", "kind": "profile", "reference": column,
             "page": None, "quote": None}]


def subnatid1_recode(targets=("1 - Alpha", "2 - Beta", "3 - Gamma")) -> dict:
    proposal = base("subnatid1")
    proposal["sources"] = [source("Region")]
    proposal["evidence"] = _evidence("Region")
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "Region",
        "mapping": [{"source_codes": [code], "target": target,
                     "evidence_refs": ["e1"]}
                    for code, target in enumerate(targets, start=1)],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "Each region code maps to its labeled name.",
    }
    return proposal


def urban_recode(urban_target=1) -> dict:
    proposal = base("urban")
    proposal["sources"] = [source("Urban_Rural")]
    proposal["evidence"] = _evidence("Urban_Rural")
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "Urban_Rural",
        "mapping": [{"source_codes": [1], "target": urban_target,
                     "evidence_refs": ["e1"]},
                    {"source_codes": [2], "target": 0,
                     "evidence_refs": ["e1"]}],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "Urban is 1 and rural is 0 by the value labels.",
    }
    return proposal


def survey_unresolved() -> dict:
    """An unresolved proposal of the third slot of the batch."""
    return unresolved("survey")


def urban_unresolved() -> dict:
    return unresolved("urban")


def call(variable, proposal):
    return ("submit_variable_proposal",
            {"variable": variable, "proposal": proposal})


class BatchRunner:
    """A fill or find stand-in. Each request is a list of tool calls.

    The runner stops before a request when the session's stop rule says so,
    and it reports each request to the observer after its calls, as the
    real transport does. A call that raises gets outcome "failed".
    """

    def __init__(self, system, tools, dispatch, observer, requests,
                 *, tokens=(100, 20)):
        self.system = system
        self.tools = tools
        self.dispatch = dispatch
        self.observer = observer
        self.script = [list(item) for item in requests]
        self.tokens = tokens
        self.documents = []
        self.replies = []
        self.texts = []
        self.requests = 0
        self.max_requests = None
        self.should_stop = None
        self.cache_key = None

    def set_prompt_cache_key(self, key):
        self.cache_key = key

    def configure_limits(self, *, max_requests, should_stop):
        self.max_requests = max_requests
        self.should_stop = should_stop

    def queue_documents(self, documents):
        self.documents.extend(dict(item) for item in documents)
        return len(documents)

    def run_turn(self, text, *, retry_text=None):
        self.texts.append(text)
        for calls in self.script:
            if self.should_stop() or self.requests >= self.max_requests:
                break
            self.requests += 1
            outcomes = []
            replies = []
            for name, arguments in calls:
                if self.should_stop():
                    replies.append({"status": "skipped"})
                    outcomes.append("skipped")
                    continue
                try:
                    reply = self.dispatch(name, arguments)
                except Exception as error:  # noqa: BLE001 - as the transport
                    replies.append({"status": "failed",
                                    "error": type(error).__name__})
                    outcomes.append("failed")
                    continue
                replies.append(json.loads(str(reply)))
                outcomes.append("dispatched")
            self.replies.append(replies)
            self.observer({
                "request_no": self.requests, "status": "completed",
                "input_tokens": self.tokens[0],
                "output_tokens": self.tokens[1],
                "tool_calls": [name for name, _ in calls],
                "outcomes": outcomes, "empty_reply": False,
                "elapsed_seconds": 0.1})
        return "done"

    def usage(self):
        return {"requests": self.requests,
                "input_tokens": self.tokens[0] * self.requests,
                "output_tokens": self.tokens[1] * self.requests}


def factory(holder, requests, **options):
    """A runner factory that keeps each runner in ``holder``."""
    def build(_provider, system, tools, dispatch, *, observer=None):
        runner = BatchRunner(system, tools, dispatch, observer, requests,
                             **options)
        holder.append(runner)
        return runner
    return build
