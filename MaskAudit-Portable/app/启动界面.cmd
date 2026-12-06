@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
cd /d "%~dp0"
title MaskAudit

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo ==========================================
echo  MaskAudit - local blind-review checker
echo ==========================================
echo.

if not exist "%ROOT%\server.py" goto no_app

set "PY="
if exist "%ROOT%\runtime\python.exe" set "PY=%ROOT%\runtime\python.exe"
if not defined PY if exist "%ROOT%\..\runtime\python.exe" set "PY=%ROOT%\..\runtime\python.exe"
if not defined PY (
  where py >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY goto no_python

echo Starting local UI. Browser opens automatically.
echo If the browser does not open, visit http://127.0.0.1:8765
echo.

%PY% "%ROOT%\server.py"
set "CODE=%ERRORLEVEL%"

echo.
echo Program exited with code %CODE%.
if exist "%ROOT%\启动错误.txt" echo Details: 启动错误.txt
echo Press any key to close this window.
pause >nul
exit /b %CODE%

:no_python
echo [ERROR] Python was not found.
echo Please use the portable package, or install Python 3.10+ first.
echo.
pause
exit /b 1

:no_app
echo [ERROR] server.py was not found next to this file.
echo.
pause
exit /b 1
