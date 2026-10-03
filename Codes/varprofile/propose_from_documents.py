"""Propose labels for the variables no exact source can explain.

This is step 2 of the completeness check's order of trust. Step 1
(completeness.py) closes gaps from EXACT sources: the sibling dataset, the
do-files, the .dct dictionaries. What survives is a list of variables
nothing in the survey states literally. This module hands that list, plus
text from the survey's own ranked documents (codebooks, dictionaries,
questionnaires), to a model, and asks it to work the missing labels out.

Everything here is a PROPOSAL, never a fact, and the outputs say so:

  * ``document_label_proposals.json`` / ``.md`` - the full record, with the
    model's certainty (``sure`` or ``unsure``) and the document each label
    came from.
  * ``apply_labels_FROM_DOCS_PROPOSED.do`` - only the ``sure`` proposals,
    behind a header that names them as inferred. Nothing runs it, and it
    does not save the dataset.

Only VARIABLE labels are proposed. The label check counts the categories
that carry a label and the ones that do not, but no model is asked to
write a category label: it costs a call per dataset for a guess a person
still has to check one code at a time.

The model backend is the doc-review adapter stack on the World Bank gateway
(WB_TEAM_NAME), the only model route, with the same retry, repair, and
no-fabrication rules. No personal API key is read. Certainty is binary on
purpose: a label is ``sure`` when the document states it plainly, and
``unsure`` otherwise. There is no numeric score.

What the model gets, per call: the survey and dataset name, the counts of
variables and documents in the call, and for each variable that needs a
label its name, its status, its current label and up to 40 distinct
observed values from the data (VALUE_SAMPLE, the smallest first). The
call also holds the excerpts of the survey's ranked documents. The
observed values are data values. The owner keeps them in the packet (2026-09-19), and every
text that asks for the consent names them.

Model calls are billable. harmonization-prep runs this step after the yes
to its profile question, after the yes at its label gate, or without asking
when --profile or --labels-live is given. This command line is for the
person who runs the step by hand, and running it is the consent:

    python3 propose_from_documents.py <survey folder> \\
        --completeness-json <.../variable_completeness.json> [--out DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))

import completeness  # noqa: E402
# Imported here and not inside a function. The prep runner puts this folder
# on sys.path only while it imports this module and removes it afterwards,
# so a name imported when a function first runs is no longer found.
from long_paths import resolved  # noqa: E402

# The guard of household-heads.csv lives in Codes/readiness. The folder is on
# the path for this one import only.
sys.path.append(str(CODES / "readiness"))
try:
    import household_guard  # noqa: E402
finally:
    sys.path.pop()

SYSTEM_SENTENCE = (
    "You read excerpts from one survey's own documents and return exactly "
    "one JSON object that matches the given schema, proposing labels only "
    "for the variables you were asked about and only when the documents "
    "support them."
)

PROMPT_TEXT = """You label variables in a labor force survey dataset.

An NSO produced this survey. The dataset holds variables whose meaning the
machine does not know: they lack a variable label, which is a one-line
description of the column. The survey's own documents follow. Your job is
to find what each variable means, in those documents only.

You are not asked for the labels of the coded values inside a variable.
Propose the variable label and nothing else.

The rules:

1. Use only the document excerpts you are given. Do not use outside
   knowledge of other surveys, and do not invent a label because it seems
   plausible. A wrong label written confidently is worse than a gap.
2. Mark a proposal "sure" only when the document states the meaning
   plainly for that variable. When you had to infer, mark it "unsure".
   There is no middle value.
3. Omit a variable entirely when the documents say nothing about it.
4. In evidence, name the document and quote or closely paraphrase the
   line that supports the proposal. Keep it under 30 words. A "sure"
   proposal without evidence is invalid.
5. Write labels in English. When the document states the label only in
   another language, translate it and mark the proposal "unsure".
6. Return exactly one JSON object matching the schema below. No prose
   before or after it.

The output schema:

{{OUTPUT_SCHEMA}}

{{FILE_CONTEXT}}

