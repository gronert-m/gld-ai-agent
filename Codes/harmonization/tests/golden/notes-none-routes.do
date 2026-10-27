*<_lstatus_>
	* Universe: all rows
	confirm new variable lstatus
	gen byte lstatus = .
	* Route 1: employed
	replace lstatus = 1 if lstatus == . & q1 == 1 & q2 == 1
	replace lstatus = . if age < minlaborage
	label var lstatus "Labor status"
	la de lbllstatus 1 "Employed" 2 "Unemployed" 3 "Non-LF"
	label values lstatus lbllstatus
*</_lstatus_>
