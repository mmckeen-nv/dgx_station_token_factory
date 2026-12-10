@echo off
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File C:\CFD\Start-Solve.ps1 -Config "%~1"
exit /b %errorlevel%