The variables that need labels, and then the document excerpts, follow.
"""

PROPOSAL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["proposals"],
    "properties": {
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["variable", "proposed_variable_label",
                             "certainty", "evidence"],
                "properties": {
                    "variable": {"type": "string"},
                    "proposed_variable_label": {"type": ["string", "null"]},
                    "certainty": {"enum": ["sure", "unsure"]},
                    "evidence": {"type": "string"},
                },
            },
        },
    },
}

_ALLOWED_KEYS = {"variable", "proposed_variable_label",
                 "certainty", "evidence"}


def validate_proposals(obj: Any) -> None:
    """Raise ValueError when the model's object does not fit the contract."""
    if not isinstance(obj, dict) or set(obj) != {"proposals"}:
        raise ValueError("expected exactly one key: proposals")
    if not isinstance(obj["proposals"], list):
        raise ValueError("proposals must be a list")
    for item in obj["proposals"]:
        if not isinstance(item, dict):
            raise ValueError("each proposal must be an object")
        unknown = set(item) - _ALLOWED_KEYS
        if unknown:
            raise ValueError(f"unknown keys: {sorted(unknown)}")
        if not isinstance(item.get("variable"), str) or not item["variable"]:
            raise ValueError("variable must be a non-empty string")
        if item.get("certainty") not in ("sure", "unsure"):
            raise ValueError("certainty must be 'sure' or 'unsure'")
        evidence = item.get("evidence")
        if not isinstance(evidence, str):
            raise ValueError("evidence must be a string")
        if item["certainty"] == "sure" and not evidence.strip():
            raise ValueError("a sure proposal must cite its evidence")
        if "proposed_variable_label" not in item:
            raise ValueError("proposed_variable_label is required")
        label = item["proposed_variable_label"]
        if label is not None and not isinstance(label, str):
            raise ValueError("proposed_variable_label must be a string or null")
        # An unsure item with no label says "not found", and propose() drops
        # it. It must not reject the good labels in the same answer.
        if item["certainty"] == "sure" and not (label or "").strip():
            raise ValueError(
                "a sure proposal must give a non-empty proposed_variable_label")


class LabelContracts:
    """The two contract hooks the adapter stack reads, nothing more."""

    raw = {"ai_classifier_schema": PROPOSAL_SCHEMA}

    @staticmethod
    def validate_classifier_output(obj: Any) -> None:
        validate_proposals(obj)


# ---------------------------------------------------------------------------
# document text extraction
# ---------------------------------------------------------------------------

MAX_DOCS = 12  # the character budget governs; slots only stop pathological counts
MAX_CHARS_PER_DOC = 25_000
MAX_TOTAL_DOC_CHARS = 80_000
MAX_PDF_PAGES = 40
MAX_VARS_PER_CALL = 25
VALUE_SAMPLE = 40


