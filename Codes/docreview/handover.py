"""Create a model-ready content packet for one document.

The packet is a dictionary containing classification context, audit metadata,
and the document content. PDFs remain native PDF attachments, while supported
text, spreadsheet, and Word files become bounded text payloads. Fixed page,
byte, sheet, row, column, and character limits keep each payload repeatable and
small enough to send.

``run_read_path`` uses handover after readability and before classification.
Files that cannot be prepared return an unbuildable packet with a reason, so
the provider is skipped and the file can be routed to review. The provider may
show the model the document, page selection, delivery notes, and allow-listed
classification context. It withholds audit-only fields such as the local path,
file hash and size, packet digest, and labelled folder year used by later code.
"""
from __future__ import annotations

import base64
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
    SHEET_EXTENSIONS,
    TEXT_EXTENSIONS,
    WORD_EXTENSIONS,
    read_text_bytes,
)


logger = logging.getLogger(__name__)
logging.getLogger("pypdf").setLevel(logging.ERROR)


PDF_MEDIA_TYPE = "application/pdf"
TEXT_MEDIA_TYPE = "text/plain"

# Payload kind names used by callers that turn packets into provider requests.
# "document" is a native PDF block; "text" is converted text; "none" means no
# content may be sent.
KIND_DOCUMENT = "document"
KIND_TEXT = "text"
KIND_NONE = "none"

_REPRESENTATION_KIND = {
    KIND_DOCUMENT: "native_pdf",
    KIND_TEXT: "converted_text",
    KIND_NONE: "none",
}

# This allow-list is the intake metadata safe to use in model context. The
# provider adds document-delivery details such as selected pages separately;
# audit fields and deterministic check inputs remain code-side only.
MODEL_CONTEXT_FIELDS = (
    "current_file_name",
    "extension",
    "readability_status",
    "survey_identifier",
    "survey_identifier_determined",
    "source_context",
)

# A survey identifier is the folder-derived survey id, for example
# GEO_2024_LFS. The middle four digits are used as the folder year.
_SURVEY_YEAR_RE = re.compile(r"^[A-Za-z]{3}_(\d{4})_")

# A readability status of "image_scan" means the file has no extractable text
# layer. PDFs can still be read by the multimodal model; non-PDFs cannot.
_NO_TEXT_LAYER = "image_scan"


class HandoverError(RuntimeError):
    """A document could not be prepared for the model.

    Internal builders raise this when a local read, page selection, or conversion
    step fails. ``build_packet`` catches it and returns an unbuildable packet,
    preserving any ``notes`` about earlier degradation such as dropped PDF pages
    or truncated converted text.
    """

    def __init__(self, message: str, notes: Iterable[str] = ()) -> None:
        super().__init__(message)
        self.notes: tuple[str, ...] = tuple(notes)


# ---------------------------------------------------------------------------
# policy / settings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PagePolicy:
    """The PDF page budget used to produce a deterministic attachment.

    Small PDFs are sent unchanged. Larger PDFs send leading pages plus the last
    page when configured, because document type evidence is usually near the
    front while appendices and codebooks often sit at the end. The hard cap is
    the absolute ceiling.

    No field has a default. Every value comes from classifier_config.yaml,
    which is the single place a page parameter is written.
    """

    first_n_pages: int
    include_last_page: bool
    whole_document_max_pages: int
    max_pages_hard_cap: int
    max_attachment_bytes: int

    def signature(self) -> str:
        """Return the stable policy label recorded in run attribution."""
        last = "+last" if self.include_last_page else ""
        return (
            f"first{self.first_n_pages}{last}"
            f";whole<={self.whole_document_max_pages}"
            f";cap{self.max_pages_hard_cap}"
            f";bytes{self.max_attachment_bytes}"
        )


@dataclass(frozen=True)
class ConverterSettings:
    """Deterministic size limits for converted non-PDF content.

    The limits bound the text sent from plain-text files, workbooks, and Word
    documents. They also prevent large sheets from crowding out the titles and
    leading rows that usually carry the strongest classification evidence.
    """

    text_max_chars: int
    min_substantive_chars: int
    sheet_max_sheets: int
    sheet_max_rows: int
    sheet_max_cols: int

    def signature(self) -> str:
        """Return the stable converter-limit label used for attribution."""
        return (
            f"chars{self.text_max_chars}"
            f";min{self.min_substantive_chars}"
            f";sheets{self.sheet_max_sheets}"
            f";rows{self.sheet_max_rows}"
            f";cols{self.sheet_max_cols}"
        )


_MISSING = object()


def _lookup(container: Any, name: str) -> Any:
    """Read ``name`` from either an object attribute or a mapping key."""
    if container is None:
        return _MISSING
    if isinstance(container, dict):
        return container.get(name, _MISSING)
    return getattr(container, name, _MISSING)


