"""Build one variable agent's brief from files on disk. No model.

Section 5.1 of the design note names the six blocks of the prompt,
stable blocks first for the cache, the schemas last:

1. SYSTEM: the role, the rules and the tools. One module constant,
   identical for every variable agent.
2. GLD KNOWLEDGE: the binding contract deterministically compiled from
   the variable page's YAML front matter, followed by its Markdown
   guidance. Prose explains; the compiled contract is what code enforces.
3. SURVEY CONTEXT: the survey_context.json that survey_context.py
   wrote.
4. THE CANDIDATES: the section agent's entry for the variable from
   the candidates file, marked as an opinion the agent may overrule.
5. THE EVIDENCE PACK: the question entries the candidates cite, the
   one-page PDF references for their pages, the response card, and
   the upstream variables' card states.
6. THE TASK AND THE SCHEMAS: the task text, then the classification
   schema, then the coding-answer schema.

The response card comes from the data through prep-2's profile
machinery, the same code the variable_profile tool uses: metadata and
counts only. RESPONSE_CARD_FIELDS is an allow list, and no raw data
value enters a brief. A string variable's observed values stay in the
data; the card says only how many there are.

``build_brief`` saves the brief as
Work/harmonization/briefs/<variable>.json and returns it.
``prompt_parts`` renders a brief to the prompt parts, text blocks
plus input_file references, and sends nothing.

The section agent writes the candidates file. The one-variable CLI still
receives that file explicitly with ``--candidates``. Its brief-facing shape is
{"section", "made_by", "entries": {variable: {"provided"?, "components"?,
"not_found"?, "reason"}}}, where provided and each component carry
{"variable", "dataset", "question"?}.
"""
from __future__ import annotations

import json
from copy import deepcopy
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

CLASSIFICATION_SCHEMA_PATH = HERE / "schemas" / "classification.schema.json"
CODING_SCHEMA_PATH = HERE / "schemas" / "coding-answer.schema.json"
VARIABLE_CONTRACT_SCHEMA_PATH = (HERE / "schemas"
                                 / "variable-contract.schema.json")

BRIEFS_DIRNAME = "briefs"

# The order and the names of the six blocks.
BLOCK_NAMES = ("system", "gld_knowledge", "survey_context", "candidates",
               "evidence_pack", "task_and_schemas")

# Block 1. Identical for every variable agent, so the cache pays for
# it once.
SYSTEM_TEXT = """\
You are the variable agent of the GLD harmonization block. You code
exactly one GLD variable for one survey, and a person reviews your
card before anything is kept.

The rules:

1. You read metadata and aggregates only: labels, question texts,
   category codes, counts and shares. You never see a data row, and
   you never ask for one.
2. Ground every claim with a quote. A source claim quotes the real
   variable label or the real question text. Code verifies every
   quote against the file, and a quote that does not match refuses
   your answer.
3. Classify first, code second. Your first answer is the
   classification facts object. Code derives the case letter from
   your facts; you never pick a letter yourself.
4. Say what you are unsure about in flag_reasons. An honest doubt is
   cheap; a wrong confident answer costs a review round.
5. Follow the BINDING CONTRACT in the GLD KNOWLEDGE block. Markdown
   guidance explains the rules; the contract is the machine-enforced
   source for output type, values, source precedence, transforms, and
   the domain checks available for this variable.

The callable tools are submit_classification(facts), try_block(stata_block),
crosstab(a, b, stata_block?), read_question(id), read_page(page),
search_variables(query), read_manual(query), run_variable_check(check,
arguments) when the contract enables a domain capability, and
submit_coding(answer).
The tool schemas define their exact arguments. The tools have no call
cap. The same call a second time returns the earlier answer, and the same
call a third time ends the session. Every pull lands in the log.

Execute against the approved assembled dataset. Candidate dataset/variable
identities describe provenance; execution_variable gives the exact column
to use after assembly. Never guess a join-renamed column or switch to a raw
month/subsample. Approved upstream coding has already been materialized.
Candidates marked execution_role crosswalk describe reference-table columns;
their counts describe the lookup table, not the survey population. Read them
through an approved merge before using their columns in coding.
"""

