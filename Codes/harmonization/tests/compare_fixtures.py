"""Invented survey pairs for the harmonize-compare tests.

Every country, survey, name, label and number here is invented. The shape
follows GEO: a raw master with a .dta file per year, a GLD folder with the
do-file of the reference year, and a GLD folder with a Work folder for the
new year.

``make_pair`` writes XYZ_2030_LFS (the reference) and XYZ_2031_LFS (the new
year). The new year is the reference data with its rows shuffled and the
year codes moved by one. So with no change the two years have the same
distributions. A test passes ``change`` to
plant one change in the new year.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROWS = 2000
REF_YEAR = 2030
NEW_YEAR = 2031

LABELS = {
    "HH_ID": "Household number", "MemberNo": "Member number",
    "Person_ID": "Person serial number", "Year": "Year of the interview",
    "Quarter": "Quarter number", "Month": "Month of the interview",
    "Weight": "Personal weight", "Sex": "Sex", "Age": "Age in years",
    "Region": "Region of residence", "Urban_Rural": "Urban or rural",
    "Education": "Highest level of education completed",
    "Relationship": "Relationship to the head", "Marital": "Marital status",
    "Employed": "Worked in the last week", "Seeking": "Looked for work",
    "Status": "Status in employment", "Sector": "Sector of the main job",
    "Contract": "Has a written contract", "Firm_size": "Persons at the workplace",
    "Hours": "Hours actually worked", "Unemp_dur": "Duration of the job search",
    "Reason_nlf": "Main reason for not seeking work",
    "Underemp": "Wants to work more hours", "Industry": "Industry code",
    "Occupation": "Occupation code", "Wage": "Last monthly wage",
    "Name_text": "Name of the person",
}
VALUE_LABELS = {
    "Sex": {1: "Male", 2: "Female"},
    "Region": {1: "North", 2: "South", 3: "East", 4: "West", 5: "Capital"},
    "Urban_Rural": {1: "Urban", 2: "Rural"},
    "Education": {1: "None", 2: "Primary", 3: "Lower secondary",
                  4: "Upper secondary", 5: "Post-secondary", 6: "University"},
    "Relationship": {1: "Head", 2: "Spouse", 3: "Child", 4: "Parent",
                     5: "Other"},
    "Marital": {1: "Married", 2: "Never married", 3: "Divorced",
                4: "Widowed"},
    "Employed": {0: "No", 1: "Yes"}, "Seeking": {0: "No", 1: "Yes"},
    "Status": {1: "Employee", 2: "Employer", 3: "Own account",
               4: "Family worker"},
    "Sector": {1: "Public", 2: "Private", 3: "NGO"},
    "Contract": {1: "Yes", 2: "No"},
    "Firm_size": {1: "1", 2: "2-9", 3: "10-49", 4: "50-99", 5: "100 or more"},
    "Unemp_dur": {1: "Less than 3 months", 2: "3 to 11 months",
                  3: "1 to 2 years", 4: "More than 2 years"},
    "Reason_nlf": {1: "Student", 2: "Homemaker", 3: "Retired",
                   4: "Disabled", 5: "Other"},
    "Underemp": {0: "No", 1: "Yes"},
}
INDUSTRY = [111, 1010, 1410, 2511, 3510, 4100, 4520, 4711, 4921, 5510,
            5610, 6110, 6419, 6810, 7110, 8010, 8411, 8510, 8610, 9601]
OCCUPATION = [1120, 1324, 2211, 2310, 2411, 3112, 3313, 4110, 4311, 5120,
              5223, 6111, 7112, 7231, 8322, 9112, 9211, 9313, 9621, 310]


def base_frame(seed: int = 11):
    """The reference data: 2000 invented rows."""
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    rng = np.random.default_rng(seed)
    index = np.arange(ROWS)

    def pick(codes, shares):
        return rng.choice(codes, size=ROWS, p=shares).astype(float)

    frame = pd.DataFrame({
        "HH_ID": (10000 + index // 3).astype(float),
        "MemberNo": (index % 3 + 1).astype(float),
        "Person_ID": (900000 + index).astype(float),
        "Year": np.full(ROWS, float(REF_YEAR)),
        "Quarter": (1 + index % 4).astype(float),
        "Month": (1 + index % 12).astype(float),
        "Weight": rng.uniform(100, 300, ROWS).round(3),
        "Sex": np.where(index % 25 < 13, 1.0, 2.0),
        "Age": rng.integers(15, 91, ROWS).astype(float),
        "Region": (1 + index % 5).astype(float),
        "Urban_Rural": np.where(index % 7 < 4, 1.0, 2.0),
        "Education": pick([1, 2, 3, 4, 5, 6], [.1, .2, .2, .2, .2, .1]),
        "Relationship": pick([1, 2, 3, 4, 5], [.3, .2, .3, .1, .1]),
        "Marital": pick([1, 2, 3, 4], [.5, .3, .1, .1]),
        "Employed": pick([0, 1], [.4, .6]),
        "Seeking": pick([0, 1], [.8, .2]),
        "Status": pick([1, 2, 3, 4], [.6, .1, .2, .1]),
        "Sector": pick([1, 2, 3], [.3, .6, .1]),
        "Contract": pick([1, 2], [.7, .3]),
        "Firm_size": pick([1, 2, 3, 4, 5], [.2, .3, .2, .1, .2]),
        "Hours": rng.integers(1, 81, ROWS).astype(float),
        "Unemp_dur": pick([1, 2, 3, 4], [.3, .3, .2, .2]),
        "Reason_nlf": pick([1, 2, 3, 4, 5], [.3, .3, .2, .1, .1]),
        "Underemp": pick([0, 1], [.9, .1]),
        "Industry": rng.choice(INDUSTRY, ROWS).astype(float),
        "Occupation": rng.choice(OCCUPATION, ROWS).astype(float),
        "Wage": rng.uniform(100, 2000, ROWS).round(2),
        "Name_text": ["Person " + "".join(rng.choice(list("abcdefghij"), 6))
                      for _ in index],
    })
    return frame


DO_FILE = r"""
/* An invented GLD do-file of XYZ 2030. */
clear
local path_in_stata "C:/somewhere/XYZ_2030_LFS_V01_M/Data/Stata"
use "`path_in_stata'/person_2030.dta"
{extra_merge}
drop if mi(Age)
{assembly}

