@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv || python -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt || goto :fail

if not exist "assets\skins\default_cat\manifest.json" (
    ".venv\Scripts\python.exe" scripts\generate_assets.py || goto :fail
)

".venv\Scripts\python.exe" -m pytest -q || goto :fail

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir ^
    --name DesktopPet ^
    --icon assets\icon.ico ^
    --add-data "assets;assets" ^
    --exclude-module PIL ^
    --exclude-module pytest ^
    main.py || goto :fail

echo.
echo Build xong: dist\DesktopPet\DesktopPet.exe
echo Hay phan phoi CA THU MUC dist\DesktopPet (hoac file zip cua no), khong chi rieng file exe.
exit /b 0

:fail
echo Build that bai.
pause
exit /b 1
