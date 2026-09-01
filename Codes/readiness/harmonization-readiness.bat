@echo off
rem One command for the readiness pipeline: checks, then the chat.
rem Usage: harmonization-readiness "C:\path\to\SURVEY_FOLDER"
rem
rem Some bank machines have only the "py" launcher and no "python" on PATH,
rem so the launcher is the fallback.
where python >nul 2>&1
if errorlevel 1 (
    py -3 "%~dp0run_readiness.py" %*
) else (
    python "%~dp0run_readiness.py" %*
)
