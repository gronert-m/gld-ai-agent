"""The inventory of harmonize-compare: the survey folders, the reference
do-file, the raw files and the aggregate facts of each raw variable.

Added (2026-10-07, harmonize-compare, part A). Owner, 2026-10-06: "lets say
we already have harmonization for 2023, and we need to compare the variable
profile, how much we can re-use the harmonization for 2023".

The rules of this module:

* A survey folder is the survey container (CCC_YYYY_SURVEY), its raw master
  (..._Vnn_M) or one of its GLD folders (..._Vnn_M_Vnn_A_GLD). The folder
  names come from gld_folders, so the audit tools and this command give one
  answer to "which folder is this".
* A container selects the newest GLD folder: the highest master version,
  then the highest A version. An explicitly supplied GLD folder keeps that
  version; an explicitly supplied raw master selects only its GLD versions.
* The raw files are the top-level .dta and .sav files of Data/Original and
  Data/Stata of a raw master. The listing never goes into a subfolder, so an
  Archive folder is never read. The inventory never reads a Data/Harmonized
  file as a raw file, and the command never reads a do-file or a harmonized
  file of survey 2. Those are the answer key of the new year. (CHANGED
  2026-10-07, part B: the fidelity gate of compare_gate.py reads the
  harmonized file of survey 1, the result of its own do-file.)
* The command reads data rows only to count. The facts of a variable hold
  counts, shares and summary numbers. They never hold a data row.
"""
from __future__ import annotations

