# 遮眼工具安装包发布仓库

本仓库只放**发布说明**，两个安装包以 GitHub Release 资产的形式分发。
学生**不需要 GitHub 账号**，点下面的固定链接就能下载最新版。

---

## 一、下载（免登录）

下面两条是**固定链接**，永远指向最新正式版。以后更新程序，链接不变，直接重新点即可。

| 基础版 · 遮眼检查 | AI 版 · 遮眼AI |
| :--- | :--- |
| **MaskAudit.zip**<br>约 168 MB | **MaskAudit-AI.zip**<br>约 1.1 GB（含本地模型） |
| 本地规则检查，离线运行，解压即用 | 在检查包基础上增加本地大模型语义复核 |
| 适用：批量检查申报材料；电脑配置一般也能跑 | 适用：表头复杂、需要模型辅助判断；建议 16 GB 内存以上 |
| **[下载最新版](https://github.com/LIEH187666/mask-audit-releases/releases/latest/download/MaskAudit.zip)** | **[下载最新版](https://github.com/LIEH187666/mask-audit-releases/releases/latest/download/MaskAudit-AI.zip)** |

所有历史版本：https://github.com/LIEH187666/mask-audit-releases/releases

**说明**

- `latest` 表示「最新正式版」，以后发新版本链接不变，不需要重新发文件给别人。
- 文件名 `MaskAudit.zip` / `MaskAudit-AI.zip` 固定不变，**不要改名**，改名会让上面的链接失效。
- 打开是 404 时：仓库还没有发布过正式版，或仓库被设成了私有（私有仓库学生无法免登录下载）。
- 解压后按压缩包内自带的说明文档运行。

---

## 二、目录说明

```
release-hub/
├─ README.md          # 本文件（也是学生看到的说明页）
├─ .gitignore         # 已屏蔽 dist/、*.zip、模型权重、密钥等
├─ publish.ps1        # 一键发布脚本
└─ dist/              # 打包输出（本地生成，已被 .gitignore 忽略，不进 Git 历史）
```

两个安装包的源项目在 `%WORKSPACE%\MaskAudit-Portable` 和 `%WORKSPACE%\MaskAudit-AI-Plugin`，
发布脚本只读取它们、不改动任何内容；zip 只在 `dist\` 里生成，然后作为 Release 资产上传。

---

## 三、维护者：账号与仓库

- 账号：`LIEH187666`
- 仓库：https://github.com/LIEH187666/mask-audit-releases （必须 **Public**，学生才能免登录下载）
- 发布工具：GitHub CLI，本机已装在 `%WORKSPACE%\tools\gh\bin\gh.exe`（已加入用户 PATH）

首次使用只需登录一次：

```powershell
gh auth login
# 选择：GitHub.com -> HTTPS -> Login with a web browser
```

---

## 四、以后每次发新版本

```powershell
cd %WORKSPACE%\release-hub

# 1) 先确认源目录里的程序已经是新版本
# 2) 一条命令：打包 + 创建 release + 上传两个 zip
.\publish.ps1 0.1.2 -Repo LIEH187666/mask-audit-releases
```

- 版本号会自动加上 `v` 前缀成为 tag（`0.1.2` → `v0.1.2`）。
- 打包用 Windows 自带的 `tar.exe`，中文文件名在资源管理器解压正常。
- 上传顺序固定为「先小包、后大包」；中断后**重新执行同一条命令**只会补传缺失的文件。
- 只想先发某一个包时用 `-Asset`，例如 `-Asset MaskAudit.zip`；之后再跑一次补上另一个包。
- 同一个版本号要整体重建（例如重打同一版本号）时加 `-Clobber`。

### 脚本参数

| 参数 | 作用 |
| --- | --- |
| `-Version`（必填，位置参数） | 版本号，如 `0.1.2` 或 `v0.1.2` |
| `-Repo 用户名/仓库名` | 目标仓库；省略时尝试从 git remote 推断 |
| `-Asset <文件名>` | 只发布指定资产（可多个），如 `-Asset MaskAudit.zip` |
| `-DryRun` | 只打包并打印将要执行的命令，不联网 |
| `-SkipBuild` | 复用 `dist\` 里已打好的 zip，只上传 |
| `-Draft` / `-Prerelease` | 草稿 / 预发布；两者都不会成为 `latest` |
| `-Clobber` | 同名 release 已存在时删除重建（会短暂影响 latest 链接） |
| `-Notes "..."` | 自定义发布说明，默认自动生成 |

---

## 五、常见问题

- **链接 404**：还没发布过正式版（草稿/预发布不算），或者仓库是私有的。
- **`latest` 指向的不是刚发的版本**：检查是否加了 `-Draft` / `-Prerelease`。
- **首次发布后链接还是 404**：等 1～2 分钟，GitHub 的 latest 跳转有缓存。
- **学生想要旧版本**：在 Releases 页面选具体版本号下载即可。
- **为什么 zip 不放进 Git**：单个 1 GB 以上的二进制会永久撑大仓库历史；Release 资产不占仓库体积，也方便直接下载。
