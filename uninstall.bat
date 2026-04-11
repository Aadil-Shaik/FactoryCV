@echo off
cd /d "%~dp0"
title FactoryCV - Uninstall
echo ============================================================
echo   FactoryCV Warehouse PPE Monitor  -  Uninstall
echo ============================================================
echo.
echo This will permanently remove:
echo   - venv\            Virtual environment  (~2 GB)
echo   - models\          Downloaded AI models (~100 MB)
echo   - src\__pycache__\ Python bytecode cache
echo   - Violation\       Saved violation screenshots and Excel log
echo   - layouts\         Saved named camera layouts
echo   - camera_zones.json   Active camera layout
echo   - zones.json          Legacy zone definitions (if present)
echo   - state.json          Saved UI state (mute etc.)
echo.
echo Your source files (src\*.py, *.bat, *.yaml, yolo11n.pt) will NOT be deleted.
echo.

set /p confirm="Are you sure you want to uninstall? (Y/N): "
if /i not "%confirm%"=="Y" (
    echo.
    echo Cancelled. Nothing was changed.
    pause
    exit /b 0
)

echo.

if exist "venv" (
    echo [1/8] Removing virtual environment...
    rmdir /s /q "venv"
    echo       Done.
) else (
    echo [1/8] No venv found, skipping.
)

if exist "models" (
    echo [2/8] Removing downloaded models...
    rmdir /s /q "models"
    echo       Done.
) else (
    echo [2/8] No models folder found, skipping.
)

if exist "src\__pycache__" (
    echo [3/8] Removing Python cache...
    rmdir /s /q "src\__pycache__"
    echo       Done.
) else (
    echo [3/8] No cache found, skipping.
)

if exist "Violation" (
    echo [4/8] Removing saved violations...
    rmdir /s /q "Violation"
    echo       Done.
) else (
    echo [4/8] No violations folder found, skipping.
)

if exist "layouts" (
    echo [5/8] Removing saved layouts...
    rmdir /s /q "layouts"
    echo       Done.
) else (
    echo [5/8] No layouts folder found, skipping.
)

if exist "camera_zones.json" (
    echo [6/8] Removing active camera layout...
    del /q "camera_zones.json"
    echo       Done.
) else (
    echo [6/8] No camera_zones.json found, skipping.
)

if exist "zones.json" (
    echo [7/8] Removing legacy zone definitions...
    del /q "zones.json"
    echo       Done.
) else (
    echo [7/8] No zones.json found, skipping.
)

if exist "state.json" (
    echo [8/8] Removing saved UI state...
    del /q "state.json"
    echo       Done.
) else (
    echo [8/8] No state.json found, skipping.
)

echo.
echo ============================================================
echo   Uninstall complete.
echo   To reinstall, run setup.bat again.
echo ============================================================
echo.
pause
