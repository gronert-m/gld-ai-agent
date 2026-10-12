"""The GLD template's sections 1.1 and 1.2 at the top of assembly.do.

The GLD harmonization template (gld repository, Support/C - Templates/
GLD_Harmonization_Template.do) opens with two sections:

    1.1 Initial commands   clear, set more off, set mem 800m,
                           set varabbrev off
    1.2 Set directories    the locals server, country, year, survey,
                           vermast and veralt, the chunks level_1,
                           level_2_mast and level_2_harm, the folders
                           path_in_stata, path_in_other and path_output,
                           and the file name out_file

Section 1.3, "Database assembly", is where the merge steps go. assembly.do
opens with the two sections, filled in with the survey's real values,
with the same local names in the same order, and then the 1.3 header and
the steps. The steps read every raw file as "`path_in_stata'/<file>.dta".
The block of steps defines one more local in the template's style,
path_prep, the survey's durable Work/harmonization-prep folder, and saves
the assembled dataset in "`path_prep'/assembly". The local sits at the
top of the block and is built from the template's chunks, so a harmonizer
can paste the block into section 1.3 of a template do-file unchanged.

The values come from the real folders. server is the folder above the
country folder. country, year and survey come from the survey folder name
CCC_YYYY_SURV. vermast comes from the _M folder and veralt from the _A_GLD
folder. A survey whose folders do not fit that pattern keeps the local
names, and the values are the ones that produce the real paths, each
change with a one-line comment above it. Every path is checked in code:
``lines`` expands the locals it wrote and compares each path with the real
folder, and a path that does not match is written as the real folder.

``folders`` reads the locals back from a do-file text, for the guard.

Batch Stata 19 runs all four lines of section 1.1. "set mem 800m" prints
a note that memory is no longer set by hand, and it is not an error.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(CODES / "readiness") not in sys.path:
    sys.path.insert(0, str(CODES / "readiness"))

from prep_paths import ASSEMBLY_FOLDER, PREP_DIRNAME  # noqa: E402
from survey_paths import survey_folder_of  # noqa: E402

HEAD_11 = "*----------1.1: Initial commands------------------------------*"
HEAD_12 = "*----------1.2: Set directories------------------------------*"
HEAD_13 = "*----------1.3: Database assembly------------------------------*"

# Section 1.1 of the template, line for line.
INITIAL_COMMANDS = ("clear", "set more off", "set mem 800m",
                    "set varabbrev off")

# The locals of section 1.2, in the template's order.
TEMPLATE_NAMES = ("server", "country", "year", "survey", "vermast", "veralt",
                  "level_1", "level_2_mast", "level_2_harm",
                  "path_in_stata", "path_in_other", "path_output",
                  "out_file")
# The one local assembly.do adds, at the top of section 1.3.
PREP_LOCAL = "path_prep"
# The two locals the guard reads back.
GUARDED_NAMES = ("path_in_stata", PREP_LOCAL)

# The template's own expressions for the chunks and the paths.
LEVEL_1 = "`country'_`year'_`survey'"
LEVEL_2_MAST = "`level_1'_`vermast'_M"
LEVEL_2_HARM = "`level_1'_`vermast'_M_`veralt'_A_GLD"
OUT_FILE = "`level_2_harm'_ALL.dta"
WITH_COUNTRY = "`server'/`country'/`level_1'"
WITHOUT_COUNTRY = "`server'/`level_1'"

# The first version of an alteration, in the template's own placeholder.
FIRST_VERSION = "V01"

_NAME = re.compile(r"([A-Za-z]{3})_(\d{4})_(.+)")
_REFERENCE = re.compile(r"`(\w+)'")
# A local the guard reads: local, or its abbreviations loc and loca, then
# the name, then one quoted value and nothing more.
_LOCAL = re.compile(r"(?:loc|loca|local)\s+(\w+)(?:\s+(.*))?")
_QUOTED = re.compile(r'"([^"`]*(?:`\w+\'[^"`]*)*)"')


def _posix(path) -> str:
    """A folder as the do-file names it: absolute, with forward slashes."""
    return Path(path).absolute().as_posix()


def _line(name: str, value: str, width: int) -> str:
    """One local line, padded the way the template pads its group."""
    return f'local {name.ljust(width)} "{value}"'


def expand(value: str, known: dict[str, str]) -> str:
    """A local's value with every `name' reference replaced, as Stata does.

    A reference to a local that is not defined becomes empty text.
    """
    return _REFERENCE.sub(lambda match: known.get(match.group(1), ""), value)


class _Layout:
    """The real folders of one survey, read from the path names alone.

    The survey folder is read from the prep folder, because prep always
    writes into <survey>/Work or <survey>/<harmonized>/Work. Nothing here
    touches the disk, so a test can name folders that do not exist.
    """

    def __init__(self, stata_dir, prep_dir) -> None:
        self.stata = PurePosixPath(_posix(stata_dir))
        self.prep = PurePosixPath(_posix(prep_dir))
        work = self.prep.parent if self.prep.name == PREP_DIRNAME else None
        if work is not None and work.name != "Work":
            work = None
        self.harmonized = (work.parent if work is not None
                           and work.parent.name.endswith("_A_GLD") else None)
        self.survey = (self.harmonized.parent if self.harmonized is not None
                       else work.parent if work is not None else None)
        self.master = (self.stata.parent.parent
                       if self.survey is not None
                       and self.stata.name == "Stata"
                       and self.stata.parent.name == "Data"
                       and self.stata.parent.parent.parent == self.survey
                       else None)


def _split_name(survey_dir):
    """The CCC_YYYY_SURV match of the survey folder name, or None."""
    return _NAME.fullmatch(survey_dir.name) if survey_dir else None


def _master_version(level_1: str, master):
    """The match of the master folder name <level_1>_<Vnn>_M, or None."""
    return (re.fullmatch(re.escape(level_1) + r"_(V\d+)_M", master.name)
            if master is not None else None)


def _alteration_version(level_1: str, vermast: str, harmonized):
    """The match of the folder name <level_1>_<vermast>_M_<Vnn>_A_GLD, or
    None."""
    return (re.fullmatch(re.escape(f"{level_1}_{vermast}_M")
                         + r"_(V\d+)_A_GLD", harmonized.name)
            if harmonized is not None and vermast else None)


def survey_constants(stata_dir, prep_dir) -> dict[str, tuple]:
    """(value or None, basis) for countrycode, year, survname, vermast and
    veralt, from the folder names alone.

    Added (2026-10-01, B2 new constructions). The owner's rule (BUILD-PLAN.md
    section 4): "The six folder constants are filled by code from the folder
    names". The values come from the same layout and the same name matches
    as the locals that ``lines`` writes, so each value equals the local of
    assembly.do (B2 plan, decision B2-D28). The master folder is the folder
    of ``stata_dir`` (Data/Stata), never a scan of the survey folder, so a
    survey folder with V01_M and V02_M gives the version of the data. A
    value is None when its folder is missing or its name does not fit. Code
    does not upper-case a code and does not default veralt to V01 (decision
    B2-D22). year is an int: the year in which the survey started (owner:
    "year is the survey start date"). The basis names the folder, for
    example "from the folder name GEO_2024_LFS_V01_M".
    """
    layout = _Layout(stata_dir, prep_dir)
    survey_dir, master, harmonized = (layout.survey, layout.master,
                                      layout.harmonized)
    found: dict[str, tuple] = {}
    split = _split_name(survey_dir)
    survey_basis = (f"from the folder name {survey_dir.name}"
                    if survey_dir is not None else "no survey folder")
    if split:
        found["countrycode"] = (split.group(1), survey_basis)
        found["year"] = (int(split.group(2)), survey_basis)
        found["survname"] = (split.group(3), survey_basis)
    else:
        for name in ("countrycode", "year", "survname"):
            found[name] = (None, survey_basis)
    # The chunk level_1 as ``lines`` builds it.
    level_1 = ("_".join(split.groups()) if split
               else survey_dir.name if survey_dir else "")
    vermast = _master_version(level_1, master)
    found["vermast"] = ((vermast.group(1), f"from the folder name {master.name}")
                        if vermast else
                        (None, f"from the folder name {master.name}"
                         if master is not None else "no master folder"))
    veralt = (_alteration_version(level_1, vermast.group(1), harmonized)
              if vermast else None)
    found["veralt"] = ((veralt.group(1), f"from the folder name {harmonized.name}")
                       if veralt else
                       (None, f"from the folder name {harmonized.name}"
                        if harmonized is not None else "no _A_GLD folder"))
    return found


def lines(stata_dir, save_dir) -> tuple[list[str], list[str], str]:
    """(sections 1.1 and 1.2, the path_prep lines, the Work folder) for
    one survey.

    ``stata_dir`` is the survey's Data/Stata folder and ``save_dir`` is
    the folder Stata saves the assembled dataset in, the durable
    Work/harmonization-prep/assembly. The first list runs from the 1.1
    header to the out_file line. The second list is the comment and the
    local line of path_prep, for the top of section 1.3. The text is the
    Work folder above path_prep, in the same locals, for the line that
    creates it (stata_run.mkdir_lines), or "" when path_prep does not
    end in /harmonization-prep.
    """
    save = PurePosixPath(_posix(save_dir))
    if save.name != ASSEMBLY_FOLDER:
        raise ValueError(f"the save folder must be <prep folder>/"
                         f"{ASSEMBLY_FOLDER}, not {save}")
    layout = _Layout(stata_dir, save.parent)
    survey_dir, master, harmonized = (layout.survey, layout.master,
                                      layout.harmonized)
    notes: dict[str, str] = {}
    value: dict[str, str] = {"server": "", "country": "", "year": "",
                             "survey": "", "vermast": "",
                             "veralt": FIRST_VERSION}
    expression: dict[str, str] = {}

    # server, country, year and survey.
    split = _split_name(survey_dir)
    with_country = bool(split and survey_dir.parent.name == split.group(1))
    if survey_dir is None:
        notes["server"] = ("* The datasets and the prep folder are not in "
                           "one survey folder, so each path is written in "
                           "full.")
    else:
        value["server"] = (survey_dir.parent.parent if with_country
                           else survey_dir.parent).as_posix()
    if split:
        value["country"], value["year"], value["survey"] = split.groups()
    elif survey_dir is not None:
        notes["country"] = (f"* The survey folder {survey_dir.name} does not "
                            "split into CCC_YYYY_SURV, so country, year and "
                            "survey stay empty.")
    level_1 = ("_".join(split.groups()) if split
               else survey_dir.name if survey_dir else "")

    # vermast and veralt.
    vermast = _master_version(level_1, master)
    if vermast:
        value["vermast"] = vermast.group(1)
    elif master is not None:
        notes["vermast"] = (f"* The master folder {master.name} does not read "
                            "as the survey name, a version and _M, so "
                            "vermast stays empty.")
    veralt = _alteration_version(level_1, value["vermast"], harmonized) \
        if vermast else None
    if veralt:
        value["veralt"] = veralt.group(1)
    elif harmonized is None and survey_dir is not None:
        notes["veralt"] = ("* This survey has no _A_GLD folder yet, so "
                           "veralt is the first version and Work is the "
                           "survey's own.")
    elif harmonized is not None:
        notes["veralt"] = (f"* The folder {harmonized.name} does not read as "
                           "the master folder, a version and _A_GLD, so "
                           "veralt is the first version.")

    # The chunks.
    expression["level_1"] = LEVEL_1 if split else level_1
    if not split and survey_dir is not None:
        notes["level_1"] = ("* level_1 is the survey folder name, because "
                            "it does not split into CCC_YYYY_SURV.")
    expression["level_2_mast"] = (LEVEL_2_MAST if vermast
                                  else master.name if master else "")
    if not vermast and master is not None:
        notes["level_2_mast"] = ("* level_2_mast is the master folder name, "
                                 "because it does not read as the template "
                                 "builds it.")
    if vermast and (harmonized is None or veralt):
        expression["level_2_harm"] = LEVEL_2_HARM
    else:
        expression["level_2_harm"] = harmonized.name if harmonized else ""
        if survey_dir is not None:
            notes["level_2_harm"] = (
                "* level_2_harm is the _A_GLD folder name, because it does "
                "not read as the template builds it." if harmonized
                else "* level_2_harm stays empty, because this survey has "
                     "no _A_GLD folder and no master folder name to build "
                     "it from.")
    expression["out_file"] = OUT_FILE

    # The folders, and the real folder each one must give.
    base = WITH_COUNTRY if with_country else WITHOUT_COUNTRY
    work_part = "/`level_2_harm'/Work" if harmonized is not None else "/Work"
    expression.update({
        "path_in_stata": f"{base}/`level_2_mast'/Data/Stata",
        "path_in_other": f"{base}/`level_2_mast'/Data/Original",
        "path_output": f"{base}/`level_2_harm'/Data/Harmonized",
        PREP_LOCAL: f"{base}{work_part}/{PREP_DIRNAME}",
    })
    if survey_dir is not None and not with_country:
        notes["path_in_stata"] = (
            f"* The folder above this survey is not named {split.group(1)}, "
            "so the paths leave the country folder out." if split
            else "* The survey folder name gives no country code, so the "
                 "paths leave the country folder out.")
    if harmonized is not None:
        output_home = harmonized
    elif survey_dir is not None and vermast:
        output_home = survey_dir / f"{master.name}_{FIRST_VERSION}_A_GLD"
    else:
        output_home = None
    real = {
        "path_in_stata": layout.stata,
        "path_in_other": (layout.stata.parent / "Original"
                          if layout.stata.parent.name == "Data" else None),
        "path_output": (output_home / "Data" / "Harmonized"
                        if output_home is not None else None),
        PREP_LOCAL: layout.prep,
    }

    # Expand in the template's order. A path the template's expression
    # does not give is written as the real folder, and a folder that does
    # not exist in any form stays empty.
    known = dict(value)
    for name in ("level_1", "level_2_mast", "level_2_harm", "path_in_stata",
                 "path_in_other", "path_output", "out_file", PREP_LOCAL):
        got = expand(expression[name], known)
        if name in real:
            want = real[name]
            if want is None:
                if got:
                    expression[name] = got = ""
                    notes[name] = (f"* {name} stays empty, because this "
                                   "survey has no folder for it.")
            elif got != want.as_posix():
                expression[name] = got = want.as_posix()
                notes[name] = (f"* {name} is written in full, because this "
                               "survey's folders do not follow the template "
                               "there.")
        known[name] = got

    def block(names, width):
        out = []
        for name in names:
            if name in notes:
                out.append(notes[name])
            out.append(_line(name, expression.get(name, value.get(name, "")),
                             width))
        return out

    section = [HEAD_11, "", *INITIAL_COMMANDS, "", HEAD_12, "",
               "* Define path sections",
               *block(("server", "country", "year", "survey", "vermast",
                       "veralt"), 7),
               "", "* From the definitions, set path chunks",
               *block(("level_1", "level_2_mast", "level_2_harm"), 12),
               "", "* From chunks, define path_in, path_output folder",
               *block(("path_in_stata", "path_in_other", "path_output"), 13),
               "", "* Define Output file name",
               *block(("out_file",), 0)]
    prep_lines = ["* harmonization-prep saves the assembled dataset in "
                  "path_prep/assembly. The local",
                  "* is built from the template's chunks, so this block can "
                  "be pasted into section 1.3.",
                  *block((PREP_LOCAL,), 0)]
    suffix = "/" + PREP_DIRNAME
    work = (expression[PREP_LOCAL][:-len(suffix)]
            if expression[PREP_LOCAL].endswith(suffix) else "")
    return section, prep_lines, work


def _logical(text: str) -> list[str]:
    """The lines of a do-file with comment lines and comments left out.

    The guard's own lint decides which text is code
    (stata_exec._logical_lines). It is read here so the two agree.
    """
    import stata_exec  # noqa: PLC0415

    return [code for _, code in stata_exec._logical_lines(text)]


def _without_prefixes(segment: str) -> str:
    """One statement without the prefixes that pass on command position.

    "quietly local x ..." and "capture: local x ..." define x as well, so
    the guard reads the statement after its prefixes, the way the lint
    finds the command (stata_exec._command_positions).
    """
    import stata_exec  # noqa: PLC0415

    tokens = segment.split()
    while tokens and (tokens[0].lower().rstrip(":") in stata_exec.PREFIXES
                      or tokens[0].endswith(":")):
        tokens = tokens[1:]
    return " ".join(tokens)


def folders(text: str) -> tuple[dict[str, str], str]:
    """(the expanded locals of a do-file, the problem) for the guard.

    Every local the file defines in the form ``local name "value"`` is
    expanded in file order, the way Stata expands it. The problem is ""
    when path_in_stata and path_prep are each defined once in that form.
    Otherwise it names the local, and the guard refuses the file.
    """
    known: dict[str, str] = {}
    seen: dict[str, int] = {}
    for code in _logical(text):
        for segment in code.split(";"):
            match = _LOCAL.fullmatch(_without_prefixes(segment))
            if not match:
                continue
            name, rest = match.group(1), (match.group(2) or "").strip()
            seen[name] = seen.get(name, 0) + 1
            quoted = _QUOTED.fullmatch(rest)
            if quoted is None:
                if name in GUARDED_NAMES:
                    return known, (f"it sets {name} in a form the guard does "
                                   "not read")
                continue
            known[name] = expand(quoted.group(1), known)
    for name in GUARDED_NAMES:
        if seen.get(name, 0) == 0:
            return known, (f"it does not define {name}, the folder it "
                           + ("reads the datasets from" if name != PREP_LOCAL
                              else "saves in"))
        if seen[name] > 1:
            return known, f"it defines {name} more than once"
    return known, ""


def same_path(one, two) -> bool:
    """Whether two path texts name one folder by their spelling alone.

    The spelling decides, not the disk: a drive alias names the same folder
    as the durable path, and the guard refuses it all the same.
    """
    import os  # noqa: PLC0415

    if not one or not two:
        return False
    return (os.path.normcase(_posix(one).rstrip("/"))
            == os.path.normcase(_posix(two).rstrip("/")))
