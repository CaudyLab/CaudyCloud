@echo off
setlocal
cd /d "%~dp0\.."

if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto :failed
)

".venv\Scripts\python.exe" -c "import requests, PIL, pystray" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r desktop\requirements.txt
  if errorlevel 1 goto :failed
)

start "" ".venv\Scripts\pythonw.exe" "%~dp0sync_agent.py"
exit /b 0

:failed
echo L'agent CaudyClood n'a pas pu démarrer. Installez Python 3.11+ puis réessayez.
pause
exit /b 1
