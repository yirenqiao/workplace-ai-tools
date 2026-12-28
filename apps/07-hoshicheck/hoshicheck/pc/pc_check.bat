@echo off
rem HoshiCheck: reads the settings of this PC (pc_check.ps1) and writes pc_<name>.json next to this file.
rem ExecutionPolicy is set for this one run only. Nothing on the PC is changed.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0pc_check.ps1" -Out "%~dp0pc_%COMPUTERNAME%.json"
if exist "%~dp0pc_%COMPUTERNAME%.json" (echo OK: pc_%COMPUTERNAME%.json) else (echo NG)
pause
