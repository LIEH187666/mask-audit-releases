# 遮掩合规检查（MaskAudit）

面向高校项目申报、评审材料的本地离线合规自查工具。工具在提交前批量检查申报材料中的学校标识、学院标识、指导教师与学生信息、第三方信息、文档结构与图像内容，并按规则输出可复核的 Excel 报告。

程序只监听 `127.0.0.1`，材料、报告和日志均在本机处理，不上传，不依赖账号体系。

## 功能边界

- 支持 ZIP / 7Z / RAR（含嵌套压缩包）与 PDF / DOCX / PPTX / XLSX。
- 支持规则匹配、扫描件 OCR、人脸检测、文档元数据 / 批注 / 修订 / 隐藏内容检查。
- 本地语义模型为可选组件；未安装模型时，全部检查按规则执行。
- 界面常驻显示 AI 插件状态（未安装 / 已安装未启动 / 运行中），可单独开关语义判定、规则包生成、OCR 兜底。
- 检查结果标出 AI 参与的判定并支持“只看 AI 判定”筛选；汇总与 Excel / JSON 报告统计 AI 判定条数。
- “标记已复核”持久化保存，记录复核时间，可取消，并写入 Excel 与报告目录下的人工复核.json。
- 检查结果是辅助提示，不构成合规结论，最终以人工复核和主管部门要求为准。

## 基础版与 AI 插件

| 能力 | 基础版（仅规则） | 基础版 + AI 插件 |
| :--- | :--- | :--- |
| 运行方式 | 本地规则引擎，完全离线 | 本地规则引擎 + 本地小模型，完全离线 |
| 申报书表头 | 按字段规则比对申报者与负责人；无法可靠判断时提示人工核对 | 规则无法判断时交由本地模型复核；模型不可用或停止时自动回退规则 |
| 文本、压缩包、OCR、人脸、元数据等检查 | 支持 | 支持，规则能力不变 |
| 依赖与占用 | 无需模型，占用较小 | 约 1.03 GiB 安装包，运行时需要额外内存 |
| 适用场景 | 常规批量自查、低配电脑 | 表头排版复杂、需要语义辅助复核 |

AI 插件为可选组件。未安装、下载失败或模型停止时，基础规则检查均可正常使用。

## 版本与下载

| 版本 | 类型 | 资产 | 说明 |
| :--- | :--- | :--- | :--- |
| v0.1.3 | 二进制 + 源码发布（Latest） | `MaskAudit.zip`、`MaskAudit-AI.zip` | 当前版本；新增 AI 状态与增强开关、AI 判定标记与统计、人工复核持久化 |
| v0.1.2 | 源码 / 文档发布 | 无 | 首次公开源码，许可证调整为 AGPL-3.0 |
| v0.1.1 | 历史版本（已下架二进制） | 无 | 旧安装包含构建机路径，已移除资产，仅保留发布记录 |

安装包下载：

