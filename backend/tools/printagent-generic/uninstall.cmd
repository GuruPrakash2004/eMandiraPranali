@echo off
setlocal
set TARGET=%LOCALAPPDATA%\WebPrintAgent
taskkill /f /im WebPrintAgent.exe >nul 2>nul
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v WebPrintAgent /f >nul 2>nul
rmdir /s /q "%TARGET%" >nul 2>nul
echo Removed.
endlocal
