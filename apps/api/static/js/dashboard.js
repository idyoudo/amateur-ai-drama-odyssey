// AADO Dashboard: overview command center, quickstart, project list & creation wizard
/* ---------- 概览（现代制片指挥台） ---------- */
async function viewOverview() {
  window._CURRENT_VIEW = "overview";
  const [cfg, d, us] = await Promise.all([
    api("/api/models/config"),
    api("/api/dramas?limit=6&offset=0&sort=id"),
    api("/api/usage/summary").catch(() => ({})),
  ]);
  const projs = d.items || [];
  const projTotal = d.total || 0;
  const configured = (cfg.available || []).length;
  setMain({
    title: "概览",
    top: `<div class="right">
      <button class="btn ghost sm" onclick="go('models')">${ico("sliders")} 模型与预算</button>
      <button class="btn sm" onclick="go('new-project')">${ico("plus")} 新建短剧项目</button>
    </div>`,
    body: `
    <div class="stats">
      <div class="stat"><div class="k">${projTotal}</div><div class="l">制片项目 · ${configured}/6 类模型已就绪</div></div>
      <div class="stat"><div class="k">${fmtTokens(us.total_tokens || 0)}</div><div class="l">全站模型 Token（入 ${fmtTokens(us.prompt_tokens || 0)} / 出 ${fmtTokens(us.completion_tokens || 0)}）</div></div>
      <div class="stat"><div class="k">${us.cache_hit_rate || 0}%</div><div class="l">前缀缓存命中率（省 ${fmtTokens(us.cached_tokens || 0)} Token）</div></div>
      <div class="stat"><div class="k">${us.image_count || 0} 图 · ${us.video_seconds || 0}s</div><div class="l">真实媒体产出 · ${us.calls || 0} 次实调</div></div>
    </div>
    <div class="dash-grid">
      <div>
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px">
          <h2 style="margin:0">最近项目</h2>
          <button class="linkbtn" onclick="go('projects')">查看全部 →</button>
        </div>
        ${projs.length ? projectTable(projs.slice(0, 6))
          : `<div class="card empty">${ico("film")}<div>还没有制片项目</div>
            <div class="muted" style="font-size:var(--fs-sm);margin-top:6px">支持原创立项或导入 10–20 万字长篇小说 TXT 一键规划 500 集</div>
            <div style="margin-top:14px;display:flex;gap:8px;justify-content:center">
              <button class="btn" onclick="go('new-project')">立即立项</button>
              <button class="btn ghost" onclick="seedDemo()">创建示例项目</button>
            </div></div>`}
      </div>
      <div style="display:flex;flex-direction:column;gap:14px">
        <div class="card">
          <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:12px">
            <b style="font-size:var(--fs-h2)">快速制片入口</b>
            <span class="pill acc">工业版</span>
          </div>
          <div style="display:flex;flex-direction:column;gap:8px">
            <button class="btn" style="width:100%;justify-content:flex-start" onclick="go('new-project')">${ico("plus")} 导入 10–20 万字小说 · 规划 500 集长篇</button>
            <button class="btn ghost" style="width:100%;justify-content:flex-start" onclick="go('assets')">${ico("layers")} 管理全剧角色圣经与场景锚点资产</button>
            <button class="btn ghost" style="width:100%;justify-content:flex-start" onclick="go('playground')">${ico("lab")} 打开试片台快速验证画风与音色</button>
            <button class="btn ghost" style="width:100%;justify-content:flex-start" onclick="go('settings')">${ico("gear")} 外观主题、账户安全与团队 RBAC</button>
          </div>
        </div>
        <div class="card">
          <b style="display:block;font-size:var(--fs-h2);margin-bottom:10px">顶流短剧工业工艺内核</b>
          <div style="display:flex;flex-direction:column;gap:10px;font-size:var(--fs-sm);color:var(--ink-2)">
            <div style="display:flex;gap:8px;align-items:flex-start">${ico("sparkle")}<div><b style="color:var(--ink)">商业留存闭环</b><div class="muted" style="font-size:12px">黄金 3 秒硬切开炸 · 五维留存打分 ≥72 · 集尾 0.08s 锐利断章</div></div></div>
            <div style="display:flex;gap:8px;align-items:flex-start">${ico("music")}<div><b style="color:var(--ink)">四轨母版与五情绪光影</b><div class="muted" style="font-size:12px">对白 + 5类环境床 + 5情绪闪避配乐 + 戏剧 SFX + 轻量电影调色</div></div></div>
            <div style="display:flex;gap:8px;align-items:flex-start">${ico("shield")}<div><b style="color:var(--ink)">500 集 O(1) 规模化生产</b><div class="muted" style="font-size:12px">精准段落切段 · 5 槽位滚动记忆 · 预算硬熔断断点续跑</div></div></div>
          </div>
        </div>
      </div>
    </div>`,
  }, true);
}
/* ---------- 新手指南 ---------- */
function guideJump(id) {
  const el = document.getElementById(id);
  if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
}
function viewGuide() {
  const steps = [
    { t: "定方向（立项）", p: "先想清楚三件事：给谁看、在哪个平台播、每集多长。红果、抖音、快手是竖屏，一集 1–2 分钟；YouTube 横屏，可以 10 分钟。新手建议先做 6 集、每集 2–3 分钟的试播。", a: "新建项目时选平台，系统会给出集数、单集时长、画幅与季度拆分建议。" },
    { t: "写故事（剧本）", p: "用一句话说清主角是谁、遇到什么麻烦、要干什么，这叫 logline。再把故事拆成每集 3–5 场。每集至少两次冲突升级，结尾留一个「然后呢」。", a: "剧本工作台可以逐集写场次；结构体检会用事实数据告诉你钩子、冲突、断章够不够。" },
    { t: "定角色（选角定妆）", p: "给每个角色定一张脸：年龄、长相、发型、服装、声音。后面几十集都要靠这张脸保持连贯，不能一集一个样。", a: "角色资产库保存定妆信息，可跨项目复用；改一次，后续镜头统一引用。" },
    { t: "画分镜", p: "把「他走进房间」拆成镜头：先拍门、再拍脸、再拍手。每个镜头要标清景别（特写/中景/全景）和运镜（推、拉、摇、移）。", a: "分镜工作台能从剧本自动派生镜头，并检查安全框与镜头契约。" },
    { t: "生成画面", p: "每个镜头让 AI 出 4 个版本，挑最好的一个；不满意就改提示词再抽。新手容易犯的错是只抽一次就用。", a: "候选抽卡 + 批量生成；没有 GPU 或付费凭据时用演示数据先跑通流程。" },
    { t: "保一致", p: "同一张脸、同一件衣服、同一个道具，不能上一集长这样、下一集变样。观众一眼就能看出来。", a: "连续性表 + 一致性 QC 会列出人脸、服装、道具、光线的偏差。" },
    { t: "配音与口型", p: "给角色配音，让口型和台词对齐；不同角色用不同音色，别让所有人一个声音。", a: "配音与口型模块按角色音色生成，可回到镜头逐条检查。" },
    { t: "做声音", p: "对白、环境音、音效、配乐都要有。平台对响度有要求，太吵或太轻都会被压。", a: "声音设计与配乐；母版按 −23 LUFS、峰值 ≤ −1 dBTP 校验。" },
    { t: "剪辑加字幕", p: "按时间线把镜头接起来，加中文字幕；要出海就做多语言字幕，注意字幕不要超框。", a: "时间线剪辑 + SRT 导入导出 + 多语言翻译稿，支持逐条校对。" },
    { t: "调色出母版", p: "统一颜色和画幅，再做一次全面体检（QC）：黑帧、音画不同步、字幕超框、响度异常都要查。", a: "调色与母版 QC 清单逐项给出阈值、实测值和判定。" },
    { t: "交付分发", p: "导出母版和平台版，写好标题、简介、封面，按排期发到各平台。不同平台要不同画幅。", a: "交付单 + 分发中心：母版、平台版、竖屏衍生版与渠道排期一处管理。" },
    { t: "看数据再迭代", p: "重点看前三秒留存、完播率、付费率。拆解同行的爆款结构，改自己的下一批，而不是凭感觉加戏。", a: "爆款分析拆配方、钩子与断章；项目结构体检给出强/中/弱与证据。" },
  ];
  const terms = [
    ["短剧", "竖屏、单集 1–2 分钟、几十到上百集的剧；靠节奏和钩子留住人。"],
    ["logline", "一句话故事：谁、遇到什么、要做什么。"],
    ["景别", "镜头拍到多大范围：特写看脸、中景看上半身、全景看环境。"],
    ["运镜", "镜头怎么动：推近、拉远、摇摄、平移、跟拍。"],
    ["分镜", "把剧本拆成一个个可拍摄的镜头。"],
    ["钩子 / 断章", "开头 3 秒抓人的设计 / 每集结尾让人想点下一集的设计。"],
    ["爽点", "观众情绪被满足的瞬间：打脸、反转、复仇成功、身份揭露。"],
    ["母版", "最终剪好、调好色、混好音的成片文件。"],
    ["交付规格", "画幅、帧率、色彩、响度等技术要求，不达标平台会拒收或压画质。"],
    ["IAP / IAA", "用户付费解锁 / 看广告免费，短剧最常见的两种赚钱方式。"],
    ["完播率", "看完这一集的人占打开人数的比例，是短剧最关键的指标之一。"],
    ["演示模式", "没有真实模型时用模拟数据跑通流程，用来学流程和验收，不产出真实画面。"],
  ];
  const hits = [
    ["前 3 秒", "第一秒就给冲突、结果或身份反差，不要先讲背景。"],
    ["冲突升级", "每集至少两次对抗升级；连续解释设定会掉人。"],
    ["结尾断章", "绝境反转、身份暴露、新敌登场、真相半揭、情感决裂，五选一。"],
    ["情绪回报", "每 2–3 集给一次明确爽点，让观众有追更理由。"],
    ["标题封面", "标题 2–10 字，带题材关键词和冲突意象；封面要有反差。"],
    ["视觉奇观", "破败 vs 力量、日常 vs 高光、近景 vs 大全景，制造对比。"],
  ];
  const days = [
    ["第 1 天", "跑通示例", "创建示例项目，点一次「一键全流程」，看每个阶段产出什么。"],
    ["第 2 天", "看爆款", "在爆款分析里读 3 个案例，记下它们的配方、钩子和断章。"],
    ["第 3 天", "写故事", "写自己的 logline 和 6 集大纲，每集写清冲突与结尾。"],
    ["第 4 天", "定角色", "给 3–5 个主要角色做定妆，确定音色与外形锚点。"],
    ["第 5 天", "做分镜", "把前两集拆成分镜，标清景别、运镜和时长。"],
    ["第 6 天", "出画面", "每镜抽 4 个候选、挑选；用一致性检查过一遍。"],
    ["第 7 天", "后期交付", "配音、字幕、剪辑、QC、交付单，完整走一遍再复盘。"],
  ];
  const phases = [
    ["0 立项评审", "平台、题材、集数、预算、合规结论", "新建项目 + 格式建议", "题材与预算通过"],
    ["1 剧本锁定", "logline、分集大纲、场景表", "剧本工作台 + 结构体检", "六维无「弱」或已解释"],
    ["2 视觉开发", "角色 bible、定妆、场景与风格", "资产库 + 模板", "主要角色定妆锁定"],
    ["3 分镜预演", "镜头表：景别/运镜/时长/角色/提示词", "分镜工作台 + 安全框预检", "镜头契约完整"],
    ["4 生成筛选", "每镜候选与最终选定", "生成台 + 任务队列", "选定率 100%"],
    ["5 后期制作", "配音、口型、声音、字幕、剪辑、调色", "各制作工作台", "QC 全项通过"],
    ["6 交付母版", "母版 + 平台版 + 衍生版 + 交付单", "交付模块", "QC 与法务双签"],
    ["7 分发商业化", "渠道排期、发布、结算台账", "分发 + 商业化", "渠道与账期确认"],
    ["8 数据复盘", "完播/付费/留存 + 下一批选题", "爆款分析", "复盘会结论"],
  ];
  const roles = [
    ["管理员", "账号、模型、权限、团队", "模型与团队的最终配置权"],
    ["制片", "预算、排期、交付与分发", "对成本和进度负责"],
    ["导演", "视觉风格、分镜、表演与成片", "对画面与节奏负责"],
    ["编剧", "logline、分集大纲、场次与台词", "对故事与钩子负责"],
    ["剪辑", "时间线、字幕、节奏与成片", "对最终剪辑版本负责"],
    ["QC", "画质、响度、字幕、连续性", "对技术指标负责"],
    ["法务", "版权、授权、合规", "只读 + 交付签字"],
  ];
  const specs = [
    ["画幅", "主母版 2.39:1；竖屏平台 9:16"],
    ["帧率", "24 fps"],
    ["色彩", "Rec.709 SDR"],
    ["响度", "−23 LUFS"],
    ["真峰值", "≤ −1 dBTP"],
    ["音频", "24-bit / 48 kHz"],
  ];
  const checks = [
    ["开工前 10 项", ["平台与画幅确定", "题材与受众确定", "集数与单集时长确定", "预算与周期确定", "logline 通过", "6 集大纲完成", "主要角色定妆", "团队角色分配", "模型 Key 配置", "版权与合规确认"]],
    ["每集 6 项", ["前 3 秒有钩子", "至少 2 次冲突升级", "结尾有断章", "有一个明确爽点", "角色与道具连续", "时长符合平台"]],
    ["交付前 8 项", ["画幅与帧率正确", "色彩与母版一致", "响度与峰值达标", "字幕无超框与错字", "QC 全项通过", "法务签字", "交付单齐全", "分发素材与标题就绪"]],
  ];
  const stepHtml = steps.map((s, i) => `<div class="guide-step">
    <div class="n">${i + 1}</div><h3>${esc(s.t)}</h3><p>${esc(s.p)}</p>
    <div class="g-do"><b>在 AADO 里：</b>${esc(s.a)}</div></div>`).join("");
  const termHtml = terms.map(([k, v]) => `<div class="guide-term"><b>${esc(k)}</b><p>${esc(v)}</p></div>`).join("");
  const hitHtml = hits.map(([k, v], i) => `<div class="guide-term"><b>${i + 1}. ${esc(k)}</b><p>${esc(v)}</p></div>`).join("");
  const dayHtml = days.map(([d, t, p]) => `<div class="guide-day"><span class="pill">${esc(d)}</span>
    <b>${esc(t)}</b><p>${esc(p)}</p></div>`).join("");
  const phaseRows = phases.map(r => `<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td><td>${esc(r[2])}</td><td>${esc(r[3])}</td></tr>`).join("");
  const roleRows = roles.map(r => `<tr><td><b>${esc(r[0])}</b></td><td>${esc(r[1])}</td><td>${esc(r[2])}</td></tr>`).join("");
  const specHtml = specs.map(([k, v]) => `<div class="guide-spec"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("");
  const checkHtml = checks.map(([t, items]) => `<div class="card"><h3 style="margin:0 0 10px">${esc(t)}</h3>
    <ul class="guide-check">${items.map(x => `<li>${ico("check")}<span>${esc(x)}</span></li>`).join("")}</ul></div>`).join("");
  setMain({
    title: "新手指南",
    body: `
    <div class="card guide-hero">
      <div class="guide-hero-t">第一次做短剧？先看这一页</div>
      <p>短剧不是「拍一集电视剧」，而是用很低的成本快速做出一批 1–2 分钟一集的竖屏内容，
      用前 3 秒抓人、用每集结尾的钩子让人继续点。下面先用大白话讲一遍流程，再给专业版开工方案。</p>
      <div class="guide-jump">
        <button class="btn ghost sm" onclick="guideJump('g-flow')">大白话流程</button>
        <button class="btn ghost sm" onclick="guideJump('g-terms')">术语小抄</button>
        <button class="btn ghost sm" onclick="guideJump('g-hits')">为什么会火</button>
        <button class="btn ghost sm" onclick="guideJump('g-days')">7 天上手</button>
        <button class="btn ghost sm" onclick="guideJump('g-pro')">专业版方案</button>
      </div>
    </div>

    <section id="g-flow" class="guide-sec">
      <h2>大白话：一部短剧怎么做出来 <span class="hint">12 步，按顺序做就不会乱</span></h2>
      <div class="guide-steps">${stepHtml}</div>
    </section>

    <section id="g-terms" class="guide-sec">
      <h2>先记住这些词 <span class="hint">跟人聊项目时够用了</span></h2>
      <div class="guide-terms">${termHtml}</div>
    </section>

    <section id="g-hits" class="guide-sec">
      <h2>为什么会火 <span class="hint">结构规律，不是玄学，也不保证结果</span></h2>
      <div class="guide-terms">${hitHtml}</div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:12px">这些规律来自公开爆款拆解与平台节奏常识，真正的胜负仍要看题材、投放和成片质量。</div>
    </section>

    <section id="g-days" class="guide-sec">
      <h2>新手 7 天上手计划 <span class="hint">每天 1–2 小时，先跑通再谈质量</span></h2>
      <div class="guide-days">${dayHtml}</div>
    </section>

    <section id="g-pro" class="guide-sec">
      <h2>专业版使用方案 <span class="hint">按阶段推进，每阶段有产出和门禁</span></h2>
      <div class="card"><div class="table-scroll"><table>
        <thead><tr><th>阶段</th><th>关键产出</th><th>对应 AADO</th><th>通过门禁</th></tr></thead>
        <tbody>${phaseRows}</tbody></table></div></div>

      <h3 class="guide-sub">角色分工</h3>
      <div class="card"><div class="table-scroll"><table>
        <thead><tr><th>角色</th><th>负责什么</th><th>签字/拍板范围</th></tr></thead>
        <tbody>${roleRows}</tbody></table></div></div>

      <h3 class="guide-sub">交付硬指标</h3>
      <div class="guide-specs">${specHtml}</div>

      <h3 class="guide-sub">90 天节奏 <span class="hint">以 6 集试点为例，可等比放大</span></h3>
      <div class="card"><ul class="guide-plan">
        <li><b>第 1–2 周</b>立项 + 剧本锁定 + 主要角色定妆</li>
        <li><b>第 3 周</b>分镜 + 预演 + 安全框预检</li>
        <li><b>第 4–6 周</b>镜头生成 + 候选筛选 + 一致性检查</li>
        <li><b>第 7–8 周</b>配音、音乐、字幕、剪辑、调色</li>
        <li><b>第 9 周</b>母版 QC + 交付 + 渠道分发</li>
        <li><b>第 10–12 周</b>数据复盘 + 第二批选题与配方调整</li>
      </ul></div>

      <h3 class="guide-sub">三张清单</h3>
      <div class="guide-checks">${checkHtml}</div>

      <div class="guide-cta">
        <button class="btn" onclick="go('new-project')">新建项目</button>
        <button class="btn ghost" onclick="seedDemo()">创建示例项目</button>
        <button class="btn ghost" onclick="go('hits')">打开爆款分析</button>
        <button class="btn ghost" onclick="go('assets')">打开资产库</button>
        <button class="btn ghost" onclick="go('models')">配置模型</button>
      </div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:14px">建议顺序：先跑示例项目 → 看爆款案例 → 写自己的 logline → 再正式立项。</div>
    </section>`,
  }, true);
}
/* 项目卡：与全站一致的浅色内容卡（无深色封面） */
function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  if (isNaN(d.getTime())) return String(iso).slice(0, 16).replace("T", " ");
  const pad = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function fmtTokens(n) {
  n = Number(n || 0);
  if (n >= 1000000) return (n / 1000000).toFixed(2) + "M";
  if (n >= 1000) return (n / 1000).toFixed(1) + "k";
  return String(n);
}
function projectRow(p) {
  const pct = Number(p.progress_pct || 0);
  const badge = p.deliverable ? `<span class="pill ok" style="font-size:11px">可交付</span>`
    : (p.stages_passed ? `<span class="pill gold" style="font-size:11px">${p.stages_passed}/19</span>` : `<span class="pill" style="font-size:11px">未制作</span>`);
  const dur = fmtDur(p.episode_seconds || (p.minutes || 30) * 60);
  const srcTag = (p.source_meta && p.source_meta.type === "novel") ? "小说改编" : "原创";
  const u = p.usage || {};
  const textTok = u.text_total_tokens || u.total_tokens || 0;
  const costParts = [
    textTok ? `文本 ${fmtTokens(textTok)}` : "",
    u.image_count ? `图 ${u.image_count}` : "",
    u.video_seconds ? `视频 ${u.video_seconds}s` : "",
    u.audio_chars ? `配音 ${u.audio_chars}字` : "",
  ].filter(Boolean);
  const vidDone = p.shots_video_done || 0;
  return `<tr style="cursor:pointer" onclick="go('project:${p.id}')">
    <td style="min-width:240px;max-width:340px">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:3px">
        <b style="font-size:var(--fs-table);color:var(--ink)">${esc(p.title)}</b>
        ${badge}
      </div>
      <div class="muted" style="font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(p.logline || "")}">${esc(p.logline || "—")}</div>
    </td>
    <td style="white-space:nowrap">
      <div style="font-size:var(--fs-sm)">${p.episodes || 6} 集 × ${dur}${p.aspect ? " · " + esc(p.aspect) : ""}</div>
      <div class="muted" style="font-size:11px;margin-top:3px">${esc(p.platform || "未定平台")} · ${esc(p.genre || "—")} · ${srcTag}</div>
    </td>
    <td style="min-width:210px">
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
        <div class="progress" style="flex:1;min-width:80px"><i style="width:${Math.min(100, pct)}%"></i></div>
        <b style="font-size:var(--fs-sm);min-width:34px;text-align:right">${pct}%</b>
      </div>
      <div class="muted" style="font-size:11px;display:flex;gap:8px;flex-wrap:wrap">
        <span>定妆 ${p.characters_locked || 0}/${p.characters_total || 0}</span>
        <span>图 ${p.shots_generated || 0}/${p.shots_total || p.shots || 0}</span>
        <span style="${vidDone ? "color:var(--ok);font-weight:600" : ""}">视频 ${vidDone}</span>
        <span>配音 ${p.shots_voice_done || 0}</span>
      </div>
    </td>
    <td style="white-space:nowrap;font-size:12px">
      ${costParts.length ? `<div>${costParts.slice(0, 2).join(" · ")}</div>${costParts.length > 2 ? `<div class="muted" style="font-size:11px;margin-top:2px">${costParts.slice(2).join(" · ")}</div>` : ""}` : `<span class="muted">—</span>`}
    </td>
    <td style="white-space:nowrap">
      <div style="font-size:12px">${fmtTime(p.updated_at || p.last_run_at)}</div>
      <div class="muted" style="font-size:11px;margin-top:2px">创建 ${fmtTime(p.created_at).slice(5)}</div>
    </td>
    <td style="white-space:nowrap;text-align:right" onclick="event.stopPropagation()">
      <button class="btn sm" onclick="go('project:${p.id}')">进入制作</button>
    </td>
  </tr>`;
}
function projectTable(items) {
  return `<div class="card" style="padding:0"><div class="table-scroll"><table>
    <thead><tr>
      <th>项目名称与梗概</th>
      <th>规格与题材</th>
      <th>制作进度与成片</th>
      <th>百炼消耗</th>
      <th>时间</th>
      <th style="text-align:right">操作</th>
    </tr></thead>
    <tbody>${items.map(projectRow).join("")}</tbody>
  </table></div></div>`;
}
function projectCard(p) {
  const pct = Number(p.progress_pct || 0);
  const badge = p.deliverable ? `<span class="pill ok"><i class="dot ok"></i>可交付</span>`
    : (p.stages_passed ? `<span class="pill gold">${p.stages_passed}/19 阶段</span>` : `<span class="pill">未制作</span>`);
  const dur = fmtDur(p.episode_seconds || (p.minutes || 30) * 60);
  const aspect = p.aspect ? ` · ${esc(p.aspect)}` : "";
  const src = (p.source_meta && p.source_meta.type === "novel") ? " · 小说改编" : " · 原创";
  const u = p.usage || {};
  const tokStr = u.total_tokens ? `Token ${fmtTokens(u.total_tokens)}` : "Token 0";
  const mediaStr = [
    u.image_count ? `图 ${u.image_count}` : "",
    u.video_seconds ? `视频 ${u.video_seconds}s` : "",
    u.audio_chars ? `配音 ${u.audio_chars}字` : "",
  ].filter(Boolean).join(" · ");
  return `<div class="card click project-card" onclick="go('project:${p.id}')">
    <div class="pbody">
      <div class="pc-head"><h3 class="pc-title">${esc(p.title)}</h3>${badge}</div>
      <div class="pc-meta">${esc(p.platform || "未定平台")} · ${p.episodes || 6} 集 × ${dur}${aspect}${src}</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin:6px 0">
        ${p.genre ? `<span class="pill" style="font-size:var(--fs-micro)">${esc(p.genre)}</span>` : ""}
        ${p.rating ? `<span class="pill" style="font-size:var(--fs-micro)">${esc(p.rating)}</span>` : ""}
        ${p.hit_formula ? `<span class="pill gold" style="font-size:var(--fs-micro)">配方：${esc(p.hit_formula)}</span>` : ""}
      </div>
      <div class="pc-logline">${esc(p.logline || "")}</div>
      <div style="margin-top:10px">
        <div style="display:flex;justify-content:space-between;font-size:var(--fs-micro);margin-bottom:4px">
          <span class="muted">综合制作进度 · ${esc(p.next_step || "")}</span>
          <b>${pct}%</b>
        </div>
        <div class="progress"><i style="width:${Math.min(100, pct)}%"></i></div>
      </div>
      <div class="pc-meta" style="margin-top:8px;display:flex;gap:10px;flex-wrap:wrap;font-size:var(--fs-micro)">
        <span>角色定妆 ${p.characters_locked || 0}/${p.characters_total || 0}</span>
        <span>关键帧 ${p.shots_generated || 0}/${p.shots_total || p.shots || 0}</span>
        <span>视频 ${p.shots_video_done || 0} 镜</span>
        <span>配音 ${p.shots_voice_done || 0} 镜</span>
        <span>${tokStr}${mediaStr ? " · " + mediaStr : ""}</span>
      </div>
      <div class="muted" style="margin-top:6px;font-size:11px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px">
        <span>创建：${fmtTime(p.created_at)}</span>
        <span>更新：${fmtTime(p.updated_at || p.last_run_at)}</span>
      </div>
    </div></div>`;
}

/* ---------- 项目列表 ---------- */
function fmtDur(sec) {
  sec = Number(sec || 0);
  if (!sec) return "—";
  const m = Math.floor(sec / 60), s = Math.round(sec % 60);
  return s ? `${m} 分 ${s} 秒` : `${m} 分钟`;
}
function bufToB64(buf) {
  const bytes = new Uint8Array(buf); let s = ""; const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk)
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  return btoa(s);
}
async function importNovelFile(file) {
  const st = $("#novel_status");
  if (!file) return;
  if (!/\.txt$/i.test(file.name) && file.type && !/text/.test(file.type))
    return toast("请选择 TXT 文件");
  if (file.size > 10 * 1024 * 1024) return toast("文件超过 10 MB");
  if (st) st.textContent = "正在解析…";
  try {
    const b64 = bufToB64(await file.arrayBuffer());
    const d = await api("/api/novels/import", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename: file.name, content_b64: b64 }) });
    window._NOVEL = d;
    const t = $("#pf_title"), a = $("#pf_author"), w = $("#pf_words");
    const c = $("#pf_chapters"), l = $("#pf_logline"), g = $("#pf_genre");
    if (t && (!t.value.trim() || t.dataset.auto === "1")) { t.value = d.title || ""; t.dataset.auto = "1"; }
    if (a && (!a.value.trim() || a.dataset.auto === "1")) { a.value = d.author || ""; a.dataset.auto = "1"; }
    if (w && d.words_wan != null) w.value = d.words_wan;
    if (c && d.chapters != null) c.value = d.chapters;
    if (l && !l.value.trim()) l.value = d.logline || "";
    if (g && d.inferred_genre && (!g.value.trim() || g.value === "悬疑" || g.dataset.auto === "1")) {
      g.value = d.inferred_genre; g.dataset.auto = "1";
    }
    if (st) st.innerHTML = `已导入《${esc(d.title)}》 · ${d.chapters} 章 · ${d.words_wan >= 0.1 ? d.words_wan : "<0.1"} 万字 · 识别题材：${esc(d.inferred_genre || "都市/剧情")} · ${esc(d.encoding)} · ${esc(d.filename)}`;
    refreshFormatRec();
  } catch (e) {
    if (st) st.textContent = "导入失败：" + e.message;
    toast("小说导入失败：" + e.message);
  }
}
let _recSeq = 0, _recTimer = null, _source = "original";
function scheduleFormatRec() { clearTimeout(_recTimer); _recTimer = setTimeout(refreshFormatRec, 250); }
function pickSource(kind) {
  _source = kind;
  const st = $("#pf_source_type"), sm = $("#pf_source_method");
  if (st) st.value = kind === "original" ? "original" : "novel";
  if (sm) sm.value = kind;
  $$(".source-card").forEach(c => c.classList.toggle("on", c.dataset.source === kind));
  const sec = $("#novel_section");
  if (sec) sec.classList.toggle("hide", kind === "original");
  const imp = $("#txt_import");
  if (imp) imp.classList.toggle("hide", kind !== "txt");
  const title = $("#pf_title");
  if (title) title.placeholder = kind === "original" ? "片名" : "片名 / 小说名";
  const no = $("#section_format_no");
  if (no) no.textContent = kind === "original" ? "3" : "4";
  updateCreateSummary();
  refreshFormatRec();
}
let _recipe = "";
let _qualityTier = "commercial_hybrid";
function pickQualityTier(tid) {
  const tiers = (window._FMTS && window._FMTS.quality_tiers) || [];
  const t = tiers.find(x => x.id === tid);
  _qualityTier = t ? t.id : (tid || "commercial_hybrid");
  const hid = $("#pf_quality_tier");
  if (hid) hid.value = _qualityTier;
  $$("#pf_qtier_grid .source-card").forEach(c => c.classList.toggle("on", c.dataset.qtier === _qualityTier));
  updateCreateSummary();
}
function pickProductionRecipe(rid) {
  const recs = (window._FMTS && window._FMTS.production_recipes) || [];
  const rec = recs.find(r => r.id === rid);
  _recipe = rec ? rec.id : "";
  const hid = $("#pf_recipe");
  if (hid) hid.value = _recipe;
  $$("#pf_recipe_grid .source-card").forEach(c => c.classList.toggle("on", c.dataset.recipe === _recipe));
  if (rec && rec.defaults) {
    const d = rec.defaults;
    const setVal = (id, val) => { const el = $("#" + id); if (el && val) el.value = val; };
    setVal("pf_genre", d.genre);
    setVal("pf_rating", d.rating);
    setVal("pf_style_key", d.style_key);
    setVal("pf_aesthetic", d.aesthetic_preset);
    setVal("pf_pacing", d.narrative_pacing);
    setVal("pf_audio_mode", d.audio_mode);
    setVal("pf_aspect", d.aspect);
    scheduleFormatRec();
  }
  updateCreateSummary();
}
function updateCreateSummary() {
  const set = (id, v) => { const e = $("#" + id); if (e) e.textContent = v; };
  const title = (($("#pf_title") || {}).value || "").trim();
  set("sum_title", title || "未命名项目");
  set("sum_source", { original: "原创剧本", txt: "小说 TXT 导入", link: "小说链接" }[_source] || "原创剧本");
  const recs = (window._FMTS && window._FMTS.production_recipes) || [];
  const curRec = recs.find(r => r.id === _recipe);
  set("sum_recipe", curRec ? curRec.name.split("（")[0] : "自定义自由组合");
  const qtiers = (window._FMTS && window._FMTS.quality_tiers) || [];
  const curQt = qtiers.find(t => t.id === _qualityTier);
  set("sum_quality_tier", curQt ? curQt.label.replace(/（默认推荐）|（默认）/, "") : "番茄商业混动档");
  const aesEl = $("#pf_aesthetic");
  set("sum_aesthetic", aesEl && aesEl.selectedOptions[0] ? aesEl.selectedOptions[0].textContent.replace(/^审美宪章：/, "") : "—");
  const pacEl = $("#pf_pacing");
  set("sum_pacing", pacEl && pacEl.selectedOptions[0] ? pacEl.selectedOptions[0].textContent.split("（")[0] : "—");
  const sel = $("#pf_platform");
  set("sum_platform", sel && sel.selectedOptions[0] ? sel.selectedOptions[0].textContent : "—");
  const eps = ($("#pf_eps") || {}).value || "—";
  const secs = Number(($("#pf_secs") || {}).value || 0);
  set("sum_format", eps === "—" ? "—" : `${eps} 集 × ${fmtDur(secs)}`);
  set("sum_aspect", ($("#pf_aspect") || {}).value || "—");
}
async function refreshFormatRec() {
  const box = $("#fmtbox"); if (!box) return;
  const seq = ++_recSeq;
  const srcType = ($("#pf_source_type") || {}).value || "original";
  const body = {
    platform_key: ($("#pf_platform") || {}).value || "hongguo",
    source_type: srcType,
    words_wan: Number(($("#pf_words") || {}).value || 0),
    chapters: Number(($("#pf_chapters") || {}).value || 0),
    char_count: (srcType === "novel" && window._NOVEL && window._NOVEL.char_count) ? Number(window._NOVEL.char_count) : 0,
    genre: ($("#pf_genre") || {}).value || "",
  };
  box.innerHTML = `<span class="muted">正在获取分集建议…</span>`;
  try {
    const d = await api("/api/formats/recommend", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (seq !== _recSeq || !$("#fmtbox")) return;
    const f = d.hit_formula || {};
    box.innerHTML = `<div class="rec-head"><span class="pill gold">${esc(d.platform)}</span>
        <b>${d.episodes} 集 × ${fmtDur(d.episode_seconds)}</b>
        <span class="muted">${d.season_minutes} 分钟/季 · ${esc(d.aspect)}</span></div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:6px">${esc(d.reason)}</div>
      ${f.name ? `<div class="muted" style="font-size:var(--fs-sm);margin-top:6px">爆款配方：<b>${esc(f.name)}</b> · ${esc(f.desc)}</div>` : ""}
      ${(d.hook_types || []).length ? `<div class="muted" style="font-size:var(--fs-sm);margin-top:4px">前 3 秒钩子：${d.hook_types.map(h => esc(h.type)).join(" / ")}</div>` : ""}`;
    const eps = $("#pf_eps"), secs = $("#pf_secs"), asp = $("#pf_aspect");
    if (eps) eps.value = d.episodes;
    if (secs) secs.value = d.episode_seconds;
    if (asp) asp.value = d.aspect;
    $$("#pf_tier_grid .tier-btn").forEach(b => b.classList.toggle("on", Number(b.dataset.tierEp) === Number(d.episodes)));
    updateCreateSummary();
  } catch (e) {
    if (seq === _recSeq) box.innerHTML = `<span style="color:var(--bad)">建议加载失败：${esc(e.message)}</span>`;
  }
}
function projectCreateBody(platformOpts, fmts) {
  const recipes = (fmts && fmts.production_recipes) || [];
  const qtiers = (fmts && fmts.quality_tiers) || [
    { id: "commercial_hybrid", label: "番茄商业混动档（默认推荐）", badge: "默认 · 省 80% 顶流画质", tagline: "Gemini/Seedream 电影级母图 + 30% 爆点 720P I2V 超分 + 70% 1080P 动态漫", cost_range_zh: "约 ¥18–32 / 集（500 集约 ¥1–1.5 万）" },
    { id: "hd_flagship", label: "不差钱 · 全量高清顶流档", badge: "100% 真视频 · 1080P", tagline: "全集 100% 镜头原生 1080P 三模型混编 + 2 抽 1 选美 + 全量自愈", cost_range_zh: "约 ¥140–250 / 集（高预算精品样片）" },
    { id: "standard_draft", label: "经济全动态档", badge: "100% 720P · 省 70%", tagline: "全镜头 720P 单主方案 + 精准控秒", cost_range_zh: "约 ¥40–60 / 集（全动态省钱档）" },
    { id: "animatic_preview", label: "零视频费动态漫档", badge: "0 视频 Token · ¥10/集", tagline: "1080P 精修关键帧 + 真实配音 + 电影缓动推拉 + 字幕", cost_range_zh: "约 ¥6–12 / 集（测款省 95%）" },
  ];
  const qtierCards = qtiers.map(t => `
    <div class="source-card ${t.id === "commercial_hybrid" ? "on" : ""}" data-qtier="${esc(t.id)}" onclick="pickQualityTier('${esc(t.id)}')">
      <b>${esc(t.label)}</b>
      <small style="color:${t.id === "commercial_hybrid" ? "var(--ok)" : (t.id === "hd_flagship" ? "var(--accent)" : "var(--dim)")};font-weight:500">${esc(t.badge || "")} · ${esc(t.cost_range_zh || "")}</small>
      <small>${esc(t.tagline || "")}</small>
    </div>`).join("");
  const aesOpts = ((fmts && fmts.aesthetic_presets) || [
    { key: "pixar_cute_3d", label: "皮克斯/追光萌系治愈电影 3D" },
    { key: "guoman_handsome_3d", label: "追光/红果爆款高颜值国漫 3D" },
    { key: "anime_cinematic_2d", label: "新海诚/电影级精品日漫 2D" },
    { key: "live_action_drama", label: "高颜值真人影视短剧" },
  ]).map(a => `<option value="${esc(a.key)}">审美宪章：${esc(a.label)}</option>`).join("");
  const pacOpts = ((fmts && fmts.narrative_pacings) || [
    { key: "fast_hook", label: "红果极速爆款节奏（1.8–2.8s 快切 · 强钩子强反转）" },
    { key: "warm_engaging", label: "治愈灵动节奏（2.5–3.5s · 情绪自然流畅）" },
    { key: "cinematic_beat", label: "电影剧场节奏（3.0–4.2s · 氛围光影与情绪递进）" },
  ]).map(p => `<option value="${esc(p.key)}">${esc(p.label)}</option>`).join("");
  const recipeCards = recipes.map(r => `
    <div class="source-card" data-recipe="${esc(r.id)}" onclick="pickProductionRecipe('${esc(r.id)}')">
      <b>${esc(r.name)}</b>
      <small style="color:var(--accent);font-weight:500">${esc(r.badge || "")}</small>
      <small>${esc(r.desc || "")}</small>
    </div>`).join("");
  return `<div class="create-layout">
    <form class="create-form" id="pf">
      <input type="hidden" name="source_type" id="pf_source_type" value="original">
      <input type="hidden" name="source_method" id="pf_source_method" value="original">
      <input type="hidden" name="production_recipe" id="pf_recipe" value="">
      <input type="hidden" name="quality_tier" id="pf_quality_tier" value="commercial_hybrid">

      <section class="form-section">
        <div class="section-head"><span class="section-no">1</span>
          <div><h2>来源</h2><p>选择内容从哪里开始</p></div></div>
        <div class="source-cards">
          <div class="source-card on" data-source="original" onclick="pickSource('original')">
            <b>原创剧本</b><small>已有故事，直接立项</small></div>
          <div class="source-card" data-source="txt" onclick="pickSource('txt')">
            <b>导入小说 TXT</b><small>自动识别章节、字数、作者与编码</small></div>
          <div class="source-card" data-source="link" onclick="pickSource('link')">
            <b>小说链接</b><small>登记原著链接与授权信息（不抓取内容）</small></div>
        </div>
      </section>

      ${recipeCards ? `<section class="form-section">
        <div class="section-head"><span class="section-no">★</span>
          <div><h2>创作母版（一键定调 · 视觉审美与叙事节奏可独立微调）</h2>
          <p>选择爆款方向自动联动题材、萌系/高颜值审美宪章、剪辑节奏、配乐与音画驱动，后续仍可自由覆盖</p></div></div>
        <div class="source-cards" id="pf_recipe_grid" style="grid-template-columns:repeat(auto-fill,minmax(220px,1fr))">${recipeCards}</div>
      </section>` : ""}

      <section class="form-section">
        <div class="section-head"><span class="section-no">⚡</span>
          <div><h2>画质与成本流水线（默认番茄商业混动省 80% · 不差钱一键切全高清）</h2>
          <p>默认启用「商业混动」（Gemini / Seedream 锁死 1080P 母图 + 30% 爆点 720P→1080P 真视频 + 70% 1080P 动态漫，约 ¥18–32/集）；预算充裕时可一键切换全高清 100% 真视频，或切零视频费动态漫预演</p></div></div>
        <div class="source-cards" id="pf_qtier_grid" style="grid-template-columns:repeat(auto-fill,minmax(240px,1fr))">${qtierCards}</div>
      </section>

      <section class="form-section">
        <div class="section-head"><span class="section-no">2</span>
          <div><h2>基本信息</h2><p>片名、一句话故事与题材</p></div></div>
        <div class="row2">
          <input name="title" id="pf_title" placeholder="片名" required maxlength="128">
          <input name="logline" id="pf_logline" placeholder="一句话故事（logline，必填 ≤120 字）" required maxlength="120">
        </div>
        <div class="row2">
          <input name="genre" id="pf_genre" placeholder="题材" value="悬疑" oninput="scheduleFormatRec()">
          <select name="rating" id="pf_rating"><option>全龄</option><option selected>12+</option><option>16+</option></select>
        </div>
      </section>

      <section class="form-section hide" id="novel_section">
        <div class="section-head"><span class="section-no">3</span>
          <div><h2>原著</h2><p>导入 TXT 自动解析，或登记原著链接</p></div></div>
        <label class="import-box" id="txt_import">
          <input type="file" id="pf_novel_file" accept=".txt,text/plain" class="hide">
          <b>导入小说 TXT</b>
          <small>自动识别章节、字数、作者与编码（UTF-8 / GBK）· 上限 10 MB · 也可拖拽到此处</small>
          <span id="novel_status" class="muted" style="font-size:var(--fs-sm)"></span>
        </label>
        <div class="row2">
          <input name="author" id="pf_author" placeholder="原著作者">
          <input name="source_url" id="pf_source_url" placeholder="原著链接 / 授权编号（可选）">
        </div>
        <div class="row2">
          <input name="words_wan" id="pf_words" type="number" min="0.1" step="0.1" placeholder="原作字数（万字）" oninput="scheduleFormatRec()">
          <input name="chapters" id="pf_chapters" type="number" min="1" step="1" placeholder="原作章节数" oninput="scheduleFormatRec()">
        </div>
        <div class="muted" style="font-size:var(--fs-sm)">小说链接仅作授权登记，系统不会抓取链接内容；如需自动解析章节，请使用 TXT 导入。</div>
      </section>

      <section class="form-section">
        <div class="section-head"><span class="section-no" id="section_format_no">4</span>
          <div><h2>双轴微调（视觉审美 × 叙事节奏）与分集规模</h2><p>支持独立替换视觉皮肤与剪辑节奏，并一键设定 1–500 集商业短剧规模</p></div></div>
        <div class="row2">
          <select name="platform_key" id="pf_platform" onchange="refreshFormatRec()">${platformOpts}</select>
          <select name="init_style_key" id="pf_style_key">
            <option value="guoman_3d">视觉底模：国漫 3D 电影 CG（抗撞脸 · 推荐）</option>
            <option value="stylized_25d">视觉底模：2.5D 半厚涂电影插画</option>
            <option value="anime_cyber">视觉底模：赛博高精二次元</option>
            <option value="east_asian_original">视觉底模：东亚原创实拍写实</option>
          </select>
        </div>
        <div class="grid3" style="margin-top:8px">
          <label class="fld"><small>视觉审美宪章（皮肤层解耦）</small><select name="aesthetic_preset" id="pf_aesthetic">${aesOpts}</select></label>
          <label class="fld"><small>叙事剪辑节奏（节奏层解耦）</small><select name="narrative_pacing" id="pf_pacing">${pacOpts}</select></label>
          <label class="fld"><small>音画主权模式</small><select name="audio_mode" id="pf_audio_mode">
            <option value="tts_r2v" selected>全模态音频驱动 R2V（精准童声/大叔声+口型）</option>
            <option value="first_frame_native">首帧锁死 · 原生音画（连贯优先）</option>
          </select></label>
        </div>
        <div class="rec-box" id="fmtbox"><span class="muted">正在获取分集建议…</span></div>
        <div style="margin:10px 0 4px;font-size:12px;color:var(--dim)">分集快捷档位（覆盖短篇单集到长篇 500 集，点选自动填入集数与建议时长）</div>
        <div class="tier-grid" id="pf_tier_grid">
          ${[[1, 90, "短篇单集"], [3, 120, "迷你短剧"], [20, 120, "试播迷你季"], [60, 120, "标准竖屏季"], [100, 150, "红果百集季"], [300, 180, "十万字大季"], [500, 180, "二十万字500集"]].map(([ep, sec, lbl]) =>
            `<button type="button" class="tier-btn" data-tier-ep="${ep}" onclick="pickSeasonTier(${ep},${sec})"><b>${ep} 集</b><small>${lbl} · ${sec < 120 ? sec + "秒" : Math.round(sec / 60) + "分"}</small></button>`).join("")}
        </div>
        <div class="grid3" style="margin-top:10px">
          <label class="fld"><small>分集数（1–600）</small><input name="episodes" id="pf_eps" type="number" min="1" max="600" value="6"></label>
          <label class="fld"><small>每集时长（秒 · 推荐 120/180/240）</small><input name="episode_seconds" id="pf_secs" type="number" min="15" max="2700" step="15" value="1800"></label>
          <label class="fld"><small>画幅</small><select name="aspect" id="pf_aspect">
            <option value="9:16">9:16 竖屏</option><option value="16:9">16:9 横屏</option><option value="2.39:1">2.39:1 宽银幕</option></select></label>
        </div>
      </section>
    </form>

    <aside class="create-aside">
      <div class="summary-card">
        <div class="summary-eyebrow">项目摘要</div>
        <h3 id="sum_title">未命名项目</h3>
        <div class="summary-rows">
          <div><span>来源</span><b id="sum_source">原创剧本</b></div>
          <div><span>画质流水线</span><b id="sum_quality_tier">番茄商业混动档</b></div>
          <div><span>创作母版</span><b id="sum_recipe">自定义自由组合</b></div>
          <div><span>审美宪章</span><b id="sum_aesthetic">—</b></div>
          <div><span>叙事节奏</span><b id="sum_pacing">—</b></div>
          <div><span>平台</span><b id="sum_platform">—</b></div>
          <div><span>分集</span><b id="sum_format">—</b></div>
          <div><span>画幅</span><b id="sum_aspect">—</b></div>
        </div>
        <div class="summary-actions">
          <button class="btn" type="submit" form="pf" id="pf_submit">创建立项</button>
          <button class="btn ghost" onclick="go('projects')">取消</button>
        </div>
        <div class="muted summary-note">创建后推荐先点「🎨 先锁资产把关」确认角色颜值、场景与核心道具，再一键批量出片。</div>
      </div>
    </aside>
  </div>`;
}
function pickSeasonTier(ep, sec) {
  const e = $("#pf_eps"), s = $("#pf_secs"), a = $("#pf_aspect");
  if (e) e.value = String(ep);
  if (s) s.value = String(sec);
  if (a && ep >= 20) a.value = "9:16";
  $$("#pf_tier_grid .tier-btn").forEach(b => b.classList.toggle("on", Number(b.dataset.tierEp) === ep));
  updateCreateSummary();
}
function wireProjectForm(pf) {
  if (!pf) return;
  const fInput = $("#pf_novel_file");
  if (fInput) fInput.onchange = e => { const f = e.target.files[0]; if (f) importNovelFile(f); e.target.value = ""; };
  const drop = $("#txt_import");
  if (drop) {
    ["dragover", "dragenter"].forEach(ev => drop.addEventListener(ev, e => {
      e.preventDefault(); drop.classList.add("drag");
    }));
    ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => {
      e.preventDefault(); drop.classList.remove("drag");
    }));
    drop.addEventListener("drop", e => { const f = e.dataTransfer.files[0]; if (f) importNovelFile(f); });
  }
  pf.onsubmit = async e => {
    e.preventDefault();
    if (_source === "txt" && !window._NOVEL)
      return toast("请先导入 TXT，或选择「小说链接」手动填写");
    const fd = new FormData(e.target);
    const b = {};
    fd.forEach((v, k) => { if (String(v).trim() !== "") b[k] = v; });
    ["episodes", "episode_seconds"].forEach(k => { if (b[k] !== undefined) b[k] = Number(b[k]); });
    const sel = $("#pf_platform");
    b.platform = sel && sel.selectedOptions[0] ? sel.selectedOptions[0].textContent : (b.platform_key || "红果漫剧");
    const initStyleKey = b.init_style_key || "";
    const recipeId = b.production_recipe || "";
    const qualityTier = b.quality_tier || _qualityTier || "commercial_hybrid";
    const aesPreset = b.aesthetic_preset || "";
    const pacingKey = b.narrative_pacing || "";
    const audioMode = b.audio_mode || "";
    delete b.init_style_key; delete b.production_recipe; delete b.quality_tier; delete b.aesthetic_preset;
    delete b.narrative_pacing; delete b.audio_mode;
    const creativeMeta = {
      style_key: initStyleKey || "guoman_3d",
      quality_tier: qualityTier,
      ...(recipeId ? { production_recipe: recipeId } : {}),
      ...(aesPreset ? { aesthetic_preset: aesPreset } : {}),
      ...(pacingKey ? { narrative_pacing: pacingKey } : {}),
      ...(audioMode ? { audio_mode: audioMode } : {}),
    };
    if (b.source_type === "novel") {
      const nv = window._NOVEL || {};
      b.source_meta = { ...creativeMeta, title: b.title, author: b.author || nv.author || "",
        words_wan: Number(b.words_wan || 0) || null,
        chapters: Number(b.chapters || 0) || null, source_url: b.source_url || "",
        novel_id: nv.novel_id || null, method: b.source_method || "link" };
      if (nv.filename) b.source_meta.filename = nv.filename;
    } else {
      b.source_meta = creativeMeta;
    }
    delete b.author; delete b.words_wan; delete b.chapters; delete b.source_url;
    delete b.source_method;
    if (!b.minutes) b.minutes = Math.max(1, Math.round((b.episode_seconds || 1800) / 60));
    const btn = $("#pf_submit") || pf.querySelector("button[type=submit]");
    withLoading(btn, async () => {
      const d = await api("/api/dramas", { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
      toast(`立项成功 · ${d.package.episodes} 集 × ${fmtDur(d.episode_seconds)}`);
      go("project:" + d.id);
    });
  };
}
async function viewProjectCreate() {
  let fmts = { platforms: {} };
  try { fmts = await api("/api/formats"); } catch (e) {}
  window._FMTS = fmts;
  window._NOVEL = null;
  const platformOpts = Object.entries(fmts.platforms || {}).map(([k, v]) =>
    `<option value="${esc(k)}">${esc(v.name)}</option>`).join("");
  setMain({
    title: "新建项目",
    top: `<div class="right"><button class="btn ghost sm" onclick="go('projects')">返回项目</button></div>`,
    body: projectCreateBody(platformOpts, fmts),
  }, true);
  const pf = $("#pf");
  wireProjectForm(pf);
  pf.addEventListener("input", updateCreateSummary);
  pf.addEventListener("change", updateCreateSummary);
  pickSource("original");
  pickQualityTier("commercial_hybrid");
  if ((fmts.production_recipes || []).length) {
    pickProductionRecipe(fmts.production_recipes[0].id);
  } else {
    refreshFormatRec();
  }
}
const PROJS = { items: [], total: 0, page: 1, pages: 1, limit: 30, q: "", sort: "id" };
let _projListTimer = null;
function scheduleProjectSearch() { PROJS.page = 1; clearTimeout(_projListTimer); _projListTimer = setTimeout(reloadProjectsList, 300); }
function changeProjectSort() { PROJS.page = 1; reloadProjectsList(); }
async function viewProjects() {
  let fmts = { platforms: {} };
  try { fmts = await api("/api/formats"); } catch (e) {}
  window._FMTS = fmts;
  PROJS.page = 1; PROJS.q = ""; PROJS.sort = "id";
  await reloadProjectsList();
}
async function reloadProjectsList() {
  const q = $("#psearch"); if (q) PROJS.q = q.value || "";
  const s = $("#psort"); if (s) PROJS.sort = s.value || "id";
  const params = new URLSearchParams({ limit: String(PROJS.limit),
    offset: String((PROJS.page - 1) * PROJS.limit), sort: PROJS.sort });
  if (PROJS.q) params.set("q", PROJS.q);
  let d;
  try { d = await api("/api/dramas?" + params.toString()); }
  catch (e) { toast("项目加载失败：" + e.message); return; }
  PROJS.items = d.items || [];
  PROJS.total = d.total || 0;
  PROJS.pages = Math.max(1, Math.ceil(PROJS.total / PROJS.limit));
  renderProjects();
}
async function projectsGoPage(n) {
  if (n < 1 || n > PROJS.pages || n === PROJS.page) return;
  PROJS.page = n;
  await reloadProjectsList();
}
function renderProjects() {
  const ae = document.activeElement;
  const focusId = ae && ae.id ? ae.id : null;
  const selStart = ae && typeof ae.selectionStart === "number" ? ae.selectionStart : null;
  setMain({
    title: "项目",
    top: `<div class="right">${PROJS.total ? `<button class="btn sm" onclick="go('new-project')">新建项目</button>` : ""}</div>`,
    body: `
    <div class="toolbar list-toolbar">
      <input id="psearch" placeholder="搜索片名 / logline / 题材" style="max-width:260px" value="${esc(PROJS.q)}" oninput="scheduleProjectSearch()">
      <select id="psort" style="max-width:170px" onchange="changeProjectSort()">
        <option value="id" ${PROJS.sort === "id" ? "selected" : ""}>按创建时间</option>
        <option value="progress" ${PROJS.sort === "progress" ? "selected" : ""}>按制作进度</option>
        <option value="title" ${PROJS.sort === "title" ? "selected" : ""}>按片名</option>
        <option value="deliverable" ${PROJS.sort === "deliverable" ? "selected" : ""}>可交付优先</option></select>
      <span class="muted" style="font-size:var(--fs-sm)">共 ${PROJS.total} 个</span>
      <div style="display:flex;gap:4px;margin-left:auto">
        <button class="btn ghost sm" id="viewlist" onclick="setProjView('list')">列表</button>
        <button class="btn ghost sm" id="viewboard" onclick="setProjView('board')">看板</button>
      </div>
    </div>
    <div id="plist">${PROJS.items.length ? projectTable(PROJS.items) : ""}</div>
    <div id="pboard" class="hide"></div>
    <div id="projpager">${PROJS.pages > 1 ? pagerBar(PROJS, "projectsGoPage") : ""}</div>
    ${PROJS.total ? "" : `<div class="card empty">${ico("film")}<div>${PROJS.q ? "无匹配项目" : "还没有项目"}</div>
      ${PROJS.q ? "" : `<div style="margin-top:14px"><button class="btn" onclick="seedDemo()">创建示例项目</button>
      <button class="linkbtn" style="margin-left:14px" onclick="go('new-project')">手动立项</button></div>`}</div>`}`,
  }, true);
  setProjView(PROJ_VIEW);
  if (focusId) {
    const el = document.getElementById(focusId);
    if (el) {
      el.focus();
      if (selStart !== null) { try { el.setSelectionRange(selStart, selStart); } catch (e) {} }
    }
  }
}

/* 异步按钮 loading 封装：执行期间禁用并显示"处理中…" */
async function withLoading(btn, fn) {
  if (!btn) return fn();
  const old = btn.innerHTML, dis = btn.disabled;
  btn.disabled = true; btn.dataset.loading = "1";
  btn.innerHTML = `<span class="spin"></span>处理中…`;
  try { return await fn(); }
  catch (e) { toast("操作失败：" + e.message); }
  finally { btn.disabled = dis; btn.innerHTML = old; delete btn.dataset.loading; }
}

let PROJ_VIEW = "list";
function setProjView(v) {
  PROJ_VIEW = v;
  const list = $("#plist"), board = $("#pboard"), pager = $("#projpager");
  if (list) list.classList.toggle("hide", v !== "list");
  if (board) board.classList.toggle("hide", v !== "board");
  if (pager) pager.classList.toggle("hide", v !== "list");
  if ($("#viewlist")) $("#viewlist").classList.toggle("acc", v === "list");
  if ($("#viewboard")) $("#viewboard").classList.toggle("acc", v === "board");
  if (v === "board") renderBoard();
}
function lifecycleActions(p) {
  const lc = p.lifecycle || "立项";
  const id = p.id;
  const b = (status, label, ghost) => `<button class="btn ${ghost ? "ghost " : ""}sm" onclick="event.stopPropagation();setLifecycle(${id},'${status}','${label}')">${label}</button>`;
  if (lc === "归档") return b("draft", "恢复", true);
  const acts = [];
  if (lc === "立项" || lc === "制作中" || lc === "可交付") acts.push(b("pending_review", "提交审核", true));
  if (lc === "待审") acts.push(b("delivered", "标记交付", false));
  acts.push(b("archived", "归档", true));
  return acts.join("");
}
async function renderBoard() {
  const box = $("#pboard"); if (!box) return;
  box.innerHTML = `<div class="skeleton" style="height:180px"></div>`;
  let d;
  try { d = await api("/api/dramas?limit=200&offset=0&sort=id"); }
  catch (e) { box.innerHTML = `<div class="card empty">看板加载失败：${esc(e.message)}</div>`; return; }
  const list = d.items || [];
  const order = ["立项", "制作中", "可交付", "待审", "已交付", "归档"];
  const col = (name) => `<div class="board-col"><div class="board-col-t">${name}<span class="muted">${list.filter(p => (p.lifecycle || "立项") === name).length}</span></div>
    <div class="board-cards">${list.filter(p => (p.lifecycle || "立项") === name).map(p =>
      `<div class="board-card" onclick="go('project:${p.id}')"><div class="bc-title">${esc(p.title)}</div>
        <div class="bc-meta">${p.episodes || 6} 集 · ${p.shots || 0} 镜</div>
        <div class="bc-actions">${lifecycleActions(p)}</div></div>`).join("") || `<div class="muted" style="font-size:var(--fs-meta);padding:6px 2px">—</div>`}</div></div>`;
  box.innerHTML = `<div class="board">${order.map(col).join("")}</div>
    <div class="muted" style="font-size:var(--fs-sm);margin-top:10px">看板最多显示最近 200 个项目${d.total > list.length ? "（共 " + d.total + " 个，更多请用列表搜索）" : ""}。翻页请切回列表。</div>`;
}
async function setLifecycle(id, status, label) {
  try {
    await api("/api/dramas/" + id + "/lifecycle", { method: "PATCH",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status }) });
    toast("已" + (label || "更新"));
    if (PROJ_VIEW === "board") renderBoard(); else await reloadProjectsList();
  } catch (e) { toast("操作失败：" + e.message); }
}

