"""This creates and returns the intake manifest for one survey ``Doc`` folder.

The manifest records loose files (files directly inside ``Doc/``, rather than
inside ``Questionnaires`` or ``Technical``), the survey ID from the parent
folder, files already in those two subfolders, and whether the required
Technical ReadMe is present.

This is the first ``docreview`` stage. Later stages use the manifest to assess
readability, classify the loose files, check proposed names, produce review and
audit outputs, and file approved documents. Intake only records the current
folder state; it does not classify, rename, or move files.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from vendored import sha256_file


# Parse the survey identity from the folder above ``Doc``. The same read path
# can run on either a master survey folder or a harmonized GLD folder, so both
# naming shapes are accepted:
#
#   CCC_YYYY_SurveyName_V##_M                 master
#   CCC_YYYY_SurveyName_V##_M_V##_A_GLD       harmonized
#
# The regex keeps the prefix later used in filenames: ``CCC_YYYY_SurveyName``.
# The optional final version block records whether the source folder is
# ``master`` or ``harmonized``.
FOLDER_RE = re.compile(
    r"^(?P<country>[A-Z]{3})_(?P<year>\d{4})_(?P<survey>[A-Za-z0-9-]+)"
    r"_V(?P<vermast>\d+)_M(?:_V(?P<veralt>\d+)_A_GLD)?$"
)

# The two Doc subfolders where approved files may be filed. The manifest stores
# existing filenames under these keys so later checks can detect duplicate or
# overwriting targets before the filing stage.
QUESTIONNAIRES = "Doc/Questionnaires"
TECHNICAL = "Doc/Technical"


@dataclass(frozen=True)
class FileRecord:
    """Manifest entry for one loose file directly inside ``Doc/``.

    The current path, name, hash, size, and extension are captured before later
    stages classify the file or propose a filed name.
    """

    path: str
    name: str
    sha256: str
    size: int
    ext: str


@dataclass
class IntakeManifest:
    """The folder inventory returned by ``scan()``.

    ``files`` is the review worklist. ``subfolder_files`` records what is
    already filed in each destination folder. ``folder_context`` is ``master``
    or ``harmonized`` when the parent folder follows either naming pattern.
    ``survey_identifier_ok`` records whether the parent folder name produced a
    usable survey ID; if not, blocking routes the files to human review.
    """

    survey_id: str | None
    survey_identifier_ok: bool
    folder_context: str | None  # "master" | "harmonized" | None
    files: list[FileRecord]
    subfolder_files: dict[str, list[str]] = field(default_factory=dict)
    readme_present: bool = False


def parse_folder_name(name: str) -> tuple[str | None, str | None]:
    """Parse a survey folder name into ``(survey_id, folder_context)``.

    Example: ``GEO_2024_LFS_V01_M`` becomes ``("GEO_2024_LFS", "master")``.
    A malformed name returns ``(None, None)`` so intake can still inventory the
    folder and let blocking stop automatic filing later.
    """
    match = FOLDER_RE.fullmatch(name)
    if not match:
        return None, None
    survey_id = f"{match.group('country')}_{match.group('year')}_{match.group('survey')}"

    # Only harmonized folders carry the second version block.
    context = "harmonized" if match.group("veralt") is not None else "master"
    return survey_id, context


def scan(doc_dir: Path | str, readme_filename: str) -> IntakeManifest:
    """Scan one survey ``Doc`` folder and return its intake manifest.

    ``doc_dir`` is the ``Doc`` directory itself. ``readme_filename`` is the
    required Technical ReadMe name defined by the contracts. Missing ``doc_dir``
    raises ``FileNotFoundError`` instead of producing a reviewable manifest.
    """
    doc_dir = Path(doc_dir)

    # Without a Doc folder there is no inventory to build, so this is a setup
    # error rather than a reviewable folder condition.
    if not doc_dir.is_dir():
        raise FileNotFoundError(f"Doc folder not found: {doc_dir}")

    # The parent folder provides the survey ID used later in proposed filenames.
    # If parsing fails, keep the manifest and let blocking route the files to a
    # reviewer.
    parent_name = doc_dir.parent.name
    survey_id, folder_context = parse_folder_name(parent_name)
    survey_identifier_ok = survey_id is not None

    # Build the review worklist from loose files directly under Doc/. Do not
    # recurse into Questionnaires or Technical; those files are already filed.
    # Sorting makes repeated runs over the same folder produce the same order.
    files: list[FileRecord] = []
    for child in sorted(doc_dir.iterdir(), key=lambda p: p.name):
        if child.is_file():
            files.append(
                FileRecord(
                    path=str(child.resolve()),
                    name=child.name,
                    sha256=sha256_file(child),
                    size=child.stat().st_size,
                    ext=child.suffix.lower(),
                )
            )

    # Record existing filenames in the two destination folders. Later blocking
    # checks compare proposed names against these lists before any filing can
    # happen. Missing subfolders are represented as empty lists.
    subfolder_files: dict[str, list[str]] = {QUESTIONNAIRES: [], TECHNICAL: []}
    for rel in (QUESTIONNAIRES, TECHNICAL):
        sub = doc_dir / Path(rel).name
        if sub.is_dir():
            subfolder_files[rel] = sorted(p.name for p in sub.iterdir() if p.is_file())

    # Record whether Technical contains the required ReadMe describing the data
    # source. Blocking later turns a missing ReadMe into a batch stop.
    readme_present = readme_filename in subfolder_files.get(TECHNICAL, [])

    return IntakeManifest(
        survey_id=survey_id,
        survey_identifier_ok=survey_identifier_ok,
        folder_context=folder_context,
        files=files,
        subfolder_files=subfolder_files,
        readme_present=readme_present,
    )
