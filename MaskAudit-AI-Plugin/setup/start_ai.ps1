$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ai = Split-Path -Parent $PSScriptRoot
$Main = Split-Path -Parent $ai
$py = Join-Path $Main "runtime\python.exe"
$shim = Join-Path $ai "shim\ollama_shim.py"
$modelDir = Join-Path $ai "models"

if (-not (Test-Path $py)) { throw "找不到 runtime\python.exe，请确认主程序完整" }
if (-not (Test-Path $shim)) { throw "找不到 ai\shim\ollama_shim.py，请重新安装插件" }
if (-not (Test-Path $modelDir) -or -not (Get-ChildItem $modelDir -Filter *.gguf -ErrorAction SilentlyContinue)) {
  throw "找不到模型文件：$modelDir\*.gguf"
}

function Test-AiReady {
  try {
    $r = Invoke-WebRequest "http://127.0.0.1:11499/api/tags" -UseBasicParsing -TimeoutSec 2
    return $r.StatusCode -eq 200
  } catch { return $false }
}

$proc = $null
if (-not (Test-AiReady)) {
  Write-Host "正在加载本地 AI 模型（首次约 10-40 秒）……"
  $proc = Start-Process -FilePath $py -ArgumentList @("`"$shim`"") -WindowStyle Hidden -PassThru
  for ($i = 0; $i -lt 180; $i++) {
    if (Test-AiReady) { break }
    if ($proc -and $proc.HasExited) { break }
    Start-Sleep -Seconds 1
  }
}

if (Test-AiReady) {
  Write-Host "AI 模型已就绪（127.0.0.1:11499）。"
} else {
  Write-Host "[提示] AI 模型未就绪，本次将按规则检查。"
  Write-Host "        日志：$ai\run\ai.log"
}

Start-Process -FilePath (Join-Path $Main "启动界面.cmd") -WorkingDirectory $Main
