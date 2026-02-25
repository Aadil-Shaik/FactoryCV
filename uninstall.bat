@echo off
title PPE Overlay - Uninstall
echo ============================================
echo   Warehouse PPE Overlay - Uninstall
echo ============================================
echo.
echo This will remove:
echo   - venv\          (virtual environment ~2GB)
echo   - models\        (downloaded AI models)
echo   - __pycache__\   (Python cache)
echo   - Violation\     (saved violation screenshots)
echo.
echo Your scripts (ppe_overlay.py, run.bat, etc.) will NOT be deleted.
echo.

set /p confirm="Are you sure? (Y/N): "
if /i not "%confirm%"=="Y" (
    echo Cancelled.
    pause
    exit /b 0
)

echo.

if exist "%~dp0venv" (
    echo [1/4] Removing virtual environment...
    rmdir /s /q "%~dp0venv"
    echo       Done.
) else (
    echo [1/4] No venv found, skipping.
)

if exist "%~dp0models" (
    echo [2/4] Removing downloaded models...
    rmdir /s /q "%~dp0models"
    echo       Done.
) else (
    echo [2/4] No models folder found, skipping.
)

if exist "%~dp0__pycache__" (
    echo [3/4] Removing Python cache...
    rmdir /s /q "%~dp0__pycache__"
    echo       Done.
) else (
    echo [3/4] No cache found, skipping.
)

if exist "%~dp0Violation" (
    echo [4/4] Removing saved violations...
    rmdir /s /q "%~dp0Violation"
    echo       Done.
) else (
    echo [4/4] No violations folder found, skipping.
)

echo.
echo ============================================
echo   Uninstall complete. All clean.
echo   To reinstall, run setup.bat again.
echo ============================================
echo.
pause
