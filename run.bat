@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Taskbar Pets] Chua co moi truong .venv, dang tao...
    py -3 -m venv .venv || python -m venv .venv || goto :nopython
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)

start "" ".venv\Scripts\pythonw.exe" main.py
exit /b 0

:nopython
echo Khong tim thay Python. Cai Python 3.11/3.12 tu https://www.python.org/downloads/ (tick "Add python.exe to PATH").
pause
exit /b 1

:fail
echo Co loi xay ra, xem thong bao phia tren.
pause
exit /b 1
