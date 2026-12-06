@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
cd /d "%~dp0"
set "OUT=%~dp0diagnose_result.txt"
set "PY=%~dp0runtime\python.exe"

echo MaskAudit diagnose > "%OUT%" 2>&1
echo date: %DATE% %TIME% >> "%OUT%" 2>&1
echo folder: %~dp0 >> "%OUT%" 2>&1
ver >> "%OUT%" 2>&1
echo. >> "%OUT%" 2>&1

echo [top files] >> "%OUT%" 2>&1
dir /b >> "%OUT%" 2>&1

echo. >> "%OUT%" 2>&1
echo [runtime] >> "%OUT%" 2>&1
if exist "%PY%" (
  "%PY%" -V >> "%OUT%" 2>&1
  "%PY%" -c "import sys;print(sys.executable);print(sys.version)" >> "%OUT%" 2>&1
  "%PY%" -c "import os;print('pylibs exists:', os.path.isdir(r'%~dp0pylibs'))" >> "%OUT%" 2>&1
  "%PY%" -c "import fitz,cv2,numpy,openpyxl,py7zr,rapidocr_onnxruntime;print('deps ok')" >> "%OUT%" 2>&1
) else (
  echo runtime\python.exe missing >> "%OUT%" 2>&1
)

echo. >> "%OUT%" 2>&1
echo [server files] >> "%OUT%" 2>&1
if exist "%~dp0app\server.py" (echo app\server.py ok >> "%OUT%" 2>&1) else (echo app\server.py missing >> "%OUT%" 2>&1)
if exist "%~dp0app\ui\index.html" (echo ui\index.html ok >> "%OUT%" 2>&1) else (echo ui\index.html missing >> "%OUT%" 2>&1)

echo. >> "%OUT%" 2>&1
echo [port 8765-8774] >> "%OUT%" 2>&1
netstat -ano | findstr ":87" >> "%OUT%" 2>&1

echo. >> "%OUT%" 2>&1
echo [write test] >> "%OUT%" 2>&1
echo test > "%~dp0_write_test.txt" 2>> "%OUT%"
if exist "%~dp0_write_test.txt" (echo writable >> "%OUT%" 2>&1) else (echo NOT writable >> "%OUT%" 2>&1)
del "%~dp0_write_test.txt" >nul 2>nul

echo [done] >> "%OUT%" 2>&1
echo.
echo 诊断完成：diagnose_result.txt
echo 请把这个文件发回给提供者。
echo.
if not exist "%PY%" (
  echo 提示：没有找到 runtime\python.exe，通常说明是在压缩包里直接双击运行。
  echo 请先把整个 ZIP 完整解压，再运行“诊断.cmd”。
  echo.
)
type "%OUT%"
echo.
pause
