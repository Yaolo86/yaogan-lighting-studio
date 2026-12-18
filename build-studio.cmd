@echo off
setlocal
cd /d "%~dp0"
python -m unittest discover -s tests || exit /b 1
python -m PyInstaller --noconfirm --onefile --windowed --name MADE90-Lighting --collect-submodules comtypes.gen --add-data "backend/panel/lamps.json;panel" backend/made90_live.py || exit /b 1
python -m PyInstaller --noconfirm --onefile --windowed --name G610-Lighting --collect-submodules comtypes.gen --add-data "backend/g610/panel/lamps.json;panel" backend/g610/g610_live.py || exit /b 1
python -m PyInstaller --noconfirm --onefile --console --name YaoganCtl --paths backend/g610 --collect-all winrt --collect-submodules comtypes.gen --icon backend/panel/panel.ico --add-data "backend/panel;panel" --add-data "backend/g610/panel;g610/panel" --add-data "backend/studio;studio" backend/yaoganctl.py || exit /b 1
python -m PyInstaller --noconfirm --onefile --windowed --name Yaogan-Lighting --paths backend/g610 --collect-all winrt --collect-submodules comtypes.gen --icon backend/panel/panel.ico --add-data "backend/panel;panel" --add-data "backend/g610/panel;g610/panel" --add-data "backend/studio;studio" backend/lighting_studio.py || exit /b 1
python -m PyInstaller --noconfirm --onefile --console --name made90ctl --add-data "backend/panel/lamps.json;panel" backend/made90ctl.py || exit /b 1
python packaging/studio.py
