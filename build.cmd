@echo off
setlocal
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller==6.22.3 || exit /b 1
call build-studio.cmd
