"""Encode one survey's questionnaire into the question index.

This is the first piece of the harmonization block. The model reads
EVERY questionnaire; code never parses one. There is no tiered input:
every page goes to the model as a one-page PDF, split with pypdf, and
never as code-extracted text. Extracting the text layer of a boxed form
scrambles the reading order, so there is one mode and one code path.

The model returns, per call of PAGES_PER_CALL pages, one JSON object
with the language of the pages and one entry per printed question. Code
does the bookkeeping: the split, the batching, the stitch of a question
across a page break, and the receipts. The output is the JSON only;
there is no human-readable render, because the questionnaire itself is
the human version.

The step never reads the survey data. No dataset is opened, and linking
variables to questions happens later, in another step.

Model calls are billable. The consent, in the pattern of the other
billable steps, names the document, the page count and the estimated
tokens before anything is sent. A typed yes runs the step; --encode is
the consent for a run with no person; --no-encode refuses and exits.

A failed call after the retries stops the step with a plain sentence.
The partial index is saved with its unread pages, so a rerun continues
from there instead of paying again.

A survey often has several questionnaires. Each encoded document gets
its own index under question_index/<document-slug>.json, and the
manifest beside them lists every encoded document. --state prints,
per filed questionnaire, whether its index exists.

    python3 question_index.py <survey_dir> [--document <path>]
                              [--encode | --no-encode] [--state]
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

PROMPT_PATH = HERE / "prompts" / "question-index.md"
SCHEMA_PATH = HERE / "schemas" / "question-index.schema.json"

# The batch size the design note names: 3 to 5 pages per call, the same
# instruction and the same entry schema for every call.
PAGES_PER_CALL = 4

# The one source value of this step. Every entry carries it.
SOURCE = "page_model"

# The payload kind of this step's packets. The gateway adapter subclass
# sends each page of such a packet as its own one-page PDF file.
KIND_PAGES = "pages"

# The mode named in every receipt. There is only one.
MODE = "page_pdf"

SCHEMA_VERSION = 1
ENCODER_VERSION = 2
HARMONIZATION_DIRNAME = "harmonization"
ENCODE_DIRNAME = "encode"
INDEX_NAME = "question_index.json"
INDEX_DIRNAME = "question_index"
MANIFEST_NAME = "manifest.json"
LEGACY_SLUG = "legacy"
RECEIPTS_NAME = "receipts.jsonl"
QUESTIONNAIRE_TYPE = "questionnaire"

# The consent's token estimate. Both numbers are invented scale numbers,
# not measurements: one page sent as a PDF costs on the order of a few
# thousand input tokens, and each call pays the instruction and the
# schema once more. The consent text says the number is a scale.
PAGE_TOKENS_ESTIMATE = 3000
CALL_TOKENS_ESTIMATE = 3000

SYSTEM_SENTENCE = (
    "You read pages of one survey questionnaire, each attached as a "
    "one-page PDF, and return exactly one JSON object that matches the "
    "given schema, encoding every question printed on the pages you "
    "were given and nothing else.")

CONSENT_ACTION = "encode the questionnaire"


# ---------------------------------------------------------------------------
# the shared modules of the other steps
# ---------------------------------------------------------------------------


def _on_path(folder: str) -> None:
    path = str(CODES / folder)
    if path not in sys.path:
        sys.path.insert(0, path)


def _ui():
    _on_path("readiness")
    import ui  # noqa: PLC0415

    return ui


def _durable(text: str) -> str:
    """``text`` with a live drive alias shown as the durable folder.

    Same rule as the other steps: a file and a screen line outlive the
    alias, so both name the durable folder. With no live alias the text
    comes back unchanged.
    """
    _on_path("readiness")
    try:
        from short_paths import durable_text  # noqa: PLC0415
    except ImportError:
        return text
    return durable_text(text)


# ---------------------------------------------------------------------------
# the prompt, the schema and the answer contract
# ---------------------------------------------------------------------------


def load_prompt() -> str:
    """The prompt text. ``{{OUTPUT_SCHEMA}}`` and ``{{FILE_CONTEXT}}``
    stay in it: the adapter fills those two."""
    return PROMPT_PATH.read_text(encoding="utf-8")


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def source_fingerprint(document: Path | str) -> dict[str, Any]:
    """The exact source and encoding contract that a saved index describes."""
    digest = hashlib.sha256()
    with Path(document).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "document_sha256": digest.hexdigest(),
        "schema_sha256": hashlib.sha256(SCHEMA_PATH.read_bytes()).hexdigest(),
        "prompt_sha256": hashlib.sha256(
            (SYSTEM_SENTENCE + "\n" + load_prompt()).encode("utf-8")).hexdigest(),
        "encoder_version": ENCODER_VERSION,
    }


ANSWER_SCHEMA = load_schema()

_ENTRY_REQUIRED = ("id", "block", "number", "page", "text", "options",
                   "universe", "goto", "source", "sure", "continues_from")
_ENTRY_OPTIONAL = ("text_orig", "universe_orig")
_OPTION_REQUIRED = ("code", "label")
_OPTION_OPTIONAL = ("label_orig", "goto")

# The write order of an entry's fields, so two runs write the same file.
_ENTRY_ORDER = ("id", "block", "number", "page", "text", "text_orig",
                "options", "universe", "universe_orig", "goto", "source",
                "sure", "continues_from")
_OPTION_ORDER = ("code", "label", "label_orig", "goto")


def _text_or_null(item: dict, field: str, where: str) -> None:
    value = item.get(field)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{where}: {field} must be a string or null")


def validate_entry(item: Any) -> None:
    """Raise ValueError when one entry does not fit the schema."""
    if not isinstance(item, dict):
        raise ValueError("each entry must be an object")
    where = f"entry {item.get('id')!r}"
    unknown = set(item) - set(_ENTRY_REQUIRED) - set(_ENTRY_OPTIONAL)
    if unknown:
        raise ValueError(f"{where}: unknown fields {sorted(unknown)}")
    missing = [key for key in _ENTRY_REQUIRED if key not in item]
    if missing:
        raise ValueError(f"{where}: missing fields {missing}")
    for field in ("id", "text"):
        value = item.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{where}: {field} must be a non-empty string")
    page = item.get("page")
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError(f"{where}: page must be an integer of 1 or more")
    if item.get("source") != SOURCE:
        raise ValueError(f'{where}: source must be exactly "{SOURCE}"')
    if not isinstance(item.get("sure"), bool):
        raise ValueError(f"{where}: sure must be true or false")
    for field in ("block", "number", "universe", "goto", "continues_from",
                  "text_orig", "universe_orig"):
        _text_or_null(item, field, where)
    options = item.get("options")
    if not isinstance(options, list):
        raise ValueError(f"{where}: options must be a list")
    for option in options:
        if not isinstance(option, dict):
            raise ValueError(f"{where}: each option must be an object")
        unknown = set(option) - set(_OPTION_REQUIRED) - set(_OPTION_OPTIONAL)
        if unknown:
            raise ValueError(f"{where}: unknown option fields "
                             f"{sorted(unknown)}")
        if not isinstance(option.get("code"), str):
            raise ValueError(f"{where}: an option code must be a string")
        label = option.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"{where}: an option label must be a "
                             "non-empty string")
        for field in _OPTION_OPTIONAL:
            _text_or_null(option, field, where)


def validate_answer(obj: Any) -> None:
    """Raise ValueError when one call's answer does not fit the contract."""
    if not isinstance(obj, dict) or set(obj) != {"language", "entries"}:
        raise ValueError("expected exactly two keys: language and entries")
    language = obj.get("language")
    if not isinstance(language, str) or not language.strip():
        raise ValueError("language must be a non-empty string")
    if not isinstance(obj["entries"], list):
        raise ValueError("entries must be a list")
    for item in obj["entries"]:
        validate_entry(item)


