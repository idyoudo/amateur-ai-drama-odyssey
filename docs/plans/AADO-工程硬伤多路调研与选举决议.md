# AADO 工程硬伤多路调研与 5 人背对背选举决议

**日期**：2026-12-08  
**触发背景**：用户指出最新成片存在场景不一致与字幕语音不同步，并要求「从商业平台、GitHub 开源项目与本仓代码出发，系统查清哪些属于与模型无关的工程硬伤，汇总多路调研、多智能体投票决策，最后采纳、修复、迭代」。

---

## 一、三路调研与代码审计总览

1. **商业平台调研**（巨日禄 / 白日梦 / 即梦 / 可灵 / Vidu / 红果与抖音漫剧工业化方案）：
   - 工业化漫剧 85% 的高良率来自工程纪律：资产母库 + 多视角锁定、生成后自动化质检（拦截黑帧/冻帧/错比例/无声废片再进入剪辑）、帧/采样级统一时间轴与语音停顿/强制字幕对齐、无损/恒定响度总线混音、失败自愈与幂等断点续跑。
2. **GitHub 开源生态调研**（`HKUDS/ViMax`、`MovieAgent`、`chatfire-AI/huobao-drama`、`AniMaker`、`StoryDiffusion`、`MoneyPrinterTurbo`、`faster-whisper`）：
   - 开源头部框架共性工程闭环：`结构化实体/道具/空间卡 → 显式多图绑定提示词 → 分离静态关键帧词与 I2V 运动词 → 自动化 Tier-1/Tier-2 质检拦截 → 帧级音画字幕合成`。
3. **本仓两路代码级深度审计**（视觉与连续性审计官 + 视听剪辑与编排审计官）：
   - 共定位出 **42 项带精确文件/行号证据的纯工程硬伤**（其中 **39 项 100% 工程可修**，无需更换底层大模型），归并为 `E1`–`E10` 十个工程治理包。

---

## 二、5 人背对背独立盲评选举票型（多数决）

评估员独立阅读代码、互不可见：
- **评估员 #1**：商业漫剧总导演
- **评估员 #2**：影视后期与视听技术总监
- **评估员 #3**：AI 生成系统架构师
- **评估员 #4**：红果 / 抖音爆款制片人
- **评估员 #5**：端到端质量门禁审计官

| 工程包 | 核心治理内容 | #1 导演 | #2 后期TD | #3 架构师 | #4 制片人 | #5 门禁官 | 票型 (`P0/P1/延后`) | 约束性裁决 |
|---|---|---|---|---|---|---|---|---|
| **E1** | 高危回归与断链修复（去 `batch_shots` 硬编码河岸/大树、全生图端点统一 `1080*1920`、`compose` 按 `delivery_spec` 锁分辨率、`char_pairs[:3]`、多供应商 `aspect_ratio`/Veo/Kling/`safe_regenerate_shot`、`OpenAICompatTTS` 存音频字节、`persist_remote_media` 严格重试） | `P0_NOW` | `P0_NOW` | `P0_NOW` | `P0_NOW` | `P0_NOW` | **5 / 0 / 0** | **✅ 全票 P0 立即落地** |
| **E5** | 广播级字幕同步与防截断（删除 `use_native_audio` 强钳位、300–3400Hz 语音频带 VAD、`WrapStyle: 2` + 避头点 + 严格 40ms 防重叠 + `fc-list` 字体探测 + 22% 竖屏安全区 + `VoiceOver` 样式；按 `voice_dur` 申请视频时长 + 温和 `setpts`/`atempo` 防腰斩 + 原生音画按真实语音结束裁剪） | `P0_NOW` | `P0_NOW` | `P0_NOW` | `P0_NOW` | `P0_NOW` | **5 / 0 / 0** | **✅ 全票 P0 立即落地** |
| **E6** | Tier-1 自动化媒体质检门禁（新增 `film/qc/clip_qc.py` 检测关键帧宽高比/方差与视频解码/黑帧/冻帧/原生语音；消灭 `qc_report` #8 假通过与 `random.randint` 伪候选评分） | `P0_NOW` | `P0_NOW` | `P0_NOW` | `P0_NOW` | `P0_NOW` | **5 / 0 / 0** | **✅ 全票 P0 立即落地** |
| **E2** | 统一 IP 安全实体槽位与视觉条件锁（`人物A（图2）` 图文绑定一致、`negative_prompt`、严格人数守卫、精简关键帧词 vs I2V 纯运动词、修 `固定` vs `动态运镜` 矛盾、INT/EXT 日间光影与同场调色锁、`props_state` 与 180° 视线注入、安全场景匹配） | `P0_NOW` | `P1_NEXT` | `P0_NOW` | `P0_NOW` | `P1_NEXT` | **3 / 2 / 0** | **✅ 多数决 P0 立即落地** |
| **E4** | 广播级配音与响度工程（`normalize_tts_text` 剥离舞台指示、修 `pick_distinct_voice` 女童变男童与哈利波特硬编码/模糊人名查表、静音裁剪、单镜人声电平拉齐 + `-16`/`-23 LUFS` 项目目标对齐） | `P0_NOW` | `P0_NOW` | `P1_NEXT` | `P1_NEXT` | `P0_NOW` | **3 / 2 / 0** | **✅ 多数决 P0 立即落地** |
| **E8** | 工业级 Worker 可靠性（429 指数退避与冷却池、`Worker` 后台心跳线程 + `lease_epoch` 强围栏防双扣费、续跑 `preserve_existing=True` 不篡改已有音色、解除无效同场串行瓶颈、`FaceDetectionSuspect` 自动重抽自愈） | `P1_NEXT` | `P1_NEXT` | `P0_NOW` | `P0_NOW` | `P0_NOW` | **3 / 2 / 0** | **✅ 多数决 P0 立即落地** |
| **E3** | AI 导演分镜默认激活（`use_director_llm=True`、`max_tokens=3200`、JSON 1 次重试、`turn_index` 演技匹配） | `P0_NOW` | `P1_NEXT` | `P1_NEXT` | `P1_NEXT` | `P1_NEXT` | **1 / 4 / 0** | **⏭ P1 下一轮**（P0 低成本覆盖：`max_tokens=3200` + JSON 1 次重试 + 标点归一匹配，暂不翻转默认值） |
| **E7** | 完整非线性 J/L-cut 时间轴与素材库（连续对白缓冲、本地 BGM/SFX 素材加载、全套 DSP 清理） | `P1_NEXT` | `P0_NOW` | `P1_NEXT` | `P1_NEXT` | `P1_NEXT` | **1 / 4 / 0** | **⏭ P1 下一轮**（P0 低成本覆盖：全量 ffmpeg `timeout=`、去 `-shortest` 改 `-t`、删除 60Hz 工频嗡声与 `np.roll` 梳状滤波、修复 `riser_drop`/`cliff_sting` 爆音与 1.6s BGM 断档、语音频带侧链闪避） |
| **E9** | Tier-2 多模态 VLM 审片 + Best-of-N + 多视角场景母图包 | `DEFER` | `DEFER` | `DEFER` | `DEFER` | `DEFER` | **0 / 0 / 5** | **⏸ 全票延后**（单次生成基线未稳前 Best-of-N 会成倍放大扣费） |
| **E10** | 光流级动态冻帧裁切与分场中位曝光/白平衡自动拉齐 | `DEFER` | `DEFER` | `DEFER` | `DEFER` | `DEFER` | **0 / 0 / 5** | **⏸ 全票延后**（须在 E2 光影锁与 E6 质检基线稳固后再引入） |

