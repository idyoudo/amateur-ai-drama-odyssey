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