def extract_document_text(path: Path) -> tuple[str, str]:
    """(text, note) for one document. Empty text means unreadable, and the
    note says why; a scanned PDF with no text layer is the honest case."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            import pypdf

            reader = pypdf.PdfReader(str(path))
            pages = reader.pages[:MAX_PDF_PAGES]
            text = "\n".join((page.extract_text() or "") for page in pages)
            note = (f"first {MAX_PDF_PAGES} of {len(reader.pages)} pages"
                    if len(reader.pages) > MAX_PDF_PAGES else "")
            if not text.strip():
                return "", "no text layer (a scanned PDF needs a person)"
            return text, note
        if suffix == ".docx":
            import docx

            document = docx.Document(str(path))
            parts = [p.text for p in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
            return "\n".join(parts), ""
        if suffix in {".xlsx", ".xlsm"}:
            import openpyxl

            book = openpyxl.load_workbook(str(path), read_only=True,
                                          data_only=True)
            parts = []
            for sheet in book.worksheets[:12]:
                parts.append(f"### sheet {sheet.title}")
                for row in sheet.iter_rows(max_row=200, max_col=20,
                                           values_only=True):
                    parts.append(" | ".join("" if v is None else str(v)
                                            for v in row))
            return "\n".join(parts), ""
        if suffix == ".xls":
            import xlrd  # noqa: PLC0415

            book = xlrd.open_workbook(str(path))
            parts = []
            for sheet in book.sheets()[:12]:
                parts.append(f"### sheet {sheet.name}")
                for row_index in range(min(sheet.nrows, 200)):
                    row = sheet.row_values(row_index)[:20]
                    parts.append(" | ".join("" if value in ("", None)
                                            else str(value)
                                            for value in row))
            return "\n".join(parts), ""
        if suffix in {".txt", ".md", ".csv"}:
            return path.read_text(encoding="utf-8", errors="replace"), ""
    except Exception as exc:
        return "", f"unreadable: {type(exc).__name__}: {exc}"
    if suffix == ".doc":
        return "", ("old Word format; the doc check offers a conversion "
                    "to .docx, and the converted copy is readable here")
    return "", f"no text extractor for {suffix}"


def gather_documents(survey_root: Path, candidates: list[dict], *,
                     exclude_sha256: Iterable[str] = ()
                     ) -> tuple[list[dict], list[dict]]:
    """(used, skipped) documents, extracted and capped, best-ranked first.

    CHANGED (2026-10-02, label fill build): ``exclude_sha256`` names the
    files that the person left out of the label fill, by the sha256 of their
    bytes, so a copy of such a file under another name or root is left out
    too. Such a file is skipped before it is read. Owner, 2026-10-02: "A
    file the person left out is never sent by any path (the session or the
    legacy proposer)."

    CHANGED (2026-10-03, guard round 2, verifier B2): the household list,
    by its name or by its header line (household_guard), is skipped before
    it is read, with household_guard.REFUSAL as the note. The guard reads
    the first line only. A candidate list from an earlier completeness
    record can still name a copy of the list, so this step checks each
    candidate again. Owner, 2026-10-03: "the household id should he stored
    somewhere but not in the output".
    """
    left_out = {str(digest) for digest in exclude_sha256}
    used: list[dict] = []
    skipped: list[dict] = []
    total = 0
    # One spelling on both sides: a long document path resolves with the
    # Windows \\?\ prefix and the survey folder without it, and every
    # document would then read as outside the survey.
    root = resolved(survey_root)
    for entry in candidates:
        if len(used) >= MAX_DOCS or total >= MAX_TOTAL_DOC_CHARS:
            skipped.append({"file": entry["file"], "note": "budget reached"})
            continue
        try:
            path = resolved(root / entry["file"])
        except OSError as exc:
            # A non-strict resolve on Windows re-raises some errors, for
            # example WinError 362 for a OneDrive file whose sync client is
            # not running. One such document must not fail the dataset.
            skipped.append({"file": entry["file"],
                            "note": f"unreadable: {type(exc).__name__}: {exc}"})
            continue
        # Only files inside the survey folder are ever read: the candidate
        # list is data, and data must not be able to point this step at an
        # absolute path or a ../ escape.
        if path != root and root not in path.parents:
            skipped.append({"file": entry["file"],
                            "note": "outside the survey folder; refused"})
            continue
        if not path.is_file():
            skipped.append({"file": entry["file"], "note": "missing"})
            continue
        if household_guard.refused(path, entry["file"]):
            skipped.append({"file": entry["file"],
                            "note": household_guard.REFUSAL})
            continue
        if left_out and _file_sha256(path) in left_out:
            skipped.append({"file": entry["file"],
                            "note": "left out: it looks like a data export"})
            continue
        text, note = extract_document_text(path)
        # pypdf decodes a font's ToUnicode map with errors="surrogatepass",
        # so a broken map leaves a lone surrogate in the text. UTF-8 cannot
        # encode it, and the packet hash and the request would both raise.
        text = text.encode("utf-8", "replace").decode("utf-8")
        if not text.strip():
            skipped.append({"file": entry["file"], "note": note})
            continue
        text = text[:min(MAX_CHARS_PER_DOC, MAX_TOTAL_DOC_CHARS - total)]
        total += len(text)
        used.append({"file": entry["file"], "chars": len(text),
                     "note": note, "text": text})
    return used, skipped


def _file_sha256(path: Path) -> str:
    """The sha256 of a file's bytes, or "" when it does not read."""
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for piece in iter(lambda: handle.read(1 << 20), b""):
                digest.update(piece)
        return digest.hexdigest()
    except OSError:
        return ""


