"""The surveys the join tests run against. Every number is invented.

The owner's words: "it doesnt do the merging for all the datasets. it
only did it for the master and one using. It has to do it for each....
against the master", and "the goal is to merge all the datasets that are
relevant. those tagged as U during the classification into Master
dataset (M), and there should be none of those U set that is left out".

``build_eight`` writes a master and eight U datasets. The master,
``persons.dta``, holds 30 households of 3 persons on hhid pid, with the
sampling unit and the weight, so the master rule chooses it. Four person
modules hold one row per person on hhid pid, so each joins 1:1. Four
household modules hold one row per household on hhid, so each joins
m:1. A slow agent spends a share of time and requests on every one of
them.

``build_names_differ`` writes the owner's case of different names: the
master keys a person on ea hhno mem_no, and the module ``educ.dta`` keys
the same person on hhid line. The household number is the same code on
both sides, and so is the line, under other names.

``build_partial`` writes the partial overlap: the master keys a person
on hhid pid, and ``health.dta`` keys the same person on hhid line. The
two keys share hhid by name, and neither side is unique on hhid alone,
so the old same-name rule found an m:m join.

``build_blocks`` writes the three measured blocks of a join, beside a
join that holds: ``codes.dta`` repeats hhid (m:m on hhid), ``other.dta``
holds households the master does not hold (no shared value), and
``amounts.dta`` carries ``amount``, a column with fractional values.

``build_three`` writes a master and three U datasets for the real Stata
run: a person module on the same names (1:1), a household module (m:1)
and a person module under other names (1:1).

``build_owner_names`` writes the owner's names again, with two household
modules: the code suggests that each joins from the person module on
hhid, and the merge of the person module renames hhid to hhno.
``build_roster_chain`` writes a household master, a person roster under
another household name, and a job file that joins from the roster.
``build_dropped_column`` writes a join that names a column the merge of
its source dataset drops.

``build_person_chain`` writes the checker's case: a master keyed on ea
hhno mem_no, a person module on hhid line, a job file that joins from
the person module, and an occupation lookup that joins from the job
file. ``build_quarter_chain`` writes the same modules beside a master in
two quarter slices, with different households or with the same ones.

Two sentinels sit in DATA cells and nowhere else: the text
"SENTINEL_LEAK" and the number 424242. The boundary tests grep every
prompt, every answer and every report for both.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyreadstat

SENTINEL_TEXT = "SENTINEL_LEAK"
SENTINEL_NUMBER = 424242

HOUSEHOLDS = 30
PERSONS = 3
FIRST = 1001


def _people():
    for hhid in range(FIRST, FIRST + HOUSEHOLDS):
        for pid in range(1, PERSONS + 1):
            yield hhid, pid


def _folder(root: Path, name: str) -> tuple[Path, Path]:
    survey = Path(root) / name
    stata = survey / f"{name}_V01_M" / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    return survey, stata


def stata_dir(survey: Path) -> Path:
    return Path(survey) / f"{Path(survey).name}_V01_M" / "Data" / "Stata"


def _write(stata: Path, name: str, rows: list[dict], labels: dict) -> None:
    pyreadstat.write_dta(pd.DataFrame(rows), str(stata / name),
                         column_labels=labels)


def _master(stata: Path, name: str = "persons.dta") -> None:
    rows = []
    for number, (hhid, pid) in enumerate(_people()):
        rows.append({"hhid": hhid, "pid": pid, "psu": 1 + hhid % 6,
                     "wgt": 100.25 + hhid % 7,
                     "age": 20 + (hhid * 3 + pid * 7) % 50,
                     "note": SENTINEL_TEXT if number == 4 else f"n{number}",
                     "income": float(SENTINEL_NUMBER) if number == 7
                     else 500.5 + number})
    _write(stata, name, rows, {
        "hhid": "Household identifier", "pid": "Person line number",
        "psu": "Primary sampling unit", "wgt": "Survey weight",
        "age": "Age in years", "note": "Interviewer note",
        "income": "Monthly income"})


def answer_for(master: str, master_words: str,
               others: dict[str, str]) -> dict:
    """The classification a scripted adapter gives, every dataset relevant."""
    datasets = [{"relevant": True,
                 "relevance_reason": "A GLD variable can come from it.",
                 "file": master, "classification": master_words,
                 "concepts": ["sampling design", "age", "household and "
                              "person keys"],
                 "note": "One row per person."}]
    for name, words in others.items():
        datasets.append({
            "relevant": True,
            "relevance_reason": "A GLD variable can come from it.",
            "file": name, "classification": words,
            "concepts": ["a module of the survey", "household keys",
                         "one topic"],
            "note": "One module of the survey."})
    return {"datasets": datasets}


# ---------------------------------------------------------------------------
# a master and eight U datasets
# ---------------------------------------------------------------------------

PERSON_MODULES = {"p_educ.dta": ("educ", "educy", "Years of education"),
                  "p_health.dta": ("health", "sick", "Was sick last month"),
                  "p_labor.dta": ("labor", "empstat", "Employment status"),
                  "p_income.dta": ("income", "band", "Income band")}
HOUSEHOLD_MODULES = {
    "h_housing.dta": ("housing household-only", "rooms", "Rooms"),
    "h_agri.dta": ("agri household-only", "plots", "Plots farmed"),
    "h_migration.dta": ("migration", "movers", "Members who moved"),
    "h_demog.dta": ("demog household-only", "size", "Household size")}
EIGHT = {**{name: words for name, (words, _, _) in PERSON_MODULES.items()},
         **{name: words for name, (words, _, _)
            in HOUSEHOLD_MODULES.items()}}
EIGHT_ANSWER = answer_for("persons.dta", "labor & demog", EIGHT)


def build_eight(root: Path) -> Path:
    survey, stata = _folder(root, "EIG_2026_LFS")
    _master(stata)
    for name, (_, column, label) in PERSON_MODULES.items():
        _write(stata, name,
               [{"hhid": hhid, "pid": pid, column: (hhid + pid) % 5}
                for hhid, pid in _people()],
               {"hhid": "Household identifier", "pid": "Person line number",
                column: label})
    for name, (_, column, label) in HOUSEHOLD_MODULES.items():
        _write(stata, name,
               [{"hhid": hhid, column: 1 + hhid % 4}
                for hhid in range(FIRST, FIRST + HOUSEHOLDS)],
               {"hhid": "Household identifier", column: label})
    return survey


# ---------------------------------------------------------------------------
# different names: ea hhno mem_no against hhid line
# ---------------------------------------------------------------------------

NAMES_ANSWER = answer_for("lfs.dta", "labor", {"educ.dta": "educ"})


def build_names_differ(root: Path) -> Path:
    """The master holds ea, hhno and mem_no. hhno numbers every household
    of the survey once, so hhno mem_no already identify a person, and the
    module's hhid line are the same two codes under other names."""
    survey, stata = _folder(root, "NAM_2026_LFS")
    rows, module = [], []
    for number, (hhid, pid) in enumerate(_people()):
        rows.append({"ea": 10 + hhid % 5, "hhno": hhid, "mem_no": pid,
                     "psu": 1 + hhid % 6, "wgt": 90.5 + hhid % 3,
                     "note": SENTINEL_TEXT if number == 2 else f"n{number}"})
        module.append({"hhid": hhid, "line": pid, "educy": (hhid + pid) % 16})
    _write(stata, "lfs.dta", rows, {
        "ea": "Enumeration area", "hhno": "Household number",
        "mem_no": "Member number", "psu": "Primary sampling unit",
        "wgt": "Survey weight", "note": "Interviewer note"})
    _write(stata, "educ.dta", module, {
        "hhid": "Household identifier", "line": "Line number of the person",
        "educy": "Years of education"})
    return survey


