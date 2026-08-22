"""Step 2.1 - Intake.

Scans one survey's ``Doc`` folder, lists the files that sit DIRECTLY in ``Doc/``
(the intake set), and reads the survey identity from the parent folder name with
a NEW master-aware parser (the vendored GLD_ROOT_RE only matches harmonized
names, so it is not reused here).

Read-only: nothing is written, moved, renamed, or deleted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from vendored import sha256_file


# Master-aware folder-name parser.
#   CCC_YYYY_SurveyName_V##_M                     -> master
#   CCC_YYYY_SurveyName_V##_M_V##_A_GLD           -> harmonized
# SurveyName uses the GFFS allowed characters [A-Za-z0-9-] (no underscore),
# which makes the split unambiguous. The trailing _V##_A_GLD group is optional.
FOLDER_RE = re.compile(
    r"^(?P<country>[A-Z]{3})_(?P<year>\d{4})_(?P<survey>[A-Za-z0-9-]+)"
    r"_V(?P<vermast>\d+)_M(?:_V(?P<veralt>\d+)_A_GLD)?$"
)

# The two Doc destinations, relative to Doc/.
QUESTIONNAIRES = "Doc/Questionnaires"
TECHNICAL = "Doc/Technical"


@dataclass(frozen=True)
class FileRecord:
    path: str
    name: str
    sha256: str
    size: int
    ext: str


@dataclass
class IntakeManifest:
    survey_id: str | None
    survey_identifier_ok: bool
    folder_context: str | None  # "master" | "harmonized" | None
    files: list[FileRecord]
    subfolder_files: dict[str, list[str]] = field(default_factory=dict)
    readme_present: bool = False


def parse_folder_name(name: str) -> tuple[str | None, str | None]:
    """Parse a survey folder name.

    Returns (survey_id, folder_context) where survey_id is "CCC_YYYY_Survey"
    and folder_context is "master" or "harmonized". Returns (None, None) when
    the name does not parse.
    """
    match = FOLDER_RE.fullmatch(name)
    if not match:
        return None, None
    survey_id = f"{match.group('country')}_{match.group('year')}_{match.group('survey')}"
    context = "harmonized" if match.group("veralt") is not None else "master"
    return survey_id, context


def scan(doc_dir: Path | str, readme_filename: str) -> IntakeManifest:
    """Scan a survey ``Doc`` folder into an IntakeManifest.

    ``doc_dir`` is the path to the ``Doc`` folder itself. The survey identity is
    read from ``doc_dir``'s PARENT folder name. ``readme_filename`` comes from
    the provenance_readme contract.
    """
    doc_dir = Path(doc_dir)
    if not doc_dir.is_dir():
        raise FileNotFoundError(f"Doc folder not found: {doc_dir}")

    parent_name = doc_dir.parent.name
    survey_id, folder_context = parse_folder_name(parent_name)
    survey_identifier_ok = survey_id is not None

    # Intake set: files directly in Doc/, sorted by name. No recursion.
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

    # The two Doc subfolders (names only) for the blocking evaluator.
    subfolder_files: dict[str, list[str]] = {QUESTIONNAIRES: [], TECHNICAL: []}
    for rel in (QUESTIONNAIRES, TECHNICAL):
        sub = doc_dir / Path(rel).name
        if sub.is_dir():
            subfolder_files[rel] = sorted(p.name for p in sub.iterdir() if p.is_file())

    readme_present = readme_filename in subfolder_files.get(TECHNICAL, [])

    return IntakeManifest(
        survey_id=survey_id,
        survey_identifier_ok=survey_identifier_ok,
        folder_context=folder_context,
        files=files,
        subfolder_files=subfolder_files,
        readme_present=readme_present,
    )
