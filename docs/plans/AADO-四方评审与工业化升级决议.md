# AADO 四方专业评审与工业化升级决议（导演 / 光影视觉 / 产品交付 / 工业化总制作人）

> **日期**：2026-12-07
> **评审成员**：商业短剧总导演 · 高级光影与视觉设计评审人 · 产品交付架构师 · 工业化总制作人兼规模架构师
> **三大目标**：
> 1. **现代化大气视觉系统**：对标 Linear / Vercel Geist / Runway Studio / OpenDesign 规范升级 `DESIGN.md` 与 `app.css`，彻底重构「设置与团队」「登录」「概览」「模型与预算」「项目工作台」等丑陋页面；
> 2. **顶流短剧观赏性引擎**：落地黄金 3 秒硬切开篇、结尾强卡点脆断、5 维确定性观赏性评分器（`film/script/retention.py`）、5 情绪光影色彩脚本 + 轻量调色、5 情绪 BGM + Track 4 戏剧音效（Boom / Riser-Drop / Cliff Sting）；
> 3. **10万–20万字 → 500 集工业化批产**：解除 200 集与 4 分钟硬限制，落地 `film/season_planner.py`（500 集零重叠/零漏字精确切分）、O(1) 五槽滚动记忆、SQL 聚合与复合索引（12,500 镜 P95 <100ms）、可断点续传与预算硬熔断分批队列（`batch-run` / `resume`）及 500 集自动化压测 `tools/verify_scale_500.py`。

---

## 一、四方一致通过的核心裁决（采纳 vs 拒绝）

| 领域 | 采纳落地（本次迭代直接实现） | 坚决拒绝（不入系统） |
|---|---|---|
| **UI 视觉与设置中心** | 同步升级 `DESIGN.md` 与 `app.css` 四级中性灰层次 + 高对比墨黑/反白主 CTA 按钮；新建双栏「设置与团队」中心（3 态浅/深/跟随系统视觉预览卡 + 独立 Danger Zone 退出区 + 内嵌团队表）；Editorial 分屏登录页；制片驾驶舱概览页；修复 6 列看板掉行、`.asset .meta .pill` 样式冲突、`.spin` 隐形与 4 处前端 JS Bug | 拒绝引入第三方 CSS 框架、彩色霓虹渐变、大面积毛玻璃与散装中间字号（15px/17px） |
| **顶流短剧叙事与光影** | 新增 `film/script/retention.py` 5 维纯 Python 评分器（钩子/冲突/对白/起伏/断章，总分 ≥72 且钩子/断章 ≥12，不达标最多自修 1 次）；首镜取消 2.8s 慢黑建立改为黄金 3 秒硬切 + `impact_boom`；末镜改为 `cliff_sting` + 0.08s 脆切黑屏；`director_storyboard.py` 注入 5 情绪光影色彩脚本（对齐 CCT/钟点/人脸光型 + M5.3-F06 介质锁）；`compose.py` 接入 5 情绪 BGM、Track 4 戏剧 SFX、反转抽真空、`city_street` 环境音与字幕前轻量 `eq+colorbalance` 调色 | 拒绝 LLM-as-a-Judge 无限重写循环、拒绝把 Save the Cat 15 拍强贴给短剧、拒绝综艺花字与无介质硬写体积光 |
| **500 集长篇工业化引擎** | `EPISODES_MAX` 升至 `600`、`EPISODE_MINUTES` 补入 `4` 分钟；新增 `film/season_planner.py`（20 万字 → 500 集句界吸附零重叠零漏字 + 50 个 10 集 Arc）；升级 `film/memory.py` O(1) 五槽定容滚动记忆（500 集恒定 Token + 固定 System Prefix 吃满缓存）并接入 `rewrite_episode_script`；新增 `EpisodePlan` / `BatchRun` 表与 15+ 复合索引；改造 `_usage_summary`/`list_projects`/`_project_progress_stats`/`_delete_shots_cascade` 为纯 SQL 聚合与子查询；新增 `/season/plan`、`/season/episodes`、`/season/batch-run`（≤20 集/批 + 预算熔断 + 幂等跳过）、`/resume`；前端用 Arc 10 集导航器 + Batch Studio 替代 500 项下拉框；新增离线压测 `tools/verify_scale_500.py` | 拒绝把 20 万字硬塞单次 200K 上下文一次吐出 500 集、拒绝重型向量 RAG 检索闲聊台词、拒绝无预算熔断的 500 集一键全烧 |

---

## 二、验收硬标准
1. `python3 tools/prd_guard.py --all` 通过（含 `DESIGN.md` ↔ `app.css` 全量 Token 同步）；
2. `tools/verify_scale_500.py` 全绿（20 万字 → 500 集零重叠 100% 覆盖 <200ms、O(1) 记忆 Ep480/Ep50 ≤1.15、12,500 镜 + 25,000 UsageLog 热接口 P95 <100ms、预算熔断与断点续跑 `duplicate_paid == 0`）；
3. 新增 `tools/verify_retention.py` 验证 5 维商业短剧评分器与 5 情绪光影/BGM/SFX 合成全绿；
4. `tools/verify_qc_gate.py`、`tools/verify_script.py`、`tools/verify_projects.py`、`tools/verify_api.py`、`demo/verify.py` (24/24)、`verify_p1_a.py --determinism` (62/62) 全量绿灯并推送部署线上验证。
