"""Tests for the archive rule in a chat rooted at a folder of many surveys.

Added 2026-10-07 (archive rule). The owner, 2026-10-07: "If many surveys
then we need to specify where... bec it just needs to know the folder
structure... if i say add doc/technical/arhicve in all surveys then it
should know that. If not all surbeys, it should ask back, what country do
you want me to add it".

So a chat rooted at a folder of many surveys never guesses the survey. The
code finds the surveys by the GLD layout (<root>/<country>/<survey>/<master>).
create_folder takes "all" or the names the person gives, and makes the
folder inside the master folder of each survey. A request that names no
survey gets a question back, and nothing changes. A place in no survey of
the layout never gets a new archive folder.

Each part is tested in both directions. All folders and names are invented.
No model call and no network call. The converter is a stub.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import readiness_chat  # noqa: E402
import flag_helpers  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

# CHANGED (2026-10-27, check audit build): every temporary folder of this
# file ends in "-test". A random temporary name can end in "_m", about one
# name in 1,369, and survey_tools._names_survey_folder takes a folder whose
# name ends in _m as a master folder. Then the root of a test is "inside"
# one survey, and a test of a folder of many surveys failed now and then.
# No assertion changed.
TMP_SUFFIX = "-test"

RULE = ("An Archive folder sits directly inside the folder of the files it "
        "holds: Data/Original/Archive, Data/Stata/Archive, "
        "Doc/Technical/Archive or Doc/Questionnaires/Archive.")
NO_TOP = "No tool creates a new Data/Archive or Doc/Archive."
# The invented surveys of the folder of many surveys: country, survey folder,
# master folder.
SURVEYS = (("GEO", "GEO_2024_LFS", "GEO_2024_LFS_V01_M"),
           ("GEO", "GEO_2019_HIES", "GEO_2019_HIES_V02_M"),
           ("ARM", "ARM_2020_LFS", "ARM_2020_LFS_V01_M"))
# Where the round 7 check found a master kept deep below the folder of many
# surveys. None of them is a survey of the folder by the GLD layout.
DEEP = ("Work/data/original/archive", "Work/doc/technical/archive",
        "Programs/data/stata/archive", "Data/Archive", "Doc/Archive")


def tree(root: Path) -> dict[str, bytes | None]:
    """Every file and folder below ``root``, with the bytes of each file.

    CHANGED (2026-10-27, check audit): the run logs of the metadata folder
    are left out. The tools ask now where they refused, and a no is a
    decision that the run log keeps."""
    found: dict[str, bytes | None] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        for name in dirnames:
            found[(here / name).relative_to(root).as_posix()] = None
        for name in filenames:
            if name.endswith(("_log.jsonl", "_log.md")):
                continue
            path = here / name
            found[path.relative_to(root).as_posix()] = path.read_bytes()
    return found


def make_master(master: Path) -> None:
    for sub in ("Data/Original", "Data/Stata", "Doc/Technical",
                "Doc/Questionnaires", "Programs", "Work"):
        (master / sub).mkdir(parents=True, exist_ok=True)


@contextlib.contextmanager
def stubbed_converter():
    """doc_check with a converter that always succeeds and writes the target."""
    dc = survey_tools._load_doc_check()
    assert dc is not None, "the docreview half of the repo is missing"

    def convert(source, target, converter):  # noqa: ARG001
        target.write_text("an invented converted copy")
        return ""

    with mock.patch.object(dc, "converter_for",
                           return_value=("stubconv", None)), \
         mock.patch.object(dc, "convert_one", new=convert):
        yield dc


class ManyCase(unittest.TestCase):
    """A folder of many surveys, base/many, with three invented surveys.

    Each survey has a master folder and a harmonized folder. The chat
    metadata lives outside base/many.
    """

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(suffix=TMP_SUFFIX)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.many = self.base / "many"
        self.masters: dict[str, Path] = {}
        for country, survey, master in SURVEYS:
            folder = self.many / country / survey
            make_master(folder / master)
            (folder / f"{master}_V01_A_GLD" / "Doc" / "Technical").mkdir(
                parents=True)
            self.masters[survey] = folder / master
        self.meta = self.base / "meta"
        self.meta.mkdir()
        self.docs = self.base / "docreview"
        self.docs.mkdir()
        self.tools = SurveyTools(self.many, metadata_dir=self.meta,
                                 docs_dir=self.docs)
        self.asked: list[str] = []
        self.panels: list[str] = []
        panel = mock.patch.object(survey_tools.ui, "confirm_panel",
                                  side_effect=lambda action, lines:
                                  self.panels.append("\n".join(lines)))
        panel.start()
        self.addCleanup(panel.stop)

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"

    def changes(self) -> list[dict]:
        path = self.meta / survey_tools.CHANGES_FILENAME
        if not path.exists():
            return []
        return json.loads(path.read_text())["changes"]


class TestTheLayout(ManyCase):

    def test_the_kind_of_each_root(self) -> None:
        kind = survey_tools._root_kind
        master = self.masters["GEO_2024_LFS"]
        self.assertEqual("many", kind(self.many))
        self.assertEqual("many", kind(self.many / "GEO"))
        self.assertEqual("survey", kind(master.parent))
        self.assertEqual("inside", kind(master))
        self.assertEqual("inside", kind(master / "Data"))
        self.assertEqual("inside", kind(master / "Doc" / "Technical"))

    def test_the_surveys_of_the_folder(self) -> None:
        for deep in DEEP:
            make_master(self.many / deep / "GEO" / "GEO_2023_LFS"
                        / "GEO_2023_LFS_V01_M")
        self.assertEqual(
            ["ARM/ARM_2020_LFS", "GEO/GEO_2019_HIES", "GEO/GEO_2024_LFS"],
            [survey.relative_to(self.many).as_posix()
             for survey in survey_tools._layout_surveys(self.many)])
        self.assertEqual(
            ["GEO_2019_HIES", "GEO_2024_LFS"],
            [survey.name for survey in
             survey_tools._layout_surveys(self.many / "GEO")])


class TestCreateFolderAsksBack(ManyCase):

    def test_a_path_that_names_no_survey_gets_a_question(self) -> None:
        before = tree(self.base)
        out = self.tools.create_folder("Doc/Technical/Archive",
                                       confirm=self.yes)
        self.assertEqual(
            "which survey? This folder holds many surveys, and the tool does "
            "not guess where Doc/Technical/Archive belongs. The surveys here "
            "are: ARM/ARM_2020_LFS, GEO/GEO_2019_HIES, GEO/GEO_2024_LFS. "
            "Name the survey or the country, or say all surveys, and the "
            "folder is made inside the master folder of each. Nothing "
            "changed.", out)
        self.assertEqual([], self.asked)
        self.assertEqual(before, tree(self.base))

    def test_an_unknown_name_gets_a_question(self) -> None:
        before = tree(self.base)
        out = self.tools.create_folder("Doc/Technical/Archive",
                                       confirm=self.yes, surveys="XYZ")
        self.assertTrue(out.startswith(
            "which survey? No survey of this folder matches XYZ. The "
            "surveys here are: ARM/ARM_2020_LFS,"), out)
        self.assertTrue(out.endswith("Nothing changed."), out)
        self.assertEqual([], self.asked)
        self.assertEqual(before, tree(self.base))

    def test_a_country_folder_of_many_surveys_asks_too(self) -> None:
        tools = SurveyTools(self.many / "GEO", metadata_dir=self.meta)
        before = tree(self.base)
        out = tools.create_folder("Doc/Technical/Archive", confirm=self.yes)
        self.assertTrue(out.startswith("which survey?"), out)
        self.assertIn("GEO_2019_HIES, GEO_2024_LFS.", out)
        self.assertEqual(before, tree(self.base))


class TestCreateFolderInTheNamedSurveys(ManyCase):

    def test_all_surveys_get_the_folder_in_the_master(self) -> None:
        old = self.many / "Archive" / "GEO_2010_LFS" / "GEO_2010_LFS_V01_M"
        make_master(old)
        out = self.tools.create_folder("doc/technical/archive",
                                       confirm=self.yes, surveys="all surveys")
        made = [f"{country}/{survey}/{master}/Doc/Technical/Archive"
                for country, survey, master in sorted(SURVEYS)]
        self.assertEqual(
            " ".join(f"created: {name}." for name in made)
            + f" Recorded in {survey_tools.CHANGES_FILENAME}. Nothing was "
            "moved into them.", out)
        self.assertEqual(1, len(self.asked))
        for name in made:
            self.assertIn(name, self.panels[-1])
            self.assertTrue((self.many / name).is_dir())
        # The harmonized folders and the old copy below Archive get nothing.
        for country, survey, master in SURVEYS:
            self.assertFalse((self.many / country / survey
                              / f"{master}_V01_A_GLD" / "Doc" / "Technical"
                              / "Archive").exists())
        self.assertFalse((old / "Doc" / "Technical" / "Archive").exists())
        self.assertFalse((self.many / "Doc").exists())
        self.assertEqual(3, len([c for c in self.changes()
                                 if c["action"] == "create folder"]))

    def test_a_country_code_names_its_surveys(self) -> None:
        out = self.tools.create_folder("Data/Original/Archive",
                                       confirm=self.yes, surveys="GEO")
        self.assertIn("created: GEO/GEO_2019_HIES/GEO_2019_HIES_V02_M/Data/"
                      "Original/Archive.", out)
        self.assertIn("created: GEO/GEO_2024_LFS/GEO_2024_LFS_V01_M/Data/"
                      "Original/Archive.", out)
        self.assertFalse((self.masters["ARM_2020_LFS"] / "Data" / "Original"
                          / "Archive").exists())

    def test_a_survey_and_a_master_name_select_one_each(self) -> None:
        out = self.tools.create_folder(
            "Doc/Questionnaires/Archive", confirm=self.yes,
            surveys="arm_2020_lfs; GEO_2019_HIES_V02_M")
        self.assertIn("created: ARM/ARM_2020_LFS/ARM_2020_LFS_V01_M/Doc/"
                      "Questionnaires/Archive.", out)
        self.assertIn("created: GEO/GEO_2019_HIES/GEO_2019_HIES_V02_M/Doc/"
                      "Questionnaires/Archive.", out)
        self.assertFalse((self.masters["GEO_2024_LFS"] / "Doc"
                          / "Questionnaires" / "Archive").exists())

    def test_an_existing_folder_is_reported_and_the_others_made(self) -> None:
        (self.masters["GEO_2024_LFS"] / "Doc" / "Technical" / "archive").mkdir()
        out = self.tools.create_folder("Doc/Technical/Archive",
                                       confirm=self.yes, surveys="GEO")
        self.assertIn("created: GEO/GEO_2019_HIES/GEO_2019_HIES_V02_M/Doc/"
                      "Technical/Archive.", out)
        self.assertIn("'GEO/GEO_2024_LFS/GEO_2024_LFS_V01_M/Doc/Technical/"
                      "archive' already exists; nothing to do.", out)
        self.assertEqual(["archive"],
                         [name for name in os.listdir(
                             self.masters["GEO_2024_LFS"] / "Doc" / "Technical")
                          if name.casefold() == "archive"])

    # CHANGED (2026-10-27, check audit): the three folders were refused
    # with no question. They are three flags in the one panel now, and a no
    # changes nothing. The owner's rule of 2026-10-01: flag a file
    # operation, and do not restrict it.
    def test_a_new_top_archive_is_refused_in_every_survey(self) -> None:
        before = tree(self.base)
        no = lambda prompt: (self.asked.append(prompt), "no")[1]  # noqa: E731
        out = self.tools.create_folder("Data/Archive", confirm=no,
                                       surveys="all")
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertEqual(3, self.panels[-1].count(
            f"{RULE} {survey_tools.NEW_TOP_ARCHIVE_FLAG}"))
        self.assertIn(flag_helpers.SURE, self.panels[-1])
        self.assertEqual(1, len(self.asked))
        self.assertEqual(before, tree(self.base))

    def test_a_no_changes_nothing(self) -> None:
        """A no is recorded in the metadata folder, and nothing in the
        folder of many surveys changes."""
        before = tree(self.many)
        out = self.tools.create_folder("Doc/Technical/Archive",
                                       confirm=lambda _: "no", surveys="all")
        self.assertIn("did not confirm", out)
        self.assertEqual(before, tree(self.many))

    def test_a_path_that_names_a_survey_needs_no_question(self) -> None:
        out = self.tools.create_folder(
            "GEO/GEO_2024_LFS/Doc/Technical/Archive", confirm=self.yes)
        self.assertIn("created: GEO/GEO_2024_LFS/GEO_2024_LFS_V01_M/Doc/"
                      "Technical/Archive.", out)
        self.assertFalse((self.many / "GEO" / "GEO_2024_LFS" / "Doc")
                         .exists())

    def test_a_path_through_a_master_works_as_before(self) -> None:
        """The other direction: a full path asks no survey."""
        out = self.tools.create_folder(
            "ARM/ARM_2020_LFS/ARM_2020_LFS_V01_M/Doc/Technical/Archive",
            confirm=self.yes)
        self.assertEqual("created: ARM/ARM_2020_LFS/ARM_2020_LFS_V01_M/Doc/"
                         "Technical/Archive. Recorded in "
                         f"{survey_tools.CHANGES_FILENAME}. Nothing was "
                         "moved into it.", out)

    def test_surveys_with_a_path_that_names_a_master_is_refused(self) -> None:
        before = tree(self.base)
        out = self.tools.create_folder(
            "ARM/ARM_2020_LFS/ARM_2020_LFS_V01_M/Doc/Technical/Archive",
            confirm=self.yes, surveys="all")
        self.assertTrue(out.startswith("refusing: the path already names a "
                                       "master or harmonized folder."), out)
        self.assertEqual(before, tree(self.base))

    def test_the_chat_dispatch_passes_surveys(self) -> None:
        schema = next(s for s in survey_tools.tool_schemas()
                      if s["name"] == "create_folder")
        self.assertIn("surveys", schema["input_schema"]["properties"])
        self.assertEqual(["path"], schema["input_schema"]["required"])
        _, dispatch = readiness_chat.build_tools(
            self.meta, None, survey_root=self.many, stage="readiness")
        with mock.patch.object(SurveyTools, "create_folder", autospec=True,
                               return_value="created: fake") as tool:
            dispatch("create_folder", {"path": "Doc/Technical/Archive",
                                       "surveys": "all"})
            dispatch("create_folder", {"path": "Doc/Technical/Archive"})
        self.assertEqual("all", tool.call_args_list[0].kwargs["surveys"])
        self.assertEqual("", tool.call_args_list[1].kwargs["surveys"])


class TestNamesCopiedFromTheList(ManyCase):
    """Added 2026-10-07 (archive rule, check round 1). The question back
    names each survey by its path from the root. That name, copied from
    the list, selects the survey."""

    def test_a_listed_path_selects_its_survey(self) -> None:
        for given in ("GEO/GEO_2024_LFS", "geo\\geo_2024_lfs",
                      "/GEO/GEO_2024_LFS/"):
            with self.subTest(given=given):
                selected = self.tools._select_surveys(
                    survey_tools._layout_surveys(self.many), given)
                self.assertEqual([self.masters["GEO_2024_LFS"].parent],
                                 selected)

    def test_two_listed_paths_make_two_folders(self) -> None:
        out = self.tools.create_folder(
            "Doc/Technical/Archive", confirm=self.yes,
            surveys="ARM/ARM_2020_LFS, GEO/GEO_2024_LFS")
        self.assertIn("created: ARM/ARM_2020_LFS/ARM_2020_LFS_V01_M/Doc/"
                      "Technical/Archive.", out)
        self.assertIn("created: GEO/GEO_2024_LFS/GEO_2024_LFS_V01_M/Doc/"
                      "Technical/Archive.", out)
        self.assertFalse((self.masters["GEO_2019_HIES"] / "Doc" / "Technical"
                          / "Archive").exists())
        self.assertEqual(1, len(self.asked))

    def test_a_path_of_no_survey_still_asks(self) -> None:
        """The other direction: a path that the list does not hold."""
        before = tree(self.base)
        for given in ("GEO/GEO_2099_LFS", "ARM/GEO_2024_LFS",
                      "GEO/GEO_2024_LFS/GEO_2024_LFS_V01_M/Doc"):
            with self.subTest(given=given):
                out = self.tools.create_folder("Doc/Technical/Archive",
                                               confirm=self.yes,
                                               surveys=given)
                self.assertTrue(out.startswith(
                    f"which survey? No survey of this folder matches "
                    f"{given}."), out)
        self.assertEqual([], self.asked)
        self.assertEqual(before, tree(self.base))


class TestAFolderOfManySurveysWithAnInsideName(unittest.TestCase):
    """Added 2026-10-07 (archive rule, check round 1). A folder of many
    surveys can have the name of a folder from inside a master, such as
    Data, Work or Archive. That name does not make it a folder inside one
    survey."""

    NAMES = ("Data", "Work", "Archive", "Doc")

    def make(self, name: str) -> tuple[Path, Path, SurveyTools]:
        tmp = tempfile.TemporaryDirectory(suffix=TMP_SUFFIX)
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        root = base / name
        for country, survey, master in SURVEYS:
            make_master(root / country / survey / master)
        meta = base / "meta"
        meta.mkdir()
        docs = base / "docreview"
        docs.mkdir()
        return base, root, SurveyTools(root, metadata_dir=meta,
                                       docs_dir=docs)

    def setUp(self) -> None:
        panel = mock.patch.object(survey_tools.ui, "confirm_panel")
        panel.start()
        self.addCleanup(panel.stop)
        self.asked: list[str] = []

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"

    def test_the_kind_is_many(self) -> None:
        for name in self.NAMES:
            with self.subTest(name=name):
                _base, root, _tools = self.make(name)
                self.assertEqual("many", survey_tools._root_kind(root))

    def test_a_folder_inside_a_master_stays_inside(self) -> None:
        """The other direction: a folder inside a master keeps its kind,
        also when an old copy of a survey sits below it."""
        _base, root, _tools = self.make("many")
        master = root / "GEO" / "GEO_2024_LFS" / "GEO_2024_LFS_V01_M"
        make_master(master / "Data" / "Original" / "Archive" / "GEO_2010_LFS"
                    / "GEO_2010_LFS_V01_M")
        make_master(master / "Work" / "GEO" / "GEO_2011_LFS"
                    / "GEO_2011_LFS_V01_M")
        for inside in (master / "Data", master / "Work",
                       master / "Data" / "Original" / "Archive",
                       master / "Doc" / "Technical"):
            with self.subTest(inside=inside.name):
                self.assertEqual("inside", survey_tools._root_kind(inside))
        # A folder with such a name that holds no survey stays inside too.
        self.assertEqual("inside", survey_tools._root_kind(
            root / "GEO" / "GEO_2024_LFS" / "GEO_2024_LFS_V01_M" / "Doc"))

    def test_a_path_that_names_no_survey_gets_a_question(self) -> None:
        for name in self.NAMES:
            for path in ("Doc/Technical/Archive", "Data/Original/Archive"):
                with self.subTest(name=name, path=path):
                    base, _root, tools = self.make(name)
                    before = tree(base)
                    out = tools.create_folder(path, confirm=self.yes)
                    self.assertTrue(out.startswith(
                        "which survey? This folder holds many surveys"), out)
                    self.assertEqual([], self.asked)
                    self.assertEqual(before, tree(base))

    def test_all_surveys_get_the_folder_in_the_master(self) -> None:
        for name in self.NAMES:
            with self.subTest(name=name):
                _base, root, tools = self.make(name)
                out = tools.create_folder("Doc/Questionnaires/Archive",
                                          confirm=self.yes, surveys="all")
                for country, survey, master in SURVEYS:
                    made = (f"{country}/{survey}/{master}/Doc/"
                            "Questionnaires/Archive")
                    self.assertIn(f"created: {made}.", out)
                    self.assertTrue((root / made).is_dir())
                self.assertFalse((root / "Doc" / "Questionnaires").exists())

    def test_a_loose_document_at_the_root_gets_a_question(self) -> None:
        for name in self.NAMES:
            with self.subTest(name=name):
                base, root, tools = self.make(name)
                (root / "loose.rtf").write_text(r"{\rtf1\ansi Invented.}")
                before = tree(base)
                with stubbed_converter():
                    out = tools.convert_document("loose.rtf",
                                                 confirm=self.yes)
                self.assertTrue(out.startswith(
                    "which survey? The original loose.rtf would land in the "
                    "new folder Archive, and that place is in no survey of "
                    "this folder by the GLD layout."), out)
                self.assertEqual(before, tree(base))

    def test_a_survey_of_the_folder_still_converts(self) -> None:
        """The other direction: a document inside a master of the layout
        converts, and its original goes to the archive of its folder."""
        for name in self.NAMES:
            with self.subTest(name=name):
                _base, root, tools = self.make(name)
                rel = "GEO/GEO_2024_LFS/GEO_2024_LFS_V01_M"
                (root / rel / "Doc" / "report.rtf").write_text(
                    r"{\rtf1\ansi Invented.}")
                with stubbed_converter():
                    out = tools.convert_document(f"{rel}/Doc/report.rtf",
                                                 confirm=self.yes)
                self.assertIn(f"The original moved to {rel}/Doc/Technical/"
                              "Archive/report.rtf.", out)


class TestCreateFolderInOneSurvey(unittest.TestCase):
    """A chat rooted at a survey folder knows its one survey."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(suffix=TMP_SUFFIX)
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.survey = base / "GEO_2024_LFS"
        self.master = self.survey / "GEO_2024_LFS_V01_M"
        make_master(self.master)
        (self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Doc").mkdir(
            parents=True)
        meta = base / "meta"
        meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=meta)
        self.master_tools = SurveyTools(self.master, metadata_dir=meta)
        panel = mock.patch.object(survey_tools.ui, "confirm_panel")
        panel.start()
        self.addCleanup(panel.stop)

    def test_a_path_without_the_master_goes_into_the_master(self) -> None:
        out = self.tools.create_folder("Doc/Technical/Archive",
                                       confirm=lambda _: "yes")
        self.assertIn("created: GEO_2024_LFS_V01_M/Doc/Technical/Archive.",
                      out)
        self.assertTrue((self.master / "Doc" / "Technical" / "Archive")
                        .is_dir())
        self.assertFalse((self.survey / "Doc").exists())

    def test_a_path_with_the_master_works_as_before(self) -> None:
        out = self.tools.create_folder(
            "GEO_2024_LFS_V01_M/Data/Stata/Archive", confirm=lambda _: "yes")
        self.assertTrue(out.startswith("created: GEO_2024_LFS_V01_M/Data/"
                                       "Stata/Archive."), out)

    def test_a_chat_inside_the_master_takes_no_surveys(self) -> None:
        out = self.master_tools.create_folder("Doc/Technical/Archive",
                                              confirm=lambda _: "yes",
                                              surveys="all")
        self.assertTrue(out.startswith("refusing: this chat is rooted "
                                       "inside one survey"), out)
        self.assertFalse((self.master / "Doc" / "Technical" / "Archive")
                         .exists())
        out = self.master_tools.create_folder("Doc/Technical/Archive",
                                              confirm=lambda _: "yes")
        self.assertTrue(out.startswith("created: Doc/Technical/Archive."),
                        out)


