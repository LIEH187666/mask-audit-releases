@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
title 遮掩合规检查 - 停止 AI 模型
set "PLUGIN=%~dp0"
if "%PLUGIN:~-1%"=="\" set "PLUGIN=%PLUGIN:~0,-1%"

set "MAIN=%~1"
if not defined MAIN if exist "%PLUGIN%\..\MaskAudit-Portable\app\server.py" set "MAIN=%PLUGIN%\..\MaskAudit-Portable"
if not defined MAIN (
  echo 请把“遮掩合规检查”文件夹拖到本窗口，或直接输入它的路径：
  set /p "MAIN=路径："
)
if defined MAIN set "MAIN=%MAIN:"=%"
if defined MAIN if "%MAIN:~-1%"=="\" set "MAIN=%MAIN:~0,-1%"
if not defined MAIN goto no_main
if not exist "%MAIN%\ai\setup\stop_ai.ps1" goto not_installed

powershell -NoProfile -ExecutionPolicy Bypass -File "%MAIN%\ai\setup\stop_ai.ps1"
pause
exit /b 0

:no_main
echo [已取消] 没有提供主程序路径。
pause
exit /b 1

:not_installed
echo [提示] 这个文件夹里没有安装 AI 插件。
pause
exit /b 1
