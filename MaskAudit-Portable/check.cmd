@echo off
chcp 65001 >nul
setlocal
set "APP=%~dp0"
if exist "%APP%runtime\python.exe" (
  "%APP%runtime\python.exe" "%APP%app\pipeline.py" %*
) else (
  where py >nul 2>nul
  if %errorlevel%==0 (
    py -3 "%APP%app\pipeline.py" %*
  ) else (
    python "%APP%app\pipeline.py" %*
  )
)
if errorlevel 1 pause
