param([Parameter(Mandatory=$true)][string]$Main)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Main = [System.IO.Path]::GetFullPath($Main)
$ai = Join-Path $Main "ai"
$rules = Join-Path $Main "app\rules.json"
if (-not (Test-Path $rules)) { throw "找不到规则文件：$rules" }
if (-not (Test-Path (Join-Path $Main "runtime\python.exe"))) { throw "找不到 runtime\python.exe，请确认主程序完整" }

# 1) 备份并启用本地模型配置
$backup = Join-Path $Main "app\rules.json.ai-backup"
if (-not (Test-Path $backup)) { Copy-Item $rules $backup -Force }
$json = Get-Content $rules -Raw -Encoding UTF8 | ConvertFrom-Json
$llm = [pscustomobject]@{
  enabled    = $true
  model      = "Qwen3-1.7B"
  ollama_url = "http://127.0.0.1:11499"
}
$json | Add-Member -NotePropertyName llm -NotePropertyValue $llm -Force
$text = $json | ConvertTo-Json -Depth 40
[System.IO.File]::WriteAllText($rules, $text, (New-Object System.Text.UTF8Encoding($false)))

# 2) 复制启动脚本到主程序 ai\setup
$dstSetup = Join-Path $ai "setup"
New-Item -ItemType Directory -Force -Path $dstSetup | Out-Null
Copy-Item (Join-Path $PSScriptRoot "*.ps1") $dstSetup -Force

# 3) 生成主程序根目录的“AI增强”启动入口
$launcher = Join-Path $Main "启动（AI增强）.cmd"
$lines = @(
  "@echo off",
  "setlocal EnableExtensions",
  "chcp 65001 >nul 2>nul",
  "cd /d `"%~dp0`"",
  "powershell -NoProfile -ExecutionPolicy Bypass -File `"%~dp0ai\setup\start_ai.ps1`""
)
[System.IO.File]::WriteAllLines($launcher, $lines, (New-Object System.Text.UTF8Encoding($false)))

# 4) 桌面快捷方式（失败不影响安装）
try {
  $ws = New-Object -ComObject WScript.Shell
  $desktop = [Environment]::GetFolderPath('Desktop')
  if (-not [string]::IsNullOrWhiteSpace($desktop)) {
    $lnk = Join-Path $desktop "遮掩合规检查（AI增强）.lnk"
    $sc = $ws.CreateShortcut($lnk)
    $sc.TargetPath = $launcher
    $sc.WorkingDirectory = $Main
    $sc.IconLocation = "$env:SystemRoot\System32\imageres.dll,68"
    $sc.Save()
  }
} catch { }

Write-Host "已启用本地 AI 模型配置。"
Write-Host "启动入口：$launcher"
Write-Host "如需还原，运行插件包里的“卸载AI插件.cmd”。"
