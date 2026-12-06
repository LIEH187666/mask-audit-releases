<#
.SYNOPSIS
    遮眼检查 / 遮眼AI 一键发布到 GitHub Releases（保持固定下载链接）。

.DESCRIPTION
    1. 从源目录重新打包，输出固定文件名的 zip（MaskAudit.zip / MaskAudit-AI.zip）；
    2. 用 gh 在指定仓库创建 release（tag = v版本号）并上传两个 zip；
    3. 因为资产文件名固定，/releases/latest/download/<固定名>.zip 永远指向最新版。

.EXAMPLE
    .\publish.ps1 0.1.2

.EXAMPLE
    .\publish.ps1 v0.1.2 -Repo myname/mask-audit-releases

.EXAMPLE
    .\publish.ps1 0.1.2 -DryRun    # 只打包并打印将要执行的命令，不联网
#>
#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Version,

    # 仓库，形如 用户名/仓库名；留空则从当前目录的 git remote 自动推断
    [string]$Repo = '',

    # 打包根目录（默认仓库根目录；需包含 runtime/pylibs/models 才能生成完整便携包）
    [string]$SourceRoot = '',

    # 只发布指定资产（文件名），留空表示两个都发
    [string[]]$Asset = @(),

    # release tag 前缀
    [string]$TagPrefix = 'v',

    # 自定义 release 说明；留空则自动生成
    [string]$Notes = '',

    # 只打包，不调用 gh
    [switch]$DryRun,

    # 复用已打好的 dist 包，跳过打包
    [switch]$SkipBuild,

    # 已存在同名 release 时删除重建（会短暂影响 latest 链接）
    [switch]$Clobber,

    [switch]$Draft,
    [switch]$Prerelease
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

if (-not $SourceRoot) { $SourceRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path }

# ===== 固定配置：改项目路径 / 资产文件名只需改这里（改文件名会改变学生下载链接）=====
$Packages = @(
    [pscustomobject]@{
        Label   = '遮眼检查'
        Project = 'MaskAudit-Portable'
        Asset   = 'MaskAudit.zip'
    }
    [pscustomobject]@{
        Label   = '遮眼AI'
        Project = 'MaskAudit-AI-Plugin'
        Asset   = 'MaskAudit-AI.zip'
    }
)
# ===============================================================================

$DistDir = Join-Path $PSScriptRoot 'dist'
$MaxAssetBytes = 2GB  # GitHub 单个 release 资产上限

function Write-Step([string]$Text) { Write-Host "`n==> $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "    $Text" -ForegroundColor Green }
function Write-Warn2([string]$Text) { Write-Host "    $Text" -ForegroundColor Yellow }
function Stop-WithError([string]$Text) {
    Write-Host "`n[错误] $Text" -ForegroundColor Red
    exit 1
}

# ---------- 1. 版本号 ----------
$cleanVersion = $Version.Trim()
if ($cleanVersion.StartsWith('v') -or $cleanVersion.StartsWith('V')) { $cleanVersion = $cleanVersion.Substring(1) }
if ($cleanVersion -notmatch '^\d+\.\d+\.\d+([-.][0-9A-Za-z][0-9A-Za-z.\-]*)?$') {
    Stop-WithError "版本号格式不正确：'$Version'。请使用 0.1.2 / v0.1.2 这样的形式（可为 0.2.0-beta1）。"
}
$tag = "$TagPrefix$cleanVersion"
Write-Host "将发布版本：$tag" -ForegroundColor White

# ---------- 1.1 选择要发布的资产 ----------
$selected = @($Packages)
if ($Asset -and $Asset.Count -gt 0) {
    $selected = @($Packages | Where-Object { $Asset -contains $_.Asset })
    if ($selected.Count -eq 0) {
        Stop-WithError ("-Asset 里的文件名都不认识：{0}。可用：{1}" -f ($Asset -join ', '), (($Packages | ForEach-Object { $_.Asset }) -join ', '))
    }
}

# ---------- 2. 打包 ----------
if (-not (Test-Path -LiteralPath $DistDir)) {
    New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
}

function New-Package {
    param($Package)

    $src = Join-Path $SourceRoot $Package.Project
    if (-not (Test-Path -LiteralPath $src)) { Stop-WithError "找不到源目录：$src" }

    $out = Join-Path $DistDir $Package.Asset
    if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Force }

    Write-Host ("    打包 {0}  [{1}] ..." -f $Package.Label, $Package.Project) -ForegroundColor Gray
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & tar.exe -a -c -f $out -C $SourceRoot $Package.Project; $tarCode = $LASTEXITCODE } finally { $ErrorActionPreference = $oldEap }
    if ($tarCode -ne 0) { Stop-WithError "打包失败：$($Package.Project)（tar 退出码 $tarCode）" }

    if (-not (Test-Path -LiteralPath $out)) { Stop-WithError "打包后未找到文件：$out" }
    $item = Get-Item -LiteralPath $out
    if ($item.Length -eq 0) { Stop-WithError "打包结果为空文件：$out" }
    if ($item.Length -gt $MaxAssetBytes) {
        Stop-WithError ("{0} 体积 {1:N2} GB，超过 GitHub 单资产 2 GB 上限，需先拆分或精简。" -f $Package.Asset, ($item.Length / 1GB))
    }

    # 完整性检查：能正常打开，且内部包含项目顶层目录
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($out)
    try {
        $entryCount = $zip.Entries.Count
        $hasRoot = @($zip.Entries | Where-Object { $_.FullName -like "$($Package.Project)/*" }).Count -gt 0
    } finally {
        $zip.Dispose()
    }
    if ($entryCount -eq 0) { Stop-WithError "打包结果里没有任何文件：$out" }
    if (-not $hasRoot) { Stop-WithError "打包结果缺少顶层目录 $($Package.Project)/：$out" }

    Write-Ok ("{0}  ({1:N1} MB, {2} 个条目)" -f $Package.Asset, ($item.Length / 1MB), $entryCount)
}

