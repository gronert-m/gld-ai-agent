*<_age_>
	tempvar gld_scope1
	generate byte `gld_scope1' = 1
	tempvar gld_result2
	generate double `gld_result2' = .
	confirm numeric variable raw_value
	replace `gld_result2' = raw_value if (`gld_scope1' == 1) & (!missing(raw_value))
	confirm new variable age
	rename `gld_result2' age
	label var age "Individual age"
*</_age_>
