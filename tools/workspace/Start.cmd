@echo off
setlocal
powershell.exe -NoLogo -NoProfile -File "%~dp0Menu.ps1"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Operation incomplete. Read the messages above.
pause
exit /b %RESULT%
