@echo off
setlocal
title CrownTrace - WebGIS
set "LAUNCHER=%~dp0Sistem\buka.py"
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%PYTHON%" (
    "%PYTHON%" -u "%LAUNCHER%"
    goto selesai
)
where py.exe >nul 2>&1
if not errorlevel 1 (
    py.exe -3 -u "%LAUNCHER%"
    goto selesai
)
where python.exe >nul 2>&1
if not errorlevel 1 (
    python.exe -u "%LAUNCHER%"
    goto selesai
)
echo Python belum tersedia. Ikuti petunjuk pemasangan di README.md.
pause
exit /b 1

:selesai
if not errorlevel 1 exit /b 0
echo.
echo CrownTrace berhenti dengan kesalahan. Periksa log di atas.
pause
exit /b 1
