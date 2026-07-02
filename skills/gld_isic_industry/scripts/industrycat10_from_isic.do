/*
Template: derive industrycat10 from industrycat_isic.

Use after isic_version and industrycat_isic have already been coded. Fill the
local below with the chosen GLD isic_version value for the survey.
*/

local isic_version_value "isic_4"

*<_industrycat10_>
capture drop industrycat10
gen byte industrycat10 = .

gen str4 __isic = upper(strtrim(industrycat_isic))
gen str1 __isic1 = substr(__isic, 1, 1)
gen str2 __isic2 = substr(__isic, 1, 2)

destring __isic1, gen(__isic1n) force
destring __isic2, gen(__isic2n) force

if inlist("`isic_version_value'", "isic_3", "isic_3_1") {
	replace industrycat10 = 1 if __isic1n == 0
	replace industrycat10 = 2 if inrange(__isic2n, 10, 14)
	replace industrycat10 = 3 if inrange(__isic2n, 15, 37)
	replace industrycat10 = 4 if inrange(__isic2n, 40, 41)
	replace industrycat10 = 5 if __isic2n == 45
	replace industrycat10 = 6 if __isic1n == 5
	replace industrycat10 = 7 if inrange(__isic2n, 60, 64)
	replace industrycat10 = 8 if inrange(__isic2n, 65, 74)
	replace industrycat10 = 9 if __isic2n == 75
	replace industrycat10 = 10 if inrange(__isic2n, 80, 99)
}
else if "`isic_version_value'" == "isic_4" {
	replace industrycat10 = 1 if inrange(__isic2n, 1, 3)
	replace industrycat10 = 2 if inrange(__isic2n, 5, 9)
	replace industrycat10 = 3 if inrange(__isic2n, 10, 33)
	replace industrycat10 = 4 if inrange(__isic2n, 35, 39)
	replace industrycat10 = 5 if inrange(__isic2n, 41, 43)
	replace industrycat10 = 6 if inrange(__isic2n, 45, 47) | inrange(__isic2n, 55, 56)
	replace industrycat10 = 7 if inrange(__isic2n, 49, 53) | inrange(__isic2n, 58, 63)
	replace industrycat10 = 8 if inrange(__isic2n, 64, 82)
	replace industrycat10 = 9 if __isic2n == 84
	replace industrycat10 = 10 if inrange(__isic2n, 85, 99)

	replace industrycat10 = 1 if __isic == "A"
	replace industrycat10 = 2 if __isic == "B"
	replace industrycat10 = 3 if __isic == "C"
	replace industrycat10 = 4 if inlist(__isic, "D", "E")
	replace industrycat10 = 5 if __isic == "F"
	replace industrycat10 = 6 if inlist(__isic, "G", "I")
	replace industrycat10 = 7 if inlist(__isic, "H", "J")
	replace industrycat10 = 8 if inlist(__isic, "K", "L", "M", "N")
	replace industrycat10 = 9 if inlist(__isic, "O", "P", "Q")
	replace industrycat10 = 10 if inlist(__isic, "R", "S", "T", "U")
}
else {
	di as error "Set local isic_version_value to isic_3, isic_3_1, or isic_4."
	exit 198
}

capture confirm variable lstatus
if !_rc {
	replace industrycat10 = . if lstatus != 1
}

drop __isic __isic1 __isic2 __isic1n __isic2n

label var industrycat10 "1 digit industry classification, primary job 7 day recall"
capture label list lblindustrycat10
if _rc {
	label define lblindustrycat10 ///
		1 "Agriculture" ///
		2 "Mining" ///
		3 "Manufacturing" ///
		4 "Public utilities" ///
		5 "Construction" ///
		6 "Commerce" ///
		7 "Transport and Communications" ///
		8 "Financial and Business Services" ///
		9 "Public Administration" ///
		10 "Other Services, Unspecified"
}
label values industrycat10 lblindustrycat10
*</_industrycat10_>
