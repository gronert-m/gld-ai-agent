"""Invented reference folders, files and do-files for test_reference_reader.py.

Every survey, file, column, line and number here is invented. The fake
open_dataset gives the names and the storage of a file, as
compare_inventory.read_dataset does, and no data row. Nothing here writes a
file.

real_folder reads a real GLD do-file of this computer. The raw files of those
surveys are not on this computer, so the raw columns are invented from the
do-file: each name that a line reads and that no line makes. The storage of
the harmonized .dta is invented too.
"""
from __future__ import annotations

import re
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import compare_logic  # noqa: E402
import reference_reader as reference  # noqa: E402

YEAR = 2019
SHA = "a" * 64
RAW_FILE = "LFS_2019.dta"
HARMONIZED = "ABC_2019_LFS_V01_M_V01_A_GLD_ALL.dta"


def data_file(path: str, line: int = 1, command: str = "use", found: bool = True) -> dict:
    row = {"path": path, "load_line": line, "command": command, "lookup": False,
           "found": found}
    if found:
        row["resolved_path"] = "/invented/ABC_2019_LFS_v01_M/Data/Stata/" + Path(
            path.replace("\\", "/")).name
        row["sha256"] = SHA
    return row


def reference_folder(files: list[dict], year: int = YEAR) -> dict:
    """A reference intake folder in the shape of the intake_folder def."""
    return {
        "id": "ref-invented", "kind": "reference_folder", "country": "ABC",
        "survey": "LFS", "year": year, "survey_folder": "/invented/ABC_2019_LFS",
        "gld_version": "V01_M_V01_A",
        "raw_master_path": "/invented/ABC_2019_LFS_v01_M",
        "do_file_path": "/invented/ABC_2019_LFS_V01_M_V01_A_GLD_ALL.do",
        "do_file_sha256": SHA,
        "harmonized_dta_path": "/invented/Data/Harmonized/" + HARMONIZED,
        "harmonized_dta_sha256": SHA,
        "survey_metadata": {"data_files": files, "variables": []},
    }


class FakeFiles:
    """open_dataset for the tests: names and storage only, never a value."""

    def __init__(self, raw: dict[str, list[str]], harmonized: dict[str, str]) -> None:
        self.raw = raw
        self.harmonized = harmonized
        self.opened: list[str] = []

    def __call__(self, path: Path) -> types.SimpleNamespace:
        path = Path(path)
        self.opened.append(path.name)
        if path.name == HARMONIZED:
            return types.SimpleNamespace(path=path, names=list(self.harmonized),
                                         storage=dict(self.harmonized))
        return types.SimpleNamespace(path=path, names=list(self.raw[path.name]),
                                     storage={})


def text(*lines: str) -> str:
    return "\n".join(lines) + "\n"


def at(do_text: str, piece: str) -> int:
    """The physical line number of the first line that holds piece."""
    for number, line in enumerate(do_text.splitlines(), start=1):
        if piece in line:
            return number
    raise AssertionError(f"The invented do-file has no line with {piece!r}.")


def build(do_text: str, columns: list[str], gld: list[str], harmonized: dict[str, str],
          files: list[dict] | None = None, raw: dict[str, list[str]] | None = None
          ) -> tuple[dict, reference.Reader, FakeFiles]:
    """The folder, the reader and the fake files of one invented do-file."""
    files = files if files is not None else [data_file(RAW_FILE)]
    fake = FakeFiles(raw if raw is not None else {RAW_FILE: columns}, harmonized)
    folder = reference_folder(files)
    return folder, reference.make_reader(folder, open_dataset=fake, gld_names=gld,
                                         text=do_text), fake


STEPS = ("read_do_file", "place_names", "later_lines", "find_cross_writes",
         "find_input_changes", "place_helpers")


def run(folder: dict, reader: reference.Reader, upto: str = "place_helpers") -> list[dict]:
    """Run the steps in the order of the step map, up to and with upto."""
    pairs = reference.read_do_file(folder, reader=reader)
    for name in STEPS[1:STEPS.index(upto) + 1]:
        pairs = getattr(reference, name)(pairs, folder, reader=reader)
    return pairs


def pair_of(pairs: list[dict], variable: str) -> dict:
    return next(pair for pair in pairs if pair["gld_variable"] == variable)


# ---------------------------------------------------------------------------
# real do-files, read only
# ---------------------------------------------------------------------------

GMB_2018 = Path("/Users/angelosantos/Documents/GitHub/gld/GLD/GMB/GMB_2018_LFS/"
                "GMB_2018_LFS_V01_M_V02_A_GLD/Programs/GMB_2018_LFS_V01_M_V02_A_GLD_ALL.do")
GMB_2023 = Path("/Users/angelosantos/Documents/GitHub/gld/GLD/GMB/GMB_2023_LFS/"
                "GMB_2023_LFS_V01_M_V02_A_GLD/Programs/GMB_2023_LFS_V01_M_V02_A_GLD_ALL.do")
MEX_2005 = Path("/Users/angelosantos/Downloads/gld-afg-pr-worktree/GLD/MEX/MEX_2005_ENOE/"
                "MEX_2005_ENOE_V01_M_V01_A_GLD/Programs/MEX_2005_ENOE_V01_M_V01_A_GLD_ALL.do")
# An invented storage rule for the harmonized .dta: these GLD variables are text.
TEXT_VARIABLES = re.compile(
    r"^(countrycode|survname|survey|icls_v|isced_version|isco_version|isic_version|"
    r"vermast|veralt|harmonization|hhid|pid|subnatid\d.*|subnatidsurvey|.*_orig(_2)?"
    r"(_year)?|industrycat_isic.*|occup_isco.*)$")


def real_folder(path: Path, year: int, extra_columns: tuple[str, ...] = (),
                with_columns: bool = True) -> tuple[dict, reference.Reader]:
    """A reader of a real do-file with invented raw columns.

    The first use line loads one invented file. Its columns are the names that
    a line reads and that no line makes, also in an expanded loop, minus the
    GLD variables, plus extra_columns. With with_columns no, no file is found.
    """
    do_text = compare_logic.read_do_text(path)
    plain = compare_logic.Logic(do_text, path, None,
                                lambda item: types.SimpleNamespace(path=item, names=[]), [])
    gld = set(reference.template_names()) | set(plain.blocks)
    made = set(plain.definitions)
    for token, members, body in plain.loops:
        for member in members:
            for line in body:
                code = line.code.replace("`" + token + "'", member)
                if code != line.code:
                    made.update(compare_logic.parse_line(
                        compare_logic.Line(line.number, line.end, code)).creates)
    columns = set()
    for item in plain.parsed:
        if item.command in reference.LOADS or (item.quiet and not item.conditions
                                               and not item.contexts):
            continue
        columns.update(item.values + item.conditions + item.contexts + item.assigns)
    columns = sorted((columns - made - gld) | set(extra_columns))
    files, first = [], True
    for load in plain.loads:
        if load.tempfile:
            continue
        files.append(data_file(load.path_text, load.line, load.command,
                               found=first and with_columns))
        first = False
    harmonized = {name: "text" if TEXT_VARIABLES.match(name) else "number"
                  for name in plain.blocks}
    raw = {Path(row["resolved_path"]).name: columns for row in files if row["found"]}
    folder = reference_folder(files, year)
    folder["do_file_path"] = str(path)
    return folder, reference.make_reader(folder, open_dataset=FakeFiles(raw, harmonized))
