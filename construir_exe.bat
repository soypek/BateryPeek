@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Armando BateryPeek

echo ============================================
echo   BateryPeek - armado del programa (.exe)
echo ============================================
echo.

rem --- 1) buscar Python
set PY=
py -3 --version >nul 2>nul && set PY=py -3
if not defined PY (
    python --version >nul 2>nul && set PY=python
)
if not defined PY (
    echo No encontre Python. Intento instalarlo con winget...
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    echo.
    echo Si la instalacion termino bien, CERRA esta ventana y volve a abrir
    echo construir_exe.bat para continuar.
    echo Si no funciono, instala Python desde https://www.python.org/downloads/
    echo y marca la casilla "Add python.exe to PATH".
    pause
    exit /b 1
)
echo Usando: %PY%
echo.

rem --- 2) dependencias
echo Instalando dependencias (puede tardar unos minutos)...
%PY% -m pip install --upgrade pip
%PY% -m pip install pyinstaller PyQt6 hidapi
if errorlevel 1 goto error

rem --- 3) armar el .exe
echo.
echo Armando el .exe...
%PY% -m PyInstaller --noconsole --onefile --clean --name BateryPeek --icon BateryPeek.ico --hidden-import hid --add-data "perfiles;perfiles" baterypeek.py
if errorlevel 1 goto error

echo.
echo ============================================
echo   LISTO. Tu programa esta en:
echo   %~dp0dist\BateryPeek.exe
echo ============================================
explorer "%~dp0dist"
pause
exit /b 0

:error
echo.
echo *** Hubo un error. Copia el texto de arriba y mandaselo a Claude. ***
pause
exit /b 1
