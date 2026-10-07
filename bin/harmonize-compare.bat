@echo off
rem The harmonize-compare command for Windows. Put this bin
rem folder on PATH, then: harmonize-compare "C:\survey 1" "C:\survey 2"
rem The interpreter search: the py launcher first, then
rem python3, then python, so a machine without a bare python
rem on PATH still works.
rem Each exit line stands outside a parenthesized block. cmd.exe
rem expands %ERRORLEVEL% in a block when it reads the block, so
rem an exit inside a block returns the code from before the run.
rem start /wait /b keeps this window and the child's exit code while
rem reserving Ctrl+C for copying. Use Ctrl+Break to stop the run.
setlocal
set "HERE=%~dp0"
set "DOOR=%HERE%..\Codes\harmonization\harmonize_compare.py"
where py >nul 2>nul
if not %ERRORLEVEL%==0 goto no_py
start "" /wait /b py -3 "%DOOR%" %*
exit /b %ERRORLEVEL%
:no_py
where python3 >nul 2>nul
if not %ERRORLEVEL%==0 goto no_python3
start "" /wait /b python3 "%DOOR%" %*
exit /b %ERRORLEVEL%
:no_python3
start "" /wait /b python "%DOOR%" %*
exit /b %ERRORLEVEL%
