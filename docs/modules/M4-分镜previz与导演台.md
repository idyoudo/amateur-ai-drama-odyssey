# M4 · 分镜previz与导演台 —— 模块开发总入口

> 本文件是本模块的**开发总入口**（模块级文档，强规则三）。开发前必读本文件，
> 开工在 [§2 任务登记](#2-任务登记) 新增/更新一行（编号 `M#-TNN`），完成在 [§4 变更记录](#4-变更记录) 回写。
> 规则全文见 [AGENTS.md](../../AGENTS.md) 与 [.agents/rules/module-dev-record.md](../../.agents/rules/module-dev-record.md)。

**更新日期**：2026-12-11

## 1. 现行状态速览

| 项 | 值 |
|----|----|
| 代码包 | `film/contract` |
| 功能点 | 28 条未实现 |
| 当前阶段 | 第 1 批（切片 P1-A 已实现契约层） |
| 关键设计 | [P1-A 方案](../plans/P1-A-镜头契约与安全框预检-方案.md) |
| 关键事实 | 分镜表字段、单主运镜、dolly/zoom、越轴告警 |

## 2. 任务登记（开工即登记，完成即回写）

| 编号 | 任务 | 状态 | 日期 | 主文档/计划 | 说明 |
|------|------|------|------|-------------|------|
| M4-T01 | W1-4 分镜契约（续 P1-A） | 待开发 | 2026-10-11 | [P1-实施计划](../plans/P1-实施计划.md) | M4.1/M4.2/M4.4/M4.5~M4.7；animatic+三画幅预演，9:16 出框=0 |
| M4-T02 | 叙事驱动分镜提示词、参考槽位与口型省钱标记 | 已完成 | 2026-12-07 | [高观赏性短剧创作与人物设计手册](../guid/高观赏性短剧创作与人物设计手册.md) | `film/storyboard.py` 按「建立→冲突→反应」编排镜头，输出 `@角色` 参考槽位、场次动作提示词与 `lipsync_needed` 标记 |
| M4-T03 | AI 导演连续分镜引擎与同场三层视觉接力 | 已完成 | 2026-12-07 | [连续性生产架构与模块精简设计](../designs/AADO-连续性生产架构与模块精简设计.md) | 新增 `film/director_storyboard.py`、`POST .../director-storyboard`、多角色与状态机因果链、`batch_shots` 同场尾帧接力与 `refresh_shot_video` 自动抽尾帧 |
| M4-T04 | 黄金 3 秒硬切钩子、五情绪程序化光影脚本与断章特写 | 已完成 | 2026-12-07 | [四方评审与工业化升级决议](../plans/AADO-四方评审与工业化升级决议.md) | `director_storyboard.py` 落地 5 情绪色温/光位/面光脚本（遵守 M5.3-F06 体积介质锁与零 Q2 风格词冲突）、首镜黄金 3s 硬切+`impact_boom`、尾镜强特写+`cliff_sting` |
| M4-T05 | 分镜/预检门禁/三层视觉接力全链路可靠性加固 | 已完成 | 2026-12-08 | [P1-实施计划](../plans/P1-实施计划.md) | `director_storyboard` 兼容数组包裹 JSON、两阶段人名匹配、支持 6 轮对白与第 3 角色保留、`speaker` 置顶；`preflight_qc` 消除 Q1/Q2/Q7 误报并堵住 Q3/Q5/Q6 漏报；`batch_shots` 保全场景锚点与拒绝空图假成功；`sbBatch` 改为跨场并发、同场串行接力 |
| M4-T06 | 日间同场景光影恒定锁与多图锚点强绑定防分身防缩水 | 已完成 | 2026-12-08 | [P1-实施计划](../plans/P1-实施计划.md) | 根治宽阔河面变小水沟、跨场中午跳夕阳与双胞胎分身：`resolve_lighting_script` 对日间场景锁死 5400K 自然日光与太阳方向；`batch_shots` 改 `1080*1920` 真 9:16 尺寸、永远将空镜场景母图置顶图 1 并显式写入【图1/图2/图3强绑定】防角色克隆 |
| M4-T07 | P0 工程硬伤根治（E2/E3）：内/外景打光解耦、同地调色锁、道具与 180° 视线连续性及 JSON 容错 | 已完成 | 2026-12-08 | [工程硬伤多路调研与选举决议](../plans/AADO-工程硬伤多路调研与选举决议.md) | `director_storyboard.py` 区分内/外景打光避免室内注入晴朗日光、同 `(location_id, day_night)` 锁死 `grade_preset`、注入 `signature_prop`/`props_state`/`eyeline`、`max_tokens=3200` + 坏 JSON 自动 1 次重试；`preflight_qc` 修复 `photoreal` 桶与单字误匹配 |
| M4-T08 | V2.1 红果 `fast_hook` 导演节奏与无台词 ECU 道具极特写插入护栏 + 定景无牌匾字约束 | 已完成 | 2026-12-10 | [P1-实施计划](../plans/P1-实施计划.md) | `director_storyboard.py` 接通 `narrative_pacing` 与 `props`，`fast_hook` 压紧对白镜目标 ≤3600ms 并自动保底插入 ≥3 个 2s 静音 ECU 道具/物证极特写；`batch_locations` 严禁墙面牌匾文字防 S2 违规与跨镜乱字，新增 `/locations/recheck-qc` 刷新缓存 |
| M4-T09 | V4.0 Wave 1B 关系型 180° 轴线机位契约、默认 AI 导演分镜与显式 L-Cut 放行 | 已完成 | 2026-12-10 | [P1-实施计划](../plans/P1-实施计划.md) | `director_storyboard.py` 新增 `assign_scene_relational_blocking` 按角色身份锁定 `screen_side`/`eyeline`/`ots_fg`（废除 `bi % 2`）、短剧 `fast_hook`/`warm_engaging` 禁第 1 镜静默 WS、复活 OTS 并消灭「关键证物道具」占位；`rewrite_episode_script` 默认开启 `use_director_llm=True` 并透传 `narrative_pacing`/`props`；`preflight_qc` 仅放行显式 L-Cut 闭口听者 |
| M4-T10 | Wave 2 Visual Sub-Cut 快剪分镜、Plan-Before-Paint 藏嘴构图锁、跨场 3 路并发出图与导演翻页精修抽屉 | 已完成 | 2026-12-11 | [P1-实施计划](../plans/P1-实施计划.md) | `director_storyboard.py` 新增 `apply_visual_subcut` 自动拆长台词为「主说+听者 L-Cut 反应镜」压低 ASL；`pipeline_tiers.py`+`shots.py` 落地生图前藏嘴构图联动与跨场 3 路并发短事务落库；`media_storyboard.js` 升级连续翻页导演精修抽屉（`tools/verify_wave2_top_tier.py` 28/28） |
| M4-T11 | O3 低成本覆盖（上游无对白 Multi-Beat 合镜）与 O1 4K 2×2 宫格寻缝切片纯函数引擎 | 已完成 | 2026-12-11 | [开源顶流工程化-五角色选举决议](../plans/开源顶流工程化-五角色选举决议.md) | `director_storyboard.py` 新增 `bundle_silent_action_multibeat`（同场连续 2 个纯无对白动作短镜上游合镜，100% 保持 1 Shot = 1 Video Task）；新增 `film/storyboard_grid.py`（4K 硬门槛 + 非英雄白名单 + 确定性寻缝裁边 + 渗边检测 + 单格回退单镜，`verify_storyboard_grid.py` 10/10） |

## 3. 专题文档索引

| 文档 | 内容 |
|------|------|
| [P1-A 方案](../plans/P1-A-镜头契约与安全框预检-方案.md) | 切片 A 实现方案 |
| [P1-A 验证记录](../spec/P1-A-验证记录.md) | 契约层独立复测 |
| [P1-实施计划](../plans/P1-实施计划.md) | W1-4 工单 |
| [高观赏性短剧创作与人物设计手册](../guid/高观赏性短剧创作与人物设计手册.md) | 80/20 镜头分配与导演藏拙 5 招 |

## 4. 变更记录

| 日期 | 修订人 | 变更内容 |
|------|--------|----------|
| 2026-10-11 | Agent | 建立模块开发总入口；登记初始工单（强规则三落地） |
| 2026-10-16 | Agent | 分镜工作台：`film/storyboard.py` 从场次派生镜头表（1–3 镜/场，契约校验）+ `Shot` 模型 + API（生成/列表/批量生成）；前端镜头卡网格 + 批量选择面板 |
| 2026-12-07 | Agent | 完成 M4-T02：升级 `film/storyboard.py` 为叙事驱动景别/运镜编排，自动挂载 `@角色` 参考槽位、场次具体冲突文本与 `lipsync_needed` 标记 |
| 2026-12-07 | Agent | 落地导演单镜工作台：`PUT /api/shots/{id}`、`POST .../video` & `/video/refresh`、`POST .../voice`、`GET .../production-kit.zip`；前端分镜卡真图缩略图、弹窗直出视频/配音、生成台自动轮询与一键图生视频 |
| 2026-12-07 | Agent | 完成 M4-T03：落地 AI 导演连续分镜引擎（`film/director_storyboard.py`）替代机械取模与单角色硬限制；`batch_shots` 接入场景图+多角色净图+同场上一镜尾帧三层视觉接力；修复 `_apply_safety_prompt` 漏传角色圣经与 `gen_shot_voice` 按 `speaker` 精准取音色 |
| 2026-12-07 | Agent | 完成 M4-T04：落地 `LIGHTING_COLOR_SCRIPTS` 五情绪程序化光影脚本（M5.3-F06 体积介质条件锁，零 Q2 冲突），强制首镜黄金 3s 硬切开炸与尾镜强断章特写，修复前端 `runDirectorStoryboard` 确认弹窗 `[object Object]` 缺陷 |
| 2026-12-08 | Agent | 完成 M4-T05：深度审计修复 `director_storyboard.py`（数组 JSON 解包、两阶段精确人名匹配、6 轮对白与 3 角色保留、`lighting` 不截断）、`preflight_qc.py`（修复 Q1/Q2/Q7 误杀与 Q3/Q5/Q6 漏报）、`batch_shots`（拒绝空 URL 写 `mock/` 假成功 + 保全场景图 + 传 `size`）与前端 `sbBatch` 同场串行接力（`verify_pipeline_reliability.py` 26/26） |
| 2026-12-08 | Agent | 完成 M4-T06：根治场景一致性塌方——`resolve_lighting_script` 为日间连续场景锁死恒定 5400K 自然日光；`batch_shots` 与 `generate_location_anchors` 升级为 `1080*1920` 真 9:16 尺寸消除 `wan2.7-image-pro` 多图退化 1:1 方图被裁 44% 缺陷；空镜场景母图恒居图 1 并显式绑定图 1/图 2/图 3 杜绝双胞胎克隆分身 |
| 2026-12-08 | Agent | 完成 M4-T07（5 人盲选 P0 工程硬伤 E2/E3）：`director_storyboard.py` 修复室内日戏误注日光、落地同地调色锁与道具/180° 视线锚点、升级 `_llm_scene_shots` 至 `max_tokens=3200` + 1 次 JSON 纠错重试与标点归一语气匹配；`preflight_qc.py` 补全 `photoreal` 样式词并拦截单字误配（`verify_engineering_p0.py` 41/41） |
| 2026-12-08 | Agent | 线上实看闭环加固：`generate_location_anchors` 为水域/户外/室内定景母图强制广角大景深开阔构图（并附加狭窄水沟负向词），`director_storyboard.py` 第 1 场首镜统一使用 `WS` 全景建立空间避免人物裁边与窄景 |
| 2026-12-08 | Agent | 第一性原理根治“62% 哑巴空镜无字幕”：`director_storyboard.py` 同地点多场不再机械插入多余无台词 WS 与占位词「结果」CU，将对白与字幕覆盖率从 37% 提升至 ≥65% 并消除开场 8 秒静音空白 |
| 2026-12-10 | Agent | 完成 M4-T08：`director_storyboard.py` 接入 `narrative_pacing` 与 `props`，为红果 `fast_hook` 压紧单镜台词 ≤16 字/目标 ≤3600ms（治 R4 超 4.3s）并自动插入 ≥3 个 2s 静音 `ECU` 道具极特写（打破双人舞台感且自然派给 Kling 4.0）；定景提示词严禁墙面汉字牌匾，新增 `POST /api/dramas/{id}/locations/recheck-qc` 刷新 `anchor_qc` 缓存 |
| 2026-12-10 | Agent | V2.2 对标番茄漫剧 OTS 纵深与单口型根治：`director_storyboard.py` 对双人说话中近景强制过肩 `over_shoulder` 构图（前景虚化对手背影不露嘴、中景焦点与高光全给说话人正脸），从画面物理层根治双人并排导致视频模型张错嘴错位 |
| 2026-12-10 | Agent | 完成 M4-T09（V4.0 Wave 1B）：落地关系型 180° 轴线机位契约（按角色身份恒定锁定 `screen_side`/`eyeline`/`ots_fg`，零跳轴）、修复确定性分镜漏传 `speaker`/`narrative_pacing`/`compact_i2v` 与短剧首镜静默 WS、清除字面「关键证物道具」幻觉、`rewrite_episode_script` 默认 `use_director_llm=True` 且 Props 提取前置、`preflight_qc` 为显式 L-Cut 闭口反应镜开白名单同时拦截意外错配（`tools/verify_v4_wave1b_wave2.py` 21/21） |
| 2026-12-11 | Agent | 完成 M4-T10（Wave 2 顶流分镜与并发出图）：新增 `apply_visual_subcut`（≥16 字长镜自动拆主说+听者 L-Cut 反应镜压出 ≤2.5s 快剪 ASL）、`build_hybrid_composition_hint`（生图前对动态漫对白镜自动锁藏嘴构图）；`batch_shots` 重构为短事务快照+同场接力+跨场 3 路并发提速 3×；前端 `media_storyboard.js` 上线「← 上一镜 / 下一镜 →」连续翻页导演精修抽屉（`tools/verify_wave2_top_tier.py` 28/28） |
| 2026-12-11 | Agent | 完成 M4-T11（O3 零债替代 + O1 4K 2×2 宫格寻缝切片引擎）：`director_storyboard.py` 新增 `bundle_silent_action_multibeat` 仅合包同场连续无对白短动作镜为 1 条带时间节拍单镜（不碰对白与 L-Cut、100% 保持 1:1 调度）；新增 `film/storyboard_grid.py` 实现 4K 短边 ≥1440px 硬门槛、非英雄 `MS/MCU` 白名单、投影法寻缝裁边（±5% 歪斜 Fail-Closed、12px 白缝零残余）与单格失败隔离回退（`tools/verify_storyboard_grid.py` 10/10） |
