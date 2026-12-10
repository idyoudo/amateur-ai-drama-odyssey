// AADO Studio Bootstrapper (modular frontend split into /static/js/*.js)
/* ---------- 启动 ---------- */
function boot() {
  applyTheme();
  if (!hasToken()) return renderLogin();
  const r = parseHash();
  if (r.name === "project") CUR.stage = r.stage || null;
  navigate(r.name, (r.name === "project" || r.name === "model-add") ? r.param : undefined).catch(viewError);
}
boot();

/* ── 模块参数（每个模块关键输入 + 推荐值） ── */
function fieldHtml(f, val) {
  const v = val === undefined ? f.default : val;
  const rec = f.rec ? `<span class="rec">· ${esc(f.rec)}</span>` : "";
  let control;
  if (f.type === "select") {
    control = `<select data-pk="${esc(f.key)}">${(f.options || []).map(o =>
      `<option value="${esc(o)}"${String(o) === String(v) ? " selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  } else if (f.type === "bool") {
    control = `<select data-pk="${esc(f.key)}"><option value="true"${v ? " selected" : ""}>是</option><option value="false"${!v ? " selected" : ""}>否</option></select>`;
  } else if (f.type === "number") {
    control = `<input type="number" data-pk="${esc(f.key)}" value="${esc(v)}"${f.min !== undefined ? ` min="${f.min}"` : ""}${f.max !== undefined ? ` max="${f.max}"` : ""}>`;
  } else {
    control = `<input data-pk="${esc(f.key)}" value="${esc(v)}">`;
  }
  return `<div class="fld"><small>${esc(f.label)}${rec}</small>${control}</div>`;
}
async function attachParams(st) {
  if (!st) return;
  const el = $("#stagedetail"); if (!el) return;
  const mod = (st.stage.match(/^M\d+/) || [""])[0];
  if (!mod) return;
  const detail = el.querySelector(".detail") || el;
  const panel = document.createElement("details");
  panel.className = "params"; panel.open = false;
  panel.innerHTML = `<summary>参数设置 <span class="muted">· ${esc(mod)} · 点击展开加载（未填用推荐默认值）</span></summary>
    <div class="pm-inner" style="margin-top:12px"><div class="muted" style="font-size:var(--fs-sm)">加载参数配置中…</div></div>`;
  detail.appendChild(panel);
  panel.addEventListener("toggle", async () => {
    if (!panel.open || panel.dataset.loaded) return;
    panel.dataset.loaded = "1";
    const inner = panel.querySelector(".pm-inner");
    let d; try { d = await api("/api/dramas/" + CUR.id + "/module-params"); } catch (e) { inner.innerHTML = `<div class="muted">加载失败</div>`; return; }
    const spec = (d.modules || {})[mod];
    if (!spec) { inner.innerHTML = `<div class="muted">该模块无额外可调参数</div>`; return; }
    panel.querySelector("summary").innerHTML = `参数设置 <span class="muted">· ${esc(spec.title)} · 未填用推荐默认值</span>`;
    inner.innerHTML = `<div class="grid3">${spec.fields.map(f => fieldHtml(f, spec.values[f.key])).join("")}</div>
      <div class="form-actions"><button class="btn sm" id="pmsave">保存参数</button>
        <span class="muted" style="font-size:var(--fs-meta)">参数参与该模块生成；留空使用推荐值</span></div>`;
    inner.querySelector("#pmsave").onclick = async () => {
      const values = {};
      panel.querySelectorAll("[data-pk]").forEach(inp => {
        const k = inp.dataset.pk; let v = inp.value;
        const f = spec.fields.find(x => x.key === k);
        if (f && f.type === "number") v = Number(v);
        else if (f && f.type === "bool") v = (v === "true");
        values[k] = v;
      });
      try { await api("/api/dramas/" + CUR.id + "/module-params/" + mod, { method: "PUT",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ values }) });
        toast("参数已保存");
      } catch (e) { toast("保存失败：" + e.message); }
    };
  });
}