class QuestionContracts:
    """The two contract hooks the adapter stack reads, nothing more."""

    raw = {"ai_classifier_schema": ANSWER_SCHEMA}

    @staticmethod
    def validate_classifier_output(obj: Any) -> None:
        validate_answer(obj)


# ---------------------------------------------------------------------------
# the pages: split with pypdf, sent as one-page PDFs
# ---------------------------------------------------------------------------


def page_count(document: Path | str) -> int:
    from pypdf import PdfReader  # noqa: PLC0415

    return len(PdfReader(str(document)).pages)


def page_parts(reader: Any, pages: list[int]) -> list[dict[str, Any]]:
    """One part per page: a one-page PDF, split with pypdf.

    This is the only input mode. A page with a text layer is still sent
    as the page, because the text layer of a boxed form scrambles the
    reading order. No text is extracted anywhere in this step.
    """
    from pypdf import PdfWriter  # noqa: PLC0415

    parts = []
    for number in pages:
        writer = PdfWriter()
        writer.add_page(reader.pages[number - 1])
        buffer = io.BytesIO()
        writer.write(buffer)
        data = buffer.getvalue()
        parts.append({
            "page": int(number),
            "media_type": "application/pdf",
            "label": f"page {number}",
            "base64": base64.b64encode(data).decode("ascii"),
            "bytes": len(data),
        })
    return parts


def batches(pages: list[int], per_call: int = PAGES_PER_CALL) -> list[list[int]]:
    per_call = max(1, int(per_call))
    return [list(pages[i:i + per_call])
            for i in range(0, len(pages), per_call)]


def build_packet(survey_id: str, document_name: str,
                 parts: list[dict[str, Any]], total_pages: int
                 ) -> dict[str, Any]:
    """One call's packet: the pages of one batch, as one-page PDFs."""
    pages = [part["page"] for part in parts]
    return {
        "current_file_name": document_name,
        "extension": Path(document_name).suffix,
        "payload_kind": KIND_PAGES,
        "survey_identifier": survey_id,
        "survey_identifier_determined": True,
        "total_pages": total_pages,
        "page_selection": pages,
        "notes": ["each attached file is one page of the questionnaire, "
                  "as a one-page PDF; its filename gives the page number"],
        "pages": parts,
        "buildable": True,
    }


# ---------------------------------------------------------------------------
# the model backend (doc-review's adapter stack)
# ---------------------------------------------------------------------------

_ADAPTER_CLASS = None


