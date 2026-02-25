@echo off
title PPE Overlay Monitor
echo ============================================
echo   Warehouse PPE Overlay - Starting...
echo ============================================
echo.

:: Check if venv exists and works
if not exist "%~dp0venv\Scripts\python.exe" (
    echo [!] Virtual environment not found.
    echo     Run setup.bat first to create it.
    echo.
    pause
    exit /b 1
)

:: Test that the venv python actually works (catches copied-from-another-machine venvs)
"%~dp0venv\Scripts\python.exe" -c "print()" >nul 2>&1
if errorlevel 1 (
    echo [!] Virtual environment is broken (probably copied from another machine^).
    echo     Run setup.bat again — it will fix this automatically.
    echo.
    pause
    exit /b 1
)

:: Run using the venv Python
"%~dp0venv\Scripts\python.exe" "%~dp0ppe_overlay.py" %*

echo.
echo Session ended. Press any key to close.
pause >nul
