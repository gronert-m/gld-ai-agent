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
    local config_file "/Users/angelosantos/Documents/GitHub/gld-ai-agent/Codes/Summarized Data/gld_var_profile/do/00_config.do"
}

do "/Users/angelosantos/Documents/GitHub/gld-ai-agent/Codes/Summarized Data/gld_var_profile/do/run_all.do" `"`config_file'"'
