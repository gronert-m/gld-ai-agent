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
    local config_file "do/00_config.do"
}

do "do/run_all.do" `"`config_file'"'