if (-not $SkipBuild) {
    Write-Step "重新打包（输出到 dist\，不进入 Git 历史）"
    foreach ($p in $selected) { New-Package -Package $p }
} else {
    Write-Step "跳过打包，使用 dist\ 里已有文件"
}

$assets = @()
foreach ($p in $selected) {
    $path = Join-Path $DistDir $p.Asset
    if (-not (Test-Path -LiteralPath $path)) { Stop-WithError "缺少发布资产：$path（去掉 -SkipBuild 重新打包）" }
    $assets += $path
}

# ---------- 3. gh 环境 ----------
function Resolve-Gh {
    $cmd = Get-Command gh -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        (Join-Path $env:ProgramFiles 'GitHub CLI\gh.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'GitHub CLI\gh.exe'),
        (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\gh.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\GitHub CLI\bin\gh.exe'),
        (Join-Path $SourceRoot 'tools\gh\bin\gh.exe')
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c)) { return $c }
    }
    return $null
}

if ($DryRun) {
    Write-Step "DryRun：不调用 gh，以下是将要执行的操作"
    Write-Host "    gh release create $tag <所选资产> --repo <用户名/仓库> --title $tag --generate-notes"
    Write-Host ("    资产：{0}" -f (($selected | ForEach-Object { $_.Asset }) -join ', '))
    Write-Host ("    本地产物位置：{0}" -f $DistDir)
    Write-Host "`n固定下载链接（仓库确定后）："
    foreach ($p in $selected) {
        Write-Host ("    https://github.com/<用户名>/<仓库>/releases/latest/download/{0}" -f $p.Asset)
    }
    exit 0
}

Write-Step "检查 gh"
$gh = Resolve-Gh
if (-not $gh) {
    Stop-WithError @"
未检测到 gh（GitHub CLI）。任选一种安装：
    winget install --id GitHub.cli --source winget
或下载官方 zip 解压后把 bin 目录加入 PATH：
    https://github.com/cli/cli/releases/latest
安装后关闭并重新打开终端，再运行本脚本。
"@
}
Write-Ok "gh: $gh"

$script:GhExe = $gh
# 原生命令写 stderr 时，$ErrorActionPreference=Stop 会导致直接抛错，这里统一降级并返回退出码
function Invoke-GhQuiet {
    param([string[]]$Arguments)
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = & $script:GhExe @Arguments 2>&1
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $old
    }
    return [pscustomobject]@{ Code = $code; Output = $out }
}

$authCheck = Invoke-GhQuiet @('auth', 'status')
if ($authCheck.Code -ne 0) {
    Stop-WithError @"
gh 尚未登录。请先执行：
    gh auth login
按提示选择 GitHub.com -> HTTPS -> 浏览器登录，完成后重新运行本脚本。
"@
}
Write-Ok "gh 已登录"

