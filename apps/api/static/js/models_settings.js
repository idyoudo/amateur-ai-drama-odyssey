// AADO Models & Settings: M17 multi-vendor studio, smart routing, cost ledger & settings
/* ---------- 模型 ---------- */
const MODELS = { data: null, me: {} };
const MODEL_KIND_META = {
  text: ["文本 / 剧本", "剧本、大纲、对白与结构分析", "doc"],
  image: ["图像生成", "定妆、参考图、关键帧", "frame"],
  video: ["视频生成", "镜头画面与动态（自带现场声，不含配乐音效）", "film"],
  tts: ["语音合成", "角色配音与旁白（只出声音，不管嘴型）", "wave"],
  music: ["音乐 / 音效", "配乐、音效与环境声（独立于画面生成）", "music"],
  lipsync: ["口型同步", "用配音修嘴型（只改嘴部，不改画面）", "face"],
};
const MODEL_KIND_DUTY = {
  text: "写剧本、大纲、对白与提示词；只出文字。",
  image: "出定妆照、参考图与关键帧；只出静帧，不负责运动。",
  video: "把关键帧/参考图变成镜头画面；自带现场氛围声，但不含配乐和设计过的音效。",
  tts: "把台词变成角色声音；只出声音，画面里的嘴由口型环节负责。",
  music: "配乐 Cue、音效与环境床；按剪辑后的时间线铺，不属于任何单条镜头。",
  lipsync: "用配音修已生成镜头里的嘴型；只改嘴部区域，不改画面内容与表演。",
};
async function viewModels() {
  window._CURRENT_VIEW = "models";
  try {
    const [d, me, us] = await Promise.all([
      api("/api/models/config"),
      api("/api/auth/me").catch(() => ({})),
      api("/api/usage/summary").catch(() => ({})),
    ]);
    MODELS.data = d;
    MODELS.me = me || {};
    MODELS.usage = us || {};
  } catch (e) {
    return setMain({ title: "模型与预算", body: `<div class="card empty">模型配置加载失败：${esc(e.message)}
      <div style="margin-top:12px"><button class="btn" onclick="viewModels()">重试</button></div></div>` });
  }
  renderModels();
}
async function reloadModels() {
  MODELS.data = await api("/api/models/config");
  renderModels();
}
function modelProviderById(id) {
  const all = (MODELS.data || {}).providers || {};
  for (const kind of Object.keys(all)) {
    const hit = all[kind].find(p => p.id === id);
    if (hit) return hit;
  }
  return null;
}
const MODEL_ADD = { kind: "", q: "", group: "全部", selected: null, list: [] };
async function viewModelAdd(kind) {
  if (!MODEL_KIND_META[kind]) {
    return setMain({ title: "添加提供商", body: `<div class="card empty">未知模型类型
      <div style="margin-top:12px"><button class="btn" onclick="go('models')">返回模型配置</button></div></div>` });
  }
  try {
    const [d, me] = await Promise.all([
      api("/api/models/config"),
      api("/api/auth/me").catch(() => ({})),
    ]);
    MODELS.data = d;
    MODELS.me = me || {};
  } catch (e) {
    return setMain({ title: "添加提供商", body: `<div class="card empty">模型配置加载失败：${esc(e.message)}
      <div style="margin-top:12px"><button class="btn" onclick="viewModelAdd('${esc(kind)}')">重试</button></div></div>` });
  }
  MODEL_ADD.kind = kind; MODEL_ADD.q = ""; MODEL_ADD.group = "全部"; MODEL_ADD.selected = null;
  renderModelAdd();
}
function modelAddFiltered() {
  const presets = ((MODELS.data || {}).presets || {})[MODEL_ADD.kind] || [];
  const q = MODEL_ADD.q.trim().toLowerCase();
  return presets.filter(p => {
    if (MODEL_ADD.group !== "全部" && (p.group || "") !== MODEL_ADD.group) return false;
    if (!q) return true;
    return [p.vendor, p.model, p.site, p.note, p.api_url].some(
      x => String(x || "").toLowerCase().includes(q));
  });
}
function modelAddCards(list) {
  const custom = `<div class="prov-card ${MODEL_ADD.selected === null ? "on" : ""}" onclick="modelAddPick('custom')">
    <div class="prov-logo">＋</div>
    <div class="prov-main"><b>自定义配置</b><span>不在目录中的厂商：手动填写地址与模型</span></div>
    <span class="prov-tag">自定义</span></div>`;
  const cards = list.map((p, i) => `<div class="prov-card ${MODEL_ADD.selected && MODEL_ADD.selected.vendor === p.vendor ? "on" : ""}" onclick="modelAddPick(${i})">
    <div class="prov-logo">${esc(String(p.vendor || "自").replace(/[（）()]/g, "").slice(0, 2))}</div>
    <div class="prov-main"><b>${esc(p.vendor)}</b><span>${esc(p.site || "")}</span>
      ${p.note ? `<em>${esc(p.note)}</em>` : ""}</div>
    <span class="prov-tag">${esc(p.model || "")}</span></div>`).join("");
  return custom + cards;
}
function modelAddRenderGrid() {
  MODEL_ADD.list = modelAddFiltered();
  const box = $("#provgrid"); if (box) box.innerHTML = modelAddCards(MODEL_ADD.list);
  const cnt = $("#provcount");
  if (cnt) cnt.textContent = `${MODEL_ADD.list.length} 家预设 · 不在列表中的用「自定义配置」`;
}
function modelAddSearch() {
  MODEL_ADD.q = ($("#pa_q") || {}).value || "";
  modelAddRenderGrid();
}
function modelAddGroup(g) {
  MODEL_ADD.group = g;
  document.querySelectorAll(".prov-group").forEach(b =>
    b.classList.toggle("on", b.dataset.group === g));
  modelAddRenderGrid();
}
function modelAddPick(i) {
  const p = i === "custom" ? null : MODEL_ADD.list[i];
  MODEL_ADD.selected = p;
  modelAddRenderGrid();
  const set = (id, v) => { const el = $("#" + id); if (el) el.value = v || ""; };
  set("pa_name", p ? p.vendor : "");
  set("pa_model", p ? p.model : "");
  set("pa_url", p ? p.api_url : "");
  set("pa_key", "");
  const t = $("#pa_form_title");
  if (t) t.textContent = p ? "配置 · " + p.vendor : "自定义配置";
  const form = $("#pa_form");
  if (form) form.scrollIntoView({ behavior: "smooth", block: "start" });
}
async function modelAddSave() {
  const val = id => ($("#" + id) || {}).value || "";
  const body = {
    kind: MODEL_ADD.kind,
    name: val("pa_name").trim(),
    model: val("pa_model").trim(),
    api_url: val("pa_url").trim(),
    api_key: val("pa_key").trim(),
  };
  if (!body.name) return toast("先填提供商名称");
  try {
    await api("/api/models/providers", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    toast("已添加提供商");
    go("models");
  } catch (e) { toast("添加失败：" + e.message); }
}
function renderModelAdd() {
  const meta = MODEL_KIND_META[MODEL_ADD.kind];
  const groups = (MODELS.data || {}).provider_groups || ["国内厂商", "海外厂商", "第三方平台"];
  setMain({
    title: "添加提供商",
    top: `<div class="right"><button class="btn ghost sm" onclick="go('models')">返回模型配置</button></div>`,
    body: `
    <div class="prov-picker">
      <div class="prov-title">为「${esc(meta[0])}」添加提供商 <span class="pill">${esc(MODEL_ADD.kind)}</span></div>
      <p class="muted" style="font-size:var(--fs-sm);line-height:1.8;margin:8px 0 0;max-width:900px">
        从目录选择会自动填好端点与推荐模型；目录里没有的厂商，用「自定义配置」照样能接。</p>
      <input id="pa_q" class="prov-search" placeholder="搜索厂商名称或网址，例如 DeepSeek、Kimi、OpenRouter"
        value="${esc(MODEL_ADD.q)}" oninput="modelAddSearch()">
      <div class="prov-groups">
        ${["全部"].concat(groups).map(g => `<button class="btn ghost sm prov-group ${MODEL_ADD.group === g ? "on" : ""}"
          data-group="${esc(g)}" onclick="modelAddGroup('${esc(g)}')">${esc(g)}</button>`).join("")}
        <span class="muted" id="provcount"></span>
      </div>
      <div class="prov-grid" id="provgrid"></div>
    </div>
    <div class="card prov-form" id="pa_form">
      <div class="model-kind-head">
        <div class="mk-title">${ico("route")}<div><b id="pa_form_title">自定义配置</b>
          <span>名称、模型、URL 都可以自己填；不在目录里的厂商也能接入</span></div></div>
        <span class="pill">${esc(meta[0])}</span>
      </div>
      <div class="prov-form-grid">
        <label class="fld"><small>提供商名称</small><input id="pa_name" placeholder="例如 DeepSeek 官方 / 公司中转"></label>
        <label class="fld"><small>模型名</small><input id="pa_model" placeholder="例如 deepseek-chat"></label>
        <label class="fld"><small>API URL</small><input id="pa_url" placeholder="https://…"></label>
        <label class="fld"><small>API Key</small><input id="pa_key" type="password" autocomplete="new-password" placeholder="可留空"></label>
      </div>
      <div class="prov-actions"><button class="btn prov-save" onclick="modelAddSave()">保存提供商</button></div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:10px">
        第一个提供商会自动生效；已有生效项时，保存后回模型页点「设为生效」切换。</div>
    </div>`,
  }, true);
  modelAddRenderGrid();
}
const MODEL_RECS = [
  { kind: "text", first: "GPT-6 Astra / Claude Fable 5.1（质量）",
    alt: "DeepSeek V4-Pro / Qwen3-Max / Kimi K3（国内/开源）", cost: "低–高",
    why: "创意写作盲测前五是 GPT-6 Astra、Claude Fable 5.1、Claude Opus 5、GPT-6 Sol、Kimi K3；剧本量产更看中文与成本，国内主力用 DeepSeek V4-Pro 或 Qwen3-Max。" },
  { kind: "image", first: "Seedream 5.0 Pro（国内写实）",
    alt: "Nano Banana 2.1（定妆一致性）/ GPT Image 2.5（编辑与 4K）/ Qwen-Image 3（中文排版）",
    cost: "¥0.2–$0.135/张",
    why: "没有单一最好：定妆看 Nano Banana 2.1，关键帧看 Seedream 5.0 Pro，编辑/4K 看 GPT Image 2.5，中文小字看 Qwen-Image 3；Wan 2.5 只是低成本选项。DeepSeek 官方不做图像生成。" },
  { kind: "video", first: "通义万相 Wan 3.0（综合第一）",
    alt: "Seedance 2.5（一致性）/ 可灵 Kling 3/4（多镜头）/ MiniMax H3（开源）/ Veo 3.1（口播 4K）",
    cost: "高（1080p 约 $0.20/秒）",
    why: "Wan 3.0 盲测榜第一，30 秒 1080p、原生音频、最多 20 个参考素材；Seedance 2.5 最多 50 个参考素材、身份一致性最强；Kling 3/4 强在多镜头与动作；Veo 3.1 / Gemini Omni 强在口播与 4K。Prime 只买速度，不买画质。" },
  { kind: "tts", first: "Qwen-Audio-3.1-TTS-Plus（中文性价比）",
    alt: "MiniMax Speech 2.8 HD / Eleven v4 / HeyGen Voice", cost: "低–中",
    why: "Controlled Voice 榜前三：HeyGen Voice、Qwen-Audio-3.1、Eleven v4；中文短剧优先 Qwen（便宜、国内可用），角色克隆用 MiniMax，多语言用 ElevenLabs。" },
  { kind: "music", first: "ACE-Step 1.5（自托管）",
    alt: "Mureka V9（官方 API）/ Suno v6（质量）/ Lyria 3.5（低价）", cost: "低–中",
    why: "ACE-Step 1.5 是 MIT、<4GB 显存、可带人声，授权最干净；Mureka V9 官方 API 带商用授权；Suno v6 质量领先但无官方 API，商用受订阅/下载限制。" },
  { kind: "lipsync", first: "Sync.so（实拍修复）",
    alt: "HeyGen Avatar IV（口播）/ Hedra / OmniHuman 2.0（生成式）/ Kling Avatar 2.0", cost: "中–高",
    why: "实拍素材同步准确度看 Sync.so；单人口播/翻译用 HeyGen；一张图生成表演用 Hedra 或 OmniHuman；与视频同链路用 Kling Avatar。口型只对近景正脸镜开启。" },
];
const IMAGE_MATRIX = [
  { name: "GPT Image 2.5", quality: "强", consistency: "强", text: "强", edit: "强", res: "4K", speed: "中", cost: "中–高", cn: "否" },
  { name: "Nano Banana 2.1", quality: "强", consistency: "最强", text: "中", edit: "中", res: "4K", speed: "中", cost: "中", cn: "否" },
  { name: "Seedream 5.0 Pro", quality: "强", consistency: "强", text: "强", edit: "强", res: "2K", speed: "慢", cost: "中", cn: "是" },
  { name: "Seedream 5.0 Flash", quality: "中", consistency: "强", text: "强", edit: "中", res: "2K", speed: "快", cost: "低", cn: "是" },
  { name: "Qwen-Image 3.0 Pro", quality: "中–强", consistency: "弱–中", text: "最强", edit: "弱", res: "2K", speed: "中", cost: "低", cn: "是" },
  { name: "通义万相 Wan 2.5", quality: "中", consistency: "弱", text: "强", edit: "—", res: "2K", speed: "中", cost: "最低", cn: "是" },
  { name: "DeepSeek", quality: "—", consistency: "—", text: "—", edit: "—", res: "—", speed: "—", cost: "—", cn: "是（仅文本）" },
];
const IMAGE_SCENARIOS = [
  ["定妆 / 角色设定图", "Nano Banana 2.1 → Seedream 5.0 Pro",
    "一致性优先：Nano Banana 2.1 最多 14 张参考图、可保持 4 个角色；国内合规用 Seedream 5 Pro（10 张参考图）。"],
  ["关键帧 / 写实成片", "Seedream 5.0 Pro → GPT Image 2.5",
    "Seedream 5 Pro 皮肤更自然、印刷级噪点更少；需要 4K 或更快返工用 GPT Image 2.5。"],
  ["分镜草图 / 批量抽卡", "Seedream 5.0 Flash → Qwen-Image 3 → Wan 2.5",
    "Flash 约 $0.018/张、23–28 秒；Qwen 1K/2K 同价；Wan 2.5 约 ¥0.2/张。"],
  ["海报 / 字效 / 信息图", "GPT Image 2.5 → Qwen-Image 3.0 Pro → Seedream 5 Pro",
    "GPT 文字最准；Qwen 支持 10px 中文小字且便宜；Seedream 支持 14 种语言排版。"],
  ["局部返工（服装/道具/表情）", "GPT Image 2.5 → Seedream 5.0 Pro → Nano Banana 2.1",
    "GPT 编辑漂移最小（区外约 1.1%）、43–55 秒；Seedream 支持标注框与图层但慢（130–216 秒）；Nano 适合对话式多轮修改。"],
  ["国内合规 / 数据不出境", "Seedream 5 Pro/Flash、Qwen-Image 3、Wan 2.5",
    "都在国内云上：Seedream 质量优先，Qwen 中文文字/性价比，Wan 最低成本。"],
];
const VIDEO_MATRIX = [
  { name: "Wan 3.0", quality: "强", motion: "强", consistency: "强", audio: "强", dur: "30s", res: "1080p", edit: "强", speed: "中", cost: "高（$0.20/秒 1080p）", cn: "是" },
  { name: "Wan 3.0 Prime", quality: "强", motion: "强", consistency: "强", audio: "强", dur: "30s", res: "1080p", edit: "强", speed: "快", cost: "高（$0.28/秒 1080p）", cn: "是" },
  { name: "Seedance 2.5", quality: "强", motion: "强", consistency: "最强", audio: "强", dur: "4–30s", res: "1080p", edit: "强", speed: "中", cost: "最高（约 $34/分钟）", cn: "是" },
  { name: "Kling 3 / 4", quality: "强", motion: "最强", consistency: "中–强", audio: "中", dur: "30s（4.0）", res: "4K（4.0）", edit: "中", speed: "中", cost: "中–高", cn: "是（4.0 API 待开放）" },
  { name: "MiniMax H3", quality: "强", motion: "强", consistency: "中", audio: "强", dur: "—", res: "2K", edit: "中", speed: "中", cost: "低（$4.80/分钟）", cn: "是（开放权重）" },
  { name: "Veo 3.1", quality: "强", motion: "中", consistency: "中", audio: "最强", dur: "4–8s", res: "4K", edit: "中", speed: "中", cost: "中–高", cn: "否" },
  { name: "Gemini Omni 1.1", quality: "强", motion: "强", consistency: "中", audio: "强", dur: "40s", res: "4K", edit: "强", speed: "中", cost: "中（约 $9.12/分钟）", cn: "否" },
];
const VIDEO_SCENARIOS = [
  ["综合 / 写实 / 30 秒", "Wan 3.0 → Seedance 2.5",
    "Wan 3.0 盲测榜第一：30 秒、1080p、原生音频、20 个参考素材；Seedance 2.5 身份一致性更强但更贵。"],
  ["角色 / 商品一致性", "Seedance 2.5 → Wan 3.0 → Kling 3/4",
    "Seedance 2.5 最多 30 图 + 10 视频 + 10 音频参考，运动中人脸/服装保持最好；Wan 3.0 支持 20 个多模态参考。"],
  ["多镜头 / 动作 / 转场", "Kling 3/4 → Gemini Omni 1.1 → Wan 3.0",
    "Kling 4.0 支持 30 秒一镜到底、10 关键帧、15 参考；Gemini Omni 1.1 支持 40 秒场景与帧控制。"],
  ["口播 / 对白 / 4K", "Veo 3.1 → Gemini Omni 1.1 → Wan 3.0",
    "Veo 3.1 原生音频默认开启、4K，适合口型与台词对齐；Gemini Omni 1.1 也支持 4K 与 40 秒。"],
  ["开源 / 自托管 / 低成本", "MiniMax H3 → Wan 3.0",
    "MiniMax H3 开放权重、2K、原生音频、约 $4.80/分钟；数据不出境可自托管。"],
  ["时效性 / 快速迭代", "Wan 3.0 Prime",
    "与 Wan 3.0 同画质，只买速度；等待成本高于约 40% 溢价时才值得。"],
];
const OVERVIEW_ROWS = [
  ["文本 / 剧本", "GPT-6 Astra / Claude Fable 5.1", "DeepSeek V4-Pro / Qwen3-Max / Kimi K3", "质量看海外前三；量产看中文与成本", "低–高", "部分"],
  ["图像", "Seedream 5 Pro（写实）/ Nano Banana 2.1（定妆）", "GPT Image 2.5 / Qwen-Image 3 / Wan 2.5", "定妆看一致性，关键帧看写实，字效看 GPT", "中", "部分"],
  ["视频", "Wan 3.0", "Seedance 2.5 / Kling 3-4 / Veo 3.1", "30s/1080p/音频/参考素材；一致性看 Seedance", "高", "是"],
  ["语音 TTS", "Qwen-Audio-3.1-TTS-Plus", "MiniMax Speech 2.8 HD / Eleven v4 / HeyGen Voice", "中文性价比 vs 角色克隆 vs 多语言", "低–中", "是"],
  ["音乐", "ACE-Step 1.5（授权干净）", "Mureka V9（官方 API）/ Suno v6（质量）/ Lyria 3.5", "自托管最干净；Suno 无官方 API", "低–中", "是"],
  ["口型", "Sync.so（实拍修复）", "HeyGen Avatar IV / Hedra / OmniHuman 2.0 / Kling Avatar", "实拍同步 vs 口播 vs 生成式表演", "中–高", "部分"],
];
const BUNDLES = [
  ["国内合规 / 成本优先", "DeepSeek V4-Pro + Seedream 5 Flash + Wan 3.0 + Qwen TTS + ACE-Step 1.5 + Kling Avatar 2.0", "全部国内云，成本可控；先用 Flash/标准版跑量。"],
  ["质量优先（可用海外）", "GPT-6 Astra/Claude Fable + Nano Banana 2.1/GPT Image 2.5 + Wan 3.0/Seedance 2.5 + Eleven v4 + Mureka V9/Suno v6 + Sync.so/HeyGen", "质量上限最高；注意网络、账号与授权。"],
  ["开源自托管", "Kimi K3 + Qwen-Image 3 + MiniMax H3 + CosyVoice 3/Qwen3-TTS + ACE-Step 1.5", "权重可自持、数据不出境；需要 GPU 与运维。"],
];
function viewModelGuide() {
  const cards = MODEL_RECS.map(r => {
    const meta = MODEL_KIND_META[r.kind];
    return `<div class="card">
      <div class="mk-title">${ico(meta[2])}<div><b>${esc(meta[0])}</b><span>${esc(r.kind)} · ${esc(meta[1])}</span></div></div>
      <div class="rec-rows">
        <div class="rec-row"><span class="k">负责</span><div>${esc(MODEL_KIND_DUTY[r.kind] || "")}</div></div>
        <div class="rec-row"><span class="k">首选</span><div><b>${esc(r.first)}</b></div></div>
        <div class="rec-row"><span class="k">备选</span><div>${esc(r.alt)}</div></div>
        <div class="rec-row"><span class="k">成本</span><div>${esc(r.cost)}</div></div>
        <div class="rec-row"><span class="k">为什么</span><div>${esc(r.why)}</div></div>
      </div>
      <button class="btn ghost sm" style="margin-top:12px" onclick="go('model-add:${r.kind}')">去添加</button>
    </div>`;
  }).join("");
  const rate = v => {
    if (v === "—") return `<span class="muted">—</span>`;
    if (v === "中") return `<span class="pill gold">${esc(v)}</span>`;
    if (v.indexOf("弱") === 0) return `<span class="pill bad">${esc(v)}</span>`;
    return `<span class="pill ok">${esc(v)}</span>`;
  };
  const matrixRows = IMAGE_MATRIX.map(r => `<tr>
    <td><b>${esc(r.name)}</b></td>
    <td>${rate(r.quality)}</td><td>${rate(r.consistency)}</td><td>${rate(r.text)}</td>
    <td>${rate(r.edit)}</td><td>${esc(r.res)}</td><td>${esc(r.speed)}</td>
    <td>${esc(r.cost)}</td>
    <td>${r.cn.indexOf("是") === 0 ? `<span class="pill ok">${esc(r.cn)}</span>` : `<span class="pill bad">${esc(r.cn)}</span>`}</td>
  </tr>`).join("");
  const scenarios = IMAGE_SCENARIOS.map(([t, pick, why]) => `<div class="card">
    <h3 style="margin:0 0 8px">${esc(t)}</h3>
    <div class="pill" style="display:inline-block;margin-bottom:8px">${esc(pick)}</div>
    <p class="muted" style="font-size:var(--fs-sm);line-height:1.7;margin:0">${esc(why)}</p></div>`).join("");
  const videoRows = VIDEO_MATRIX.map(r => `<tr>
    <td><b>${esc(r.name)}</b></td>
    <td>${rate(r.quality)}</td><td>${rate(r.motion)}</td><td>${rate(r.consistency)}</td>
    <td>${rate(r.audio)}</td><td>${esc(r.dur)}</td><td>${esc(r.res)}</td>
    <td>${rate(r.edit)}</td><td>${esc(r.speed)}</td><td>${esc(r.cost)}</td>
    <td>${r.cn.indexOf("是") === 0 ? `<span class="pill ok">${esc(r.cn)}</span>` : `<span class="pill bad">${esc(r.cn)}</span>`}</td>
  </tr>`).join("");
  const videoScenarios = VIDEO_SCENARIOS.map(([t, pick, why]) => `<div class="card">
    <h3 style="margin:0 0 8px">${esc(t)}</h3>
    <div class="pill" style="display:inline-block;margin-bottom:8px">${esc(pick)}</div>
    <p class="muted" style="font-size:var(--fs-sm);line-height:1.7;margin:0">${esc(why)}</p></div>`).join("");
  const overviewRows = OVERVIEW_ROWS.map(r => `<tr>
    <td><b>${esc(r[0])}</b></td><td>${esc(r[1])}</td><td>${esc(r[2])}</td>
    <td style="white-space:normal;min-width:220px">${esc(r[3])}</td>
    <td>${esc(r[4])}</td>
    <td>${r[5].indexOf("是") === 0 ? `<span class="pill ok">${esc(r[5])}</span>` : `<span class="pill gold">${esc(r[5])}</span>`}</td>
  </tr>`).join("");
  const bundles = BUNDLES.map(([t, pick, why]) => `<div class="card">
    <h3 style="margin:0 0 8px">${esc(t)}</h3>
    <div class="pill" style="display:inline-block;margin-bottom:8px;white-space:normal">${esc(pick)}</div>
    <p class="muted" style="font-size:var(--fs-sm);line-height:1.7;margin:0">${esc(why)}</p></div>`).join("");
  const criteria = [
    ["中文理解", "剧本、台词、分镜提示词都是中文，优先中文语料强的模型。"],
    ["OpenAI 兼容", "直接填 URL 和 Key 就能接，少改代码、少踩协议坑。"],
    ["参考图与一致性", "图像和视频必须支持参考图，否则角色脸和服装会跳。"],
    ["成本", "视频按秒、口型按条，先控制这两个大头，文本/图像单价低。"],
    ["授权合规", "音乐与人脸相关模型先确认商用授权，别等成片再换。"],
    ["稳定性与网络", "生产优先国内可达、延迟低的端点；每类至少配一家备用。"],
  ];
  setMain({
    title: "设置指南",
    top: `<div class="right"><button class="btn ghost sm" onclick="go('models')">返回模型配置</button></div>`,
    body: `
    <div class="card" style="padding:22px 24px">
      <div class="guide-hero-t">六类模型怎么选</div>
      <p class="muted" style="font-size:var(--fs-body);line-height:1.85;margin:10px 0 14px;max-width:920px">
        下面按「当前较稳妥、国内可用、成本可控」给出首选与备选，不追求唯一答案。每类都可以配多个提供商，
        先主用一家、再留一家备用；具体价格与授权以厂商当期条款为准。</p>
      <div class="guide-jump">
        <button class="btn ghost sm" onclick="go('model-add:text')">先配文本</button>
        <button class="btn ghost sm" onclick="go('model-add:image')">配图像</button>
        <button class="btn ghost sm" onclick="go('model-add:video')">配视频</button>
        <button class="btn ghost sm" onclick="go('model-add:tts')">配语音</button>
        <button class="btn ghost sm" onclick="go('model-add:music')">配音乐</button>
        <button class="btn ghost sm" onclick="go('model-add:lipsync')">配口型</button>
      </div>
    </div>

    <h2 style="margin-top:26px">六类模型各管什么 <span class="hint">先分清职责，再谈选型</span></h2>
    <div class="card" style="padding:22px 24px">
      <p class="muted" style="font-size:var(--fs-body);line-height:1.85;margin:0 0 16px;max-width:960px">
        一条流水线里，六类模型做六件不同的事，彼此不能替代。最常见的误解是「视频模型会把音乐和音效一起生成」——
        它只带这一条镜头的<b style="color:var(--ink-2)">现场声</b>；配乐、音效与环境声属于成片的声音层，要按剪辑后的时间线单独做。
        语音和口型也常被混为一谈：语音只负责「说」，口型负责让画面里的嘴「看起来在说」。</p>
      <div class="table-scroll"><table class="compare-table">
        <thead><tr><th>类型</th><th>它负责</th><th>它不负责</th><th>什么时候可以跳过</th></tr></thead>
        <tbody>
          <tr><td><b>文本</b> <span class="muted">text</span></td><td>剧本、大纲、对白、提示词</td><td>画面、声音</td><td>剧本已定稿，只做镜头返工时</td></tr>
          <tr><td><b>图像</b> <span class="muted">image</span></td><td>定妆照、参考图、关键帧</td><td>运动、声音</td><td>用实拍素材，或已有可用锚点时</td></tr>
          <tr><td><b>视频</b> <span class="muted">video</span></td><td>镜头画面与动态、现场氛围声</td><td>配乐、设计音效、精确口型</td><td>该镜头用实拍素材时</td></tr>
          <tr><td><b>语音</b> <span class="muted">tts</span></td><td>角色配音、旁白</td><td>嘴型、音乐</td><td>用真人配音，或镜头自带同期对白时</td></tr>
          <tr><td><b>音乐</b> <span class="muted">music</span></td><td>配乐 Cue、音效、环境床</td><td>对白、画面</td><td>纯对白戏，且不需要氛围时</td></tr>
          <tr><td><b>口型</b> <span class="muted">lipsync</span></td><td>用配音修嘴型</td><td>画质、表情、身体动作</td><td>全景/背影/侧脸，以及无对白镜头</td></tr>
        </tbody></table></div>
    </div>
    <div class="rec-cards" style="margin-top:12px">
      <div class="card">
        <h3 style="margin:0 0 8px">为什么声音要单独做</h3>
        <p class="muted" style="font-size:var(--fs-sm);line-height:1.8;margin:0">
          视频模型一镜一生成，每镜的底噪、房间声都不同，直接拼接会在切镜处「跳」。配乐要跨镜头铺情绪，
          音效要对齐动作帧（误差 ≤1 帧），环境声要无缝循环，交付还要求分轨 stem 与 −23 LUFS 响度。
          这些都不是单条镜头能提供的，所以成片声音分成对白 / 音乐 / 音效 / 环境四层单独生产。</p>
      </div>
      <div class="card">
        <h3 style="margin:0 0 8px">六类可以混搭不同厂商</h3>
        <p class="muted" style="font-size:var(--fs-sm);line-height:1.8;margin:0">
          每类独立配置、独立生效、独立降级：视频用 Wan 3.0、口型用 Sync.so、配乐用 ACE-Step 完全合法。
          但上游输出要能被下游接住——口型供应商分「修复型（视频+音轨）」与「生成型（图片+音轨）」，
          已有镜头只能交给修复型，否则画面会被重新生成，跨镜一致性直接断掉。</p>
      </div>
      <div class="card">
        <h3 style="margin:0 0 8px">口型不是全片都开</h3>
        <p class="muted" style="font-size:var(--fs-sm);line-height:1.8;margin:0">
          口型单价通常是语音的 10–50 倍，只对近景正脸 + 有对白的镜头开启。全景、背影、侧脸交给语音层即可；
          口型失败时应回退为「不做口型」，而不是重抽整条镜头。</p>
      </div>
    </div>

    <h2 style="margin-top:24px">六类模型综合总表 <span class="hint">先看这一张，再往下看分项</span></h2>
    <div class="card table-scroll"><table class="compare-table overview-table">
      <thead><tr><th>类型</th><th>首选</th><th>备选</th><th>怎么选</th><th>成本</th><th>国内可用</th></tr></thead>
      <tbody>${overviewRows}</tbody></table></div>
    <div class="muted" style="font-size:var(--fs-sm);line-height:1.7;margin-top:10px">
      综合 2026-10 的公开盲测、官方能力说明与实测文章；「部分」表示国产厂商可选但海外模型需网络/账号。
      价格与授权会变，下单前以厂商当期条款为准。</div>

    <h2 style="margin-top:24px">三套组合 <span class="hint">按团队条件直接选一套</span></h2>
    <div class="rec-cards">${bundles}</div>

    <h2 style="margin-top:26px">分项推荐 <span class="hint">每类的首选、备选与理由</span></h2>
    <div class="rec-cards">${cards}</div>
    <div class="card" style="margin-top:12px;background:var(--surface-2)">
      <b>关于图像模型的两点澄清</b>
      <p class="muted" style="font-size:var(--fs-sm);line-height:1.8;margin:6px 0 0">
        1）通义万相 Wan 2.5 是性价比选择，不是画质第一梯队；当前盲测榜单前列是 GPT Image 2.5、Nano Banana 2.1、Seedream 5 系列。<br>
        2）DeepSeek 官方 API 只做文本与视觉理解，不做图像生成；Janus-Pro 是 MIT 开源研究模型，画质和一致性不适合生产定妆/关键帧。建议用 DeepSeek 写剧本和优化提示词，出图交给专业图像模型。</p>
    </div>

    <h2 style="margin-top:28px">图像模型多维对比
      <span class="hint">画质 / 一致性 / 中文文字 / 编辑 / 分辨率 / 速度 / 成本 / 国内可用</span></h2>
    <div class="card table-scroll"><table class="compare-table">
      <thead><tr><th>模型</th><th>画质</th><th>角色一致性</th><th>中文文字</th><th>局部编辑</th>
        <th>最高分辨率</th><th>速度</th><th>成本</th><th>国内可用</th></tr></thead>
      <tbody>${matrixRows}</tbody></table></div>
    <div class="muted" style="font-size:var(--fs-sm);line-height:1.7;margin-top:10px">
      评级依据：公开盲测榜（Artificial Analysis、Qwen-Image-Bench）、厂商官方能力说明与同提示词实测文章，按短剧场景归纳。
      成本随分辨率、质量档与渠道变化，上线前以厂商当期价格为准；「—」表示不提供该能力。</div>

    <h2 style="margin-top:28px">按场景选图像模型</h2>
    <div class="rec-cards">${scenarios}</div>

    <h2 style="margin-top:30px">视频模型多维对比
      <span class="hint">画质 / 运动 / 一致性 / 音频 / 时长 / 分辨率 / 编辑 / 速度 / 成本 / 国内可用</span></h2>
    <div class="card table-scroll"><table class="compare-table">
      <thead><tr><th>模型</th><th>画质</th><th>运动/动作</th><th>身份一致性</th><th>音频</th>
        <th>时长</th><th>最高分辨率</th><th>编辑</th><th>速度</th><th>成本</th><th>国内可用</th></tr></thead>
      <tbody>${videoRows}</tbody></table></div>
    <div class="muted" style="font-size:var(--fs-sm);line-height:1.7;margin-top:10px">
      评级依据：Artificial Analysis 视频盲测榜、厂商官方能力说明与公开实测。Wan 3.0 当前 T2V 榜第一；
      Prime 与标准版同画质，只提升速度；Sora 2 已于 2026-09-24 关停，不再列入可选。</div>

    <h2 style="margin-top:28px">按场景选视频模型</h2>
    <div class="rec-cards">${videoScenarios}</div>

    <h2 style="margin-top:26px">推荐依据</h2>
    <div class="guide-terms">${criteria.map(([k, v]) => `<div class="guide-term"><b>${esc(k)}</b><p>${esc(v)}</p></div>`).join("")}</div>

    <h2 style="margin-top:26px">建议配置顺序 <span class="hint">不要一次全配，先用试播集验证</span></h2>
    <div class="card"><ul class="guide-plan">
      <li><b>第 1 步</b>先配文本 + 图像，跑通 6 集试播的剧本与定妆。</li>
      <li><b>第 2 步</b>再配视频，先做 10–20 个关键镜，验证一致性与单镜成本。</li>
      <li><b>第 3 步</b>然后配语音与口型；口型只对近景正脸镜开启，控制单价。</li>
      <li><b>第 4 步</b>最后配音乐；商用发布前确认授权档位，保留授权凭证。</li>
    </ul></div>
    <div class="muted" style="font-size:var(--fs-sm);margin-top:14px">
      提示：同一类配两家后，可在模型页随时「设为生效」切换；切换只影响新任务，已有任务结果不变。</div>`,
  }, true);
}
async function modelActivate(id) {
  const p = modelProviderById(id);
  confirmDialog(
    `确认切换生效提供商为「${p ? p.name : id}」？`,
    "切换后将立即影响该模型类型的新生成任务（已生成产物不受影响）。",
    async () => {
      try {
        await api("/api/models/providers/" + id + "/activate", { method: "POST" });
        toast("已切换生效提供商");
        await reloadModels();
      } catch (e) { toast("切换失败：" + e.message); }
    },
    "确认切换"
  );
}
function modelDelete(id) {
  const p = modelProviderById(id);
  confirmDialog("删除提供商？", `将删除「${p ? p.name : id}」；若它是当前生效项，会自动切到同类型下最近的另一个。`,
    async () => {
      try {
        await api("/api/models/providers/" + id, { method: "DELETE" });
        toast("已删除");
        await reloadModels();
      } catch (e) { toast("删除失败：" + e.message); }
    }, "确认删除");
}
function modelEdit(id) {
  const p = modelProviderById(id); if (!p) return;
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "modelmodal";
  modal.innerHTML = `<div class="box" style="max-width:680px">
    <div class="mhead"><h2>编辑提供商 · ${esc(p.name)}</h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody"><div class="stack">
      <label class="fld"><small>名称</small><input id="mp_name" value="${esc(p.name)}"></label>
      <div class="row2">
        <label class="fld"><small>模型名</small><input id="mp_model" value="${esc(p.model)}"></label>
        <label class="fld"><small>API URL</small><input id="mp_url" value="${esc(p.api_url)}" placeholder="https://…"></label>
      </div>
      <label class="fld"><small>API Key</small>
        <input id="mp_key" type="password" autocomplete="new-password" value=""
          placeholder="${p.api_key_set ? "已设置 " + esc(p.api_key_hint) + "（留空不修改）" : "未设置（可留空）"}"></label>
      ${p.api_key_set ? `<label class="muted" style="display:flex;gap:8px;align-items:center;font-size:var(--fs-sm)">
        <input type="checkbox" id="mp_clear" style="width:auto"> 清除已保存 Key</label>` : ""}
      <div class="form-actions"><button class="btn" onclick="modelSaveEdit(${p.id})">保存</button>
        <button class="btn ghost" onclick="closeModal()">取消</button></div>
    </div></div></div>`;
  document.body.appendChild(modal);
}
async function modelSaveEdit(id) {
  const val = sel => ($(sel) || {}).value || "";
  const body = { name: val("#mp_name").trim(), model: val("#mp_model").trim(),
    api_url: val("#mp_url").trim() };
  const key = val("#mp_key").trim();
  if (key) body.api_key = key;
  if ($("#mp_clear") && $("#mp_clear").checked) body.api_key_clear = true;
  try {
    await api("/api/models/providers/" + id, { method: "PUT",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    toast("已保存"); closeModal(); await reloadModels();
  } catch (e) { toast("保存失败：" + e.message); }
}
function modelProviderRow(p, canEdit) {
  return `<div class="model-provider ${p.active ? "on" : ""}">
    <div class="mp-main">
      <div class="mp-name"><b>${esc(p.name)}</b>${p.active ? '<span class="pill ok">当前生效</span>' : ""}</div>
      <div class="mp-meta"><span>${esc(p.model || "未填模型")}</span>
        <span>${esc(p.api_url || "默认端点")}</span>
        <span>${p.api_key_set ? "Key " + esc(p.api_key_hint) : "未设 Key"}</span></div>
    </div>
    ${canEdit ? `<div class="mp-actions">
      ${p.active ? "" : `<button class="btn ghost sm" onclick="modelActivate(${p.id})">设为生效</button>`}
      <button class="btn ghost sm" onclick="modelEdit(${p.id})">编辑</button>
      <button class="btn ghost sm" onclick="modelDelete(${p.id})">删除</button></div>` : ""}
  </div>`;
}
async function modelQuickSetup() {
  const bid = ($("#qs_bundle") || {}).value || "";
  const key = (($("#qs_key") || {}).value || "").trim();
  const url = (($("#qs_url") || {}).value || "").trim();
  const incTts = !!(($("#qs_tts") || {}).checked);
  if (!bid) return toast("先选择一个主流套餐");
  if (!key) return toast("先填入 1 个 API Key");
  try {
    const r = await api("/api/models/quick-setup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bundle_id: bid, api_key: key, api_url: url, include_tts: incTts }),
    });
    toast(`已一键配置 ${(r.configured_kinds || []).length} 类核心模型并生效`);
    await reloadModels();
  } catch (e) { toast("一键配置失败：" + e.message); }
}
function modelQuickBundleChange() {
  const bundles = (MODELS.data || {}).starter_bundles || [];
  const bid = ($("#qs_bundle") || {}).value || "";
  const b = bundles.find(x => x.id === bid);
  const desc = $("#qs_desc");
  const urlEl = $("#qs_url");
  const ttsWrap = $("#qs_tts_wrap");
  if (desc) desc.innerHTML = b ? `<b>${esc(b.summary)}</b><br>推荐理由：${esc(b.why)}` : "";
  if (urlEl && b) urlEl.placeholder = b.api_url || "留空使用官方默认地址";
  if (ttsWrap) ttsWrap.style.display = (b && b.models && b.models.tts) ? "" : "none";
}
function modelProfileById(id) {
  return ((MODELS.data || {}).profiles || []).find(p => p.id === id) || null;
}
function profileDerivePreview(baseUrl) {
  const u = String(baseUrl || "").trim().replace(/\/+$/, "");
  if (!u) return "填写后自动识别供应商协议并推导调用端点";
  const low = u.toLowerCase();
  if (low.includes("aliyuncs.com")) {
    let root = u;
    for (const suf of ["/compatible-mode/v1", "/api/v1", "/apps/anthropic", "/v1"]) {
      if (low.endsWith(suf)) { root = u.slice(0, -suf.length); break; }
    }
    return `百炼双端点：文本 → ${root}/compatible-mode/v1 ｜ 图像/视频/语音 → ${root}/api/v1`;
  }
  if (low.includes("volces.com") || low.includes("volcengine.com")) {
    return `火山方舟 Ark（Seedance 2.0/2.5 原生异步协议）：视频 → ${u}/contents/generations/tasks（支持多参考图 + 原生音画）`;
  }
  if (low.includes("klingai.com")) {
    const root = low.endsWith("/v1") ? u.slice(0, -3) : u;
    return `可灵 Kling 4.0/3.0 官方协议：4.0 → ${root}/omni-video/kling-4.0 & /image-to-video/kling-4.0（兼容 3.0 /v1/videos/image2video，支持 Bearer Token 或 AK:SK 自动签 JWT）`;
  }
  if (low.includes("vidu.cn") || low.includes("vidu.com") || low.includes("shengshu")) {
    return `生数 Vidu Q2 官方协议：视频 → ${u}/reference2video（支持最多 7 张角色参考图，Token 鉴权）`;
  }
  if (low.includes("generativelanguage.googleapis.com")) {
    const root = low.endsWith("/openai") ? u.slice(0, -"/openai".length) : u;
    return `Google Gemini（Nano Banana）/ Veo 3.1：文本 → ${root}/openai ｜ 原生多图生图 → ${root}/models/{model}:generateContent ｜ 视频 → ${root}/models/{model}:predictLongRunning`;
  }
  return `OpenAI 兼容 / 聚合网关统一端点：${u}`;
}
function profileUpdatePreview() {
  const el = $("#pf_url_preview");
  if (el) el.textContent = profileDerivePreview(($("#pf_url") || {}).value || "");
  const key = (($("#pf_key") || {}).value || "").trim().toLowerCase();
  const url = (($("#pf_url") || {}).value || "").trim().toLowerCase();
  const bm = $("#pf_billing");
  if (bm && !bm.dataset.touched) {
    if (key.startsWith("sk-sp-") || url.includes("token-plan.")) bm.value = "token_plan";
    else if (url.includes("302.ai") || url.includes("openrouter.ai")) bm.value = "gateway";
    else if (key.startsWith("sk-ws-") || url.includes("aliyuncs.com") || url.includes("volces.com")) bm.value = "payg";
  }
}
const PROFILE_STAGE_GUIDES = {
  dashscope_payg: {
    stage: "全流程保底主方案（M2 剧本 + M3 定妆 + M4 关键帧 + M5 80% 常规视频 + M7 情感配音）",
    how: "填阿里云百炼按量通用 Key（sk- 或 sk-ws-）和业务空间/官方 Base URL，系统自动拆成文本与视频双端点。",
    next: "作为主方案激活生效（建议默认勾选「立即生效」），1 个 Key 就能跑通整集。",
  },
  dashscope_token_plan: {
    stage: "交互式调试备用通道（与按量通用完全同协议，扣 Token Plan 套餐 Credits）",
    how: "填百炼 Token Plan 专属 Key（sk-sp-）和 token-plan.cn-beijing.maas.aliyuncs.com。",
    next: "建议存为「备用方案」，正式批量跑剧切按量通用，交互调试时一键切换。",
  },
  volcengine: {
    stage: "M5 黄金 3 秒钩子 / 近景飙戏对白 / 2–3 人同框与道具强锁（Seedance 2.5 主力）",
    how: "在火山方舟控制台开通 Seedance 2.5，粘贴 API Key，模型名填 doubao-seedance-2-5-260628 或自定义推理接入点 ID（ep-...）。",
    next: "建议「不勾选立即生效」（保留百炼做主方案），保存后系统自动把近景对白与多人/道具锁镜派给 Seedance 2.5。",
  },
  kling_official: {
    stage: "M5 跃水甩尾、打斗、奔跑、推搡等大动作物理爆发镜（可灵 Kling 4.0 最新协议，向下兼容 3.0）",
    how: "填可灵开放平台 API Key（Bearer Token 或 AccessKey:SecretKey 自动签 JWT），Base URL 为 https://api-beijing.klingai.com，模型名默认 kling-4.0（也可填 kling-4.0-flash 或 kling-v3）。",
    next: "建议「不勾选立即生效」，保存后系统自动把高动势物理爆发镜派给可灵 Kling 4.0。",
  },
  vidu_official: {
    stage: "M5 多人同框对手戏（最多 7 张参考图绑定，2–3 人同框不换脸不串人）",
    how: "填生数 Vidu 开放平台 API Key（官方 Token 鉴权），默认地址 https://api.vidu.cn/ent/v2。",
    next: "建议「不勾选立即生效」，保存后在下方混编路由把「多人同框对手戏」指向本方案即可。",
  },
  google_gemini: {
    stage: "M3/M4 顶级多图参考生图（Nano Banana / gemini-2.5-flash-image，商业混动首选锁死角色/道具/分镜母图）+ M5 海外写实视频（Veo 3.1）",
    how: "填 Google AI Studio / Gemini API Key（AIza...），图像模型默认 gemini-2.5-flash-image（或填 gemini-3-pro-image-preview），需服务器可访问 googleapis.com。",
    next: "建议「不勾选立即生效」（保留百炼做主方案），保存后商业混动与全高清档位会自动优先调用 Gemini 锁死母图资产与关键帧，配额耗尽时自动三跳降级至 Seedream → 万相。",
  },
  gateway_302: {
    stage: "1 个聚合 Key 体验多家顶流模型（免逐家注册充值）",
    how: "填 302.AI API Key，模型名按 302 文档填写即可。",
    next: "可作为主方案或专项混编方案使用。",
  },
  custom: {
    stage: "自定义 OpenAI 兼容或自托管模型服务",
    how: "填入服务商的 Base URL、API Key 与对应模型名，保存后点「测试连通」确认即可。",
    next: "可切为主方案，或在下方混编路由绑定到任意镜头档位。",
  },
};
function _profileGuideHtml(key) {
  const g = PROFILE_STAGE_GUIDES[key] || PROFILE_STAGE_GUIDES.custom;
  return `<b>适用环节：</b>${esc(g.stage)}<br><b>怎么填：</b>${esc(g.how)}<br><b>保存后怎么做：</b>${esc(g.next)}`;
}
function profileApplyTemplate(tplId) {
  const t = ((MODELS.data || {}).profile_templates || []).find(x => x.id === tplId);
  if (!t) return;
  const set = (sel, v) => { const el = $(sel); if (el) el.value = v || ""; };
  set("#pf_name", t.name);
  set("#pf_vendor", t.vendor || "custom");
  const bm = $("#pf_billing");
  if (bm) { bm.value = t.billing_mode || "payg"; bm.dataset.touched = ""; }
  set("#pf_url", t.base_url || "");
  const m = t.models || {};
  set("#pf_m_text", m.text || "");
  set("#pf_m_image", m.image || "");
  set("#pf_m_video", m.video || "");
  set("#pf_m_tts", m.tts || "");
  set("#pf_note", t.note || "");
  const gb = $("#pf_guide_box");
  if (gb) gb.innerHTML = _profileGuideHtml(tplId);
  // 专精视频模板默认不覆盖当前主方案（存为备用给混编路由使用）
  const act = $("#pf_activate");
  const hasActive = ((MODELS.data || {}).profiles || []).some(p => p.active);
  if (act && hasActive) {
    act.checked = (tplId === "dashscope_payg");
  }
  profileUpdatePreview();
}
function openProfileModal(id, isCopy) {
  const existing = id ? modelProfileById(id) : null;
  const editing = existing && !isCopy;
  const templates = (MODELS.data || {}).profile_templates || [];
  const modes = (MODELS.data || {}).billing_modes || {};
  const hasActive = ((MODELS.data || {}).profiles || []).some(p => p.active);
  const init = existing ? {
    name: isCopy ? (existing.name + "（副本）") : existing.name,
    vendor: existing.vendor || "dashscope",
    billing_mode: existing.billing_mode || "payg",
    base_url: existing.base_url || "",
    models: existing.models || {},
    note: existing.note || "",
    api_key_set: editing ? existing.api_key_set : false,
    api_key_hint: editing ? existing.api_key_hint : "",
  } : (templates[0] ? {
    name: templates[0].name,
    vendor: templates[0].vendor,
    billing_mode: templates[0].billing_mode,
    base_url: templates[0].base_url,
    models: templates[0].models || {},
    note: templates[0].note || "",
    api_key_set: false, api_key_hint: "",
  } : { name: "", vendor: "custom", billing_mode: "payg", base_url: "", models: {}, note: "", api_key_set: false, api_key_hint: "" });
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "profilemodal";
  modal.innerHTML = `<div class="box" style="max-width:740px">
    <div class="mhead">
      <h2>${editing ? "编辑配置方案 · " + esc(existing.name) : (isCopy ? "复制新建配置方案" : "新建模型配置方案")}</h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody"><div class="stack">
      ${!editing && templates.length ? `<div>
        <small class="muted" style="display:block;margin-bottom:6px">快速套用平台模板（点一下自动带出推荐 Base URL、模型名与使用说明，再填 Key 即可）</small>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          ${templates.map(t => `<button type="button" class="btn ghost sm" onclick="profileApplyTemplate('${esc(t.id)}')">${esc(t.name)}</button>`).join("")}
        </div></div>` : ""}
      <div id="pf_guide_box" style="font-size:var(--fs-meta);line-height:1.7;padding:9px 12px;border:1px solid var(--accent-line);background:var(--accent-soft);border-radius:var(--radius-md);color:var(--ink-2)">
        ${_profileGuideHtml(editing ? (init.vendor === "volcengine" ? "volcengine" : init.vendor === "kling" ? "kling_official" : init.vendor === "vidu" ? "vidu_official" : init.vendor === "google" ? "google_gemini" : init.billing_mode === "token_plan" ? "dashscope_token_plan" : "dashscope_payg") : "dashscope_payg")}
      </div>
      <input type="hidden" id="pf_vendor" value="${esc(init.vendor)}">
      <div class="prov-form-grid">
        <label class="fld"><small>方案名称（每条方案只生成 1 条记录）</small>
          <input id="pf_name" value="${esc(init.name)}" placeholder="例如：阿里云百炼 · 按量通用 / Token Plan 套餐"></label>
        <label class="fld"><small>计费通道 / 用途</small>
          <select id="pf_billing" onchange="this.dataset.touched='1'">
            ${Object.entries(modes).map(([k, v]) => `<option value="${esc(k)}" ${init.billing_mode === k ? "selected" : ""}>${esc(v.label)}</option>`).join("")}
          </select></label>
      </div>
      <div class="prov-form-grid">
        <label class="fld"><small>API Key（本方案下所有模型共用，永不回传明文）</small>
          <input id="pf_key" type="password" autocomplete="new-password" value="" oninput="profileUpdatePreview()"
            placeholder="${init.api_key_set ? "已保存 " + esc(init.api_key_hint) + "（留空不修改）" : "粘贴该通道的 API Key（sk-ws-... 或 sk-sp-...）"}"></label>
        <label class="fld"><small>Base URL（只填 1 条主地址，百炼自动拆分文本与视频端点）</small>
          <input id="pf_url" value="${esc(init.base_url)}" oninput="profileUpdatePreview()" placeholder="https://.../compatible-mode/v1"></label>
      </div>
      <div id="pf_url_preview" class="muted" style="font-size:var(--fs-meta);padding:8px 10px;border:1px solid var(--line);border-radius:var(--radius);background:var(--surface-2);overflow-wrap:anywhere">
        ${esc(profileDerivePreview(init.base_url))}</div>
      <div>
        <small class="muted" style="display:block;margin-bottom:6px">配套模型（同一方案内统一管理，留空则该项不启用）</small>
        <div class="prov-form-grid">
          <label class="fld"><small>文本 / 剧本模型（text）</small>
            <input id="pf_m_text" value="${esc((init.models || {}).text || "")}" placeholder="如 qwen4-max"></label>
          <label class="fld"><small>图像 / 定妆与关键帧模型（image）</small>
            <input id="pf_m_image" value="${esc((init.models || {}).image || "")}" placeholder="如 wan2.7-image-pro"></label>
          <label class="fld"><small>视频生成模型（video）</small>
            <input id="pf_m_video" value="${esc((init.models || {}).video || "")}" placeholder="如 wan3.0-video"></label>
          <label class="fld"><small>语音配音模型（tts，可选）</small>
            <input id="pf_m_tts" value="${esc((init.models || {}).tts || "")}" placeholder="如 qwen-audio-3.0-tts-plus"></label>
        </div>
      </div>
      <label class="fld"><small>备注 / 合规提醒（可选）</small>
        <input id="pf_note" value="${esc(init.note)}" placeholder="如：生产按量计费通道 / Token Plan 套餐限交互调试"></label>
      <div style="display:flex;gap:18px;flex-wrap:wrap;align-items:center">
        ${!editing ? `<label class="muted" style="display:flex;gap:8px;align-items:center;font-size:var(--fs-sm)">
          <input type="checkbox" id="pf_activate" ${!hasActive ? "checked" : ""} style="width:auto"> 保存后立即切换为当前生效方案</label>` : ""}
        ${init.api_key_set ? `<label class="muted" style="display:flex;gap:8px;align-items:center;font-size:var(--fs-sm)">
          <input type="checkbox" id="pf_clear_key" style="width:auto"> 清除已保存 Key</label>` : ""}
      </div>
      <div class="form-actions">
        <button class="btn" onclick="profileSave(${editing ? existing.id : "null"})">${editing ? "保存修改" : "保存配置方案"}</button>
        <button class="btn ghost" onclick="closeModal()">取消</button>
      </div>
    </div></div></div>`;
  document.body.appendChild(modal);
}
async function profileSave(id) {
  const val = sel => (($(sel) || {}).value || "").trim();
  const models = {};
  [["text", "#pf_m_text"], ["image", "#pf_m_image"], ["video", "#pf_m_video"], ["tts", "#pf_m_tts"]].forEach(([k, sel]) => {
    const v = val(sel); if (v) models[k] = v;
  });
  const body = {
    name: val("#pf_name"),
    vendor: val("#pf_vendor") || "custom",
    billing_mode: val("#pf_billing") || "payg",
    base_url: val("#pf_url"),
    models,
    note: val("#pf_note"),
  };
  const key = val("#pf_key");
  if (key) body.api_key = key;
  if ($("#pf_clear_key") && $("#pf_clear_key").checked) body.api_key_clear = true;
  if (!id && $("#pf_activate")) body.activate = !!$("#pf_activate").checked;
  if (!body.name) return toast("先填写方案名称");
  if (!Object.keys(models).length) return toast("至少填写 1 个模型名");
  try {
    if (id) {
      await api("/api/models/profiles/" + id, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      toast("配置方案已保存");
    } else {
      await api("/api/models/profiles", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      toast(body.activate ? "已新建并切换生效" : "已新增备用配置方案");
    }
    closeModal();
    await reloadModels();
  } catch (e) { toast("保存失败：" + e.message); }
}
async function profileActivate(id) {
  const p = modelProfileById(id);
  const notes = [
    `<b>密钥尾号：</b><code>${esc((p && p.api_key_hint) || "未设 Key")}</code> · <b>计费通道：</b>${esc((p && p.billing_label) || "自定义")}`,
    "<b>影响范围：</b>立即接管全站所有新建的剧本、生图、视频与配音请求。",
  ];
  if (p && p.billing_mode === "token_plan") {
    notes.push("<b>合规提醒：</b>Token Plan 套餐额度用尽会直接阻断，按阿里云条款限定交互式工具使用。");
  }
  confirmDialog(
    `确认全局切换为「${p ? p.name : id}」？`,
    "该方案下的文本、图像、视频、语音模型将一次性整体生效，原方案转为备用保留。",
    async () => {
      try {
        await api("/api/models/profiles/" + id + "/activate", { method: "POST" });
        toast("已切换到「" + (p ? p.name : id) + "」");
        await reloadModels();
      } catch (e) { toast("切换失败：" + e.message); }
    },
    "确认切换生效",
    notes
  );
}
function profileDelete(id) {
  const p = modelProfileById(id);
  confirmDialog("删除配置方案？", `将删除「${p ? p.name : id}」；若它是当前生效方案，系统会自动接续最近一条备用方案。`,
    async () => {
      try {
        await api("/api/models/profiles/" + id, { method: "DELETE" });
        toast("已删除配置方案");
        await reloadModels();
      } catch (e) { toast("删除失败：" + e.message); }
    }, "确认删除");
}
async function profileTest(id) {
  const box = $("#prof-test-" + id);
  if (box) box.innerHTML = `<span class="muted" style="font-size:var(--fs-meta)">正在探测连通性（免费 GET /models，不消耗生成额度）…</span>`;
  try {
    const r = await api("/api/models/profiles/" + id + "/test", { method: "POST" });
    const checks = Object.entries(r.models_check || {}).map(([k, info]) => {
      const lbl = (MODEL_KIND_META[k] && MODEL_KIND_META[k][0]) || k;
      const mark = info.listed === true ? "✓" : (info.listed === false ? "!" : "·");
      return `${mark} ${lbl}:${info.model}`;
    }).join(" ｜ ");
    if (box) {
      box.innerHTML = `<div style="margin-top:6px;font-size:var(--fs-meta);color:${r.ok ? "var(--ok)" : "var(--bad)"}">
        ${r.ok ? "✓ " : "✗ "}${esc(r.detail || "")}${checks ? `<div class="muted" style="margin-top:2px">${esc(checks)}</div>` : ""}</div>`;
    }
    toast(r.ok ? "连通测试通过" : ("连通失败：" + (r.detail || "")));
  } catch (e) {
    if (box) box.innerHTML = `<div style="margin-top:6px;font-size:var(--fs-meta);color:var(--bad)">✗ 测试异常：${esc(e.message)}</div>`;
    toast("测试失败：" + e.message);
  }
}
function _profileAssignedTiers(p, rp, rTiers) {
  if (!rp || !rp.enabled || !p) return [];
  const tp = rp.tier_profiles || {};
  const tierMap = {};
  (rTiers || []).forEach(t => { tierMap[t.id] = t.label; });
  const shortLbl = {
    standard: "常规跑量",
    dialogue_closeup: "近景对白",
    action: "物理大动作",
    multi_character: "多人/道具锁",
  };
  return Object.entries(tp)
    .filter(([, pid]) => pid && String(pid) === String(p.id))
    .map(([tid]) => shortLbl[tid] || tierMap[tid] || tid);
}
function modelProfileRow(p, canEdit, rp, rTiers) {
  const bmCls = p.billing_mode === "token_plan" ? "gold" : (p.billing_mode === "payg" ? "ok" : "");
  const models = p.models || {};
  const isFullStack = !!(models.text && models.image && models.video);
  const assignedTiers = _profileAssignedTiers(p, rp, rTiers);
  const inUse = !!(p.active || assignedTiers.length > 0);
  const modelTags = Object.entries(models).map(([k, m]) => {
    const lbl = (MODEL_KIND_META[k] && MODEL_KIND_META[k][0]) || k;
    return `<span class="pill" style="font-size:var(--fs-micro)">${esc(lbl)} · <code>${esc(m)}</code></span>`;
  }).join(" ");
  const derivedText = (p.derived_urls && p.derived_urls.video && p.derived_urls.text && p.derived_urls.video !== p.derived_urls.text)
    ? `文本 ${p.derived_urls.text} ｜ 视频/图 ${p.derived_urls.video}`
    : (p.base_url || "默认端点");
  let roleBadge = "";
  if (p.active) {
    roleBadge = '<span class="pill ok">全能主底座 · 生效中</span>';
  } else if (assignedTiers.length > 0) {
    roleBadge = `<span class="pill ok">混编在岗 · ${esc(assignedTiers.join(" / "))}</span>`;
  } else if (!isFullStack && models.video) {
    roleBadge = '<span class="pill">视频专精 · 待分配档位</span>';
  } else {
    roleBadge = '<span class="pill">备用底座</span>';
  }
  return `<div class="model-provider ${inUse ? "on" : ""}" style="align-items:flex-start">
    <div class="mp-main">
      <div class="mp-name">
        <b>${esc(p.name)}</b>
        ${roleBadge}
        <span class="pill ${bmCls}">${esc(p.billing_label || p.billing_mode || "自定义")}</span>
      </div>
      <div class="mp-meta">
        <span>${p.api_key_set ? "Key " + esc(p.api_key_hint) : "未设 Key"}</span>
        <span>${esc(derivedText)}</span>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">${modelTags || '<span class="muted" style="font-size:var(--fs-meta)">未配置模型</span>'}</div>
      ${p.note ? `<div class="muted" style="font-size:var(--fs-meta);margin-top:6px;line-height:1.6">${esc(p.note)}</div>` : ""}
      <div id="prof-test-${p.id}"></div>
    </div>
    ${canEdit ? `<div class="mp-actions">
      ${(!p.active && isFullStack) ? `<button class="btn sm" onclick="profileActivate(${p.id})">设为主底座</button>` : ""}
      ${(!p.active && !isFullStack) ? `<button class="btn ghost sm" onclick="scrollToRoutingCard()">分配镜头</button>` : ""}
      <button class="btn ghost sm" onclick="profileTest(${p.id})">测试连通</button>
      <button class="btn ghost sm" onclick="openProfileModal(${p.id}, false)">编辑</button>
      <button class="btn ghost sm" onclick="openProfileModal(${p.id}, true)">复制</button>
      <button class="btn ghost sm" onclick="profileDelete(${p.id})">删除</button>
    </div>` : ""}
  </div>`;
}
function openProfileWithTemplate(tplId) {
  openProfileModal(null, false);
  profileApplyTemplate(tplId);
}
async function saveGlobalRoutingPolicy() {
  const body = {
    enabled: !!($("#rp_enabled") && $("#rp_enabled").checked),
    budget_cap_cny: Number(($("#rp_cap") || {}).value || 5000),
    warn_pct: Number(($("#rp_warn") || {}).value || 80),
    hard_stop: !!($("#rp_hard") && $("#rp_hard").checked),
    tier_profiles: {
      standard: ($("#rp_tp_standard") || {}).value || null,
      dialogue_closeup: ($("#rp_tp_dialogue_closeup") || {}).value || null,
      action: ($("#rp_tp_action") || {}).value || null,
      multi_character: ($("#rp_tp_multi_character") || {}).value || null,
    },
    tier_takes: {
      standard: Number(($("#rp_tk_standard") || {}).value || 1),
      dialogue_closeup: Number(($("#rp_tk_dialogue_closeup") || {}).value || 1),
      action: Number(($("#rp_tk_action") || {}).value || 1),
      multi_character: Number(($("#rp_tk_multi_character") || {}).value || 1),
    },
  };
  try {
    await api("/api/models/routing-policy", {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    toast("全局混编路由与预算护栏已保存");
    await reloadModels();
  } catch (e) { toast("保存失败：" + e.message); }
}
async function applyResearchPlan(plan) {
  const profiles = (MODELS.data || {}).profiles || [];
  const findReady = (matchFn) => profiles.find(p => p.api_key_set && (p.models || {}).video && matchFn(p));
  const seedance = findReady(p => p.vendor === "volcengine" || /seedance|volces/i.test((p.base_url || "") + " " + ((p.models || {}).video || "")));
  const kling = findReady(p => p.vendor === "kling" || /kling/i.test((p.base_url || "") + " " + ((p.models || {}).video || "")));
  const vidu = findReady(p => p.vendor === "vidu" || /vidu/i.test((p.base_url || "") + " " + ((p.models || {}).video || "")));
  const veo = findReady(p => p.vendor === "google" || /veo|googleapis/i.test((p.base_url || "") + " " + ((p.models || {}).video || "")));
  if (plan === "A") {
    confirmDialog(
      "确认套用「方案 A · 百炼 1-Key 保底快跑版」？",
      "将关闭多模型混编路由，全部镜头统一使用当前生效主方案（约 ¥50–120/集）。",
      async () => {
        try {
          await api("/api/models/routing-policy", {
            method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled: false, tier_takes: { standard: 1, dialogue_closeup: 1, action: 1, multi_character: 1 } }),
          });
          toast("已套用方案 A：百炼 1-Key 保底快跑版（¥50–120/集）");
          await reloadModels();
        } catch (e) { toast("套用失败：" + e.message); }
      },
      "确认套用方案 A"
    );
    return;
  }
  if (plan === "B") {
    const missing = [];
    if (!seedance) missing.push("火山方舟 Seedance 2.5");
    if (!kling) missing.push("可灵 Kling 4.0");
    if (!seedance && !kling) {
      toast("方案 B 至少需要先录入 1 家专精模型 Key（推荐火山方舟 Seedance 2.5 或可灵 Kling 4.0）");
      openProfileWithTemplate("volcengine");
      return;
    }
    confirmDialog(
      "确认套用「方案 B · 黄金三模型混编主力版」？",
      "将开启按镜头混编路由：常规镜头走百炼 Wan 3.0，近景对白与多人/道具强锁走 Seedance 2.5，高动势物理爆发走可灵 Kling 4.0（约 ¥150–350/集）。",
      async () => {
        try {
          await api("/api/models/routing-policy", {
            method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              enabled: true,
              tier_profiles: {
                standard: null,
                dialogue_closeup: seedance ? seedance.id : null,
                action: kling ? kling.id : null,
                multi_character: seedance ? seedance.id : (kling ? kling.id : null),
              },
              tier_takes: { standard: 1, dialogue_closeup: 2, action: 2, multi_character: 1 },
            }),
          });
          toast(missing.length
            ? `已启用方案 B 混编（已自动绑定可用专精模型；后续补齐 ${missing.join(" / ")} 后再点一次即可满配）`
            : "已满配启用方案 B：国内爆款混编精品版（¥150–350/集）");
          await reloadModels();
        } catch (e) { toast("套用失败：" + e.message); }
      },
      "确认套用方案 B"
    );
    return;
  }
  if (plan === "C") {
    if (!veo) {
      toast("方案 C 需要先录入 Google Veo 3.1 Key，已为你打开预填模板");
      openProfileWithTemplate("google_gemini");
      return;
    }
    confirmDialog(
      "确认套用「方案 C · 海外出海精品版（Veo 3.1）」？",
      "将开启混编路由，把核心对白与关键特写路由至 Google Veo 3.1（约 ¥180–400/集）。",
      async () => {
        try {
          await api("/api/models/routing-policy", {
            method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              enabled: true,
              tier_profiles: {
                standard: null,
                dialogue_closeup: veo.id,
                action: kling ? kling.id : veo.id,
                multi_character: veo.id,
              },
              tier_takes: { standard: 1, dialogue_closeup: 2, action: 1, multi_character: 1 },
            }),
          });
          toast("已启用方案 C：海外出海精品版（Google Veo 3.1）");
          await reloadModels();
        } catch (e) { toast("套用失败：" + e.message); }
      },
      "确认套用方案 C"
    );
  }
}
function scrollToRoutingCard() {
  const el = $("#routing_policy_card");
  if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
}
function renderModels() {
  const d = MODELS.data || {};
  const config = d.config || {}, providers = d.providers || {}, profiles = d.profiles || [];
  const activeProfile = profiles.find(p => p.active) || null;
  const canEdit = MODELS.me.role === "admin";
  const available = d.available || [];
  const coreKinds = d.core_kinds || ["text", "image", "video"];
  const optKinds = d.optional_kinds || ["tts", "music", "lipsync"];
  const skipReasons = d.optional_skip_reasons || {};
  const coreCount = coreKinds.filter(k => available.includes(k)).length;
  const optCount = optKinds.filter(k => available.includes(k)).length;
  const makeKindCard = kind => {
    const meta = MODEL_KIND_META[kind];
    if (!meta) return "";
    const c = config[kind] || {};
    const list = providers[kind] || [];
    const active = list.find(p => p.active);
    const isOpt = optKinds.includes(kind);
    const byProfile = c.source === "profile";
    const status = byProfile
      ? ("方案接管 · " + (c.profile_name || ""))
      : (active ? (active.api_key_set ? "生效中" : "生效中 · 缺 Key")
        : (c.source === "env" ? "环境变量默认" : (isOpt ? "可跳过" : "待配置")));
    const pillClass = (byProfile && c.api_key_set) || (active && active.api_key_set) ? "ok" : (byProfile || active) ? "gold" : "";
    const rows = list.map(p => modelProviderRow(p, canEdit)).join("")
      || `<div class="model-prov-empty">${byProfile ? `当前由「${esc(c.profile_name)}」统一接管（模型：${esc(c.model)}）。` : (isOpt ? esc(skipReasons[kind] || "进阶可选，默认可跳过。") : "还没有独立提供商。")}</div>`;
    const add = canEdit ? `<button class="btn ghost model-add-btn" onclick="go('model-add:${kind}')">
      ${ico("plus")} 添加独立提供商</button>` : "";
    return `<div class="card model-kind" id="mk-${kind}">
      <div class="model-kind-head">
        <div class="mk-title">${ico(meta[2])}<div><b>${esc(meta[0])}</b><span>${esc(kind)} · ${esc(meta[1])}</span></div></div>
        <span class="pill ${pillClass}">${esc(status)}</span>
      </div>
      <div class="model-providers">${rows}</div>
      ${add}
    </div>`;
  };
  const coreCards = coreKinds.map(makeKindCard).join("");
  const optCards = optKinds.map(makeKindCard).join("");
  const profileNotice = activeProfile && activeProfile.billing_mode === "token_plan"
    ? `<div style="margin-top:10px;padding:10px 12px;border:1px solid var(--warn-line);background:var(--warn-soft);border-radius:var(--radius-md);font-size:var(--fs-sm);color:var(--warn);line-height:1.7">
        <b>当前正使用 Token Plan 套餐通道</b>：抵扣套餐 Credits，额度用尽即阻断不自动转按量；按阿里云条款限定在编程/智能体工具中交互式使用，正式批量跑剧建议点下方按量通用方案一键切换。</div>`
    : "";
  const us = MODELS.usage || {};
  const actualCny = Number(us.actual_cny || 0).toFixed(2);
  const usageStrip = `<div class="stats" style="margin-bottom:16px">
    <div class="stat"><div class="k">¥${actualCny}</div><div class="l">累计实耗现金账本（2026 单源价目表核算）</div></div>
    <div class="stat"><div class="k">${fmtTokens(us.total_tokens || 0)}</div><div class="l">累计实耗 Token（入 ${fmtTokens(us.prompt_tokens || 0)} / 出 ${fmtTokens(us.completion_tokens || 0)}）</div></div>
    <div class="stat"><div class="k">${us.cache_hit_rate || 0}%</div><div class="l">前缀缓存命中率（节省 ${fmtTokens(us.cached_tokens || 0)} Token）</div></div>
    <div class="stat"><div class="k">${us.image_count || 0} 张 / ${us.video_seconds || 0}s</div><div class="l">累计出图与视频时长（共 ${us.calls || 0} 次调用）</div></div>
  </div>`;
  const rp = d.routing_policy || {};
  const rTiers = d.routing_tiers || [];
  const profById = {};
  profiles.forEach(p => { profById[String(p.id)] = p; });
  const findReady = (matchFn) => profiles.find(p => p.api_key_set && (p.models || {}).video && matchFn(p));
  const seedanceProf = findReady(p => p.vendor === "volcengine" || /seedance|volces/i.test((p.base_url || "") + " " + ((p.models || {}).video || "")));
  const klingProf = findReady(p => p.vendor === "kling" || /kling/i.test((p.base_url || "") + " " + ((p.models || {}).video || "")));
  const veoProf = findReady(p => p.vendor === "google" || /veo|googleapis/i.test((p.base_url || "") + " " + ((p.models || {}).video || "")));
  const baseVideoName = (activeProfile && activeProfile.name) || "主底座";
  const baseVideoModel = (config.video && config.video.model) || (activeProfile && (activeProfile.models || {}).video) || "未配置";

  const resolveTierDisplay = (tid) => {
    const pid = rp.enabled && (rp.tier_profiles || {})[tid];
    const p = pid ? profById[String(pid)] : null;
    if (p && p.api_key_set && (p.models || {}).video) {
      return { prof: p.name, model: p.models.video, specialized: true };
    }
    return { prof: baseVideoName, model: baseVideoModel, specialized: false };
  };
  const tStd = resolveTierDisplay("standard");
  const tDlg = resolveTierDisplay("dialogue_closeup");
  const tMul = resolveTierDisplay("multi_character");
  const tAct = resolveTierDisplay("action");

  // 判断当前处于哪套推荐搭配
  const activePlan = !rp.enabled
    ? "A"
    : ((veoProf && String((rp.tier_profiles || {}).dialogue_closeup || "") === String(veoProf.id)) ? "C" : "B");

  // ① 第一屏：全链路实况搭配总览（3 秒看清拍一集短剧的每一步现在到底谁在干活）
  const stageCell = (stepNo, title, role, kindKey, fallbackModel) => {
    const c = config[kindKey] || {};
    const ready = !!c.api_key_set && !!c.model;
    const provName = c.profile_name || c.provider_name || (activeProfile && activeProfile.name) || "未配置";
    const modName = c.model || fallbackModel || "待配置";
    return `<div style="padding:14px 16px;border:1px solid ${ready ? "var(--line)" : "var(--warn-line)"};background:${ready ? "var(--surface)" : "var(--warn-soft)"};border-radius:var(--radius-md);display:flex;flex-direction:column;gap:6px">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
        <span style="font-size:var(--fs-meta);color:var(--dim);font-weight:600">${stepNo} · ${esc(title)}</span>
        <span class="pill ${ready ? "ok" : "gold"}" style="font-size:var(--fs-micro)">${ready ? "就绪" : "待配"}</span>
      </div>
      <div style="font-size:var(--fs-table);font-weight:600;color:var(--ink)">${esc(provName)}</div>
      <div style="font-size:var(--fs-meta);color:var(--dim);overflow-wrap:anywhere"><code>${esc(modName)}</code></div>
      <div style="font-size:var(--fs-micro);color:var(--dim-2);margin-top:auto">${esc(role)}</div>
    </div>`;
  };
  const tierChip = (label, info) => `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:7px 10px;border-radius:var(--radius);background:${info.specialized ? "var(--ok-soft)" : "var(--surface-2)"};border:1px solid ${info.specialized ? "var(--ok-line)" : "var(--line)"}">
      <span style="font-size:var(--fs-meta);font-weight:600;color:var(--ink-2)">${esc(label)}</span>
      <span style="font-size:var(--fs-meta);color:${info.specialized ? "var(--ok)" : "var(--dim)"};text-align:right">
        <b>${esc(info.prof.replace(/（.*?）/g, "").replace(/ · .*$/, ""))}</b> · <code>${esc(info.model)}</code>
      </span>
    </div>`;
  const pipelineBoard = `<div class="card" style="margin-bottom:16px">
    <div class="model-kind-head" style="margin-bottom:12px">
      <div class="mk-title">${ico("sparkle")}<div><b>当前制片流水线搭配（拍 1 集短剧 · 谁干什么活）</b>
        <span>下面 4 个工位就是你点「生成剧集」时系统实际调用的模型组合；视频环节按镜头类型自动分派给最擅长的厂商</span></div></div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        <span class="pill ${rp.enabled ? "ok" : ""}">${rp.enabled ? "已开启多模型智能分工" : "当前为单模型模式"}</span>
        <button class="btn ghost sm" onclick="scrollToRoutingCard()">调整分工 ↓</button>
      </div>
    </div>
    ${profileNotice}
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin-top:10px">
      ${stageCell("工位 1", "剧本与分镜编剧", "写剧本、拆场次、定情绪节拍", "text", "qwen4-max")}
      ${stageCell("工位 2", "定妆照与关键帧", "主角三视图、道具锁图、首尾帧", "image", "wan2.7-image-pro")}
      ${stageCell("工位 3", "角色情感配音", "锁角色声线、童声/成人声不串音", "tts", "qwen-audio-3.0-tts-plus")}
    </div>
    <div style="margin-top:10px;padding:14px 16px;border:1px solid var(--accent-line);background:var(--accent-soft);border-radius:var(--radius-md)">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px">
        <div>
          <span style="font-size:var(--fs-meta);color:var(--accent);font-weight:600">工位 4 · 视频画面生成（按镜头自动分工 · 决定成片上限）</span>
          <div style="font-size:var(--fs-micro);color:var(--dim);margin-top:2px">常规大场景走省钱主力，近景飙戏/道具锁/物理爆发自动切换顶流专精模型</div>
        </div>
        <span class="pill ${coreCount === coreKinds.length ? "ok" : "gold"}">核心 ${coreCount}/${coreKinds.length} 就绪</span>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:8px">
        ${tierChip("常规 / 大场景镜（~70%）", tStd)}
        ${tierChip("黄金 3 秒 / 近景对白", tDlg)}
        ${tierChip("多人同框 / 道具强锁", tMul)}
        ${tierChip("大鱼跃水 / 物理大动作", tAct)}
      </div>
    </div>
  </div>`;

  // ② 第二屏：3 套可视化推荐搭配套餐（像选配置一样直观，一眼知道怎么配、缺哪把 Key）
  const checkDot = (ok, text) => `<div style="display:flex;align-items:center;gap:6px;font-size:var(--fs-meta);color:${ok ? "var(--ink-2)" : "var(--dim)"}">
    <span style="display:inline-block;width:7px;height:7px;border-radius:999px;background:${ok ? "var(--ok)" : "var(--line-strong)"};flex-shrink:0"></span>
    <span>${text}</span>
  </div>`;
  const hasBase = !!(activeProfile && activeProfile.api_key_set);
  const planCard = (id, title, badge, price, desc, itemsHtml, btnLabel, btnPrimary) => {
    const isOn = activePlan === id;
    return `<div style="padding:16px;border:1px solid ${isOn ? "var(--accent)" : "var(--line)"};background:${isOn ? "var(--accent-soft)" : "var(--surface)"};border-radius:var(--radius-md);display:flex;flex-direction:column;gap:10px">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
        <div>
          <div style="font-size:var(--fs-table);font-weight:700;color:var(--ink)">${esc(title)}</div>
          <div style="font-size:var(--fs-micro);color:var(--dim);margin-top:2px">${esc(price)}</div>
        </div>
        ${isOn ? '<span class="pill ok">✓ 当前搭配</span>' : (badge ? `<span class="pill">${esc(badge)}</span>` : "")}
      </div>
      <div style="font-size:var(--fs-meta);color:var(--dim);line-height:1.6">${esc(desc)}</div>
      <div style="display:flex;flex-direction:column;gap:5px;padding-top:6px;border-top:1px solid var(--line)">${itemsHtml}</div>
      ${canEdit ? `<div style="margin-top:auto;padding-top:8px">
        <button class="btn ${btnPrimary && !isOn ? "" : "ghost"} sm" style="width:100%" onclick="applyResearchPlan('${id}')">${isOn ? "重新校准此搭配" : esc(btnLabel)}</button>
      </div>` : ""}
    </div>`;
  };
  const recipeSection = `<div class="card" style="margin-bottom:16px">
    <div class="model-kind-head" style="margin-bottom:12px">
      <div class="mk-title">${ico("doc")}<div><b>不知道怎么搭配？直接选 1 套行业成熟方案</b>
        <span>点下方任意套餐一键完成镜头路由绑定；缺哪把 Key 点卡片里的快捷按钮补上就行，不改主底座</span></div></div>
    </div>
    <div class="grid3" style="gap:12px">
      ${planCard(
        "A", "方案 A · 百炼单核极简版", "省钱试跑", "约 ¥50–120 / 集",
        "只需 1 把阿里云百炼 Key 全包剧本、出图、配音与全部视频，适合低成本快速验证故事。",
        checkDot(hasBase, "全链路底座：百炼 Wan 3.0" + (hasBase ? "（已就绪）" : "（待配置）"))
        + checkDot(true, "无需额外厂商 Key，开箱即跑"),
        "切换为方案 A", false
      )}
      ${planCard(
        "B", "方案 B · 黄金三模型爆款版", "推荐主力", "约 ¥150–350 / 集",
        "80% 常规镜用百炼省钱，近景飙戏/道具锁用 Seedance 2.5，物理大动作爆发用可灵 Kling 4.0。",
        checkDot(hasBase, "常规跑量 + 编剧配音：百炼 Wan 3.0" + (hasBase ? " ✓" : "（待配）"))
        + checkDot(!!seedanceProf, "近景对白 + 多人/道具锁：火山 Seedance 2.5" + (seedanceProf ? " ✓" : "（待补 Key）"))
        + checkDot(!!klingProf, "跃水/打斗物理爆发：可灵 Kling 4.0" + (klingProf ? " ✓" : "（待补 Key）")),
        "一键套用黄金三模型", true
      )}
      ${planCard(
        "C", "方案 C · 海外出海精品版", "英文出海", "约 ¥180–400 / 集",
        "面向海外 Shorts/Reels 英文剧，核心特写与对白交给 Google Veo 3.1 原生 48kHz 音画。",
        checkDot(hasBase, "编剧/定妆/常规镜：百炼主底座" + (hasBase ? " ✓" : "（待配）"))
        + checkDot(!!veoProf, "核心对白与特写：Google Veo 3.1" + (veoProf ? " ✓" : "（待补 Key）")),
        "切换为海外 Veo 方案", false
      )}
    </div>
  </div>`;

  // ③ 第三屏：我的供应商与密钥库（清晰区分主底座与专精模型）
  const profilesSection = `<div class="card" style="margin-bottom:16px">
    <div class="model-kind-head">
      <div class="mk-title">${ico("sliders")}<div><b>我的供应商与密钥（第 1 步在这里填 Key）</b>
        <span>每家供应商只建 1 条卡片：全能底座负责剧本/图/配音/常规镜，视频专精模型（Seedance / 可灵）只需填视频 Key 即可参与混编</span></div></div>
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
        ${canEdit ? `
          <button class="btn ghost sm" onclick="openProfileWithTemplate('google_gemini')">＋ Google Gemini（旗舰生图）</button>
          <button class="btn ghost sm" onclick="openProfileWithTemplate('volcengine')">＋ 火山 Seedance 2.5</button>
          <button class="btn ghost sm" onclick="openProfileWithTemplate('kling_official')">＋ 可灵 Kling 4.0</button>
          <button class="btn sm" onclick="openProfileModal(null, false)">${ico("plus")} 添加其他厂商</button>
        ` : ""}
      </div>
    </div>
    <div class="model-providers" style="margin-top:12px">
      ${profiles.length
        ? profiles.map(p => modelProfileRow(p, canEdit, rp, rTiers)).join("")
        : `<div class="model-prov-empty" style="padding:14px 4px">
            还没有配置任何供应商。先点右上角添加「阿里云百炼」主底座，再按需补「火山 Seedance 2.5」与「可灵 Kling 4.0」。</div>`}
    </div>
    <div class="muted" style="font-size:var(--fs-meta);margin-top:12px;line-height:1.7">
      密钥仅显示末四位、永不回传明文；${esc((d.persistence || {}).note || "配置安全保存在服务端数据库")}。${canEdit ? "" : "当前角色只读，只有管理员可以修改。"}
    </div>
  </div>`;

  // ④ 第四屏：视频镜头分工微调 & 预算护栏
  const routingSection = `<div class="card" id="routing_policy_card" style="margin-bottom:16px">
    <div class="model-kind-head">
      <div class="mk-title">${ico("route")}<div><b>视频镜头分工微调 & 预算护栏（第 2 步在这里定谁拍哪类镜）</b>
        <span>不想动就用上面套餐的默认分工；想微调时改下拉框并点右下角「保存分工与预算」即可</span></div></div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        <span class="pill ${rp.enabled ? "ok" : ""}">${rp.enabled ? "混编分工已开启" : "单模型模式"}</span>
        ${canEdit ? `<label style="display:flex;align-items:center;gap:6px;font-size:var(--fs-sm);font-weight:600;cursor:pointer">
          <input type="checkbox" id="rp_enabled" ${rp.enabled ? "checked" : ""} style="width:auto"> 开启按镜型分工</label>` : ""}
      </div>
    </div>
    <div class="table-scroll" style="margin-top:10px"><table>
      <thead><tr><th>遇到这类镜头</th><th>当前实际执行模型</th><th>指定由哪家来拍</th><th>抽卡次数</th></tr></thead><tbody>
      ${rTiers.map(t => {
        const selPid = (rp.tier_profiles || {})[t.id] || "";
        const tk = (rp.tier_takes || {})[t.id] || 1;
        const eff = resolveTierDisplay(t.id);
        return `<tr>
          <td><b>${esc(t.label)}</b><div class="muted" style="font-size:var(--fs-micro)">${esc(t.desc)}</div></td>
          <td>
            <span class="pill ${eff.specialized ? "ok" : ""}" style="font-size:var(--fs-micro)">${esc(eff.prof)}</span>
            <div class="muted" style="font-size:var(--fs-micro);margin-top:3px"><code>${esc(eff.model)}</code></div>
          </td>
          <td><select id="rp_tp_${t.id}" ${canEdit ? "" : "disabled"} style="min-width:220px;padding:6px 8px;font-size:var(--fs-sm)">${_routingProfileOptions(profiles, selPid)}</select></td>
          <td><select id="rp_tk_${t.id}" ${canEdit ? "" : "disabled"} style="width:76px;padding:6px 8px;font-size:var(--fs-sm)">${[1,2,3,4].map(n => `<option value="${n}" ${tk === n ? "selected" : ""}>${n} 次</option>`).join("")}</select></td>
        </tr>`;
      }).join("")}
      </tbody></table></div>
    <div style="display:flex;gap:14px;flex-wrap:wrap;align-items:center;margin-top:12px;padding-top:12px;border-top:1px solid var(--line)">
      <label style="display:flex;align-items:center;gap:6px;font-size:var(--fs-sm)">
        <span class="muted">默认项目预算上限 ¥</span>
        <input id="rp_cap" type="number" min="0" step="100" ${canEdit ? "" : "disabled"} value="${rp.budget_cap_cny != null ? rp.budget_cap_cny : 5000}" style="width:110px;padding:5px 8px"></label>
      <label style="display:flex;align-items:center;gap:6px;font-size:var(--fs-sm)">
        <span class="muted">预警线 %</span>
        <input id="rp_warn" type="number" min="10" max="100" ${canEdit ? "" : "disabled"} value="${rp.warn_pct || 80}" style="width:72px;padding:5px 8px"></label>
      <label style="display:flex;align-items:center;gap:6px;font-size:var(--fs-sm)">
        <input type="checkbox" id="rp_hard" ${rp.hard_stop !== false ? "checked" : ""} ${canEdit ? "" : "disabled"} style="width:auto"> 超预算硬阻断保护</label>
      ${canEdit ? `<button class="btn sm" style="margin-left:auto" onclick="saveGlobalRoutingPolicy()">保存分工与预算</button>` : ""}
    </div>
  </div>`;

  // ⑤ 底部折叠区：用量统计 + 高级按单类配置 + 工程技术参考（默认收起，不干扰日常配置视线）
  const advancedFold = `
    <details class="meta-fold" style="margin-bottom:12px">
      <summary><b>累计调用与实耗现金账本</b><span style="margin-left:auto;font-size:var(--fs-meta)">实耗 ¥${actualCny} · 调用 ${us.calls || 0} 次 · 出图 ${us.image_count || 0} 张 · 视频 ${us.video_seconds || 0}s ▾</span></summary>
      <div style="padding-top:10px">${usageStrip}</div>
    </details>
    <details class="meta-fold" style="margin-bottom:12px" ontoggle="if(this.open && !this.dataset.loaded){this.dataset.loaded='1';loadModelLogsPanel('global_model_logs_panel',{});}">
      <summary><b>全站大模型调用日志分析（按项目 / 日期 / 模型 / 异常）</b><span style="margin-left:auto;font-size:var(--fs-meta)">展开分析 · 也可走左侧「调用日志」独立模块 ▾</span></summary>
      <div style="display:flex;justify-content:flex-end;padding-top:10px;margin-bottom:8px"><button class="btn ghost sm" onclick="openStandaloneModelLogs('')">打开独立调用日志模块 →</button></div>
      <div id="global_model_logs_panel"><div class="muted" style="font-size:var(--fs-sm)">点击展开加载全站调用日志分析…</div></div>
    </details>
    <details class="meta-fold" style="margin-bottom:12px" ${profiles.length ? "" : "open"}>
      <summary><b>高级：按单类独立覆盖（一般无需展开）</b><span style="margin-left:auto;font-size:var(--fs-meta)">核心 ${coreCount}/3 · 进阶 ${optCount}/3 ▾</span></summary>
      <p class="muted" style="font-size:var(--fs-sm);line-height:1.8;margin:8px 0 12px">
        常规只需维护上方「供应商与密钥」与「镜头分工」；仅当你希望为配乐/口型或某一类单独混搭其他渠道时才需展开此区。</p>
      <div class="model-kind-grid">${coreCards}</div>
      <div class="model-kind-grid" style="margin-top:16px">${optCards}</div>
    </details>
    <details class="meta-fold">
      <summary><b>模型能力矩阵与商用合规参考（M17 规范）</b><span style="margin-left:auto;font-size:var(--fs-meta)">点击展开 ▾</span></summary>
      <div class="table-scroll" style="margin-top:10px"><table>
        <thead><tr><th>能力维度</th><th>说明</th></tr></thead><tbody>
        ${(d.capabilities || []).map(c => `<tr><td><code>${esc(c)}</code></td><td>${esc({
          reference_image: "参考图（r2v 多参考，角色一致性命门）",
          reference_video: "参考视频", first_last_frame: "首尾帧（衔接镜）",
          multi_shot: "多镜头一次调用", camera_control: "运镜枚举与相机控制",
          focal_dof: "焦距与景深模拟", resolution_aspect: "分辨率与画幅",
          native_audio: "原生音频", duration: "时长上限", cost: "单位成本", latency: "平均耗时",
        }[c] || c)}</td></tr>`).join("")}
        </tbody></table></div>
      <div class="kv" style="margin-top:12px">
        <div class="k">不得内置分发</div><div>${((d.licenses || {}).bundle_forbidden || []).map(x => `<span class="pill bad">${esc(x)}</span>`).join(" ")}</div>
        <div class="k">非商用模型</div><div>${((d.licenses || {}).non_commercial || []).map(x => `<span class="pill bad">${esc(x)}</span>`).join(" ")}</div>
      </div>
    </details>`;

  setMain({
    title: "模型与预算",
    left: "<button class=\"btn ghost sm\" onclick=\"go('model-guide')\">配置指南</button>",
    top: `<div class="right">
      <span class="pill ${rp.enabled ? "ok" : ""}">${rp.enabled ? "黄金混编已启用" : "单主方案模式"}</span>
      ${activeProfile ? `<span class="pill ${activeProfile.billing_mode === "token_plan" ? "gold" : "ok"}">主底座：${esc(activeProfile.name)}</span>` : ""}
      <span class="pill ${coreCount === coreKinds.length ? "ok" : ""}">核心 ${coreCount}/${coreKinds.length}</span></div>`,
    body: `${pipelineBoard}${recipeSection}${profilesSection}${routingSection}${advancedFold}`,
  }, true);
}

