@echo off
REM Usage: install.cmd [allowed-origin] [port]
REM   install.cmd https://app.example.com 8787
REM Installs for the CURRENT Windows user (no admin rights), adds the origin to
REM the allow-list, registers start-at-sign-in and starts the agent.
setlocal
set NAME=WebPrintAgent
set TARGET=%LOCALAPPDATA%\%NAME%
set PORT=%~2
if "%PORT%"=="" set PORT=8787
taskkill /f /im %NAME%.exe >nul 2>nul
if not exist "%TARGET%" mkdir "%TARGET%"
copy /y "%~dp0bin\%NAME%.exe" "%TARGET%\%NAME%.exe" >nul
if "%~1" neq "" (
  echo %~1>>"%TARGET%\printagent.txt"
)
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v %NAME% /t REG_SZ /d "\"%TARGET%\%NAME%.exe\" --port %PORT%" /f >nul
start "" "%TARGET%\%NAME%.exe" --port %PORT%
echo Installed and started on port %PORT%. Allowed origins file: %TARGET%\printagent.txt
endlocal
