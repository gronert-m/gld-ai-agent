"""Shared test support: path setup and fixture locations."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE_DIR))

FIXTURES = MODULE_DIR / "fixtures"
SURVEY_ROOT = FIXTURES / "GEO_2024_LFS_V01_M"
DOC_DIR = SURVEY_ROOT / "Doc"
RESPONSES = FIXTURES / "responses.json"
GROUND_TRUTH = FIXTURES / "ground_truth.json"

# Clean write-path fixture (no collisions, no pre-existing targets).
CLEAN_ROOT = FIXTURES / "clean"
CLEAN_SURVEY = CLEAN_ROOT / "GEO_2024_LFS_V01_M"
CLEAN_DOC = CLEAN_SURVEY / "Doc"
CLEAN_RESPONSES = CLEAN_ROOT / "responses.json"
CLEAN_GROUND_TRUTH = CLEAN_ROOT / "ground_truth.json"


def ensure_fixtures() -> None:
    """Generate fixtures if they are missing (idempotent)."""
    if not (DOC_DIR / "empty.pdf").exists() or not RESPONSES.exists():
        import make_fixtures
        make_fixtures.main()


# The doc check expects these filing folders under Doc, and make_fixtures
# builds both. Git stores files and not folders, so a fresh clone has no
# empty Questionnaires folder. A test that files into it then fails on a
# new machine and passes on a checkout where an earlier run left the folder.
# Technical holds a tracked ReadMe, so git keeps it today. It stays in the
# list so that the folder survives if the ReadMe leaves the fixture.
FILING_FOLDERS = ("Questionnaires", "Technical")


def ensure_clean_fixtures() -> None:
    """Generate the clean write-path fixture if missing (idempotent).

    It also makes the filing folders. A test that reads the committed fixture
    directly then sees the layout that make_fixtures builds.
    """
    if not (CLEAN_DOC / "GEO_2024_LFS_annual_report.pdf").exists() or not CLEAN_RESPONSES.exists():
        import make_fixtures
        make_fixtures.build_clean_fixture()
    for folder in FILING_FOLDERS:
        (CLEAN_DOC / folder).mkdir(parents=True, exist_ok=True)


def copy_clean_survey(base: Path) -> Path:
    """Copy the clean survey tree into ``base`` and return the copied survey root.

    The copy is what the write-path tests operate on; the committed fixture
    files are never touched. The returned path is the survey root (its ``Doc``
    folder is ``<returned>/Doc``).

    Copy the clean fixture only through this helper. A direct
    ``shutil.copytree`` of ``CLEAN_SURVEY`` can give a copy with no
    Questionnaires folder, because git does not keep that empty folder.
    """
    ensure_clean_fixtures()
    dest_survey = base / "GEO_2024_LFS_V01_M"
    shutil.copytree(CLEAN_SURVEY, dest_survey)
    for folder in FILING_FOLDERS:
        (dest_survey / "Doc" / folder).mkdir(parents=True, exist_ok=True)
    return dest_survey


def copy_survey_with_parent(base: Path, parent_name: str) -> Path:
    """Copy the fixture Doc tree under a differently-named parent folder.

    Returns the path to the copied Doc directory. Used to exercise the
    bad-parent-name (unparseable) case without touching the real fixture.
    """
    ensure_fixtures()
    dest_parent = base / parent_name
    dest_doc = dest_parent / "Doc"
    shutil.copytree(DOC_DIR, dest_doc)
    return dest_doc