# ---------------------------------------------------------------------------
# packets
# ---------------------------------------------------------------------------


def unresolved_records(summary: dict) -> list[dict]:
    """The records that need a VARIABLE label.

    Only the variable label is proposed. A missing category label is
    counted and reported, never asked of a model, so a variable that has
    its own label and only lacks category labels buys no model call.
    """
    return [record for record in summary.get("variables", [])
            if record.get("status") == completeness.STATUS_NO_VAR_LABEL]


def _variable_block(record: dict) -> dict:
    # observed_values are data values. The owner decided on 2026-09-19 to
    # keep them here and to say so: the profile question, the label gate,
    # the flags, SECURITY.md and the READMEs name them. A change here must
    # change those texts too (test_profile_question_and_gate.py).
    return {
        "variable": record["variable"],
        "missing": record["status"],
        "current_label": (record.get("variable_label")
                          or record.get("proposed_variable_label")),
        "observed_values": record.get("observed_values", [])[:VALUE_SAMPLE],
    }


def build_packets(summary: dict, unresolved: list[dict],
                  documents: list[dict]) -> list[dict]:
    """One packet per chunk of variables; every packet carries the texts."""
    doc_text = "\n\n".join(
        f"===== document: {doc['file']} =====\n{doc['text']}"
        for doc in documents)
    packets = []
    for start in range(0, len(unresolved), MAX_VARS_PER_CALL):
        chunk = unresolved[start:start + MAX_VARS_PER_CALL]
        payload = (
            "## Variables that need labels\n\n"
            + json.dumps([_variable_block(r) for r in chunk],
                         indent=2, default=str)
            + "\n\n## Document excerpts\n\n" + doc_text)
        packets.append({
            "current_file_name": (f"{summary.get('survey', 'survey')}:"
                                  f"{summary.get('dataset', '')}:"
                                  f"labels:{start // MAX_VARS_PER_CALL}"),
            "payload_kind": "text",
            "content": {"label": "variables and document excerpts",
                        "text": payload},
            "buildable": True,
            "file_hash": hashlib.sha256(payload.encode()).hexdigest(),
            "notes": [f"{len(chunk)} variables, {len(documents)} documents"],
        })
    return packets


# ---------------------------------------------------------------------------
# the model backend (doc-review's adapter stack)
# ---------------------------------------------------------------------------


CACHE_NAME = "label_answers.json"


