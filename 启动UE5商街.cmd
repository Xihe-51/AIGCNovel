@echo off
powershell.exe -NoLogo -NoProfile -File "%~dp0unreal\Start-HarbourStudy.ps1" %*
if errorlevel 1 (
    echo.
    echo Harbour Study could not start. See unreal\README.md
    pause
    exit /b 1
)