def gateway_adapter_class():
    """The gateway adapter subclass that sends page packets.

    Built on first use, so the tests, which inject a fake, never import
    the SDK. The subclass changes two things only: a ``pages`` packet
    becomes one input_file part per page, and the instructions carry
    this step's system sentence. Everything else, the prompt rendering,
    the repair and transient loops and the schema gate, is inherited.
    """
    global _ADAPTER_CLASS
    if _ADAPTER_CLASS is not None:
        return _ADAPTER_CLASS
    _on_path("docreview")
    import gateway_adapter  # noqa: PLC0415
    from model_adapter import ModelCallError  # noqa: PLC0415

    class GatewayQuestionAdapter(gateway_adapter.GatewayAdapter):
        def build_document_input(self, packet: Any) -> list[dict[str, Any]]:
            if not (isinstance(packet, dict)
                    and packet.get("payload_kind") == KIND_PAGES):
                return super().build_document_input(packet)
            parts: list[dict[str, Any]] = []
            for page in packet.get("pages") or []:
                data = page.get("base64", "")
                if not data:
                    raise ModelCallError(
                        f"page {page.get('page')} carries no document "
                        "bytes; refusing to call the gateway")
                media = page.get("media_type", "application/pdf")
                parts.append({
                    "type": "input_file",
                    "filename": f"page_{int(page['page']):03d}.pdf",
                    "file_data": f"data:{media};base64,{data}",
                })
            if not parts:
                raise ModelCallError(
                    "the packet carries no pages; refusing to call the "
                    "gateway with nothing attached")
            return parts

        def build_request(self, packet, history=()):
            request = super().build_request(packet, history)
            request["instructions"] = SYSTEM_SENTENCE
            return request

    _ADAPTER_CLASS = GatewayQuestionAdapter
    return _ADAPTER_CLASS


