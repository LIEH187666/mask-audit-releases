# 第三方组件与许可证声明

本仓库包含 MaskAudit 的源码，并通过 Release 分发 Windows 便携包。便携包内置 Python 运行时、第三方 Python 包、OCR/人脸模型与可选的本地推理引擎。下列组件仍归其各自作者所有，按各自许可证授权。

## 1. 本项目许可证

本项目源码按 **GNU Affero General Public License v3.0（AGPL-3.0）** 发布，见 [LICENSE](LICENSE)。

选择 AGPL-3.0 的直接原因是便携包使用了 **PyMuPDF**。PyMuPDF 采用 AGPL-3.0 或 Artifex 商业许可双授权；本项目不购买商业许可，因此整体按 AGPL-3.0 分发。若你需要非 AGPL 的分发方式，需要自行取得 Artifex 商业许可，或替换 PDF 引擎。

## 2. Python 运行时

| 组件 | 版本 | 许可证 |
| :--- | :--- | :--- |
| Python | 3.12.10 | PSF-2.0 |

完整文本见便携包内 `runtime/LICENSE.txt`。

## 3. Python 依赖

版本取自便携包 `pylibs/*.dist-info`，许可证取自各包的 `METADATA` / `License-Expression`。

| 组件 | 版本 | 许可证 |
| :--- | :--- | :--- |
| PyMuPDF（`pymupdf` / `fitz`） | 2.1 | AGPL-3.0 或 Artifex 商业许可 |
| pymupdf4llm | 2.1 | AGPL-3.0（PyMuPDF 项目） |
| pymupdf_layout | 2.1 | AGPL-3.0（PyMuPDF 项目） |
| py7zr | 1.1.4 | LGPL-2.1-or-later |
| inflate64 | 1.0.4 | LGPL-2.1-or-later |
| multivolumefile | 0.2.3 | LGPL-2.1-or-later |
| pybcj | 1.0.8 | LGPL-2.1-or-later |
| pyppmd | 1.3.1 | LGPL-2.1-or-later |
| rapidocr_onnxruntime | 1.4.4 | Apache-2.0 |
| onnxruntime | 1.32.0 | MIT |
| opencv-python | 4.10.0.84 / 5.1.0.95 | Apache-2.0 |
| Pillow | 13.0.0 | MIT-CMU（HPND） |
| openpyxl | 3.1.5 | MIT |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| shapely | 2.2.0 | BSD-3-Clause |
| PyYAML | 6.0.3 | MIT |
| pycryptodomex | 3.24.2 | BSD / Public Domain |
| colorama | 0.4.6 | BSD-3-Clause |
| backports.zstd | 1.8.0 | PSF-2.0 |
| brotli | 1.2.1 | MIT |
| et_xmlfile | 2.0.0 | MIT |
| flatbuffers | 25.12.19 | Apache-2.0 |
| networkx | 3.7 | BSD-3-Clause |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| protobuf | 7.36.2 | BSD-3-Clause |
| psutil | 7.2.2 | BSD-3-Clause |
| pyclipper | 1.4.0 | MIT |
| six | 1.17.0 | MIT |
| tabulate | 0.10.0 | MIT |
| tqdm | 4.70.1 | MPL-2.0 AND MIT |

各包的完整许可证文本随便携包分发，位于 `pylibs/<包名>-<版本>.dist-info/licenses/` 或对应 `LICENSE` 文件；源码依赖也可在上游 PyPI 项目页查看。

## 4. 模型

| 组件 | 版本/文件 | 许可证 |
| :--- | :--- | :--- |
| YuNet 人脸检测模型 | `face_detection_yunet_2023mar.onnx`（OpenCV Zoo） | MIT |
| Qwen3-1.7B | `Qwen3-1.7B-Q4_K_M.gguf` | Apache-2.0 |

YuNet 来自 [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)，模型目录声明为 MIT。Qwen3-1.7B 的许可证文本见 `MaskAudit-AI-Plugin/ai/models/LICENSE-Qwen3.txt`。

## 5. 本地推理引擎

| 组件 | 版本 | 许可证 |
| :--- | :--- | :--- |
| llama.cpp（Windows CPU x64） | b12646 | MIT |
| LLVM OpenMP | 随 llama.cpp 发行 | Apache-2.0 WITH LLVM-exception |

许可证文本见 `MaskAudit-AI-Plugin/ai/llama/LICENSE-llama.cpp.txt` 与 `LICENSE-LLVM-OpenMP`。

## 6. 分发说明

- 源码仓库不包含 `runtime/`、`pylibs/`、`.gguf` 模型和 llama.cpp 二进制；这些通过 Release 资产或本地构建提供。
- 便携包内的第三方组件仍受其各自许可证约束；AGPL-3.0 不会改变这些组件原有的许可证。
- 本声明按“现状”提供，不构成法律意见。分发前请自行复核上游许可证是否有版本更新。