/* ---------- 设置与团队（Linear/Vercel 现代双栏 Studio 中心） ---------- */
let SETTINGS_TAB = "appearance";
let SETTINGS_STATE = { me: {}, health: null };

async function viewSettings(tab) {
  window._CURRENT_VIEW = "settings";
  if (tab && ["appearance", "account", "team", "system"].includes(tab)) SETTINGS_TAB = tab;
  const [me, health, teamData] = await Promise.all([
    api("/api/auth/me").catch(() => ({})),
    fetch("/health").then(r => r.ok ? r.json() : null).catch(() => null),
    api("/api/team?limit=" + TEAM.limit + "&offset=" + ((TEAM.page - 1) * TEAM.limit)).catch(() => null),
  ]);
  SETTINGS_STATE = { me: me || {}, health };
  if (teamData) {
    TEAM.items = teamData.items || [];
    TEAM.total = teamData.total || 0;
    TEAM.summary = teamData.summary || {};
    TEAM.roles = teamData.roles || {};
    TEAM.me = me || {};
    TEAM.pages = Math.max(1, Math.ceil(TEAM.total / TEAM.limit));
  }
  renderSettingsView();
}

function pickSettingsTab(tab) {
  SETTINGS_TAB = tab;
  renderSettingsView();
}

function renderSettingsView() {
  const me = SETTINGS_STATE.me || {};
  const health = SETTINGS_STATE.health;
  const mode = localStorage.getItem("aado_theme") || "light";
  const initial = String(me.username || "A").slice(0, 1).toUpperCase();
  const isAdmin = me.role === "admin";
  const roleOpts = Object.entries(TEAM.roles || {}).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");

  const navItems = [
    ["appearance", "外观与偏好", "sun"],
    ["account", "账户与安全", "face"],
    ["team", "团队与权限", "users"],
    ["system", "系统与诊断", "pulse"],
  ];

  const themeCard = (key, label, sub, previewCls) => `
    <button type="button" class="theme-card ${mode === key ? "on" : ""}" onclick="setTheme('${key}')">
      <div class="theme-preview ${previewCls}">
        <div class="tp-side"><i></i><i></i><i></i></div>
        <div class="tp-main">
          <div class="tp-bar"><span></span><b></b></div>
          <div class="tp-cards"><div></div><div></div></div>
        </div>
      </div>
      <div class="theme-card-foot">
        <div><b>${label}</b><small>${sub}</small></div>
        ${mode === key ? `<span class="pill acc" style="font-size:10px">${ico("check")}</span>` : ""}
      </div>
    </button>`;

  let panelHtml = "";
  if (SETTINGS_TAB === "appearance") {
    panelHtml = `
      <div class="setting-card">
        <div class="setting-card-head">
          <div><h3>界面外观主题</h3><p>选择适合当前审片环境的 Studio 视觉模式，自动同步侧栏与预览台</p></div>
          <span class="pill acc">${{ light: "浅色 Light", dark: "深色 Dark", system: "跟随系统" }[mode] || "浅色"}</span>
        </div>
        <div class="theme-cards">
          ${themeCard("light", "浅色 Studio", "高明度微暖中性灰，适合日间剧本与表格校对", "tp-light")}
          ${themeCard("dark", "深色 Screening", "专业调色审片暗房灰，突出成片与关键帧色彩", "tp-dark")}
          ${themeCard("system", "跟随系统", "随操作系统日夜模式自动切换", "tp-sys")}
        </div>
      </div>
      <div class="setting-card">
        <div class="setting-card-head">
          <div><h3>效率快捷键</h3><p>全站支持键盘直达操作</p></div>
        </div>
        <div class="setting-row"><div><b>全局命令面板</b><small>快速搜索项目、角色与页面</small></div><code>⌘K / Ctrl+K</code></div>
        <div class="setting-row"><div><b>聚焦列表搜索</b><small>在项目与资产页快速定位</small></div><code>/</code></div>
        <div class="setting-row"><div><b>关闭当前弹窗</b><small>退出模态框或审片详情</small></div><code>Esc</code></div>
      </div>`;
  } else if (SETTINGS_TAB === "account") {
    panelHtml = `
      <div class="setting-card">
        <div class="setting-card-head">
          <div><h3>个人档案</h3><p>当前登录的工作台身份与 RBAC 角色权限</p></div>
        </div>
        <div style="display:flex;align-items:center;gap:14px;padding:6px 0 14px">
          <div class="avatar lg">${esc(initial)}</div>
          <div>
            <div style="display:flex;align-items:center;gap:8px">
              <b style="font-size:16px">${esc(me.username || "admin")}</b>
              <span class="pill acc">${esc(me.role_label || me.role || "管理员")}</span>
              <span class="pill ok">已验证会话</span>
            </div>
            <div class="muted" style="font-size:var(--fs-sm);margin-top:4px">拥有权限：${isAdmin ? "全局模型配置、团队管理、全部制片与交付写入" : "项目制片与资产协作权限"}</div>
          </div>
        </div>
        <div class="setting-row"><div><b>会话鉴权方式</b><small>Bearer Token 本地安全存储</small></div><span class="pill">JWT / HMAC</span></div>
        <div class="setting-row"><div><b>角色边界</b><small>法务角色只读；管理员掌管模型 Key 与成员权限</small></div><span class="muted">${esc(me.role || "admin")}</span></div>
      </div>
      <div class="danger-zone">
        <div class="setting-row" style="border:0;padding:0">
          <div><b style="color:var(--bad)">退出当前登录</b><small>清除本机 Token 并返回登录页（不会影响云端正在进行的制片数据）</small></div>
          <button class="btn danger-ghost" onclick="confirmDialog('确认退出登录？','退出后需重新输入用户名与密码进入制片工作台。',()=>logout(),'确认退出')">${ico("logout")} 退出登录</button>
        </div>
      </div>`;
  } else if (SETTINGS_TAB === "team") {
    panelHtml = `
      <div class="stats" style="margin-bottom:14px">
        <div class="stat"><div class="k">${TEAM.total || 0}</div><div class="l">成员总数</div></div>
        <div class="stat"><div class="k">${(TEAM.summary || {}).active || 0}</div><div class="l">启用中</div></div>
        <div class="stat"><div class="k">${(TEAM.summary || {}).admins || 0}</div><div class="l">管理员</div></div>
        <div class="stat"><div class="k">${(TEAM.summary || {}).inactive || 0}</div><div class="l">已停用</div></div>
      </div>
      ${isAdmin ? `<div class="setting-card">
        <div class="setting-card-head"><div><h3>新增团队成员</h3><p>按分工授予制片、导演、编剧、剪辑、QC 或法务角色</p></div></div>
        <div class="toolbar" style="margin:0">
          <input id="tm_user" placeholder="用户名" style="max-width:170px">
          <input id="tm_pass" type="password" placeholder="初始密码（≥6 位）" style="max-width:180px">
          <select id="tm_role" style="max-width:150px">${roleOpts}</select>
          <button class="btn sm" onclick="createMember()">${ico("plus")} 添加成员</button>
        </div>
      </div>` : ""}
      <div class="setting-card" style="padding:0;overflow:hidden">
        <div class="table-scroll"><table>
          <thead><tr><th>成员</th><th>角色</th><th>状态</th><th>创建时间</th>${isAdmin ? "<th>操作</th>" : ""}</tr></thead>
          <tbody>${(TEAM.items || []).map(u => `<tr>
            <td><div style="display:flex;align-items:center;gap:8px">
              <span class="avatar">${esc(String(u.username || "U").slice(0, 1).toUpperCase())}</span>
              <span>${esc(u.username)}${u.username === me.username ? ' <span class="pill acc" style="font-size:10px">我</span>' : ""}</span>
            </div></td>
            <td><span class="pill ${u.role === "admin" ? "gold" : ""}">${esc(u.role_label || u.role)}</span></td>
            <td><span class="pill ${u.active ? "ok" : ""}">${u.active ? "启用" : "停用"}</span></td>
            <td>${esc(fmtDateTime(u.created_at))}</td>
            ${isAdmin ? `<td><button class="btn ghost sm" onclick="editMember(${u.id})">编辑</button>
              ${u.username === me.username ? "" : `<button class="btn danger-ghost sm" style="margin-left:4px" onclick="deleteMember(${u.id})">删除</button>`}</td>` : ""}
          </tr>`).join("") || `<tr><td colspan="5" style="text-align:center;color:var(--dim)">暂无团队成员</td></tr>`}</tbody>
        </table></div>
      </div>`;
  } else {
    panelHtml = `
      <div class="setting-card">
        <div class="setting-card-head">
          <div><h3>服务健康与 API 诊断</h3><p>实时检测后端引擎、数据库连接与接口文档入口</p></div>
          <span class="pill ${health && health.status === "ok" ? "ok" : "bad"}">${health && health.status === "ok" ? "运行正常" : "检测异常"}</span>
        </div>
        <div class="setting-row"><div><b>健康检查端点</b><small>实时探测 FastAPI 服务与数据库连通性</small></div><a class="btn ghost sm" href="/health" target="_blank">/health ↗</a></div>
        <div class="setting-row"><div><b>OpenAPI 交互文档</b><small>查看全部 REST 接口契约与在线调试</small></div><a class="btn ghost sm" href="/docs" target="_blank">/docs ↗</a></div>
        <div class="setting-row"><div><b>短剧工业化内核</b><small>500 集分季规划 · O(1) 滚动记忆 · 五维留存打分 · 四轨母版合成</small></div><span class="pill ok">v2.0 Industrial</span></div>
      </div>`;
  }

  setMain({
    title: "设置与团队",
    top: `<div class="right"><span class="pill">${esc(me.username || "admin")} · ${esc(me.role_label || me.role || "管理员")}</span></div>`,
    body: `<div class="settings-shell">
      <nav class="settings-nav">
        ${navItems.map(([k, lbl, ic]) => `<button type="button" class="settings-nav-item ${SETTINGS_TAB === k ? "on" : ""}" onclick="pickSettingsTab('${k}')">${ico(ic)}<span>${lbl}</span></button>`).join("")}
      </nav>
      <div class="settings-body">${panelHtml}</div>
    </div>`,
  }, true);
}

