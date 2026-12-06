@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
title 遮掩合规检查 - 一键安装
cd /d "%~dp0"

echo ==========================================
echo   遮掩合规检查 - 一键安装
echo ==========================================
echo.
echo 不安装也能用：解压后直接双击“启动界面.cmd”即可。
echo 安装只是多建桌面/开始菜单快捷方式，并在“设置-应用”里登记卸载项。
echo 已有历史报告与配置会保留。
echo.

set "TARGET=%~1"
if defined TARGET goto have_target
if defined MASK_AUDIT_INSTALL_DIR set "TARGET=%MASK_AUDIT_INSTALL_DIR%"
if defined TARGET goto have_target
echo 安装位置可直接回车使用默认目录：
echo   %LOCALAPPDATA%\Programs\MaskAudit
set /p "TARGET=也可输入其他路径（例如 D:\MaskAudit）："
:have_target
if defined TARGET set "TARGET=%TARGET:"=%"
if defined TARGET set "MASK_AUDIT_INSTALL_DIR=%TARGET%"

if not exist "%~dp0setup\install.ps1" goto not_extracted

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\install.ps1"
if errorlevel 1 goto fail

echo.
echo 按任意键关闭本窗口。
pause >nul
exit /b 0

:not_extracted
echo.
echo [错误] 没有找到 setup\install.ps1。
echo 这说明你是在压缩包预览里直接双击运行，Windows 只临时解出了这一个文件。
echo 请先把整个 ZIP 完整解压：
echo   1. 右键 MaskAudit-Portable-V0.1.1.zip
echo   2. 选择“全部解压缩”
echo   3. 打开解压后的文件夹，再双击“一键安装.cmd”
echo 注意：不要在压缩包窗口里直接双击安装文件。
echo.
pause
exit /b 1

:fail
echo.
echo [错误] 安装未完成，请查看上方提示。
echo 常见原因：ZIP 没有完整解压、目录只读、磁盘空间不足。
echo.
pause
exit /b 1
