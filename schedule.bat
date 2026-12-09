@echo off
rem Creates a Windows Task Scheduler task that runs the collection every day at 10:00.
rem To remove it: schtasks /Delete /TN "Price monitor" /F
cd /d "%~dp0"
schtasks /Create /TN "Price monitor" /TR "\"%~dp0collect.bat\"" /SC DAILY /ST 10:00 /F
pause
