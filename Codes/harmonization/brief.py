"""Build one variable agent's brief from files on disk. No model.

Section 5.1 of the design note names the six blocks of the prompt,
stable blocks first for the cache, the schemas last:

1. SYSTEM: the role, the rules, the tools and their caps. One module
   constant, identical for every variable agent.
2. GLD KNOWLEDGE: the variable's page from the GLD Schema folder,
   front matter plus the sections, passed through, not parsed.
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

The candidates file is the section agent's future output; today it is
hand-written. Its shape: {"section", "made_by", "entries":
{variable: {"provided"?, "components"?, "not_found"?, "reason"}}},
where provided and each component carry {"variable", "dataset",
"question"?}.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

CLASSIFICATION_SCHEMA_PATH = HERE / "schemas" / "classification.schema.json"
CODING_SCHEMA_PATH = HERE / "schemas" / "coding-answer.schema.json"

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

The tools and their caps: read_question(number) and read_page(number)
pull one question entry or one questionnaire page, at most 3 calls
together. search_variables, read_manual, read_csd and run_stats are
counts-and-text tools with the caps their descriptions name. Every
pull lands in the log.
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


def response_card_entry(dta_path: Path, dataset: str,
                        variable: str) -> dict[str, Any]:
    """One variable's response card: categories, counts and value
    labels, from the profile. The observed values of a string-coded
    variable stay in the data; the card carries only their count."""
    pp = _profiles()
    frame, meta = pp.read_dta(dta_path)
    rows = pp._profile_frame(frame, meta, dta_path, dataset)
    by_name = {str(row["variable"]): row for row in rows}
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


def _upstream_states(cards_dir: Path | str | None) -> list[dict]:
    """The card states of the variables coded before this one."""
    states = []
    if not cards_dir:
        return states
    folder = Path(cards_dir)
    if not folder.is_dir():
        return states
    for path in sorted(folder.glob("*.json")):
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(saved, dict):
            continue
        states.append({
            "variable": saved.get("variable") or path.stem,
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
    Schema folder), "survey_context", "candidates" and
    "question_index" (three JSON files), "data_dir" (the folder with
    the datasets), "cards_dir" (the finished cards, may be absent)
    and "briefs" (the output folder). A missing artifact raises
    ValueError with a plain sentence naming the file.
    """
    page_path, page_text = knowledge_page(variable,
                                          paths.get("gld_schema") or "")
    context = _load_json(variable, paths.get("survey_context"),
                         "the survey context file")
    candidates = _load_json(variable, paths.get("candidates"),
                            "the candidates file")
    index = _load_json(variable, paths.get("question_index"),
                       "the question index")

    entries = candidates.get("entries") or {}
    if variable not in entries:
        raise ValueError(f"the brief for {variable} needs the candidates "
                         f"entry for {variable}, and the candidates file "
                         "carries none")
    entry = entries[variable]

    # The evidence pack. The cited questions come from the index; a
    # cited question the index does not hold is a real fault.
    by_id = {str(e.get("id")): e for e in index.get("entries") or []}
    cited: list[str] = []
    for row in _candidate_rows(entry):
        question = str(row.get("question") or "").strip()
        if question and question not in cited:
            cited.append(question)
    questions = []
    for question in cited:
        if question not in by_id:
            raise ValueError(f"the candidates for {variable} cite the "
                             f"question {question}, which is not in the "
                             "question index")
        questions.append(by_id[question])
    document = str(index.get("document") or "")
    pages = [{"document": document, "page": page} for page in
             sorted({int(q["page"]) for q in questions if q.get("page")})]

    legend = context.get("datasets") or {}
    response_card = []
    for row in _candidate_rows(entry):
        dataset = str(row.get("dataset") or "")
        name = str(row.get("variable") or "")
        if not dataset or not name:
            continue
        file_name = str(legend.get(dataset, dataset))
        dta = Path(paths.get("data_dir") or "") / file_name
        dta = _need_file(variable, dta, f"the dataset {file_name}")
        response_card.append(response_card_entry(dta, dataset, name))

    brief = {
        "variable": variable,
        "survey": context.get("survey"),
        "built_on": _now(),
        "blocks": [
            {"name": "system", "text": SYSTEM_TEXT},
            {"name": "gld_knowledge",
             "file": _durable(str(page_path)),
             "text": page_text},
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
             "response_card": response_card,
             "upstream_cards": _upstream_states(paths.get("cards_dir"))},
            {"name": "task_and_schemas",
             "task": TASK_TEXT,
             "classification_schema": json.loads(
                 CLASSIFICATION_SCHEMA_PATH.read_text(encoding="utf-8")),
             "coding_answer_schema": json.loads(
                 CODING_SCHEMA_PATH.read_text(encoding="utf-8"))},
        ],
    }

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
            parts.append({"type": "text", "block": name,
                          "text": block.get("text") or ""})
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
                    for key in ("questions", "response_card",
                                "upstream_cards")}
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
                                 indent=2))
            parts.append({"type": "text", "block": name, "text": text})
    return parts
