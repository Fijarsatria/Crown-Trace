@echo off
setlocal
title CrownTrace
set "BASE=%~dp0"
if /i "%~1"=="--check" goto check
if /i "%~1"=="--inspeksi" goto inspect_direct
if /i "%~1"=="--web" goto web_direct
if /i "%~1"=="--notebook" goto notebook

:menu
cls
echo CrownTrace
echo.
echo  1. Inspeksi tajuk
echo  2. Analisis citra
echo  3. Notebook riset
echo  4. Hasil
echo  0. Keluar
echo.
choice /c 12340 /n /m "Pilih: "
if errorlevel 5 exit /b 0
if errorlevel 4 goto results
if errorlevel 3 goto notebook
if errorlevel 2 goto web
if errorlevel 1 goto inspect
goto menu

:inspect
call "%BASE%Sistem\Buka_Riset_WebGIS.cmd" --inspeksi
goto menu

:web
call "%BASE%Sistem\Buka_Riset_WebGIS.cmd"
goto menu

:inspect_direct
call "%BASE%Sistem\Buka_Riset_WebGIS.cmd" --inspeksi
exit /b %ERRORLEVEL%

:web_direct
call "%BASE%Sistem\Buka_Riset_WebGIS.cmd"
exit /b %ERRORLEVEL%

:notebook
where code >nul 2>&1
if errorlevel 1 (
    start "" "%BASE%Riset.ipynb"
) else (
    call code --reuse-window "%BASE%." "%BASE%Riset.ipynb"
)
if /i "%~1"=="--notebook" exit /b 0
goto menu

:results
start "" explorer "%BASE%Hasil"
goto menu

:check
set "PY=%BASE%.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%BASE%Sistem\research\check_workspace_layout.py"
exit /b %ERRORLEVEL%
