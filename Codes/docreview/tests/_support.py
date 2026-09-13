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


# The filing destinations the clean fixture must always have. Git stores
# files, not folders, so an empty destination folder never reaches a
# fresh clone. A test that writes into one then fails on a new machine
# and passes on a checkout where an earlier run left the folder behind.
FILING_FOLDERS = ("Questionnaires", "Technical")


def ensure_clean_fixtures() -> None:
    """Generate the clean write-path fixture if missing (idempotent)."""
    if not (CLEAN_DOC / "GEO_2024_LFS_annual_report.pdf").exists() or not CLEAN_RESPONSES.exists():
        import make_fixtures
        make_fixtures.build_clean_fixture()
    for folder in FILING_FOLDERS:
        (CLEAN_DOC / folder).mkdir(parents=True, exist_ok=True)


def copy_clean_survey(base: Path) -> Path:
    """Copy the clean survey tree into ``base`` and return the copied survey root.

    The copy is what the write-path tests operate on; the committed fixture is
    never touched. The returned path is the survey root (its ``Doc`` folder is
    ``<returned>/Doc``).
    """
    ensure_clean_fixtures()
    dest_survey = base / "GEO_2024_LFS_V01_M"
    shutil.copytree(CLEAN_SURVEY, dest_survey)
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
