param([string]$Main = "")
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ai = Split-Path -Parent $PSScriptRoot
if (-not [string]::IsNullOrWhiteSpace($Main)) { $ai = Join-Path ([System.IO.Path]::GetFullPath($Main)) "ai" }

$stopped = $false
$pidFile = Join-Path $ai "run\shim.pid"
if (Test-Path $pidFile) {
  $text = (Get-Content $pidFile -Raw).Trim()
  if ($text -match '^\d+$') {
    try {
      Stop-Process -Id ([int]$text) -Force -ErrorAction Stop
      $stopped = $true
    } catch { }
  }
  Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}

# 兜底：结束命令行里带本插件路径的残留进程
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
  Where-Object {
    $_.CommandLine -and $_.CommandLine.Contains($ai) -and
    ($_.Name -eq "python.exe" -or $_.Name -eq "llama-server.exe")
  } |
  ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    $stopped = $true
  }

# 再兜底：插件专用端口（11499 兼容接口 / 11500 引擎）如果还被监听，一并结束
foreach ($port in @(11499, 11500)) {
  Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique |
    ForEach-Object {
      if ($_ -and $_ -ne 0) {
        Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
        $stopped = $true
      }
    }
}

if ($stopped) { Write-Host "AI 模型已停止。" } else { Write-Host "AI 模型未在运行。" }
