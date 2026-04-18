@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
cd /d "%~dp0"

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup_taojinbi.ps1" -TargetScript "run_task_selector.py" -TaskLabel "task selector gui"
set EXIT_CODE=%ERRORLEVEL%

echo.
if not "%EXIT_CODE%"=="0" (
    echo Some tasks failed. Please send me the console output and I will help fix them.
) else (
    echo Finished.
)

pause
exit /b %EXIT_CODE%
