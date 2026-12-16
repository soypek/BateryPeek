@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Armando el instalador de BateryPeek

echo ============================================
echo   BateryPeek - armado del instalador (Setup)
echo ============================================
echo.

if not exist "dist\BateryPeek.exe" (
    echo Primero hay que armar el programa: corre construir_exe.bat
    echo y despues volve a abrir este archivo.
    pause
    exit /b 1
)

rem --- Python (solo para leer la version)
set PY=
py -3 --version >nul 2>nul && set PY=py -3
if not defined PY (
    python --version >nul 2>nul && set PY=python
)
if not defined PY (
    echo No encontre Python. Corre construir_exe.bat, que te ayuda a instalarlo.
    pause
    exit /b 1
)
for /f "delims=" %%V in ('%PY% herramientas\version.py') do set VER=%%V
echo Version: %VER%

rem --- Inno Setup
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo No encontre Inno Setup. Intento instalarlo con winget...
    winget install -e --id JRSoftware.InnoSetup --accept-package-agreements --accept-source-agreements
    echo.
    echo Si la instalacion termino bien, CERRA esta ventana y volve a abrir
    echo construir_instalador.bat. Si no funciono, bajalo de https://jrsoftware.org/isdl.php
    pause
    exit /b 1
)
echo Usando: %ISCC%
echo.

"%ISCC%" /DAppVersion=%VER% instalador\BateryPeek.iss
if errorlevel 1 goto error

echo.
echo ============================================
echo   LISTO. Tu instalador esta en:
echo   %~dp0dist\BateryPeek-Setup.exe
echo ============================================
explorer "%~dp0dist"
pause
exit /b 0

:error
echo.
echo *** Hubo un error. Copia el texto de arriba y mandaselo a Claude. ***
pause
exit /b 1
