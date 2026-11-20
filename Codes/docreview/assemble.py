"""Step 2.4 - Assemble filename + check + batch collision resolution.

Deterministic code (never the model) assembles the final filename from the
classification parts, checks it against the GFFS rules, and resolves batch-level
concerns (``Other-##`` numbering and within-batch name collisions).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from contracts import ContractError, Contracts


# Generic GFFS doc-file pattern: CCC_YYYY_SurveyName_[FurtherDetails].ext
# The details segment permits [A-Za-z0-9.-]. Note: gffs_folder_schema states
# further_details_characters as [A-Za-z0-9-], but the classification tokens
# legitimately contain a dot (ISIC-R3.1-), so the dot is permitted here per the
# WS2 build spec. See QUESTIONS.md.
_DETAILS_CHARS = r"[A-Za-z0-9.-]"
WELL_FORMED_RE = re.compile(
    rf"^[A-Za-z]{{3}}_\d{{4}}_[A-Za-z0-9-]+_{_DETAILS_CHARS}+\.[A-Za-z0-9]+$"
)

# Placeholder marker for an "other" file before batch numbering is assigned.
OTHER_PLACEHOLDER = "Other-PENDING"


@dataclass
class CheckResult:
    well_formed: bool
    ext_preserved: bool
    destination_allowed: bool

    @property
    def all_pass(self) -> bool:
        return self.well_formed and self.ext_preserved and self.destination_allowed


def _get(parts: Any, key: str, default: Any = None) -> Any:
    if isinstance(parts, Mapping):
        return parts.get(key, default)
    return getattr(parts, key, default)


def taxonomy_entry(type_code: str | None, contracts: Contracts) -> dict[str, Any] | None:
    """The raw document_taxonomy entry for a type_code, or None.

    Read straight off the frozen contract (types + escape hatches) so nothing
    here has to restate what the taxonomy already says.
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
    type_code: str | None,
    ai_destination: str | None,
    contracts: Contracts,
) -> str | None:
    """The bare destination folder for a file, honouring the AI's choice.

    The taxonomy no longer pins the ``other`` escape hatch to Technical. It
    carries ``destination_chosen_by: ai`` with ``destination_options`` and keeps
    its ``destination`` field only as the FALLBACK for when the model could not
    tell. So for such a type:

      * a model destination that is one of the declared options wins;
      * anything else (null, or a folder outside the options) falls back to the
        taxonomy's declared ``destination``.

    That matters because an unfamiliar file is as likely to be a questionnaire
    paper as a technical one, and forcing every ``other`` into Technical files
    questionnaire material in the wrong folder.

    Every other type_code passes the model's value through untouched, including
    a value outside the allowed set - deterministic checks downstream
    (``check_name`` and the ``destination_outside_allowed`` blocking condition)
    are what catch that, and silently rewriting it here would hide the problem.
    """
    allowed = contracts.destinations()
    bare = ai_destination.split("/")[-1] if ai_destination else None

    entry = taxonomy_entry(type_code, contracts)
    if entry is None or entry.get("destination_chosen_by") != "ai":
        return bare

    options = tuple(entry.get("destination_options") or allowed)
    if bare is not None and bare in options and bare in allowed:
        return bare

    fallback = entry.get("destination")
    return fallback if fallback in allowed else None


def _prefix_for(type_code: str, classification_version: str | None, contracts: Contracts) -> str:
    """Return the filename prefix for a type_code.

    For the two standard classification types the prefix IS the
    classification_version token itself (e.g. ISIC-R4-, ISCO-2008-); the
    taxonomy placeholder (ISIC-R#- / ISCO-####-) is ignored.

    Every other type reads its prefix straight from the frozen taxonomy, so a
    type added there is supported here without a code change. That is how
    ``data_layout`` (DataLayout-) and ``questionnaire_support`` (QSup-) work:
    both are ordinary taxonomy rows with a filename_prefix and a destination,
    both file into Questionnaires, and neither ever takes the Q- prefix, which
    is reserved for the questionnaire people actually answer.
    """
    if type_code in ("industry_classification_isic", "occupation_classification_isco"):
        if not classification_version:
            raise ValueError(f"{type_code} requires a classification_version token")
        if classification_version not in contracts.classification_tokens():
            raise ValueError(f"Unknown classification token: {classification_version!r}")
        return classification_version
    prefix, _destination = contracts.type_prefix_and_destination(type_code)
    return prefix


