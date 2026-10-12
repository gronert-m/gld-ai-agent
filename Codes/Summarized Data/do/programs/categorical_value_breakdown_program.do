capture program drop categorical_value_breakdown
program define categorical_value_breakdown
    version 16.0
    syntax varlist [if] [in], DATASET(string) SAVING(string)

    /*
    This program creates the category dictionary that sits next to the raw
    variable profile. It lists the observed values for variables that the
    profile step identifies as binary or categorical. This is the piece a
    harmonizer needs when deciding whether a raw code can map cleanly to a GLD
    variable.

    Missing values are excluded from the category table because the profile file
    already reports missingness. Keeping the category table to observed values
    makes the workbook easier to read.
    */

    marksample touse, novarlist strok

    tempfile results
    tempname memhold

    postfile `memhold' ///
        str64 source_dataset ///
        str64 variable ///
        str244 variable_label ///
        str80 raw_value ///
        str244 value_label ///
        double n_obs ///
        using `results', replace

    quietly {
        foreach v of varlist `varlist' {
            local variable_label : variable label `v'

            preserve
                * Contract gives one row per observed raw category and keeps the
                * count beside the value, which is easier to review than a tab
                * pasted into a log file.
                keep if `touse' & !missing(`v')
                contract `v'
                rename _freq n_obs

                * Value labels are decoded when they exist. If a numeric
                * category has no value label, the raw value is repeated as the
                * readable label so the workbook remains self-contained.
                capture confirm string variable `v'
                if !_rc {
                    gen str80 raw_value = `v'
                    gen str244 value_label = `v'
                }
                else {
                    local value_label_name : value label `v'
                    gen str80 raw_value = string(`v', "%24.0g")
                    if "`value_label_name'" != "" {
                        decode `v', gen(value_label)
                    }
                    else {
                        gen str244 value_label = raw_value
                    }
                }

                replace raw_value   = subinstr(raw_value, char(10), " ", .)
                replace raw_value   = subinstr(raw_value, char(13), " ", .)
                replace raw_value   = subinstr(raw_value, char(9),  " ", .)
                replace raw_value   = subinstr(raw_value, `"""', "'", .)
                replace value_label = subinstr(value_label, char(10), " ", .)
                replace value_label = subinstr(value_label, char(13), " ", .)
                replace value_label = subinstr(value_label, char(9),  " ", .)
                replace value_label = subinstr(value_label, `"""', "'", .)

                forvalues i = 1/`=_N' {
                    local raw = raw_value[`i']
                    local vallab = value_label[`i']
                    local n = n_obs[`i']

                    post `memhold' ///
                        ("`dataset'") ///
                        ("`v'") ///
                        (`"`variable_label'"') ///
                        (`"`raw'"') ///
                        (`"`vallab'"') ///
                        (`n')
                }
            restore
        }
    }

    postclose `memhold'
    use `results', clear
    sort source_dataset variable raw_value
    save "`saving'", replace
end
