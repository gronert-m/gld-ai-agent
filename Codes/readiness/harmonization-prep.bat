@echo off
rem The variable, category and dataset-relationship work for one survey.
rem A separate command from harmonization-readiness, run independently.
rem Usage: harmonization-prep "C:\path\to\SURVEY_FOLDER"
rem
rem Some bank machines have only the "py" launcher. "where python" is not a
rem safe probe: Windows ships a Store alias named python.exe that only prints
rem an install message, so the interpreter is asked to run instead.
python -c "import sys" >nul 2>&1
if errorlevel 1 (
    py -3 "%~dp0run_harmonization_prep.py" %*
) else (
    python "%~dp0run_harmonization_prep.py" %*
)