# The first half of block 6.
TASK_TEXT = """\
The task, in two answers:

1. Classify. Return one classification facts object that fits
   classification.schema.json. Assert facts about the source, each
   with its grounding; do not pick a case letter.
2. Code. Return one coding answer that fits coding-answer.schema.json:
   the mapping sources with their evidence and the rejected
   alternatives, the case evidence your case owes, the logic block
   with the Stata code and the response map, and your flag_reasons.

Each answer must fit its schema exactly. An answer the schema refuses
comes back to you once with the fault named.

When the binding contract defines source_policy, classification must
include contract_source, including the selected names from the verified
classification facts. With an approved assembly these are the materialized
execution-column names; the coding map separately retains each original raw
name. A fallback source must account for every higher-priority option. Code
resolves either spelling through that map, checks the final code's
dependencies, and refuses ambiguous aliases; the person reviews semantic
claims about units and why a preferred source was unavailable or unusable.
"""


def _on_path(folder: str) -> None:
    path = str(CODES / folder)
    if path not in sys.path:
        sys.path.insert(0, path)


def _durable(text: str) -> str:
    _on_path("readiness")
    try:
        from short_paths import durable_text  # noqa: PLC0415
    except ImportError:
        return text
    return durable_text(text)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# the artifacts on disk
# ---------------------------------------------------------------------------


def _need_file(variable: str, path: Path | str | None, what: str) -> Path:
    """The path, or a plain sentence naming the missing artifact."""
    if not path:
        raise ValueError(f"the brief for {variable} needs {what}, and the "
                         "paths name none")
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"the brief for {variable} needs {what}, and "
                         f"{_durable(str(path))} does not exist")
    return path


def _load_json(variable: str, path: Path, what: str) -> Any:
    path = _need_file(variable, path, what)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"the brief for {variable} needs {what}, and "
                         f"{_durable(str(path))} is not readable JSON: "
                         f"{exc}") from exc


def knowledge_page(variable: str, root: Path | str) -> tuple[Path, str]:
    """The GLD knowledge page for the variable: VAR-<variable>.md under
    the GLD Schema folder. Front matter plus the sections, passed
    through, not parsed."""
    root = Path(root)
    name = f"VAR-{variable}.md"
    hits = sorted(root.rglob(name)) if root.is_dir() else []
    if not hits:
        raise ValueError(f"the brief for {variable} needs the GLD knowledge "
                         f"page {name}, and none exists under "
                         f"{_durable(str(root))}")
    if len(hits) > 1:
        raise ValueError(f"the brief for {variable} found more than one "
                         f"GLD knowledge page named {name} under "
                         f"{_durable(str(root))}")
    return hits[0], hits[0].read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# the response card: metadata and counts only
# ---------------------------------------------------------------------------

# The allow list. Everything a response card copies from a profile row
# is named here. The value fields mean, min and max stay out: they are
# data values, and no raw data value may enter a brief.
RESPONSE_CARD_FIELDS = ("variable", "storage_type", "variable_label",
                        "display_format", "value_label_name", "total_obs",
                        "nonmissing", "missing", "distinct_nonmissing",
                        "rule_based_type", "classification_reason")

# At most this many category rows per variable in a response card.
CARD_MAX_CODES = 40


def _profiles():
    _on_path("varprofile")
    import python_profiles  # noqa: PLC0415

    return python_profiles