def build_name(
    survey_id: str,
    parts: Any,
    contracts: Contracts,
    ext: str | None = None,
    apply_language: bool = False,
) -> str:
    """Assemble the final filename deterministically.

    Pattern: survey_id + "_" + prefix + descriptor + language_suffix(when used)
    + original_extension. ``ext`` may be supplied explicitly or read from
    ``parts['ext']``. An ``other`` file returns a placeholder name; its real
    index is assigned in resolve_batch.
    """
    type_code = _get(parts, "type_code")
    if ext is None:
        ext = _get(parts, "ext", "")
    ext = (ext or "").lower()

    if type_code == "other":
        return f"{survey_id}_{OTHER_PLACEHOLDER}{ext}"

    classification_version = _get(parts, "classification_version")
    prefix = _prefix_for(type_code, classification_version, contracts)
    descriptor = _get(parts, "descriptor") or ""

    # A code that is not on the language list gives no suffix. The caller
    # decides when a suffix is due; this only spells it.
    language_suffix = ""
    language = contracts.language_code(_get(parts, "language"))
    if apply_language and language:
        language_suffix = contracts.language_suffix(language)

    return f"{survey_id}_{prefix}{descriptor}{language_suffix}{ext}"


# The detail text an ALIGNED name may hold after the classified type's own
# prefix. Deliberately tighter than _DETAILS_CHARS: the dot is legal only
# inside the ISIC/ISCO token the prefix consumed, never in the free text.
_ALIGNED_REMAINDER_RE = re.compile(r"^[A-Za-z0-9-]+$")


def name_already_aligned(
    file_name: str,
    survey_id: str | None,
    type_code: str | None,
    classification_version: str | None,
    ext: str | None,
    contracts: Contracts,
) -> bool:
    """Whether the ORIGINAL name already follows the GFFS for its CLASSIFIED type.

    True means the pipeline keeps the name instead of building one. Every
    condition must hold; a False on any of them sends the file through
    ``build_name`` exactly as before:

      1. ``survey_id`` parsed, and the name starts with ``survey_id + "_"``.
      2. ``WELL_FORMED_RE`` matches the whole name.
      3. The segment after the survey id starts with the classified type's
         own prefix. For ISIC/ISCO the prefix is the classification token
         itself, so a name that lies about the type is NOT aligned.
      4. The extension in the name is already lowercase and equals the
         intake extension.
      5. The type is not ``other`` (Other-## numbering owns those) and the
         file is not the ReadMe (settled earlier, protected).
      6. The remainder after the prefix, before the extension, is non-empty
         and matches ``[A-Za-z0-9-]+``.
    """
    if not survey_id or not type_code or type_code == "other":
        return False
    if file_name == contracts.readme_filename():
        return False
    head = f"{survey_id}_"
    if not file_name.startswith(head):
        return False
    if not WELL_FORMED_RE.fullmatch(file_name):
        return False
    ext = ext or ""
    if not ext or ext != ext.lower() or not file_name.endswith(ext):
        return False
    try:
        prefix = _prefix_for(type_code, classification_version, contracts)
    except (ValueError, ContractError):
        # ContractError for a type with no prefix, ValueError for a missing
        # or unknown classification token. Either way the name cannot be
        # judged aligned for this type, so it is built as before.
        return False
    after = file_name[len(head):]
    if not after.startswith(prefix):
        return False
    remainder = after[len(prefix):len(after) - len(ext)]
    return bool(_ALIGNED_REMAINDER_RE.fullmatch(remainder))


