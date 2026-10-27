*<_urban_>
	* urban from Urban_Rural: a code with no row stays missing
	confirm new variable urban
	gen double urban = .
	replace urban = 1 if Urban_Rural == 1
	replace urban = 0 if Urban_Rural == 2
	label var urban "Location is urban"
	la de lblurban 1 "Urban" 0 "Rural"
	label values urban lblurban
*</_urban_>
