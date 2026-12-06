# 更新日志

本文件记录 MaskAudit 的版本变更。安装包与源码共用版本号；`v0.1.3` 起重新打包二进制，基础版与 AI 插件均以 `v0.1.3` 资产提供。

## 版本对照

| 版本 | 类型 | 安装包 | 说明 |
| :--- | :--- | :--- | :--- |
| v0.1.3 | 二进制 + 源码发布（Latest） | `MaskAudit.zip`、`MaskAudit-AI.zip` | AI 状态与增强开关、AI 判定标记与统计、人工复核持久化 |
| v0.1.2 | 源码 / 文档发布 | 无 | 首次公开源码与 AGPL-3.0 |
| v0.1.1 | 历史版本 | 已下架（旧包含构建机路径） | 仅保留发布记录 |

---

## [v0.1.3] - 2026-12-06

### 新增

- 界面常驻 AI 状态胶囊：未安装 / 已安装未启动 / 运行中，主界面即可判断插件状态。
- “AI 增强”开关组：AI 增强总开关、语义判定、规则包生成、OCR 兜底；未安装时置灰并提示，安装后可单独开关。
- 检查结果新增“AI判定”列，标出模型判定（表头 / 命中）与 OCR 识别；新增“只看 AI 判定”筛选。
- 汇总、任务信息与 Excel / JSON 报告统计 AI 判定条数；同一材料装与不装 AI 的差异可直接看出。
- “标记已复核”持久化：重开界面仍在，记录复核时间，支持取消复核，并写入 Excel（人工复核 / 复核批注）与报告目录下的人工复核.json。
- 网页端新增“AI 插件”页：展示安装状态、版本、模型、运行状态与安装详情。
- 一键安装流程：下载安装包 → SHA256 校验 → 解压到程序目录 → 调用现有 `setup/install_ai.ps1` → 启动本地模型 → 刷新状态。
- 下载支持 HTTP Range 断点续传；网络中断后再次点击“继续下载并安装”会从 `.part` 文件已有位置继续。
- 下载源可配置，默认使用 GitHub Release，并提供备用镜像；失败按配置重试。
- 校验不通过时删除临时文件并返回明确错误，界面提供“重新下载”。
- 已安装状态下支持启动、停止与卸载；卸载会删除 `ai` 目录、启动入口与下载缓存，并恢复安装前的规则配置。
- 安装、启动、停止与卸载均在用户可写目录内执行，不需要管理员权限。
- 未引入新的第三方依赖，仅使用 Python 标准库与现有 PowerShell 脚本。

### 修复

- 修复部分场景下“标记已复核”看似无效的问题：复核状态与报告目录、Excel 行号对齐，重新打开历史报告后正确回显。
- 修复 AI 增强开关未参与检查逻辑的问题：语义判定与 OCR 兜底开关现在会实际控制本地模型调用。

### 打包与隐私

