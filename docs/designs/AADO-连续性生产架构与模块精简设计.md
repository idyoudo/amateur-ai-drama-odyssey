# AADO 连续性生产架构与模块精简技术设计

> **日期**：2026-12-07
> **目标**：用**程序化数据结构、确定性校验门禁与可复现算法**，保障任意小说导入 AADO 后，从剧本 → 视觉宪法 → 角色/场景定妆 → 连续分镜 → 视觉接力渲染 → 三轨电影合成的全链路具备高度自洽的视听连续性，从根源杜绝画风分裂、时间倒序、角色错配与碎片硬切。
> **关联计划**：[AADO-三方评审与全链路改造计划](../plans/AADO-三方评审与全链路改造计划.md)

---

## 一、核心数据契约（无 DB 破坏性迁移，复用 JSON 扩展字段）

### 1.1 项目级视觉宪法（`Project.source_meta["visual_constitution"]`）
```json
{
  "style_key": "guoman_3d",
  "style_immutable": true,
  "render_directive": "高精 3D 东方现代国漫电影 CG 渲染，原创虚构东亚角色五官建模，非真人摄影",
  "color_palette": "冷青暗调都市悬疑主色 + 翠绿魔法荧光 + 琥珀暖光反差",
  "aspect": "9:16",
  "anti_celebrity": true,
  "bgm_mood": "mystery_cinematic"
}
```
- **不可变性规则**：一旦锁定 `style_key`，全集所有角色定妆、场景定景、分镜关键帧、图生视频与风控重生**全部强制继承**；严禁对单镜切换异质画风。

### 1.2 场景定景资产（`Project.source_meta["locations"]`）
```json
[
  {
    "location_id": "LOC_01",
    "name": "女贞路现代别墅客厅",
    "time_of_day": "日",
    "weather": "阴",
    "lighting": "室内冷白顶灯 + 窗外阴天冷灰侧光",
    "visual_anchor": "现代极简灰白客厅，真皮沙发、大屏智能电视、实木办公桌与碎纸机",
    "ambient_sound": "indoor_hum",
    "image_key": "/media/image/..."
  }
]
```
- 每个高频场次拥有唯一 `location_id` 与定景基准图 `image_key`；该场景下所有镜头共用同一空间锚点。

### 1.3 短剧剧本大场契约（`short_drama` 形态）
- 2–3 分钟短剧（`episode_seconds <= 300`）采用 `short_drama` 形态：
  - 场次数：`3–6` 场（推荐 `5` 场），彻底告别 14 场流水账；
  - 每场必填：`number`, `location_id`, `location`, `time_of_day`, `weather`, `ambient_sound`, `bgm_mood`, `event`, `goal`, `conflict`, `result`, `characters[]`, `dialogue_turns[]`（2–4 轮 `{"speaker": "角色名", "line": "6–24字短打台词", "emotion": "情绪"}`）；
  - 兼容保留 `dialogue_sample` / `speaker` 为第一轮对白，确保历史契约测试不破坏。

### 1.4 连续分镜与状态机契约（`Shot.continuity` 扩展）
每个分镜记录携带完整连续性上下文：
```json
{
  "location_id": "LOC_01",
  "location": "女贞路现代别墅客厅",
  "day_night": "日",
  "weather": "阴",
  "ambient_sound": "indoor_hum",
  "speaker": "哈利·波特",
  "voice_over": false,
  "prev_state": "弗农将翠绿信封塞进碎纸机，纸屑飞溅",
  "visual_action": "瘦削黑发圆框眼镜少年猛扑上前抢救碎纸机口残留的蜡封碎片，中年西装男侧身阻挡",
  "end_state": "少年掌心攥紧半片带翠绿盾徽的蜡封碎片，抬头怒视对方",
  "props_state": {"letter": "shredded_fragment_held"},
  "duration_target_ms": 3200,
  "transition_in": "hard_cut",
  "safe_style": "guoman_3d",
  "ref_policy": "prev_shot_chain",
  "extracted_tail_frame": "/media/image/..."
}
```

---

## 二、程序化预检与连续性总门禁（`film/preflight_qc.py`）

纯 Python 3.9 确定性引擎，零外部依赖，输出 `{"ok": bool, "blockers": [...], "warnings": [...], "stats": {...}}`：

| 规则 | 拦截内容 | 触发时机 |
|---|---|---|
| **Q1 占位词与脏数据** | 拦截 `轮廓立体`/`极具辨识度`/`固定主色调服装`/`余波与悬念延伸`/`事件 1`/`{'id':`/`"choices":`/`参考槽位：@`/`mock/` 及过短无效提示词 | 始终生效 |
| **Q2 画风锁与互斥桶** | 校验 `style_lock` 非空；扫描同集全部镜头，若同时出现 ≥2 个互斥画风桶（`3D国漫` / `二次元` / `写实摄影` / `2.5D厚涂`）或偏离全剧锁 → **硬阻断** | 始终生效（真实付费强制阻断） |
| **Q3 角色闭环与音色** | 拦截 `"主角"` 泛称；`speaker` 非 VO 时必在 `characters[]` 内；`real_mode` 下出场角色必须有真实定妆图且圣经无占位词；同场角色检查音色非空 | 结构始终生效；定妆图在 `real_mode` 硬阻断 |
| **Q4 场景与时空锚点** | 拦截 `"SLUG"`；同 `scene_no` 所有镜头 `location` 与 `day_night` 必须一致 | 始终生效 |
| **Q5 镜序、状态机与非 Mock** | `shot_no` 严增 `1..N`、`scene_no` 单调非递减；同场相邻重复提示词（Jaccard ≥ 0.90）拦截；不可逆 `props_state` 回退拦截；`real_mode` 下拦截 Mock 骨架剧本（`real_llm != True` 且非人工编辑） | 结构始终生效；Mock 拦截在 `real_mode` 硬阻断 |
| **Q6 肖像脱敏前置** | 校验生图/视频提示词不含高危知名 IP 专名（必须已完成视觉脱敏），避免高价视频阶段触发 `FaceDetectionSuspect` | 始终生效 |

