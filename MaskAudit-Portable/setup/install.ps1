# 遮掩合规检查 - 一键安装（不需要管理员）
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$src = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$dest = $env:MASK_AUDIT_INSTALL_DIR
if ([string]::IsNullOrWhiteSpace($dest)) { $dest = Join-Path $env:LOCALAPPDATA "Programs\MaskAudit" }
$dest = [System.IO.Path]::GetFullPath($dest)

Write-Host "安装位置：$dest"
Write-Host ""

if (-not (Test-Path (Join-Path $src "app\server.py"))) {
  throw "安装包不完整：缺少 app\server.py，请重新完整解压 ZIP 后再运行。"
}
if (-not (Test-Path (Join-Path $src "runtime\python.exe"))) {
  throw "安装包不完整：缺少 runtime\python.exe，请重新完整解压 ZIP 后再运行。"
}

$same = ($src.TrimEnd('\') -ieq $dest.TrimEnd('\'))
if (-not $same) {
  if (Test-Path $dest) {
    Write-Host "检测到已有安装，将更新程序文件（保留历史报告与配置）。"
  }
  New-Item -ItemType Directory -Force -Path $dest | Out-Null
  Write-Host "正在复制文件，请稍候……"
  $robo = @($src, $dest, "/E", "/MT:16", "/NFL", "/NDL", "/NJH", "/NJS", "/R:1", "/W:1", "/XF", "*.log")
  foreach ($d in @("reports", "data", "uploads")) {
    $robo += "/XD"; $robo += (Join-Path $dest $d)
  }
  & robocopy @robo | Out-Null
  if ($LASTEXITCODE -ge 8) {
    throw "复制失败（robocopy 返回 $LASTEXITCODE）。请检查磁盘空间与目录权限。"
  }
}

if (-not (Test-Path (Join-Path $dest "app\server.py"))) {
  throw "安装后未找到 app\server.py，请重试。"
}

$ws = New-Object -ComObject WScript.Shell
$target = Join-Path $dest "启动界面.cmd"
function New-Link([string]$dir, [string]$name) {
  # 桌面可能被 OneDrive 重定向到用户目录，不能写死 Desktop 路径
  if ([string]::IsNullOrWhiteSpace($dir)) { return $false }
  try {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $lnk = Join-Path $dir $name
    $sc = $ws.CreateShortcut($lnk)
    $sc.TargetPath = $target
    $sc.WorkingDirectory = $dest
    $sc.Description = "遮掩合规检查（本地版）"
    $sc.IconLocation = "$env:SystemRoot\System32\imageres.dll,68"
    $sc.Save()
    return $true
  } catch {
    Write-Host "提示：无法创建快捷方式（$name）：$($_.Exception.Message)"
    return $false
  }
}

$desktop = [Environment]::GetFolderPath('Desktop')
if ([string]::IsNullOrWhiteSpace($desktop)) { $desktop = Join-Path $env:USERPROFILE 'Desktop' }
$programs = [Environment]::GetFolderPath('Programs')
if ([string]::IsNullOrWhiteSpace($programs)) {
  $programs = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
}
$linkOk = (New-Link $desktop '遮掩合规检查.lnk')
$linkOk = (New-Link $programs '遮掩合规检查.lnk') -or $linkOk
if (-not $linkOk) {
  Write-Host "提示：桌面/开始菜单快捷方式没有创建成功，但程序已经安装完成。"
  Write-Host "可以直接双击安装目录里的“启动界面.cmd”使用。"
}

$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\MaskAudit"
New-Item -Path $key -Force | Out-Null
Set-ItemProperty -Path $key -Name DisplayName -Value "遮掩合规检查（本地版）"
Set-ItemProperty -Path $key -Name DisplayVersion -Value "V0.1.1"
Set-ItemProperty -Path $key -Name Publisher -Value "本地工具"
Set-ItemProperty -Path $key -Name InstallLocation -Value $dest
Set-ItemProperty -Path $key -Name DisplayIcon -Value "$env:SystemRoot\System32\imageres.dll,68"
Set-ItemProperty -Path $key -Name UninstallString -Value ('"' + (Join-Path $dest "一键卸载.cmd") + '"')
Set-ItemProperty -Path $key -Name NoModify -Value 1 -Type DWord
Set-ItemProperty -Path $key -Name NoRepair -Value 1 -Type DWord

Write-Host ""
Write-Host "安装完成。"
Write-Host "桌面和开始菜单已创建快捷方式：遮掩合规检查"
Write-Host "以后双击桌面图标即可使用；不需要时可运行 一键卸载.cmd，或在“设置 - 应用”中卸载。"