/* ── 开源工具 ── */
var TOOL_GROUP = "全部";
function toolData() { return window.OPEN_TOOLS || { groups: ["全部"], items: [] }; }
function toolCardHtml(t) {
  const deployed = t.group === "已部署" && t.url;
  return `<article class="tool-card">
    <div class="tool-head">
      <span class="tool-ico">${ico(t.icon || "box")}</span>
      <div class="tool-title"><h3>${esc(t.name)}</h3>
        <div class="tool-by">${esc(t.author)} · ★ ${esc(t.stars)} · ${esc(t.license)}</div></div>
      <span class="pill ${esc(t.status || "")}">${esc(t.group)}</span>
    </div>
    <p class="tool-desc">${esc(t.desc)}</p>
    <div class="tool-best"><b>适合</b>${esc(t.best)}</div>
    <div class="tool-note">${esc(t.note)}</div>
    <div class="tool-actions">
      ${deployed ? `<a class="btn sm" href="${esc(t.url)}" target="_blank" rel="noopener noreferrer">打开工具 ↗</a>` : ""}
      <a class="btn ghost sm" href="${esc(t.repo)}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>
    </div>
  </article>`;
}
function renderTools() {
  const grid = $("#toolgrid");
  if (!grid) return;
  const group = TOOL_GROUP || "全部";
  const list = toolData().items.filter(t => group === "全部" || t.group === group);
  grid.innerHTML = list.map(toolCardHtml).join("")
    || `<div class="card empty">这个分类还没有项目</div>`;
  $$(".tool-filter").forEach(b => b.classList.toggle("on", b.dataset.group === group));
}
function pickToolGroup(g) { TOOL_GROUP = g; renderTools(); }
function viewTools() {
  const d = toolData();
  const groups = d.groups || ["全部"];
  if (!TOOL_GROUP || groups.indexOf(TOOL_GROUP) < 0) TOOL_GROUP = "全部";
  setMain({
    title: "开源工具",
    top: `<div class="right"><span class="pill">${d.items.filter(t => t.group === "已部署").length} 个已部署</span></div>`,
    body: `
      <div class="card tool-hero">
        <div class="guide-hero-t">站在开源项目的肩膀上</div>
        <p class="muted">这些项目独立部署在服务器上，AADO 只提供入口链接，不写入 AADO 的数据库与流水线。已部署项直接通过服务器端口访问，无需登录。</p>
        <div class="video-path tool-path">
          <span><b>1</b> 短剧/漫剧全流程：ToonFlow</span>
          <span><b>2</b> 一键短视频：MoneyPrinterTurbo</span>
          <span><b>3</b> 解说二创：NarratoAI（外链）</span>
        </div>
      </div>
      <div class="video-filters">
        ${groups.map(g => `<button class="video-filter tool-filter ${g === TOOL_GROUP ? "on" : ""}" data-group="${esc(g)}" onclick="pickToolGroup('${esc(g)}')">${esc(g)}</button>`).join("")}
      </div>
      <div class="tool-grid" id="toolgrid"></div>

      <div class="card tool-security">
        <b>访问方式：直接打开</b>
        <p>已部署项在服务器 <code>101.200.220.4</code> 上直接对外提供，没有额外登录，点卡片上的「打开工具」即可。首次进入 ToonFlow 需在设置里填模型 Key；2 vCPU 下建议一次只跑一个生成任务。</p>
        <div class="tool-actions" style="margin-top:10px">
          <a class="btn sm" href="http://101.200.220.4:18588" target="_blank" rel="noopener">ToonFlow · 18588</a>
          <a class="btn sm" href="http://101.200.220.4:18501" target="_blank" rel="noopener">MoneyPrinterTurbo · 18501</a>
          <a class="btn sm" href="http://101.200.220.4:18502/docs" target="_blank" rel="noopener">MPT API · 18502</a>
        </div>
      </div>
      <p class="muted" style="font-size:var(--fs-meta);margin-top:16px;line-height:1.8">
        选型来自 5 人多智能体选举：ToonFlow、MoneyPrinterTurbo、NarratoAI 全票入选；AI 切条与 GPU 大模型只做外链。
        详细使用说明见仓库 <code>docs/guid/开源工具部署与使用.md</code>。
      </p>
    `
  });
  renderTools();
}

