@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
cd /d "%~dp0"
title MaskAudit V0.1.1

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PY=%ROOT%\runtime\python.exe"
set "APP=%ROOT%\app\server.py"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo ==========================================
echo  MaskAudit - local blind-review checker
echo  Data stays on this computer.
echo ==========================================
echo.

echo %ROOT% | findstr /I "\\AppData\\Local\\Temp\\" >nul
if not errorlevel 1 goto in_zip

if not exist "%PY%" goto no_python
if not exist "%APP%" goto no_app

"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 goto bad_python

echo Starting local UI. Browser opens automatically.
echo If the browser does not open, visit http://127.0.0.1:8765
echo Keep this window open while using the tool.
echo.

"%PY%" "%APP%"
set "CODE=%ERRORLEVEL%"

echo.
echo Program exited with code %CODE%.
if exist "%ROOT%\app\启动错误.txt" echo Details: app\启动错误.txt
if exist "%ROOT%\diagnose_result.txt" echo Details: diagnose_result.txt
echo Press any key to close this window.
pause >nul
exit /b %CODE%

:in_zip
echo ==========================================
echo  [错误] 你正在压缩包预览里直接运行
echo ==========================================
echo.
echo Windows 只临时解出了这一个文件，找不到 runtime 和 app 目录。
echo 请先把整个 ZIP 完整解压，再运行：
echo   1. 右键 MaskAudit-Portable-V0.1.1.zip
echo   2. 选择“全部解压缩”
echo   3. 打开解压后的文件夹，双击“一键安装.cmd”或“启动界面.cmd”
echo.
echo 注意：不要在压缩包窗口里双击 .cmd 文件。
echo.
pause
exit /b 1

:no_python
echo [错误] 没有找到 runtime\python.exe。
echo 通常是 ZIP 没有完整解压，或者只在压缩包里双击了单个文件。
echo 请把整个 ZIP 重新解压到本地文件夹后，再双击“启动界面.cmd”。
echo.
pause
exit /b 1

:no_app
echo [错误] 没有找到 app\server.py。
echo 同样是 ZIP 没有完整解压。请重新解压整个 ZIP，保持所有文件夹在一起。
echo.
pause
exit /b 1

:bad_python
echo [错误] 内置的 Python 无法启动，可能被杀毒软件或安全策略拦截。
echo 请把整个文件夹加入杀毒软件信任，或右键“以管理员身份运行”。
echo 仍然不行时，双击“诊断.cmd”，把 diagnose_result.txt 发回给提供者。
echo.
pause
exit /b 1
