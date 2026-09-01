@echo off
rem One command for the readiness pipeline: checks, then the chat.
rem Usage: harmonization-readiness "C:\path\to\SURVEY_FOLDER"
rem
rem Some bank machines have only the "py" launcher. "where python" is not a
rem safe probe: Windows ships a Store alias named python.exe that only prints
rem an install message, so the interpreter is asked to run instead.
python -c "import sys" >nul 2>&1
if errorlevel 1 (
    py -3 "%~dp0run_readiness.py" %*
) else (
    python "%~dp0run_readiness.py" %*
)