def check_name(name: str, destination: str | None, ext: str, contracts: Contracts) -> CheckResult:
    """Check an assembled name against the GFFS rules."""
    well_formed = bool(WELL_FORMED_RE.fullmatch(name))

    name_ext = ""
    dot = name.rfind(".")
    if dot != -1:
        name_ext = name[dot:].lower()
    ext_preserved = name_ext == (ext or "").lower() and name_ext != ""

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
    """The highest ``Other-##`` number already present, or 0.

    ``existing_names`` is anything iterable of filenames, or a mapping of
    subfolder -> filenames (which is the shape ``IntakeManifest.subfolder_files``
    already has). Both destinations are scanned together, because the numbering
    is one sequence across the survey, not one per folder.
    """
    if not existing_names:
        return 0
    if isinstance(existing_names, Mapping):
        names: list[str] = []
        for value in existing_names.values():
            names.extend(value or [])
    else:
        names = list(existing_names)

    highest = 0
    for name in names:
        match = _OTHER_NUMBER_RE.search(str(name))
        if match:
            highest = max(highest, int(match.group(1)))
    return highest


def _split_language_suffix(name: str, contracts: Contracts) -> tuple[str, str | None]:
    """(name without its language suffix, the code) or (name, None).

    ``GEO_2024_LFS_Q-Main-MON.pdf`` gives ``(GEO_2024_LFS_Q-Main.pdf, "mon")``
    when mon is on the language list.
    """
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    head, hyphen, tail = stem.rpartition("-")
    if not hyphen or len(tail) != 3 or tail != tail.upper():
        return name, None
    code = contracts.language_code(tail)
    if code is None:
        return name, None
    return f"{head}{dot}{ext}", code


def _without_own_suffix(name: str, language: Any, contracts: Contracts) -> str:
    """A kept name without the suffix of its own language, else the name."""
    base, code = _split_language_suffix(name, contracts)
    if code is not None and code == contracts.language_code(language):
        return base
    return name


def _filed_language_versions(existing_names: Any, contracts: Contracts) -> dict[str, set[str]]:
    """Base name -> the languages of the versions already filed under it."""
    if not existing_names:
        return {}
    values = (existing_names.values() if isinstance(existing_names, Mapping)
              else [existing_names])
    found: dict[str, set[str]] = {}
    for value in values:
        for name in value or []:
            base, code = _split_language_suffix(str(name), contracts)
            if code is not None:
                found.setdefault(base, set()).add(code)
    return found


