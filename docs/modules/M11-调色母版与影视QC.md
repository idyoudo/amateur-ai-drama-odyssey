# M11 · 调色母版与影视QC —— 模块开发总入口

> 本文件是本模块的**开发总入口**（模块级文档，强规则三）。开发前必读本文件，
> 开工在 [§2 任务登记](#2-任务登记) 新增/更新一行（编号 `M#-TNN`），完成在 [§4 变更记录](#4-变更记录) 回写。
> 规则全文见 [AGENTS.md](../../AGENTS.md) 与 [.agents/rules/module-dev-record.md](../../.agents/rules/module-dev-record.md)。

**更新日期**：2026-10-11

## 1. 现行状态速览

| 项 | 值 |
|----|----|
| 代码包 | `film/master` |
| 功能点 | 33 条未实现 |
| 当前阶段 | 第 2 批（被前置项阻塞） |
| 关键设计 | [architecture](../architecture.md) |
| 关键事实 | ACES/IDT、母版编码、QC 清单、TC |

## 2. 任务登记（开工即登记，完成即回写）

| 编号 | 任务 | 状态 | 日期 | 主文档/计划 | 说明 |
|------|------|------|------|-------------|------|
| M11-T01 | W2-4 调色母版 QC | 进行中 | 2026-10-11 | [P1-实施计划](../plans/P1-实施计划.md) | M11.1~M11.7；ACES/IDT+母版+QC+TC（⚠ ffmpeg/ProRes 工具链、IDT 实测） |
| M11-T02 | 真实 `ffprobe`/`ebur128` 实测 QC 报告（彻底移除静态写死 pass） | 已完成 | 2026-12-08 | [P1-实施计划](../plans/P1-实施计划.md) | `GET /api/dramas/{id}/qc-report` v2.0 改为对已合成 MP4 真实执行 `ffprobe` + `ffmpeg ebur128` 与 DB 镜头/配音覆盖率检查，硬件 ΔE/PSE 及无成片项诚实标注 `not_verified`（不冒充通过），前端 `renderQC` 同步支持「未测」标签 |
| M11-T03 | P0 工程硬伤根治（E6）：Tier-1 确定性媒体质检包 `film/qc/clip_qc.py` 与消除全部伪造评分/假通过 | 已完成 | 2026-12-08 | [工程硬伤多路调研与选举决议](../plans/AADO-工程硬伤多路调研与选举决议.md) | 新增 `film/qc/clip_qc.py`（关键帧画幅/黑图/纯色/清晰度检测与暗调悬疑防误杀、对白人声频带校验、ASS 40ms 零重叠审计、视频黑帧/冻帧/音轨检测）；接入 `batch_shots`/`refresh_shot_video`/`gen_candidates`/`compose`；彻底清除 `apps/api/main.py` 全部 `randint` 假分数与 `qc-report` 第 8 项硬编码 pass |
| M11-T04 | 四道自动化影视验收门禁与 12 条硬指标黑盒审片引擎（`vlm_judge` + `release_gate`） | 已完成 | 2026-12-08 | [工程硬伤多路调研与选举决议](../plans/AADO-工程硬伤多路调研与选举决议.md) | 新增 `film/qc/vlm_judge.py`（复用现有多模态 `qwen4-max` 执行 S1-S3 母图/K2-K5 关键帧三联图/M4 全集拼图审片与自动返工）与 `film/qc/release_gate.py`（K1 0费用色温漂移 + M1-M3 磁盘成片「有声必有字」像素/同步/响度黑盒验收），接入 `generate_location_anchors`/`batch_shots`/`compose`/`qc-report` 并新增 `POST .../release-gate` 与 `tools/verify_release_gate.py` |
| M11-T05 | V4.0 Wave 1A 跨模型同场 CIE-Lab 校色/颗粒与 Fail-Closed 门禁全盲区封堵 | 已完成 | 2026-12-10 | [P1-实施计划](../plans/P1-实施计划.md) | 新增 `film/timeline/color_match.py`（CIE-Lab 同场校色与胶片颗粒）；封堵 M1 白衣假通过、收紧 R5 `CER≤0.28/recall≥0.72`、新增视频级 K1/运动能量 R6/死寂空窗 R7、VLM 改 ≤6 镜/批高清全覆盖（消 12 镜盲区）、`auto_produce` 遇 `BLOCK` 强置 `blocked` |
| M11-T06 | V4.0 Wave 2 Pairwise VLM Best-of-2 审片择优 + 动作/道具对照与关键帧 Fail-Closed 闸门 | 已完成 | 2026-12-10 | [P1-实施计划](../plans/P1-实施计划.md) | `film/qc/vlm_judge.py` 升级 `judge_keyframe_continuity` 读取 `action` 与 `REF:P` 道具图，新增 `judge_keyframe_pairwise` 语义二选一替代拉普拉斯盲选；`batch_shots` 二次 VLM 仍 fail 强制标 `质检拦截` 绝不静默放行 |

## 3. 专题文档索引

| 文档 | 内容 |
|------|------|
| [P1-实施计划](../plans/P1-实施计划.md) | W2-4 工单 |
| [architecture](../architecture.md) | M11→film/master 映射 |

## 4. 变更记录

| 日期 | 修订人 | 变更内容 |
|------|--------|----------|
| 2026-10-11 | Agent | 建立模块开发总入口；登记初始工单（强规则三落地） |
| 2026-10-11 | Agent | 契约层 slice 1 完成：`film/master` 色偏阈值（ΔE≤3/肤色≤2）/母版规格（ProRes/24-bit/48kHz/TC/头尾黑场）/字幕合规（5-7s/≤2行/≤23字）/平台拒收项/母版门禁（`tools/verify_master.py` 22/22）；进入 ACES/渲染/QC 工具接入 |
| 2026-12-08 | Agent | 完成 M11-T02：淘汰 `GET /api/dramas/{id}/qc-report` 的静态硬编码 pass，接入 `compose.probe_episode_qc`（`ffprobe` 分辨率/帧率/采样/编码 + `ffmpeg ebur128` 实测 LUFS/LRA/Peak）与 DB 真实镜头/配音覆盖统计，未测硬件项按治理铁律诚实标 `not_verified` |
| 2026-12-08 | Agent | 完成 M11-T03（5 人盲选 P0 工程硬伤 E6）：新建 `film/qc/clip_qc.py` 落地单镜关键帧/音频/ASS/视频 Tier-1 确定性质检（无 ffmpeg 时诚实标 `not_verified`，暗调悬疑夜景防误杀），彻底清除 `gen_candidates`/`produce` 中的 `randint` 假分并改为实测图像分/Mock `None`，修复 `qc-report` 第 8 项硬编码 pass 改为实测 ASS 审计与单镜 QC 汇总（`verify_engineering_p0.py` 41/41） |
| 2026-12-08 | Agent | 完成 M11-T04：建立四道自动化验收门禁与 12 条硬指标黑盒引擎（`film/qc/vlm_judge.py` + `film/qc/release_gate.py` + `tools/verify_release_gate.py`），在定景母图/关键帧生成阶段接入 VLM + CV 色温自动拦截返工，在成片合成阶段自动执行最终 MP4 像素级「有声必有字」(M1) 与视音漂移(M3) 黑盒验收并接入 `qc-report` 与 `POST .../release-gate` |
| 2026-12-08 | Agent | 线上首轮实盘闭环迭代：`qwen4-max` 默认开启 `enable_thinking` 会耗尽 `max_tokens` 导致 VLM JSON 截断，修复 `vlm_judge.py` 显式传 `enable_thinking=False` + `response_format=json_object` + `max_tokens>=1024`（附 400 降级兼容）并固化为 `verify_release_gate.py` 回归断言 |
| 2026-12-08 | Agent | 线上二轮闭环迭代：`vlm_judge.py` 兼容 JSON 数组回退解析并提升 `max_tokens=1800` + 精简理由长度防止截断；`run_episode_release_gate_api` 同步持久化 `release_gate` 供 `qc-report` 实时展示 M1 黑盒实测结果 |
| 2026-12-08 | Agent | VLM 门禁降本优化：`vlm_judge.py` 降视觉审片分辨率至 512–720px (JPEG q70)、压缩三联图/网格图与系统提示词并将单次 Token 压降 ~70%，返回真实 `usage` 接入账单记录；`batch_shots` 在 0 费用 K1 色温门禁已拦截时短路跳过冗余 VLM 调用 |
| 2026-12-10 | Agent | 完成 M11-T05（V4.0 Wave 1A）：新增 `film/timeline/color_match.py` 解决跨厂商切镜跳闪；加固 M1 抗白衣误过、收紧 R5 至 `CER≤0.28/recall≥0.72`、新增视频级 K1 与 R6 运动能量及 R7 死寂空窗检测、VLM M4/R3 改 6 镜/批高清全覆盖、并强制 `auto_produce` 在 `BLOCK` 时阻断交付（`tools/verify_v4_wave1a.py` 23/23） |
| 2026-12-10 | Agent | 完成 M11-T06（V4.0 Wave 2）：`vlm_judge.py` 新增 `judge_keyframe_pairwise` 对 `[REF:S, REF:C, REF:P, CAND_A, CAND_B]` 一次完成语义二选一与放行裁决，同步补齐单帧 `judge_keyframe_continuity` 对 `action` 与 `prop_img_path` 的核验；`batch_shots` 二次 VLM 失败严格落库 `status="质检拦截"` 并阻断入视频（`tools/verify_v4_wave1b_wave2.py` 21/21） |