/* ── 视频课 ── */
var VIDEO_STAGE = "全部";
function videoCourses() { return window.VIDEO_COURSES || []; }
function videoCardHtml(c, i) {
  const embed = c.bvid
    ? `<button class="btn ghost sm" onclick="openBiliPlayer('${esc(c.bvid)}','${esc(c.title)}')">站内播放</button>` : "";
  return `<article class="video-card">
    <div class="video-thumb">
      <span class="video-platform">${esc(c.platform)}</span>
      <span class="video-play-ic">${ico("play")}</span>
      <span class="video-thumb-meta">${esc(c.meta)}</span>
    </div>
    <div class="video-body">
      <div class="video-kicker">${esc(c.stage)} · ${esc(c.level)}</div>
      <h3>${esc(c.title)}</h3>
      <div class="video-creator">${esc(c.creator)}</div>
      <ul class="video-why">${(c.why || []).map(w => `<li>${esc(w)}</li>`).join("")}</ul>
      <div class="video-foot">
        <span class="pill">${esc(c.price)}</span>
        <div class="video-actions">${embed}
          <a class="btn sm" href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">去学习 ↗</a></div>
      </div>
    </div>
  </article>`;
}
function renderVideos() {
  const grid = $("#videogrid");
  if (!grid) return;
  const stage = VIDEO_STAGE || "全部";
  const list = videoCourses().filter(c => stage === "全部" || c.stage === stage);
  grid.innerHTML = list.map(videoCardHtml).join("")
    || `<div class="card empty">这个分类还没有课程</div>`;
  $$(".video-filter").forEach(b => b.classList.toggle("on", b.dataset.stage === stage));
}
function pickVideoStage(stage) { VIDEO_STAGE = stage; renderVideos(); }
function openBiliPlayer(bvid, title) {
  if (!/^BV[0-9A-Za-z]+$/.test(bvid)) return;
  const m = document.createElement("div");
  m.className = "video-modal";
  m.innerHTML = `<div class="video-modal-box" role="dialog" aria-modal="true">
    <div class="video-modal-head"><b>${esc(title)}</b>
      <button class="video-modal-x" aria-label="关闭" onclick="this.closest('.video-modal').remove()">×</button></div>
    <div class="video-frame"><iframe src="https://player.bilibili.com/player.html?isOutside=true&bvid=${bvid}&page=1&high_quality=1&danmaku=0&autoplay=0" scrolling="no" frameborder="0" allowfullscreen></iframe></div>
    <div class="video-modal-foot">站内播放使用 B 站官方播放器；若加载失败，请点卡片上的「去学习」跳转。</div>
  </div>`;
  m.onclick = e => { if (e.target === m) m.remove(); };
  document.body.appendChild(m);
}
function viewVideos() {
  const list = videoCourses();
  const dy = window.VIDEO_DOUYIN || { creators: [] };
  const stages = ["全部"].concat(list.map(c => c.stage).filter((s, i, a) => s && a.indexOf(s) === i));
  if (!VIDEO_STAGE || stages.indexOf(VIDEO_STAGE) < 0) VIDEO_STAGE = "全部";
  setMain({
    title: "视频课",
    top: `<div class="right"><span class="pill">${list.length} 门 · 逐页核验</span></div>`,
    body: `
      <div class="card video-hero">
        <div class="guide-hero-t">跟着视频学，最快建立手感</div>
        <p class="muted">先看基础建立判断，再跟做一条完整流程，最后拆解案例。课程页讲「为什么」，视频课演示「怎么做」，两边对照着学。</p>
        <div class="video-path">
          <span><b>1</b> 基础：镜头与剪辑</span><i>→</i>
          <span><b>2</b> 全流程：做出一条</span><i>→</i>
          <span><b>3</b> 案例：拆解爆款</span><i>→</i>
          <span><b>4</b> 后期：调色与母版</span>
        </div>
      </div>
      <div class="video-filters">
        ${stages.map(s => `<button class="video-filter ${s === VIDEO_STAGE ? "on" : ""}" data-stage="${esc(s)}" onclick="pickVideoStage('${esc(s)}')">${esc(s)}</button>`).join("")}
      </div>
      <div class="video-grid" id="videogrid"></div>

      <h2 style="margin-top:30px">抖音精选 <span class="hint">给账号方向，不做易失效的链接</span></h2>
      <div class="card" style="padding:20px 24px">
        <p class="muted" style="margin:0 0 14px;line-height:1.8">${esc(dy.note || "")}</p>
        <div class="video-grid">${(dy.creators || []).map(c => `<div class="card video-dy"><b>${esc(c.name)}</b><p>${esc(c.why)}</p></div>`).join("")}</div>
      </div>
      <p class="muted" style="font-size:var(--fs-meta);margin-top:16px;line-height:1.8">
        课程链接、分 P 与播放量在 2026-10-19 逐页核验；平台可能删除或改价，以页面当期信息为准。
        B 站站内播放使用官方播放器，付费课程请通过「去学习」跳转购买。
      </p>
    `
  });
  renderVideos();
}

