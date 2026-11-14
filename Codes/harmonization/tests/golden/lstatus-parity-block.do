*<_lstatus_>
	confirm new variable lstatus
	gen byte lstatus = .
	* Route 1: Employed
	replace lstatus = 1 if lstatus == . & !missing(age) & age >= 10 & q_work == 1
	* Route 2: Unemployed, searched
	replace lstatus = 2 if lstatus == . & !missing(age) & age >= 10 ///
	    & q_work == 2 & q_search == 1 & q_avail == 1
	* Route 3: Outside, no search
	replace lstatus = 3 if lstatus == . & !missing(age) & age >= 10 ///
	    & q_work == 2 & q_search == 2
	clonevar lstatus_src_nso = nso_status
	replace lstatus = 3 if missing(lstatus) & age >= minlaborage & !missing(age)
	replace lstatus = . if missing(age)
	replace lstatus = . if age < minlaborage
	label var lstatus "Labor status"
	la de lbllstatus 1 "Employed" 2 "Unemployed" 3 "Non-LF"
	label values lstatus lbllstatus
*</_lstatus_>
