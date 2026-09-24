"""Hand-written fixtures for the execution engine tests.

The agreement frame, the agreement block and the measurement lists are
one source of truth for two tests: the interpreter runs the block over
pandas, and real Stata runs the same block in batch. Both sides then
measure the same counts and means, and the agreement test asserts they
are equal. Every value is invented by hand.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# the agreement fixture: twelve rows, every trap represented
# ---------------------------------------------------------------------------

# By hand, per row (NaN writes to .dta as the dot missing):
# id    1    2    3    4    5    6    7    8    9   10   11   12
# age  10   50   98   99  100    .   40   60   25   98   30    .
# wage 100 200    .  400  500  600    .  800  900 1000 1100 1200
# bon  10    .   30   40    .   60   70   80   90  100  110  120
# flag  0    1    .    1    0    .    1    0    1    .    0    1
# code  1    2    3    1    2    3    1    2    3    4    2    3
# name ann bob  ann   ""  cid  ann  bob   ""  ann  bob  cid  ann
# v   2.5 -2.5 2.49 -2.51   7   12   17   22   -7    0    3    5
# w     1    2    1    3    1    2    1    1    2    1    1    4
# ref   0    0    0    1    0    0    1    0    0    0    0    0
_N = np.nan


def agreement_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "id": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
        "age": [10, 50, 98, 99, 100, _N, 40, 60, 25, 98, 30, _N],
        "wage": [100, 200, _N, 400, 500, 600, _N, 800, 900, 1000,
                 1100, 1200],
        "bonus": [10, _N, 30, 40, _N, 60, 70, 80, 90, 100, 110, 120],
        "flag": [0, 1, _N, 1, 0, _N, 1, 0, 1, _N, 0, 1],
        "one": [1] * 12,
        "zero": [0] * 12,
        "code": [1, 2, 3, 1, 2, 3, 1, 2, 3, 4, 2, 3],
        "name": ["ann", "bob", "ann", "", "cid", "ann", "bob", "", "ann",
                 "bob", "cid", "ann"],
        "v": [2.5, -2.5, 2.49, -2.51, 7, 12, 17, 22, -7, 0, 3, 5],
        "w": [1, 2, 1, 3, 1, 2, 1, 1, 2, 1, 1, 4],
        "refused": [0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0],
    })


def crosswalk_frame() -> pd.DataFrame:
    """The m:1 using side: unique on code; code 4 has no row."""
    return pd.DataFrame({"code": [1, 2, 3], "grp": [10, 20, 30]})


DATA_NAME = "engine_semantics.dta"
CROSSWALK_NAME = "engine_crosswalk.dta"


def agreement_block(crosswalk_path: str) -> str:
    """The one block both engines run. The path names the crosswalk
    .dta on disk; the interpreter resolves its base name."""
    return f"""\