/* ── 短剧制作课程 ── */
var ACADEMY_CUR = "start";
function academyChapters() {
  return (window.ACADEMY && window.ACADEMY.chapters) || [];
}
function renderAcademyContent() {
  const list = academyChapters();
  const idx = Math.max(0, list.findIndex(c => c.id === ACADEMY_CUR));
  const c = list[idx] || {};
  const el = $("#academycontent");
  if (!el) return;
  const prev = idx > 0 ? list[idx - 1] : null;
  const next = idx < list.length - 1 ? list[idx + 1] : null;
  el.innerHTML = `
    <div class="help-eyebrow">${esc(c.eyebrow || "")}</div>
    <h2 class="help-title">${esc(c.title || "")}</h2>
    <p class="help-what">${esc(c.lede || "")}</p>
    <div class="course-meta"><span>第 ${idx + 1} / ${list.length} 章</span><span class="dot">·</span><span>建议 20–40 分钟</span><span class="dot">·</span><span>标准值可在 PRD 中回溯</span></div>
    <div class="course-body">${c.html || ""}</div>
    <div class="course-nav">
      ${prev ? `<button class="btn ghost sm" onclick="pickAcademy('${esc(prev.id)}')">← ${esc(prev.title)}</button>` : "<span></span>"}
      ${next ? `<button class="btn sm" onclick="pickAcademy('${esc(next.id)}')">${esc(next.title)} →</button>` : "<span></span>"}
    </div>`;
  el.querySelectorAll(".course-sec table").forEach(t => {
    if (t.parentElement && t.parentElement.classList.contains("table-scroll")) return;
    const wrap = document.createElement("div");
    wrap.className = "table-scroll";
    t.parentNode.insertBefore(wrap, t);
    wrap.appendChild(t);
  });
  el.querySelectorAll(".course-fig svg").forEach(svg => {
    if (svg.parentElement && svg.parentElement.classList.contains("fig-scroll")) return;
    const wrap = document.createElement("div");
    wrap.className = "fig-scroll";
    svg.parentNode.insertBefore(wrap, svg);
    wrap.appendChild(svg);
  });
}
function pickAcademy(id) {
  ACADEMY_CUR = id;
  $$(".help-item").forEach(x => x.classList.toggle("on", x.dataset.g === id));
  renderAcademyContent();
  const nav = $(".course-page .help-content");
  if (nav) nav.scrollTop = 0;
  window.scrollTo({ top: 0, behavior: "smooth" });
}
function viewAcademy() {
  const list = academyChapters();
  if (!list.length) {
    return setMain({ title: "短剧制作课程", body: `<div class="card empty">课程内容未加载，请刷新页面。</div>` });
  }
  if (!list.some(c => c.id === ACADEMY_CUR)) ACADEMY_CUR = list[0].id;
  setMain({
    title: "短剧制作课程",
    top: `<div class="right"><span class="pill">${list.length} 章 · 系统课程</span></div>`,
    body: `<div class="card help-page course-page" style="padding:0;overflow:hidden">
      <div class="help-body">
        <nav class="help-nav">
          ${list.map(c => {
            const n = String(c.eyebrow || "").split("·")[0].trim();
            return `<div class="help-item ${c.id === ACADEMY_CUR ? "on" : ""}" data-g="${esc(c.id)}" onclick="pickAcademy('${esc(c.id)}')"><b>${esc(n)}</b> ${esc(c.title)}</div>`;
          }).join("")}
        </nav>
        <div class="help-content" id="academycontent"></div>
      </div>
    </div>`
  });
  renderAcademyContent();
}