def _require(config: Any, section: str, names: Sequence[str], kind: type) -> Any:
    """Read the first present of ``names`` from ``config.<section>``, or fail.

    The config object is owned by ``classifier_config.py``. Tests also pass
    dicts and small stand-ins, so the read is duck-typed: attribute or mapping,
    sectioned or flat. The read is strict. Every page and converter parameter
    lives in classifier_config, so a missing or unusable key means the caller
    passed an incomplete config object. A silent fallback here would put a
    second copy of the number in this file, and the two copies would drift
    apart without anyone noticing.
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

    ``pages.strategy`` controls how the page budget is spent. The config
    documents ``all`` as "sends the whole document", so ``all`` raises the
    leading-page budget to the hard cap and still keeps the last page when
    ``include_last_page`` is set. ``first_and_last`` keeps the leading pages
    plus the tail.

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
    """Build converter limits from sectioned or flat config values.

    As with the page policy, every number comes from the config and this
    module keeps none of its own. Every active limit is clamped to a usable
    minimum so conversion remains bounded.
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
    """Return the 1-based PDF pages to include, without reading the file.

    Selection is stable and sorted:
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
    """Return the audit label for a page selection."""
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

    ``blocking.py`` compares this folder year with ``document_year_stated``,
    the year the classifier says the document itself states. This value is never
    shown to the model as a labelled folder year.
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
    """Assemble the packet shape shared by success and refusal paths."""
    if payload_kind == KIND_DOCUMENT and page_selection:
        if total_pages is not None and len(page_selection) == total_pages:
            completeness = "complete"
        else:
            completeness = "partial"
        included = [
            {"kind": "pages", "page_start": page, "page_end": page}
            for page in page_selection
        ]
    elif payload_kind == KIND_TEXT and content is not None:
        completeness = "partial" if notes else "complete"
        included = [{"kind": "characters", "character_start": 0, "character_end": content.get("chars", 0)}]
    else:
        completeness = "none"
        included = []
    coverage = {
        "completeness": completeness,
        "included": included,
        "total_pages": total_pages,
        "truncated": completeness == "partial",
        "reason": "; ".join(notes) if notes else None,
    }
    packet: dict[str, Any] = {
        "current_file_name": current_file_name,
        "extension": extension,
        "readability_status": readability_status,
        "survey_identifier": survey_identifier,
        "survey_identifier_determined": bool(survey_identifier_determined),
        # Preserve both names at the handoff boundary: intake records
        # folder_context, while the classifier schema asks for source_context.
        "folder_context": folder_context,
        "source_context": folder_context,
        # Code-side only. This supports deterministic checks after the model
        # answers and stays out of model_context().
        "folder_year": folder_year,
        "file_path": file_path,
        "file_hash": file_hash,
        "file_size": file_size,
        "payload_kind": payload_kind,
        "representation_kind": _REPRESENTATION_KIND[payload_kind],
        "coverage": coverage,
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
    """Return a stable sha256 over packet identity, excluding attachment bytes.

    The digest is recorded so an audit can distinguish source files, selected
    pages, converted text, delivery notes, and refusal states. Native PDF bytes
    are summarized instead of hashed directly because subset writers can add
    non-deterministic document metadata; the source file hash and page selection
    still identify what was prepared.
    """
    content = packet.get("content") or {}
    # Summarize large content without copying model-facing bytes into the digest
    # input. Text still gets its own hash so truncation changes are visible.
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

    Fixture-mode callers use this shape when no document content is needed. It
    is marked unbuildable so it cannot accidentally reach a live provider.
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
    """Normalize an intake record, mapping, or path into packet metadata."""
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
    the model copies them rather than inventing them. ``config`` is the
    classifier_config object, or a duck-typed mapping that carries every page
    and converter parameter. A missing config or key raises ``HandoverError``
    before any file is read, because a config problem is a run-level bug and
    not a reason to mark one file unbuildable.

    ``survey_identifier_determined`` defaults to "we parsed a survey id".

    Keyword aliases ``survey_identifier=`` / ``source_context=`` / ``record=``
    are accepted so a caller written against either naming works.

    On success ``payload_kind`` is ``document`` for a native PDF block or
    ``text`` for converted text. On failure ``payload_kind`` is ``none`` and
    ``unbuildable_reason`` explains why the caller should skip the provider.
    """
    # Accept legacy and schema-adjacent keyword names at the boundary so callers
    # written against either terminology get the same packet shape.
    if "record" in aliases and file_record is None:
        file_record = aliases["record"]
    if survey_id is None and "survey_identifier" in aliases:
        survey_id = aliases["survey_identifier"]
    if folder_context is None and "source_context" in aliases:
        folder_context = aliases["source_context"]

    # Resolve packet metadata and effective limits once so every success or
    # refusal path records the same intake context and policy.
    path, name, file_hash, file_size, ext = _normalize_record(file_record)
    folder_year = parse_folder_year(survey_id)
    determined = (
        bool(survey_id) if survey_identifier_determined is None else bool(survey_identifier_determined)
    )
    policy = page_policy_from_config(config)
    settings = converter_settings_from_config(config)

    def fail(reason: str, notes: Iterable[str] = ()) -> dict[str, Any]:
        """Return the standard unbuildable packet for this file."""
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

    # Missing input is packet state, not a batch-stopping exception. Returning a
    # refusal lets orchestration record the reason and continue with other files.
    if path is None:
        return fail("no file path was given, so no document could be attached")
    if not path.is_file():
        return fail(f"file not found at handover time: {path}")

    try:
        # Refuse non-PDF scans before conversion. The multimodal model can read
        # scanned PDFs directly, but an image-only Office file would otherwise
        # produce empty converted text and leave the filename as the only signal.
        if readability_status == _NO_TEXT_LAYER and ext not in PDF_EXTENSIONS:
            return fail(
                "no text layer and no converter for this format "
                f"({ext or 'no extension'}); nothing could be handed over"
            )

        if ext in PDF_EXTENSIONS:
            # PDFs stay in their native form so the model can read page images,
            # including scans. Page and byte budgets are applied inside the PDF
            # builder before the packet is marked buildable.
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

        if ext in TEXT_EXTENSIONS | SHEET_EXTENSIONS | WORD_EXTENSIONS:
            # Non-PDF taxonomy formats become compact text. A minimum substantive
            # character count prevents paying for a near-empty attachment.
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

        # Normal orchestration filters unsupported formats at readability. Keep
        # this refusal for direct callers and tests.
        return fail(f"unsupported extension for handover: {ext or 'no extension'}")

    except HandoverError as exc:
        # Expected local failures become auditable packet state instead of
        # exceptions that stop the folder.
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

    The original PDF is used when it fits the page policy. Otherwise pypdf builds
    an in-memory subset from the deterministic page selection, preserving native
    PDF delivery while keeping the attachment bounded.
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

    # Enforce the byte budget after page selection. Dropping from the middle
    # preserves the strongest first-page and tail evidence for classification.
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
        # The provider expects base64 without line breaks.
        "base64": base64.b64encode(data).decode("ascii"),
        "bytes": len(data),
    }
    return content, total_pages, tuple(selection), notes


