"""Step 2.2c - Document handover.

Builds the per-document content packet that is put in front of the multimodal
classifier. This module does the MECHANICS of getting a document to the model:

  * a PDF is handed over as a NATIVE document block (base64 of the PDF bytes,
    media_type application/pdf). No page rendering, no OCR - the model reads the
    document, scans included.
  * a PDF longer than the page budget is cut down to a deterministic
    first-N-plus-last-page subset with pypdf, in memory, and that subset is sent.
  * the office formats the taxonomy expects
    (.xlsx/.xlsm/.xls/.csv/.txt/.dcf/.docx)
    are converted to a small text payload: sheet names and first rows, or the
    document's paragraphs. This is the only leftover of the old extraction
    pipeline; it is not a full extractor.
  * the formats that doc_readers.py reads (readability.READER_EXTENSIONS:
    .xml, .tsv, .md, .html, .htm, .asc, .rtf, .odt, .pptx, .json, .yaml,
    .yml, .do, .ado, .dct, .sps, .sas) are sent as located text. Each piece
    of text starts with its place in the file, such as an XML path, a slide
    number or a row and column, so the model can cite that place. The same
    text_max_chars limit applies, and a .tsv also keeps the sheet row and
    column limits.

It does NOT build a prompt, does NOT know a model id, and does NOT call anything
over the network. Ever.

Two rules shape every function here:

  * DETERMINISTIC. Fixed page order, fixed truncation, no timestamps, no
    randomness. Two builds of the same file produce the same packet digest.
  * NEVER RAISE ON A BAD FILE. A file that cannot be handed over comes back as a
    packet with ``buildable=False`` and a reason, so the caller can record it and
    route it to a human instead of paying for a model call on empty content.

Fields that are for the audit and for deterministic checks only - ``file_path``,
``file_hash``, ``folder_year`` - are carried in the packet but must NOT be shown
to the model. ``folder_year`` in particular exists so deterministic code can
compare the folder's year against the year the MODEL reads off the document
itself (schema field ``document_year_stated``); showing it as a labelled folder
year would hand it the answer and blunt the check. ``model_context()`` returns
exactly the fields that are safe to show.

Withholding it is a guard, not the guarantee. The model IS shown the survey
identifier (the schema requires it echoed back), and "GEO_2024_LFS" contains the
year in plain sight. What actually keeps the check honest is the instruction in
``classifier_prompt.txt`` - never take the year from the survey identifier or the
folder context, report only a year the document states about itself - and the
schema description that says the same thing. Withholding the labelled field
removes the easy way to be wrong; the prompt is what removes the rest.
"""
from __future__ import annotations

import base64
import dataclasses
import hashlib
import io
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from readability import (
    PDF_EXTENSIONS,
    LEGACY_SHEET_EXTENSIONS,
    READER_EXTENSIONS,
    SCAN_MAX_BYTES,
    SHEET_EXTENSIONS,
    TEXT_EXTENSIONS,
    WORD_EXTENSIONS,
    read_text_bytes,
)


logger = logging.getLogger(__name__)
logging.getLogger("pypdf").setLevel(logging.ERROR)


PDF_MEDIA_TYPE = "application/pdf"
TEXT_MEDIA_TYPE = "text/plain"

# Payload kinds. "document" is a native document block; "text" is converted
# text; "none" means nothing was attached (an unbuildable or minimal packet).
KIND_DOCUMENT = "document"
KIND_TEXT = "text"
KIND_NONE = "none"

# The only packet fields that may be shown to the model. Everything else in the
# packet is for the audit, the cache key, or a deterministic code-side check.
MODEL_CONTEXT_FIELDS = (
    "current_file_name",
    "extension",
    "readability_status",
    "survey_identifier",
    "survey_identifier_determined",
    "source_context",
)

# A survey identifier looks like CCC_YYYY_SurveyName; the year is group 1.
_SURVEY_YEAR_RE = re.compile(r"^[A-Za-z]{3}_(\d{4})_")

# Statuses that mean "there is no text layer in this file".
_NO_TEXT_LAYER = "image_scan"


class HandoverError(RuntimeError):
    """A document could not be prepared for the model.

    Raised by the internal builders and by ``select_pages``. ``build_packet``
    catches it and returns an unbuildable packet instead, so a caller looping
    over a folder never has to guard the call.

    ``notes`` carries any degradation that happened before the failure (pages
    dropped to fit a size budget, a sheet cap applied) so that work is recorded
    in the unbuildable packet rather than lost with the exception.
    """

    def __init__(self, message: str, notes: Iterable[str] = ()) -> None:
        super().__init__(message)
        self.notes: tuple[str, ...] = tuple(notes)