def question_fingerprint() -> str:
    """A fingerprint of everything the model is asked, apart from the
    payload itself.

    The prompt, the system sentence and the output schema are constants in
    this module, not a versioned file, so there is no version string to
    move when somebody edits them. Hashing them means an edit re-asks
    every packet once, which is correct: the question changed.
    """
    text = json.dumps([PROMPT_TEXT, SYSTEM_SENTENCE, PROPOSAL_SCHEMA],
                      sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def model_id_of(adapter: Any) -> str:
    """Which model would answer. Read from the CONFIG, not from
    attribution(), because attribution is empty until the first call has
    been made and a key that changed after the first call would never hit.
    """
    model = getattr(getattr(adapter, "config", None), "model", None)
    for field in ("model_id", "id"):
        value = getattr(model, field, None)
        if value:
            return str(value)
    try:
        return str((adapter.attribution() or {}).get("model_id") or "")
    except Exception:  # noqa: BLE001 - a missing id must not stop the run
        return ""


def cache_key(packet: dict, adapter: Any) -> str | None:
    """The key for one packet's answer, or None when it cannot be cached.

    ``packet["file_hash"]`` is a sha256 of the exact text sent: the
    variables AND the document excerpts. So editing a codebook, adding a
    variable, or resolving one from an exact source all
    change the key on their own, and none of them can serve a stale answer.
    """
    payload_hash = packet.get("file_hash")
    if not payload_hash:
        return None
    raw = f"{payload_hash}|{model_id_of(adapter)}|{question_fingerprint()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AnswerCache:
    """Answers already paid for, on disk, for one dataset.

    It writes on EVERY put rather than once at the end. Doc-review learned
    this the hard way: it flushed on the last line, and a Ctrl-C threw away
    a whole batch that had already been paid for. There are at most a few
    dozen calls here, so writing the file each time costs nothing worth
    measuring and cannot lose an answer.

    Nothing here may raise. A cache that can stop the run is worse than no
    cache: the run did the work and paid for it, and losing the note about
    it must not lose the work too.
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
    import dataclasses

    docreview = str(CODES / "docreview")
    if docreview not in sys.path:
        sys.path.insert(0, docreview)
    import classifier_config  # noqa: PLC0415
    import model_adapter  # noqa: PLC0415

    config = dataclasses.replace(classifier_config.default_config(),
                                 mode="live")
    # The same ceiling doc-review runs under: repair rounds and transient
    # retries count against it, so a run can never spend without a limit.
    budget = model_adapter.CallBudget(config.cost.max_total_model_calls)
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

    class _GatewayLabelAdapter(gateway_adapter.GatewayAdapter):
        def build_request(self, packet, history=()):
            request = super().build_request(packet, history)
            request["instructions"] = SYSTEM_SENTENCE
            return request

    return _GatewayLabelAdapter(config, LabelContracts(),
                                prompt_text=PROMPT_TEXT, budget=budget)


# ---------------------------------------------------------------------------
# the step
# ---------------------------------------------------------------------------


def propose(survey_root: Path, summary: dict, out_dir: Path,
            adapter: Any, *, exclude_sha256: Iterable[str] = ()) -> dict:
    """Run the whole proposal step for one dataset's completeness summary.

    The adapter is any object with ``classify(packet) -> result`` where the
    result has ``obj``, ``valid``, and the adapter has ``attribution()``;
    the tests inject a fake, the pipeline passes a live one.
    """
    survey_root = Path(survey_root)
    out_dir = Path(out_dir)
    unresolved = unresolved_records(summary)
    result: dict[str, Any] = {
        "survey": summary.get("survey"),
        "dataset": summary.get("dataset"),
        "proposed_at_utc": datetime.now(timezone.utc).isoformat(),
        "unresolved_variables": len(unresolved),
        "documents_used": [],
        "documents_skipped": [],
        "proposals_sure": [],
        "proposals_unsure": [],
        "dropped": [],
    }
    if not unresolved:
        result["status"] = "nothing_to_propose"
        return result

    documents, skipped = gather_documents(
        survey_root, summary.get("candidate_documents", []),
        exclude_sha256=exclude_sha256)
    result["documents_used"] = [
        {key: doc[key] for key in ("file", "chars", "note")}
        for doc in documents]
    result["documents_skipped"] = skipped
    if not documents:
        result["status"] = "no_readable_documents"
        return result

    by_name = {record["variable"]: record for record in unresolved}
    answered: set[str] = set()
    cache = AnswerCache(out_dir / CACHE_NAME)
    for packet in build_packets(summary, unresolved, documents):
        answer_key = cache_key(packet, adapter)
        obj = cache.get(answer_key)
        if obj is not None:
            try:
                # A cached answer is checked against TODAY'S schema. An
                # answer stored under an older one is treated as a miss and
                # asked again, which is self-healing and costs one call.
                validate_proposals(obj)
            except ValueError:
                obj = None
                cache.hits -= 1
        if obj is None:
            try:
                outcome = adapter.classify(packet)
            except Exception as exc:  # a transport failure, refusal, or the cap
                # The adapter already retried what it could. The report records
                # the failure, and no do-file is built from a partial answer.
                result["status"] = "model_call_failed"
                result["errors"] = [f"{type(exc).__name__}: {exc}"]
                return result
            if not outcome.valid:
                # The adapter already spent its repair budget; a bad object at
                # this point is a stop, never something to paper over.
                result["status"] = "model_output_invalid"
                result["errors"] = list(getattr(outcome, "errors", ()))
                return result
            obj = outcome.obj
            try:
                # The adapter validated already; this re-check is the guard
                # against an adapter that did not (a fake, or a future bug).
                validate_proposals(obj)
            except ValueError as exc:
                result["status"] = "model_output_invalid"
                result["errors"] = [str(exc)]
                return result
            # Stored the moment it is paid for, never at the end of the run.
            cache.put(answer_key, obj,
                      str(packet.get("current_file_name") or ""))
        for item in obj.get("proposals", []):
            name = item.get("variable")
            if name not in by_name:
                result["dropped"].append(
                    {"variable": name,
                     "note": "not one of the unresolved variables"})
                continue
            if not (item.get("proposed_variable_label") or "").strip():
                result["dropped"].append(
                    {"variable": name, "note": "the model gave no label"})
                continue
            if name in answered:
                # A model can repeat a variable across chunked calls; two
                # blocks for one variable in the do-file would fight.
                result["dropped"].append(
                    {"variable": name,
                     "note": "answered more than once; the first answer kept"})
                continue
            answered.add(name)
            entry = {
                "variable": name,
                "proposed_variable_label": item.get("proposed_variable_label"),
                "evidence": item.get("evidence", ""),
            }
            if item.get("certainty") == "sure":
                result["proposals_sure"].append(entry)
            else:
                result["proposals_unsure"].append(entry)

    # What this run did NOT have to pay for. A person who sees "8 packets,
    # 8 from cache" knows the step cost nothing this time.
    result["cache_hits"] = cache.hits
    result["attribution"] = adapter.attribution() \
        if hasattr(adapter, "attribution") else {}
    result["status"] = ("proposals_written"
                        if result["proposals_sure"] or result["proposals_unsure"]
                        else "nothing_found")
    return result


# ---------------------------------------------------------------------------
# outputs
# ---------------------------------------------------------------------------


def _comment_safe(text: str, limit: int) -> str:
    """Text safe inside a ``* ...`` comment line.

    The evidence is model text quoting untrusted documents, and Stata's
    lexer acts on comment tokens even inside a star comment: a ``/*``
    opens a block comment that swallows the statements below, and a
    trailing ``///`` joins the next line in. Every run of slashes is
    broken with spaces and both block tokens are split, so nothing here
    can hide or eat a label statement.
    """
    cleaned = " ".join(str(text).split())
    cleaned = "".join(ch for ch in cleaned if ch.isprintable())
    cleaned = re.sub(r"/{2,}", lambda m: " ".join(m.group(0)), cleaned)
    cleaned = cleaned.replace("/*", "/ *").replace("*/", "* /")
    return cleaned[:limit]


def write_proposals_dofile(result: dict, summary: dict, dataset: Path,
                           out_dir: Path) -> Path | None:
    """The ``sure`` proposals as a do-file, loudly marked as inferred."""
    by_name = {record["variable"]: record
               for record in summary.get("variables", [])}
    sure = [entry for entry in result.get("proposals_sure", [])
            if entry["variable"] in by_name]
    if not sure:
        return None

    lines = [
        "* Proposed labels INFERRED FROM SURVEY DOCUMENTS by a model.",
        "* NOTHING HAS BEEN RUN.",
        "*",
        "* Unlike apply_labels_PROPOSED.do, nothing below is exact: a model",
        "* read the documents named in the comments and worked these labels",
        "* out. Only proposals the model marked \"sure\" appear here; the",
        "* \"unsure\" ones are in document_label_proposals.md. Check each",
        "* label against the document it cites, then run this yourself if",
        "* you agree.",
        "*",
        f"* dataset: {result.get('dataset')}",
        f"* written: {result.get('proposed_at_utc')}",
        "",
        "version 16.0",
        (f'use "{dataset}", clear'
         if dataset.suffix.lower() == ".dta"
         else f'import spss using "{dataset}", clear'),
        "",
    ]
    for entry in sure:
        name = entry["variable"]
        record = by_name[name]
        evidence = _comment_safe(entry.get("evidence", ""), 160)
        lines.append(f"* {name}  <- proposed from the survey documents"
                     + (f"; evidence: {evidence}" if evidence else ""))
        needs_label = bool(record.get("needs_variable_label"))
        if needs_label and entry.get("proposed_variable_label"):
            literal, notes = completeness._stata_literal(
                entry["proposed_variable_label"],
                completeness.STATA_VAR_LABEL_MAX)
            if literal != '""':
                for note in notes:
                    lines.append(f"* ({note})")
                lines.append(f"label variable {name} {literal}")
            else:
                lines.append("* (the proposed variable label became empty "
                             "after the removals and was left out)")
        lines.append("")

    if dataset.suffix.lower() == ".dta":
        lines += ["* When you are satisfied, save the dataset yourself:",
                  f'* save "{dataset}", replace', ""]
    else:
        # `save` writes Stata bytes whatever the extension says. Naming the
        # .sav here would tell the person to overwrite the SPSS source.
        lines += ["* When you are satisfied, save your own Stata copy;",
                  "* the original file stays untouched:",
                  f'* save "{dataset.with_suffix(".dta")}", replace', ""]
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "apply_labels_FROM_DOCS_PROPOSED.do"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_reports(result: dict, out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    json_path = out_dir / "document_label_proposals.json"
    json_path.write_text(json.dumps(result, indent=2, default=str),
                         encoding="utf-8")
    written["json"] = json_path

    lines = [
        "# Label proposals from the survey documents",
        "",
        "A model read the survey's own documents and proposed labels for "
        "the variables no exact source explains. Every line here is an "
        "inference, not a fact: check it against the document it cites.",
        "",
        f"- Dataset: `{result.get('dataset')}`",
        f"- Status: `{result.get('status')}`",
        f"- Unresolved variables asked about: {result.get('unresolved_variables', 0)}",
        f"- Proposals marked sure: {len(result.get('proposals_sure', []))} "
        + ("(written to `apply_labels_FROM_DOCS_PROPOSED.do`)"
           if result.get("proposals_sure") else "(no do-file written)"),
        f"- Proposals marked unsure: {len(result.get('proposals_unsure', []))} "
        "(listed below only; they need a person)",
        "",
    ]
    for title, key in (("Sure", "proposals_sure"),
                       ("Unsure", "proposals_unsure")):
        entries = result.get(key, [])
        if entries:
            lines += [f"## {title}", "",
                      "| Variable | Label | Evidence |",
                      "|---|---|---|"]
            for entry in entries:
                cell = lambda text: str(text).replace("|", "\\|")  # noqa: E731
                evidence = cell(" ".join(
                    str(entry.get("evidence", "")).split())[:120])
                lines.append(
                    f"| `{entry['variable']}` | "
                    f"{cell(entry.get('proposed_variable_label') or '')} | "
                    f"{evidence} |")
            lines.append("")
    if result.get("dropped"):
        lines += ["## Dropped from the model's answer", ""]
        for item in result["dropped"]:
            lines.append(f"- `{item.get('variable')}`: {item.get('note')}")
        lines.append("")
    if result.get("documents_used"):
        lines += ["## Documents the model was shown", ""]
        for doc in result["documents_used"]:
            note = f" ({doc['note']})" if doc.get("note") else ""
            lines.append(f"- `{doc['file']}`: {doc['chars']} characters{note}")
        lines.append("")
    if result.get("documents_skipped"):
        lines += ["## Documents skipped", ""]
        for doc in result["documents_skipped"]:
            lines.append(f"- `{doc['file']}`: {doc['note']}")
        lines.append("")

    md_path = out_dir / "document_label_proposals.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    written["md"] = md_path
    return written


OUTPUT_NAMES = ("apply_labels_FROM_DOCS_PROPOSED.do",
                "document_label_proposals.json",
                "document_label_proposals.md")


def remove_stale_outputs(out_dir: Path) -> list[str]:
    """Remove this step's files from an earlier run. Returns what went.

    The pipeline reuses one folder per dataset on every run. A file from an
    earlier run would read as today's, so a run that has nothing to say
    about a dataset removes what an earlier run said. The folder itself is
    left alone.
    """
    out_dir = Path(out_dir)
    removed = []
    for name in OUTPUT_NAMES:
        path = out_dir / name
        if path.exists():
            path.unlink()
            removed.append(name)
    return removed


def check_outputs_writable(out_dir: Path) -> None:
    """Create and remove each output name that is not there yet.

    The model answer is paid for before the reports are written. This
    step's file names are longer than the label check's names, so on
    Windows with long-path support off a folder can take the check's files
    and refuse these. OneDrive can also refuse a new file. Either fault
    stops the dataset here, before any model call.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in (*OUTPUT_NAMES, CACHE_NAME + ".part"):
        path = out_dir / name
        try:
            # exists() is inside the try: on macOS a path over the limit
            # raises here, and it does not return False.
            if path.exists():
                continue
            # The same call the report writer makes later.
            with path.open("w", encoding="utf-8"):
                pass
        except OSError as exc:
            raise OSError(
                f"the output folder cannot take {name} ({len(str(path))} "
                f"characters in the path), so no model call was made: "
                f"{exc.strerror or exc}") from exc
        try:
            path.unlink()
        except OSError:
            # The folder took the file, and that is all this check asks.
            # OneDrive or a scanner can hold a new file for a moment. The
            # report writer overwrites the file, and run() removes an
            # unused do-file.
            pass


def run(survey_root: Path, completeness_json: Path, out_dir: Path,
        adapter: Any, *, exclude_sha256: Iterable[str] = ()) -> dict:
    """The whole step for one dataset: propose, then write every output.

    ``exclude_sha256`` names the files that the person left out of the label
    fill (gather_documents)."""
    survey_root = Path(survey_root).resolve()
    summary = json.loads(Path(completeness_json).read_text(encoding="utf-8"))
    if unresolved_records(summary):
        check_outputs_writable(out_dir)
    result = propose(survey_root, summary, out_dir, adapter,
                     exclude_sha256=exclude_sha256)
    if result["status"] == "nothing_to_propose":
        # Nothing to write, and nothing from an earlier run may stay. The
        # folder is not created for the sake of removing files from it.
        if Path(out_dir).is_dir():
            remove_stale_outputs(out_dir)
        return result
    write_reports(result, out_dir)
    # A do-file from an earlier run must not outlive a run that wrote none,
    # or a person would take yesterday's proposals for today's.
    stale = Path(out_dir) / "apply_labels_FROM_DOCS_PROPOSED.do"
    if result["status"] in ("model_output_invalid", "model_call_failed"):
        # A failed run keeps its report, which records the failure, but it
        # must not hand a person a do-file built from a partial answer.
        stale.unlink(missing_ok=True)
        result["do_file"] = None
        return result
    dataset = Path(summary.get("dataset", ""))
    if not dataset.is_absolute():
        dataset = survey_root / dataset
    do_file = write_proposals_dofile(result, summary, dataset, out_dir)
    if do_file is None:
        stale.unlink(missing_ok=True)
    result["do_file"] = str(do_file) if do_file else None
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder the completeness check ran on")
    parser.add_argument("--completeness-json", type=Path, required=True,
                        help="the variable_completeness.json to fill gaps for")
    parser.add_argument("--out", type=Path, default=None,
                        help="where the outputs go; default is next to the "
                             "completeness JSON")
    # One choice left. The option stays so a command line that already
    # says --provider wb_gateway keeps working.
    parser.add_argument("--provider", choices=("wb_gateway",),
                        default="wb_gateway",
                        help="the model route; the World Bank gateway is the "
                             "only one, and the calls are billable")
    args = parser.parse_args()

    # Before any adapter is built: without the team name the gateway cannot
    # be reached, and there is no other route.
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import wb_auth  # noqa: PLC0415

    if not wb_auth.team_name():
        sys.exit(wb_auth.NO_TEAM_SENTENCE)

    out_dir = args.out or args.completeness_json.parent
    adapter = build_adapter(args.provider)
    result = run(args.survey_dir, args.completeness_json, out_dir, adapter)
    print(f"{result.get('dataset')}: {result['status']}, "
          f"{len(result.get('proposals_sure', []))} sure, "
          f"{len(result.get('proposals_unsure', []))} unsure")
    if result.get("do_file"):
        print(f"  proposed labels (NOT run): {result['do_file']}")


if __name__ == "__main__":
    main()