# ---------------------------------------------------------------------------
# the partial overlap: hhid pid against hhid line
# ---------------------------------------------------------------------------

PARTIAL_ANSWER = answer_for("persons.dta", "labor", {"health.dta": "health"})


def build_partial(root: Path) -> Path:
    survey, stata = _folder(root, "PAR_2026_LFS")
    _master(stata)
    _write(stata, "health.dta",
           [{"hhid": hhid, "line": pid, "sick": (hhid * pid) % 2}
            for hhid, pid in _people()],
           {"hhid": "Household identifier",
            "line": "Line number of the person",
            "sick": "Was sick last month"})
    return survey


# ---------------------------------------------------------------------------
# the measured blocks of a join
# ---------------------------------------------------------------------------

BLOCKS_ANSWER = answer_for("persons.dta", "labor",
                           {"codes.dta": "demog", "other.dta": "health",
                            "amounts.dta": "income"})


def build_blocks(root: Path) -> Path:
    survey, stata = _folder(root, "BLK_2026_LFS")
    _master(stata)
    # Two rows per household and a line: hhid repeats on both sides.
    _write(stata, "codes.dta",
           [{"hhid": hhid, "line": line, "code": line}
            for hhid in range(FIRST, FIRST + HOUSEHOLDS)
            for line in (1, 2)],
           {"hhid": "Household identifier",
            "line": "Line number of the person", "code": "A code"})
    # Households the master does not hold.
    _write(stata, "other.dta",
           [{"hhid": hhid + 4000, "line": pid, "sick": 1}
            for hhid, pid in _people()],
           {"hhid": "Household identifier",
            "line": "Line number of the person",
            "sick": "Was sick last month"})
    # A column with fractional values.
    _write(stata, "amounts.dta",
           [{"hhid": hhid, "amount": 10.5 + hhid}
            for hhid in range(FIRST, FIRST + HOUSEHOLDS)],
           {"hhid": "Household identifier", "amount": "Amount received"})
    return survey