def resolve_batch(
    proposed: list[dict[str, Any]],
    contracts: Contracts | None = None,
    existing_names: Any = None,
) -> dict[str, Any]:
    """Resolve batch-level naming.

    ``proposed`` is a list of entries, each a dict:
        {file_name, type_code, name, survey_id, ext}
    and, when language disambiguation is wanted, also:
        {language, parts}
    An entry may also carry ``name_already_aligned: True``, which means its
    ``name`` is the kept original name: the language pass never rebuilds it,
    and in hash disambiguation it wins the base name.
    where ``name`` is the built name (placeholder for ``other``), ``language``
    is the file's language code (or None), and ``parts`` is the classification
    parts dict that ``build_name`` accepts. Returns:
        {final_names: {file_name: final_name},
         collisions: [{name, files:[...]}],
         other_numbering: {file_name: "Other-##"}}

    ``Other-##`` numbers are assigned in sorted file_name order, zero-padded to
    two digits. Deterministic: the same input yields the same output.

    ``existing_names`` continues the sequence past what is already filed. Without
    it, numbering restarts at 01 on every run, so a second incremental run
    containing any ``other`` file proposes a name that already exists, raises
    ``target_filename_exists`` and halts the whole batch - safe, but a dead end
    the operator cannot get past. Pass ``manifest.subfolder_files``.

    Language versions: when ``contracts`` is supplied, entries that share one
    base name are versions of one document. When the versions carry two or
    more different languages from the language list, each version with a
    language gets its suffix (via ``build_name(..., apply_language=True)``),
    for example ``-ENG`` and ``-MON``. A document with one language version
    gets no suffix. Versions count across the batch, a kept name that already
    ends in the suffix of its own language, and the names already filed in
    ``existing_names`` that end in a language suffix. Entries that still
    collide after that (same language = a genuine duplicate) remain a real
    collision. The provenance ReadMe never gets a suffix. Without
    ``contracts`` the old behaviour is preserved and every same-name group is
    reported as a collision.
    """
    entries = sorted(proposed, key=lambda e: e["file_name"])
    entry_by_file: dict[str, dict[str, Any]] = {e["file_name"]: e for e in entries}

    final_names: dict[str, str] = {}
    other_numbering: dict[str, str] = {}

    other_index = highest_existing_other_index(existing_names)
    for entry in entries:
        if entry["type_code"] == "other":
            other_index += 1
            token = f"Other-{other_index:02d}"
            other_numbering[entry["file_name"]] = token
            final_names[entry["file_name"]] = f"{entry['survey_id']}_{token}{(entry.get('ext') or '').lower()}"
        else:
            final_names[entry["file_name"]] = entry["name"]

    # Language versions (only when we can rebuild). The naming convention
    # puts the suffix on each version of a document that exists in two or
    # more languages, and on no document that exists in one language.
    if contracts is not None:
        readme = contracts.readme_filename()
        filed_languages = _filed_language_versions(existing_names, contracts)
        groups: dict[str, list[str]] = {}
        for file_name, final in final_names.items():
            entry = entry_by_file[file_name]
            base = final
            if entry.get("name_already_aligned"):
                base = _without_own_suffix(final, entry.get("language"), contracts)
            groups.setdefault(base, []).append(file_name)
        for base, files in groups.items():
            group = [entry_by_file[f] for f in files]
            languages = {contracts.language_code(e.get("language")) for e in group}
            languages |= filed_languages.get(base, set())
            languages.discard(None)
            if len(languages) < 2:
                continue
            for entry in group:
                # An aligned entry's name is the KEPT original name. A
                # language rebuild would discard the keep, so the suffix goes
                # onto the other entries in the group only.
                if entry.get("name_already_aligned") or entry["file_name"] == readme:
                    continue
                if (contracts.language_code(entry.get("language"))
                        and entry.get("parts") is not None):
                    final_names[entry["file_name"]] = build_name(
                        entry["survey_id"],
                        entry["parts"],
                        contracts,
                        ext=entry.get("ext"),
                        apply_language=True,
                    )

    # Hash disambiguation. Two files that still want one name after the
    # language pass, and hold DIFFERENT bytes, are different documents:
    # halting the batch over them called a naming shortage a duplication.
    # Each distinct content keeps or gets its own name, "-2", "-3" and so
    # on before the extension, in sorted file order so the outcome is
    # deterministic. Files with THE SAME bytes keep one shared name and
    # stay a collision below, because a genuine duplicate is a person's
    # decision about which copy to keep, never a renaming problem.
    #
    # An entry with no hash leaves its whole group untouched. Guessing
    # that unhashed files differ would rename a real duplicate apart and
    # hide it.
    taken = set(final_names.values())
    if existing_names:
        values = (existing_names.values() if isinstance(existing_names, Mapping)
                  else [existing_names])
        for value in values:
            taken.update(value or [])
    groups_now: dict[str, list[str]] = {}
    for file_name, final in final_names.items():
        groups_now.setdefault(final, []).append(file_name)
    for final, files in sorted(groups_now.items()):
        if len(files) < 2:
            continue
        group = [entry_by_file[f] for f in sorted(files)]
        if any(not entry.get("sha256") for entry in group):
            continue
        distinct: list[str] = []
        for entry in group:
            if entry["sha256"] not in distinct:
                distinct.append(entry["sha256"])
        if len(distinct) < 2:
            continue
        # An aligned entry wins the base name regardless of sort order: the
        # first content in ``distinct`` keeps the name, so the survey's own
        # correctly named file is never the copy renamed to "-2".
        aligned_hashes = [
            entry["sha256"] for entry in group if entry.get("name_already_aligned")
        ]
        if aligned_hashes and aligned_hashes[0] in distinct:
            distinct.remove(aligned_hashes[0])
            distinct.insert(0, aligned_hashes[0])
        stem, dot, ext = final.rpartition(".")
        if not dot:
            stem, ext = final, ""
        counter = 2
        for content in distinct[1:]:
            candidate = f"{stem}-{counter}{dot}{ext}"
            while candidate in taken:
                counter += 1
                candidate = f"{stem}-{counter}{dot}{ext}"
            taken.add(candidate)
            counter += 1
            for entry in group:
                if entry["sha256"] == content:
                    final_names[entry["file_name"]] = candidate

    # Within-batch collisions: two files that end up with the same final name.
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