class TestNoArchiveOutsideTheLayout(ManyCase):
    """The round 7 check: a master kept deep below the folder of many
    surveys got a new Data/Archive from convert_document, and the pack
    dispatch let Data/Archive and Doc/Archive through."""

    def deep_master(self, deep: str) -> tuple[Path, str]:
        master = (self.many / deep / "GEO" / "GEO_2023_LFS"
                  / "GEO_2023_LFS_V01_M")
        make_master(master)
        return master, master.relative_to(self.many).as_posix()

    def test_convert_document_asks_back_and_changes_nothing(self) -> None:
        for deep in DEEP:
            with self.subTest(deep=deep):
                master, rel = self.deep_master(deep)
                (master / "Data" / "x.xls").write_bytes(b"an invented book")
                before = tree(self.base)
                self.asked.clear()
                with stubbed_converter():
                    out = self.tools.convert_document(f"{rel}/Data/x.xls",
                                                      confirm=self.yes)
                self.assertTrue(out.startswith(
                    f"which survey? The original {rel}/Data/x.xls would land "
                    f"in the new folder {rel}/Data/Archive, and that place "
                    "is in no survey of this folder by the GLD layout."), out)
                self.assertTrue(out.endswith("Nothing changed."), out)
                self.assertEqual([], self.asked)
                self.assertEqual(before, tree(self.base))

    def test_the_pack_dispatch_asks_back(self) -> None:
        for deep in DEEP:
            master, rel = self.deep_master(deep)
            for top in ("Data/Archive", "Doc/Archive"):
                with self.subTest(deep=deep, top=top):
                    out = readiness_chat._pack_archive_refusal(
                        self.tools, "convert_nesstar_to_dta",
                        {"output_directory": f"{rel}/{top}"})
                    self.assertTrue(out.startswith("which survey?"), out)
                    self.assertFalse((master / top).exists())
            # The other direction: a folder that is not a new archive.
            self.assertIsNone(readiness_chat._pack_archive_refusal(
                self.tools, "convert_nesstar_to_dta",
                {"output_directory": f"{rel}/Data/Stata"}))

    def test_a_survey_below_a_folder_that_reads_like_an_archive(self) -> None:
        """A survey at the layout depth below many/Data/Archive is judged
        inside its own survey folder: its Data/Archive is a new top
        archive. The old read from the chat root saw a valid archive above
        it and let the new folder through."""
        master = (self.many / "Data" / "Archive" / "GEO_2010_LFS"
                  / "GEO_2010_LFS_V01_M")
        make_master(master)
        rel = master.relative_to(self.many).as_posix()
        (master / "Data" / "x.xls").write_bytes(b"an invented book")
        before = tree(self.base)
        # CHANGED (2026-10-27, check audit): a flag in the panel, and a no
        # changes nothing.
        with stubbed_converter():
            out = self.tools.convert_document(f"{rel}/Data/x.xls",
                                              confirm=flag_helpers.no)
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertIn(flag_helpers.flag_of(
            f"refusing: the original {rel}/Data/x.xls would land in the new "
            f"folder {rel}/Data/Archive. {RULE} {NO_TOP} Nothing changed."),
            self.panels[-1])
        self.assertEqual(before, tree(self.base))

    def test_the_surveys_of_the_layout_still_work(self) -> None:
        """The other direction: in the same folder, a survey of the layout
        converts, and its original goes to the Archive of its folder."""
        for deep in DEEP:
            self.deep_master(deep)
        master = self.masters["GEO_2024_LFS"]
        rel = master.relative_to(self.many).as_posix()
        (master / "Doc" / "report.rtf").write_text(r"{\rtf1\ansi Invented.}")
        (master / "Data" / "Original" / "o.xls").write_bytes(b"invented")
        with stubbed_converter():
            out = self.tools.convert_document(f"{rel}/Doc/report.rtf",
                                              confirm=self.yes)
            self.assertIn(f"The original moved to {rel}/Doc/Technical/"
                          "Archive/report.rtf.", out)
            out = self.tools.convert_document(f"{rel}/Data/Original/o.xls",
                                              confirm=self.yes)
            self.assertIn(f"The original moved to {rel}/Data/Original/"
                          "Archive/o.xls.", out)
        self.assertIsNone(readiness_chat._pack_archive_refusal(
            self.tools, "convert_nesstar_to_dta",
            {"output_directory": f"{rel}/Data/Stata"}))

    def test_create_folder_asks_for_a_master_outside_the_layout(self) -> None:
        """create_folder in a master that no survey of the layout holds
        asks which survey. A path that an older check refuses keeps that
        refusal, so its answer does not change."""
        master = (self.many / "Old" / "a" / "b" / "GEO_2023_LFS"
                  / "GEO_2023_LFS_V01_M")
        make_master(master)
        rel = master.relative_to(self.many).as_posix()
        _deep, nested = self.deep_master("Work/data/original/archive")
        before = tree(self.base)
        out = self.tools.create_folder(f"{rel}/Doc/Questionnaires/Archive",
                                       confirm=self.yes)
        self.assertTrue(out.startswith(
            f"which survey? The folder {rel}/Doc/Questionnaires/Archive is a "
            "new archive folder, and that place is in no survey of this "
            "folder by the GLD layout."), out)
        out = self.tools.create_folder(f"{nested}/Data/Archive",
                                       confirm=self.yes)
        # CHANGED (2026-10-27, check audit): the nested master was a
        # refusal, which came before the question back. It is a flag now,
        # so this path in no survey of the layout gets the question back
        # too, and nothing changes.
        self.assertTrue(out.startswith(
            f"which survey? The folder {nested}/Data/Archive is a new "
            "archive folder"), out)
        self.assertEqual([], self.asked)
        self.assertEqual(before, tree(self.base))

    def test_a_move_into_an_existing_folder_outside_the_layout(self) -> None:
        """A move into a folder that exists makes no new archive, so it
        needs no survey."""
        master, rel = self.deep_master("Work/data/original/archive")
        (self.many / "notes.txt").write_text("invented notes")
        out = self.tools.move_file("notes.txt", f"{rel}/Doc",
                                   confirm=self.yes)
        self.assertTrue(out.startswith("moved:"), out)
        self.assertTrue((master / "Doc" / "notes.txt").is_file())


if __name__ == "__main__":
    unittest.main()
