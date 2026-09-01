"""Creates validated proposed filenames for one document-review batch.

This is the assemble stage in the nine-stage ``docreview`` pipeline: intake,
readability, handover, classify, assemble, blocking, decide, review, filing.
``run_read_path`` passes in classifier fields, but never a model-written
filename. This module applies the frozen contracts to build each target name,
validate it against the GLD Folder and File System (GFFS) rules, assign
``Other-##`` numbers, and report duplicate targets.

The blocking and decide stages use these facts to choose review or filing
recommendations. This module records destination folders and target names; it
does not move files, overwrite files, or decide which files are filed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from contracts import Contracts
from classify import _fields_from_legacy_kind


# Validate the common GFFS document pattern before any target can reach later
# gates: CCC_YYYY_SurveyName_[FurtherDetails].ext. The details normally use
# letters, numbers, and hyphens; a dot is also allowed because valid
# classification tokens include revisions such as ``ISIC-R3.1-``.
_DETAILS_CHARS = r"[A-Za-z0-9.-]"
WELL_FORMED_RE = re.compile(
    rf"^[A-Za-z]{{3}}_\d{{4}}_[A-Za-z0-9-]+_{_DETAILS_CHARS}+\.[A-Za-z0-9]+$"
)

# Reserve an unfinished token for ``other`` files so single-file name assembly
# remains order-independent. Their final sequence numbers depend on the rest of
# the batch and are assigned together in ``resolve_batch``.
OTHER_PLACEHOLDER = "Other-PENDING"


@dataclass
class CheckResult:
    """The name, extension, and destination checks for one proposed target."""

    well_formed: bool
    ext_preserved: bool
    destination_allowed: bool

    @property
    def all_pass(self) -> bool:
        """Return whether the name, extension, and destination are all valid."""
        return self.well_formed and self.ext_preserved and self.destination_allowed


def _get(parts: Any, key: str, default: Any = None) -> Any:
    """Read a classifier field from either a dict-like or attribute object."""
    if isinstance(parts, Mapping):
        return parts.get(key, default)
    return getattr(parts, key, default)


def _classification_parts(parts: Any) -> dict[str, Any]:
    fields = {
        "document_genre": _get(parts, "document_genre"),
        "reporting_frequency": _get(parts, "reporting_frequency", "not_applicable"),
        "classification_domain": _get(parts, "classification_domain", "not_applicable"),
        "classification_standard": _get(parts, "classification_standard", "not_applicable"),
    }
    if not fields["document_genre"] and _get(parts, "type_code"):
        fields.update(_fields_from_legacy_kind(_get(parts, "type_code")))
    return fields


def taxonomy_entry(type_code: str | None, contracts: Contracts) -> dict[str, Any] | None:
    """Return the frozen taxonomy entry for a document type.

    An escape hatch is a fallback classification such as ``other``, ``unknown``,
    or ``unreadable``. Missing and unrecognized type codes return ``None``.
    """
    if not type_code:
        return None
    taxonomy = contracts.raw.get("document_taxonomy", {})
    entries = list(taxonomy.get("types", [])) + list(taxonomy.get("escape_hatches", []))
    for entry in entries:
        if entry.get("type_code") == type_code:
            return entry
    return None


def resolve_destination(
    classification: Any,
    ai_destination: str | None,
    contracts: Contracts,
) -> str | None:
    """Return the bare destination folder to use for a classified file.

    For a taxonomy type whose destination is chosen by the model (currently
    ``other``), a declared option is accepted and a missing or invalid choice
    uses the taxonomy fallback. Other types pass the model value through so the
    later validation and blocking stages can expose an invalid destination.
    """
    # Compare bare folder names because callers may supply either ``Technical``
    # or a display path such as ``Doc/Technical``.
    allowed = contracts.destinations()
    bare = ai_destination.split("/")[-1] if ai_destination else None

    # Preserve the model destination for ordinary types so invalid choices are
    # visible to validation and blocking. Only taxonomy rows marked as
    # model-chosen apply option and fallback rules here.
    if isinstance(classification, str) or classification is None:
        entry = taxonomy_entry(classification, contracts)
    else:
        entry = contracts.classification_entry(
            _get(classification, "document_genre"),
            _get(classification, "reporting_frequency", "not_applicable"),
            _get(classification, "classification_domain", "not_applicable"),
            _get(classification, "classification_standard", "not_applicable"),
        )
    if entry is None or entry.get("destination_chosen_by") != "ai":
        return bare

    # Accept the model's choice only when both the taxonomy entry and the global
    # destination contract allow it; otherwise use the declared safe fallback.
    options = tuple(entry.get("destination_options") or allowed)
    if bare is not None and bare in options and bare in allowed:
        return bare

    fallback = entry.get("destination")
    return fallback if fallback in allowed else None


def _prefix_for(parts: Any, classification_version: str | None, contracts: Contracts) -> str:
    """Return the contract-controlled filename prefix for a document type.

    ISIC and ISCO code lists use their validated classification-version token,
    such as ``ISIC-R4-`` or ``ISCO-2008-``, instead of the taxonomy placeholder.
    Every other type uses its taxonomy prefix directly.
    """
    # Classification-version tokens identify standards used by harmonization, so
    # accept only a token listed in the frozen contract and fail instead of
    # inventing one.
    fields = _classification_parts(parts)
    genre = fields["document_genre"]
    domain = fields["classification_domain"]
    standard = fields["classification_standard"]
    if genre == "classification_code_list" and standard in ("isic", "isco"):
        if not classification_version:
            raise ValueError("standard classification code lists require a classification_version token")
        if classification_version not in contracts.classification_tokens():
            raise ValueError(f"Unknown classification token: {classification_version!r}")
        return classification_version
    # The taxonomy remains the single source of prefixes for ordinary types,
    # including questionnaire-adjacent types that deliberately avoid the Q-
    # prefix reserved for respondent questionnaires.
    prefix, _destination = contracts.classification_prefix_and_destination(
        genre,
        fields["reporting_frequency"],
        domain,
        standard,
    )
    return prefix


def build_name(
    survey_id: str,
    parts: Any,
    contracts: Contracts,
    ext: str | None = None,
    apply_language: bool = False,
) -> str:
    """Build a filename from controlled classification fields and contracts.

    The result combines the survey ID, type prefix, descriptor, optional
    language suffix, and original extension. ``other`` returns a temporary name
    because its ``Other-##`` number can be assigned only after the batch is
    sorted. The same inputs always produce the same result.
    """
    # Normalize the original extension so naming never changes the file format
    # or varies only because the source used uppercase letters.
    document_genre = _classification_parts(parts)["document_genre"]
    if ext is None:
        ext = _get(parts, "ext", "")
    ext = (ext or "").lower()

    # Defer ``other`` numbering until every proposed file and existing number is
    # known; assigning it here would make results depend on call order.
    if document_genre == "other":
        return f"{survey_id}_{OTHER_PLACEHOLDER}{ext}"

    # Build the controlled core from the contract prefix and the classifier's
    # descriptor. Blocking later flags an empty descriptor for types that need
    # descriptive text after the prefix.
    classification_version = _get(parts, "classification_version")
    prefix = _prefix_for(parts, classification_version, contracts)
    descriptor = _get(parts, "descriptor") or ""

    # Add a contract-defined language suffix only when requested. ``resolve_batch``
    # can also request suffixes to split otherwise identical language versions.
    language_suffix = ""
    language = _get(parts, "language")
    if apply_language and language:
        language_suffix = contracts.language_suffix(language)

    return f"{survey_id}_{prefix}{descriptor}{language_suffix}{ext}"


def check_name(name: str, destination: str | None, ext: str, contracts: Contracts) -> CheckResult:
    """Validate one proposed name before blocking and filing decisions.

    The checks confirm the GFFS name shape, preservation of the source extension,
    and use of one of the contract's allowed destination folders.
    """
    # Check the complete name shape independently of document classification so
    # a recognized type cannot carry a malformed target into blocking.
    well_formed = bool(WELL_FORMED_RE.fullmatch(name))

    # Compare the final suffix with the intake extension so a rename cannot
    # claim a different file format. A target without an extension also fails.
    name_ext = ""
    dot = name.rfind(".")
    if dot != -1:
        name_ext = name[dot:].lower()
    ext_preserved = name_ext == (ext or "").lower() and name_ext != ""

    # Accept bare and ``Doc/``-prefixed paths, then validate only the final folder
    # name against destinations loaded from the contracts.
    dest_name = None
    if destination is not None:
        dest_name = destination.split("/")[-1]
    destination_allowed = dest_name in contracts.destinations()

    return CheckResult(
        well_formed=well_formed,
        ext_preserved=ext_preserved,
        destination_allowed=destination_allowed,
    )


_OTHER_NUMBER_RE = re.compile(r"_Other-(\d{2,})(?:\.[A-Za-z0-9]+)?$")


def highest_existing_other_index(existing_names: Any) -> int:
    """Return the highest ``Other-##`` number already filed, or zero.

    ``existing_names`` may be a filename iterable or the intake manifest's
    destination-to-filenames mapping. Questionnaires and Technical share one
    survey sequence, so they are scanned together.
    """
    if not existing_names:
        return 0
    if isinstance(existing_names, Mapping):
        names: list[str] = []
        for value in existing_names.values():
            names.extend(value or [])
    else:
        names = list(existing_names)

    # Ignore unrelated names and retain only the largest completed ``Other``
    # number. The next batch assignment starts after that value.
    highest = 0
    for name in names:
        match = _OTHER_NUMBER_RE.search(str(name))
        if match:
            highest = max(highest, int(match.group(1)))
    return highest


def resolve_batch(
    proposed: list[dict[str, Any]],
    contracts: Contracts | None = None,
    existing_names: Any = None,
) -> dict[str, Any]:
    """Finalize names and report duplicate targets across one review batch.

    Each proposed entry contains its source ``file_name``, ``type_code``, built
    ``name``, ``survey_id``, and original ``ext``. Entries may also provide
    ``language`` and the original classification ``parts`` so equal names in
    different languages can be rebuilt with contract suffixes.

    ``Other-##`` numbers follow existing files and are assigned in source-name
    order. A collision means two source files still have the same final target
    name after any language disambiguation. The returned mapping contains
    ``final_names``, ``collisions``, and ``other_numbering``.
    """
    # Sort by source filename so numbering and output remain stable even when
    # callers provide the same batch in a different order.
    entries = sorted(proposed, key=lambda e: e["file_name"])
    entry_by_file: dict[str, dict[str, Any]] = {e["file_name"]: e for e in entries}

    final_names: dict[str, str] = {}
    other_numbering: dict[str, str] = {}

    # Continue the survey-wide ``Other`` sequence after files already filed in
    # either destination. Ordinary files keep the name built from their parts.
    other_index = highest_existing_other_index(existing_names)
    for entry in entries:
        if entry.get("document_genre") == "other" or entry.get("type_code") == "other":
            other_index += 1
            token = f"Other-{other_index:02d}"
            other_numbering[entry["file_name"]] = token
            final_names[entry["file_name"]] = f"{entry['survey_id']}_{token}{(entry.get('ext') or '').lower()}"
        else:
            final_names[entry["file_name"]] = entry["name"]

    # Separate equal names when the documents differ by language. Rebuilding
    # from the original parts keeps this deterministic and contract-controlled;
    # same-language or incomplete entries remain possible collisions.
    if contracts is not None:
        groups: dict[str, list[str]] = {}
        for file_name, final in final_names.items():
            groups.setdefault(final, []).append(file_name)
        for files in groups.values():
            if len(files) < 2:
                continue
            group = [entry_by_file[f] for f in files]
            distinct_langs = {e.get("language") for e in group if e.get("language")}
            # A single known language provides no evidence that language is the
            # reason for the duplicate, so leave that group unchanged.
            if len(distinct_langs) < 2:
                continue
            for entry in group:
                if entry.get("language") and entry.get("parts") is not None:
                    final_names[entry["file_name"]] = build_name(
                        entry["survey_id"],
                        entry["parts"],
                        contracts,
                        ext=entry.get("ext"),
                        apply_language=True,
                    )

    # Regroup the finalized names after disambiguation. Any repeated target is a
    # genuine within-batch collision that the blocking stage uses to halt filing.
    by_name: dict[str, list[str]] = {}
    for file_name, final in final_names.items():
        by_name.setdefault(final, []).append(file_name)
    collisions = [
        {"name": final, "files": sorted(files)}
        for final, files in sorted(by_name.items())
        if len(files) > 1
    ]

    return {
        "final_names": final_names,
        "collisions": collisions,
        "other_numbering": other_numbering,
    }