---

## 三、三层同场视觉接力协议（Visual Continuity Chaining）

1. **跨场第 1 镜（`shot_in_scene == 1`）**：
   - 挂载 `reference_images = [Location.image_key, Char1.clean_portrait, Char2.clean_portrait]`（最多 3 张，按 `characters[]` 动态装配）；
   - **重置前一场尾帧引用**，阻断跨场景漂移累积。
2. **同场镜 2..K（`shot_in_scene >= 2`）**：
   - 优先挂载 `reference_images = [PrevShot.extracted_tail_frame or PrevShot.image_key, MainChar.clean_portrait, Location.image_key]`（最多 3 张）；
   - 强制继承上一镜的光影色温、陈设空间与人物服装。
3. **视频完成后自动抽尾帧**：
   - `refresh_shot_video` 拉回真实 MP4 后，若环境支持 `ffmpeg`，自动提取 `duration - 0.35s` 处清晰尾帧 PNG 持久化为 `continuity["extracted_tail_frame"]`，供下一镜接力复用。
4. **角色净版定妆图**：
   - 新增单人半身净版定妆图默认选项（`view="clean"`，纯素色背景、无多格分框与文字），彻底杜绝九宫格三视图污染分镜生图。

---

## 四、电影级三轨剪辑合成器（`film/timeline/compose.py`）

1. **满屏 9:16 画面规范化**：采用 `scale=W:H:force_original_aspect_ratio=increase,crop=W:H,setsar=1,fps=24,format=yuv420p`，彻底消灭上下左右黑边。
2. **智能掐头去尾与变速节奏**：
   - 自动掐掉 AI 视频开头 `0.25s` 僵直帧与结尾 `0.30s` 漂移帧；
   - 有配音镜：用 `ffprobe` 实测真实 TTS 时长 `T_voice`，净时长 `T_out = clamp(max(target_sec, T_voice + 0.35), 1.8, T_avail)`，人声入点延迟 `0.12s`，**绝不腰斩人声**；
   - 无配音镜：净时长按 `duration_target_ms` 精准裁切（`1.8s–4.2s` 变速呼吸，打破 5 秒节拍器催眠）。
3. **分语义转场**：
   - 同场 `hard_cut`：画面干脆硬切 + 音频 40ms 等功率交叉淡化（`acrossfade`）去爆音；
   - 跨场 `dip_to_black`：上一镜末 `0.22s` 淡出黑 + 下一镜初 `0.22s` 从黑淡入；
   - 闪回/异变 `flash_white`：切点 `0.25s` 闪白过渡。
4. **现代竖屏安全区字幕**：
   - `BorderStyle=1`（白字 + 粗黑描边 + 轻投影，取消丑陋黑底方块）；
   - 底部安全带 `MarginV = int(H * 0.19)`（避开抖音/红果底部标题与进度条）；
   - 显示起止严格对齐 `[voice_start, voice_start + T_voice]`（绝不空挂全镜）。
5. **三轨连贯音频总线 + 响度归一化**：
   - **剥离 Wan 随机杂乱原生音**（默认静音视频原声，消灭每 5 秒噪声断层）；
   - **Track 1（对白轨）**：全集按时间轴精确对齐每镜角色 TTS；
   - **Track 2（连续环境底噪轨）**：按每场 `ambient_sound`（暴雨 `rain_storm` / 室内低频 `indoor_hum` / 城市夜风 `night_wind` / 水族馆回声 `aquarium_hum`）程序化合成整场连续不间断底噪（`-30 dBFS`），仅在换场处平滑淡变；
   - **Track 3（连续情绪 BGM 轨）**：程序化合成电影感悬疑/奇幻低音大提琴铺底 + 柔和和声铺层（`-19 dBFS`），经 `sidechaincompress` 在对白出现时自动闪避压低 8–10 dB；
   - **Master Bus**：三轨合流后过 `loudnorm=I=-16:TP=-1.5:LRA=11` 输出广播级稳定响度。

---

## 五、全站模块精简与实锤 Bug 清除清单

- **左侧导航精简（16 → 6 项）**：`概览` · `项目` · `资产库` · `试片台` | `模型与预算` · `设置与团队`（后端旧路由保留向后兼容）。
- **项目工作台收敛（5 步主流程）**：`剧本与记忆` → `角色与场景锚点` → `分镜与预检门禁` → `视频与配音` → `成片审片与交付`。
- **实锤 Bug 一并修复**：
  1. `app.js` 补全 `#` 选择器前缀（`#ep_composed_vid` / `#ep_composed_card` / `#ep_comp_cur_lbl` / `#ep_compose_btn` / `#ep_sel`）与 `composeEpisodeMp4` 的 `timeoutMs` / `Content-Type`；
  2. `main.py` 修复 `batch_shots` / `gen_shot_video` 调用 `_apply_safety_prompt` 漏传 `characters` / `bibles`、`gen_shot_voice` 按 `speaker` 精准取音色、`copy_character` 深拷贝 `source_meta`；
  3. `apps/worker/handlers.py` 禁止将硬编码假词发送给真实付费供应商；
  4. `assets` 页面渲染真实角色定妆缩略图与镜头关键帧缩略图。
