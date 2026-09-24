@echo off
rem The harmonization front door for Windows. Put this bin
rem folder on PATH, then: harmonization "C:\path\to\survey"
setlocal
set "HERE=%~dp0"
python "%HERE%..\Codes\harmonization\harmonize.py" %*
exit /b %ERRORLEVEL%
