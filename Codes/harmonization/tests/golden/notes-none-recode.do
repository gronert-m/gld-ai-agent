*<_male_>
	tempvar gld_scope1
	generate byte `gld_scope1' = 1
	tempvar gld_result2
	generate double `gld_result2' = .
	replace `gld_result2' = 1 if (`gld_scope1' == 1) & (cond((!missing(raw_value)), ((raw_value == 1)), 0)) == 1
	replace `gld_result2' = 0 if (`gld_scope1' == 1) & (cond((!missing(raw_value)), ((raw_value == 2)), 0)) == 1
	confirm new variable male
	rename `gld_result2' male
	label var male "Sex - Ind is male"
	la de lblmale 1 "Male" 0 "Female"
	label values male lblmale
*</_male_>
