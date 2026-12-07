@echo off
setlocal
cd /d "%~dp0"
py -3.12 -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel || exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
.venv\Scripts\python.exe -m pip check || exit /b 1
.venv\Scripts\python.exe check_environment.py || exit /b 1
echo Ready: .venv\Scripts\python.exe server.py example.inp
