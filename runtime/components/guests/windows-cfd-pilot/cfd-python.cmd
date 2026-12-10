@echo off
for /f "usebackq delims=" %%P in ("%~dp0pvpython-path.txt") do "%%P" %*
exit /b %errorlevel%