def build_adapter(provider: str = "wb_gateway"):
    """A live adapter on the World Bank gateway, the only model route.

    Any other provider name raises ValueError before anything is built.
    Imports are deferred so the tests, which inject a fake, never touch
    the SDK or the gateway.
    """
    if provider != "wb_gateway":
        raise ValueError(f"unknown provider: {provider!r}. The only model "
                         "route is the World Bank gateway (wb_gateway).")
    import dataclasses  # noqa: PLC0415

    _on_path("docreview")
    import classifier_config  # noqa: PLC0415
    import model_adapter  # noqa: PLC0415

    _on_path("readiness")
    import gld_settings  # noqa: PLC0415

    config = dataclasses.replace(classifier_config.default_config(),
                                 mode="live")
    config = dataclasses.replace(
        config,
        model=dataclasses.replace(
            config.model, provider="wb_gateway",
            id=gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol")))
    budget = model_adapter.CallBudget(config.cost.max_total_model_calls)
    cls = gateway_adapter_class()
    return cls(config, QuestionContracts(), prompt_text=load_prompt(),
               budget=budget)


# ---------------------------------------------------------------------------
# stitching and duplicates, in code
# ---------------------------------------------------------------------------


def stitch(entries: list[dict[str, Any]]
           ) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """Merge each continuation into the entry it continues.

    An entry whose ``continues_from`` names the PREVIOUS entry merges
    into it: the text is appended, the options are appended, the earlier
    page number is kept, and sure is true only when both parts are sure.
    ``text_orig`` is appended the same way as ``text``. A field the
    first part left null (universe, universe_orig, goto) takes the
    continuation's value, so a skip printed after the page break is not
    lost. A ``continues_from`` that names anything else is kept as it
    came, unmerged.
    """
    stitched: list[dict[str, Any]] = []
    merges: list[tuple[str, str]] = []
    for entry in entries:
        previous = stitched[-1] if stitched else None
        target = entry.get("continues_from")
        if previous is not None and target and target == previous["id"]:
            previous["text"] = " ".join(
                part for part in (previous.get("text"), entry.get("text"))
                if part)
            orig = [part for part in (previous.get("text_orig"),
                                      entry.get("text_orig")) if part]
            if orig:
                previous["text_orig"] = " ".join(orig)
            previous["options"] = (list(previous.get("options") or [])
                                   + list(entry.get("options") or []))
            previous["sure"] = bool(previous.get("sure")) and \
                bool(entry.get("sure"))
            for field in ("universe", "universe_orig", "goto"):
                if not previous.get(field) and entry.get(field):
                    previous[field] = entry[field]
            merges.append((previous["id"], entry["id"]))
            continue
        stitched.append(dict(entry))
    return stitched, merges


def drop_duplicate_ids(entries: list[dict[str, Any]]
                       ) -> tuple[list[dict[str, Any]],
                                  list[tuple[dict[str, Any], dict[str, Any]]]]:
    """Keep the first entry of every id. Returns (kept, dropped pairs).

    Overlapping calls can answer one entry twice, a resumed run most of
    all. The first answer is kept, and each dropped one is recorded in
    the receipts by the caller.
    """
    kept: list[dict[str, Any]] = []
    first: dict[str, dict[str, Any]] = {}
    dropped: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for entry in entries:
        key = entry["id"]
        if key in first:
            dropped.append((first[key], entry))
            continue
        first[key] = entry
        kept.append(entry)
    return kept, dropped


def header_language(languages: list[str | None]) -> str | None:
    """The document's language: the one answer, or "multi"."""
    unique = list(dict.fromkeys(l for l in languages if l))
    if not unique:
        return None
    if len(unique) == 1:
        return unique[0]
    return "multi"


def canonical_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """The entry with its fields in one order and null _orig fields
    dropped, so two runs write the same file."""
    out: dict[str, Any] = {}
    for field in _ENTRY_ORDER:
        if field in ("text_orig", "universe_orig") and not entry.get(field):
            continue
        if field == "options":
            out["options"] = [
                {key: option[key] for key in _OPTION_ORDER
                 if option.get(key) is not None}
                for option in entry.get("options") or []]
            continue
        if field in entry:
            out[field] = entry[field]
    return out


# ---------------------------------------------------------------------------
# the folders, the saved index and the receipts
# ---------------------------------------------------------------------------


def harmonization_folder(survey: Path | str) -> Path:
    """<Work>/harmonization of the survey, by the prep_paths convention.
    Nothing is created here."""
    _on_path("readiness")
    import prep_paths  # noqa: PLC0415

    return prep_paths.work_folder(survey) / HARMONIZATION_DIRNAME


# ---------------------------------------------------------------------------
# one index per document: slugs, the manifest and the loader
# ---------------------------------------------------------------------------


def slugify(name: str) -> str:
    """The document slug: the file name in lowercase, alnum and hyphen
    only. Runs of other characters become one hyphen."""
    stem = Path(str(name or "")).stem.casefold()
    parts: list[str] = []
    word = ""
    for char in stem:
        if char.isalnum() and char.isascii():
            word += char
        elif word:
            parts.append(word)
            word = ""
    if word:
        parts.append(word)
    return "-".join(parts)


def _out_dir(where: Path | str) -> Path:
    """The harmonization out folder that ``where`` names.

    ``where`` may be the survey folder, the harmonization folder, the
    question_index folder, or the legacy question_index.json path. The
    loaders accept all four, so every reader can hand over what it has.
    """
    where = Path(where)
    if where.name == INDEX_DIRNAME and where.suffix == "":
        return where.parent
    if where.suffix == ".json":
        return where.parent
    if where.name == HARMONIZATION_DIRNAME:
        return where
    if (where / INDEX_DIRNAME).is_dir() or (where / INDEX_NAME).is_file():
        return where
    return harmonization_folder(where)


def index_folder(where: Path | str) -> Path:
    return _out_dir(where) / INDEX_DIRNAME


def index_files(where: Path | str) -> dict[str, Path]:
    """Every saved index file, as {slug: path}. Reads only.

    The new layout's slug files come first. A legacy single
    question_index.json still at the old path is included under its
    derived slug, so a reader works on both layouts.
    """
    out_dir = _out_dir(where)
    found: dict[str, Path] = {}
    folder = out_dir / INDEX_DIRNAME
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            if path.name == MANIFEST_NAME:
                continue
            found[path.stem] = path
    legacy = out_dir / INDEX_NAME
    if legacy.is_file():
        index = load_index(legacy)
        slug = slugify(Path(str((index or {}).get("document")
                                or "")).name) or LEGACY_SLUG
        if slug not in found:
            found[slug] = legacy
    return found


def load_indexes(where: Path | str) -> dict[str, dict[str, Any]]:
    """Every saved index, as {slug: index}. The one loader every reader
    goes through. A damaged file is left out, the same as load_index."""
    held: dict[str, dict[str, Any]] = {}
    for slug, path in index_files(where).items():
        index = load_index(path)
        if index is not None:
            held[slug] = index
    return held


def slug_for(out_dir: Path, document: Path) -> str:
    """The slug this document encodes into.

    An existing index for the same document reuses its slug: the same
    bytes first (a moved copy is the same source), the same file name
    second. A different document whose name slugs the same gets -2, -3.
    """
    digest = hashlib.sha256()
    with Path(document).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    sha = digest.hexdigest()
    existing = load_indexes(out_dir)
    for slug, index in existing.items():
        if (index.get("source_fingerprint") or {}).get("document_sha256") \
                == sha:
            return slug
    # The same file path with changed bytes is the same document, and
    # its stale index must answer, not a fresh slug. A different path
    # whose name slugs the same is a different document and gets -2.
    for slug, index in existing.items():
        recorded = str(index.get("document") or "")
        if recorded and Path(recorded) == Path(document):
            return slug
    base = slugify(Path(document).name) or LEGACY_SLUG
    slug = base
    count = 1
    while slug in existing:
        count += 1
        slug = f"{base}-{count}"
    return slug


def update_manifest(where: Path | str) -> Path:
    """Rebuild manifest.json from the slug files and return its path."""
    out_dir = _out_dir(where)
    documents = []
    folder = out_dir / INDEX_DIRNAME
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            if path.name == MANIFEST_NAME:
                continue
            index = load_index(path)
            if index is None:
                continue
            documents.append({
                "slug": path.stem,
                "source": str(index.get("document") or ""),
                "pages": index.get("pages"),
                "encoded_utc": index.get("encoded_on"),
                "entries": len(index.get("entries") or []),
            })
    manifest_path = folder / MANIFEST_NAME
    write_index({"documents": documents}, manifest_path)
    return manifest_path


def migrate_legacy(where: Path | str) -> str | None:
    """Move a legacy single question_index.json into the new layout.

    The file moves to question_index/<slug>.json, the slug comes from
    its recorded source (or "legacy"), and the manifest is written.
    Nothing is deleted. Returns the slug, or None when there is no
    legacy file to move.
    """
    out_dir = _out_dir(where)
    legacy = out_dir / INDEX_NAME
    if not legacy.is_file():
        return None
    index = load_index(legacy)
    slug = slugify(Path(str((index or {}).get("document")
                            or "")).name) or LEGACY_SLUG
    target = out_dir / INDEX_DIRNAME / f"{slug}.json"
    if target.is_file():
        # Both layouts hold this document. Keep the slug file, which the
        # loader prefers, and leave the legacy file alone.
        update_manifest(out_dir)
        return slug
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(legacy, target)
    update_manifest(out_dir)
    return slug


def combined_view(indexes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """One reading over every encoded document.

    ``entries`` concatenates the documents' entries, ``documents``
    lists each document (slug, name, pages, entries), ``indexes``
    carries the per-document indexes for a page read, and ``document``
    joins the names for a one-line display.
    """
    entries: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    surveys: list[str | None] = []
    languages: list[str | None] = []
    for slug in sorted(indexes):
        index = indexes[slug]
        entries.extend(index.get("entries") or [])
        documents.append({
            "slug": slug,
            "document": Path(str(index.get("document") or "")).name,
            "pages": index.get("pages"),
            "entries": len(index.get("entries") or []),
        })
        surveys.append(index.get("survey"))
        languages.append(index.get("language"))
    return {
        "survey": next((s for s in surveys if s), None),
        "document": ", ".join(d["document"] for d in documents),
        "language": header_language(languages),
        "entries": entries,
        "documents": documents,
        "indexes": dict(indexes),
    }


def pick_index(indexes: dict[str, dict[str, Any]],
               slug: str | None = None) -> tuple[str, dict[str, Any]]:
    """One document's (slug, index) out of the encoded set.

    With a slug, that document answers, and an unknown slug raises
    ValueError with the known slugs named. Without a slug, the one
    encoded document answers, and several documents raise ValueError,
    because a guess would read the wrong questionnaire.
    """
    if not indexes:
        raise ValueError("no questionnaire index is encoded")
    if slug:
        if slug not in indexes:
            raise ValueError(
                f"the document {slug} is not encoded; the encoded "
                f"documents are {', '.join(sorted(indexes))}")
        return slug, indexes[slug]
    if len(indexes) == 1:
        return next(iter(indexes.items()))
    raise ValueError(
        f"{len(indexes)} questionnaires are encoded "
        f"({', '.join(sorted(indexes))}); name the document")


def encoded_state(survey_dir: Path | str) -> dict[str, list[str]]:
    """What is filed, what is encoded, and what is still pending.

    ``filed`` holds the names doc-review filed as questionnaires,
    ``encoded`` the slugs with a complete index, and ``pending`` the
    filed names with no complete index. An index with unread pages
    counts as pending, because a partial index cannot serve coding.
    """
    survey = Path(survey_dir)
    filed = questionnaire_candidates(survey) or []
    indexes = load_indexes(survey)
    complete = {slug: index for slug, index in indexes.items()
                if not index.get("unread_pages")}
    by_name = {Path(str(index.get("document") or "")).name: slug
               for slug, index in complete.items()}
    pending = [path.name for path in filed
               if path.name not in by_name
               and slugify(path.name) not in complete]
    return {"filed": [path.name for path in filed],
            "encoded": sorted(complete),
            "pending": pending}


def load_index(path: Path) -> dict[str, Any] | None:
    """The saved index, or None. A damaged file is None too: it cannot
    say which pages are unread, so a rerun starts from page one, and
    the receipts keep the raw answers as the money trail."""
    if not Path(path).is_file():
        return None
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def write_index(index: dict[str, Any], path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # A killed process must leave either the previous checkpoint or the new
    # checkpoint, never a truncated JSON file that would repay earlier pages.
    descriptor, name = tempfile.mkstemp(prefix=".question-index-", suffix=".tmp",
                                       dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(_durable(json.dumps(index, indent=2, default=str)))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def write_receipt(path: Path, record: dict[str, Any]) -> None:
    """One line in encode/receipts.jsonl. A receipt problem must never
    lose a paid answer, so nothing here raises."""
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = _durable(json.dumps(record, sort_keys=True, default=str))
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pages_text(pages: list[int]) -> str:
    return ", ".join(str(page) for page in pages)


# ---------------------------------------------------------------------------
# the encoding step
# ---------------------------------------------------------------------------


def encode(survey_id: str, document: Path, out_dir: Path, adapter: Any, *,
           pages: list[int], total: int,
           prior: dict[str, Any] | None = None,
           per_call: int = PAGES_PER_CALL,
           index_path: Path | None = None) -> dict[str, Any]:
    """Send the unread pages, batch by batch, and save the index.

    ``pages`` are the pages still to read; a fresh run passes them all.
    ``prior`` is the saved partial index a rerun continues from. The
    index is saved on every outcome, complete or stopped, so no paid
    answer is ever lost.
    """
    from pypdf import PdfReader  # noqa: PLC0415

    out_dir = Path(out_dir)
    if index_path is None:
        index_path = (out_dir / INDEX_DIRNAME
                      / f"{slug_for(out_dir, document)}.json")
    index_path = Path(index_path)
    receipts_path = out_dir / ENCODE_DIRNAME / RECEIPTS_NAME
    fingerprint = source_fingerprint(document)
    if prior is not None and prior.get("source_fingerprint") != fingerprint:
        raise ValueError("the questionnaire index is stale; explicitly replace it before encoding")
    reader = PdfReader(str(document))

    prior_entries = list((prior or {}).get("source_entries")
                         or (prior or {}).get("entries") or [])
    languages: list[str | None] = [(prior or {}).get("language")]
    new_entries: list[dict[str, Any]] = []
    read: list[int] = []
    sentence = ""

    def checkpoint():
        unread = [page for page in pages if page not in set(read)]
        combined = prior_entries + new_entries
        kept, duplicates = drop_duplicate_ids(combined)
        entries, merges = stitch(kept)
        question_pages = {entry["id"]: [int(entry["page"])] for entry in kept}
        for target, continuation in merges:
            question_pages[target] = sorted(set(question_pages[target])
                                            | set(question_pages.pop(continuation)))
        index = {
            "survey": survey_id, "document": _durable(str(document)),
            "source_fingerprint": fingerprint,
            "language": header_language(languages), "pages": total,
            "encoded_on": _now(), "schema": SCHEMA_VERSION,
            "entries": [canonical_entry(entry) for entry in entries],
            "source_entries": [canonical_entry(entry) for entry in combined],
            "question_pages": question_pages,
            "unread_pages": unread,
            "doubtful": sum(1 for entry in entries if not entry.get("sure")),
        }
        write_index(index, index_path)
        return index, duplicates

    checkpoint()

    for call_number, batch in enumerate(batches(pages, per_call), 1):
        parts = page_parts(reader, batch)
        packet = build_packet(survey_id, document.name, parts, total)
        record: dict[str, Any] = {
            "when": _now(),
            "call": call_number,
            "pages_sent": list(batch),
            "mode": MODE,
            "source_fingerprint": fingerprint,
            "request_bytes": sum(part["bytes"] for part in parts),
        }
        try:
            outcome = adapter.classify(packet)
        except Exception as exc:  # noqa: BLE001 - transport, refusal, the cap
            record["error"] = f"{type(exc).__name__}: {exc}"
            write_receipt(receipts_path, record)
            sentence = (f"the model call for page(s) {_pages_text(batch)} "
                        f"failed after the retries: {exc}")
            break
        record["raw_answer"] = str(getattr(outcome, "raw_text", "") or "")
        record["retries"] = int(getattr(outcome, "repair_rounds", 0) or 0)
        record["valid"] = bool(outcome.valid)
        record["errors"] = [str(e) for e in getattr(outcome, "errors", ())]
        write_receipt(receipts_path, record)
        if not outcome.valid:
            sentence = (f"the answer for page(s) {_pages_text(batch)} did "
                        "not fit the schema after the retries")
            break
        obj = outcome.obj
        try:
            # The adapter validated already; this re-check is the guard
            # against an adapter that did not (a fake, or a future bug).
            validate_answer(obj)
        except ValueError as exc:
            sentence = (f"the answer for page(s) {_pages_text(batch)} did "
                        f"not fit the schema: {exc}")
            break
        languages.append(obj["language"])
        new_entries.extend(obj["entries"])
        read.extend(batch)
        checkpoint()

    index, duplicates = checkpoint()
    for first, second in duplicates:
        write_receipt(receipts_path, {
            "when": _now(),
            "duplicate_id": second["id"],
            "kept_page": first.get("page"),
            "dropped_page": second.get("page"),
        })
    update_manifest(out_dir)
    unread = index["unread_pages"]

    return {
        "status": "encoded" if not unread else "stopped",
        "sentence": sentence,
        "pages_read": total - len(unread),
        "pages": total,
        "entries": len(index["entries"]),
        "doubtful": index["doubtful"],
        "unread_pages": unread,
        "index_path": index_path,
    }


# ---------------------------------------------------------------------------
# the document: named, offered, or asked for
# ---------------------------------------------------------------------------


def questionnaire_candidates(survey: Path) -> list[Path] | None:
    """The files doc-review's classification filed as questionnaires.

    Read from review_table.csv in the survey's readiness docreview
    folder. Returns None when that report does not exist, and a list,
    possibly empty, when it does. A row resolves through the proposed
    filename first (the file may have been filed under it) and the
    original filename second; a row whose file is gone resolves to
    nothing and is left out.
    """
    _on_path("readiness")
    import prep_paths  # noqa: PLC0415

    table = (prep_paths.work_folder(survey) / prep_paths.READINESS_DIRNAME
             / "docreview" / "review_table.csv")
    if not table.is_file():
        return None
    survey = Path(survey)
    found: list[Path] = []
    try:
        with open(table, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return None
    for row in rows:
        if str(row.get("type") or "").strip() != QUESTIONNAIRE_TYPE:
            continue
        for field in ("proposed_filename", "original_filename"):
            name = str(row.get(field) or "").strip()
            if not name:
                continue
            hits = sorted(survey.rglob(name))
            if hits:
                if hits[0] not in found:
                    found.append(hits[0])
                break
    return found


def choose_document(candidates: list[Path] | None, ask,
                    encoded: set[str] | None = None) -> Path | None:
    """Offer the candidates and read the choice. Never guess silently.

    With candidates, the person types a number or a path. With none,
    the person types a path. An empty answer chooses nothing. A
    candidate that already has an index shows "(encoded)" after its
    name; ``encoded`` holds those names.
    """
    if candidates:
        print("doc-review's classification filed these as questionnaires:")
        for position, path in enumerate(candidates, 1):
            mark = " (encoded)" if path.name in (encoded or set()) else ""
            print(f"  {position}. {path.name}{mark}")
        prompt = "  Type the number, or the path of a different document: "
    else:
        prompt = "  Type the path of the questionnaire PDF: "
    try:
        answer = str(ask(prompt) or "").strip()
    except EOFError:
        answer = ""
    if not answer:
        return None
    if candidates and answer.isdigit():
        position = int(answer)
        if 1 <= position <= len(candidates):
            return candidates[position - 1]
        return None
    return Path(answer)


# ---------------------------------------------------------------------------
# the consent
# ---------------------------------------------------------------------------


def consent_lines(document: Path, pages_count: int, total: int, calls: int,
                  per_call: int, backend: str,
                  resumed: bool = False,
                  output_path: Path | None = None) -> list[str]:
    """What the person reads before the step spends anything."""
    tokens = calls * CALL_TOKENS_ESTIMATE + pages_count * PAGE_TOKENS_ESTIMATE
    if resumed:
        page_line = (f"  Pages: {pages_count} unread of {total}, sent in "
                     f"{calls} call(s) of at most {per_call} page(s). The "
                     "saved partial index already holds the read pages, and "
                     "they are not sent again.")
    else:
        page_line = (f"  Pages: {total}, sent in {calls} call(s) of at most "
                     f"{per_call} page(s).")
    # The owner trimmed this text on 2026-09-25: the lines on how the
    # model reads the pages and on the repair calls went, and the output
    # line names the real file.
    output = (_durable(str(output_path)) if output_path is not None
              else "question_index/<document-slug>.json")
    return [
        "This step sends the questionnaire to the World Bank gateway, "
        "and the calls are BILLABLE.", "",
        f"  Document: {document.name}",
        page_line,
        f"  Estimated tokens: about {tokens:,}. The number is a scale, "
        "not a bill.", "",
        f"  The output is saved at: {output}",
    ]


# The start line of the encoding, in cyan on a terminal. Cyan is the
# structure color of the approved theme, so the line reads as a step
# heading and never as a judgment.
_CYAN = "\x1b[36m"
_RESET = "\x1b[0m"


def running_line(name: str, stream: Any = None) -> str:
    """The line that says the encoding starts now, and on which file."""
    text = f'Now running questionnaire text encoding for "{name}"...'
    stream = stream if stream is not None else sys.stdout
    if os.environ.get("GLD_PLAIN", "").strip():
        return text
    try:
        if not stream.isatty():
            return text
    except Exception:  # noqa: BLE001 - a stream without isatty stays plain
        return text
    return _CYAN + text + _RESET


def ask_consent(lines: list[str], ask=None) -> bool:
    """Show the consent box and read the typed answer."""
    ui = _ui()
    _on_path("readiness")
    from run_readiness import CONSENT_CONTRACT  # noqa: PLC0415

    ui.confirm_panel(f"billable model calls: {CONSENT_ACTION}",
                     [*lines, "", CONSENT_CONTRACT])
    try:
        answer = (ask or ui.ask)(f"  Type yes to {CONSENT_ACTION}: ")
    except EOFError:
        # A run with no keyboard, and silence is never consent.
        answer = ""
    return ui.is_yes(answer)


# ---------------------------------------------------------------------------
# the whole step
# ---------------------------------------------------------------------------


def _summary(survey_id: str, result: dict[str, Any]) -> str:
    # The owner's wording (2026-09-25): the counts first, then where the
    # file is, on its own line.
    return _durable(
        f"{survey_id}: {result['pages_read']} of {result['pages']} page(s) "
        f"read, {result['entries']} question(s), {result['doubtful']} "
        "marked unsure.\n"
        f"The questionnaire json can be found here: {result['index_path']}")


def run_step(survey_dir: Path | str, *, document: Path | str | None = None,
             encode_flag: bool | None = None, adapter: Any = None,
             ask=None, per_call: int = PAGES_PER_CALL,
             replace_index: bool = False) -> dict[str, Any]:
    """The whole step for one survey. Returns what happened.

    ``encode_flag`` carries the command line: None asks the person for
    the typed yes, True is the consent of a run with no person, and
    False refuses and makes no call. ``adapter`` and ``ask`` exist for
    the tests; the command line passes neither.
    """
    survey = Path(survey_dir)
    survey_id = survey.name
    out_dir = harmonization_folder(survey)

    if encode_flag is False:
        return {"status": "refused",
                "sentence": "--no-encode was given: no model call was made."}

    # The first run in the new layout moves a legacy single index in
    # place and writes the manifest. Nothing is deleted.
    migrate_legacy(out_dir)
    saved = load_indexes(out_dir)

    if replace_index and document is None and len(saved) > 1:
        return {"status": "needs_document", "sentence": (
            f"--replace-index needs --document: {len(saved)} question "
            "indexes exist, and only the named document is archived and "
            "re-encoded. Nothing was archived and no model call was "
            "made.")}

    # The document. Named, resumed, offered, or asked for; never guessed
    # silently.
    partial = {slug: index for slug, index in saved.items()
               if index.get("unread_pages")}
    if document is not None:
        document = Path(document)
    elif len(partial) == 1:
        # One partial index resumes; the resume is unambiguous.
        only = next(iter(partial.values()))
        document = Path(str(only.get("document") or ""))
        if not document.is_file():
            return {"status": "needs_document", "sentence": (
                "the saved partial index names "
                f"{_durable(str(document))}, which does not exist any "
                "more. Name the questionnaire with --document.")}
    else:
        candidates = questionnaire_candidates(survey)
        encoded_names = {Path(str(index.get("document") or "")).name
                         for index in saved.values()}
        if not candidates and len(saved) == 1:
            # One complete index and no doc-review record: the rerun
            # reuses it, as before.
            only = next(iter(saved.values()))
            document = Path(str(only.get("document") or ""))
            if not document.is_file():
                return {"status": "needs_document", "sentence": (
                    "the saved index names "
                    f"{_durable(str(document))}, which does not exist "
                    "any more. Name the questionnaire with --document.")}
        elif encode_flag is None:
            document = choose_document(candidates, ask or _ui().ask,
                                       encoded=encoded_names)
            if document is None:
                return {"status": "needs_document", "sentence": (
                    "no document was chosen, and no model call was made.")}
        elif candidates and len(candidates) == 1:
            document = candidates[0]
        elif candidates:
            pending = [path for path in candidates
                       if path.name not in encoded_names]
            if len(pending) == 1:
                # Every other filed questionnaire is encoded, so the
                # one pending document is not a guess.
                document = pending[0]
            else:
                names = ", ".join(
                    path.name + (" (encoded)" if path.name in encoded_names
                                 else "")
                    for path in candidates)
                return {"status": "needs_document", "sentence": (
                    f"doc-review filed {len(candidates)} questionnaires "
                    f"({names}). Name one with --document; nothing was "
                    "guessed and no model call was made.")}
        else:
            return {"status": "needs_document", "sentence": (
                "no questionnaire is on record for this survey. Name one "
                "with --document; no model call was made.")}

    if not document.is_file():
        return {"status": "bad_document", "sentence": (
            f"{_durable(str(document))} does not exist. "
            "No model call was made.")}
    if document.suffix.lower() != ".pdf":
        return {"status": "bad_document", "sentence": (
            f"{document.name} is not a PDF. This step splits a PDF with "
            "pypdf and sends its pages; convert the document first. "
            "No model call was made.")}
    slug = slug_for(out_dir, document)
    index_path = out_dir / INDEX_DIRNAME / f"{slug}.json"
    prior = load_index(index_path)
    fingerprint = source_fingerprint(document)
    if prior is not None and prior.get("source_fingerprint") != fingerprint \
            and not replace_index:
        return {"status": "stale_index", "index_path": index_path,
                "sentence": (
                    "The saved questionnaire index does not match the PDF, "
                    "encoder prompt, or schema. Run with --replace-index "
                    "to archive it and encode the current document. "
                    "No model call was made.")}
    if prior is not None and not prior.get("unread_pages") and not replace_index:
        if prior.get("document") != _durable(str(document)):
            # A moved but byte-identical PDF is still the same source. Keep
            # later page retrieval pointed at the verified, available copy.
            prior["document"] = _durable(str(document))
            write_index(prior, index_path)
            update_manifest(out_dir)
        entries = len(prior.get("entries") or [])
        summary = _durable(
            f"{survey_id}: already encoded, {prior.get('pages')} page(s), "
            f"{entries} question(s), {prior.get('doubtful')} marked unsure. "
            "The PDF matches the saved encoding, so nothing was sent.\n"
            f"The questionnaire json can be found here: {index_path}")
        return {"status": "already_encoded", "summary": summary,
                "index_path": index_path}
    replaced = prior if replace_index else None
    if replace_index:
        prior = None

    total = page_count(document)
    pages = [int(page) for page in (prior or {}).get("unread_pages") or []]
    resumed = bool(pages)
    if not pages:
        pages = list(range(1, total + 1))
    calls = len(batches(pages, per_call))

    lines = consent_lines(document, len(pages), total, calls, per_call,
                          backend="wb_gateway", resumed=resumed,
                          output_path=index_path)
    if encode_flag is None:
        if not ask_consent(lines, ask):
            return {"status": "declined", "consent": lines, "sentence":
                    "not confirmed. No model call was made."}
    else:
        for line in lines:
            print("   " + line)
    print(running_line(document.name))

    if adapter is None:
        adapter = build_adapter()
    if replaced is not None:
        content = json.dumps(replaced, sort_keys=True, default=str).encode("utf-8")
        old_id = hashlib.sha256(content).hexdigest()[:16]
        write_index(replaced, out_dir / ENCODE_DIRNAME / "history"
                    / f"question-index-{slug}-{old_id}.json")
    result = encode(survey_id, document, out_dir, adapter, pages=pages,
                    total=total, prior=prior, per_call=per_call,
                    index_path=index_path)
    result["consent"] = lines
    result["document"] = _durable(str(document))
    result["summary"] = _summary(survey_id, result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder whose questionnaire is "
                             "encoded")
    parser.add_argument("--document", type=Path, default=None,
                        help="the questionnaire PDF; without it, the "
                             "candidates doc-review filed are offered")
    parser.add_argument("--replace-index", action="store_true",
                        help="archive the named document's saved index and "
                             "encode the current PDF again")
    parser.add_argument("--state", action="store_true",
                        help="print, per filed questionnaire, whether its "
                             "index exists; no model call is made")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--encode", dest="encode", action="store_true",
                       default=None,
                       help="the consent for a run with no person; the "
                            "calls are billable")
    group.add_argument("--no-encode", dest="encode", action="store_false",
                       help="refuse and exit; no model call is made")
    args = parser.parse_args()

    if args.state:
        state = encoded_state(args.survey_dir)
        for name in state["filed"]:
            word = "pending" if name in state["pending"] else "encoded"
            print(f"  {name}: {word}")
        if not state["filed"]:
            print("  doc-review filed no questionnaires for this survey.")
        if state["pending"]:
            print(f"not ready: {len(state['pending'])} filed "
                  "questionnaires have no index")
            sys.exit(1)
        sys.exit(0)

    # Before anything is offered or asked: without the team name the
    # gateway cannot be reached, and there is no other route.
    if args.encode is not False:
        _on_path("readiness")
        import wb_auth  # noqa: PLC0415

        if not wb_auth.team_name():
            sys.exit(wb_auth.NO_TEAM_SENTENCE)

    result = run_step(args.survey_dir, document=args.document,
                      encode_flag=args.encode, replace_index=args.replace_index)
    if result.get("summary"):
        print(result["summary"])
    if result.get("sentence"):
        print(result["sentence"])
    if result.get("status") in ("stopped", "bad_document", "needs_document", "stale_index"):
        sys.exit(1)


if __name__ == "__main__":
    main()
