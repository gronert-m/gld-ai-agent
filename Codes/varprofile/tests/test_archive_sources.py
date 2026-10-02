"""Tests that no label source comes from Data/Archive or Doc/Archive.

GFFS keeps retired data in Data/Archive and the originals of converted
documents in Doc/Archive. A label in those folders describes an earlier
delivery, so the completeness check must not use it. A verifier found that
an archived ind.sav closed four gaps in the delivered ind.dta.

The rule under test: a path is archived when a folder in it, below the
survey root, is named archive in any capitals and its parent is named Data
or Doc in any capitals.

Every test runs in both directions. A source in an archive closes nothing
and is never opened or listed. The same source in Data/Original or
Doc/Technical closes the gaps, which proves that the source is real
evidence and that the first direction does not pass by accident.

Three detectors watch the archive folders:

1. An audit hook records Python-level opens (open, Path.read_text,
   ElementTree.iterparse) and folder listings (os.scandir, os.listdir).
2. Wrappers around pyreadstat.read_dta and pyreadstat.read_sav record the
   reads that the C library does. No audit event reports those.
3. The report itself names every source that contributed.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import completeness  # noqa: E402
import label_sources  # noqa: E402

try:
    import pandas as pd  # noqa: E402
    import pyreadstat  # noqa: E402

    CAN_WRITE_DATA = True
except Exception:  # pragma: no cover - depends on the machine
    CAN_WRITE_DATA = False

MASTER = "GEO_2024_LFS_V01_M"
HARMONIZED = MASTER + "_V01_A_GLD"

VARIABLE_LABELS = {"pid": "Person id", "hhid": "Household id",
                   "age": "Age in years", "sex": "Sex of the person"}
SEX_LABELS = {1: "Male", 2: "Female"}
# The delivered ind.dta has no labels. pid and hhid lack a variable label,
# age lacks a variable label, and sex lacks both kinds.
OPEN_GAPS = 4


# --- the detectors ---------------------------------------------------------

class _Events:
    """What the audit hook saw while a recorder was active."""

    active = False
    opens: list[str] = []
    listings: list[str] = []


def _as_text(value) -> str | None:
    if isinstance(value, int):
        return None
    try:
        return os.fsdecode(value)
    except TypeError:
        return None


def _audit(event: str, args: tuple) -> None:
    # An audit hook cannot be removed, so it does nothing while no test
    # records. It only stores strings; the paths are resolved later.
    if not _Events.active or not args:
        return
    if event == "open":
        text = _as_text(args[0])
        if text is not None:
            _Events.opens.append(text)
    elif event in ("os.scandir", "os.listdir"):
        text = _as_text(args[0])
        if text is not None:
            _Events.listings.append(text)


sys.addaudithook(_audit)


class Recorder:
    """Records the opens, listings and dataset reads during one block."""

    def __init__(self) -> None:
        self.reads: list[str] = []
        self._patches = []

    def __enter__(self) -> "Recorder":
        _Events.opens = []
        _Events.listings = []
        for name in (("read_dta", "read_sav") if CAN_WRITE_DATA else ()):
            original = getattr(pyreadstat, name)

            def wrapper(path, *args, _original=original, **kwargs):
                self.reads.append(os.fsdecode(path))
                return _original(path, *args, **kwargs)

            patch = mock.patch.object(pyreadstat, name, new=wrapper)
            patch.start()
            self._patches.append(patch)
        _Events.active = True
        return self

    def __exit__(self, *exc) -> None:
        _Events.active = False
        for patch in self._patches:
            patch.stop()
        self.opens = list(_Events.opens)
        self.listings = list(_Events.listings)

    @staticmethod
    def _below(paths: list[str], folders: list[Path]) -> list[str]:
        roots = [os.path.realpath(folder) for folder in folders]
        hits = []
        for path in paths:
            real = os.path.realpath(path)
            if any(real == root or real.startswith(root + os.sep) for root in roots):
                hits.append(real)
        return sorted(set(hits))

    def touched(self, folders: list[Path]) -> dict[str, list[str]]:
        """Every read, open and listing at or below one of ``folders``."""
        return {"reads": self._below(self.reads, folders),
                "opens": self._below(self.opens, folders),
                "listings": self._below(self.listings, folders)}


NOTHING = {"reads": [], "opens": [], "listings": []}


# --- the survey ------------------------------------------------------------

def person_frame():
    rows = 40
    return pd.DataFrame({
        "pid": list(range(1, rows + 1)),
        "hhid": [1 + i // 2 for i in range(rows)],
        "age": [15 + (i * 7) % 60 for i in range(rows)],
        "sex": [1 + i % 2 for i in range(rows)],
    })


def make_survey(base: Path) -> tuple[Path, Path, Path]:
    """(survey folder, master folder, delivered dataset) with open gaps."""
    survey = base / "GEO_2024_LFS"
    master = survey / MASTER
    for folder in ("Data/Stata", "Data/Original", "Doc/Questionnaires",
                   "Doc/Technical", "Programs"):
        (master / folder).mkdir(parents=True, exist_ok=True)
    (survey / HARMONIZED / "Work").mkdir(parents=True)
    dataset = master / "Data" / "Stata" / "ind.dta"
    pyreadstat.write_dta(person_frame(), str(dataset))
    return survey, master, dataset


def write_sav(folder: Path) -> str:
    pyreadstat.write_sav(person_frame(), str(folder / "ind.sav"),
                         column_labels=VARIABLE_LABELS,
                         variable_value_labels={"sex": SEX_LABELS})
    return "ind.sav"


def write_dta(folder: Path) -> str:
    pyreadstat.write_dta(person_frame(), str(folder / "ind.dta"),
                         column_labels=VARIABLE_LABELS,
                         variable_value_labels={"sex": SEX_LABELS})
    return "ind.dta"


def write_sps(folder: Path) -> str:
    (folder / "labels.sps").write_text(
        "VARIABLE LABELS pid 'Person id' /hhid 'Household id'\n"
        " /age 'Age in years' /sex 'Sex of the person'.\n"
        "VALUE LABELS sex 1 'Male' 2 'Female'.\n", encoding="utf-8")
    return "labels.sps"


def write_do(folder: Path) -> str:
    (folder / "labels.do").write_text(
        'label variable pid "Person id"\n'
        'label variable hhid "Household id"\n'
        'label variable age "Age in years"\n'
        'label variable sex "Sex of the person"\n'
        'label define sexlbl 1 "Male" 2 "Female"\n'
        "label values sex sexlbl\n", encoding="utf-8")
    return "labels.do"


def write_ddi(folder: Path) -> str:
    variables = "".join(
        f'<var name="{name}"><labl>{label}</labl></var>'
        for name, label in VARIABLE_LABELS.items() if name != "sex")
    (folder / "ind_ddi.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<codeBook xmlns="ddi:codebook:2_5"><dataDscr>'
        f"{variables}"
        '<var name="sex"><labl>Sex of the person</labl>'
        "<catgry><catValu>1</catValu><labl>Male</labl></catgry>"
        "<catgry><catValu>2</catValu><labl>Female</labl></catgry>"
        "</var></dataDscr></codeBook>", encoding="utf-8")
    return "ind_ddi.xml"


# kind -> (writer, the report key that names a used source)
SOURCES = {
    "sav": (write_sav, "source_file_checked"),
    "dta": (write_dta, "source_file_checked"),
    "sps": (write_sps, "sps_files_read"),
    "do": (write_do, "command_files_read"),
    "ddi": (write_ddi, "ddi_files_read"),
}

# Archive folders, in the capitals a person may give them. On a disk that
# ignores case each spelling gets its own survey.
ARCHIVES = ("Data/Archive", "Doc/Archive", "data/archive", "DOC/ARCHIVE")


def named(summary: dict, key: str) -> str:
    value = summary.get(key)
    if isinstance(value, list):
        return "; ".join(value)
    return value or ""


@unittest.skipUnless(CAN_WRITE_DATA, "pandas and pyreadstat are needed to write the datasets")
class SurveyCase(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.count = 0

    def fresh(self) -> tuple[Path, Path, Path]:
        self.count += 1
        base = self.tmp / f"s{self.count}"
        base.mkdir()
        return make_survey(base)

    @staticmethod
    def make_archive(master: Path, archive: str) -> Path:
        """Make ``archive`` below the master folder with the capitals given.

        The master folder already has Data and Doc. For a spelling such as
        data/archive, the existing folder is renamed first, because a disk
        that ignores case cannot hold Data and data side by side.
        """
        top, below = archive.split("/")
        current = next(child for child in master.iterdir()
                       if child.name.casefold() == top.casefold())
        if current.name != top:
            temporary = master / (top + "_renaming")
            current.rename(temporary)
            temporary.rename(master / top)
        folder = master / top / below
        folder.mkdir()
        return folder

    @staticmethod
    def delivered(master: Path) -> Path:
        """The delivered ind.dta, whatever the Data folder is called now."""
        data = next(child for child in master.iterdir()
                    if child.name.casefold() == "data")
        return data / "Stata" / "ind.dta"


class TestTheArchivedSourceClosesNothing(SurveyCase):
    """One source at a time: archived, it is not used and not touched."""

    def check_archived(self, kind: str, archive: str) -> None:
        writer, key = SOURCES[kind]
        survey, master, _ = self.fresh()
        folder = self.make_archive(master, archive)
        dataset = self.delivered(master)
        name = writer(folder)

        with Recorder() as recorder:
            summary = completeness.check(survey, dataset)

        self.assertEqual(OPEN_GAPS, summary["counts"]["unresolved"])
        self.assertEqual(0, summary["counts"]["closed_by_exact_source"])
        self.assertNotIn(name, named(summary, key))
        self.assertEqual(NOTHING, recorder.touched([folder]))
        # The delivered dataset itself was read, so the detector works.
        self.assertIn(os.path.realpath(dataset),
                      [os.path.realpath(p) for p in recorder.reads])

    def check_control(self, kind: str, folder_name: str) -> None:
        writer, key = SOURCES[kind]
        survey, master, dataset = self.fresh()
        folder = master / folder_name
        name = writer(folder)

        with Recorder() as recorder:
            summary = completeness.check(survey, dataset)

        self.assertEqual(0, summary["counts"]["unresolved"], summary["counts"])
        self.assertEqual(OPEN_GAPS, summary["counts"]["closed_by_exact_source"])
        self.assertIn(name, named(summary, key))
        touched = recorder.touched([folder / name])
        self.assertTrue(touched["reads"] or touched["opens"], touched)

    def test_each_archived_source_closes_nothing(self) -> None:
        for kind in SOURCES:
            for archive in ARCHIVES:
                with self.subTest(kind=kind, archive=archive):
                    self.check_archived(kind, archive)

    def test_the_same_source_in_data_original_closes_every_gap(self) -> None:
        for kind in SOURCES:
            with self.subTest(kind=kind):
                self.check_control(kind, "Data/Original")

    def test_the_same_source_in_doc_technical_closes_every_gap(self) -> None:
        for kind in SOURCES:
            with self.subTest(kind=kind):
                self.check_control(kind, "Doc/Technical")


class TestEveryArchivedSourceAtOnce(SurveyCase):
    """The verifier's case: all sources archived together, then placed in
    the delivery folders together."""

    def fill(self, folder: Path) -> list[str]:
        folder.mkdir(parents=True, exist_ok=True)
        return [writer(folder) for writer, _ in SOURCES.values()]

    def test_archived_sources_are_not_opened_and_close_nothing(self) -> None:
        survey, master, dataset = self.fresh()
        data_archive = master / "Data" / "Archive"
        doc_archive = master / "Doc" / "Archive"
        self.fill(data_archive)
        self.fill(doc_archive)
        (doc_archive / "codebook.pdf").write_bytes(b"%PDF-1.4 retired")

        with Recorder() as recorder:
            summary = completeness.check(survey, dataset)

        self.assertEqual(OPEN_GAPS, summary["counts"]["unresolved"])
        self.assertEqual(0, summary["counts"]["closed_by_exact_source"])
        self.assertEqual(0, summary["counts"]["recovered_from_source_file"])
        self.assertIsNone(summary["source_file_checked"])
        self.assertEqual([], summary["command_files_read"])
        self.assertEqual([], summary["sps_files_read"])
        self.assertEqual([], summary["ddi_files_read"])
        self.assertEqual([], summary["candidate_documents"])
        self.assertEqual(NOTHING, recorder.touched([data_archive, doc_archive]))
        # The walk did list the delivery folders, so the listing detector
        # is live.
        self.assertTrue(recorder.touched([master / "Data" / "Stata"])["listings"])

    def test_the_same_sources_in_data_original_close_the_gaps(self) -> None:
        survey, master, dataset = self.fresh()
        self.fill(master / "Data" / "Original")
        (master / "Doc" / "Technical" / "codebook.pdf").write_bytes(b"%PDF-1.4")

        with Recorder() as recorder:
            summary = completeness.check(survey, dataset)

        self.assertEqual(0, summary["counts"]["unresolved"])
        self.assertEqual(OPEN_GAPS, summary["counts"]["closed_by_exact_source"])
        # The command file is harvested first and closes every gap, so the
        # later sources are not needed.
        self.assertEqual([f"{MASTER}/Data/Original/labels.do"],
                         summary["command_files_read"])
        self.assertTrue(recorder.touched([master / "Data" / "Original"])["opens"])


class TestDocumentCandidates(SurveyCase):
    """find_document_sources ranks names only. Doc/Archive is not searched."""

    def test_an_archived_codebook_is_not_a_candidate(self) -> None:
        for archive in ("Doc/Archive", "Data/Archive", "doc/archive"):
            with self.subTest(archive=archive):
                survey, master, _ = self.fresh()
                folder = self.make_archive(master, archive)
                dataset = self.delivered(master)
                (folder / "codebook.pdf").write_bytes(b"%PDF-1.4")
                with Recorder() as recorder:
                    summary = completeness.check(survey, dataset)
                self.assertEqual([], summary["candidate_documents"])
                self.assertEqual(NOTHING, recorder.touched([folder]))

    def test_the_same_codebook_in_doc_technical_is_a_candidate(self) -> None:
        survey, master, dataset = self.fresh()
        (master / "Doc" / "Technical" / "codebook.pdf").write_bytes(b"%PDF-1.4")
        summary = completeness.check(survey, dataset)
        self.assertEqual([f"{MASTER}/Doc/Technical/codebook.pdf"],
                         [entry["file"] for entry in summary["candidate_documents"]])


class TestTheDatasetsTheCommandLineChecks(SurveyCase):
    """main() checks every .dta in a Data/Stata folder, never an archived one."""

    def test_an_old_delivery_in_data_archive_is_not_checked(self) -> None:
        survey, master, dataset = self.fresh()
        old = master / "Data" / "Archive" / "2022_delivery" / "Data" / "Stata"
        old.mkdir(parents=True)
        write_dta(old)
        with Recorder() as recorder:
            found = completeness.find_stata_datasets(survey.resolve())
        self.assertEqual([dataset.resolve()], [p.resolve() for p in found])
        self.assertEqual(NOTHING, recorder.touched([master / "Data" / "Archive"]))

    def test_the_same_tree_outside_an_archive_is_checked(self) -> None:
        survey, master, dataset = self.fresh()
        old = master / "Data" / "Original" / "2022_delivery" / "Data" / "Stata"
        old.mkdir(parents=True)
        write_dta(old)
        found = completeness.find_stata_datasets(survey.resolve())
        self.assertEqual(sorted([dataset.resolve(), (old / "ind.dta").resolve()]),
                         sorted(p.resolve() for p in found))


class TestHarvestFolder(unittest.TestCase):
    """label_sources.harvest_folder skips both archives and reads the rest."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    @staticmethod
    def command(folder: Path, name: str, variable: str) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(f'label variable {variable} "from {name}"\n',
                                   encoding="utf-8")

    def build(self, data: str, doc: str, archive: str) -> Path:
        # A number names the root, because a disk that ignores case would
        # give two spellings of one name the same folder.
        root = self.tmp / f"survey{len(list(self.tmp.iterdir()))}"
        # Archived: must not be read.
        self.command(root / data / archive, "retired.do", "retired_data")
        self.command(root / data / archive / "2022" / "Programs", "deep.do",
                     "retired_deep")
        self.command(root / doc / archive, "original.do", "retired_doc")
        # Current: must be read.
        self.command(root / doc / "Technical", "tech.do", "tech")
        (root / data / "Original").mkdir(parents=True, exist_ok=True)
        (root / data / "Original" / "layout.dct").write_text(
            '  int orig %2f "from layout.dct"\n', encoding="utf-8")
        # Named archive, but not below Data or Doc: the rule does not apply.
        self.command(root / "Programs" / archive, "prog.do", "programs_archive")
        # CHANGED (2026-10-02, the ready-items build): Data/Stata/archive was
        # read as a current folder. The owner: "In creating an archive, it
        # should be possible to create for Data/Original/Archive and
        # Data/Stata/Archive". It is an archive now and is not read. A
        # deeper archive folder below Data/Stata is still read.
        self.command(root / data / "Stata" / archive, "stata.do", "stata_archive")
        self.command(root / data / "Original" / archive, "orig_old.do",
                     "original_archive")
        self.command(root / data / "Stata" / "2022" / archive, "deep_stata.do",
                     "stata_deeper_archive")
        # Named like archive, but not archive: the rule does not apply.
        self.command(root / data / "Archives", "plural.do", "plural")
        return root

    def test_the_archives_are_skipped_and_the_rest_is_read(self) -> None:
        for data, doc, archive in (("Data", "Doc", "Archive"),
                                   ("data", "doc", "archive"),
                                   ("DATA", "DOC", "ARCHIVE")):
            with self.subTest(spelling=(data, doc, archive)):
                root = self.build(data, doc, archive)
                with Recorder() as recorder:
                    harvest, read = label_sources.harvest_folder(root)
                self.assertEqual(sorted([
                    f"{data}/Archives/plural.do",
                    f"{data}/Original/layout.dct",
                    f"{data}/Stata/2022/{archive}/deep_stata.do",
                    f"{doc}/Technical/tech.do",
                    f"Programs/{archive}/prog.do",
                ]), sorted(Path(p).as_posix() for p in read))
                for variable in ("tech", "orig", "programs_archive",
                                 "stata_deeper_archive", "plural"):
                    self.assertIn(variable, harvest.variable_labels)
                for variable in ("retired_data", "retired_deep", "retired_doc",
                                 "stata_archive", "original_archive"):
                    self.assertNotIn(variable, harvest.variable_labels)
                self.assertEqual(NOTHING, recorder.touched(
                    [root / data / archive, root / doc / archive,
                     root / data / "Stata" / archive,
                     root / data / "Original" / archive]))

    def test_the_order_matches_a_sorted_rglob_without_the_archives(self) -> None:
        root = self.build("Data", "Doc", "Archive")
        expected = [path for path in sorted(root.rglob("*"))
                    if not label_sources.is_archived(root, path)]
        self.assertEqual(expected, label_sources.walk_unarchived(root))


