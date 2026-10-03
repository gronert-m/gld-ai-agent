"""Step 2.1 - Intake.

Scans one survey's ``Doc`` folder, lists the files that sit DIRECTLY in ``Doc/``
(the intake set), and reads the survey identity from the parent folder name with
a NEW master-aware parser (the vendored GLD_ROOT_RE only matches harmonized
names, so it is not reused here).

When the caller passes the contracts, the intake set also takes the files
inside ``Doc/Questionnaires`` and ``Doc/Technical`` whose names do NOT follow
the filing convention (``unfile.is_gffs_aligned``, the same rule filing builds
names by). Such a file was placed by hand and cannot be trusted as filed: it
joins the intake set with its ``location`` recorded, so the classifier types
it and the run can propose a rename in place or a move. A file whose name
already follows the convention counts as filed and is never classified.

Read-only: nothing is written, moved, renamed, or deleted.

CHANGED (2026-10-03, household list): a file named household-heads.csv never
joins the intake set, so the doc check never reads it or sends its text to
the classifier. The file holds the hhid and the pid that the relationharm head
rule wrote. Owner, 2026-10-03: "the household id should he stored somewhere
but not in the output".
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from vendored import sha256_file

# The guard of household-heads.csv lives in Codes/readiness. It is appended
# to the path, so no module of Codes/readiness takes the place of a module
# of this folder.
_READINESS = str(Path(__file__).resolve().parents[1] / "readiness")
if _READINESS not in sys.path:
    sys.path.append(_READINESS)

import household_guard  # noqa: E402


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
    # Where intake found the file: "Doc" for the top of Doc, or
    # QUESTIONNAIRES / TECHNICAL for a subfolder file taken into intake.
    location: str = "Doc"


@dataclass
class IntakeManifest:
    survey_id: str | None
    survey_identifier_ok: bool
    folder_context: str | None  # "master" | "harmonized" | None
    files: list[FileRecord]
    subfolder_files: dict[str, list[str]] = field(default_factory=dict)
    readme_present: bool = False
    # TECHNICAL, QUESTIONNAIRES, "Doc", or None when it is nowhere in Doc.
    readme_location: str | None = None
    # "Doc/<sub>/<name>" for each non-conforming subfolder file NOT taken
    # into intake because a file of the same name sits at the top of Doc.
    # Every map downstream keys rows by file name, so the pair cannot both
    # be rows; the screen names the held one instead of going quiet.
    location_conflicts: list[str] = field(default_factory=list)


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


def scan(doc_dir: Path | str, readme_filename: str,
         contracts: object | None = None) -> IntakeManifest:
    """Scan a survey ``Doc`` folder into an IntakeManifest.

    ``doc_dir`` is the path to the ``Doc`` folder itself. The survey identity is
    read from ``doc_dir``'s PARENT folder name. ``readme_filename`` comes from
    the provenance_readme contract.

    ``contracts`` turns on the subfolder sweep: a file inside one of the two
    Doc subfolders whose name does not follow the filing convention joins the
    intake set with its ``location`` recorded. Without ``contracts`` the
    convention cannot be judged, so the intake set stays the top of Doc only,
    exactly as before.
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
        if child.is_file() and not household_guard.refused(child, child.resolve()):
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

    # WHERE the ReadMe is, not merely whether it is in the right place. A
    # ReadMe sitting at the top of Doc is not missing: it exists and only
    # has to move, and blocking the batch over it would send a person off
    # to write a file they already have.
    readme_present = readme_filename in subfolder_files.get(TECHNICAL, [])
    if readme_present:
        readme_location = TECHNICAL
    elif any(f.name == readme_filename for f in files):
        readme_location = "Doc"
    elif readme_filename in subfolder_files.get(QUESTIONNAIRES, []):
        readme_location = QUESTIONNAIRES
        # The one file taken from a subfolder. Intake is otherwise the top
        # of Doc only, and that is deliberate. This is the exception because
        # the ReadMe's home is fixed by contract: a copy in Questionnaires
        # is in the wrong place, and without a record here nothing downstream
        # can move it, so it would sit there being reported forever.
        stray = doc_dir / Path(QUESTIONNAIRES).name / readme_filename
        if stray.is_file():
            files.append(
                FileRecord(
                    path=str(stray.resolve()),
                    name=stray.name,
                    sha256=sha256_file(stray),
                    size=stray.stat().st_size,
                    ext=stray.suffix.lower(),
                    location=QUESTIONNAIRES,
                )
            )
            files.sort(key=lambda f: f.name)
    else:
        readme_location = None

    # The subfolder sweep: a hand-placed file whose name does not follow
    # the filing convention is treated as UNFILED. It joins the intake set
    # so the classifier types it and the run can propose a rename in place
    # or a move. Alignment is judged by unfile.is_gffs_aligned, the same
    # rule filing builds names by, never by a new pattern. The sweep needs
    # a parsed survey id: with none, no name can be judged or built, and
    # the folder answer already tells the person to rename the folder.
    location_conflicts: list[str] = []
    if contracts is not None and survey_id is not None:
        # Imported late: unfile imports this module, and a top-level
        # import here would make the cycle real.
        import unfile  # noqa: PLC0415

        taken = {f.name for f in files}
        for rel in (QUESTIONNAIRES, TECHNICAL):
            sub = doc_dir / Path(rel).name
            if not sub.is_dir():
                continue
            for child in sorted(sub.iterdir(), key=lambda p: p.name):
                if child.is_symlink():
                    # A symlink can pull in bytes from outside the
                    # reviewed tree, so it is never read or classified
                    # here. The promotion holds and reports it by name.
                    continue
                if not child.is_file() or child.name == readme_filename:
                    # The ReadMe is settled by its own contract rules
                    # above; it never enters the sweep.
                    continue
                if household_guard.refused(child, child.absolute()):
                    continue
                if unfile.is_gffs_aligned(child.name, survey_id, contracts):
                    continue
                if child.name in taken:
                    # Every map downstream keys rows by file name, so a
                    # subfolder file that shares a name with an intake
                    # file cannot become a row. It is named for the
                    # screen instead of being silently skipped.
                    location_conflicts.append(f"{rel}/{child.name}")
                    continue
                taken.add(child.name)
                files.append(
                    FileRecord(
                        path=str(child.resolve()),
                        name=child.name,
                        sha256=sha256_file(child),
                        size=child.stat().st_size,
                        ext=child.suffix.lower(),
                        location=rel,
                    )
                )
        files.sort(key=lambda f: f.name)

    return IntakeManifest(
        survey_id=survey_id,
        survey_identifier_ok=survey_identifier_ok,
        folder_context=folder_context,
        files=files,
        subfolder_files=subfolder_files,
        readme_present=readme_present,
        readme_location=readme_location,
        location_conflicts=location_conflicts,
    )
