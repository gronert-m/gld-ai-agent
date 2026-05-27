version 16.0
clear all
set more off
set varabbrev off

/*
User-facing entry point.

Start here after editing 00_config.do. This wrapper keeps the workflow simple:
harmonizers run one Stata file, and the backend programs and Python helpers are
called in the correct order.
*/

args config_file
if `"`config_file'"' == "" {
    capture confirm file "do/00_config.do"
    if !_rc {
        local config_file "do/00_config.do"
    }
    else {
        capture confirm file "00_config.do"
        if !_rc {
            local config_file "00_config.do"
        }
        else {
            display as error "No config file was provided, and the default config was not found."
            display as error "Run this from the gld_var_profile folder or pass the config path explicitly."
            error 601
        }
    }
}

capture confirm file "do/run_all.do"
if !_rc {
    local run_all "do/run_all.do"
}
else {
    capture confirm file "run_all.do"
    if !_rc {
        local run_all "run_all.do"
    }
    else {
        display as error "run_all.do was not found. Run this from the gld_var_profile folder or its do folder."
        error 601
    }
}

do `"`run_all'"' `"`config_file'"'
