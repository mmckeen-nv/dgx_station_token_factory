@echo off
if "%~2"=="" (
  powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File C:\CFD\Show-Pressure.ps1 -Baseline "%~1"
) else (
  powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File C:\CFD\Show-Pressure.ps1 -Baseline "%~1" -Candidate "%~2"
)
exit /b %errorlevel%
