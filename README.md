<div align="center">

# 羽析 YuXi

**羽毛球 AI 视频分析 · 简体中文版（基于 NitoMatch）**

给一段羽毛球视频，在本地分析球路、球速和击球动作，并生成中文教练建议、统计、3D 回放和中文 HUD 视频。

[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](LICENSE)
[![Based on NitoMatch](https://img.shields.io/badge/based%20on-NitoMatch%20a216411-2ea44f.svg)](https://github.com/nitocode/nitomatch)
[![Language](https://img.shields.io/badge/language-%E4%B8%AD%E6%96%87-orange.svg)](#中文汉化内容)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey.svg)](docs/install.md)

[快速开始](#快速开始) · [中文汉化内容](#中文汉化内容) · [汉化细节](LOCALIZATION.md) · [上游英文 README](README.upstream.md)

</div>

> **与上游的关系**：本项目是基于 [nitocode/nitomatch](https://github.com/nitocode/nitomatch) 的非官方简体中文汉化分支，基线为 2026-12-31 的 `main` 分支（提交 `a216411`）。按上游 [TRADEMARKS.md](TRADEMARKS.md) 对修改版的要求，本分支改用独立名称「羽析 YuXi」与独立图标，不代表上游官方；源代码继续遵循 **AGPL-3.0**，原项目版权、许可证及第三方声明均完整保留，详见 [LICENSE](LICENSE)、[TRADEMARKS.md](TRADEMARKS.md) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 它能做什么

羽析把一整段羽毛球视频变成可直接回看和复盘的分析结果，所有计算都在你自己的电脑上完成，视频不上传。

| 分析维度 | 能得到的输出 |
|---|---|
| **球路** | TrackNetV3 追踪羽毛球与每一拍；单机位重建 3D 飞行轨迹（含重力与空气阻力），给出出球速度、过网高度和落点（界内 / 界外 / 下网，被遮挡时也会推断）；按发球、回合、得分规则还原比分 |
| **球速** | 每次击球的出球速度估算、球员移动速度、跑动距离、热区与双打站位 |
| **击球动作** | 每位球员 17 个关键点姿态（YOLO11-pose 或 RF-DETR）、击球类型与球路方向、屈膝与步法，以及按单打 / 双打统计的击球分布 |
| **复盘与教练** | 每一分得失原因、按水平分级的训练建议、战术方案；每个结论可跳转到视频对应时刻 |
| **可视化** | 3D 回放（电视 / 边线 / 俯视视角，可逐帧、截图、录制）、可自定义的中文 HUD 视频（比分、球速、击球标签、回合横幅等） |
| **导出** | HUD 成片、统计与教练报告；也可导出统一的 `match.json`，或把任务导入另一台电脑继续分析 |

> 单目视频的球速、过网高度与落点由视觉和物理模型估算，不是雷达实测数据；发球和「推断击球」通常没有有效球速。

## 中文汉化内容

- **界面**：网页右上角语言按钮选择 `中文`，选择会被记住；浏览器语言为中文时默认显示中文。覆盖网站公共界面、羽毛球首页、演示、设置向导、HUD 设计器、任务结果页（视频、回合与比分、统计、教练建议、3D 回放、导出）等 814 条文案。
- **HUD 视频**：HUD 设计器语言可选「中文」；视频内嵌的回合、击球、比分、球种、得分原因等均有中文文案。
- **HUD 中文字体**：检测到中文时自动切换到系统微软雅黑（`msyhbd.ttc`），其他语言仍用 Bahnschrift，不会出现方块字。
- **教练与击球知识库**：`knowledge/coaching.zh.yaml`（289 条文案 + 21 条 HUD 提示）、`knowledge/shots.zh.yaml`（56 条击球 / 限定词文案 + 16 条 HUD 提示），运行时通过 `deep_merge` 与上游英文原文件合并；占位符与英文版逐条校验一致，原英文 / 法文 YAML 未改动。
- **命令行**：`analyse.ps1` / `analyse.sh` 支持 `--lang zh`，一次产出中文 HUD 视频和中文教练报告。
- **已验证流程**：使用 97 秒、1280×720 的羽毛球样例视频，在 RTX 3060 12GB 环境完成中文分析（3 回合、8 次击球），中文界面、HUD 视频、教练建议、统计与导出均实测通过。

**尚未汉化**：安装文档页、法律声明页，以及足球 / 网球 / 乒乓球 / 排球 / 守门员项目的界面回退显示英文；HUD 视频的语言在渲染时固定，切换界面语言不会自动重绘旧视频。完整改动清单与技术细节见 [LOCALIZATION.md](LOCALIZATION.md)。

## 快速开始

环境要求：Python 3.12、Node.js 20+、ffmpeg、Git；推荐 16GB 内存，有 NVIDIA / AMD / Intel Arc / Apple Silicon 显卡会明显更快。首次安装需要联网下载依赖与模型权重（约 5GB 磁盘），详见上游 [安装文档](docs/install.md)（英文）。

### Windows（推荐）

```powershell
git clone https://github.com/SuQingLan/yuxi-badminton-ai.git
cd yuxi-badminton-ai
.\setup.ps1
.\start.ps1
```

### Linux / macOS

```bash
git clone https://github.com/SuQingLan/yuxi-badminton-ai.git
cd yuxi-badminton-ai
./setup.sh
./start.sh
```

启动后打开 <http://localhost:5173>。首次进入如果显示英文，点击右上角语言按钮切换到「中文」；随后选择「羽毛球」→ 上传视频 → 按提示依次点击球场四角完成机位标定 → 确认球员 → 选择 HUD → 开始分析。

没有专业相机时，建议使用**固定机位、全场四条边线都入镜、1080p / 60fps** 的视频，分析效果会明显好于手持拍摄或裁切过的画面。

### 命令行分析

```powershell
# Windows
.\analyse.ps1 C:\videos\match.mp4 --lang zh --library
```

```bash
# Linux / macOS
./analyse.sh ~/videos/match.mp4 --lang zh --library
```

`--library` 会把结果放进数据目录；去掉则写在视频旁的 `<视频名>-nitomatch` 文件夹。加 `--help` 可查看机位角点、初始时间、单双打模式等全部参数。

### 长视频分段分析（1080p / 100fps / 30 秒）

针对 4K、高帧率或较长的视频，网页设置向导最后一步「分析」里新增了 **「长视频分段分析」** 按钮：

1. 先把所选区间转码为 1080p、100fps（CPU 转码，分段点强制关键帧）。
2. 按 30 秒切段（最后不足 5 秒的尾巴会并入上一段），逐段作为内部任务上传，逐段完成球员检测、姿态估计和 TrackNetV3 球追踪；每段不单独渲染 HUD。
3. 全部分段完成后，自动把各段检测、球轨迹、镜头扫描和声音缓存拼回整条时间线，统一重建整场跟踪、计分和教练报告，再渲染**一条完整的合并 HUD 视频**与统一统计。
4. 批次页面实时显示阶段进度和每一段状态，可取消或删除；完成后可在线回放并下载合并视频、统计 JSON 和 `match.json`。首页的「分段分析任务」可以回到历史批次。

适合一次解码整段 4K 视频会把 CPU 占满的场景；中间等长视频转码和最终 HUD 渲染主要占 CPU，逐段模型推理走 GPU。注意：任意 30 秒边界可能切断跨段回合，边界附近球路、击球或比分可能有少量偏差；合并重建按固定机位处理。

## 数据与隐私

- 视频、关键帧和分析结果都保存在本机 `data/` 目录（可用 `NITOMATCH_DATA_DIR` 或 `.\setup.ps1 -DataDir <目录>` 改到其他磁盘）。
- 只有安装与首次分析下载模型时需要联网；分析过程不上传视频。
- 模型权重不随仓库分发，由安装脚本下载，体积较大，因此本仓库只包含源代码、知识库和前端资源。

## 许可证与致谢

- 本项目与上游 NitoMatch 均采用 **AGPL-3.0**；人体姿态模型 Ultralytics YOLO 同样为 AGPL-3.0。个人本地使用没有问题；对外提供服务或分发修改版前请确认 AGPL 义务。
- 原项目：**NitoMatch** — <https://github.com/nitocode/nitomatch>，Copyright © NitoMatch contributors。
- 本分支仅新增简体中文语言包、中文知识库覆盖层、HUD 中文字体回退、独立品牌名称与图标，以及本说明文档；其余功能与设计均归功于上游作者与贡献者。
- 完整历史、各运动项目说明、架构与贡献指南请阅读 [README.upstream.md](README.upstream.md) 及 `docs/` 目录。
