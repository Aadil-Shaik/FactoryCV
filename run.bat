@echo off
cd /d "%~dp0"
setlocal
title FactoryCV - PPE Monitor
echo ============================================================
echo   FactoryCV Warehouse PPE Monitor
echo ============================================================
echo.

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found.
    echo         Run setup.bat first, then try again.
    echo.
    pause
    exit /b 1
)

"venv\Scripts\python.exe" -c "print()" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Virtual environment is broken.
    echo         Run setup.bat again to fix automatically.
    echo.
    pause
    exit /b 1
)

echo Starting FactoryCV...
echo (First run downloads AI model ~100MB - internet required)
echo.

"venv\Scripts\python.exe" "src\ppe_overlay.py" %*

echo.
echo Session ended.
pause
endlocal