/* ── 使用指南 ── */
let HELP_CUR = "_intro";
function helpItemHtml(id, label) {
  return `<div class="help-item ${id === HELP_CUR ? "on" : ""}" data-g="${id}" onclick="pickHelp('${id}')">${esc(label)}</div>`;
}
function renderHelpContent() {
  const g = (window.GUIDES || {})[HELP_CUR] || {};
  const list = (arr, cls) => (arr || []).map(x => `<li>${esc(x)}</li>`).join("");
  $("#helpcontent").innerHTML = `
    <div class="help-eyebrow">${esc(window.GUIDES[HELP_CUR] ? (HELP_CUR === "_intro" ? "GETTING STARTED" : HELP_CUR) : "")}</div>
    <h2 class="help-title">${esc(g.title || "")}</h2>
    <p class="help-what">${esc(g.what || "")}</p>
    ${g.steps ? `<div class="help-sec"><div class="help-sec-t">怎么用</div><ol>${list(g.steps)}</ol></div>` : ""}
    ${g.params ? `<div class="help-sec"><div class="help-sec-t">参数与调优</div><ul>${list(g.params)}</ul></div>` : ""}
    ${g.tips ? `<div class="help-sec"><div class="help-sec-t">要点</div><ul>${list(g.tips)}</ul></div>` : ""}
    ${g.pitfalls ? `<div class="help-sec"><div class="help-sec-t">注意</div><ul>${list(g.pitfalls)}</ul></div>` : ""}`;
}
function pickHelp(id) {
  HELP_CUR = id;
  $$(".help-item").forEach(x => x.classList.toggle("on", x.dataset.g === id));
  renderHelpContent();
}
function openHelp(module) {
  const G = window.GUIDES || {};
  if (module && G[module]) HELP_CUR = module;
  else if (!G[HELP_CUR]) HELP_CUR = "_intro";
  go("help");
}
async function viewHelp() {
  const G = window.GUIDES || {};
  if (!G[HELP_CUR]) HELP_CUR = "_intro";
  const order = ["_intro", "M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9", "M10", "M11", "M12", "M13", "M14", "M15", "M16", "M17", "M18", "M19"];
  setMain({
    title: "使用指南",
    body: `<div class="course-banner">
      <div><b>想系统学习，而不只是查按钮？</b>
        <p>14 章课程从镜头语言讲到四层声音、母版 QC 与商业平台选型，附练习与术语表。</p></div>
      <button class="btn sm" onclick="go('academy')">进入短剧制作课程</button>
    </div>
    <div class="card help-page" style="padding:0;overflow:hidden">
      <div class="help-body">
        <nav class="help-nav">
          ${order.map(id => helpItemHtml(id, id === "_intro" ? "总览 · 快速开始" : (G[id] ? `${id} ${G[id].title}` : id))).join("")}
        </nav>
        <div class="help-content" id="helpcontent"></div>
      </div></div>`,
  }, true);
  renderHelpContent();
}

/* C6：一键示例项目 */
async function seedDemo() {
  try {
    const d = await api("/api/demos/seed", { method: "POST" });
    toast(d.created ? "示例项目已创建" : "示例项目已存在");
    go("project:" + d.id);
  } catch (e) { toast("创建失败：" + e.message); }
}

/* C5：命令面板（⌘K） */
let _cmdData = null, _cmdIdx = 0, _cmdItems = [];
async function openCommand() {
  let projs = [], assets = null, loadErr = "";
  try { projs = (await api("/api/dramas?limit=200&offset=0&sort=title&fields=brief")).items || []; } catch (e) { loadErr = e.message; }
  try { assets = await api("/api/assets/summary?limit=60"); } catch (e) { loadErr = loadErr || e.message; }
  const cmds = [
    { label: "概览", kind: "页面", act: () => go("overview") },
    { label: "项目", kind: "页面", act: () => go("projects") },
    { label: "资产库", kind: "页面", act: () => go("assets") },
    { label: "生成台", kind: "页面", act: () => go("playground") },
    { label: "任务", kind: "页面", act: () => go("jobs") },
    { label: "模型配置", kind: "页面", act: () => go("models") },
    { label: "设置", kind: "页面", act: () => go("settings") },
    { label: "使用指南", kind: "操作", act: () => openHelp() },
    { label: "创建示例项目", kind: "操作", act: () => seedDemo() },
    ...projs.map(p => ({ label: p.title, kind: "项目", act: () => go("project:" + p.id) })),
    ...((assets && assets.characters) || []).map(c => ({ label: c.name, kind: "角色 · " + c.project, act: () => go("assets") })),
    ...(loadErr ? [{ label: "项目/资产加载失败：" + loadErr, kind: "错误 · 点击重试", act: () => { closeModal(); openCommand(); } }] : []),
  ];
  _cmdData = cmds; _cmdIdx = 0;
  const modal = document.createElement("div"); modal.className = "modal cmd-modal"; modal.id = "cmdmodal";
  modal.innerHTML = `<div class="cmd-box">
    <input id="cmdq" class="cmd-input" placeholder="搜索项目、页面、操作…" autocomplete="off">
    <div class="cmd-list" id="cmdlist"></div>
    <div class="cmd-foot"><span>↑↓ 选择</span><span>↵ 打开</span><span>Esc 关闭</span></div></div>`;
  document.body.appendChild(modal);
  const q = $("#cmdq"); q.focus();
  q.oninput = () => cmdFilter(q.value);
  q.onkeydown = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); _cmdIdx = Math.min(_cmdIdx + 1, _cmdItems.length - 1); cmdRender(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); _cmdIdx = Math.max(_cmdIdx - 1, 0); cmdRender(); }
    else if (e.key === "Enter") { e.preventDefault(); cmdRun(_cmdItems[_cmdIdx]); }
  };
  cmdFilter("");
}
function cmdFilter(query) {
  const q = (query || "").toLowerCase();
  _cmdItems = _cmdData.filter(x => !q || x.label.toLowerCase().includes(q) || x.kind.toLowerCase().includes(q)).slice(0, 40);
  _cmdIdx = 0; cmdRender();
}
function cmdRender() {
  const el = $("#cmdlist"); if (!el) return;
  el.innerHTML = _cmdItems.length ? _cmdItems.map((x, i) =>
    `<div class="cmd-item ${i === _cmdIdx ? "on" : ""}" onclick="cmdRun(_cmdItems[${i}])">
      <span class="cmd-label">${esc(x.label)}</span><span class="cmd-kind">${esc(x.kind)}</span></div>`).join("")
    : `<div class="cmd-empty">无匹配结果</div>`;
}
function cmdRun(item) {
  if (!item) return;
  closeModal();
  item.act();
}

