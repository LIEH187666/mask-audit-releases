@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
title 遮掩合规检查 - 卸载 AI 插件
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

echo 将删除：%MAIN%\ai（模型、引擎、启动入口）
echo 并还原 AI 插件安装前的规则配置，原始申报材料不受影响。
choice /c YN /n /m "确定卸载 AI 插件吗？(Y/N) "
if errorlevel 2 goto cancel

powershell -NoProfile -ExecutionPolicy Bypass -File "%PLUGIN%\setup\uninstall_ai.ps1" -Main "%MAIN%"
if errorlevel 1 goto fail
echo.
echo 已完成。按任意键关闭。
pause >nul
exit /b 0

:cancel
echo 已取消。
pause
exit /b 1

:fail
echo [错误] 卸载未完成，请查看上方提示。
pause
exit /b 1

:no_main
echo [已取消] 没有提供主程序路径。
pause
exit /b 1