def _pdf_bytes_for(
    path: Path, reader: Any, selection: Sequence[int], total_pages: int
) -> tuple[bytes, str, list[str]]:
    """Return original PDF bytes or a subset PDF for the selected pages."""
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
        # If subsetting fails, fall back to the source PDF and record the
        # degradation. The caller's byte guard still decides whether it can be
        # sent.
        logger.warning("page subset failed for %s: %s", path.name, exc)
        return (
            path.read_bytes(),
            "whole document",
            [f"page subset failed ({type(exc).__name__}); sent whole document"],
        )


# ---------------------------------------------------------------------------
# bounded non-PDF conversion
# ---------------------------------------------------------------------------


def convert_to_text(
    path: Path, ext: str, settings: ConverterSettings
) -> tuple[str, list[str]]:
    """Convert one non-PDF file to bounded text. Return ``(text, notes)``.

    The caller must pass the settings built from the config. There is no
    default here, because a default would be a second copy of the numbers.

    Raises ``HandoverError`` when the format cannot be read at all. Truncation
    is recorded in notes so review output can distinguish sent text from text
    that was left out.
    """
    ext = ext.lower()

    # Use a format-aware reader first, then apply one shared character cap so
    # every converted payload follows the same final size rule.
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
    """Cut long converted text at a line boundary when possible."""
    if len(text) <= max_chars:
        return text, []
    cut = text.rfind("\n", 0, max_chars)
    if cut <= 0:
        cut = max_chars
    return text[:cut], [f"truncated to {cut} chars of {len(text)}"]


def _convert_plain_text(path: Path) -> tuple[str, list[str]]:
    """Decode a text-family file with readability's shared fallback order."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise HandoverError(f"cannot read file: {exc}") from exc
    text = read_text_bytes(raw)
    if text is None:
        raise HandoverError("file could not be decoded as UTF-8 or latin-1")
    return text, []


def _convert_sheet(path: Path, settings: ConverterSettings) -> tuple[str, list[str]]:
    """Return sheet names and leading rows for workbook-style code lists.

    Sheet titles often carry the document type or standard version, such as an
    ISIC (industry classification) revision. Row and sheet caps keep large
    workbooks from burying that evidence in data rows.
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
    """Return paragraph text followed by non-empty table cell text from a .docx."""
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
# model-facing output and preflight size totals
# ---------------------------------------------------------------------------


def model_context(packet: dict[str, Any]) -> dict[str, Any]:
    """Return the allow-listed intake metadata safe to show the model.

    This excludes the labelled ``folder_year``, local path, file hash and size,
    and packet digest. The provider adds model-facing delivery details such as
    page selection and notes separately. The survey identifier remains visible
    because the classifier schema requires it, but it is not labelled as the
    folder year used by deterministic checks.
    """
    return {field: packet.get(field) for field in MODEL_CONTEXT_FIELDS}


def to_content_blocks(packet: dict[str, Any]) -> list[dict[str, Any]]:
    """The API content blocks for this packet's document, prompt text excluded.

    A native PDF becomes a document block; converted text becomes a text block.
    The caller is responsible for adding prompt text in the required order.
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

    The estimate reports files, selected pages, converted text characters, and
    attachment bytes. It omits token counts because tokenization is provider- and
    model-specific.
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
