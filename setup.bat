@echo off
cd /d "%~dp0"
setlocal
echo ============================================================
echo   FactoryCV Warehouse PPE Monitor  -  First-Time Setup
echo ============================================================
echo.

:: ---------- 1. Check Python ----------
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo.
    echo   1. Download from https://www.python.org/downloads/
    echo   2. Run the installer
    echo   3. IMPORTANT: tick "Add Python to PATH" during install
    echo   4. Close this window and run setup.bat again
    echo.
    goto :done
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo [OK] Found %%v
echo.

:: ---------- 2. Check requirements.txt ----------
if not exist "requirements.txt" (
    echo [ERROR] requirements.txt not found.
    echo         Make sure all project files are in the same folder as setup.bat.
    goto :done
)

:: ---------- 3. Rebuild venv if missing or broken ----------
set VENV_OK=0
if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" -c "print()" >nul 2>&1
    if not errorlevel 1 (
        "venv\Scripts\python.exe" -m pip --version >nul 2>&1
        if not errorlevel 1 set VENV_OK=1
    )
)

if "%VENV_OK%"=="1" (
    echo [OK] Virtual environment already exists and works.
) else (
    if exist "venv" (
        echo [!] Existing venv is broken - rebuilding...
        rmdir /s /q "venv"
    )
    echo [1/3] Creating virtual environment...
    python -m venv "venv"
    if errorlevel 1 (
        echo [ERROR] Could not create virtual environment.
        echo         Try running setup.bat as Administrator.
        goto :done
    )
    echo       Done.
)

:: ---------- 4. Install packages ----------
echo.
echo [2/3] Installing Python packages...
echo       (This may take several minutes on first run)
echo.
"venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
"venv\Scripts\python.exe" -m pip install -r "requirements.txt"
if errorlevel 1 (
    echo.
    echo [ERROR] Package installation failed.
    echo         Check your internet connection and try again.
    goto :done
)

:: ---------- 5. Done ----------
echo.
echo [3/3] Setup complete!
echo.
echo ============================================================
echo   NOTE - First Run:
echo     The PPE detection model (~100 MB) downloads automatically
echo     the first time you run the app. Internet required.
echo.
echo   To start:  double-click  run.bat
echo ============================================================

:done
echo.
echo Press any key to close this window...
pause >nul
endlocal
