capture program drop profile_variables
program define profile_variables
    version 16.0
    syntax varlist [if] [in], DATASET(string) SAVING(string)

    /*
    This program creates the raw-variable profile used at the start of a GLD
    review. The goal is not to harmonize the data. The goal is to give the
    harmonizer a readable inventory of each raw variable: what it is called,
    how it is labelled, how much information it contains, and whether it looks
    like an ID, category, text field, or continuous measure.

    The classification is intentionally rule-based. It helps prioritize manual
    review, but it should not be treated as a final harmonization decision.
    */

    marksample touse, novarlist strok

    tempfile results
    tempname memhold

    postfile `memhold' ///
        str64 source_dataset ///
        str64 variable ///
        str16 storage_type ///
        str244 variable_label ///
        str24 display_format ///
        str32 value_label_name ///
        double total_obs ///
        double nonmissing ///
        double missing ///
        double distinct_nonmissing ///
        double mean ///
        double min ///
        double max ///
        str24 rule_based_type ///
        str80 classification_reason ///
        str32 review_flag ///
        using `results', replace

    quietly count if `touse'
    local total_sample = r(N)

    quietly {
        foreach v of varlist `varlist' {

            * Start with metadata that is visible to a reviewer before looking
            * at any observed values.
            local storage_type : type `v'
            local variable_label : variable label `v'
            local display_format : format `v'
            local value_label_name : value label `v'

            * Name patterns are only hints. They make likely IDs and coded
            * categories easier to find, but they do not replace review of the
            * questionnaire or raw value labels.
            local lname = lower("`v'")
            local id_like = regexm("`lname'", "(^|_)(id|uid|pid|hhid|hid|memberno|member|serial|folio|caseid|cluster|psu|line|personno|persno|hh_no|hhno)($|_)")
            local code_like = regexm("`lname'", "(^|_)(code|cat|clas|class|isco|isic|nace|industry|occup|occupation|status|type|sector|region|district|geo|educ|level|quarterno|quarterno)($|_)")

            count if `touse' & !missing(`v')
            local nonmissing = r(N)
            local missing = `total_sample' - `nonmissing'

            local mean = .
            local min = .
            local max = .
            local distinct_nonmissing = 0
            local rule_based_type = ""
            local classification_reason = ""
            local review_flag = "none"

            * All-missing variables are retained in the profile because their
            * absence may itself matter for harmonization.
            if `nonmissing' == 0 {
                local rule_based_type = "all_missing"
                local classification_reason = "No nonmissing observations"

                post `memhold' ///
                    ("`dataset'") ///
                    ("`v'") ///
                    ("`storage_type'") ///
                    (`"`variable_label'"') ///
                    ("`display_format'") ///
                    ("`value_label_name'") ///
                    (`total_sample') ///
                    (`nonmissing') ///
                    (`missing') ///
                    (`distinct_nonmissing') ///
                    (`mean') ///
                    (`min') ///
                    (`max') ///
                    ("`rule_based_type'") ///
                    (`"`classification_reason'"') ///
                    ("`review_flag'")
                continue
            }

            tempvar tag
            egen `tag' = tag(`v') if `touse' & !missing(`v')
            count if `tag' == 1
            local distinct_nonmissing = r(N)

            * Constant variables are kept because they often identify survey
            * year, quarter, file type, or another useful design feature.
            if `distinct_nonmissing' == 1 {
                local rule_based_type = "constant"
                local classification_reason = "Exactly one distinct nonmissing value"

                post `memhold' ///
                    ("`dataset'") ///
                    ("`v'") ///
                    ("`storage_type'") ///
                    (`"`variable_label'"') ///
                    ("`display_format'") ///
                    ("`value_label_name'") ///
                    (`total_sample') ///
                    (`nonmissing') ///
                    (`missing') ///
                    (`distinct_nonmissing') ///
                    (`mean') ///
                    (`min') ///
                    (`max') ///
                    ("`rule_based_type'") ///
                    (`"`classification_reason'"') ///
                    ("`review_flag'")
                continue
            }

            capture confirm string variable `v'
            if !_rc {
                * String variables with many distinct values are usually text
                * or identifiers. The profile flags them so a reviewer does not
                * treat free text as a harmonized category by accident.
                if `id_like' & `distinct_nonmissing' == `nonmissing' & `missing' == 0 {
                    local rule_based_type = "string_id"
                    local classification_reason = "String, fully unique, no missing, and ID-like name"
                }
                else if `distinct_nonmissing' == 2 {
                    local rule_based_type = "binary_string"
                    local classification_reason = "String variable with two distinct nonmissing values"
                }
                else if `distinct_nonmissing' <= 20 {
                    local rule_based_type = "categorical_string"
                    local classification_reason = "String variable with limited number of distinct values"
                }
                else {
                    local rule_based_type = "text_string"
                    local classification_reason = "String variable with many distinct values"
                    local review_flag = "check_text_string"
                }

                post `memhold' ///
                    ("`dataset'") ///
                    ("`v'") ///
                    ("`storage_type'") ///
                    (`"`variable_label'"') ///
                    ("`display_format'") ///
                    ("`value_label_name'") ///
                    (`total_sample') ///
                    (`nonmissing') ///
                    (`missing') ///
                    (`distinct_nonmissing') ///
                    (`mean') ///
                    (`min') ///
                    (`max') ///
                    ("`rule_based_type'") ///
                    (`"`classification_reason'"') ///
                    ("`review_flag'")
                continue
            }

            summarize `v' if `touse', meanonly
            local mean = r(mean)
            local min = r(min)
            local max = r(max)

            capture assert `v' == floor(`v') if `touse' & !missing(`v')
            local is_integer = (_rc == 0)

            local uniqueness_share = `distinct_nonmissing' / `nonmissing'

            * Numeric rules separate likely identifiers and categories from
            * continuous measures. Ambiguous integer variables are flagged
            * rather than forced into a GLD concept.
            if `is_integer' & `distinct_nonmissing' == `nonmissing' & `missing' == 0 & `id_like' {
                local rule_based_type = "numeric_id"
                local classification_reason = "Numeric integer, fully unique, no missing, and ID-like name"
            }
            else if `is_integer' & `distinct_nonmissing' == `nonmissing' & `missing' == 0 & `uniqueness_share' > 0.98 {
                local rule_based_type = "numeric_id"
                local classification_reason = "Numeric integer, essentially unique, and no missing"
                local review_flag = "check_unique_numeric"
            }
            else if `distinct_nonmissing' == 2 {
                local rule_based_type = "binary"
                local classification_reason = "Numeric variable with two distinct nonmissing values"
            }
            else if `is_integer' & ("`value_label_name'" != "" | `code_like' | `distinct_nonmissing' <= 12) {
                local rule_based_type = "categorical"
                local classification_reason = "Integer variable with value label, code-like name, or limited distinct values"
            }
            else {
                local rule_based_type = "continuous"
                local classification_reason = "Numeric variable not meeting ID, binary, or categorical rules"
                if `is_integer' & `distinct_nonmissing' > 12 {
                    local review_flag = "check_high_cardinality_integer"
                }
            }

            post `memhold' ///
                ("`dataset'") ///
                ("`v'") ///
                ("`storage_type'") ///
                (`"`variable_label'"') ///
                ("`display_format'") ///
                ("`value_label_name'") ///
                (`total_sample') ///
                (`nonmissing') ///
                (`missing') ///
                (`distinct_nonmissing') ///
                (`mean') ///
                (`min') ///
                (`max') ///
                ("`rule_based_type'") ///
                (`"`classification_reason'"') ///
                ("`review_flag'")
        }
    }

    postclose `memhold'
    use `results', clear
    order source_dataset variable storage_type variable_label display_format value_label_name ///
        total_obs nonmissing missing distinct_nonmissing mean min max ///
        rule_based_type classification_reason review_flag
    save "`saving'", replace
end