import hashlib
import math
import re
import sys
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
# Codes/tools holds gld_folders and Codes/varprofile holds python_profiles.
# They go at the end of the path, so a module of this folder keeps its name.
for _folder in (CODES / "tools", CODES / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.append(str(_folder))

import gld_folders  # noqa: E402

# The fallback encoding of python_profiles. A file whose declared encoding
# is wrong opens with it, and a label is never damaged in silence.
FALLBACK_ENCODING = "WINDOWS-1252"
# The identifier names of python_profiles (profile_variables_program.do).
ID_LIKE = re.compile(
    r"(^|_)(id|uid|pid|hhid|hid|memberno|member|serial|folio|caseid"
    r"|cluster|psu|line|personno|persno|hh_no|hhno)($|_)")

DATA_SUFFIXES = (".dta", ".sav")
# A variable with more distinct codes than this gets no code shares in an
# output file. It is the privacy gate of the fill (payload_builder._profiles).
MAX_SHOWN_CODES = 40
# The internal cap: a variable with more distinct values gets no shares at
# all, not even for the tests.
MAX_COUNTED_CODES = 400
YEAR_IN_NAME = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")


class CompareError(RuntimeError):
    """A refusal of the command. The text is one line for the person."""


# ---------------------------------------------------------------------------
# the survey folders
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Survey:
    """One survey year and any version explicitly selected by the caller."""

    container: Path
    country: str
    year: int
    survey: str
    masters: tuple[Path, ...]
    harmonized: tuple[Path, ...]
    selected_master: Path | None = None
    selected_gld: Path | None = None

    @property
    def label(self) -> str:
        """For example "GEO 2023"."""
        return f"{self.country} {self.year}"

    @property
    def kind(self) -> str:
        """For example "GEO LFS"."""
        return f"{self.country} {self.survey}"

    @property
    def name(self) -> str:
        """For example "GEO_2023_LFS"."""
        return self.container.name


def resolve_survey(folder: Path | str) -> Survey | None:
    """Resolve a survey folder without losing an explicit version choice.

    Country/root folders are not expanded to an arbitrary survey. A version
    folder must be a recognised child of its container, including the same
    survey base name. Resolve aliases before retaining the choice.
    """
    path = Path(folder)
    if not path.is_dir():
        return None
    path = path.resolve()
    is_master = bool(gld_folders.MASTER_NAME.match(path.name))
    is_gld = bool(gld_folders.HARM_NAME.match(path.name))
    candidates = [path]
    if is_master or is_gld:
        candidates = [path.parent]
    for candidate in candidates:
        if not gld_folders.is_survey_container(candidate):
            continue
        found, _ = gld_folders.discover_surveys(candidate, 1)
        for survey in found:
            if survey.path == candidate:
                if is_master and path not in survey.masters:
                    return None
                if is_gld and path not in survey.harmonized:
                    return None
                return Survey(container=candidate, country=survey.country.upper(),
                              year=int(survey.year), survey=survey.survey,
                              masters=survey.masters,
                              harmonized=survey.harmonized,
                              selected_master=path if is_master else None,
                              selected_gld=path if is_gld else None)
    return None


def _versions(path: Path) -> tuple[int, int]:
    match = gld_folders.HARM_NAME.match(path.name)
    if match:
        return int(match.group("master")), int(match.group("harm"))
    match = gld_folders.MASTER_NAME.match(path.name)
    return (int(match.group("master")), 0) if match else (0, 0)


def newest_gld(survey: Survey) -> Path | None:
    """The selected GLD folder, or the newest version within the selection."""
    if survey.selected_gld is not None:
        return survey.selected_gld
    candidates = survey.harmonized
    if survey.selected_master is not None:
        candidates = tuple(folder for folder in candidates
                           if gld_folders.matching_master(
                               folder, (survey.selected_master,)) is not None)
    if not candidates:
        return None
    return max(candidates, key=_versions)


def gld_version(folder: Path) -> str:
    """The A version of a GLD folder, for example "V03"."""
    match = gld_folders.HARM_NAME.match(folder.name)
    return f"V{match.group('harm')}" if match else ""


def reference_master(survey: Survey, gld: Path) -> Path | None:
    """The raw master that the reference GLD folder was built from."""
    if survey.selected_gld is not None and gld != survey.selected_gld:
        return None
    master = gld_folders.matching_master(gld, survey.masters)
    if survey.selected_master is not None:
        return master if master == survey.selected_master else None
    if master is None and survey.selected_gld is None and survey.masters:
        master = max(survey.masters, key=_versions)
    return master


def newest_master(survey: Survey) -> Path | None:
    """The selected raw master, or the newest master of an unpinned survey."""
    if survey.selected_master is not None:
        return survey.selected_master
    if survey.selected_gld is not None:
        return gld_folders.matching_master(survey.selected_gld, survey.masters)
    if not survey.masters:
        return None
    return max(survey.masters, key=_versions)


def reference_do_file(gld: Path) -> Path | None:
    """The GLD do-file of a GLD folder: the .do file in Programs whose name
    starts with the folder name. A name that ends in _ALL comes first."""
    programs = gld / "Programs"
    if not programs.is_dir():
        return None
    found = sorted(
        path for path in programs.iterdir()
        if path.is_file() and not path.is_symlink()
        and path.suffix.lower() == ".do"
        and path.name.startswith(gld.name))
    if not found:
        return None
    full = [path for path in found if path.stem.upper().endswith("_ALL")]
    return (full or found)[0]


def raw_files(master: Path | None) -> dict[str, list[Path]]:
    """The top-level .dta and .sav files of Data/Original and Data/Stata.

    The listing never goes into a subfolder, so an Archive folder is never
    read. A hidden file and a link are left out."""
    held: dict[str, list[Path]] = {"Original": [], "Stata": []}
    if master is None:
        return held
    for kind in held:
        folder = master / "Data" / kind
        if not folder.is_dir():
            continue
        held[kind] = sorted(
            path for path in folder.iterdir()
            if path.is_file() and not path.is_symlink()
            and not path.name.startswith(".")
            and path.suffix.lower() in DATA_SUFFIXES)
    return held


def questionnaire_files(master: Path | None) -> list[Path]:
    """The top-level files of Doc/Questionnaires of a raw master."""
    if master is None:
        return []
    folder = master / "Doc" / "Questionnaires"
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir()
                  if path.is_file() and not path.is_symlink()
                  and not path.name.startswith("."))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def family(path: Path) -> str:
    """The name stem of a dataset with the year removed, for example
    "lfs_ecstat_eng_{year}". Two years pair by this stem."""
    stem = path.stem.casefold()
    return YEAR_IN_NAME.sub("{year}", stem)