---

## 三、全体评估员共识：最大风险与强制缓解措施

1. **最大风险**：本机开发与单测环境为 `Python 3.9.6` + `ffmpeg = false` + `paid_api = false`，若同时大改 `compose.py`、`apps/api/main.py`、`adapters.py` 与 `worker` 而缺少独立变异测试，容易引入：① 帧/采样同步漂移或远端 ffmpeg 滤镜语法报错；② `lease_epoch` 围栏不严或过严 QC 误杀导致重复付费重试；③ Python 3.10+ 语法不兼容或既有 684 项回归测试受损。
2. **强制缓解措施（必须全部机器验绿）**：
   - 将纯函数逻辑沉淀进 `film/`（新增 `film/qc/clip_qc.py`、完善 `film/acting.py` / `film/director_storyboard.py` / `film/timeline/compose.py`），避免继续堆砌 `apps/api/main.py`。
   - 新增独立回归与变异测试脚本 `tools/verify_engineering_p0.py`，对每条规则配正样本 + 违例负样本：
     1. 室内夜戏提示词 0 出现「河面/水沟/大树」，3 角色全部入图且 `人物A/图2` 槽位与正文一致，IP 名脱敏不重注；
     2. `OpenAICompatTTS` 真实落盘音频字节，多供应商全部序列化 `aspect_ratio`，`Veo` 带首帧、`Kling` 仅显式 `last_frame_url` 填 `image_tail`，`persist_remote_media(strict=True)` 失败抛错不存过期链接；
     3. `normalize_tts_text` 剥离舞台指示，`pick_distinct_voice` 11 岁女童不再错配男童音；
     4. `compose.py` 语音频带 VAD 精准捕获语音边界（含 80Hz 低频噪声干扰），ASS 满足 `WrapStyle: 2` / 避头点 / 严格 ≥40ms 无重叠 / 22% 安全区；长台词自动弹性拉伸不腰斩；DSP 无 60Hz 嗡声、无 `np.roll` 相位抵消、无 `riser_drop` 阶跃爆音、无 1.6s BGM 空洞；AST 扫描所有 ffmpeg `subprocess.run` 均带 `timeout=`；
     5. `film/qc/clip_qc.py` 对全黑帧、低方差纯色图、错画幅、静音 WAV **100% 拒收**，对暗调悬疑正常帧 **0% 误杀**；`qc_report` #8 在无实测数据时绝不返回 `"pass"`，且 `apps/api/main.py` 候选评分 0 `randint` 伪造；
     6. `Worker` 后台心跳保活 + 过期 `lease_epoch` 写回被围栏拒绝（`QueueError`）+ 续跑 `preserve_existing=True` 不改既有音色 + 429 冷却不耗尽业务重试次数。
   - 全量通过三条必绿门禁 + 全部 `tools/verify_*.py` 回归测试，并在远端有真实 `ffmpeg` 的 Docker 容器上实测重合成与 QC。