- 使用中性构建目录 `C:\build\MaskAudit` 重新打包，避免 `.pyc` 的 `co_filename` 写回工作区路径。
- 打包前删除所有 `__pycache__` 与 `.pyc`，并剔除 `pylibs/bin/f2py.exe`、`numpy-config.exe`。
- 清理 numpy 构建元数据与第三方示例中的构建机绝对路径；两个 zip 解包复扫 `Users\AAA`、`本地ai`、`青创`、盘符绝对路径、`.pyc`、`#!C:\Users\` 均为 0。
- 下架 `v0.1.1` 的两个旧 zip 资产，避免继续下载带个人路径的安装包。

### 文档

- README 调整为正式、客观的项目说明，补充基础版与 AI 插件的功能对照。
- 明确 AI 插件为可选组件；未安装、下载失败或模型停止时，基础规则检查可独立运行。
- 更新版本对照、下载说明、SHA256、网页端安装流程与 `ai_plugin` 配置示例。

### 验证

- 基础版与 AI 插件两个 zip 均在解包后实际启动、执行检查任务。
- 一键安装 AI 插件实测：本地安装包 → SHA256 校验 → 解压 → `install_ai.ps1` → 本地模型启动，状态转为“运行中”。
- AI 参与检查：同一份合成申报书，未装 AI 时表头判定为规则兜底（`by: rule`），安装后为本地模型判定（`by: llm`），界面 AI 胶囊、AI判定列与汇总统计同步变化。
- 人工复核：标记后刷新页面仍保留，显示复核时间；取消复核后状态与 Excel 同步恢复。
- 隐私扫描：`MaskAudit.zip` 3,754 个条目、`MaskAudit-AI.zip` 无命中；`.pyc` 与 `__pycache__` 为 0，个人路径与构建机绝对路径命中为 0。

---

## [v0.1.2] - 2026-12-06

### 本次更新

- 将 MaskAudit 源代码正式发布到本仓库 `main` 分支，仓库从 release-only 调整为「源码 + Release 资产」。
- 新增本 `CHANGELOG.md`，按版本记录源码公开、许可证、可移植性调整和验证结果。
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
- 同一份 6 文件合成样例，调整前后检查明细完全一致（6 文件 / 11 条命中）。
- 全量复扫：0 个 API key / token / 口令，0 个云端 `base_url` 或内部域名；仅保留本机回环地址默认值。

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

### 源码可移植性调整

| 文件 | 处理前 | 处理方式 |
| :--- | :--- | :--- |
| `MaskAudit-Portable/app/run_check.py` | 目录、配置文件和缓存路径写死在脚本中 | 根目录改用 `MASK_AUDIT_ROOT`，配置改用 `MASK_AUDIT_CONFIG`，依赖改用 `MASK_AUDIT_LIBS`；模型默认值改为 `..\models\yunet.onnx`；调用 `pipeline.py` 时传递环境变量 |
| `MaskAudit-Portable/app/verify_college.py` | 配置和模型路径写死在脚本中 | 同上，全部改为环境变量或相对路径 |
| `MaskAudit-Portable/app/prior_college.py` | 配置和模型路径写死在脚本中 | 同上，全部改为环境变量或相对路径 |
| `MaskAudit-Portable/app/generate_report_college.py` | 报告输出目录写死在脚本中 | 根目录改用 `MASK_AUDIT_ROOT` / 脚本所在目录；输出目录改用 `MASK_AUDIT_OUT` |
| `MaskAudit-Portable/app/server.py` | 脚本目录、工作目录和依赖目录写死在脚本中 | 删除固定目录候选；自动探测 `app/../pylibs`；支持 `MASK_AUDIT_ROOT`、`MASK_AUDIT_CONFIG`、`MASK_AUDIT_LIBS`、`MASK_AUDIT_WORK`；字体回退到系统自带中文字体 |
| `MaskAudit-Portable/app/smoke_test.py` | 引用固定目录 | 改为临时目录合成样例；自动探测 `pylibs`；不依赖固定盘符 |
| `MaskAudit-Portable/app/test_api.py` | 默认指向固定样例目录 | 删除默认值，样例路径改为必填参数 |
| `MaskAudit-Portable/app/rules.json` | 模型路径为绝对路径 | 改为相对路径 `..\models\yunet.onnx`；`ollama_url` 仅保留本机回环地址 |

同时删除了包含固定路径的 `diagnose_result (2).json`、运行日志、测试输出和缓存文件。

### 校验结果

- `smoke_test.py`：9/9 通过，覆盖校名命中、指导教师姓名、人名核查、负责人比对、缓存复用、复核脚本和 Excel 结论措辞。
- 实际启动本地服务并跑通完整检查：6 个合成样例文件，任务状态 `done 100%`，生成 Excel、`明细.json` 和 `明细_核验.json`。
- 同一份 6 文件样例在调整前后运行：检查明细完全一致（6 文件 / 11 条命中）。
- Python 语法：`py_compile` 9/9 通过；PowerShell 语法：7 个脚本全部解析通过。
- 全量复扫：0 个 API key / token / secret / 私钥，0 个云端 `base_url` 或内部域名；仅保留 `127.0.0.1:8765/11434/11499/11500` 本机回环默认值。
- GitHub 许可证识别：AGPL-3.0。

### 未纳入版本控制

- `MaskAudit-Portable/runtime/`：Python 运行时。
- `MaskAudit-Portable/pylibs/`：第三方 Python 依赖。
- `MaskAudit-AI-Plugin/ai/models/*.gguf`：Qwen3 量化模型。
- `MaskAudit-AI-Plugin/ai/llama/*.dll`、`*.exe`：llama.cpp 二进制。
- `teachers.txt`、`members.json`：本地名单和运行时生成的人名表。
- `reports/`、`uploads/`、`data/accepted.json`：报告、上传材料和本机接收状态。
- `run.log`、`run_gl.log`、`prior_gl.log`、`diagnose_result*.json`、`__pycache__/`、`*.pyc`：日志、诊断输出和缓存。
- 本地 zip 安装包和发布产物。

### 已知问题

- `v0.1.1` 为早期构建版本，建议使用最新发布版本。本次按计划保留 `v0.1.1` 资产，不修改、不重打包；源码已更新，二进制未重新构建。
- AI 插件体积约 1.03 GiB，首次加载模型较慢，建议预留足够磁盘空间。
- PyMuPDF 为 AGPL-3.0 / 商业双授权；如需在非 AGPL 条款下分发，需要自行取得 Artifex 商业许可或替换 PDF 引擎。
- 程序未购买代码签名证书，Windows SmartScreen 可能提示「已保护你的电脑」。
- 默认规则面向特定学院配置，其他学校使用前需要修改校名、学院和教师名单。
