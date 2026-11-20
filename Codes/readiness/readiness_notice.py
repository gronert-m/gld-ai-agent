#!/usr/bin/env python3
r"""The old command harmonization-readiness. It prints a notice and runs nothing.

    harmonization-readiness "C:\surveys\XXX_2024_LFS" --no-docs

prints

    harmonization-readiness is now a part of harmonization-prep. Nothing ran.
    Run: harmonization-prep "C:\surveys\XXX_2024_LFS" --no-docs

The exit code is 2, so a script that still calls the old name stops. The
exit code for --help is 0, because the install checks run --help on each
command. The script imports only sys, so it cannot touch a survey folder.
run_readiness.py stays in the tree, because tests start it as a program.
"""
import sys

OLD = "harmonization-readiness"
NEW = "harmonization-prep"
# These characters need no quotes in cmd.exe, PowerShell or bash.
PLAIN = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                  "0123456789_-.=,+@")


def quoted(argument):
    """The argument as a person can paste it into a command line."""
    if argument and set(argument) <= PLAIN:
        return argument
    return '"' + argument.replace('"', '\\"') + '"'


def asks_for_help(arguments):
    """True for -h or --help before a lone "--"."""
    for argument in arguments:
        if argument == "--":
            return False
        if argument in ("-h", "--help"):
            return True
    return False


def notice(arguments):
    """The two lines and the exit code for one call of the old command."""
    if asks_for_help(arguments):
        return [f"{OLD} is now a part of {NEW}.", f"Run: {NEW} --help"], 0
    command = " ".join([NEW, *(quoted(a) for a in arguments)])
    return [f"{OLD} is now a part of {NEW}. Nothing ran.", f"Run: {command}"], 2


def main(arguments=None):
    lines, code = notice(sys.argv[1:] if arguments is None else list(arguments))
    try:
        # A console that cannot show a character of a path must not stop
        # the notice with a UnicodeEncodeError.
        sys.stdout.reconfigure(errors="backslashreplace")
    except (AttributeError, ValueError):
        pass
    print("\n".join(lines), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