# ---------------------------------------------------------------------------
# a master and three U datasets, for the real Stata run
# ---------------------------------------------------------------------------

THREE_ANSWER = answer_for("persons.dta", "labor & demog",
                          {"educ.dta": "educ",
                           "housing.dta": "housing household-only",
                           "health.dta": "health"})


def build_three(root: Path) -> Path:
    survey, stata = _folder(root, "THR_2026_LFS")
    _master(stata)
    _write(stata, "educ.dta",
           [{"hhid": hhid, "pid": pid, "educy": (hhid + pid) % 16}
            for hhid, pid in _people()],
           {"hhid": "Household identifier", "pid": "Person line number",
            "educy": "Years of education"})
    _write(stata, "housing.dta",
           [{"hhid": hhid, "rooms": 1 + hhid % 4}
            for hhid in range(FIRST, FIRST + HOUSEHOLDS)],
           {"hhid": "Household identifier", "rooms": "Rooms"})
    _write(stata, "health.dta",
           [{"hhid": hhid, "line": pid, "sick": (hhid * pid) % 2}
            for hhid, pid in _people()],
           {"hhid": "Household identifier",
            "line": "Line number of the person",
            "sick": "Was sick last month"})
    return survey


# ---------------------------------------------------------------------------
# a join that takes its master columns from another U dataset, whose own
# merge renamed them
# ---------------------------------------------------------------------------

OWNER_ANSWER = answer_for("lfs.dta", "labor & demog",
                          {"educ.dta": "educ",
                           "hh1.dta": "housing household-only",
                           "hh2.dta": "housing household-only"})


def build_owner_names(root: Path) -> Path:
    """The owner's names. The master keys a person on hhno mem_no, the
    person module ``educ.dta`` on hhid line, and two household modules on
    hhid. The code suggests that each household module joins from
    educ.dta on hhid, and the merge of educ.dta renames its hhid to
    hhno. The master holds no hhid, so the step must join on hhno."""
    survey, stata = _folder(root, "OWN_2026_LFS")
    rows, module = [], []
    for number, (hhid, pid) in enumerate(_people()):
        rows.append({"hhno": hhid, "mem_no": pid, "psu": 1 + hhid % 6,
                     "wgt": 80.5 + hhid % 4,
                     "age": 18 + (hhid + 5 * pid) % 40,
                     "note": SENTINEL_TEXT if number == 3 else f"n{number}"})
        module.append({"hhid": hhid, "line": pid,
                       "educy": (hhid + pid) % 12})
    _write(stata, "lfs.dta", rows, {
        "hhno": "Household number", "mem_no": "Member number",
        "psu": "Primary sampling unit", "wgt": "Survey weight",
        "age": "Age in years", "note": "Interviewer note"})
    _write(stata, "educ.dta", module, {
        "hhid": "Household identifier", "line": "Line number of the person",
        "educy": "Years of education"})
    households = range(FIRST, FIRST + HOUSEHOLDS)
    _write(stata, "hh1.dta",
           [{"hhid": hhid, "rooms": 1 + hhid % 4} for hhid in households],
           {"hhid": "Household identifier", "rooms": "Number of rooms"})
    _write(stata, "hh2.dta",
           [{"hhid": hhid, "water": hhid % 2} for hhid in households],
           {"hhid": "Household identifier", "water": "Piped water"})
    return survey


