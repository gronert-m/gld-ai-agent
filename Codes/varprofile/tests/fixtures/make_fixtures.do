version 16.0
clear all
set more off
set varabbrev off

/*
Builds the fixture datasets of the profile tests.

Run from this folder:  stata -b do make_fixtures.do
The .dta files land under dta/A, dta/B, dta/C, dta/D and are committed,
so the tests run without Stata. Rebuild them only when the fixture
design changes. The workbook step and its golden builder were removed on
2026-09-18. golden/ keeps two frozen references built from survey A: the
Stata workbook of 2026-09-13 and the sheets of the Python workbook at
commit 2537883. A rebuilt dta/A no longer matches them.

Four fixture surveys, one folder each:

  A  the rich survey: every storage type, every classification branch,
     special missings, value labels with an unlabeled observed code,
     control characters and quotes in labels and values, byte-order
     file-name sort, and strong plus moderate candidate hits. Holds a
     string categorical, so the workbook's raw_value column is TEXT.
  B  numeric categoricals only, so the raw_value column is INT. The
     other side of the pandas dtype-inference branch.
  C  no variable in the categorical family at all: Stata stops with
     error 498 and no workbook. The twin must refuse the same way.
  D  categorical variables but zero strong or moderate candidate hits:
     the profile sheet keeps the degraded 16-column postfile order with
     the 8 hint columns appended after review_flag.
*/

capture mkdir "dta"
capture mkdir "dta/A"
capture mkdir "dta/B"
capture mkdir "dta/C"
capture mkdir "dta/D"

local lf = char(10)
local cr = char(13)
local tab = char(9)

* ---------------------------------------------------------------- A, file 1
clear
set obs 24

* string_id: fully unique string with an ID-like name.
gen hhid = "H" + string(1000 + _n)
label variable hhid "Household identifier"

* numeric_id through the ID-like-name rule.
gen long pid = 1000 + _n
label variable pid "Person identifier"

* numeric_id through the uniqueness rule, with check_unique_numeric.
gen int serialnum = 5000 + _n
label variable serialnum "Questionnaire serial number"

* categorical with an attached label set that does NOT label code 3:
* decode returns the empty string for it. Also a strong candidate (sex).
gen byte sex = mod(_n, 3) + 1
label define sexlbl 1 "Male" 2 "Female"
label values sex sexlbl
label variable sex "Sex of the person"

* categorical with two-digit codes to pin the string sort 1,10,11,...,2.
* Code 13 carries a label past 244 bytes to pin the str244 truncation.
local big : display _dup(30) "Region13 "
gen byte region = mod(_n, 13) + 1
label define reglbl 1 "Region 1" 2 "Region 2" 3 "Region 3" ///
    4 "Region 4" 5 "Region 5" 6 "Region 6" 7 "Region 7" ///
    8 "Region 8" 9 "Region 9" 10 "Region 10" 11 "Region 11" ///
    12 "Region 12" 13 "`big'"
label values region reglbl
label variable region "Region of residence"

* fractional binary in float storage: raw_value must read ".5".
gen float halfbin = cond(mod(_n, 2) == 0, 0.5, 1.5)
label variable halfbin "Half-step indicator"

* categorical with no label set and NO variable label: value_label
* repeats the raw code, variable_label is a blank cell.
gen byte answer = cond(mod(_n, 3) == 0, 4, mod(_n, 3))

* integer with 20 distinct values: continuous plus
* check_high_cardinality_integer, and a strong candidate (age).
gen byte age = 15 + mod(_n * 7, 20)
label variable age "Age in years"

* double with fractional values: continuous, pins the %.16g CSV text.
gen double wage = (1000 + _n * 17) / 3
label variable wage "Monthly wage"

* all_missing.
gen double allmiss = .
label variable allmiss "Always empty"

* special missings .a and .b count as missing everywhere.
gen byte specmiss = cond(mod(_n, 2) == 0, 1, 2)
replace specmiss = .a in 1
replace specmiss = .b in 2
replace specmiss = .  in 3
label variable specmiss "Has special missings"

* constant: mean, min and max stay blank.
gen byte quarter = 3
label variable quarter "Survey quarter"

* text_string (24 distinct), with CRLF and quotes in the label: the
* profile sheet flattens the control characters and KEEPS the quotes.
gen comment = "note " + string(_n)
label variable comment `"Line one`cr'`lf'Line "two""'

* binary_string with a quote inside a value: the categorical sheet
* turns the quote into an apostrophe.
gen yesno = cond(mod(_n, 2) == 0, "yes", `"said "no""')
label variable yesno "Yes or no, in words"

* categorical_string with a 100-character value (raw_value truncates at
* 80 bytes, value_label keeps it) and an embedded tab in another value.
local big100 : display _dup(25) "long"
gen str100 longcat = "alpha"
replace longcat = "beta`tab'gamma" if mod(_n, 3) == 0
replace longcat = "`big100'" if mod(_n, 3) == 1
label variable longcat "Long category text"

save "dta/A/B_upper.dta", replace

* ---------------------------------------------------------------- A, file 2
* The file name a_lower.dta sorts AFTER B_upper.dta in byte order.
clear
set obs 10
gen hhid = "A" + string(_n)
label variable hhid "Household identifier"

* moderate candidate: name hit plus type bonus only (no label).
gen byte urban = mod(_n, 2)

* continuous with a comma and a non-ASCII character in the label.
gen double income = (_n * 13) / 7
label variable income "Ingreso mensual, señor"

save "dta/A/a_lower.dta", replace

* ---------------------------------------------------------------- B
clear
set obs 12
gen long pid = _n
label variable pid "Person identifier"

gen byte grade = mod(_n, 5) + 1
label define gradelbl 1 "None" 2 "Primary" 3 "Secondary" ///
    4 "Tertiary" 5 "Postgraduate"
label values grade gradelbl
label variable grade "Grade completed"

gen byte status = mod(_n, 2) + 1
label variable status "Employment status"

save "dta/B/b_main.dta", replace

* ---------------------------------------------------------------- C
clear
set obs 10
gen long pid = _n
label variable pid "Person identifier"
gen double wage = (_n * 11) / 3
label variable wage "Monthly wage"

save "dta/C/c_main.dta", replace

* ---------------------------------------------------------------- D
clear
set obs 8
gen byte zcat = mod(_n, 3) + 1
gen double zval = (_n * 5) / 7

save "dta/D/d_main.dta", replace

display as result "Fixture datasets written under dta/."
