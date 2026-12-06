# 遮掩合规检查 - 一键卸载（直接删除目录，不进回收站）
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$dest = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$parent = Split-Path $dest -Parent
if ([string]::IsNullOrWhiteSpace($parent) -or $dest.Length -le 3 -or $dest -ieq $env:USERPROFILE) {
  throw "安装目录异常，已停止卸载：$dest"
}
Write-Host "卸载目录：$dest"

# 结束正在运行的本工具服务
$killed = 0
Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -and $_.CommandLine.Contains($dest) } |
  ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    $killed++
  }
if ($killed -gt 0) { Write-Host "已停止运行中的检查服务（$killed 个进程）。" }

# 删除快捷方式与卸载登记
$links = @(
  (Join-Path $env:USERPROFILE "Desktop\遮掩合规检查.lnk"),
  (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\遮掩合规检查.lnk")
)
foreach ($l in $links) { Remove-Item $l -Force -ErrorAction SilentlyContinue }
Remove-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\MaskAudit" -Recurse -Force -ErrorAction SilentlyContinue

# 删除历史报告与本机数据（默认 %LOCALAPPDATA%\MaskAudit；设置过 MASK_AUDIT_WORK 时用该目录）
$work = $env:MASK_AUDIT_WORK
if ([string]::IsNullOrWhiteSpace($work)) {
  $work = Join-Path $env:LOCALAPPDATA "MaskAudit"
}
$work = $work.TrimEnd('\')
if (Test-Path -LiteralPath $work) {
  $leaf = Split-Path -Path $work -Leaf
  $looksLikeData = ($leaf -like "*MaskAudit*") -or
                   (Test-Path -LiteralPath (Join-Path $work "reports")) -or
                   (Test-Path -LiteralPath (Join-Path $work "data"))
  if (-not $looksLikeData -or $work.Length -le 3 -or $work -ieq $env:USERPROFILE) {
    Write-Host "数据目录异常，已跳过：$work"
  } else {
    for ($i = 0; $i -lt 3; $i++) {
      Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
      if (-not (Test-Path -LiteralPath $work)) { break }
      Start-Sleep -Milliseconds 800
    }
    if (Test-Path -LiteralPath $work) {
      Write-Host "部分报告文件被占用，未能全部删除：$work"
      Write-Host "请关闭正在打开的报告后，手动删除该目录。"
    } else {
      Write-Host "已删除历史报告与本机数据：$work"
    }
  }
} else {
  Write-Host "未发现本机数据目录，跳过。"
}

# 生成临时脚本：等本窗口退出后再删除目录，避免文件占用导致删除失败
$tmp = Join-Path $env:TEMP ("maskaudit_uninstall_" + [Guid]::NewGuid().ToString("N") + ".cmd")
$lines = @(
  "@echo off",
  "ping 127.0.0.1 -n 6 >nul",
  "for /L %%i in (1,1,10) do (",
  "  if not exist `"$dest`" goto done",
  "  rd /s /q `"$dest`" >nul 2>nul",
  "  if not exist `"$dest`" goto done",
  "  ping 127.0.0.1 -n 2 >nul",
  ")",
  ":done",
  "del /f /q `"%~f0`" >nul 2>nul"
)
Set-Content -Path $tmp -Value $lines -Encoding OEM
Start-Process -FilePath "cmd.exe" -ArgumentList "/c", ('"' + $tmp + '"') -WindowStyle Hidden

Write-Host "已删除快捷方式与卸载登记。"
Write-Host "程序目录将在几秒后自动删除（直接删除，不经过回收站，速度较快）。"
