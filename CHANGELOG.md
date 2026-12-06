# 更新日志

本文件记录 MaskAudit 的版本变更。安装包与源码共用版本号；`v0.1.2` 是源码发布版本，没有重新打包二进制，安装包仍沿用 `v0.1.1`。

## 版本对照

| 版本 | 类型 | 安装包 |
| :--- | :--- | :--- |
| v0.1.2 | 源码 / 文档发布 | 无，沿用 v0.1.1 |
| v0.1.1 | 二进制发布 + 源码补录 | `MaskAudit.zip`、`MaskAudit-AI.zip` |

---

## [v0.1.2] - 2026-12-06

### 本次更新

- 将 MaskAudit 源代码正式发布到本仓库 `main` 分支，仓库从 release-only 调整为「源码 + Release 资产」。
- 新增本 `CHANGELOG.md`，按版本记录源码公开、许可证、脱敏和验证结果。
- 整理 GitHub Release 说明，明确源码版本与安装包版本的对应关系。
- 本次不包含产品代码、默认规则、UI 和二进制资产变更；`v0.1.1` 安装包的功能与内容保持不变。

### 变更与升级说明

- 已有 `v0.1.1` 安装包用户无需升级，也没有数据结构或配置格式变更。
- 源码使用者请以 `main` 分支为准；运行所需的 `runtime/`、`pylibs/` 和 AI 模型文件不进入 Git，需通过 Release 资产或本地构建提供。
- `v0.1.2` Release 不附带 zip 安装包。下载请使用 `v0.1.1` 页面的 `MaskAudit.zip` 与 `MaskAudit-AI.zip`，两个文件的 SHA256 见 Release 正文。
- 许可证仍为 AGPL-3.0，第三方组件清单见 `THIRD-PARTY-NOTICES.md`。

### 校验

- 源码发布提交 `f03102e` 共 44 个文件，约 0.67 MB（不含 `runtime/`、`pylibs/`、模型与推理引擎）。
- `smoke_test.py`：9/9 通过。
- 同一份 6 文件合成样例，脱敏前后检查明细完全一致（6 文件 / 11 条命中）。
- 全量复扫：0 个 API key / token / 口令，0 处个人绝对路径，0 个云端 `base_url` 或内部域名；仅保留本机回环地址默认值。

---

## [v0.1.1] - 2026-11-23

### 二进制版本

- `MaskAudit.zip`：主程序，包含本地 HTTP 服务、批量检查引擎、网页界面、默认规则和 Excel 报告。
- `MaskAudit-AI.zip`：可选 AI 插件，包含 Ollama 兼容接口、llama.cpp 推理运行时和 Qwen3-1.7B 量化模型。
- 主要能力：学院申报资料遮掩检查、盲审合规提示、压缩包与嵌套压缩包准入、批注 / 修订 / 隐藏文字检查、校名与学院标识检查、指导教师与学生信息检查、图片 OCR 与人脸检测、Excel 明细与汇总报告。

### 源码首次公开（2026-12-06 补录）

- 源码首次进入 `main` 分支，公开内容包括 `MaskAudit-Portable/app`、`setup`、入口脚本、默认规则、YuNet 模型，以及 `MaskAudit-AI-Plugin` 的接口与安装脚本。
- 许可证从「未声明」调整为 **GNU Affero General Public License v3.0（AGPL-3.0）**。原因是便携包使用 PyMuPDF（AGPL-3.0 / Artifex 商业许可双授权），本项目不购买商业许可，也不替换 PDF 引擎，因此整体按 AGPL-3.0 分发。
- 第三方组件、模型和推理引擎的许可证单独记录在 `THIRD-PARTY-NOTICES.md`。

### 个人绝对路径脱敏