| 基础版 | AI 插件（可选） |
| :--- | :--- |
| [MaskAudit.zip](https://github.com/LIEH187666/mask-audit-releases/releases/download/v0.1.3/MaskAudit.zip)<br>约 165.1 MiB | [MaskAudit-AI.zip](https://github.com/LIEH187666/mask-audit-releases/releases/download/v0.1.3/MaskAudit-AI.zip)<br>约 1.03 GiB |

SHA256：

- `MaskAudit.zip`：`a2a9169509f1d7c2019a7b27613f4782b406ad2a13e54cb14bd32729c8f58143`
- `MaskAudit-AI.zip`：`6078d6b054d3b9b007d312d9bff4d5884e3cb8d23bc76c84a8f8ed04b47a4b5f`

历史版本与发布说明：<https://github.com/LIEH187666/mask-audit-releases/releases>

## 网页端一键安装 AI 插件

该功能已在 v0.1.3 便携包中可用。在网页界面打开“AI 插件”页，点击“一键安装”后，服务端依次执行：

1. 从配置的下载源获取 `MaskAudit-AI.zip`。默认源为 GitHub Release，并提供备用镜像。
2. 下载支持 HTTP Range 断点续传；网络中断后再次点击“继续下载并安装”，会从已有 `.part` 文件继续。
3. 下载完成后计算 SHA256，与配置值比对。校验不通过时删除临时文件，可点击“重新下载”重新获取。
4. 校验通过后解压安装包，将 `ai` 目录复制到程序目录，并调用现有的 `setup/install_ai.ps1` 启用模型配置。
5. 使用 `runtime/python.exe` 启动本地模型，轮询 `127.0.0.1:11499` 直至就绪。
6. 页面显示进度、速度、剩余时间、错误信息和已安装版本；支持停止、启动与卸载。

安装过程写入程序目录和用户数据目录，不需要管理员权限。安装包在解压完成后删除，以释放磁盘空间。

下载源、版本、大小与 SHA256 可在 `MaskAudit-Portable/app/rules.json` 的 `ai_plugin` 段中配置：

```json
{
  "ai_plugin": {
    "version": "0.1.3",
    "size": 1110947634,
    "sha256": "6078d6b054d3b9b007d312d9bff4d5884e3cb8d23bc76c84a8f8ed04b47a4b5f",
    "retries": 4,
    "sources": [
      "https://github.com/LIEH187666/mask-audit-releases/releases/download/v0.1.3/MaskAudit-AI.zip",
      "https://ghfast.top/https://github.com/LIEH187666/mask-audit-releases/releases/download/v0.1.3/MaskAudit-AI.zip"
    ]
  }
}
```

## 源码结构

```text
MaskAudit-Portable/          基础版源码与便携包骨架
  app/                       服务端、检查引擎、UI、规则
    server.py                本地 HTTP 服务（默认 127.0.0.1:8765）
    run_check.py             主检查引擎
    verify_college.py        模糊命中复核
    prior_college.py         上一轮问题 OCR 复核
    generate_report_college.py  Excel 报告
    pipeline.py              命令行流水线
    rules.json               默认规则与 AI 插件下载配置
    switches.json            开关配置
    ui/index.html            网页界面
    smoke_test.py            冒烟测试
    teachers.sample.txt      教师名单示例（真实名单不进入仓库）
  models/yunet.onnx          YuNet 人脸检测模型（MIT）
  setup/                     一键安装 / 卸载脚本
  *.cmd                      启动、检查、诊断入口
MaskAudit-AI-Plugin/         AI 插件源码
  ai/shim/ollama_shim.py     Ollama 兼容接口
  setup/                     安装 / 启动 / 停止 / 卸载
  *.cmd                      插件入口
packaging/publish.ps1        打包并上传 GitHub Release
LICENSE                      AGPL-3.0
THIRD-PARTY-NOTICES.md       第三方组件与许可证
```

`runtime/`、`pylibs/`、`.gguf` 模型和 llama.cpp 二进制体积较大，不进入 Git 历史，通过 Release 资产或本地构建提供。

## 从源码运行

要求：Windows 10/11 x64、Python 3.12（64 位）。

```powershell
python -m pip install -r MaskAudit-Portable/app/requirements.txt
python MaskAudit-Portable/app/server.py
```

启动后浏览器打开 `http://127.0.0.1:8765`。

路径解析规则：

- 配置文件默认 `MaskAudit-Portable/app/rules.json`，可用环境变量 `MASK_AUDIT_CONFIG` 覆盖。
- 依赖目录默认 `MaskAudit-Portable/pylibs`（相对 `app` 的上一级），可用 `MASK_AUDIT_LIBS` 覆盖。
- 检查脚本默认 `app/run_check.py` 等同目录，可用 `MASK_AUDIT_SCRIPTS` 覆盖。
- 人脸模型默认 `MaskAudit-Portable/models/yunet.onnx`，也可在 `rules.json` 的 `face.model` 中指定。
- 资料根目录用 `MASK_AUDIT_ROOT` 或 `rules.json` 的 `paths.data_root` 指定；请按实际路径配置。
- 工作目录默认 `%LOCALAPPDATA%\MaskAudit`，可用 `MASK_AUDIT_WORK` 覆盖；端口可用 `MASK_AUDIT_PORT` 覆盖。
- 程序目录默认取 `app` 的上一级，可用 `MASK_AUDIT_MAIN` 覆盖；网页端安装 AI 插件时使用该目录。

冒烟测试：

```powershell
python MaskAudit-Portable/app/smoke_test.py
```

测试会生成合成样例，覆盖文本命中、人名核查、复核脚本、Excel 生成与缓存，不读取真实申报材料。

## 构建便携包

`packaging/publish.ps1` 会把 `MaskAudit-Portable` 与 `MaskAudit-AI-Plugin` 打成固定文件名的 ZIP，并调用 `gh` 创建或更新 Release。

```powershell
.\packaging\publish.ps1 0.1.3 -DryRun
```

注意：

- 仓库默认不含 `runtime/`、`pylibs/`、`.gguf` 模型和 llama.cpp 二进制。要生成可分发的完整便携包，`-SourceRoot` 指向的目录必须已准备好这些文件。
- 也可以在已解压的便携包目录上覆盖本仓库的 `app/`、`setup/` 与入口脚本，再进行打包。
- 脚本默认以仓库根目录作为 `-SourceRoot`；Release 资产不会进入 Git 历史。

## AI 插件

AI 插件在基础版之上增加本地小模型语义复核，使用 llama.cpp 与 Qwen3-1.7B，纯 CPU 运行。

- 源码：`MaskAudit-AI-Plugin/ai/shim/ollama_shim.py` 与 `setup/*.ps1`。
- 模型与 llama.cpp 二进制：通过 `MaskAudit-AI.zip` Release 资产分发，不进入 Git。
- 插件默认使用 `127.0.0.1:11499`（兼容接口）与 `127.0.0.1:11500`（引擎），不影响 Ollama 默认的 `11434`。
- 手动安装：解压 `MaskAudit-AI.zip`，双击 `安装并启用AI.cmd`，按提示选择基础版目录。

## 检查范围

按 12 类组织，共 **159 项配置**，其中 **97 项为三态开关**（违规 / 提示 / 忽略）。按当前实现状态：**68 项生效、22 项部分生效、69 项占位未实现**；未实现项不参与检查。

- 文件准入：压缩包、嵌套压缩包、文件名、格式与完整性。
- 文档结构：批注、修订、隐藏文字、页眉页脚、备注、文档属性。
- 学校标识 / 学院标识：全称、前名、简称、英文名、Logo、域名等。
- 指导教师 / 学生信息：姓名、职称、照片、签名、联系方式等。
- 顾问与第三方：校内 / 校外顾问、合作单位、推荐人、评审人。
- 文本内容：DOI、基金、致谢、参考文献、专利号、合同、证书、二维码等。
- 图像视频：文档内嵌图片中的校徽、学院标识、人脸等。
- 遮掩有效性：白框、马赛克、图层错位、边缘漏遮、隐藏文字等。
- 判定输出：Excel 明细、汇总、结论、人工复核、批注。

### 支持与不支持

| 支持 | 不支持 |
| :--- | :--- |
| PDF、DOCX、PPTX、XLSX | 独立图片 / 视频 / 音频 |
| ZIP、7Z、RAR（含嵌套） | OFD、旧版 `.doc/.ppt/.xls`、WPS 专有格式 |
| 文档内嵌图片 OCR / 人脸 | 邮件 / MSG |

## 隐私与安全

- 服务只监听 `127.0.0.1`，材料、报告和日志不上传。
- 无遥测、无账号体系、无外部接口调用；本地模型默认关闭。
- AI 插件安装包从 Release 地址下载，下载后可核对 SHA256；安装完成后不发起网络请求。
- 报告、缓存与上传临时文件默认在 `%LOCALAPPDATA%\MaskAudit`，一键卸载会删除该目录。
- 原始申报材料只读，不会被修改。
- 程序未购买代码签名证书，Windows SmartScreen 可能提示“已保护你的电脑”；选择“更多信息 → 仍要运行”。

## 配置与规则

- `MaskAudit-Portable/app/rules.json`：校名、前名、简称、学院、检查项、自定义正则、OCR 上限、人脸参数、模型地址与 AI 插件下载源。
- `MaskAudit-Portable/app/teachers.txt`：教师名单，一行一个姓名；该文件已被 `.gitignore` 排除，请勿提交真实名单。
- 规则包：支持本地模型读取指南生成 JSON，或用模板 + 提示句交给外部 AI 整理后导入；导入前自动备份。
- 默认规则以某高校为例，其他学校使用前请修改校名、学院和教师名单。

## 许可证

本项目源码按 **GNU Affero General Public License v3.0（AGPL-3.0）** 发布，见 [LICENSE](LICENSE)。

便携包使用了 PyMuPDF（AGPL-3.0 或 Artifex 商业许可双授权），本项目不购买商业许可，因此整体按 AGPL-3.0 分发。第三方组件、模型和推理引擎的许可证见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

如果你需要在非 AGPL 条款下分发，需要自行取得 Artifex 商业许可，或替换 PyMuPDF PDF 引擎。

## 反馈

- Bug / 功能建议：<https://github.com/LIEH187666/mask-audit-releases/issues>
- 提交问题时请附版本号、Windows 版本、复现步骤，以及 `诊断.cmd` 生成的 `diagnose_result.txt`。
- 请勿上传真实申报材料、教师名单或学生个人信息；可用合成样例复现问题。

## 更新日志

完整版本记录见 [CHANGELOG.md](CHANGELOG.md)。`v0.1.3` 为当前 Latest 版本，提供基础版与 AI 插件两个安装包。
