@echo off
title PPE Overlay - First Time Setup
echo ============================================
echo   Warehouse PPE Overlay - First Time Setup
echo ============================================
echo.

:: Check Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo         Download it from https://www.python.org/downloads/
    echo         IMPORTANT: Check "Add Python to PATH" during install.
    pause
    exit /b 1
)

:: If venv exists, test if it actually works on THIS machine
if exist "%~dp0venv\Scripts\python.exe" (
    "%~dp0venv\Scripts\python.exe" -c "print('ok')" >nul 2>&1
    if errorlevel 1 (
        echo [!] Existing venv is broken (copied from another machine?^)
        echo     Deleting and recreating...
        rmdir /s /q "%~dp0venv"
    ) else (
        echo [✓] Virtual environment already exists and works.
        goto :install_deps
    )
)

echo [1/3] Creating virtual environment...
python -m venv "%~dp0venv"
if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
)
echo       Done.

:install_deps
echo.
echo [2/3] Installing dependencies...
"%~dp0venv\Scripts\pip.exe" install -r "%~dp0requirements.txt"

echo.
echo [3/3] Setup complete!
echo.
echo ============================================
echo   To run:  Double-click  run.bat
echo   Or:      .\run.bat
echo ============================================
echo.
pause
