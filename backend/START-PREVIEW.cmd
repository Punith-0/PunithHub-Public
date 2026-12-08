@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0..\..\work\python-deps\flask" set "PYTHONPATH=%~dp0..\..\work\python-deps"
if exist "%~dp0..\..\work\preview-deps\flask" set "PYTHONPATH=%~dp0..\..\work\preview-deps"
set "MPLCONFIGDIR=%~dp0instance\matplotlib"
if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" server.py --demo --port 8787
) else (
  python server.py --demo --port 8787
)
if errorlevel 1 echo Preview could not start. See README.md for setup or check whether port 8787 is already in use.
pause