ROSTER_ANSWER = answer_for("hhm.dta", "housing household-only",
                           {"persons.dta": "demog", "jobs.dta": "labor"})


def roster_people():
    """(household, person) of the person roster: one to three persons."""
    for hhid in range(FIRST, FIRST + HOUSEHOLDS):
        for pid in range(1, 2 + hhid % 3):
            yield hhid, pid


def roster_jobs(hhid: int, pid: int) -> int:
    """How many jobs one person holds: none, one or two."""
    return (hhid + pid) % 3


def build_roster_chain(root: Path) -> Path:
    """A household master on hhid. The person roster keys a person on
    hh_code pid and joins the master 1:m on hhid = hh_code. The job file
    keys a job on hh_code pid jobno and joins from the roster on
    hh_code pid. The merge of the roster renames hh_code to hhid, so the
    running master holds hhid pid, one row per person, and the job join
    is 1:m on hhid pid = hh_code pid."""
    survey, stata = _folder(root, "HHM_2026_LFS")
    households = range(FIRST, FIRST + HOUSEHOLDS)
    _write(stata, "hhm.dta",
           [{"hhid": hhid, "psu": 1 + hhid % 6, "wgt": 40.5 + hhid % 3,
             "rooms": 1 + hhid % 4,
             "note": SENTINEL_TEXT if hhid == FIRST + 2 else f"n{hhid}"}
            for hhid in households],
           {"hhid": "Household identifier", "psu": "Primary sampling unit",
            "wgt": "Household weight", "rooms": "Number of rooms",
            "note": "Interviewer note"})
    _write(stata, "persons.dta",
           [{"hh_code": hhid, "pid": pid, "age": 10 + 7 * pid}
            for hhid, pid in roster_people()],
           {"hh_code": "Household code", "pid": "Person line number",
            "age": "Age in years"})
    _write(stata, "jobs.dta",
           [{"hh_code": hhid, "pid": pid, "jobno": job, "hours": 5 + 3 * job}
            for hhid, pid in roster_people()
            for job in range(1, 1 + roster_jobs(hhid, pid))],
           {"hh_code": "Household code", "pid": "Person line number",
            "jobno": "Job record number", "hours": "Hours worked"})
    return survey


DROPPED_ANSWER = answer_for("lfs.dta", "labor & demog",
                            {"educ.dta": "educ",
                             "hh1.dta": "housing household-only"})

OLD_FRAME = 5000


