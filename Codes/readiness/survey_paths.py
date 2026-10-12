"""Resolve the raw dataset folder consistently for preparation and chat."""
from __future__ import annotations

import os
import re
from pathlib import Path

# A master folder is CCC_YYYY_Survey_V##_M and a harmonized one adds
# _V##_A_GLD. The pattern mirrors _MASTER_OR_HARMONIZED in survey_tools.py;
# keep the two the same. It lives here too because this module must stay
# dependency-free for the scripts that import it alone.
_MASTER_OR_HARMONIZED = re.compile(
    r"[A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+_V\d+_M(?:_V\d+_A_GLD)?")

# An archive folder keeps files taken out of the current delivery, so no
# dataset folder is ever chosen from one. An old survey can keep retired
# data in Data/Archive and the originals of converted documents in
# Doc/Archive. No tool creates those two any more, but they stay archives.
# Names are compared in any capitals.
# The owner, 2026-10-02: "In creating an archive, it should be possible to
# create for Data/Original/Archive and Data/Stata/Archive". An archive
# folder directly inside Data/Original or Data/Stata is an archive too.
ARCHIVE_DIRNAME = "archive"
ARCHIVE_PARENTS = ("data", "doc")
ARCHIVE_DATA_SUBFOLDERS = ("original", "stata")
# CHANGED (2026-10-06, archive rule): an archive folder directly inside
# Doc/Questionnaires or Doc/Technical is an archive too. The owner,
# 2026-10-04: "It should be permitted to do that for Doc/Technical,
# Doc/Questionnaire, Data/Original, Data/Stata". Each subfolder name maps to
# the folder that must hold it.
ARCHIVE_DOC_SUBFOLDERS = ("questionnaires", "technical")
ARCHIVE_SUBFOLDERS = {
    **{name: "data" for name in ARCHIVE_DATA_SUBFOLDERS},
    **{name: "doc" for name in ARCHIVE_DOC_SUBFOLDERS},
}


def survey_folder_of(path: Path | str) -> Path:
    """The survey folder for a path a caller handed over as the survey.

    A survey folder holds the master folder and possibly the harmonized
    one. When the given path IS one of those, by its own name, the caller
    is one level too deep and the parent is the survey folder. The name
    must match the whole pattern; a name that merely contains _M is left
    alone. A path whose name does not match is returned unchanged.
    """
    given = Path(path)
    if _MASTER_OR_HARMONIZED.fullmatch(given.name):
        return given.parent
    return given


def is_archived(root: Path | str, path: Path | str) -> bool:
    """True when ``path`` lies inside an archive folder.

    The archive folders are Data/Original/Archive, Data/Stata/Archive,
    Doc/Questionnaires/Archive and Doc/Technical/Archive, and an old
    Data/Archive or Doc/Archive that a survey already has. A folder below
    ``root`` counts when it is named archive in any capitals and its parent
    is named Data or Doc in any capitals, or its parent is named Original or
    Stata and the parent of that is named Data, or its parent is named
    Questionnaires or Technical and the parent of that is named Doc. The
    parents can be ``root`` itself. Every part of ``path`` below ``root`` is tested, the last part
    too, so a caller can pass a folder or a file. A path outside ``root``
    is never archived.

    This is a deliberate copy of is_archived in varprofile/label_sources.py,
    kept here because this module must stay dependency-free. The folder
    lookups archive_dir in docreview/doc_check.py, find_data_archive in
    datacheck/data_check.py and _existing_archive_folder in
    readiness/survey_tools.py match the same name. Change them together.
    """
    root = Path(root)
    try:
        rel = Path(path).relative_to(root)
    except ValueError:
        return False
    names = [root.name, *rel.parts]
    return any(names[i].casefold() == ARCHIVE_DIRNAME
               and (names[i - 1].casefold() in ARCHIVE_PARENTS
                    or (i >= 2
                        and ARCHIVE_SUBFOLDERS.get(names[i - 1].casefold())
                        == names[i - 2].casefold()))
               for i in range(1, len(names)))