class ProfileCache:
    """One full profile per stable input fingerprint within a brief/run."""
    def __init__(self):
        self._datasets = {}

    def seed(self, path, frame, meta, fingerprint):
        key = (str(Path(path).resolve()), fingerprint)
        if key not in self._datasets:
            rows = _profiles()._profile_frame(frame, meta, Path(path), Path(path).name)
            self._datasets[key] = (frame, meta, {str(row["variable"]): row for row in rows})
        return key

    def read(self, path):
        from execution_context import file_fingerprint
        path = Path(path)
        stamp = (str(path.resolve()), path.stat().st_size, path.stat().st_mtime_ns)
        held = getattr(self, "_stat_keys", {}).get(stamp)
        if held is not None:
            return held
        fingerprint = file_fingerprint(path)["sha256"]
        key = (str(path.resolve()), fingerprint)
        if key not in self._datasets:
            frame, meta = _profiles().read_dta(path)
            if file_fingerprint(path)["sha256"] != fingerprint:
                raise ValueError("dataset changed while its response profile was built")
            self.seed(path, frame, meta, fingerprint)
        if not hasattr(self, "_stat_keys"):
            self._stat_keys = {}
        self._stat_keys[stamp] = key
        return key


def response_card_entry(dta_path: Path, dataset: str,
                        variable: str, *, cache: ProfileCache | None = None,
                        cache_key=None) -> dict[str, Any]:
    """A metadata/aggregate card, retrieved from a cached dataset profile."""
    pp = _profiles()
    cache = cache if cache is not None else ProfileCache()
    key = cache_key if cache_key is not None else cache.read(dta_path)
    frame, meta, by_name = cache._datasets[key]
    if variable not in by_name:
        raise ValueError(f"the response card names the variable {variable}, "
                         f"which is not in {dataset}")
    row = by_name[variable]
    entry: dict[str, Any] = {"dataset": dataset}
    for field in RESPONSE_CARD_FIELDS:
        value = row.get(field)
        if field in ("total_obs", "nonmissing", "missing",
                     "distinct_nonmissing"):
            value = int(float(value or 0))
        entry[field] = value
    if row["rule_based_type"] in pp.CATEGORICAL_TYPES:
        codes = pp.categorical_rows_for_variable(frame[variable], meta,
                                                 variable, dataset)
        codes.sort(key=lambda c: (-c["n_obs"], str(c["raw_value"])))
        if any(c["value_kind"] == "string" for c in codes):
            entry["categories"] = []
            entry["string_values_not_listed"] = len(codes)
        else:
            entry["value_kind"] = codes[0]["value_kind"] if codes else ""
            entry["categories"] = [
                {"raw_value": c["raw_value"],
                 "value_label": c["value_label"],
                 "n_obs": int(c["n_obs"])}
                for c in codes[:CARD_MAX_CODES]]
            if len(codes) > CARD_MAX_CODES:
                entry["codes_not_shown"] = len(codes) - CARD_MAX_CODES
    return entry


# ---------------------------------------------------------------------------
# the brief
# ---------------------------------------------------------------------------


def _candidate_rows(entry: dict) -> list[dict]:
    """The provided candidate and the component candidates, as rows."""
    rows = []
    if isinstance(entry.get("provided"), dict):
        rows.append(entry["provided"])
    for component in entry.get("components") or []:
        if isinstance(component, dict):
            rows.append(component)
    return rows


def _gate_summary(paths: dict) -> str | None:
    """The resolved critical-gate summary for the survey-context block.

    The design note says the resolved gate summary enters every later
    brief, so a confirmed missing weight stays visible. The summary
    exists only when the gate file records a decision for a missing
    critical variable; otherwise the brief carries nothing.
    """
    gate_path = paths.get("critical_gate")
    if not gate_path and paths.get("cards_dir"):
        gate_path = Path(paths["cards_dir"]).parent / "critical-gate.json"
    if not gate_path or not Path(gate_path).is_file():
        return None
    try:
        gate = json.loads(Path(gate_path).read_text(encoding="utf-8"))
    except ValueError:
        return None
    if not isinstance(gate, dict):
        return None
    words = {"waive": "waived",
             "draft_email": "requested from the provider",
             "confirm_missing": "confirmed missing"}
    parts = []
    unweighted = False
    for row in gate.get("findings") or []:
        variable = str(row.get("variable") or "")
        actions = {str(d.get("action")) for d in gate.get("decisions") or []
                   if str(d.get("variable")) == variable}
        resolution = next((words[name] for name in
                           ("waive", "draft_email", "confirm_missing")
                           if name in actions), None)
        if resolution:
            parts.append(f"{variable} is missing and {resolution}")
            if variable == "weight":
                unweighted = True
    if not parts:
        return None
    summary = "the critical gate resolved: " + "; ".join(parts) + "."
    if unweighted:
        summary += (" Dependent estimates stay unweighted until a "
                    "weight arrives.")
    return summary


