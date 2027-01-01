# 汉化说明（LOCALIZATION）

本文件记录「羽析 YuXi」相对上游 [nitocode/nitomatch](https://github.com/nitocode/nitomatch) 的改动，便于审阅、合并上游更新或再次分发时核对。

## 基线

- 上游：`https://github.com/nitocode/nitomatch`
- 基线提交：`a216411f3daaee13646ffd2b879ebb9606becd38`（`main`，2026-12-31，提交信息 `feat(table-tennis): measure footwork from cached poses and suggest drills (#145)`）
- 许可证：AGPL-3.0，原 `LICENSE`、`NOTICE` 类声明与 `TRADEMARKS.md`、`THIRD_PARTY_NOTICES.md` 均保留
- 本分支是对上游的修改版，不是官方发行版

## 品牌调整

上游 `TRADEMARKS.md` 允许说明「based on NitoMatch / a fork of NitoMatch」，但要求修改版与分支不得继续使用 `NitoMatch` 或易混淆名称及其官方 Logo。因此本分支做了最小化的品牌替换：

| 位置 | 上游 | 本分支 |
|---|---|---|
| 仓库 / 产品名称 | NitoMatch | 羽析 YuXi（仓库 `SuQingLan/yuxi-badminton-ai`） |
| 页头品牌与图标 | `NITOMATCH` + 折线 N 标志 | `羽析AI` + 原创羽毛球轮廓标志（`frontend/public/favicon.svg`） |
| 页面标题 / 元信息 | NitoMatch Beta | 羽析 YuXi · 羽毛球 AI 视频分析（简体中文版） |
| 页脚 | © NitoMatch | © 羽析 YuXi · 基于 NitoMatch（附上游仓库链接） |
| 应用内仓库链接 | 上游仓库 | 本分支仓库；同时中文文案里的软件名统一为「羽析」，保留「基于 NitoMatch」署名 |

内部包名、环境变量（`NITOMATCH_*`）、数据目录名、Python 包名 `nitobad`、运行目录名 `nitomatch-*` 等为兼容性保持不变，不在用户界面展示；上游英文 / 法文文案和英文 README（另存为 `README.upstream.md`）保持原样，作为对原项目的署名与参考。

## 改动文件清单

相对上游 `a216411`，功能汉化共 19 个文件（16 个修改 + 3 个新增），另加品牌与文档文件。

### 前端

| 文件 | 改动 |
|---|---|
| `frontend/src/i18n/zh.ts` | **新增**。完整简体中文语言包，与 `en.ts` 同结构；排除其他运动项目与守门员后 814 个叶子节点全部有译文，无空值、无漏键，规则占位符数量匹配 |
| `frontend/src/i18n/index.ts` | `Lang` 增加 `'zh'`；语言列表与按钮标签 `中文`；浏览器语言为 `zh-*` 时默认中文；`<html lang>` 切为 `zh-CN` |
| `frontend/src/App.vue` | 接入语言按钮；品牌区改为「羽析AI」+ 新标志，Beta 徽标显示「中文版」 |
| `frontend/src/components/HudDesigner.vue` | HUD 语言下拉增加「中文」 |
| `frontend/src/components/JobResults.vue` | 任务结果页的中文标签、统计与导出入口适配 |
| `frontend/src/components/Replay3D.vue` | 3D 回放界面中文标签适配 |
| `frontend/src/lib/api.ts` | API 类型与语言字段支持 `zh`，兼容旧任务缺少中文数据时的回退 |
| `frontend/src/lib/hud.ts`、`frontend/src/lib/sim/hud.ts`、`frontend/src/lib/sim/replay.ts`、`frontend/src/lib/sim/stats.ts` | 前端 HUD / 回放 / 统计的类型、默认值与中文回退逻辑 |

### 后端

| 文件 | 改动 |
|---|---|
| `backend/nitobad/i18n.py` | 新增 `HUD_STRINGS["zh"]`；中文知识库覆盖层加载（`coaching.zh.yaml` / `shots.zh.yaml` 通过 `deep_merge` 在运行时与上游原文件合并） |
| `backend/nitobad/coach.py` | `LANGS` 加入 `zh`；中文教练文本生成、数字格式中文特例 |
| `backend/nitobad/hud.py` | `TextRenderer` 检测到 CJK 字符（`ord(c) >= 0x2E80`）时自动改用系统中文字体，候选列表 `CJK_FONT_CANDIDATES` 优先 `C:/Windows/Fonts/msyhbd.ttc`（微软雅黑粗体），找不到时逐级回退；非中文仍用 Bahnschrift |
| `backend/nitobad/api.py` | 任务请求、配置与导出接口的语言选项支持 `zh` |
| `backend/nitobad/cli.py` | 命令行 `--lang zh` 支持 |
| `backend/nitobad/hud_preview.py` | HUD 预览的语言选项支持 `zh` |

### 知识库（新增，运行时覆盖层）

| 文件 | 内容 |
|---|---|
| `knowledge/coaching.zh.yaml` | 289 条中文教练文案 + 21 条 HUD 提示：按水平分级的建议、战术方案、每一分得失原因 |
| `knowledge/shots.zh.yaml` | 56 条击球 / 限定词 / 结果中文文案 + 16 条 HUD 提示 |

两份覆盖层只包含中文条目，不修改上游 `coaching*.yaml` / `shots*.yaml`；加载时逐层合并，英文和法文路径不受影响。若上游新增文案而中文覆盖层缺少对应键，界面与 HUD 会回退到英文，不会报错。

### 品牌与文档（相对上游新增或修改）

- `frontend/index.html`：中文标题与描述，`lang="zh-CN"`
- `frontend/public/favicon.svg`：原创羽毛球图标
- `frontend/src/lib/site.ts`：`REPO_URL` 指向本分支
- `frontend/src/components/SiteFooter.vue`：页脚品牌与基于 NitoMatch 的署名
- `frontend/src/App.vue`：页头品牌与图标（见上）
- `frontend/src/i18n/zh.ts`：中文界面里的软件名统一为「羽析」
- `README.md`：中文主说明；原 `README.md` 保留为 `README.upstream.md`
- `LOCALIZATION.md`：本文件

## 验证记录

- **前端构建**：在发布副本中运行 `npm run build`（`vue-tsc --noEmit && vite build`）通过，仅有上游原有的 `INEFFECTIVE_DYNAMIC_IMPORT` 警告。
- **后端测试**：在发布副本中运行上游 `pytest` 的 HUD、战术、击球、导出、命令行、计分、回放共 7 组测试，**64 项全部通过**（Windows 下需把 `--basetemp` 设为纯英文路径，否则个别截图断言会受 OpenCV 不支持中文路径影响）。
- **语言包校验**：`zh.ts` 与 `en.ts` 结构对齐，814 个叶子全部有非空中文译文；规则占位符数量逐条一致。
- **真实视频实测**：97 秒、1280×720、29.97fps 羽毛球片段；Windows + Python 3.12 + Node + RTX 3060 12GB；`--mode singles --lang zh --library` 分析成功，用时约 97 秒，得到 3 回合、8 次击球、比分 1–2；中文 HUD 视频逐帧抽查文字渲染正常。
- **网页端实测**：中文界面、中 / 英文切换正常；任务结果页的 HUD 视频、回合与比分、统计、教练建议、3D 回放、导出标签页的中文显示正常，浏览器控制台无新增错误。

## 已知限制

1. 安装文档页（`/docs`）、法律声明页（`/legal`）以及其他运动项目（足球、守门员、网球、乒乓球、排球）暂无中文，界面回退显示英文。
2. HUD 视频内的文字在渲染时固定为所选语言，界面切换语言不会自动重绘已生成的视频，需要重新分析或重新渲染。
3. HUD 中文字体使用 Windows 系统自带的微软雅黑；在未安装该字体的 Linux / macOS 上会尝试候选中文字体，若系统没有任何 CJK 字体，中文会显示异常，建议安装 Noto Sans CJK 等字体后重新渲染。
4. 单目视频的球速、过网高度和落点均为模型估算值，不等同于雷达 / Hawk-Eye 测量；发球与「推断击球」通常没有有效球速。
5. 上游仍在活跃更新，合并新版本时请重点复核 `i18n.py`（`deep_merge` 与语言列表）、`coach.py`（`LANGS`）、`hud.py`（字体回退）以及前端 i18n 类型定义处的冲突。