class TestTheRule(unittest.TestCase):
    """is_archived in both directions."""

    ROOT = Path("/survey/GEO_2024_LFS")

    def test_archived_paths(self) -> None:
        for rel in (f"{MASTER}/Data/Archive",
                    f"{MASTER}/Data/Archive/ind.sav",
                    f"{MASTER}/Doc/Archive/Q-GEO-2024.doc",
                    f"{MASTER}/data/archive/x.dta",
                    f"{MASTER}/DOC/ARCHIVE/x.pdf",
                    f"{HARMONIZED}/Doc/Archive/x.pdf",
                    f"{MASTER}/Data/Archive/old/Data/Stata/ind.dta",
                    "Data/Archive/x.do",
                    # The owner, 2026-10-02: "it should be possible to
                    # create for Data/Original/Archive and Data/Stata/Archive".
                    f"{MASTER}/Data/Stata/archive/x.dta",
                    f"{MASTER}/Data/Original/ARCHIVE/x.sps",
                    "Data/Stata/Archive/x.do"):
            with self.subTest(rel=rel):
                self.assertTrue(label_sources.is_archived(self.ROOT, self.ROOT / rel))

    def test_current_paths(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): Data/Stata/archive/x.dta
        # was a current path. It is archived now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"), so test_archived_paths holds it. A deeper
        # archive folder and a Stata/Archive outside Data stay current.
        for rel in (f"{MASTER}/Data/Stata/ind.dta",
                    f"{MASTER}/Data/Archives/x.dta",
                    f"{MASTER}/Data/old_archive/x.dta",
                    f"{MASTER}/Data/Stata/2022/archive/x.dta",
                    f"{MASTER}/Work/Stata/Archive/x.do",
                    f"{MASTER}/Programs/archive/x.do",
                    f"{MASTER}/Work/Data/archived/x.do",
                    f"{MASTER}/Archive/x.do",
                    f"{MASTER}/Doc/Technical/archive.pdf/x"):
            with self.subTest(rel=rel):
                self.assertFalse(label_sources.is_archived(self.ROOT, self.ROOT / rel))

    def test_the_root_can_be_the_parent(self) -> None:
        root = Path("/survey/GEO_2024_LFS") / MASTER / "Data"
        self.assertTrue(label_sources.is_archived(root, root / "Archive" / "x.dta"))

    def test_only_folders_below_the_root_count(self) -> None:
        root = Path("/survey/GEO_2024_LFS") / MASTER / "Data" / "Archive"
        self.assertFalse(label_sources.is_archived(root, root / "x.dta"))
        self.assertFalse(label_sources.is_archived(root, Path("/elsewhere/Data/Archive/x")))


if __name__ == "__main__":
    unittest.main()
