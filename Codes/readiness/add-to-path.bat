@echo off
rem Put this folder on your PATH so the pipeline runs as one word:
rem
rem     harmonization-readiness "C:\path\to\GEO_2024_LFS" --convert
rem
rem Run this once, by double-clicking it or typing its path. It changes YOUR
rem user PATH only. It needs no administrator rights and touches nothing else.
rem
rem It does not use setx. setx rewrites PATH through a 1024-character buffer
rem and silently truncates a long one, which is how people lose their PATH.
rem It does not use [Environment]::SetEnvironmentVariable for Path either:
rem that reads the value with every %VAR% expanded and writes it back as a
rem plain string, so an entry like %USERPROFILE%\bin would be frozen to one
rem user and the value's registry kind would change. This reads and writes
rem the USER Path through the registry, unexpanded, as REG_EXPAND_SZ (the
rem kind Windows itself uses for Path), then sets and removes a throwaway
rem variable through the .NET API so
rem Windows broadcasts the change and new windows pick it up. Reading %PATH%
rem here would fold every machine-wide entry into your user copy, and they
rem would then be listed twice forever.

setlocal
set "GLD_DIR=%~dp0"
if "%GLD_DIR:~-1%"=="\" set "GLD_DIR=%GLD_DIR:~0,-1%"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { $d=$env:GLD_DIR.TrimEnd('\'); $k=[Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment',$true); if($null -eq $k){throw 'the Environment key could not be opened'}; $u=[string]$k.GetValue('Path','',[Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames); $p=@($u.Split(';') | Where-Object {$_.Trim() -ne ''}); if(@($p | ForEach-Object {$_.TrimEnd('\')}) -contains $d){Write-Host 'Already on your PATH.'} else {$k.SetValue('Path', (($p + $d) -join ';'), [Microsoft.Win32.RegistryValueKind]::ExpandString); [Environment]::SetEnvironmentVariable('GLD_PATH_REFRESH','1','User'); [Environment]::SetEnvironmentVariable('GLD_PATH_REFRESH',$null,'User'); Write-Host 'Added to your PATH.'}; $k.Close(); exit 0 } catch { Write-Host ('Could not change your PATH: ' + $_); exit 1 }"

if errorlevel 1 goto failed

echo.
echo   %GLD_DIR%
echo.
echo Now CLOSE this window and open a new one. PATH is read when a window
echo opens, so this window still has the old one. Then, from any folder:
echo.
echo   harmonization-readiness "C:\path\to\GEO_2024_LFS" --convert
echo.
echo If you move or rename the gld-ai-agent folder, run this file again from
echo its new home. The old entry stops working and is harmless.
echo.
pause
goto done

:failed
echo.
echo PowerShell could not change your PATH. Some bank machines block it.
echo Set it by hand instead, which always works:
echo.
echo   1. Press the Windows key and type: environment variables
echo   2. Open "Edit environment variables for your account"
echo   3. Select Path, click Edit, click New, and paste this line:
echo.
echo   %GLD_DIR%
echo.
echo   4. Click OK on every window, then open a NEW terminal.
echo.
pause

:done
endlocal
