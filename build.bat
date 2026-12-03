@echo off
setlocal
cd /d "%~dp0"

echo [0/3] Clean artefacts precedents
if exist "electron-app\dist-simple" rmdir /s /q "electron-app\dist-simple"

echo [1/3] PyInstaller Backend Compile
pyinstaller BayBay.spec --noconfirm
if errorlevel 1 (
    echo ERREUR: PyInstaller a echoue
    exit /b 1
)

echo [2/3] Electron package
cd electron-app
node -e "const { packager } = require('@electron/packager'); packager({ dir: '.', name: 'BayBay', platform: 'win32', arch: 'x64', out: 'dist-simple', icon: 'build/icon.ico', overwrite: true, asar: true, ignore: [/^\/package-lock\.json$/, /^\/favicon\.png$/, /^\/door_logo\.ico$/, /^\/icon\.ico$/, /^\/dist-simple(\/|$)/, /^\/release(\/|$)/] }).catch(e => { console.error(e); process.exit(1); });"
REM Purger les 53 locales Chromium inutiles (garde uniquement fr.pak et en-US.pak, ~38 Mo gagnes)
powershell -NoProfile -Command "Get-ChildItem 'dist-simple\BayBay-win32-x64\locales' -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -notin @('fr.pak','en-US.pak') } | Remove-Item -Force"
cd ..

set "MAKENSIS=C:\Program Files (x86)\NSIS\makensis.exe"
if not exist "%MAKENSIS%" set "MAKENSIS=%LOCALAPPDATA%\nsis-3.10\makensis.exe"
"%MAKENSIS%" installer.nsi
if errorlevel 1 (
    echo ERREUR: NSIS a echoue
    exit /b 1
)

echo BUILD OK