*<_hhid_>
	tostring HH_ID, gen(helper_hh) format(%05.0f)
	gen hhid = helper_hh
*</_hhid_>

*<_pid_>
	egen pid = concat(hhid MemberNo), punct(-)
*</_pid_>

*<_wave_>
	gen wave = .
	replace wave = 1 if Quarter == 1
	replace wave = 2 if Quarter == 2
	replace wave = 3 if Quarter == 3
	replace wave = 4 if Quarter == 4
*</_wave_>

*<_int_year_>
	gen int_year = Year
*</_int_year_>

*<_int_month_>
	gen int_month = Month
*</_int_month_>

*<_weight_>
	gen hlpr_wgt = Weight
	gen weight = hlpr_wgt
	label var weight "Survey sampling weight"
*</_weight_>

*<_weight_q_>
	gen weight_q = hlpr_wgt
*</_weight_q_>

*<_survey_>
	gen survey = "LFS"
*</_survey_>

*<_age_>
	gen age = Age
	replace age = 98 if age > 98 & age != .
*</_age_>

*<_male_>
	gen male = Sex
	recode male (2=0)
	la de lblmale 1 "Male" 0 "Female"
	label values male lblmale
*</_male_>

*<_marital_>
	gen marital = Marital
	recode marital (3=4) (4=5)
*</_marital_>

*<_relationcs_>
	gen relationcs = Relationship
*</_relationcs_>

*<_relationharm_>
	gen byte relationharm = Relationship
	recode relationharm (5=6)
*<_relationharm_>

*<_subnatid1_>
	gen subnatid1 = ""
	replace subnatid1 = "1 - North" if Region == 1
	replace subnatid1 = "2 - South" if Region == 2
	replace subnatid1 = "3 - East" if Region == 3
	replace subnatid1 = "4 - West" if Region == 4
	replace subnatid1 = "5 - Capital" if Region == 5
*</_subnatid1_>

*<_urban_>
	gen urban = .
	replace urban = 1 if Urban_Rural == 1
	replace urban = 0 if Urban_Rural == 2
*</_urban_>

*<_ed_mod_age_>
	gen byte ed_mod_age = 15
*</_ed_mod_age_>

*<_school_>
	gen school = .
*</_school_>

*<_literacy_>
	gen byte literacy = .
	replace literacy = 0 if Education == 1
	replace literacy = 1 if inrange(Education, 2, 6)
*</_literacy_>

*<_educat7_>
	gen byte educat7 = .
	replace educat7 = 1 if Education == 1
	replace educat7 = 3 if inlist(Education, 2, 3)
	replace educat7 = 5 if inrange(Education, 4, 5)
	replace educat7 = 7 if Education == 6
*</_educat7_>

*<_educat_orig_>
	gen educat_orig = Education
*</_educat_orig_>