# ---------- 4. 仓库 ----------
Write-Step "确定目标仓库"
if (-not $Repo) {
    try {
        Push-Location $PSScriptRoot
        $detected = Invoke-GhQuiet @('repo', 'view', '--json', 'nameWithOwner', '-q', '.nameWithOwner')
        if ($detected.Code -eq 0 -and $detected.Output) { $Repo = ("$($detected.Output)").Trim() }
    } catch {
        Write-Warn2 "无法从当前目录推断仓库"
    } finally {
        Pop-Location
    }
}
if (-not $Repo) {
    Stop-WithError @"
未指定仓库。请用 -Repo 用户名/仓库名 传入，例如：
    .\publish.ps1 $cleanVersion -Repo 你的用户名/mask-audit-releases
如果仓库还不存在，先创建（必须公开，学生才能免登录下载）：
    gh repo create mask-audit-releases --public --description "遮眼检查 / 遮眼AI 安装包发布"
"@
}
if ($Repo -notmatch '^[^/\s]+/[^/\s]+$') { Stop-WithError "仓库格式应为 用户名/仓库名，当前是：$Repo" }
Write-Ok "仓库：$Repo"

# ---------- 5. 创建 release ----------
Write-Step "创建 release $tag"
$existing = Invoke-GhQuiet @('release', 'view', $tag, '--repo', $Repo)
$needCreate = $true
if ($existing.Code -eq 0) {
    if ($Clobber) {
        Write-Warn2 "release $tag 已存在，按 -Clobber 删除后重建"
        $deleted = Invoke-GhQuiet @('release', 'delete', $tag, '--repo', $Repo, '--yes', '--cleanup-tag')
        if ($deleted.Code -ne 0) { Stop-WithError "删除旧 release 失败。" }
    } else {
        $needCreate = $false
        Write-Warn2 "release $tag 已存在：只补传缺失的资产（可重复执行）。要整体重建请加 -Clobber。"
    }
}

if ($needCreate) {
    # 先建空 release，再逐个上传资产，慢网络下中断后可重跑续传
    $createArgs = @('release', 'create', $tag, '--repo', $Repo, '--title', $tag)
    if ($Notes) { $createArgs += @('--notes', $Notes) } else { $createArgs += '--generate-notes' }
    if ($Draft) { $createArgs += '--draft' }
    if ($Prerelease) { $createArgs += '--prerelease' }

    $printable = ($createArgs | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
    Write-Host "    执行：gh $printable" -ForegroundColor Gray
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $script:GhExe @createArgs; $createCode = $LASTEXITCODE } finally { $ErrorActionPreference = $oldEap }
    if ($createCode -ne 0) {
        Stop-WithError "gh release create 失败（退出码 $createCode）。仓库里至少需要一个提交（README 即可）才能建 tag。"
    }
}

# 已上传的资产
$uploadedNames = @()
$assetView = Invoke-GhQuiet @('release', 'view', $tag, '--repo', $Repo, '--json', 'assets')
if ($assetView.Code -eq 0) {
    try {
        $uploadedNames = @((($assetView.Output | Out-String) | ConvertFrom-Json).assets | ForEach-Object { $_.name })
    } catch {
        $uploadedNames = @()
    }
}

# ---------- 5.1 上传资产 ----------
Write-Step "上传资产"
foreach ($p in $selected) {
    if ($uploadedNames -contains $p.Asset) {
        Write-Ok "$($p.Asset) 已在该 release 中，跳过"
        continue
    }
    $path = Join-Path $DistDir $p.Asset
    $sizeMb = [math]::Round((Get-Item -LiteralPath $path).Length / 1MB, 1)
    Write-Host ("    上传 {0}（{1} MB）..." -f $p.Asset, $sizeMb) -ForegroundColor Gray
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $script:GhExe release upload $tag $path --repo $Repo --clobber; $upCode = $LASTEXITCODE } finally { $ErrorActionPreference = $oldEap }
    $sw.Stop()
    if ($upCode -ne 0) {
        Stop-WithError ("上传 {0} 失败（退出码 {1}）。已成功的资产会保留；网络恢复后重新执行同一条命令即可只补传缺失的。" -f $p.Asset, $upCode)
    }
    Write-Ok ("{0} 上传完成，用时 {1:N1} 分钟" -f $p.Asset, ($sw.Elapsed.TotalMinutes))
}

# ---------- 6. 结果 ----------
Write-Step "完成，release 详情："
$detail = Invoke-GhQuiet @('release', 'view', $tag, '--repo', $Repo, '--json', 'name,url,assets,isDraft,isPrerelease')
Write-Host ("$($detail.Output)")

$base = "https://github.com/$Repo/releases/latest/download"
foreach ($p in $selected) {
    Write-Host ("    {0}：{1}/{2}" -f $p.Label, $base, $p.Asset) -ForegroundColor Green
}
if ($Draft) { Write-Warn2 "这是草稿版本，学生看不到，latest 链接也不会指向它。发布后去掉 -Draft 重新执行。" }
if ($Prerelease) { Write-Warn2 "这是预发布版本，/releases/latest 不会指向它。正式发布请不要加 -Prerelease。" }
Write-Host "`n学生下载页：https://github.com/$Repo/releases/latest" -ForegroundColor Green