| 文件 | 处理前 | 处理方式 |
| :--- | :--- | :--- |
| `MaskAudit-Portable/app/run_check.py` | 硬编码个人工作区、桌面项目、配置文件和缓存目录 | 根目录改用 `MASK_AUDIT_ROOT`，配置改用 `MASK_AUDIT_CONFIG`，依赖改用 `MASK_AUDIT_LIBS`；模型默认值改为 `..\models\yunet.onnx`；调用 `pipeline.py` 时传递环境变量 |
| `MaskAudit-Portable/app/verify_college.py` | 硬编码个人工作区、配置和模型路径 | 同上，全部改为环境变量或相对路径 |
| `MaskAudit-Portable/app/prior_college.py` | 硬编码个人工作区、配置和模型路径 | 同上，全部改为环境变量或相对路径 |
| `MaskAudit-Portable/app/generate_report_college.py` | 硬编码个人报告输出目录 | 根目录改用 `MASK_AUDIT_ROOT` / 脚本所在目录；输出目录改用 `MASK_AUDIT_OUT` |
| `MaskAudit-Portable/app/server.py` | 硬编码私有脚本目录、工作目录和依赖目录 | 删除私有目录候选；自动探测 `app/../pylibs`；支持 `MASK_AUDIT_ROOT`、`MASK_AUDIT_CONFIG`、`MASK_AUDIT_LIBS`、`MASK_AUDIT_WORK`；字体回退到系统自带中文字体 |
| `MaskAudit-Portable/app/smoke_test.py` | 引用个人工作区 | 改为临时目录合成样例；自动探测 `pylibs`；不依赖固定盘符 |
| `MaskAudit-Portable/app/test_api.py` | 默认指向个人桌面样例目录 | 删除默认值，样例路径改为必填参数 |
| `MaskAudit-Portable/app/rules.json` | 模型路径为个人缓存目录绝对路径 | 改为相对路径 `..\models\yunet.onnx`；`ollama_url` 仅保留本机回环地址 |

同时删除了包含个人目录的 `diagnose_result (2).json`、运行日志、测试输出和缓存文件。

### 校验结果

- `smoke_test.py`：9/9 通过，覆盖校名命中、指导教师姓名、人名核查、负责人比对、缓存复用、复核脚本和 Excel 结论措辞。
- 实际启动本地服务并跑通完整检查：6 个合成样例文件，任务状态 `done 100%`，生成 Excel、`明细.json` 和 `明细_核验.json`。
- 同一份 6 文件样例在脱敏前后运行：检查明细完全一致（6 文件 / 11 条命中）。
- Python 语法：`py_compile` 9/9 通过；PowerShell 语法：7 个脚本全部解析通过。
- 全量复扫：0 个 API key / token / secret / 私钥，0 处 Windows 用户目录个人路径，0 处个人工作区固定路径，0 个云端 `base_url` 或内部域名；仅保留 `127.0.0.1:8765/11434/11499/11500` 本机回环默认值。
- GitHub 许可证识别：AGPL-3.0。

### 未纳入版本控制

- `MaskAudit-Portable/runtime/`：Python 运行时。
- `MaskAudit-Portable/pylibs/`：第三方 Python 依赖。
- `MaskAudit-AI-Plugin/ai/models/*.gguf`：Qwen3 量化模型。
- `MaskAudit-AI-Plugin/ai/llama/*.dll`、`*.exe`：llama.cpp 二进制。
- `teachers.txt`、`members.json`：真实教师名单和运行时生成的人名表。
- `reports/`、`uploads/`、`data/accepted.json`：报告、上传材料和本机接收状态。
- `run.log`、`run_gl.log`、`prior_gl.log`、`diagnose_result*.json`、`__pycache__/`、`*.pyc`：日志、诊断输出和缓存。
- 本地 zip 安装包和发布产物。

### 已知问题

- `v0.1.1` 二进制安装包在源码脱敏前打包，包内 `app/rules.json`、`app/run_check.py` 等文件仍可见历史个人绝对路径。本次按计划保留 `v0.1.1` 资产，不修改、不重打包；源码已修复，但二进制未重新构建。
- AI 插件体积约 1.03 GiB，首次加载模型较慢，建议预留足够磁盘空间。
- PyMuPDF 为 AGPL-3.0 / 商业双授权；如需在非 AGPL 条款下分发，需要自行取得 Artifex 商业许可或替换 PDF 引擎。
- 程序未购买代码签名证书，Windows SmartScreen 可能提示「已保护你的电脑」。
- 默认规则面向特定学院配置，其他学校使用前需要修改校名、学院和教师名单。
