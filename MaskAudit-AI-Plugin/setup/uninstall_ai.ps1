param([Parameter(Mandatory=$true)][string]$Main)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Main = [System.IO.Path]::GetFullPath($Main)
$ai = Join-Path $Main "ai"

& (Join-Path $PSScriptRoot "stop_ai.ps1") -Main $Main

$rules = Join-Path $Main "app\rules.json"
$backup = Join-Path $Main "app\rules.json.ai-backup"
if (Test-Path $backup) {
  Copy-Item $backup $rules -Force
  Remove-Item $backup -Force
  Write-Host "规则已恢复到安装 AI 插件之前。"
}

$launcher = Join-Path $Main "启动（AI增强）.cmd"
Remove-Item $launcher -Force -ErrorAction SilentlyContinue
try {
  $desktop = [Environment]::GetFolderPath('Desktop')
  if (-not [string]::IsNullOrWhiteSpace($desktop)) {
    Remove-Item (Join-Path $desktop "遮掩合规检查（AI增强）.lnk") -Force -ErrorAction SilentlyContinue
  }
} catch { }

if (Test-Path $ai) { Remove-Item $ai -Recurse -Force -ErrorAction SilentlyContinue }
Write-Host "AI 插件已卸载（模型、引擎和启动入口已删除）。"
