@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
title 遮掩合规检查 - AI 插件安装
set "PLUGIN=%~dp0"
if "%PLUGIN:~-1%"=="\" set "PLUGIN=%PLUGIN:~0,-1%"

echo ==========================================
echo   遮掩合规检查 - 本地 AI 插件
echo ==========================================
echo.
echo 这个插件给原来的便携包加一个本地小模型（Qwen3-1.7B，约 1 GB），
echo 装好后用桌面“遮掩合规检查（AI增强）”启动，全程离线。
echo.

set "MAIN=%~1"
if not defined MAIN if exist "%PLUGIN%\..\MaskAudit-Portable\app\server.py" set "MAIN=%PLUGIN%\..\MaskAudit-Portable"
if not defined MAIN (
  echo 请把“遮掩合规检查”文件夹拖到本窗口，或直接输入它的路径。
  echo 该文件夹里应有 app、runtime 两个子目录。
  set /p "MAIN=路径："
)
if defined MAIN set "MAIN=%MAIN:"=%"
if defined MAIN if "%MAIN:~-1%"=="\" set "MAIN=%MAIN:~0,-1%"
if not defined MAIN goto no_main
if not exist "%MAIN%\app\server.py" goto bad_main
if not exist "%MAIN%\runtime\python.exe" goto bad_main

echo.
echo 主程序：%MAIN%
echo 正在复制 AI 组件（约 1.1 GB，首次需要一点时间）...
robocopy "%PLUGIN%\ai" "%MAIN%\ai" /E /NFL /NDL /NJH /NJS >nul
if errorlevel 8 goto copy_fail
robocopy "%PLUGIN%\setup" "%MAIN%\ai\setup" /E /NFL /NDL /NJH /NJS >nul
if errorlevel 8 goto copy_fail

powershell -NoProfile -ExecutionPolicy Bypass -File "%PLUGIN%\setup\install_ai.ps1" -Main "%MAIN%"
if errorlevel 1 goto fail

echo.
echo 安装完成，正在启动本地 AI 和检查界面...
start "" "%MAIN%\启动（AI增强）.cmd"
exit /b 0

:no_main
echo.
echo [已取消] 没有提供主程序路径。
pause
exit /b 1

:bad_main
echo.
echo [错误] 这个路径不是完整的“遮掩合规检查”文件夹。
echo 请确认里面同时有 app\server.py 和 runtime\python.exe。
pause
exit /b 1

:copy_fail
echo.
echo [错误] 复制 AI 组件失败，可能是磁盘空间不足或目录被占用。
echo 至少需要 2 GB 可用空间。
pause
exit /b 1

:fail
echo.
echo [错误] AI 插件安装未完成，请查看上方提示。
pause
exit /b 1
