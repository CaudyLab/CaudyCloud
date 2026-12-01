@echo off
setlocal
cd /d "%~dp0"

echo === CaudyClood : construction des executables ===

if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto :failed
)

".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto :failed

".venv\Scripts\python.exe" scripts\make_icons.py
if errorlevel 1 goto :failed

echo.
echo --- Serveur ---
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm installer\CaudyClood.spec
if errorlevel 1 goto :failed

echo.
echo --- Agent PC ---
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm installer\CaudyCloodAgent.spec
if errorlevel 1 goto :failed

echo.
echo --- Installateur Inno Setup ---
rem Recherche du compilateur : variable INNO_SETUP, puis PATH, puis
rem installations Inno Setup 6 et 7 (machine et utilisateur).
set "ISCC="
if defined INNO_SETUP if exist "%INNO_SETUP%" set "ISCC=%INNO_SETUP%"
if not defined ISCC (
  where ISCC >nul 2>&1 && set "ISCC=ISCC"
)
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LocalAppData%\Programs\Inno Setup 7\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"

if defined ISCC (
  echo Compilateur : "%ISCC%"
  "%ISCC%" installer\setup.iss
  if errorlevel 1 goto :failed
  echo.
  echo Installateur cree dans dist\installer\
) else (
  echo.
  echo Inno Setup 6 ou 7 introuvable : les executables sont dans dist\.
  echo Installez Inno Setup depuis https://jrsoftware.org/isinfo.php
  echo ou definissez INNO_SETUP vers ISCC.exe, puis relancez build.bat.
)

echo.
echo Termine.
pause
exit /b 0

:failed
echo.
echo La construction a echoue. Verifiez les messages ci-dessus.
pause
exit /b 1