# ---------------------------------------------------------------------------
# policy / settings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PagePolicy:
    """How many pages of a PDF are handed over, and in what order.

    ``whole_document_max_pages``: at or below this page count the original PDF
    is sent untouched. Above it, the first ``first_n_pages`` pages are sent plus
    the last page (type signals are front-loaded; the tail catches an appendix
    or codebook). ``max_pages_hard_cap`` is the absolute ceiling and always
    keeps the last page when ``include_last_page`` is set.

    No field has a default. Every value comes from classifier_config.yaml,
    which is the single place a page parameter is written.
    """

    first_n_pages: int
    include_last_page: bool
    whole_document_max_pages: int
    max_pages_hard_cap: int
    max_attachment_bytes: int

    def signature(self) -> str:
        """A short stable string recorded in the run attribution."""
        last = "+last" if self.include_last_page else ""
        return (
            f"first{self.first_n_pages}{last}"
            f";whole<={self.whole_document_max_pages}"
            f";cap{self.max_pages_hard_cap}"
            f";bytes{self.max_attachment_bytes}"
        )


@dataclass(frozen=True)
class ConverterSettings:
    """Caps for the small non-PDF text converter."""

    text_max_chars: int
    min_substantive_chars: int
    sheet_max_sheets: int
    sheet_max_rows: int
    sheet_max_cols: int

    def signature(self) -> str:
        return (
            f"chars{self.text_max_chars}"
            f";min{self.min_substantive_chars}"
            f";sheets{self.sheet_max_sheets}"
            f";rows{self.sheet_max_rows}"
            f";cols{self.sheet_max_cols}"
        )


_MISSING = object()


def _lookup(container: Any, name: str) -> Any:
    """Read ``name`` off an object attribute or a mapping key."""
    if container is None:
        return _MISSING
    if isinstance(container, dict):
        return container.get(name, _MISSING)
    return getattr(container, name, _MISSING)


def _require(config: Any, section: str, names: Sequence[str], kind: type) -> Any:
    """Read the first present of ``names`` from ``config.<section>``, or fail.

    The config object is owned by another module, so it is read duck-typed:
    attribute or mapping, sectioned or flat. It is not read leniently. Every
    page and converter parameter lives in classifier_config, so a missing or
    unusable key means the caller passed an incomplete config object. A silent
    fallback here would put a second copy of the number in this file, and the
    two copies would drift apart without anyone noticing.
    """
    holder = _lookup(config, section)
    for source in (holder, config):
        for name in names:
            value = _lookup(source, name)
            if value is _MISSING or value is None:
                continue
            if kind is bool:
                if not isinstance(value, bool):
                    raise HandoverError(
                        f"config {section}.{name} must be true or false, got {value!r}"
                    )
                return value
            if kind is int:
                if isinstance(value, bool) or not isinstance(value, int):
                    raise HandoverError(
                        f"config {section}.{name} must be an integer, got {value!r}"
                    )
                return value
            return value
    raise HandoverError(
        f"config is missing {section}.{names[0]}. handover reads every page and "
        "converter parameter from classifier_config and keeps no defaults of "
        "its own, so the config object must carry them all."
    )


def page_policy_from_config(config: Any) -> PagePolicy:
    """Build a PagePolicy from a classifier_config object.

    Every number comes from the config. This module keeps no defaults, so
    classifier_config.yaml is the only place a page parameter is written.

    ``pages.strategy`` is honoured, not ignored. The frozen config documents
    "all" as "sends the whole document", so "all" means every page up to the
    hard cap: first_n_pages rises to the cap and the last page is still kept
    (at the cap they are the same pages). "first_and_last" keeps the leading
    pages plus the tail.

    The config names the hard cap ``max_pages``. This module calls the same
    number ``max_pages_hard_cap``, and accepts either name.
    """
    first_n = _require(config, "pages", ("first_n_pages",), int)
    include_last = _require(config, "pages", ("include_last_page",), bool)
    strategy = _require(config, "pages", ("strategy",), str)
    whole = _require(config, "pages", ("whole_document_max_pages",), int)
    cap = _require(config, "pages", ("max_pages_hard_cap", "max_pages"), int)
    max_bytes = _require(config, "pages", ("max_attachment_bytes",), int)
    hard_cap = max(1, int(cap))
    lead_pages = max(1, int(first_n))
    if str(strategy) == "all":
        lead_pages = hard_cap
    return PagePolicy(
        first_n_pages=lead_pages,
        include_last_page=bool(include_last),
        whole_document_max_pages=max(1, int(whole)),
        max_pages_hard_cap=hard_cap,
        max_attachment_bytes=max(1, int(max_bytes)),
    )


def converter_settings_from_config(config: Any) -> ConverterSettings:
    """Build ConverterSettings from a classifier_config object.

    As with the page policy, every number comes from the config and this
    module keeps none of its own.
    """
    return ConverterSettings(
        text_max_chars=max(1, _require(config, "converter", ("text_max_chars",), int)),
        min_substantive_chars=max(
            0, _require(config, "converter", ("min_substantive_chars",), int)
        ),
        sheet_max_sheets=max(
            1, _require(config, "converter", ("sheet_max_sheets", "xlsx_max_sheets"), int)
        ),
        sheet_max_rows=max(
            1,
            _require(
                config, "converter", ("sheet_max_rows", "xlsx_max_rows_per_sheet"), int
            ),
        ),
        sheet_max_cols=max(
            1, _require(config, "converter", ("sheet_max_cols", "xlsx_max_cols"), int)
        ),
    )


