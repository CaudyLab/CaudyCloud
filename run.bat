@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Creation de l'environnement Python...
  py -3 -m venv .venv
  if errorlevel 1 goto :failed
)

".venv\Scripts\python.exe" -c "import fastapi, uvicorn, sqlalchemy, PIL, jwt, bcrypt, qrcode" >nul 2>&1
if errorlevel 1 (
  echo Installation des dependances...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto :failed
)

if "%~1"=="" (
  echo Demarrage de CaudyClood dans la zone de notification...
  start "" ".venv\Scripts\pythonw.exe" -m app.main --open-browser
) else (
  ".venv\Scripts\python.exe" -m app.main %*
)
exit /b 0

:failed
echo.
echo Echec du demarrage. Installez Python 3.11 ou plus recent puis reessayez.
pause
exit /b 1