def free_archive_name(folder: Path | str, name: str) -> str | None:
    """The name that a file takes when it moves into the archive ``folder``.

    The file keeps ``name`` when no file or folder of that name is in
    ``folder``. Otherwise it takes the first free name <stem>1<suffix>,
    <stem>2<suffix>, and so on. The answer is None when the numbers 1 to
    9999 are all taken. Added 2026-10-07 (archive rule). The owner chose
    "Number on a name clash": "for an old copy just rename it to oldcopy.pdf
    to oldcopy1.pdf". Before, every archive move refused a taken name.

    CHANGED (2026-10-07, archive digit): a stem that ends in a digit takes
    the number after an underscore, <stem>_1<suffix>, <stem>_2<suffix>, so
    LFS_2023.pdf becomes LFS_2023_1.pdf. Before, it became LFS_20231.pdf,
    which reads like a year. The owner: "Yes _1.pdf works".

    Every archive move uses this rule: move_file, convert_document and
    apply_proposed_action in the chat, the archive question of
    harmonization-readiness, and the archive steps of the doc check.
    """
    folder = Path(folder)
    if not os.path.lexists(folder / name):
        return name
    stem, suffix = Path(name).stem, Path(name).suffix
    joint = "_" if stem[-1:].isdigit() else ""
    for number in range(1, 10000):
        candidate = f"{stem}{joint}{number}{suffix}"
        if not os.path.lexists(folder / candidate):
            return candidate
    return None


def _stata_candidates(root: Path):
    """Data/Stata folders below ``root``, shallowest first.

    ``root``/Data/Stata and ``root``/<folder>/Data/Stata come first. They
    are the master folder's own Data/Stata when ``root`` is the master
    folder or the survey folder. Only when none of them answers does a walk
    look deeper. The walk removes archived folders before it lists them,
    and it sorts by depth and then by path, which keeps the pipeline's
    sorted selection among raw folders at the same depth.
    """
    seen: set[Path] = set()
    for pattern in ("Data/Stata", "*/Data/Stata"):
        for candidate in sorted(root.glob(pattern)):
            seen.add(candidate)
            yield candidate
    same = os.path.normcase
    deeper: list[Path] = []
    for dirpath, dirnames, _ in os.walk(root):
        here = Path(dirpath)
        dirnames[:] = [name for name in dirnames
                       if not is_archived(root, here / name)]
        if here == root or same(here.name) != same("Data"):
            continue
        deeper.extend(here / name for name in dirnames
                      if same(name) == same("Stata"))
    deeper.sort(key=lambda path: (len(path.relative_to(root).parts), path))
    for candidate in deeper:
        if candidate not in seen:
            yield candidate


def find_stata_dir(survey_root: Path | str) -> Path | None:
    """Find the populated Data/Stata of a raw folder or its container.

    The master folder's own Data/Stata is preferred, and a shallower folder
    wins over a deeper one (see _stata_candidates). A candidate inside
    Data/Archive or Doc/Archive is never returned, even when no other
    Data/Stata exists. An earlier delivery copied to
    Data/Archive/<name>/Data/Stata is retired data, not the survey.

    A candidate and its datasets must resolve inside the survey, and not
    into an archive: readers consume the entire selected directory, so an
    external link cannot be treated as another survey dataset.
    """
    from short_paths import resolved as _plain_resolve
    root = Path(survey_root)
    # One spelling on both sides: a long path resolves with the Windows
    # \\?\ prefix and the survey root without it.
    resolved_root = _plain_resolve(root)

    def current(path: Path) -> bool:
        resolved = _plain_resolve(path)
        return (resolved.is_relative_to(resolved_root)
                and not is_archived(resolved_root, resolved))

    for candidate in _stata_candidates(root):
        if is_archived(root, candidate) or not candidate.is_dir():
            continue
        if not current(candidate):
            continue
        datasets = [path for path in candidate.glob("*.dta") if path.is_file()]
        if datasets and all(current(path) for path in datasets):
            return candidate
    return None
