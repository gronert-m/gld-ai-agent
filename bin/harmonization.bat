@echo off
rem The harmonization front door for Windows. Put this bin
rem folder on PATH, then: harmonization "C:\path\to\survey"
rem The interpreter search: the py launcher first, then
rem python3, then python, so a machine without a bare python
rem on PATH still works.
setlocal
set "HERE=%~dp0"
set "DOOR=%HERE%..\Codes\harmonization\harmonize.py"
where py >nul 2>nul
if %ERRORLEVEL%==0 (
    py -3 "%DOOR%" %*
    exit /b %ERRORLEVEL%
)
where python3 >nul 2>nul
if %ERRORLEVEL%==0 (
    python3 "%DOOR%" %*
    exit /b %ERRORLEVEL%
)
python "%DOOR%" %*
exit /b %ERRORLEVEL%
