*<_year_>
	tempvar gld_scope1
	generate byte `gld_scope1' = 1
	tempvar gld_result2
	generate double `gld_result2' = .
	replace `gld_result2' = 2024 if `gld_scope1' == 1
	confirm new variable year
	rename `gld_result2' year
	label var year "Year of survey"
*</_year_>