def build_dropped_column(root: Path) -> Path:
    """A join that names a column the merge of its source dataset drops.

    The master keys a person on hhno mem_no. ``educ.dta`` keys the person
    on hhid line and also carries hhno, the household number of an older
    frame (hhid + 5000). Its merge renames hhid to hhno, so it drops its
    own hhno first: the master's key column wins. ``hh1.dta`` holds the
    older frame's hhno. A join of hh1.dta from educ.dta on hhno is
    measured m:1 on the two files, but the running master holds no hhno
    of educ.dta, and its own hhno holds other codes."""
    survey, stata = _folder(root, "DRP_2026_LFS")
    rows, module = [], []
    for number, (hhid, pid) in enumerate(_people()):
        rows.append({"hhno": hhid, "mem_no": pid, "psu": 1 + hhid % 6,
                     "wgt": 70.5 + hhid % 5,
                     "note": SENTINEL_TEXT if number == 5 else f"n{number}"})
        module.append({"hhid": hhid, "line": pid, "hhno": hhid + OLD_FRAME,
                       "educy": (hhid + pid) % 12})
    _write(stata, "lfs.dta", rows, {
        "hhno": "Household number", "mem_no": "Member number",
        "psu": "Primary sampling unit", "wgt": "Survey weight",
        "note": "Interviewer note"})
    _write(stata, "educ.dta", module, {
        "hhid": "Household identifier", "line": "Line number of the person",
        "hhno": "Household number in the older frame",
        "educy": "Years of education"})
    _write(stata, "hh1.dta",
           [{"hhno": hhid + OLD_FRAME, "rooms": 1 + hhid % 4}
            for hhid in range(FIRST, FIRST + HOUSEHOLDS)],
           {"hhno": "Household number in the older frame",
            "rooms": "Number of rooms"})
    return survey


# ---------------------------------------------------------------------------
# a join from a merged U dataset, counted on the stack of the master
# ---------------------------------------------------------------------------

CHAIN_ANSWER = answer_for("lfs.dta", "demog",
                          {"educ.dta": "educ", "jobs.dta": "labor",
                           "occ_codes.dta": "occupation-lookup"})
SECOND_ROSTER_ANSWER = answer_for(
    "lfs.dta", "demog",
    {"educ.dta": "educ", "jobs.dta": "labor",
     "occ_codes.dta": "occupation-lookup", "train.dta": "educ"})


def chain_jobs(hhid: int, line: int) -> int:
    """How many jobs one person holds: none, one or two."""
    return (hhid + line) % 3


def chain_trainings(hhid: int, line: int) -> int:
    """How many trainings one person had: none, one or two."""
    return (hhid + 2 * line) % 3


def chain_occ(hhid: int, line: int, job: int) -> int:
    """The occupation code of one job: one of four codes."""
    return 100 + ((hhid + line + job) % 4) * 11


def chain_rows() -> int:
    """The rows after the job merge with the keep rule 1 3: one row per
    job, and one row for a person with no job."""
    return sum(max(1, chain_jobs(hhid, pid)) for hhid, pid in _people())


def _chain_modules(stata: Path, second_roster: bool = False,
                   lookup: bool = True) -> None:
    """educ.dta, jobs.dta and, with ``lookup``, occ_codes.dta, in the
    module's own names."""
    _write(stata, "educ.dta",
           [{"hhid": hhid, "line": pid, "educy": (hhid + pid) % 12}
            for hhid, pid in _people()],
           {"hhid": "Household identifier",
            "line": "Line number of the person",
            "educy": "Years of education"})
    _write(stata, "jobs.dta",
           [{"hhid": hhid, "line": pid, "jobno": job,
             "occ": chain_occ(hhid, pid, job), "hours": 8 + 4 * job}
            for hhid, pid in _people()
            for job in range(1, 1 + chain_jobs(hhid, pid))],
           {"hhid": "Household identifier",
            "line": "Line number of the person",
            "jobno": "Job number", "occ": "Occupation code",
            "hours": "Hours worked"})
    if lookup:
        _write(stata, "occ_codes.dta",
               [{"occ": 100 + 11 * k, "skill": 1 + k % 3} for k in range(4)],
               {"occ": "Occupation code", "skill": "Skill level"})
    if second_roster:
        _write(stata, "train.dta",
               [{"hhid": hhid, "line": pid, "trainno": number,
                 "tdays": 2 + number}
                for hhid, pid in _people()
                for number in range(1, 1 + chain_trainings(hhid, pid))],
               {"hhid": "Household identifier",
                "line": "Line number of the person",
                "trainno": "Training number", "tdays": "Days of training"})


ACTIVITY_ANSWER = answer_for(
    "lfs.dta", "demog",
    {"educ.dta": "educ", "jobs.dta": "labor",
     "occ_codes.dta": "occupation-lookup", "acts.dta": "labor"})


