@echo off
rem The old command. It is now a part of harmonization-prep.
rem It prints the new command with the same arguments and runs nothing.
rem Usage: harmonization-readiness "C:\path\to\SURVEY_FOLDER"
rem
rem Some bank machines have only the "py" launcher. "where python" is not a
rem safe probe: Windows ships a Store alias named python.exe that only prints
rem an install message, so the interpreter is asked to run instead.
python -c "import sys" >nul 2>&1
if errorlevel 1 (
    py -3 "%~dp0readiness_notice.py" %*
) else (
    python "%~dp0readiness_notice.py" %*
)
