@echo off
rem One command for the readiness pipeline: checks, then the chat.
rem Usage: harmonization-readiness C:\path\to\SURVEY_FOLDER
python "%~dp0run_readiness.py" %*