replace wage = .a if refused == 1
gen topcode = 1 if age > 98
gen topcode2 = 1 if age > 98 & age != .
gen total = wage + bonus
gen lit = inlist(code, 1, 3)
gen younger = inrange(age, ., 30)
gen older = inrange(age, 20, .)
gen band = inrange(age, 20, 30)
gen c3 = cond(flag, 1, 0)
gen c4 = cond(flag, 1, 0, 9)
gen isann = 1 if name == "ann"
gen t = 1 if flag
gen u = 1 if flag & one
gen z8 = 1 if flag & zero
gen nf = !flag
gen f = 0.1
gen double d = 0.1
gen feq = f == 0.1
gen deq = d == 0.1
gen rr = round(v, 10)
gen r1 = round(v)
gen iv = int(v)
gen fv = floor(v)
gen cv = ceil(v)
gen av = abs(v)
gen byte gb = 2.7
gen exti = int(wage)
gen extplus = wage + 1
gen gtd = wage > .
gen eqa = wage == .a
gen mw = mi(wage)
gen powneg = -2^2
gen halfpow = 2^0.5
gen inl_dot = inlist(wage, 100, .)
gen inl_ext = inlist(wage, .a)
gen dz = wage / zero
gen negw = -wage
gen hh = string(id) + "_" + string(code)
gen hhp = string(id, "%03.0f") + substr(name, 1, 1)
gen sn = substr(name, 2, 2)
gen sneg = substr(name, -2, 2)
gen nlen = strlen(name)
gen wcopy = w
tostring wcopy, replace
gen agecopy = age
tostring agecopy, replace
gen sd = string(wage, "%9.2f")
label define ynlab 0 "no" 1 "yes"
label values lit ynlab
label var lit "in list one three"
merge m:1 code using "{crosswalk_path}", keep(master match) nogen
"""


# The counted conditions. Each runs as "count if COND" in Stata and as
# universe_counts(frame, COND, "id") in the engine.
COUNT_CONDITIONS = (
    ("trap_raw", "age > 98"),
    ("topcode_n", "topcode == 1"),
    ("topcode_m", "mi(topcode)"),
    ("topcode2_n", "topcode2 == 1"),
    ("total_m", "mi(total)"),
    ("lit_n", "lit == 1"),
    ("younger_n", "younger == 1"),
    ("older_n", "older == 1"),
    ("band_n", "band == 1"),
    ("c3_one", "c3 == 1"),
    ("c4_nine", "c4 == 9"),
    ("isann_n", "isann == 1"),
    ("t_n", "t == 1"),
    ("u_n", "u == 1"),
    ("z8_n", "z8 == 1"),
    ("nf_zero", "nf == 0"),
    ("nf_one", "nf == 1"),
    ("nf_m", "mi(nf)"),
    ("feq_n", "feq == 1"),
    ("deq_n", "deq == 1"),
    ("f_eq_lit", "f == 0.1"),
    ("exti_ext", "exti == .a"),
    ("exti_dot", "exti == ."),
    ("extplus_dot", "extplus == ."),
    ("extplus_ext", "extplus == .a"),
    ("gtd_n", "gtd == 1"),
    ("eqa_n", "eqa == 1"),
    ("mw_n", "mw == 1"),
    ("wage_over_dot", "wage > ."),
    ("wage_ext", "wage == .a"),
    ("grp_m", "mi(grp)"),
    ("grp_thirty", "grp == 30"),
    ("gb_two", "gb == 2"),
    ("gb_three", "gb == 3"),
    # The rounding ties, value by value. Stata rounds a half up, not
    # away from zero: round(2.5) is 3 and round(-2.5) is -2.
    ("r1_half_up", "v == 2.5 & r1 == 3"),
    ("r1_neg_half_up", "v == -2.5 & r1 == -2"),
    ("r1_neg_half_away", "v == -2.5 & r1 == -3"),
    ("r1_below_half", "v == -2.51 & r1 == -3"),
    ("rr_half_up", "v == 5 & rr == 10"),
    ("inl_dot_n", "inl_dot == 1"),
    ("inl_ext_n", "inl_ext == 1"),
    ("dz_m", "mi(dz)"),
    ("negw_dot", "negw == ."),
    ("negw_ext", "negw == .a"),
    # The string tools: the concatenated id, the zero-padded pid form,
    # substr with a positive and a negative start, strlen, tostring,
    # and string() under the default and an f format, missing codes
    # included.
    ("hh_first", 'hh == "1_1"'),
    ("hh_m", "mi(hh)"),
    ("hhp_first", 'hhp == "001a"'),
    ("hhp_blank", 'hhp == "004"'),
    ("sn_nn", 'sn == "nn"'),
    ("sn_empty", 'sn == ""'),
    ("sneg_ob", 'sneg == "ob"'),
    ("nlen_three", "nlen == 3"),
    ("nlen_zero", "nlen == 0"),
    ("wcopy_one", 'wcopy == "1"'),
    ("agecopy_dot", 'agecopy == "."'),
    ("agecopy_98", 'agecopy == "98"'),
    ("sd_ext", 'sd == ".a"'),
    ("sd_first", 'sd == "100.00"'),
)

# The summarized columns. Each runs as "summarize NAME" in Stata (N and
# mean) and as stats(frame, NAME) in the engine.
MEAN_COLUMNS = ("total", "rr", "r1", "iv", "fv", "cv", "av", "powneg",
                "halfpow", "f", "d", "grp", "nlen")

# The one weighted check: summarize wage [aw=w] against
# stats(frame, "wage", weight="w").
WEIGHT_COLUMN = "w"

MARKER = "GLD_ENGINE"


def stata_measurement_lines() -> list[str]:
    """The lines after the block: one marker line per number."""
    lines: list[str] = []
    for name, condition in COUNT_CONDITIONS:
        lines.append(f"quietly count if {condition}")
        lines.append(f'display "{MARKER} {name} " r(N)')
    for column in MEAN_COLUMNS:
        lines.append(f"quietly summarize {column}")
        lines.append(f'display "{MARKER} n_{column} " r(N)')
        lines.append(f'display "{MARKER} mean_{column} " %20.0g r(mean)')
    lines.append(f"quietly summarize wage [aw={WEIGHT_COLUMN}]")
    lines.append(f'display "{MARKER} n_wage_w " r(N)')
    lines.append(f'display "{MARKER} mean_wage_w " %20.0g r(mean)')
    return lines


def stata_code(data_path: str, crosswalk_path: str) -> str:
    """The whole guarded do-file body for the agreement run."""
    return (f'use "{data_path}", clear\n'
            + agreement_block(crosswalk_path)
            + "\n".join(stata_measurement_lines()) + "\n")