/* D6：交付单在线预览（数据来自 /delivery-sheet，标注 Mock 状态） */
async function previewSheet() {
  let d; try { d = await api("/api/dramas/" + CUR.id + "/delivery-sheet"); } catch (e) { return toast("加载失败"); }
  const spec = d.spec || {};
  const modal = document.createElement("div"); modal.className = "modal"; modal.id = "sheetmodal";
  modal.innerHTML = `<div class="box" style="max-width:640px">
    <div class="mhead"><h2>交付单 · ${esc((d.project || {}).title || "")}</h2>
      <div><span class="pill">本地登记</span><button class="btn ghost sm" style="margin-left:8px" onclick="closeModal()">关闭</button></div></div>
    <div class="mbody">
      <div class="dv-sec">规格</div>
      ${row("主母版", spec.master)}${row("平台版", spec.platform)}${row("衍生版", spec.derived)}
      ${row("可选交付", (spec.optional || []).join("、") || "—")}${row("帧率", spec.fps)}${row("响度", spec.loudness)}${row("真峰值", spec.true_peak)}
      <div class="dv-sec">内容</div>
      ${row("镜头数", (d.content || {}).shots)}${row("总时长", ((d.content || {}).duration_sec || 0) + " 秒")}${row("ASL", (d.content || {}).asl + " 秒")}
      <div class="dv-sec">合规</div>
      ${row("权利状态", d.rights_status)}${row("AI 标识", d.ai_label)}${row("分级", d.rating)}${row("语言", d.language)}${row("色彩标签", d.color_tag)}
      <div class="dv-sec">可选交付标注</div>
      ${Object.entries(d.optional_delivery || {}).map(([k, v]) => row(k, v)).join("")}
      <div class="muted" style="font-size:var(--fs-meta);margin-top:14px">生成时间：${esc(d.generated_at)} · 未接入真实供应商时为示例数据</div>
    </div></div>`;
  document.body.appendChild(modal);
}
function row(k, v) { return `<div class="dv-row"><span class="dv-k">${esc(k)}</span><span class="dv-v">${esc(v == null ? "—" : v)}</span></div>`; }

/* D6：版本历史（真实 Run 记录） */
async function renderVersions() {
  const box = $("#versionbox"); if (!box) return;
  let d; try { d = await api("/api/dramas/" + CUR.id + "/versions"); } catch (e) {
    box.innerHTML = `<div class="muted" style="color:var(--bad);font-size:var(--fs-sm)">版本历史加载失败：${esc(e.message)}
      <button class="btn ghost sm" style="margin-left:8px" onclick="renderVersions()">重试</button></div>`;
    return;
  }
  if (!d.versions || !d.versions.length) return;
  box.innerHTML = `<div class="dv-sec" style="margin-top:0">版本历史 <span class="muted">· ${esc(d.source)}</span></div>
    <div class="dv-versions">${d.versions.slice(0, 8).map(v =>
      `<div class="dv-ver"><span class="pill ${v.deliverable ? "ok" : "gold"}">${esc(v.version)}</span>
        <span class="muted">${esc((v.created_at || "").replace("T", " ").slice(0, 19))}</span>
        <span class="muted">${v.passed}/${v.total} 阶段</span></div>`).join("")}</div>`;
}