# ---------------------------------------------------------------------------
# page selection (pure)
# ---------------------------------------------------------------------------


def select_pages(total_pages: int, policy: PagePolicy) -> tuple[int, ...]:
    """Choose which 1-based pages to hand over. Pure, no I/O.

    Rules, in order:
      1. ``total_pages <= 0`` -> HandoverError (readability should have caught it)
      2. ``total_pages <= whole_document_max_pages`` -> every page
      3. otherwise the first ``first_n_pages`` pages, plus the last page when
         ``include_last_page`` and it is not already in the head
      4. apply ``max_pages_hard_cap``, keeping the last page when it was chosen
      5. return sorted, deduplicated, ascending
    """
    if total_pages <= 0:
        raise HandoverError(f"invalid page count: {total_pages}")

    if total_pages <= policy.whole_document_max_pages:
        return tuple(range(1, total_pages + 1))

    selection = list(range(1, min(policy.first_n_pages, total_pages) + 1))
    if policy.include_last_page and total_pages not in selection:
        selection.append(total_pages)

    cap = max(1, policy.max_pages_hard_cap)
    if len(selection) > cap:
        if policy.include_last_page and selection[-1] == total_pages:
            selection = selection[: cap - 1] + [total_pages]
        else:
            selection = selection[:cap]

    return tuple(sorted(set(selection)))


def format_page_selection(selection: Sequence[int], total_pages: int | None) -> str:
    """A human label for a page selection: "whole document" or "pages 1-5, 40"."""
    if not selection:
        return "no pages"
    if total_pages is not None and list(selection) == list(range(1, total_pages + 1)):
        return "whole document"
    parts: list[str] = []
    start = prev = selection[0]
    for page in list(selection)[1:]:
        if page == prev + 1:
            prev = page
            continue
        parts.append(str(start) if start == prev else f"{start}-{prev}")
        start = prev = page
    parts.append(str(start) if start == prev else f"{start}-{prev}")
    return "pages " + ", ".join(parts)


def parse_folder_year(survey_identifier: str | None) -> int | None:
    """Pull the four-digit year out of a survey identifier (GEO_2024_LFS -> 2024).

    The model is asked for the DOCUMENT's own year independently; deterministic
    code compares the two and raises document_year_mismatch on a disagreement.
    This value is never shown to the model.
    """
    if not survey_identifier:
        return None
    match = _SURVEY_YEAR_RE.match(str(survey_identifier))
    if not match:
        return None
    return int(match.group(1))


# ---------------------------------------------------------------------------
# packets
# ---------------------------------------------------------------------------


def _packet(
    *,
    current_file_name: str,
    extension: str,
    readability_status: str,
    survey_identifier: str | None,
    survey_identifier_determined: bool,
    folder_context: str | None,
    folder_year: int | None,
    file_path: str | None,
    file_hash: str | None,
    file_size: int | None,
    payload_kind: str,
    content: dict[str, Any] | None,
    total_pages: int | None,
    page_selection: tuple[int, ...],
    notes: tuple[str, ...],
    buildable: bool,
    unbuildable_reason: str | None,
) -> dict[str, Any]:
    packet: dict[str, Any] = {
        "current_file_name": current_file_name,
        "extension": extension,
        "readability_status": readability_status,
        "survey_identifier": survey_identifier,
        "survey_identifier_determined": bool(survey_identifier_determined),
        # The same value under both names: intake calls it folder_context, the
        # classifier schema calls it source_context.
        "folder_context": folder_context,
        "source_context": folder_context,
        # Code-side only. Never shown to the model - see the module docstring.
        "folder_year": folder_year,
        "file_path": file_path,
        "file_hash": file_hash,
        "file_size": file_size,
        "payload_kind": payload_kind,
        "content": content,
        "total_pages": total_pages,
        "page_selection": list(page_selection),
        "notes": list(notes),
        "buildable": buildable,
        "unbuildable_reason": unbuildable_reason,
    }
    packet["digest"] = packet_digest(packet)
    return packet


