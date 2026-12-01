@echo off
setlocal
cd /d "%~dp0flutter_client"

echo === Compilation de l'APK CaudyClood (release) ===
call flutter build apk --release
if errorlevel 1 (
  echo Echec de la compilation.
  exit /b 1
)

if not exist dist mkdir dist
copy /Y "build\app\outputs\flutter-apk\app-release.apk" "dist\CaudyClood.apk" >nul
echo.
echo APK pret : %~dp0flutter_client\dist\CaudyClood.apk
endlocal
