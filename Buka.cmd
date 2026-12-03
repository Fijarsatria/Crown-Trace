@echo off
setlocal
set "LAUNCHER=%~dp0Sistem\buka.py"
set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
if exist "%PYTHONW%" (
    start "" "%PYTHONW%" "%LAUNCHER%"
    exit /b
)
where pythonw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pythonw.exe "%LAUNCHER%"
    exit /b
)
where pyw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pyw.exe -3 "%LAUNCHER%"
    exit /b
)
echo Python belum tersedia. Ikuti petunjuk pemasangan di README.md.
pause
exit /b 1
