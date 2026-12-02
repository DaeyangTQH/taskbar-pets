@echo off
setlocal
cd /d "%~dp0"

rem build.bat          -> dist\TaskbarPets\TaskbarPets.exe (thu muc, khoi dong nhanh)
rem build.bat release  -> dist\TaskbarPets.exe (mot file duy nhat de phat hanh)
set "MODE=--onedir"
if /i "%~1"=="release" set "MODE=--onefile"

if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv || python -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt || goto :fail
".venv\Scripts\python.exe" scripts\write_version_info.py build\version_info.txt || goto :fail

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed %MODE% ^
    --name TaskbarPets ^
    --icon assets\icon.ico ^
    --version-file build\version_info.txt ^
    --add-data "assets;assets" ^
    --exclude-module PIL ^
    --exclude-module pytest ^
    main.py || goto :fail

echo.
if "%MODE%"=="--onefile" (
    echo Build xong: dist\TaskbarPets.exe
    echo Chi can phat hanh dung file exe nay.
) else (
    echo Build xong: dist\TaskbarPets\TaskbarPets.exe
    echo Hay phan phoi CA THU MUC dist\TaskbarPets, khong chi rieng file exe.
)
exit /b 0

:fail
echo Build that bai.
pause
exit /b 1