def build_person_chain(root: Path, second_roster: bool = False,
                       activities: bool = False) -> Path:
    """The checker's case. The master keys a person on ea hhno mem_no.
    ``educ.dta`` keys the same person on hhid line and joins 1:1 on
    hhno mem_no = hhid line. ``jobs.dta`` keys a job on hhid line jobno
    and joins from educ.dta on hhid line. The merge of educ.dta renames
    hhid line to hhno mem_no, and the master holds one row per hhno
    mem_no, so the job join is 1:m. ``occ_codes.dta`` joins m:1 from
    jobs.dta on occ. With ``second_roster``, ``train.dta`` keys a
    training on hhid line trainno and also joins from educ.dta: after
    the 1:m job step the plan cannot show that the running master is
    unique on hhno mem_no, so that join does not fit. With
    ``activities``, ``acts.dta`` keys an activity on hhid line jobno
    actno and joins 1:m from jobs.dta on hhid line jobno, the running
    master's key after the job step."""
    survey, stata = _folder(root, "CHN_2026_LFS")
    rows = []
    for number, (hhid, pid) in enumerate(_people()):
        rows.append({"ea": 1 + hhid % 5, "hhno": hhid, "mem_no": pid,
                     "psu": 1 + hhid % 5, "wgt": 60.5 + hhid % 3,
                     "age": 16 + (hhid + 3 * pid) % 45,
                     "note": SENTINEL_TEXT if number == 6 else f"n{number}",
                     "pay": float(SENTINEL_NUMBER) if number == 8
                     else 300.5 + number})
    _write(stata, "lfs.dta", rows, {
        "ea": "Enumeration area", "hhno": "Household number",
        "mem_no": "Member number", "psu": "Primary sampling unit",
        "wgt": "Survey weight", "age": "Age in years",
        "note": "Interviewer note", "pay": "Monthly pay"})
    _chain_modules(stata, second_roster)
    if activities:
        _write(stata, "acts.dta",
               [{"hhid": hhid, "line": pid, "jobno": job, "actno": act,
                 "mins": 15 * act}
                for hhid, pid in _people()
                for job in range(1, 1 + chain_jobs(hhid, pid))
                for act in (1, 2)],
               {"hhid": "Household identifier",
                "line": "Line number of the person", "jobno": "Job number",
                "actno": "Activity number", "mins": "Minutes spent"})
    return survey


QUARTER_ANSWER = answer_for("lfs_q1.dta", "demog q1-only",
                            {"lfs_q2.dta": "demog q2-only",
                             "educ.dta": "educ", "jobs.dta": "labor"})


def build_quarter_chain(root: Path, same_households: bool = False) -> Path:
    """The master in two quarter slices, ``lfs_q1.dta`` and
    ``lfs_q2.dta``, each keyed on hhno mem_no with the quarter as a
    constant. ``educ.dta`` and ``jobs.dta`` are as in
    ``build_person_chain``, and there is no lookup. By default the two
    quarters hold different households, so the appended master holds
    each hhno mem_no once and the job join from educ.dta is 1:m. With
    ``same_households`` both quarters hold every person, so the appended
    master repeats hhno mem_no, and a count of the two slices shows it:
    the job join would be m:m."""
    survey, stata = _folder(root, "QTR_2026_LFS")
    people = list(_people())
    for quarter in (1, 2):
        held = [(hhid, pid) for hhid, pid in people
                if same_households or hhid % 2 == quarter - 1]
        _write(stata, f"lfs_q{quarter}.dta",
               [{"hhno": hhid, "mem_no": pid, "quarter": quarter,
                 "psu": 1 + hhid % 5, "wgt": 50.5 + hhid % 4,
                 "age": 15 + (hhid + pid) % 50,
                 "note": (SENTINEL_TEXT if (number, quarter) == (2, 1)
                          else f"q{quarter}n{number}")}
                for number, (hhid, pid) in enumerate(held)],
               {"hhno": "Household number", "mem_no": "Member number",
                "quarter": "Quarter of the interview",
                "psu": "Primary sampling unit", "wgt": "Survey weight",
                "age": "Age in years", "note": "Interviewer note"})
    _chain_modules(stata, lookup=False)
    return survey