def packet_digest(packet: dict[str, Any]) -> str:
    """A stable sha256 over what the packet IS, not over the produced bytes.

    Recorded per file in the run manifest so a reviewer checking an evidence
    citation like "page 40" can confirm what the model was actually shown. The
    attached PDF bytes are deliberately excluded: a PDF writer may embed a
    non-deterministic document id, which would make the digest wobble for an
    identical packet. The source file hash plus the page selection pins the same
    fact without that wobble.
    """
    content = packet.get("content") or {}
    content_summary: dict[str, Any] = {
        "media_type": content.get("media_type"),
        "label": content.get("label"),
        "bytes": content.get("bytes"),
        "chars": content.get("chars"),
    }
    text = content.get("text")
    if isinstance(text, str):
        content_summary["text_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    material = {
        "current_file_name": packet.get("current_file_name"),
        "extension": packet.get("extension"),
        "readability_status": packet.get("readability_status"),
        "survey_identifier": packet.get("survey_identifier"),
        "survey_identifier_determined": packet.get("survey_identifier_determined"),
        "folder_context": packet.get("folder_context"),
        "folder_year": packet.get("folder_year"),
        "file_hash": packet.get("file_hash"),
        "payload_kind": packet.get("payload_kind"),
        "total_pages": packet.get("total_pages"),
        "page_selection": packet.get("page_selection"),
        "notes": packet.get("notes"),
        "buildable": packet.get("buildable"),
        "unbuildable_reason": packet.get("unbuildable_reason"),
        "content": content_summary,
    }
    blob = json.dumps(material, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def minimal_packet(file_name: str, readability_status: str) -> dict[str, Any]:
    """The no-document packet for a caller that has only a filename.

    It is marked unbuildable on purpose: a packet with no content must never
    reach a live model call.
    """
    return _packet(
        current_file_name=file_name,
        extension=Path(file_name).suffix.lower(),
        readability_status=readability_status,
        survey_identifier=None,
        survey_identifier_determined=False,
        folder_context=None,
        folder_year=None,
        file_path=None,
        file_hash=None,
        file_size=None,
        payload_kind=KIND_NONE,
        content=None,
        total_pages=None,
        page_selection=(),
        notes=("no document content was attached",),
        buildable=False,
        unbuildable_reason="no document content was attached",
    )


def _normalize_record(file_record: Any) -> tuple[Path | None, str, str | None, int | None, str]:
    """Accept an intake.FileRecord, a mapping, or a plain path."""
    if isinstance(file_record, (str, Path)):
        path = Path(file_record)
        return path, path.name, None, None, path.suffix.lower()

    raw_path = _lookup(file_record, "path")
    name = _lookup(file_record, "name")
    sha = _lookup(file_record, "sha256")
    size = _lookup(file_record, "size")
    ext = _lookup(file_record, "ext")

    path = Path(raw_path) if raw_path not in (_MISSING, None) else None
    if name in (_MISSING, None):
        name = path.name if path is not None else ""
    if ext in (_MISSING, None):
        ext = Path(name).suffix.lower() if name else ""
    return (
        path,
        str(name),
        None if sha is _MISSING else sha,
        None if size is _MISSING else size,
        str(ext).lower(),
    )


def build_packet(
    file_record: Any,
    readability_status: str,
    survey_id: str | None = None,
    folder_context: str | None = None,
    config: Any = None,
    *,
    survey_identifier_determined: bool | None = None,
    **aliases: Any,
) -> dict[str, Any]:
    """Build the content packet for one document. Never raises on a bad file.

    ``file_record`` is an ``intake.FileRecord`` (or a mapping, or a path).
    ``survey_id`` and ``folder_context`` are echoed from the intake manifest so
    the model copies them rather than inventing them. ``config`` is read
    duck-typed for the page policy and converter caps; ``None`` uses defaults.

    ``survey_identifier_determined`` defaults to "we parsed a survey id".

    Keyword aliases ``survey_identifier=`` / ``source_context=`` / ``record=``
    are accepted so a caller written against either naming works.

    Returns a dict. On success ``buildable`` is True and ``payload_kind`` is
    "document" (a native PDF block) or "text" (converted text). On failure
    ``buildable`` is False, ``payload_kind`` is "none", and
    ``unbuildable_reason`` says why - the caller records the file and routes it
    to a human instead of calling the model with empty content.
    """
    if "record" in aliases and file_record is None:
        file_record = aliases["record"]
    if survey_id is None and "survey_identifier" in aliases:
        survey_id = aliases["survey_identifier"]
    if folder_context is None and "source_context" in aliases:
        folder_context = aliases["source_context"]

    path, name, file_hash, file_size, ext = _normalize_record(file_record)
    folder_year = parse_folder_year(survey_id)
    determined = (
        bool(survey_id) if survey_identifier_determined is None else bool(survey_identifier_determined)
    )
    policy = page_policy_from_config(config)
    settings = converter_settings_from_config(config)

    def fail(reason: str, notes: Iterable[str] = ()) -> dict[str, Any]:
        return _packet(
            current_file_name=name,
            extension=ext,
            readability_status=readability_status,
            survey_identifier=survey_id,
            survey_identifier_determined=determined,
            folder_context=folder_context,
            folder_year=folder_year,
            file_path=str(path) if path is not None else None,
            file_hash=file_hash,
            file_size=file_size,
            payload_kind=KIND_NONE,
            content=None,
            total_pages=None,
            page_selection=(),
            notes=tuple(notes),
            buildable=False,
            unbuildable_reason=reason,
        )

    if path is None:
        return fail("no file path was given, so no document could be attached")
    if not path.is_file():
        return fail(f"file not found at handover time: {path}")

    try:
        # Rule 1, first on purpose: a non-PDF with no text layer has nothing to
        # convert. Without this branch an all-images .docx would fall through to
        # the text path, the converter would return nothing, and the model would
        # be billed for a document it cannot see, with the filename as its only
        # signal. That is the confident-wrong generator on the happy path.
        if readability_status == _NO_TEXT_LAYER and ext not in PDF_EXTENSIONS:
            return fail(
                "no text layer and no converter for this format "
                f"({ext or 'no extension'}); nothing could be handed over"
            )

        if ext in PDF_EXTENSIONS:
            content, total_pages, selection, notes = _build_pdf_payload(path, policy)
            return _packet(
                current_file_name=name,
                extension=ext,
                readability_status=readability_status,
                survey_identifier=survey_id,
                survey_identifier_determined=determined,
                folder_context=folder_context,
                folder_year=folder_year,
                file_path=str(path),
                file_hash=file_hash,
                file_size=file_size,
                payload_kind=KIND_DOCUMENT,
                content=content,
                total_pages=total_pages,
                page_selection=selection,
                notes=tuple(notes),
                buildable=True,
                unbuildable_reason=None,
            )

        if (ext in TEXT_EXTENSIONS | SHEET_EXTENSIONS | LEGACY_SHEET_EXTENSIONS
                | WORD_EXTENSIONS):
            text, notes = convert_to_text(path, ext, settings)
            substantive = len("".join(text.split()))
            if substantive < settings.min_substantive_chars:
                return fail(
                    "no substantive text extracted "
                    f"({substantive} non-whitespace characters, "
                    f"minimum {settings.min_substantive_chars})",
                    notes,
                )
            content = {
                "type": KIND_TEXT,
                "media_type": TEXT_MEDIA_TYPE,
                "label": f"converted text from {ext}",
                "text": text,
                "chars": len(text),
            }
            return _packet(
                current_file_name=name,
                extension=ext,
                readability_status=readability_status,
                survey_identifier=survey_id,
                survey_identifier_determined=determined,
                folder_context=folder_context,
                folder_year=folder_year,
                file_path=str(path),
                file_hash=file_hash,
                file_size=file_size,
                payload_kind=KIND_TEXT,
                content=content,
                total_pages=None,
                page_selection=(),
                notes=tuple(notes),
                buildable=True,
                unbuildable_reason=None,
            )

        if ext in READER_EXTENSIONS:
            # A separate branch, so the payload of the formats above stays
            # byte-identical. The substantive count reads the text of the
            # units only: a long XML path in front of two letters is not
            # substantive text.
            text, notes, substantive = located_text(path, ext, settings)
            if substantive < settings.min_substantive_chars:
                reason = ("no substantive text extracted "
                          f"({substantive} non-whitespace characters, "
                          f"minimum {settings.min_substantive_chars})")
                # A file cut by the scan budget can hold text after the cut,
                # so the reason says where the reading stopped.
                scan_cut = next((note for note in notes
                                 if _SCAN_LIMIT_NOTE in note), None)
                if scan_cut is not None:
                    reason += f"; {scan_cut.removeprefix('partial: ')}"
                return fail(reason, notes)
            content = {
                "type": KIND_TEXT,
                "media_type": TEXT_MEDIA_TYPE,
                "label": (f"converted text from {ext}; each piece of text starts "
                          "with its location in the file, in square brackets"),
                "text": text,
                "chars": len(text),
            }
            return _packet(
                current_file_name=name,
                extension=ext,
                readability_status=readability_status,
                survey_identifier=survey_id,
                survey_identifier_determined=determined,
                folder_context=folder_context,
                folder_year=folder_year,
                file_path=str(path),
                file_hash=file_hash,
                file_size=file_size,
                payload_kind=KIND_TEXT,
                content=content,
                total_pages=None,
                page_selection=(),
                notes=tuple(notes),
                buildable=True,
                unbuildable_reason=None,
            )

        # Unreachable on the normal path: readability.rate already returned
        # `unsupported` for this extension and classify short-circuited.
        return fail(f"unsupported extension for handover: {ext or 'no extension'}")

    except HandoverError as exc:
        return fail(str(exc), getattr(exc, "notes", ()))
    except Exception as exc:  # never let one bad file stop the folder
        logger.warning("handover failed for %s: %s", name, exc)
        return fail(f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------------------
# PDF payload
# ---------------------------------------------------------------------------


def _build_pdf_payload(
    path: Path, policy: PagePolicy
) -> tuple[dict[str, Any], int, tuple[int, ...], list[str]]:
    """Return (content, total_pages, page_selection, notes) for a PDF.

    The PDF is handed over as itself. When the page budget bites, a subset PDF
    is cut in memory with pypdf and that is handed over instead.
    """
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise HandoverError(f"cannot open PDF: {type(exc).__name__}: {exc}") from exc

    try:
        if reader.is_encrypted:
            raise HandoverError("PDF is encrypted; nothing could be handed over")
        total_pages = len(reader.pages)
    except HandoverError:
        raise
    except Exception as exc:
        raise HandoverError(f"cannot read PDF pages: {type(exc).__name__}: {exc}") from exc

    if total_pages <= 0:
        raise HandoverError("PDF reports zero pages")

    selection = list(select_pages(total_pages, policy))
    notes: list[str] = []
    data, label, subset_notes = _pdf_bytes_for(path, reader, selection, total_pages)
    notes.extend(subset_notes)

    # Size guard: drop pages inward from the middle, always keeping the first
    # and the last selected page, until the attachment fits.
    while len(data) > policy.max_attachment_bytes and len(selection) > 2:
        dropped = selection.pop(len(selection) // 2)
        notes.append(
            f"dropped page {dropped} to fit the {policy.max_attachment_bytes}-byte attachment limit"
        )
        data, label, subset_notes = _pdf_bytes_for(path, reader, selection, total_pages)
        notes.extend(subset_notes)

    if len(data) > policy.max_attachment_bytes:
        raise HandoverError(
            f"attachment is {len(data)} bytes, over the "
            f"{policy.max_attachment_bytes}-byte limit, with only "
            f"{len(selection)} page(s) left to drop",
            notes,
        )

    if len(selection) < total_pages:
        notes.append(f"sent {len(selection)} of {total_pages} pages ({label})")

    content = {
        "type": KIND_DOCUMENT,
        "media_type": PDF_MEDIA_TYPE,
        "label": label,
        # base64 with no newlines, which is what the API requires.
        "base64": base64.b64encode(data).decode("ascii"),
        "bytes": len(data),
    }
    return content, total_pages, tuple(selection), notes


def _pdf_bytes_for(
    path: Path, reader: Any, selection: Sequence[int], total_pages: int
) -> tuple[bytes, str, list[str]]:
    """Bytes for the selected pages: the original file, or a cut-down subset."""
    label = format_page_selection(selection, total_pages)
    if list(selection) == list(range(1, total_pages + 1)):
        return path.read_bytes(), label, []

    try:
        from pypdf import PdfWriter

        writer = PdfWriter()
        for page_number in selection:
            writer.add_page(reader.pages[page_number - 1])
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue(), label, []
    except Exception as exc:
        logger.warning("page subset failed for %s: %s", path.name, exc)
        return (
            path.read_bytes(),
            "whole document",
            [f"page subset failed ({type(exc).__name__}); sent whole document"],
        )


# ---------------------------------------------------------------------------
# the small non-PDF converter
# ---------------------------------------------------------------------------


def convert_to_text(
    path: Path, ext: str, settings: ConverterSettings
) -> tuple[str, list[str]]:
    """Convert one non-PDF file to a small text payload. Returns (text, notes).

    The caller must pass the settings built from the config. There is no
    default here, because a default would be a second copy of the numbers.

    Raises HandoverError when the format cannot be read at all (missing optional
    dependency, unparseable file). Truncation is recorded in the notes so an
    evidence claim is never made about text the model never got.
    """
    ext = ext.lower()

    if ext in READER_EXTENSIONS:
        text, notes, _ = located_text(path, ext, settings)
        return text, notes
    if ext in LEGACY_SHEET_EXTENSIONS:
        return _convert_legacy_sheet(path, settings)
    if ext in SHEET_EXTENSIONS:
        text, notes = _convert_sheet(path, settings)
    elif ext in WORD_EXTENSIONS:
        text, notes = _convert_word(path)
    elif ext in TEXT_EXTENSIONS:
        text, notes = _convert_plain_text(path)
    else:
        raise HandoverError(f"no converter for extension {ext or 'no extension'}")

    text, truncation_notes = _truncate(text, settings.text_max_chars)
    return text, notes + truncation_notes


def _truncate(text: str, max_chars: int) -> tuple[str, list[str]]:
    """Cut at a line boundary when possible, and say so."""
    if len(text) <= max_chars:
        return text, []
    cut = text.rfind("\n", 0, max_chars)
    if cut <= 0:
        cut = max_chars
    return text[:cut], [f"truncated to {cut} chars of {len(text)}"]


# The statuses that still hand text over. partial means some of the file did
# not parse; the units that did parse go to the model, and the notes say so.
_LOCATED_STATUSES = ("machine_readable", "partial")
# A delimited cell location, as doc_readers writes it: "row 3, column 2".
_CELL_LOCATION = re.compile(r"^row (\d+), column (\d+)\b")
# The notes doc_readers adds when max_units or max_chars stopped it.
_EXTRACTION_LIMIT_NOTE = "the extraction stopped at max_"
# The part of the note doc_readers adds when the scan budget stopped it.
_SCAN_LIMIT_NOTE = "max_scan_bytes="
# The note doc_readers.render puts in the text when units do not fit.
_RENDER_CUT_NOTE = re.compile(r"\[note: the render cut (\d+) of (\d+) units")
# Room for the brackets and the closing notes of a render, in characters.
_RENDER_NOTE_ROOM = 400


def located_text(path: Path, ext: str,
                 settings: ConverterSettings) -> tuple[str, list[str], int]:
    """(text, notes, substantive characters) for a doc_readers format.

    Each unit is rendered as "[location] text" by doc_readers.render, within
    settings.text_max_chars, and _truncate then applies the same limit as
    for every other converted format. The notes carry the doc_readers notes,
    the partial reason, and every cut, so an evidence claim is never made
    about text the model did not get.

    A .tsv keeps only the cells in the first sheet_max_rows rows and
    sheet_max_cols columns. A .csv sends at most text_max_chars characters
    of raw text. A located cell costs more characters than a raw one,
    because its location has at least 18 characters, so a .tsv sends no
    more cells than a .csv of the same table. The one exception is a table
    whose cells hold many quote characters, which a .csv writes twice.

    Raises HandoverError when doc_readers cannot read the file at all.
    """
    import doc_readers  # noqa: PLC0415 - imported where it is used

    ext = ext.lower()
    # The same scan budget as the rating, so the packet reads the bytes that
    # the rating read, and a hostile file costs the same bounded work here.
    extraction = doc_readers.extract(path, max_chars=settings.text_max_chars,
                                     max_scan_bytes=SCAN_MAX_BYTES)
    if extraction.status not in _LOCATED_STATUSES:
        raise HandoverError(f"{extraction.status}: {extraction.reason}",
                            extraction.notes)

    notes: list[str] = []
    if extraction.status == "partial":
        notes.append(f"partial: {extraction.reason}")
    extraction_notes = list(extraction.notes)
    units = list(extraction.units)
    truncated = extraction.truncated

    if ext == ".tsv":
        kept, beyond, read_past = [], False, False
        for unit in units:
            match = _CELL_LOCATION.match(unit.location)
            if match is None:
                kept.append(unit)
                continue
            row, column = int(match.group(1)), int(match.group(2))
            if row > settings.sheet_max_rows:
                beyond = read_past = True
            elif column > settings.sheet_max_cols:
                beyond = True
            else:
                kept.append(unit)
        if beyond:
            notes.append(
                f"showed the cells in the first {settings.sheet_max_rows} rows "
                f"and {settings.sheet_max_cols} columns, as for a sheet"
            )
        if read_past:
            # The extraction read past the rows that are kept, so its own
            # limit did not cut them, and its limit note does not apply.
            truncated = False
            extraction_notes = [note for note in extraction_notes
                                if not note.startswith(_EXTRACTION_LIMIT_NOTE)]
        units = kept

    for note in extraction_notes:
        if note not in notes:
            notes.append(note)

    # doc_readers.render keeps whole units only. The extraction cuts the text
    # to text_max_chars, but the location in front of it is extra, so a first
    # unit that fills the whole limit would not fit and nothing would be
    # sent. It is cut here to leave room for its location and the notes.
    if units:
        first = units[0]
        room = max(0, settings.text_max_chars - len(first.location)
                   - _RENDER_NOTE_ROOM)
        if len(first.text) > room:
            units[0] = doc_readers.Unit(first.location, first.text[:room])
            truncated = True
            notes.append(f"cut the first text unit to {room} characters")

    shown = dataclasses.replace(extraction, units=units, truncated=truncated,
                                notes=list(extraction_notes))
    text = doc_readers.render(shown, settings.text_max_chars)
    cut = _RENDER_CUT_NOTE.search(text)
    if cut:
        notes.append(
            f"sent {int(cut.group(2)) - int(cut.group(1))} of {cut.group(2)} "
            f"text units to stay within {settings.text_max_chars} characters"
        )
    text, truncation_notes = _truncate(text, settings.text_max_chars)
    notes.extend(truncation_notes)
    substantive = sum(len("".join(unit.text.split())) for unit in units)
    return text, notes, substantive


def _convert_plain_text(path: Path) -> tuple[str, list[str]]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise HandoverError(f"cannot read file: {exc}") from exc
    text = read_text_bytes(raw)
    if text is None:
        raise HandoverError("file could not be decoded as UTF-8 or latin-1")
    return text, []


def _convert_legacy_sheet(path: Path,
                          settings: ConverterSettings) -> tuple[str, list[str]]:
    """The same evidence as _convert_sheet, out of a pre-2007 .xls.

    openpyxl cannot open that format at all, so a separate reader is the
    only option. The output shape is deliberately identical, because the
    classifier prompt describes one sheet rendering and should not have to
    learn a second.
    """
    try:
        import xlrd
    except ImportError as exc:
        raise HandoverError(f"xlrd is not installed: {exc}") from exc

    book = None
    try:
        book = xlrd.open_workbook(str(path), on_demand=True)
        if not book.nsheets:
            raise HandoverError("workbook has no sheets")
        names = book.sheet_names()
        notes: list[str] = []
        lines: list[str] = ["sheet names: " + ", ".join(names)]
        if len(names) > settings.sheet_max_sheets:
            notes.append(f"showed {settings.sheet_max_sheets} of {len(names)} sheets")
        for index in range(min(len(names), settings.sheet_max_sheets)):
            sheet = book.sheet_by_index(index)
            lines.append("")
            lines.append(f"### sheet: {names[index]}")
            emitted = 0
            for row in range(min(sheet.nrows, settings.sheet_max_rows)):
                cells = [
                    "" if sheet.cell_value(row, col) is None
                    else str(sheet.cell_value(row, col))
                    for col in range(min(sheet.ncols, settings.sheet_max_cols))
                ]
                while cells and not cells[-1].strip():
                    cells.pop()
                if not cells:
                    continue
                lines.append("\t".join(cells))
                emitted += 1
            if emitted == 0:
                lines.append("(no data in the first rows of this sheet)")
        return "\n".join(lines), notes
    except HandoverError:
        raise
    except Exception as exc:
        raise HandoverError(f"cannot read workbook: {type(exc).__name__}: {exc}") from exc
    finally:
        if book is not None:
            try:
                book.release_resources()
            except Exception:
                pass


def _convert_sheet(path: Path, settings: ConverterSettings) -> tuple[str, list[str]]:
    """Sheet names plus the first rows. The sheet names ARE the evidence.

    A sheet called "ISIC Rev.4" decides the type; nobody needs the 20,000 data
    rows below it, and sending them would be paying for noise.
    """
    try:
        import openpyxl
    except ImportError as exc:
        raise HandoverError(f"openpyxl is not installed: {exc}") from exc

    workbook = None
    try:
        workbook = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        sheets = workbook.worksheets
        if not sheets:
            raise HandoverError("workbook has no sheets")

        notes: list[str] = []
        lines: list[str] = [
            "sheet names: " + ", ".join(sheet.title for sheet in sheets),
        ]
        if len(sheets) > settings.sheet_max_sheets:
            notes.append(
                f"showed {settings.sheet_max_sheets} of {len(sheets)} sheets"
            )
        for sheet in sheets[: settings.sheet_max_sheets]:
            lines.append("")
            lines.append(f"### sheet: {sheet.title}")
            rows_emitted = 0
            for row in sheet.iter_rows(
                min_row=1,
                max_row=settings.sheet_max_rows,
                max_col=settings.sheet_max_cols,
                values_only=True,
            ):
                cells = ["" if cell is None else str(cell) for cell in row]
                while cells and not cells[-1].strip():
                    cells.pop()
                if not cells:
                    continue
                lines.append("\t".join(cells))
                rows_emitted += 1
            if rows_emitted == 0:
                lines.append("(no data in the first rows of this sheet)")
        return "\n".join(lines), notes
    except HandoverError:
        raise
    except Exception as exc:
        raise HandoverError(f"cannot read workbook: {type(exc).__name__}: {exc}") from exc
    finally:
        if workbook is not None:
            try:
                workbook.close()
            except Exception:
                pass


def _convert_word(path: Path) -> tuple[str, list[str]]:
    """Paragraph text, then table cell text, from a .docx."""
    try:
        import docx
    except ImportError as exc:
        raise HandoverError(f"python-docx is not installed: {exc}") from exc

    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise HandoverError(f"cannot read .docx: {type(exc).__name__}: {exc}") from exc

    lines = [p.text for p in document.paragraphs if p.text and p.text.strip()]
    for index, table in enumerate(document.tables, start=1):
        rows: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                rows.append("\t".join(cells))
        if rows:
            lines.append("")
            lines.append(f"### table {index}")
            lines.extend(rows)
    return "\n".join(lines), []


# ---------------------------------------------------------------------------
# what the caller sends, and what a run costs
# ---------------------------------------------------------------------------


def model_context(packet: dict[str, Any]) -> dict[str, Any]:
    """Exactly the packet fields that may be shown to the model.

    Deliberately excludes folder_year, file_path, file_hash and the notes: the
    year check only works if the model reports the document's OWN year without
    having been shown the folder's.
    """
    return {field: packet.get(field) for field in MODEL_CONTEXT_FIELDS}


def to_content_blocks(packet: dict[str, Any]) -> list[dict[str, Any]]:
    """The API content blocks for this packet's document, prompt text excluded.

    A native PDF comes back as a document block; converted text comes back as a
    text block. The caller appends its prompt text AFTER these, because a
    document block must precede the text block that refers to it.
    """
    content = packet.get("content") or {}
    kind = packet.get("payload_kind")
    if kind == KIND_DOCUMENT:
        return [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": content.get("media_type", PDF_MEDIA_TYPE),
                    "data": content.get("base64", ""),
                },
            }
        ]
    if kind == KIND_TEXT:
        label = content.get("label", "converted text")
        return [{"type": "text", "text": f"[{label}]\n{content.get('text', '')}"}]
    return []


def estimate_cost(packets: Sequence[dict[str, Any]]) -> dict[str, int]:
    """What a run would send, before it is sent. Buildable packets only.

    No token estimate: tokenization is model-specific and a fabricated number is
    worse than none.
    """
    totals = {"files": 0, "pages": 0, "text_chars": 0, "attachment_bytes": 0}
    for packet in packets:
        if not packet.get("buildable"):
            continue
        totals["files"] += 1
        totals["pages"] += len(packet.get("page_selection") or ())
        content = packet.get("content") or {}
        totals["text_chars"] += int(content.get("chars") or 0)
        totals["attachment_bytes"] += int(content.get("bytes") or 0)
    return totals
