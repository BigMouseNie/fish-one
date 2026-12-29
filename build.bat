@echo off
cd /d "%~dp0"
if not exist ".local\build-env\Scripts\python.exe" (
    echo Prepare the Windows build environment first. See README.md
    exit /b 1
)
".local\build-env\Scripts\python.exe" -X utf8 android\build.py "%CD%\.local\sdk" "%~1"
exit /b %errorlevel%
