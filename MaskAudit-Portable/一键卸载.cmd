@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
title 遮掩合规检查 - 一键卸载
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%TEMP%"

echo ==========================================
echo   遮掩合规检查 - 一键卸载
echo ==========================================
echo.
echo 将删除目录：%ROOT%
echo 历史报告、上传缓存与本机数据会一起删除，原始申报材料不受影响。
echo 如需保留报告，请先把报告复制到其他位置。
echo.
choice /c YN /n /m "确定卸载吗？(Y/N) "
if errorlevel 2 goto cancel

powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\setup\uninstall.ps1"
if errorlevel 1 goto fail

echo.
echo 已发起卸载，稍后目录会自动消失（不进回收站）。
echo 按任意键关闭本窗口。
pause >nul
exit /b 0

:cancel
echo.
echo 已取消，未做任何改动。
pause
exit /b 1

:fail
echo.
echo [错误] 卸载未完成，请查看上方提示。
echo 若目录被占用，请关闭打开的窗口后重试。
echo.
pause
exit /b 1