def _upstream_states(cards_dir: Path | str | None) -> list[dict]:
    """The card states of the variables coded before this one."""
    states = []
    if not cards_dir:
        return states
    folder = Path(cards_dir)
    if not folder.is_dir():
        return states
    import revisions
    for saved in revisions.load_current(folder):
        states.append({
            "variable": saved.get("variable"),
            "case": saved.get("case"),
            "display_case": saved.get("display_case"),
            "state": (saved.get("review") or {}).get("state"),
        })
    return states


def brief_path(paths: dict, variable: str) -> Path:
    return Path(paths["briefs"]) / f"{variable}.json"


def build_brief(variable: str, paths: dict) -> dict[str, Any]:
    """Assemble, save and return one variable's brief.

    ``paths`` names the artifacts on disk: "gld_schema" (the GLD
    Schema folder), "survey_context" and "candidates" (two JSON
    files), "question_index" (a locator the question-index loader
    accepts: the survey folder, the harmonization folder, or the
    legacy question_index.json path), "data_dir" (the folder with
    the datasets), "cards_dir" (the finished cards, may be absent)
    and "briefs" (the output folder). A missing artifact raises
    ValueError with a plain sentence naming the file.
    """
    page_path, page_text = knowledge_page(variable,
                                          paths.get("gld_schema") or "")
    import variable_contract as contract_mod  # noqa: PLC0415
    _, page_guidance = contract_mod.split_page(page_text)
    source_name = f"{page_path.parent.name}/{page_path.name}"
    contract = contract_mod.compile_page(page_text,
                                         source_name=source_name)
    if contract["identity"]["variable_name"] != variable:
        raise ValueError(f"the GLD knowledge page for {variable} compiles "
                         "a contract for "
                         f"{contract['identity']['variable_name']}")
    context = _load_json(variable, paths.get("survey_context"),
                         "the survey context file")
    candidates = _load_json(variable, paths.get("candidates"),
                            "the candidates file")
    # Every reader goes through the one loader, so a survey with several
    # questionnaires briefs every encoded document.
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import question_index as qindex_mod  # noqa: PLC0415
    locator = paths.get("question_index")
    if not locator:
        raise ValueError(f"the brief for {variable} needs the question "
                         "index, and the paths name none")
    indexes = qindex_mod.load_indexes(locator)
    if not indexes:
        raise ValueError(f"the brief for {variable} needs the question "
                         f"index, and {_durable(str(locator))} does not "
                         "exist")

    entries = candidates.get("entries") or {}
    if variable not in entries:
        raise ValueError(f"the brief for {variable} needs the candidates "
                         f"entry for {variable}, and the candidates file "
                         "carries none")
    entry = deepcopy(entries[variable])
    gate_summary = _gate_summary(paths)
    if gate_summary:
        context = deepcopy(context)
        context["critical_gate"] = gate_summary
    execution = paths.get("execution_context")
    profile_cache = paths.get("profile_cache") or ProfileCache()
    cache_key = None
    if execution is not None:
        execution.assert_unchanged()
        # build_brief is also a public programmatic entry point. Bind the GLD
        # page here so cards made through it carry the same durable input
        # receipt as cards made through variable_agent's CLI path.
        import execution_context as execution_mod  # noqa: PLC0415
        import revisions  # noqa: PLC0415
        page_fingerprint = execution_mod.file_fingerprint(page_path)
        if page_path.read_text(encoding="utf-8") != page_text \
                or execution_mod.file_fingerprint(page_path) != page_fingerprint:
            raise ValueError("the GLD knowledge page changed while the brief "
                             "was being built")
        execution.receipt["gld_knowledge"] = {
            "path": _durable(str(page_path)), **page_fingerprint,
            "contract_sha256": contract_mod.contract_hash(contract),
        }
        execution._fingerprints[str(page_path)] = page_fingerprint
        execution.receipt["input_revision"] = revisions.fingerprint({
            key: value for key, value in execution.receipt.items()
            if key != "input_revision"})
        context = deepcopy(context)
        context["execution"] = {key: deepcopy(execution.receipt[key])
                                for key in ("dataset", "input_revision", "row_key", "rows")}
        profile_frame, profile_meta = execution.reader.profile_inputs()
        cache_key = profile_cache.seed(execution.assembly_path, profile_frame, profile_meta, execution.receipt["input_revision"])

    # The evidence pack. The cited questions come from the index; a
    # cited question the index does not hold is a real fault, and an
    # ambiguous bare id across documents is one too.
    def _question_matches(cited_id: str) -> list[tuple[str, dict]]:
        slug = None
        bare = cited_id
        if ":" in cited_id:
            head, tail = cited_id.split(":", 1)
            if head in indexes:
                slug, bare = head, tail
        found: list[tuple[str, dict]] = []
        for name in sorted(indexes):
            if slug is not None and name != slug:
                continue
            for row in indexes[name].get("entries") or []:
                if isinstance(row, dict) and str(row.get("id")) == bare:
                    found.append((name, row))
        return found

    cited: list[str] = []
    for row in _candidate_rows(entry):
        question = str(row.get("question") or "").strip()
        if question and question not in cited:
            cited.append(question)
    doc_names = {slug: Path(str(indexes[slug].get("document")
                               or "")).name or slug for slug in indexes}
    questions = []
    page_refs: set[tuple[str, int]] = set()
    for question in cited:
        matches = _question_matches(question)
        if not matches:
            raise ValueError(f"the candidates for {variable} cite the "
                             f"question {question}, which is not in the "
                             "question index")
        if len(matches) > 1:
            raise ValueError(f"the candidates for {variable} cite the "
                             f"question {question}, which is in several "
                             "documents; cite it as <document>:<id>")
        slug, found = matches[0]
        held = dict(found)
        held["document"] = slug
        questions.append(held)
        if found.get("page"):
            page_refs.add((slug, int(found["page"])))
    pages = [{"document": doc_names[slug], "page": page}
             for slug, page in sorted(page_refs)]
    questionnaires = [
        {"slug": slug,
         "document": doc_names[slug],
         "pages": indexes[slug].get("pages"),
         "entries": len(indexes[slug].get("entries") or [])}
        for slug in sorted(indexes)]

    legend = context.get("datasets") or {}
    response_card = []
    for row in _candidate_rows(entry):
        dataset = str(row.get("dataset") or "")
        name = str(row.get("variable") or "")
        if not dataset or not name:
            continue
        if execution is not None:
            execution_name = execution.resolve(dataset, name, legend)
            execution_dataset, profile_path = execution.profile_source(dataset, legend)
            row["execution_variable"] = execution_name
            row["execution_dataset"] = execution_dataset
            row["execution_role"] = "crosswalk" if execution_dataset != execution.dataset else "assembled"
            row["source_dataset"] = str(legend.get(dataset, dataset))
            response = response_card_entry(profile_path, dataset, execution_name,
                                          cache=profile_cache, cache_key=cache_key if execution_dataset == execution.dataset else None)
            response.update(variable=name, execution_variable=execution_name,
                            execution_dataset=execution_dataset, execution_role=row["execution_role"],
                            source_dataset=row["source_dataset"])
            response_card.append(response)
        else:
            file_name = str(legend.get(dataset, dataset))
            dta = Path(paths.get("data_dir") or "") / file_name
            dta = _need_file(variable, dta, f"the dataset {file_name}")
            response_card.append(response_card_entry(dta, dataset, name, cache=profile_cache))

    brief = {
        "variable": variable,
        "survey": context.get("survey"),
        "built_on": _now(),
        "blocks": [
            {"name": "system", "text": SYSTEM_TEXT},
            {"name": "gld_knowledge",
             "file": _durable(str(page_path)),
             "contract_sha256": contract_mod.contract_hash(contract),
             "contract": contract,
             "guidance": page_guidance},
            {"name": "survey_context", "content": context},
            {"name": "candidates",
             "section": candidates.get("section"),
             "made_by": candidates.get("made_by"),
             "note": ("the section agent's reading, an opinion the "
                      "variable agent may overrule"),
             "entry": entry},
            {"name": "evidence_pack",
             "questions": questions,
             "pages": pages,
             "questionnaires": questionnaires,
             "response_card": response_card,
             "upstream_cards": _upstream_states(paths.get("cards_dir"))},
            {"name": "task_and_schemas",
             "task": TASK_TEXT,
             "classification_schema": json.loads(
                 CLASSIFICATION_SCHEMA_PATH.read_text(encoding="utf-8")),
             "coding_answer_schema": json.loads(
                 CODING_SCHEMA_PATH.read_text(encoding="utf-8")),
             "variable_contract_schema": json.loads(
                 VARIABLE_CONTRACT_SCHEMA_PATH.read_text(encoding="utf-8"))},
        ],
    }

    if execution is not None:
        execution.assert_unchanged()
        brief["execution_input"] = deepcopy(execution.receipt)
    out_path = brief_path(paths, variable)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(_durable(json.dumps(brief, indent=2, default=str)),
                        encoding="utf-8")
    return brief