local ed_var school literacy educat7
foreach v of local ed_var {
	replace `v' = . if age < ed_mod_age & !missing(age)
}

*<_minlaborage_>
	gen byte minlaborage = 15
*</_minlaborage_>

*<_lstatus_>
	gen byte lstatus = .
	gen seek = Seeking == 1
	replace lstatus = 1 if Employed == 1
	replace lstatus = 2 if Employed == 0 & seek == 1
	replace lstatus = 3 if lstatus == .
	replace lstatus = . if age < minlaborage
*</_lstatus_>

*<_icls_v_>
	gen icls_v = "ICLS-19"
*</_icls_v_>

*<_potential_lf_>
	gen potential_lf = .
	replace potential_lf = 1 if seek == 1
	replace potential_lf = 0 if seek == 0
	replace potential_lf = . if lstatus != 3
*</_potential_lf_>

*<_underemployment_>
	gen underemployment = Underemp
	replace underemployment = . if lstatus != 1
*</_underemployment_>

*<_nlfreason_>
	gen byte nlfreason = .
	replace nlfreason = 1 if Reason_nlf == 1
	replace nlfreason = 2 if Reason_nlf == 2
	replace nlfreason = 3 if Reason_nlf == 3
	replace nlfreason = 4 if Reason_nlf == 4
	replace nlfreason = 5 if Reason_nlf == 5
	replace nlfreason = . if lstatus != 3
*</_nlfreason_>

*<_unempldur_l_>
	gen byte unempldur_l = Unemp_dur
	recode unempldur_l (1=0) (2=3) (3=12) (4=24)
*</_unempldur_l_>

*<_unempldur_u_>
	gen byte unempldur_u = Unemp_dur
	recode unempldur_u (1=3) (2=11) (3=24) (4=.)
*</_unempldur_u_>

*<_empstat_>
	gen byte empstat = Status
	recode empstat (3=4) (4=2)
	replace empstat = . if lstatus != 1
*</_empstat_>

*<_ocusec_>
	gen byte ocusec = Sector
	recode ocusec (3=2)
*</_ocusec_>

*<_contract_>
	gen byte contract = .
	replace contract = 1 if Contract == 1
	replace contract = 0 if Contract == 2
*</_contract_>

*<_firmsize_l_>
	gen byte firmsize_l = Firm_size if inrange(Firm_size, 1, 5)
	recode firmsize_l (2=2) (3=10) (4=50) (5=100)
	replace firmsize_l = . if lstatus != 1
*</_firmsize_l_>

*<_firmsize_u_>
	gen byte firmsize_u = Firm_size if inrange(Firm_size, 1, 5)
	recode firmsize_u (2=9) (3=49) (4=99) (5=.)
	replace firmsize_u = . if lstatus != 1
*</_firmsize_u_>

*<_whours_>
	gen whours = Hours
	replace whours = . if lstatus != 1
*</_whours_>

*<_industry_orig_>
	gen industry_orig = Industry
*</_industry_orig_>

*<_industrycat_isic_>
	tostring Industry, gen(industrycat_isic) format(%04.0f)
	replace industrycat_isic = "" if industrycat_isic == "."
*</_industrycat_isic_>

*<_occup_orig_>
	gen occup_orig = Occupation
*</_occup_orig_>

*<_occup_isco_>
	tostring Occupation, gen(occup_isco) format(%04.0f)
	replace occup_isco = "" if lstatus != 1 | occup_isco == "."
*</_occup_isco_>

*<_wage_no_compen_>
	gen wage_no_compen = Wage
	replace wage_no_compen = . if lstatus != 1
*</_wage_no_compen_>

*<_unitwage_>
	gen byte unitwage = 5
	replace unitwage = . if lstatus != 1
*</_unitwage_>

save "`path_in_stata'/out.dta", replace
"""


@dataclass
class Pair:
    root: Path
    reference: Path
    new: Path
    ref_master: Path
    new_master: Path
    do_file: Path
    new_gld: Path
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def reuse(self) -> Path:
        return self.new_gld / "Work" / "harmonization" / "reuse"


def write_dta(frame, path: Path, labels: dict[str, str],
              value_labels: dict[str, dict]) -> None:
    import pyreadstat  # noqa: PLC0415

    path.parent.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(
        frame, str(path),
        column_labels=[labels.get(name, "") for name in frame.columns],
        variable_value_labels={name: held for name, held in value_labels.items()
                               if name in frame.columns})


def write_sav(frame, path: Path, labels: dict[str, str],
              value_labels: dict[str, dict]) -> None:
    import pyreadstat  # noqa: PLC0415

    path.parent.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_sav(
        frame, str(path),
        column_labels=[labels.get(name, "") for name in frame.columns],
        variable_value_labels={name: held for name, held in value_labels.items()
                               if name in frame.columns})


Change = Callable[[Any, dict, dict], Any]


def make_pair(root: Path, change: Change | None = None, *,
              ref_change: Change | None = None, extra_file: bool = False,
              do_text: str | None = None,
              questionnaires: bool = False) -> Pair:
    """Write the two survey years under ``root``.

    ``change(frame, labels, value_labels)`` plants a change in the new year
    and returns the new frame. ``ref_change`` does the same for the
    reference. ``extra_file`` adds a second reference file that the do-file
    merges in, with one question that the new year does not have."""
    import numpy as np  # noqa: PLC0415

    reference = root / f"XYZ_{REF_YEAR}_LFS"
    new = root / f"XYZ_{NEW_YEAR}_LFS"
    ref_master = reference / f"XYZ_{REF_YEAR}_LFS_V01_M"
    new_master = new / f"XYZ_{NEW_YEAR}_LFS_V01_M"
    ref_gld = reference / f"XYZ_{REF_YEAR}_LFS_V01_M_V02_A_GLD"
    old_gld = reference / f"XYZ_{REF_YEAR}_LFS_V01_M_V01_A_GLD"
    new_gld = new / f"XYZ_{NEW_YEAR}_LFS_V01_M_V01_A_GLD"
    frame = base_frame()
    ref_labels = dict(LABELS)
    ref_values = {name: dict(held) for name, held in VALUE_LABELS.items()}
    if ref_change is not None:
        frame = ref_change(frame, ref_labels, ref_values)
    write_dta(frame, ref_master / "Data" / "Stata" / f"person_{REF_YEAR}.dta",
              ref_labels, ref_values)
    merge = ""
    assembly = ""
    if extra_file:
        extra = frame[["HH_ID", "MemberNo"]].copy()
        extra["Old_q"] = np.where(np.arange(len(frame)) % 3 == 0, 1.0, 2.0)
        write_dta(extra, ref_master / "Data" / "Stata" / "extra.dta",
                  {"Old_q": "An old question"}, {"Old_q": {1: "Yes", 2: "No"}})
        merge = ('merge 1:1 HH_ID MemberNo using "`path_in_stata\'/extra.dta", '
                 "nogen")
        assembly = "drop if mi(Old_q) & Age >= 15"
    # The new year: the same rows shuffled, the year and the quarter moved.
    rng = np.random.default_rng(5)
    new_frame = frame.iloc[rng.permutation(len(frame))].reset_index(drop=True)
    new_frame["Year"] = float(NEW_YEAR)
    new_labels = dict(ref_labels)
    new_values = {name: dict(held) for name, held in ref_values.items()}
    if change is not None:
        new_frame = change(new_frame, new_labels, new_values)
    write_dta(new_frame, new_master / "Data" / "Stata" / f"person_{NEW_YEAR}.dta",
              new_labels, new_values)
    text = do_text if do_text is not None else DO_FILE
    text = text.replace("{extra_merge}", merge).replace("{assembly}", assembly)
    do_file = ref_gld / "Programs" / f"{ref_gld.name}_ALL.do"
    do_file.parent.mkdir(parents=True, exist_ok=True)
    do_file.write_text(text, encoding="utf-8")
    # An older GLD version with a do-file that must not be read.
    old = old_gld / "Programs" / f"{old_gld.name}_ALL.do"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text("*<_age_>\n\tgen age = Old_age_name\n*</_age_>\n",
                   encoding="utf-8")
    # The new year's GLD folder: its do-file is the answer key.
    answer = new_gld / "Programs" / f"{new_gld.name}_ALL.do"
    answer.parent.mkdir(parents=True, exist_ok=True)
    answer.write_text("*<_age_>\n\tgen age = Answer_key\n*</_age_>\n",
                      encoding="utf-8")
    (new_gld / "Data" / "Harmonized").mkdir(parents=True, exist_ok=True)
    (new_gld / "Work").mkdir(parents=True, exist_ok=True)
    if questionnaires:
        for master in (ref_master, new_master):
            folder = master / "Doc" / "Questionnaires"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "questionnaire.pdf").write_bytes(b"%PDF-1.4 invented\n")
    return Pair(root=root, reference=reference, new=new, ref_master=ref_master,
                new_master=new_master, do_file=do_file, new_gld=new_gld)


def run_compare(pair: Pair, *, limits=None):
    """The comparison of a pair, with nothing written."""
    import compare_inventory  # noqa: PLC0415
    import compare_plan  # noqa: PLC0415

    reference = compare_inventory.resolve_survey(pair.reference)
    new = compare_inventory.resolve_survey(pair.new)
    return compare_plan.run(reference, new, limits=limits)


def classes(result) -> dict[str, str]:
    return {entry["variable"]: entry["class"] for entry in result.variables}


def reasons(result, variable: str) -> list[str]:
    for entry in result.variables:
        if entry["variable"] == variable:
            return [item["code"] for item in entry["reasons"]]
    raise KeyError(variable)


def record(result, name: str):
    for item in result.comparison.records:
        if item.name == name or (item.new is not None and item.new.name == name):
            return item
    raise KeyError(name)
