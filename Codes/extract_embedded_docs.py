#!/usr/bin/env python3
"""Lift embedded documents out of a bundled file into their own standalone files.

The general rule: one delivered file can contain more than one kind of document,
in any combination. A report can include the questionnaire, a questionnaire pack
can include the report and the methodology, and so on. When an embedded kind of
document has no standalone file of its own anywhere in the survey, we cut it out
of the host file into its own correctly named file, so nothing is lost inside a
bundle. The host file keeps its own type and is left untouched.

What is general here:
  * Any document type. The prefix and the destination folder for each extracted
    file come from the taxonomy, not from hard-coded rules, so the same code
    handles questionnaire, report, methodology, codebook, and so on.
  * Any permutation. You pass a list of segments (type + page range); the host
    file's own type is irrelevant to this step.
  * Extract only when missing. A segment is cut only when there is no standalone
    file of that type already.

What is NOT general yet: the mechanic is page-based, so it works on PDFs. A
document embedded in a Word file or a scanned image needs a different cut and is
out of scope here. And the page ranges are decided upstream (AI or human) and
passed in; this module does the deterministic cut, it does not find the ranges.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


class EmbeddedExtractionError(Exception):
    """Raised when an embedded document cannot be extracted safely."""


def _load_pypdf():
    try:
        from pypdf import PdfReader, PdfWriter
    except Exception as exc:  # pragma: no cover
        raise EmbeddedExtractionError(
            "pypdf is required to cut pages. Install it with `pip install pypdf`."
        ) from exc
    return PdfReader, PdfWriter


def extract_pages(source_pdf: Path, first_page: int, last_page: int, output_pdf: Path) -> Path:
    """Copy pages first_page..last_page (1-based, inclusive) into a new PDF.

    Read-only on the source; refuses to overwrite an existing output.
    """
    PdfReader, PdfWriter = _load_pypdf()
    source_pdf, output_pdf = Path(source_pdf), Path(output_pdf)
    if not source_pdf.is_file():
        raise EmbeddedExtractionError(f"source not found: {source_pdf}")
    reader = PdfReader(str(source_pdf))
    n_pages = len(reader.pages)
    if not (1 <= first_page <= last_page <= n_pages):
        raise EmbeddedExtractionError(
            f"page range {first_page}-{last_page} is outside 1..{n_pages} for {source_pdf.name}"
        )
    if output_pdf.exists():
        raise EmbeddedExtractionError(f"refusing to overwrite existing file: {output_pdf}")
    writer = PdfWriter()
    for i in range(first_page - 1, last_page):
        writer.add_page(reader.pages[i])
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    with open(output_pdf, "wb") as handle:
        writer.write(handle)
    return output_pdf


def load_taxonomy(path: Path) -> dict:
    """Load document_taxonomy.yaml. Kept optional so the module has no hard yaml dep."""
    try:
        import yaml
    except Exception as exc:  # pragma: no cover
        raise EmbeddedExtractionError("pyyaml is required to load the taxonomy.") from exc
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _prefix_and_destination(taxonomy: dict, type_code: str) -> tuple[str, str]:
    """Look up a type's filename prefix and destination folder from the taxonomy."""
    for entry in taxonomy.get("types", []):
        if entry.get("type_code") == type_code:
            prefix = entry.get("filename_prefix")
            dest = entry.get("destination")
            if not prefix or not dest:
                raise EmbeddedExtractionError(
                    f"taxonomy type '{type_code}' has no filename_prefix/destination"
                )
            return prefix, dest
    raise EmbeddedExtractionError(f"unknown document type '{type_code}' (not in the taxonomy)")


@dataclass
class EmbeddedSegment:
    type_code: str           # a taxonomy type, e.g. "questionnaire", "report", "methodology"
    first_page: int
    last_page: int
    descriptor: str = "Main"  # produces the "-Main" tail of the filename


@dataclass
class ExtractionResult:
    type_code: str
    status: str              # "extracted" | "skipped_standalone_exists" | "dry_run"
    output: Path | None      # the new file (or where it would go)
    source: Path
    pages: tuple[int, int]
    note: str


def extract_embedded_documents(
    source_file: Path,
    segments: list[EmbeddedSegment],
    survey_id: str,               # e.g. "GEO_2024_LFS"
    taxonomy: dict,               # loaded document_taxonomy.yaml
    doc_root: Path,               # the survey's Doc/ folder (holds Questionnaires/ and Technical/)
    standalone_types: set[str],   # type_codes that already have a standalone file
    dry_run: bool = True,
) -> list[ExtractionResult]:
    """Cut each embedded segment that has no standalone file into its own file.

    For every segment whose type is NOT already present as a standalone file, we
    name the output from the taxonomy (survey_id + prefix + descriptor), place it
    in the taxonomy's destination folder under doc_root, and cut the pages out of
    the host file. Non-destructive, and dry-run by default.
    """
    source_file, doc_root = Path(source_file), Path(doc_root)
    results: list[ExtractionResult] = []

    for seg in segments:
        # The rule: only extract when there is no standalone file of this type.
        if seg.type_code in standalone_types:
            results.append(ExtractionResult(
                seg.type_code, "skipped_standalone_exists", None, source_file,
                (seg.first_page, seg.last_page),
                f"a standalone {seg.type_code} already exists; not cutting one from {source_file.name}",
            ))
            continue

        prefix, destination = _prefix_and_destination(taxonomy, seg.type_code)
        out_name = f"{survey_id}_{prefix}{seg.descriptor}{source_file.suffix.lower()}"
        out_path = doc_root / destination / out_name
        note = (
            f"{seg.type_code} cut from {source_file.name} pages "
            f"{seg.first_page}-{seg.last_page} into {destination}/{out_name}"
        )

        if dry_run:
            results.append(ExtractionResult(
                seg.type_code, "dry_run", out_path, source_file,
                (seg.first_page, seg.last_page), "DRY RUN: " + note,
            ))
            continue

        created = extract_pages(source_file, seg.first_page, seg.last_page, out_path)
        results.append(ExtractionResult(
            seg.type_code, "extracted", created, source_file,
            (seg.first_page, seg.last_page), note,
        ))

    return results