# ---------------------------------------------------------------------------
# the prompt parts: text blocks plus input_file references
# ---------------------------------------------------------------------------


def prompt_parts(brief: dict) -> list[dict[str, Any]]:
    """The brief as prompt parts, in the six-block order. Text blocks
    carry text; each cited page becomes one input_file reference,
    document and page number only. Nothing is read and nothing is
    sent here."""
    parts: list[dict[str, Any]] = []
    for block in brief.get("blocks") or []:
        name = block.get("name")
        if name == "system":
            parts.append({"type": "text", "block": name,
                          "text": block.get("text") or ""})
        elif name == "gld_knowledge":
            body = ("BINDING CONTRACT (machine-enforced)\n"
                    + json.dumps(block.get("contract"), indent=2,
                                 default=str)
                    + "\n\nGUIDANCE (explanatory)\n"
                    + str(block.get("guidance") or ""))
            parts.append({"type": "text", "block": name,
                          "text": body})
        elif name == "survey_context":
            parts.append({"type": "text", "block": name,
                          "text": json.dumps(block.get("content"),
                                             indent=2, default=str)})
        elif name == "candidates":
            body = {key: block.get(key)
                    for key in ("section", "made_by", "note", "entry")}
            parts.append({"type": "text", "block": name,
                          "text": json.dumps(body, indent=2, default=str)})
        elif name == "evidence_pack":
            body = {key: block.get(key)
                    for key in ("questions", "questionnaires",
                                "response_card", "upstream_cards")}
            parts.append({"type": "text", "block": name,
                          "text": json.dumps(body, indent=2, default=str)})
            for page in block.get("pages") or []:
                parts.append({"type": "input_file",
                              "document": page.get("document"),
                              "page": page.get("page")})
        elif name == "task_and_schemas":
            text = (str(block.get("task") or "") + "\n"
                    + json.dumps(block.get("classification_schema"),
                                 indent=2) + "\n"
                    + json.dumps(block.get("coding_answer_schema"),
                                 indent=2) + "\n"
                    + json.dumps(block.get("variable_contract_schema"),
                                 indent=2))
            parts.append({"type": "text", "block": name, "text": text})
    return parts