# ---------------------------------------------------------------------------
# reading a dataset
# ---------------------------------------------------------------------------


def _reader(path: Path):
    import pyreadstat  # noqa: PLC0415

    return (pyreadstat.read_dta if path.suffix.lower() == ".dta"
            else pyreadstat.read_sav)


def _read(path: Path, **options: Any):
    reader = _reader(path)
    try:
        return reader(str(path), **options)
    except UnicodeDecodeError:
        return reader(str(path), encoding=FALLBACK_ENCODING, **options)


def canonical_code(value: Any) -> str | None:
    """One code as text: 1.0 is "1", 2.5 is "2.5", a string stays as it is.
    None for a missing value. Ported from profile_sources.canonical_code of
    feat/adjacent-year-references (a5d7576)."""
    if value is None:
        return None
    if isinstance(value, str):
        return value if value != "" else None
    if isinstance(value, bool):
        return str(int(value))
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isnan(number) or math.isinf(number):
        return None
    if number == int(number):
        return str(int(number))
    try:
        text = format(Decimal(repr(number)), "f")
    except InvalidOperation:
        return repr(number)
    return text.rstrip("0").rstrip(".") if "." in text else text


@dataclass
class Dataset:
    """The metadata of one raw file. No data value is held here."""

    path: Path
    folder: str
    rows: int
    names: list[str]
    labels: dict[str, str]
    value_labels: dict[str, dict[str, str]]
    storage: dict[str, str]
    _sha256: str | None = field(default=None, repr=False)

    @property
    def family(self) -> str:
        return family(self.path)

    @property
    def sha256(self) -> str:
        if self._sha256 is None:
            self._sha256 = file_sha256(self.path)
        return self._sha256


def read_dataset(path: Path, folder: str) -> Dataset:
    """The metadata of one file: names, labels, value labels and storage."""
    _, meta = _read(path, metadataonly=True)
    names = [str(name) for name in (meta.column_names or [])]
    labels = {name: str((meta.column_names_to_labels or {}).get(name) or "")
              for name in names}
    types = dict(getattr(meta, "readstat_variable_types", {}) or {})
    storage = {name: ("text" if types.get(name) == "string" else "number")
               for name in names}
    value_labels: dict[str, dict[str, str]] = {}
    for name, held in (meta.variable_value_labels or {}).items():
        codes = {}
        for code, text in held.items():
            key = canonical_code(code)
            if key is not None:
                codes[key] = str(text or "")
        value_labels[str(name)] = codes
    return Dataset(path=path, folder=folder, rows=int(meta.number_rows or 0),
                   names=names, labels=labels, value_labels=value_labels,
                   storage=storage)


@dataclass
class Facts:
    """The aggregate facts of one raw variable in one year.

    ``shares`` is internal: it can hold up to MAX_COUNTED_CODES codes. The
    output gate (public) shows it only for MAX_SHOWN_CODES codes or fewer,
    and never for an identifier or a text column."""

    storage: str
    rows: int
    answers: int
    distinct: int
    all_integer: bool = False
    shares: dict[str, float] | None = None
    shares_2digit: dict[str, float] | None = None
    mean: float | None = None
    sd: float | None = None
    median: float | None = None
    minimum: float | None = None
    maximum: float | None = None
    total: float | None = None
    unique_rows: bool = False
    digit_codes: bool = True

    @property
    def missing_share(self) -> float:
        return 0.0 if not self.rows else (self.rows - self.answers) / self.rows


def _facts(series: Any, storage: str) -> Facts:
    import numpy as np  # noqa: PLC0415

    rows = int(len(series))
    if storage == "text":
        values = [value for value in series.tolist()
                  if isinstance(value, str) and value != ""]
        answers = len(values)
        counts: dict[str, int] = {}
        for value in values:
            counts[value] = counts.get(value, 0) + 1
        facts = Facts(storage=storage, rows=rows, answers=answers,
                      distinct=len(counts))
        facts.unique_rows = answers == rows and len(counts) == rows and rows > 0
        facts.digit_codes = all(code.strip().isdigit() for code in counts)
        if counts and len(counts) <= MAX_COUNTED_CODES:
            facts.shares = {code: count / answers
                            for code, count in counts.items()}
        return facts
    array = series.to_numpy(dtype=np.float64, na_value=np.nan)
    values = array[~np.isnan(array)]
    answers = int(values.size)
    facts = Facts(storage=storage, rows=rows, answers=answers, distinct=0)
    if not answers:
        return facts
    unique, counts = np.unique(values, return_counts=True)
    facts.distinct = int(unique.size)
    facts.unique_rows = answers == rows and facts.distinct == rows
    facts.all_integer = bool(np.all(values == np.floor(values)))
    facts.mean = float(values.mean())
    facts.sd = float(values.std())
    facts.median = float(np.median(values))
    facts.minimum = float(values.min())
    facts.maximum = float(values.max())
    facts.total = float(values.sum())
    if facts.distinct <= MAX_COUNTED_CODES:
        facts.shares = {canonical_code(code): int(count) / answers
                        for code, count in zip(unique.tolist(), counts.tolist())}
    if facts.all_integer and facts.minimum >= 0 and facts.maximum <= 9999:
        groups = np.floor(values / 100)
        g_unique, g_counts = np.unique(groups, return_counts=True)
        facts.shares_2digit = {canonical_code(code): int(count) / answers
                               for code, count in zip(g_unique.tolist(),
                                                      g_counts.tolist())}
    return facts


def read_facts(dataset: Dataset) -> dict[str, Facts]:
    """The facts of every variable of one file. The data stays in memory
    only while the facts are counted."""
    frame, _ = _read(dataset.path)
    held = {}
    for name in dataset.names:
        if name in frame.columns:
            held[name] = _facts(frame[name], dataset.storage.get(name, "number"))
    del frame
    return held


def is_identifier(name: str, facts: Facts | None) -> bool:
    """An identifier: an ID-like name (python_profiles.ID_LIKE), or a column
    that is unique for each row with more than MAX_SHOWN_CODES values."""
    if ID_LIKE.search(name.casefold()):
        return True
    return bool(facts and facts.unique_rows
                and facts.distinct > MAX_SHOWN_CODES)


# ---------------------------------------------------------------------------
# the bridge between the do-file's .dta files and the compared files
# ---------------------------------------------------------------------------

CONVERTER_NAME = re.compile(r"^_v\d+$")


@dataclass
class Bridge:
    """The map of one .dta file that the do-file loads to one compared file
    of the same year. ``names`` maps a .dta name to the compared name."""

    source: Dataset
    target: Dataset | None
    method: str
    names: dict[str, str]

    def target_name(self, name: str) -> str | None:
        return self.names.get(name)


def bridge(source: Dataset, compared: list[Dataset]) -> Bridge:
    """Map one loaded .dta file to the compared file of the same year.

    The file itself, when it is compared. Else the compared file with the
    same name stem, or else the same row count and the most shared names.
    The names map by position when both files have the same number of
    variables and nine in ten positions hold the same name. That maps the
    _vN names that import spss gives to long names. Else the names map only
    when they are equal."""
    for candidate in compared:
        if candidate.path == source.path:
            return Bridge(source, candidate, "the same file",
                          {name: name for name in source.names})
    stem = source.path.stem.casefold()
    same_stem = [candidate for candidate in compared
                 if candidate.path.stem.casefold() == stem
                 and candidate.rows == source.rows]
    pool = same_stem or [candidate for candidate in compared
                         if candidate.rows == source.rows]

    def shared(candidate: Dataset) -> int:
        return len(set(candidate.names) & set(source.names))

    best = max(pool, key=shared, default=None)
    if best is None or (not same_stem and shared(best) == 0):
        return Bridge(source, None, "no partner", {})
    if len(best.names) == len(source.names):
        same = sum(1 for one, two in zip(source.names, best.names)
                   if one == two)
        if same >= 0.9 * len(source.names):
            return Bridge(source, best, "by position",
                          dict(zip(source.names, best.names)))
    target = set(best.names)
    return Bridge(source, best, "by name",
                  {name: name for name in source.names if name in target})
