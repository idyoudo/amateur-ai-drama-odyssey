// AADO Library & Ops: hits, assets, subtitles, templates, distributions, reviews, settlements & team
/* ---------- 资产库 ---------- */
/* ---------- 爆款分析 ---------- */
const HITS = {
  tab: "projects",
  projList: [], projTotal: 0, projPage: 1, projPages: 1, projLimit: 30, projQ: "",
  project_id: "", check: null,
  cases: [], playbook: {}, total: 0, page: 1, pages: 1, limit: 30,
  q: "", genre: "", formula: "", filters: { genres: [], formulas: [] },
};
let _hitTimer = null;
function scheduleHitSearch() { clearTimeout(_hitTimer); _hitTimer = setTimeout(reloadHits, 300); }
let _projTimer = null;
function scheduleProjSearch() { clearTimeout(_projTimer); _projTimer = setTimeout(reloadProjects, 300); }
async function viewHits() {
  try {
    const [d, p] = await Promise.all([
      api("/api/hits?limit=" + HITS.limit + "&offset=0"),
      api("/api/dramas?limit=" + HITS.projLimit + "&offset=0"),
    ]);
    HITS.cases = d.items || [];
    HITS.total = d.total || 0;
    HITS.filters = d.filters || { genres: [], formulas: [] };
    HITS.playbook = d.playbook || {};
    HITS.pages = Math.max(1, Math.ceil(HITS.total / HITS.limit));
    HITS.page = 1;
    HITS.projList = p.items || [];
    HITS.projTotal = p.total || 0;
    HITS.projPages = Math.max(1, Math.ceil(HITS.projTotal / HITS.projLimit));
    HITS.projPage = 1;
    HITS.projQ = "";
  } catch (e) {
    return setMain({ title: "爆款分析", body: `<div class="card empty">爆款数据加载失败：${esc(e.message)}</div>` });
  }
  if (!HITS.projTotal) {
    HITS.tab = "cases";
    HITS.check = null;
    HITS.project_id = "";
    return renderHits();
  }
  HITS.project_id = String(window._HIT_PROJECT || HITS.project_id || HITS.projList[0].id);
  await runHitCheck(false);
  renderHits();
}
async function loadHits() {
  const params = new URLSearchParams({ limit: String(HITS.limit),
    offset: String((HITS.page - 1) * HITS.limit) });
  if (HITS.q) params.set("q", HITS.q);
  if (HITS.genre) params.set("genre", HITS.genre);
  if (HITS.formula) params.set("formula", HITS.formula);
  const d = await api("/api/hits?" + params.toString());
  HITS.cases = d.items || [];
  HITS.total = d.total || 0;
  HITS.filters = d.filters || HITS.filters;
  HITS.playbook = d.playbook || HITS.playbook;
  HITS.pages = Math.max(1, Math.ceil(HITS.total / HITS.limit));
  if (HITS.page > HITS.pages) HITS.page = HITS.pages;
  renderHits();
}
async function reloadHits() {
  HITS.q = ($("#hit_q") || {}).value || "";
  HITS.genre = ($("#hit_genre") || {}).value || "";
  HITS.formula = ($("#hit_formula") || {}).value || "";
  HITS.page = 1;
  try { await loadHits(); } catch (e) { toast("案例加载失败：" + e.message); }
}
function resetHitFilters() {
  HITS.q = ""; HITS.genre = ""; HITS.formula = ""; HITS.page = 1;
  const q = $("#hit_q"), g = $("#hit_genre"), f = $("#hit_formula");
  if (q) q.value = "";
  if (g) g.value = "";
  if (f) f.value = "";
  loadHits().catch(e => toast("案例加载失败：" + e.message));
}
async function hitPage(n) {
  if (n < 1 || n > HITS.pages || n === HITS.page) return;
  HITS.page = n;
  try {
    await loadHits();
    const el = $("#hitcases"); if (el) el.scrollIntoView({ block: "start", behavior: "smooth" });
  } catch (e) { toast("案例加载失败：" + e.message); }
}
async function loadProjects() {
  const params = new URLSearchParams({ limit: String(HITS.projLimit),
    offset: String((HITS.projPage - 1) * HITS.projLimit) });
  if (HITS.projQ) params.set("q", HITS.projQ);
  const d = await api("/api/dramas?" + params.toString());
  HITS.projList = d.items || [];
  HITS.projTotal = d.total || 0;
  HITS.projPages = Math.max(1, Math.ceil(HITS.projTotal / HITS.projLimit));
  if (HITS.projPage > HITS.projPages) HITS.projPage = HITS.projPages;
  renderHits();
}
async function reloadProjects() {
  HITS.projQ = ($("#proj_q") || {}).value || "";
  HITS.projPage = 1;
  try { await loadProjects(); } catch (e) { toast("项目加载失败：" + e.message); }
}
function resetProjFilters() {
  HITS.projQ = ""; HITS.projPage = 1;
  const q = $("#proj_q"); if (q) q.value = "";
  loadProjects().catch(e => toast("项目加载失败：" + e.message));
}
async function projGoPage(n) {
  if (n < 1 || n > HITS.projPages || n === HITS.projPage) return;
  HITS.projPage = n;
  try { await loadProjects(); } catch (e) { toast("项目加载失败：" + e.message); }
}
function pagerBar(state, goFn) {
  const total = Number(state.total || 0);
  const limit = Number(state.limit || 30);
  const pages = Math.max(1, Number(state.pages || Math.ceil(total / limit)));
  const page = Math.min(Math.max(1, Number(state.page || 1)), pages);
  const start = total ? (page - 1) * limit + 1 : 0;
  const end = Math.min(total, page * limit);
  const shown = total ? end - start + 1 : 0;
  return `<div class="pagerbar">
    <div class="pagerbar-info">
      <span class="pagerbar-total">总共 ${total} 条 · 当前 ${shown} 条</span>
      <span>第 ${page} 页，共 ${pages} 页</span>
    </div>
    <div class="pagerbar-ctrl">
      <button class="btn ghost sm" ${page <= 1 ? "disabled" : ""} onclick="${goFn}(${page - 1})">上一页</button>
      <span class="pagerbar-page">${page}</span>
      <button class="btn ghost sm" ${page >= pages ? "disabled" : ""} onclick="${goFn}(${page + 1})">下一页</button>
    </div>
  </div>`;
}
function hitPager() {
  return pagerBar({ total: HITS.total, page: HITS.page, pages: HITS.pages, limit: HITS.limit }, "hitPage");
}
function projPager() {
  return pagerBar({ total: HITS.projTotal, page: HITS.projPage, pages: HITS.projPages, limit: HITS.projLimit }, "projGoPage");
}
async function runHitCheck(render) {
  try { HITS.check = await api("/api/dramas/" + HITS.project_id + "/hit-check"); }
  catch (e) { HITS.check = null; toast("爆款体检失败：" + e.message); }
  if (render) renderHits();
}
function hitBandClass(band) {
  return band === "强" ? "ok" : band === "中" ? "gold" : band === "弱" ? "bad" : "";
}
function renderHits() {
  const ae = document.activeElement;
  const focusId = ae && ae.id ? ae.id : null;
  const selStart = ae && typeof ae.selectionStart === "number" ? ae.selectionStart : null;
  const isProj = HITS.tab === "projects";
  setMain({
    title: "爆款分析",
    top: `<div class="right"><button class="btn sm" onclick="go('hit-analyze')">录入并分析</button></div>`,
    body: `
      <div class="hits-tabs">
        <button class="btn ghost ${isProj ? "on" : ""}" onclick="setHitTab('projects')">我们的项目体检
          <span class="pill">${HITS.projTotal}</span></button>
        <button class="btn ghost ${isProj ? "" : "on"}" onclick="setHitTab('cases')">爆款案例库（他人作品）
          <span class="pill">${HITS.total}</span></button>
      </div>
      <p class="hits-lead">${isProj
        ? "体检对象是我们自己产出的项目：先看事实数据齐不齐，再看 6 项结构判断（强 / 中 / 弱）。"
        : "案例库拆解的是平台上别人已经跑出来的作品：学配方、钩子与断章，不复制剧情。"}</p>
      ${isProj ? renderHitProjects() : renderHitCases()}`,
  }, true);
  if (focusId) {
    const el = document.getElementById(focusId);
    if (el) {
      el.focus();
      if (selStart !== null) { try { el.setSelectionRange(selStart, selStart); } catch (e) {} }
    }
  }
}
function setHitTab(tab) { HITS.tab = tab; renderHits(); }
async function selectHitProject(id) {
  HITS.project_id = String(id);
  window._HIT_PROJECT = HITS.project_id;
  await runHitCheck(false);
  renderHits();
  const el = $("#hitcheck");
  if (el) el.scrollIntoView({ block: "start", behavior: "smooth" });
}
function renderHitProjects() {
  if (!HITS.projTotal && !HITS.projQ) {
    return `<div class="card empty">${ico("pulse")}<div>还没有项目</div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:6px">先立项，才能对自己的项目做结构体检；他人的爆款案例在另一个 Tab。</div>
      <div style="margin-top:14px"><button class="btn" onclick="go('new-project')">新建项目</button></div></div>`;
  }
  const c = HITS.check;
  const dims = (c && c.dimensions) || [];
  const okCount = dims.filter(d => d.status === "ok").length;
  const weakCount = dims.filter(d => d.band === "弱").length;
  const missingCount = dims.filter(d => d.status === "missing").length;
  const head = c ? (c.project || {}) : {};
  return `
    <div class="stats" style="margin-bottom:16px">
      <div class="stat"><div class="k">${HITS.projTotal}</div><div class="l">我们的项目</div></div>
      <div class="stat"><div class="k">${okCount}/6</div><div class="l">当前项目可评估</div></div>
      <div class="stat"><div class="k">${weakCount}</div><div class="l">优先改进（弱）</div></div>
      <div class="stat"><div class="k">${missingCount}</div><div class="l">数据不足</div></div>
    </div>
    <h2 style="margin-top:0">选择项目 <span class="hint">搜索或翻页，点击行即可体检</span></h2>
    <div class="card" style="margin-bottom:16px">
      <div class="toolbar">
        <input id="proj_q" placeholder="搜索项目名称 / 题材 / 平台" value="${esc(HITS.projQ)}" oninput="scheduleProjSearch()">
        <button class="btn ghost" onclick="resetProjFilters()">重置</button>
        <span class="muted" style="font-size:var(--fs-sm)">共 ${HITS.projTotal} 个项目</span>
      </div>
      <div class="table-scroll hit-proj-table">
        <table><thead><tr><th>项目</th><th>题材</th><th>规格</th><th>镜头</th><th>状态</th><th></th></tr></thead>
        <tbody>${HITS.projList.map(p => `<tr class="${String(p.id) === String(HITS.project_id) ? "on" : ""}" onclick="selectHitProject(${p.id})">
          <td><b>${esc(p.title)}</b><div class="muted">${esc(p.logline || "")}</div></td>
          <td>${esc(p.genre || "—")}</td>
          <td>${p.episodes ? esc(p.episodes + " 集") : "—"}${p.minutes ? esc(" · " + p.minutes + " 分钟") : ""}</td>
          <td>${p.shots != null ? p.shots : "—"}</td>
          <td><span class="pill">${esc(p.lifecycle || "立项")}</span></td>
          <td><button class="btn ghost sm" onclick="event.stopPropagation();selectHitProject(${p.id})">${String(p.id) === String(HITS.project_id) ? "当前" : "体检"}</button></td>
        </tr>`).join("") || `<tr><td colspan="6" class="muted">没有匹配的项目，试试重置搜索。</td></tr>`}</tbody></table>
      </div>
      ${projPager()}
    </div>
    ${c && HITS.projList.length ? `<div class="card" id="hitcheck">
      <div class="hit-check-head">
        <div>
          <div class="hit-check-title">${esc(head.title || "")} <span class="pill">${esc(head.genre || "未设题材")}</span></div>
          <div class="muted" style="font-size:var(--fs-sm);margin-top:4px">结构体检 · 规则判断，非播放预测</div>
        </div>
        <span class="pill ${okCount ? "ok" : ""}">${okCount}/6 项可评估</span>
      </div>
      <h2 style="margin-top:4px">项目事实 <span class="hint">来自剧本 / 分镜 / 项目信息</span></h2>
      <div class="hit-facts">${(c.facts || []).map(f => `<div class="hit-fact">
        <span>${esc(f.label)}</span><b>${f.value ? esc(f.value) : "数据不足"}</b></div>`).join("")}</div>
      <h2 style="margin-top:20px">结构判断 <span class="hint">规则判断，非播放预测 · ${c.assessable || 0}/6 项可评估${(c.missing && c.missing.length) ? " · 数据不足：" + esc(c.missing.join("、")) : ""}</span></h2>
      <div>
        <div style="font-size:var(--fs-table)"><b>${esc((c.formula || {}).name || "")}</b>
          <span class="muted"> · ${esc((c.formula || {}).desc || "")}</span></div>
        <div class="muted" style="font-size:var(--fs-sm);margin-top:6px">${esc(c.hook_suggestion || "")}</div>
        <ul class="muted" style="font-size:var(--fs-sm);margin:8px 0 0;padding-left:18px">
          ${(c.suggestions || []).map(s => `<li>${esc(s)}</li>`).join("")}</ul>
      </div>
      <div class="hit-dims">${(c.dimensions || []).map(d => `<div class="hit-dim ${d.status === "missing" ? "missing" : ""}">
        <div class="hd-head"><span>${esc(d.label)}</span>
          <span class="pill ${hitBandClass(d.band)}">${esc(d.band)}</span></div>
        ${d.desc ? `<div class="hit-desc">${esc(d.desc)}</div>` : ""}
        <ul class="hit-evidence">${(d.evidence || []).map(e => `<li>${esc(e)}</li>`).join("")}</ul>
        ${(d.band === "弱" || d.status === "missing") ? `<p>${esc(d.suggestion)}</p>` : ""}</div>`).join("")}</div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:14px">${esc(c.note || "")}</div>
    </div>` : (HITS.projList.length ? `<div class="card empty">选择一个项目后加载体检结果。</div>` : "")}
  `;
}
function renderHitCases() {
  const pb = HITS.playbook || {};
  return `
    <div class="stats" style="margin-bottom:16px">
      <div class="stat"><div class="k">${HITS.total}</div><div class="l">爆款案例（他人作品）</div></div>
      <div class="stat"><div class="k">${(pb.formulas || []).length}</div><div class="l">爆款配方</div></div>
      <div class="stat"><div class="k">${(pb.hooks || []).length}</div><div class="l">前 3 秒钩子</div></div>
      <div class="stat"><div class="k">${(pb.cliffhangers || []).length}</div><div class="l">断章类型</div></div>
    </div>
    <h2 style="margin-top:0">爆款案例 <span class="hint">共 ${HITS.total} 条</span></h2>
    <div class="card" style="margin-bottom:14px"><div class="toolbar">
      <input id="hit_q" placeholder="搜索标题 / 题材 / 分析" value="${esc(HITS.q)}" oninput="scheduleHitSearch()">
      <select id="hit_genre" onchange="reloadHits()"><option value="">全部题材</option>
        ${(HITS.filters.genres || []).map(g => `<option value="${esc(g)}" ${HITS.genre === g ? "selected" : ""}>${esc(g)}</option>`).join("")}</select>
      <select id="hit_formula" onchange="reloadHits()"><option value="">全部配方</option>
        ${(HITS.filters.formulas || []).map(f => `<option value="${esc(f.key)}" ${HITS.formula === f.key ? "selected" : ""}>${esc(f.name)}</option>`).join("")}</select>
      <button class="btn ghost" onclick="resetHitFilters()">重置</button>
    </div></div>
    <div id="hitcases" class="cards">${HITS.cases.map(x => `<div class="card click hit-case" onclick="openHitCase(${x.id})">
      <div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start">
        <h3 class="pc-title" style="margin:0">${esc(x.title)}</h3>
        <span class="pill gold">${esc(x.formula_name || "—")}</span></div>
      <div class="pc-meta">${esc(x.genre || "")} · ${esc(x.platform || "")}</div>
      <p class="muted" style="font-size:var(--fs-sm);line-height:1.5;margin:8px 0 0">${esc(x.heat_note || "")}</p>
      <div class="meta" style="margin-top:10px">${x.assessed ? `<span>已体检 · ${x.assessable || 0}/6 项可评估${(x.missing && x.missing.length) ? " · " + x.missing.length + " 项数据不足" : ""}</span>` : `<span>未体检</span>`}
        <span>钩子 ${esc(x.hook_type || "—")}</span><span>断章 ${esc(x.cliffhanger_type || "—")}</span></div>
    </div>`).join("") || `<div class="card empty">没有匹配的案例，试试重置筛选或录入新案例。</div>`}</div>
    ${hitPager()}

    <h2>爆款配方库</h2>
    <div class="cards">${(pb.formulas || []).map(f => `<div class="card">
      <h3 class="pc-title" style="margin:0">${esc(f.name)}</h3>
      <p class="muted" style="font-size:var(--fs-sm);line-height:1.6;margin:8px 0 0">${esc(f.desc)}</p></div>`).join("")}</div>
    <div class="row2" style="margin-top:16px">
      <div class="card"><h2 style="margin-top:0">前 3 秒钩子</h2>
        ${(pb.hooks || []).map(h => `<div class="mkt-copy-row"><div><b>${esc(h.type)}</b>
          <p class="muted">${esc(h.desc)}</p></div></div>`).join("")}</div>
      <div class="card"><h2 style="margin-top:0">断章类型</h2>
        ${(pb.cliffhangers || []).map(h => `<div class="mkt-copy-row"><div><b>${esc(h.type)}</b>
          <p class="muted">${esc(h.desc)}</p></div></div>`).join("")}</div>
    </div>
    <div class="muted" style="font-size:var(--fs-sm);margin-top:14px">${esc(pb.note || "")}</div>`;
}
async function openHitCase(id) {
  let c; try { c = await api("/api/hits/" + id); }
  catch (e) { return toast("案例加载失败：" + e.message); }
  const st = c.structure || {};
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "hitmodal";
  modal.innerHTML = `<div class="box" style="max-width:820px">
    <div class="mhead"><h2>${esc(c.title)} <span class="pill">${esc(c.platform)}</span></h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody">
      <div class="kv">
        <div class="k">题材</div><div>${esc(c.genre || "—")}</div>
        <div class="k">爆款配方</div><div><span class="pill gold">${esc(c.formula_name)}</span> ${esc(c.formula_desc)}</div>
        <div class="k">前 3 秒</div><div>${esc(c.hook_type || "—")}</div>
        <div class="k">断章</div><div>${esc(c.cliffhanger_type || "—")}</div>
        <div class="k">热度</div><div>${c.play_count != null ? fmtNum(c.play_count) : "未公开"} · ${c.verified ? "已核验" : "未核验"}</div>
      </div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:10px">${esc(c.heat_note || "")}</div>
      <h2 style="margin-top:22px">结构拆解</h2>
      <div class="kv">
        <div class="k">开局</div><div>${esc(st.opening || "—")}</div>
        <div class="k">推进</div><div>${esc(st.progression || "—")}</div>
        <div class="k">节奏</div><div>${esc(st.cadence || "—")}</div>
      </div>
      <h2 style="margin-top:22px">视觉与吸量</h2>
      <div class="muted" style="font-size:var(--fs-table);line-height:1.7">${esc(c.visual || "—")}</div>
      <h2 style="margin-top:22px">为什么火</h2>
      <div style="font-size:var(--fs-table);line-height:1.8">${esc(c.why || "—")}</div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:16px">${esc(c.source_note || "")}</div>
    </div></div>`;
  document.body.appendChild(modal);
}

const HITA = { result: null, fileB64: "", filename: "" };
const HIT_PLATFORMS = ["红果漫剧", "抖音短剧", "快手星芒", "YouTube Shorts", "YouTube 长视频"];
function viewHitAnalyze() {
  HITA.result = null; HITA.fileB64 = ""; HITA.filename = "";
  setMain({
    title: "录入并分析",
    top: `<div class="right"><button class="btn ghost sm" onclick="go('hits')">返回爆款分析</button></div>`,
    body: `<div class="sub-layout">
      <section class="card"><div class="stack">
        <h2 style="margin-top:0">案例输入</h2>
        <div class="row2">
          <input id="ha_title" placeholder="作品标题">
          <select id="ha_platform">${HIT_PLATFORMS.map(p => `<option>${esc(p)}</option>`).join("")}</select>
        </div>
        <input id="ha_genre" placeholder="题材，如 玄幻/逆袭、言情/禁忌">
        <textarea id="ha_summary" rows="5" placeholder="剧情简介 / 爆点概要（必填其一）"></textarea>
        <textarea id="ha_script" rows="9" placeholder="粘贴剧本文本或前几集梗概（可选，越长分析越准）"></textarea>
        <div class="sub-actions">
          <button class="btn ghost sm" onclick="$('#ha_file').click()">导入 TXT</button>
          <input type="file" id="ha_file" accept=".txt,text/plain" class="hide">
          <span id="ha_filename" class="muted" style="font-size:var(--fs-sm)">未选择文件</span>
        </div>
        <div class="form-actions"><button class="btn" onclick="analyzeHitSubmission()">开始分析</button>
          <span class="muted" style="font-size:var(--fs-sm)">规则分析，保存后可继续人工修订</span></div>
      </div></section>
      <aside class="card" id="hitanalysis"><div class="empty">${ico("pulse")}<div>填写左侧内容后开始分析</div></div></aside>
    </div>`,
  }, true);
  const f = $("#ha_file");
  if (f) f.onchange = async e => {
    const file = e.target.files[0]; if (!file) return;
    HITA.filename = file.name;
    HITA.fileB64 = bufToB64(await file.arrayBuffer());
    const el = $("#ha_filename"); if (el) el.textContent = file.name;
    e.target.value = "";
  };
}
async function analyzeHitSubmission() {
  const body = {
    title: ($("#ha_title") || {}).value || "",
    platform: ($("#ha_platform") || {}).value || "红果漫剧",
    genre: ($("#ha_genre") || {}).value || "",
    summary: ($("#ha_summary") || {}).value || "",
    script_text: ($("#ha_script") || {}).value || "",
    filename: HITA.filename || "",
    content_b64: HITA.fileB64 || "",
  };
  if (!body.summary && !body.script_text && !body.content_b64)
    return toast("填写简介或导入剧本文本");
  try {
    HITA.result = await api("/api/hits/analyze", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    renderHitAnalysis();
  } catch (e) { toast("分析失败：" + e.message); }
}
function renderHitAnalysis() {
  const box = $("#hitanalysis"); const r = HITA.result;
  if (!box || !r) return;
  const a = r.analysis || {}, st = r.structure || {};
  box.innerHTML = `<div class="sub-editor-head"><h2>结构体检（非播放预测）</h2>
      <button class="btn" onclick="saveAnalyzedCase()">保存到案例库</button></div>
    <div class="muted" style="font-size:var(--fs-sm);margin-top:8px">${a.assessable || 0}/6 项可评估 · 置信度 ${r.confidence}%${(a.missing && a.missing.length) ? " · 数据不足：" + esc(a.missing.join("、")) : ""}</div>
    <div class="hit-facts">${(a.facts || []).map(f => `<div class="hit-fact">
      <span>${esc(f.label)}</span><b>${f.value ? esc(f.value) : "数据不足"}</b></div>`).join("")}</div>
    <div style="margin-top:14px">
      <div style="font-size:var(--fs-table)"><b>${esc((r.formula || {}).name || "")}</b>
        <span class="muted"> · ${esc((r.formula || {}).desc || "")}</span></div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:6px">前 3 秒：${esc(r.hook_type)} · 断章：${esc(r.cliffhanger_type)}</div>
    </div>
    <h2 style="margin-top:20px">结构拆解</h2>
    <div class="kv"><div class="k">开局</div><div>${esc(st.opening || "—")}</div>
      <div class="k">推进</div><div>${esc(st.progression || "—")}</div>
      <div class="k">节奏</div><div>${esc(st.cadence || "—")}</div></div>
    <h2 style="margin-top:20px">视觉与吸量</h2>
    <div class="muted" style="font-size:var(--fs-table);line-height:1.7">${esc(r.visual || "—")}</div>
    <div class="hit-dims">${(a.dimensions || []).map(d => `<div class="hit-dim ${d.status === "missing" ? "missing" : ""}">
      <div class="hd-head"><span>${esc(d.label)}</span>
        <span class="pill ${hitBandClass(d.band)}">${esc(d.band)}</span></div>
      ${d.desc ? `<div class="hit-desc">${esc(d.desc)}</div>` : ""}
      <ul class="hit-evidence">${(d.evidence || []).map(e => `<li>${esc(e)}</li>`).join("")}</ul>
      ${(d.band === "弱" || d.status === "missing") ? `<p>${esc(d.suggestion)}</p>` : ""}</div>`).join("")}</div>
    <div class="muted" style="font-size:var(--fs-sm);margin-top:14px">${esc(r.note || "")}</div>`;
}
async function saveAnalyzedCase() {
  const r = HITA.result; if (!r || !r.suggested_case) return;
  try {
    const d = await api("/api/hits", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(r.suggested_case) });
    toast("已保存案例：" + d.title);
    HITA.result = null;
    go("hits");
  } catch (e) { toast("保存失败：" + e.message); }
}

/* ---------- 资产库（角色 + 镜头：筛选 / 详情 / 复用 / 导出） ---------- */
const ASSET = { projects: [], chars: [], shots: [], totals: {}, shotTotal: 0,
  project_id: "", q: "", kind: "all", status: "", limit: 30, page: 1, pages: 1 };
const ASSET_STATUS_LABEL = { "__generated": "已生成（含已选定）", "已生成": "已生成",
  "已选定": "已选定", "待生成": "待生成", "已定妆": "已定妆", "待定妆": "待定妆" };
let _assetTimer = null;

function scheduleAssetSearch() { clearTimeout(_assetTimer); _assetTimer = setTimeout(reloadAssets, 300); }
function assetProjectOptions() {
  return `<option value="">全部项目</option>` + (ASSET.projects || []).map(p =>
    `<option value="${p.id}" ${String(ASSET.project_id) === String(p.id) ? "selected" : ""}>${esc(p.title)}</option>`).join("");
}
function assetStatusOptions() {
  const opts = ASSET.kind === "characters" ? ["已定妆", "待定妆"]
    : ASSET.kind === "shots" ? ["__generated", "已生成", "已选定", "待生成"]
      : ["已定妆", "待定妆", "__generated", "已生成", "已选定", "待生成"];
  return `<option value="">全部状态</option>` + opts.map(s =>
    `<option value="${s}" ${ASSET.status === s ? "selected" : ""}>${ASSET_STATUS_LABEL[s] || s}</option>`).join("");
}
async function fetchAssets() {
  const params = new URLSearchParams({ limit: String(ASSET.limit),
    offset: String((ASSET.page - 1) * ASSET.limit) });
  if (ASSET.q) params.set("q", ASSET.q);
  if (ASSET.project_id) params.set("project_id", ASSET.project_id);
  if (ASSET.status) params.set("status", ASSET.status);
  const d = await api("/api/assets?" + params.toString());
  ASSET.chars = d.characters || [];
  ASSET.shots = d.shots || [];
  ASSET.totals = d.stats || {};
  ASSET.shotTotal = d.shot_total || 0;
  ASSET.characterTotal = d.character_total || 0;
  const total = ASSET.kind === "characters" ? ASSET.characterTotal : ASSET.shotTotal;
  ASSET.pages = Math.max(1, Math.ceil(total / ASSET.limit));
}
async function reloadAssets() {
  ASSET.q = ($("#asset_q") || {}).value || "";
  ASSET.project_id = ($("#asset_project") || {}).value || "";
  ASSET.status = ($("#asset_status") || {}).value || "";
  ASSET.page = 1;
  try { await fetchAssets(); } catch (e) { return toast("资产加载失败：" + e.message); }
  renderAssets();
  const q = $("#asset_q");
  if (q && ASSET.q) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); }
}
function setAssetKind(kind) {
  ASSET.kind = kind; ASSET.status = ""; ASSET.page = 1;
  const s = $("#asset_status"); if (s) s.value = "";
  reloadAssets();
}
function resetAssetFilters() {
  ASSET.q = ""; ASSET.project_id = ""; ASSET.status = ""; ASSET.kind = "all"; ASSET.page = 1;
  const q = $("#asset_q"), p = $("#asset_project"), s = $("#asset_status"), k = $("#asset_kind");
  if (q) q.value = "";
  if (p) p.value = "";
  if (s) s.value = "";
  if (k) k.value = "all";
  reloadAssets();
}
function assetActive(key) {
  if (key === "characters") return ASSET.kind === "characters";
  if (key === "shots") return ASSET.kind === "shots" && !ASSET.status;
  if (key === "generated") return ASSET.kind === "shots" && ASSET.status === "__generated";
  if (key === "selected") return ASSET.kind === "shots" && ASSET.status === "已选定";
  return false;
}
async function assetQuickFilter(key) {
  if (key === "characters") { ASSET.kind = "characters"; ASSET.status = ""; }
  else if (key === "shots") { ASSET.kind = "shots"; ASSET.status = ""; }
  else if (key === "generated") { ASSET.kind = "shots"; ASSET.status = "__generated"; }
  else if (key === "selected") { ASSET.kind = "shots"; ASSET.status = "已选定"; }
  ASSET.page = 1;
  try { await fetchAssets(); renderAssets(); }
  catch (e) { toast("资产加载失败：" + e.message); }
}
async function assetPage(n) {
  if (n < 1 || n > ASSET.pages || n === ASSET.page) return;
  ASSET.page = n;
  try {
    await fetchAssets();
    renderAssets();
    const el = $("#shotsec");
    if (el) el.scrollIntoView({ block: "start", behavior: "smooth" });
  } catch (e) { toast("加载失败：" + e.message); }
}
function assetCharacterSection(chars) {
  return `<h2>角色 <span class="hint">${ASSET.characterTotal || 0} 个 · 点击查看定妆与复用</span></h2>
    ${chars.length ? `<div class="cards">${chars.map(c => {
      const purl = c.portrait_url || (c.source_meta && c.source_meta.portrait_url) || "";
      return `<div class="asset clickable" onclick="openAssetCharacter(${c.id})">
      <div class="thumb">${isMediaUrl(purl) ? `<img src="${esc(purl)}" alt="${esc(c.name)}" style="width:100%;height:100%;object-fit:cover">` : ico("face")}<span class="tag">${esc(c.project)}</span></div>
      <div class="body"><h4>${esc(c.name)}${(c.source_meta && c.source_meta.copied_from) ? ' <span class="pill">复用</span>' : ""}</h4>
        <div class="meta"><span>音色 ${esc(c.voice || "—")}</span>${(c.anchors || []).map(a => `<span>${esc(VIEWNAME[a] || a)}</span>`).join("")}</div>
        <div class="meta" style="margin-top:8px"><span class="pill ${c.status === "已定妆" ? "ok" : ""}">${esc(c.status)}</span></div>
      </div></div>`;
    }).join("")}</div>`
      : `<div class="card empty">${ico("face")}<div>没有匹配的角色资产</div></div>`}`;
}
function assetPager() {
  const total = ASSET.kind === "characters" ? (ASSET.characterTotal || 0) : (ASSET.shotTotal || 0);
  return pagerBar({ total, page: ASSET.page, pages: ASSET.pages, limit: ASSET.limit }, "assetPage");
}
function assetShotSection(shots) {
  return `<h2 id="shotsec">镜头 <span class="hint">共 ${ASSET.shotTotal || 0} 个</span></h2>
    ${shots.length ? `<div class="cards">${shots.map(s => `<div class="asset clickable" onclick="openAssetShot(${s.id})">
      <div class="thumb">${isMediaUrl(s.image_key) ? `<img src="${esc(s.image_key)}" alt="镜${s.shot_no}" style="width:100%;height:100%;object-fit:cover">` : ico(s.status === "已生成" || s.status === "已选定" ? "frame" : "film")}
        <span class="tag">${esc(s.project)} · E${s.episode_id || 1} · 镜${s.shot_no}</span></div>
      <div class="body"><div class="meta"><span>${esc(s.size || "—")}</span><span>${esc(s.move || "—")}</span><span>${s.duration || 0}s</span>
        <span class="pill ${s.status === "已生成" || s.status === "已选定" ? "ok" : ""}">${esc(s.status)}</span></div>
        <div class="muted" style="font-size:var(--fs-sm);margin-top:8px">${esc((s.characters || []).join("、") || s.prompt || "—")}</div>
      </div></div>`).join("")}</div>` : `<div class="card empty">${ico("frame")}<div>没有匹配的镜头资产</div></div>`}`;
}
function renderAssets() {
  const stats = ASSET.totals || {};
  setMain({
    title: "资产库",
    top: `<div class="right"><button class="btn ghost sm" onclick="exportAssets()">导出清单</button></div>`,
    body: `
    <div class="stats" style="margin-bottom:14px">
      <div class="stat clickable ${assetActive("characters") ? "on" : ""}" onclick="assetQuickFilter('characters')">
        <div class="k">${stats.characters || 0}</div><div class="l">角色资产</div></div>
      <div class="stat clickable ${assetActive("shots") ? "on" : ""}" onclick="assetQuickFilter('shots')">
        <div class="k">${stats.shots || 0}</div><div class="l">镜头资产</div></div>
      <div class="stat clickable ${assetActive("generated") ? "on" : ""}" onclick="assetQuickFilter('generated')">
        <div class="k">${stats.generated || 0}</div><div class="l">已生成镜头</div></div>
      <div class="stat clickable ${assetActive("selected") ? "on" : ""}" onclick="assetQuickFilter('selected')">
        <div class="k">${stats.selected || 0}</div><div class="l">已选定镜头</div></div>
    </div>
    <div class="card">
      <div class="toolbar">
        <input id="asset_q" placeholder="搜索角色名 / 镜头提示词" value="${esc(ASSET.q)}" oninput="scheduleAssetSearch()">
        <select id="asset_project" onchange="reloadAssets()">${assetProjectOptions()}</select>
        <select id="asset_kind" onchange="setAssetKind(this.value)">
          <option value="all" ${ASSET.kind === "all" ? "selected" : ""}>全部资产</option>
          <option value="characters" ${ASSET.kind === "characters" ? "selected" : ""}>仅角色</option>
          <option value="shots" ${ASSET.kind === "shots" ? "selected" : ""}>仅镜头</option></select>
        <select id="asset_status" onchange="reloadAssets()">${assetStatusOptions()}</select>
        <button class="btn ghost" onclick="resetAssetFilters()">重置</button>
      </div>
    </div>
    ${ASSET.kind !== "shots" ? assetCharacterSection(ASSET.chars) : ""}
    ${ASSET.kind !== "characters" ? assetShotSection(ASSET.shots) : ""}
    ${assetPager()}`,
  }, true);
}
async function viewAssets() {
  try {
    const projs = await api("/api/dramas?limit=200&offset=0&sort=title&fields=brief");
    ASSET.projects = projs.items || [];
    ASSET.page = 1;
    await fetchAssets();
  } catch (e) {
    return setMain({ title: "资产库", body: `<div class="card empty">资产加载失败：${esc(e.message)}
      <div style="margin-top:12px"><button class="btn" onclick="viewAssets()">重试</button></div></div>` });
  }
  renderAssets();
}
async function openAssetCharacter(id) {
  let d; try { d = await api("/api/assets/characters/" + id); }
  catch (e) { return toast("角色加载失败：" + e.message); }
  const anchors = d.anchors || [];
  const targetOpts = (ASSET.projects || []).filter(p => String(p.id) !== String(d.project_id))
    .map(p => `<option value="${p.id}">${esc(p.title)}</option>`).join("");
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "assetcharmodal";
  modal.innerHTML = `<div class="box" style="max-width:860px">
    <div class="mhead"><h2>${esc(d.name)} <span class="pill">${esc(d.project)}</span></h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody">
      <div class="kv">
        <div class="k">音色</div><div>${esc(d.voice || "—")}</div>
        <div class="k">状态</div><div><span class="pill ${d.status === "已定妆" ? "ok" : ""}">${esc(d.status)}</span></div>
        <div class="k">定妆锚点</div><div>${anchors.length} 张</div>
        <div class="k">关联镜头</div><div>${d.shot_count || 0} 个</div>
        ${d.source_meta && d.source_meta.copied_from ? `<div class="k">复用来源</div><div>角色 #${d.source_meta.copied_from}</div>` : ""}
      </div>
      <h2 style="margin-top:22px">定妆锚点</h2>
      <div class="anchor-grid">${anchors.map(a => `<div class="anchor-box">${ico("face")}<b>${esc(VIEWNAME[a] || a)}</b></div>`).join("") || `<div class="muted">暂无锚点</div>`}</div>
      <h2 style="margin-top:22px">关联镜头 <span class="hint">${d.shot_count || 0} 个</span></h2>
      <div class="asset-shot-list">${(d.shots || []).map(s => `<div class="asset-shot-row" onclick="closeModal();openAssetShot(${s.id})">
        <span>E${s.episode_id || 1} · 镜${s.shot_no}</span><span>${esc(s.size || "—")} ${esc(s.move || "")}</span>
        <span>${s.duration || 0}s</span><span class="pill ${s.status === "已生成" || s.status === "已选定" ? "ok" : ""}">${esc(s.status)}</span></div>`).join("") || `<div class="muted">尚无关联镜头</div>`}</div>
      <h2 style="margin-top:22px">复用到其他项目</h2>
      ${targetOpts ? `<div class="toolbar"><select id="copy_target">${targetOpts}</select>
        <button class="btn" onclick="copyAssetCharacter(${d.id})">复制角色资产</button></div>`
        : `<div class="muted">没有其他项目可复用</div>`}
    </div></div>`;
  document.body.appendChild(modal);
}
async function copyAssetCharacter(id) {
  const target = ($("#copy_target") || {}).value;
  if (!target) return toast("选择目标项目");
  try {
    const d = await api("/api/assets/characters/" + id + "/copy", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ target_project_id: Number(target) }) });
    toast(d.created ? `已复制到《${d.project}》` : `《${d.project}》已有同名角色`);
    closeModal(); await reloadAssets();
  } catch (e) { toast("复制失败：" + e.message); }
}
async function openAssetShot(id) {
  let d; try { d = await api("/api/assets/shots/" + id); }
  catch (e) { return toast("镜头加载失败：" + e.message); }
  const cands = d.candidates || [];
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "assetshotmodal";
  modal.innerHTML = `<div class="box" style="max-width:860px">
    <div class="mhead"><h2>E${d.episode_id || 1} · 镜 ${d.shot_no} <span class="pill">${esc(d.project)}</span></h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody">
      <div class="kv">
        <div class="k">景别 / 运镜</div><div>${esc(d.size || "—")} · ${esc(d.angle || "—")} · ${esc(d.move || "—")}</div>
        <div class="k">时长</div><div>${d.duration || 0} 秒</div>
        <div class="k">状态</div><div><span class="pill ${d.status === "已生成" || d.status === "已选定" ? "ok" : ""}">${esc(d.status)}</span></div>
        <div class="k">角色</div><div>${esc((d.characters || []).join("、") || "—")}</div>
        <div class="k">台词</div><div>${esc(d.dialogue || "—")}</div>
        <div class="k">提示词</div><div>${esc(d.prompt || "—")}</div>
      </div>
      <h2 style="margin-top:22px">候选 <span class="hint">${cands.length} 个</span></h2>
      <div class="cand-grid">${cands.map(c => `<div class="cand-box">${ico("frame")}
        <b>#${c.idx + 1}${c.selected ? " · 已选" : ""}</b>
        <span>${c.score != null ? "评分 " + c.score : "未评分"}</span></div>`).join("") || `<div class="muted">尚无候选图</div>`}</div>
    </div></div>`;
  document.body.appendChild(modal);
}
async function exportAssets() {
  const params = new URLSearchParams();
  if (ASSET.q) params.set("q", ASSET.q);
  if (ASSET.project_id) params.set("project_id", ASSET.project_id);
  try {
    const d = await api("/api/assets/export?" + params.toString());
    const blob = new Blob([JSON.stringify(d, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob); const a = document.createElement("a");
    a.href = url; a.download = "aado-assets.json"; a.click(); URL.revokeObjectURL(url);
    toast("资产清单已导出");
  } catch (e) { toast("导出失败：" + e.message); }
}

/* ---------- 字幕与本地化 ---------- */
const SUB = { projects: [], tracks: [], languages: {}, statuses: [], project_id: "",
  episode: 1, language: "zh", track: null };
async function viewSubtitles() {
  try {
    const d = await api("/api/dramas?limit=200&offset=0&sort=title&fields=brief");
    SUB.projects = d.items || [];
    SUB.projects_total = d.total || 0;
  }
  catch (e) { return setMain({ title: "字幕", body: `<div class="card empty">项目加载失败：${esc(e.message)}</div>` }); }
  if (!SUB.projects.length) {
    return setMain({ title: "字幕", body: `<div class="card empty">${ico("doc")}<div>还没有项目</div>
      <div style="margin-top:14px"><button class="btn" onclick="go('new-project')">新建项目</button></div></div>` });
  }
  if (!SUB.project_id) SUB.project_id = String(SUB.projects[0].id);
  await loadSubtitleTracks();
}
async function loadSubtitleTracks() {
  try {
    const d = await api("/api/subtitles?project_id=" + SUB.project_id + "&episode_id=" + SUB.episode);
    SUB.tracks = d.items || [];
    SUB.languages = d.languages || {};
    SUB.statuses = d.statuses || [];
  } catch (e) { return toast("字幕加载失败：" + e.message); }
  const keep = SUB.track && SUB.tracks.find(t => t.id === SUB.track.id);
  if (keep) await selectSubtitleTrack(keep.id);
  else { SUB.track = null; renderSubtitles(); }
}
async function selectSubtitleTrack(id) {
  try { SUB.track = await api("/api/subtitles/" + id); }
  catch (e) { return toast("字幕轨加载失败：" + e.message); }
  SUB.language = SUB.track.language;
  SUB.episode = SUB.track.episode_id;
  renderSubtitles();
}
function subProjectOptions() {
  const extra = (SUB.projects_total || 0) > SUB.projects.length
    ? `<option disabled>… 另有 ${SUB.projects_total - SUB.projects.length} 个项目，请在项目页搜索</option>` : "";
  return SUB.projects.map(p => `<option value="${p.id}" ${String(SUB.project_id) === String(p.id) ? "selected" : ""}>${esc(p.title)}</option>`).join("") + extra;
}
function subLanguageOptions(selected, includeEmpty) {
  const opts = Object.entries(SUB.languages || {}).map(([k, v]) =>
    `<option value="${k}" ${k === selected ? "selected" : ""}>${esc(v)}</option>`).join("");
  return includeEmpty ? `<option value="">目标语言…</option>` + opts : opts;
}
function subCueRow(c, i) {
  return `<tr>
    <td class="cue-num">${i + 1}</td>
    <td><input class="cue-start" type="number" min="0" step="0.1" value="${c.start}"></td>
    <td><input class="cue-end" type="number" min="0" step="0.1" value="${c.end}"></td>
    <td><input class="cue-text" value="${esc(c.text)}"></td>
    <td><button class="btn ghost sm" onclick="this.closest('tr').remove()">移除</button></td></tr>`;
}
function renderSubtitles() {
  const t = SUB.track;
  setMain({
    title: "字幕",
    top: `<div class="right"><span class="pill">${SUB.languages[SUB.language] || SUB.language}</span></div>`,
    body: `<div class="sub-layout">
      <aside class="sub-side">
        <div class="card"><div class="stack">
          <select id="sub_project" onchange="switchSubtitleContext()">${subProjectOptions()}</select>
          <div class="row2">
            <input id="sub_episode" type="number" min="1" value="${SUB.episode}" onchange="switchSubtitleContext()">
            <select id="sub_language" onchange="switchSubtitleContext()">${subLanguageOptions(SUB.language)}</select>
          </div>
          <div class="sub-actions">
            <button class="btn sm" onclick="createSubtitleTrack()">新建轨道</button>
            <button class="btn ghost sm" onclick="$('#sub_file').click()">导入 SRT</button>
            <input type="file" id="sub_file" accept=".srt,text/plain" class="hide">
          </div>
        </div></div>
        <div class="sub-list">${SUB.tracks.length ? SUB.tracks.map(x => `
          <div class="sub-item ${t && t.id === x.id ? "on" : ""}" onclick="selectSubtitleTrack(${x.id})">
            <div class="sub-item-head"><b>${esc(x.language_name)}</b>
              <span class="pill ${x.status === "已完成" ? "ok" : x.status === "待校对" ? "gold" : ""}">${esc(x.status)}</span></div>
            <div class="sub-item-meta">${x.cue_count} 条 · ${x.duration}s · ${esc((x.updated_at || "").slice(0, 16).replace("T", " "))}</div>
          </div>`).join("") : `<div class="muted" style="font-size:var(--fs-sm)">本集还没有字幕轨</div>`}</div>
      </aside>
      <section class="card sub-editor">${t ? `
        <div class="sub-editor-head">
          <h2>第 ${t.episode_id} 集 · ${esc(t.language_name)}</h2>
          <div class="sub-actions">
            <select id="sub_status">${(SUB.statuses || []).map(s => `<option ${s === t.status ? "selected" : ""}>${s}</option>`).join("")}</select>
            <button class="btn ghost sm" onclick="exportSubtitleTrack()">导出 SRT</button>
            <button class="btn ghost sm" onclick="deleteSubtitleTrack()">删除</button>
          </div>
        </div>
        <div class="muted" style="margin:8px 0 14px">${t.cue_count} 条 · 时长 ${t.duration}s${t.source_language ? " · 来源 " + esc(SUB.languages[t.source_language] || t.source_language) : ""}</div>
        <div class="table-scroll"><table class="cue-table">
          <thead><tr><th>#</th><th>开始（秒）</th><th>结束（秒）</th><th>字幕文本</th><th></th></tr></thead>
          <tbody id="cuesbody">${(t.cues || []).map(subCueRow).join("")}</tbody>
        </table></div>
        <div class="sub-actions" style="margin-top:12px">
          <button class="btn ghost sm" onclick="addCueRow()">添加一条</button>
          <button class="btn" onclick="saveSubtitleTrack()">保存字幕</button>
          <select id="sub_dup_lang">${subLanguageOptions("", true)}</select>
          <button class="btn ghost" onclick="duplicateSubtitleTrack()">生成翻译稿</button>
        </div>` : `<div class="empty">${ico("doc")}<div>选择或新建一条字幕轨</div>
          <div class="muted" style="font-size:var(--fs-sm);margin-top:6px">支持 SRT 导入导出、逐条校对与多语言翻译稿</div></div>`}</section>
    </div>`,
  }, true);
  const f = $("#sub_file");
  if (f) f.onchange = e => { const file = e.target.files[0]; if (file) importSubtitleSrt(file); e.target.value = ""; };
}
async function switchSubtitleContext() {
  SUB.project_id = ($("#sub_project") || {}).value || SUB.project_id;
  SUB.episode = Number(($("#sub_episode") || {}).value || 1);
  SUB.language = ($("#sub_language") || {}).value || "zh";
  SUB.track = null;
  await loadSubtitleTracks();
}
async function createSubtitleTrack() {
  try {
    const d = await api("/api/subtitles", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: Number(SUB.project_id), episode_id: SUB.episode,
        language: SUB.language, cues: [] }) });
    toast("已新建字幕轨"); await loadSubtitleTracks(); await selectSubtitleTrack(d.id);
  } catch (e) { toast("新建失败：" + e.message); }
}
async function importSubtitleSrt(file) {
  if (!/\.srt$/i.test(file.name)) return toast("请选择 .srt 文件");
  if (file.size > 5 * 1024 * 1024) return toast("SRT 文件超过 5 MB");
  try {
    const b64 = bufToB64(await file.arrayBuffer());
    const d = await api("/api/subtitles/import", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: Number(SUB.project_id), episode_id: SUB.episode,
        language: SUB.language, content_b64: b64 }) });
    toast(`已导入 ${d.imported} 条字幕`);
    await loadSubtitleTracks();
    await selectSubtitleTrack(d.id);
  } catch (e) { toast("导入失败：" + e.message); }
}
function addCueRow() {
  const body = $("#cuesbody"); if (!body) return;
  const rows = [...body.querySelectorAll("tr")];
  const last = rows.length ? Number(rows[rows.length - 1].querySelector(".cue-end").value || 0) : 0;
  const tr = document.createElement("tr");
  tr.innerHTML = subCueRow({ start: last, end: last + 2, text: "" }, rows.length);
  body.appendChild(tr);
  const inp = tr.querySelector(".cue-text"); if (inp) inp.focus();
}
async function saveSubtitleTrack() {
  if (!SUB.track) return;
  const cues = [...document.querySelectorAll("#cuesbody tr")].map(tr => ({
    start: Number(tr.querySelector(".cue-start").value || 0),
    end: Number(tr.querySelector(".cue-end").value || 0),
    text: tr.querySelector(".cue-text").value || "",
  }));
  try {
    await api("/api/subtitles/" + SUB.track.id, { method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cues, status: ($("#sub_status") || {}).value || SUB.track.status }) });
    toast("字幕已保存"); await loadSubtitleTracks();
  } catch (e) { toast("保存失败：" + e.message); }
}
async function exportSubtitleTrack() {
  if (!SUB.track) return;
  try {
    const r = await fetch("/api/subtitles/" + SUB.track.id + "/srt",
      { headers: hasToken() ? { Authorization: "Bearer " + localStorage.getItem(TK) } : {} });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const blob = new Blob([await r.text()], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob); const a = document.createElement("a");
    a.href = url; a.download = `ep${SUB.track.episode_id}-${SUB.track.language}.srt`; a.click();
    URL.revokeObjectURL(url); toast("SRT 已导出");
  } catch (e) { toast("导出失败：" + e.message); }
}
async function duplicateSubtitleTrack() {
  if (!SUB.track) return;
  const lang = ($("#sub_dup_lang") || {}).value;
  if (!lang) return toast("选择目标语言");
  try {
    const d = await api("/api/subtitles/" + SUB.track.id + "/duplicate", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ language: lang }) });
    toast("已生成翻译稿"); await loadSubtitleTracks(); await selectSubtitleTrack(d.id);
  } catch (e) { toast("生成失败：" + e.message); }
}
function deleteSubtitleTrack() {
  if (!SUB.track) return;
  confirmDialog("删除字幕轨？", "删除后不可恢复。", async () => {
    try { await api("/api/subtitles/" + SUB.track.id, { method: "DELETE" });
      toast("已删除"); SUB.track = null; await loadSubtitleTracks(); }
    catch (e) { toast("删除失败：" + e.message); }
  }, "确认删除");
}

/* ---------- 模板 / 提示词库 ---------- */
const TPL = { items: [], categories: [], selected: null, draft: null, q: "", category: "",
  total: 0, page: 1, pages: 1, limit: 30 };
let _tplTimer = null;
function scheduleTemplateSearch() {
  TPL.page = 1;
  clearTimeout(_tplTimer); _tplTimer = setTimeout(reloadTemplates, 300);
}
async function viewTemplates() {
  TPL.page = 1; TPL.q = ""; TPL.category = "";
  await reloadTemplates();
}
async function reloadTemplates() {
  TPL.q = ($("#tpl_q") || {}).value || TPL.q;
  TPL.category = ($("#tpl_cat") || {}).value || TPL.category;
  const params = new URLSearchParams({ limit: String(TPL.limit),
    offset: String((TPL.page - 1) * TPL.limit) });
  if (TPL.q) params.set("q", TPL.q);
  if (TPL.category) params.set("category", TPL.category);
  try {
    const d = await api("/api/templates?" + params.toString());
    TPL.items = d.items || [];
    TPL.total = d.total || 0;
    TPL.categories = d.categories || [];
    TPL.pages = Math.max(1, Math.ceil(TPL.total / TPL.limit));
    if (TPL.page > TPL.pages) { TPL.page = TPL.pages; return reloadTemplates(); }
  } catch (e) { return toast("模板加载失败：" + e.message); }
  if (TPL.selected && !TPL.items.find(t => t.id === TPL.selected.id)) TPL.selected = null;
  renderTemplates();
  const q = $("#tpl_q");
  if (q && TPL.q) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); }
}
async function tplGoPage(n) {
  if (n < 1 || n > TPL.pages || n === TPL.page) return;
  TPL.page = n;
  await reloadTemplates();
}
function tplChangeFilter() { TPL.page = 1; reloadTemplates(); }
function tplEditorData() {
  return TPL.selected || TPL.draft || { name: "", category: "分镜", tags: [], content: "" };
}
function renderTemplates() {
  const cur = tplEditorData();
  const isNew = !TPL.selected;
  const cats = TPL.categories.length ? TPL.categories : ["分镜", "运镜", "风格", "对白", "提示词", "其他"];
  setMain({
    title: "模板",
    top: `<div class="right"><button class="btn sm" onclick="newTemplate()">新建模板</button></div>`,
    body: `<div class="sub-layout">
      <aside class="sub-side">
        <div class="card"><div class="stack">
          <input id="tpl_q" placeholder="搜索模板名称 / 内容" value="${esc(TPL.q)}" oninput="scheduleTemplateSearch()">
          <select id="tpl_cat" onchange="tplChangeFilter()">
            <option value="">全部分类</option>
            ${cats.map(c => `<option value="${esc(c)}" ${TPL.category === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
          </select>
        </div></div>
        <div class="sub-list">${TPL.items.length ? TPL.items.map(t => `
          <div class="sub-item ${TPL.selected && TPL.selected.id === t.id ? "on" : ""}" onclick="selectTemplate(${t.id})">
            <div class="sub-item-head"><b>${esc(t.name)}</b><span class="pill">${esc(t.category)}</span></div>
            <div class="sub-item-meta">${esc((t.content || "").slice(0, 60))}${(t.content || "").length > 60 ? "…" : ""}</div>
          </div>`).join("") : `<div class="muted" style="font-size:var(--fs-sm)">还没有模板，点击右上角「新建模板」</div>`}</div>
        ${pagerBar(TPL, "tplGoPage")}
      </aside>
      <section class="card sub-editor"><div class="stack">
        <div class="row2">
          <input id="tpl_name" value="${esc(cur.name || "")}" placeholder="模板名称">
          <select id="tpl_category">${cats.map(c => `<option value="${esc(c)}" ${cur.category === c ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        </div>
        <input id="tpl_tags" value="${esc((cur.tags || []).join(", "))}" placeholder="标签，逗号分隔">
        <textarea id="tpl_content" rows="12" placeholder="模板内容，例如分镜描述、运镜指令、风格提示词…">${esc(cur.content || "")}</textarea>
        <div class="form-actions">
          <button class="btn" onclick="saveTemplate()">${isNew ? "创建模板" : "保存模板"}</button>
          ${TPL.selected ? `<button class="btn ghost" onclick="deleteTemplate()">删除</button>` : ""}
          <span class="muted" style="font-size:var(--fs-sm)">模板可用于分镜、运镜、风格与提示词复用</span>
        </div>
      </div></section>
    </div>`,
  }, true);
}
function selectTemplate(id) {
  TPL.selected = TPL.items.find(t => t.id === id) || null;
  TPL.draft = null;
  renderTemplates();
}
function newTemplate() {
  TPL.selected = null;
  TPL.draft = { name: "", category: "分镜", tags: [], content: "" };
  renderTemplates();
}
async function saveTemplate() {
  const payload = {
    name: (($("#tpl_name") || {}).value || "").trim(),
    category: ($("#tpl_category") || {}).value || "其他",
    tags: ($("#tpl_tags") || {}).value || "",
    content: (($("#tpl_content") || {}).value || "").trim(),
  };
  try {
    let d;
    if (TPL.selected) {
      d = await api("/api/templates/" + TPL.selected.id, { method: "PATCH",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      toast("模板已保存");
    } else {
      d = await api("/api/templates", { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      toast("模板已创建");
    }
    TPL.selected = d; TPL.draft = null;
    TPL.page = 1;
    const q = $("#tpl_q"); if (q) q.value = "";
    const c = $("#tpl_cat"); if (c) c.value = "";
    await reloadTemplates();
    await selectTemplate(d.id);
  } catch (e) { toast("保存失败：" + e.message); }
}
function deleteTemplate() {
  if (!TPL.selected) return;
  confirmDialog("删除模板？", "删除后不可恢复。", async () => {
    try {
      await api("/api/templates/" + TPL.selected.id, { method: "DELETE" });
      toast("已删除"); TPL.selected = null; TPL.draft = null; await reloadTemplates();
    } catch (e) { toast("删除失败：" + e.message); }
  }, "确认删除");
}

/* ---------- 分发中心（渠道 / 排期 / 发布 / 运营数据） ---------- */
const DIST = { items: [], summary: {}, channels: [], projects: [],
  total: 0, page: 1, pages: 1, limit: 30 };
function fmtNum(n) { return Number(n || 0).toLocaleString("zh-CN"); }
function fmtDateTime(s) { return s ? String(s).slice(0, 16).replace("T", " ") : "—"; }
async function viewDistribution() {
  DIST.page = 1;
  await loadDistributions();
}
async function loadDistributions() {
  try {
    const [d, projs] = await Promise.all([
      api("/api/distributions?limit=" + DIST.limit + "&offset=" + ((DIST.page - 1) * DIST.limit)),
      api("/api/dramas?limit=200&offset=0&sort=title&fields=brief"),
    ]);
    DIST.items = d.items || [];
    DIST.total = d.total || 0;
    DIST.summary = d.summary || {};
    DIST.channels = d.channels || [];
    DIST.projects = projs.items || [];
    DIST.pages = Math.max(1, Math.ceil(DIST.total / DIST.limit));
    if (DIST.page > DIST.pages) { DIST.page = DIST.pages; return loadDistributions(); }
  } catch (e) {
    return setMain({ title: "分发", body: `<div class="card empty">分发数据加载失败：${esc(e.message)}
      <div style="margin-top:12px"><button class="btn" onclick="viewDistribution()">重试</button></div></div>` });
  }
  renderDistribution();
}
async function distGoPage(n) {
  if (n < 1 || n > DIST.pages || n === DIST.page) return;
  DIST.page = n;
  await loadDistributions();
}
function renderDistribution() {
  const s = DIST.summary || {};
  const maxViews = Math.max(1, ...(s.by_channel || []).map(c => c.views || 0));
  setMain({
    title: "分发",
    top: `<div class="right"><span class="pill">本地登记</span></div>`,
    body: `
    <div class="stats" style="margin-bottom:14px">
      <div class="stat"><div class="k">${s.published || 0}</div><div class="l">已发布</div></div>
      <div class="stat"><div class="k">${s.scheduled || 0}</div><div class="l">已排期</div></div>
      <div class="stat"><div class="k">${fmtNum(s.views || 0)}</div><div class="l">总播放</div></div>
      <div class="stat"><div class="k">¥${fmtNum(s.revenue || 0)}</div><div class="l">总营收</div></div>
    </div>
    <div class="dist-channels">${(s.by_channel || []).map(c => `
      <div class="dist-channel">
        <div class="dc-head"><b>${esc(c.name)}</b><span class="pill">${c.count} 条</span></div>
        <div class="dc-metrics"><span>${fmtNum(c.views)} 播放</span><span>¥${fmtNum(c.revenue)}</span></div>
        <div class="bar-track"><i style="width:${Math.round((c.views || 0) / maxViews * 100)}%"></i></div>
      </div>`).join("")}</div>
    <div class="card">
      <div class="toolbar">
        <select id="dist_project">${DIST.projects.map(p => `<option value="${p.id}">${esc(p.title)}</option>`).join("")}</select>
        <select id="dist_channel">${DIST.channels.map(c => `<option value="${c.key}">${esc(c.name)}</option>`).join("")}</select>
        <input id="dist_schedule" type="datetime-local">
        <input id="dist_note" placeholder="备注（可选）">
        <button class="btn" onclick="createDistribution()">添加分发</button>
      </div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:8px">发布状态与播放/营收为本地登记；未接入平台 API 时为示例数据。</div>
    </div>
    <div class="card"><div class="table-scroll"><table>
      <thead><tr><th>项目</th><th>渠道</th><th>状态</th><th>排期 / 发布</th><th>播放</th><th>点赞</th><th>完播率</th><th>营收</th><th>操作</th></tr></thead>
      <tbody>${DIST.items.map(d => `<tr>
        <td>${esc(d.project)}</td><td>${esc(d.channel_name)}</td>
        <td><span class="pill ${d.status === "已发布" ? "ok" : d.status === "已排期" ? "gold" : ""}">${esc(d.status)}</span></td>
        <td>${esc(fmtDateTime(d.published_at || d.scheduled_at))}</td>
        <td>${fmtNum(d.metrics.views)}</td><td>${fmtNum(d.metrics.likes)}</td>
        <td>${d.metrics.completion_rate}%</td><td>¥${fmtNum(d.metrics.revenue)}</td>
        <td><button class="btn ghost sm" onclick="editDistribution(${d.id})">编辑</button>
          ${d.status !== "已发布" ? `<button class="btn sm" style="margin-left:4px" onclick="publishDistribution(${d.id})">发布</button>` : ""}
          <button class="btn ghost sm" style="margin-left:4px" onclick="deleteDistribution(${d.id})">删除</button></td></tr>`).join("")
        || `<tr><td colspan="9" style="text-align:center;color:var(--dim)">还没有分发记录</td></tr>`}</tbody>
    </table></div>
    ${pagerBar(DIST, "distGoPage")}
    </div>`,
  }, true);
}
async function createDistribution() {
  const project_id = Number(($("#dist_project") || {}).value || 0);
  const channel_key = ($("#dist_channel") || {}).value || "";
  if (!project_id) return toast("选择项目");
  try {
    await api("/api/distributions", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id, channel_key,
        scheduled_at: ($("#dist_schedule") || {}).value || null,
        note: ($("#dist_note") || {}).value || "" }) });
    toast("已添加分发"); loadDistributions();
  } catch (e) { toast("添加失败：" + e.message); }
}
async function publishDistribution(id) {
  try {
    await api("/api/distributions/" + id, { method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "已发布" }) });
    toast("已标记发布"); loadDistributions();
  } catch (e) { toast("发布失败：" + e.message); }
}
function deleteDistribution(id) {
  confirmDialog("删除分发记录？", "仅删除本地登记，不会影响平台上的已发布内容。", async () => {
    try {
      await api("/api/distributions/" + id, { method: "DELETE" });
      toast("已删除"); loadDistributions();
    } catch (e) { toast("删除失败：" + e.message); }
  }, "确认删除");
}
function editDistribution(id) {
  const d = DIST.items.find(x => x.id === id); if (!d) return;
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "distmodal";
  modal.innerHTML = `<div class="box" style="max-width:640px">
    <div class="mhead"><h2>编辑分发 · ${esc(d.project)} · ${esc(d.channel_name)}</h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody"><div class="stack">
      <div class="row2">
        <label class="fld"><small>状态</small><select id="de_status">
          ${["待排期", "已排期", "已发布", "已下架"].map(s => `<option ${s === d.status ? "selected" : ""}>${s}</option>`).join("")}</select></label>
        <label class="fld"><small>排期时间</small><input id="de_schedule" type="datetime-local" value="${esc((d.scheduled_at || "").slice(0, 16))}"></label>
      </div>
      <label class="fld"><small>外链</small><input id="de_url" value="${esc(d.external_url || "")}" placeholder="平台作品链接"></label>
      <div class="grid4">
        <label class="fld"><small>播放</small><input id="de_views" type="number" min="0" value="${d.metrics.views}"></label>
        <label class="fld"><small>点赞</small><input id="de_likes" type="number" min="0" value="${d.metrics.likes}"></label>
        <label class="fld"><small>完播率 %</small><input id="de_completion" type="number" min="0" max="100" step="0.1" value="${d.metrics.completion_rate}"></label>
        <label class="fld"><small>营收</small><input id="de_revenue" type="number" min="0" step="0.01" value="${d.metrics.revenue}"></label>
      </div>
      <label class="fld"><small>备注</small><input id="de_note" value="${esc(d.note || "")}"></label>
      <div class="form-actions"><button class="btn" onclick="saveDistribution(${d.id})">保存</button>
        <button class="btn ghost" onclick="closeModal()">取消</button></div>
    </div></div></div>`;
  document.body.appendChild(modal);
}
async function saveDistribution(id) {
  const body = {
    status: ($("#de_status") || {}).value,
    scheduled_at: ($("#de_schedule") || {}).value || null,
    external_url: ($("#de_url") || {}).value || "",
    note: ($("#de_note") || {}).value || "",
    metrics: {
      views: Number(($("#de_views") || {}).value || 0),
      likes: Number(($("#de_likes") || {}).value || 0),
      completion_rate: Number(($("#de_completion") || {}).value || 0),
      revenue: Number(($("#de_revenue") || {}).value || 0),
    },
  };
  try {
    await api("/api/distributions/" + id, { method: "PATCH",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    toast("已保存"); closeModal(); loadDistributions();
  } catch (e) { toast("保存失败：" + e.message); }
}

/* ---------- 审核中心 ---------- */
const REVIEW = { items: [], summary: {}, projects: [],
  total: 0, page: 1, pages: 1, limit: 30 };
const REVIEW_TARGET_OPTS = [["project", "项目"], ["episode", "剧集"], ["shot", "镜头"], ["delivery", "交付"]];
async function viewReviews() {
  REVIEW.page = 1;
  await loadReviews();
}
async function loadReviews() {
  try {
    const [d, projs] = await Promise.all([
      api("/api/reviews?limit=" + REVIEW.limit + "&offset=" + ((REVIEW.page - 1) * REVIEW.limit)),
      api("/api/dramas?limit=200&offset=0&sort=title&fields=brief"),
    ]);
    REVIEW.items = d.items || [];
    REVIEW.total = d.total || 0;
    REVIEW.summary = d.summary || {};
    REVIEW.projects = projs.items || [];
    REVIEW.pages = Math.max(1, Math.ceil(REVIEW.total / REVIEW.limit));
    if (REVIEW.page > REVIEW.pages) { REVIEW.page = REVIEW.pages; return loadReviews(); }
  } catch (e) {
    return setMain({ title: "审核", body: `<div class="card empty">审核数据加载失败：${esc(e.message)}
      <div style="margin-top:12px"><button class="btn" onclick="viewReviews()">重试</button></div></div>` });
  }
  renderReviews();
}
async function reviewsGoPage(n) {
  if (n < 1 || n > REVIEW.pages || n === REVIEW.page) return;
  REVIEW.page = n;
  await loadReviews();
}
function renderReviews() {
  const s = REVIEW.summary || {};
  setMain({
    title: "审核",
    top: `<div class="right"><span class="pill">${s.pending || 0} 条待审</span></div>`,
    body: `
    <div class="stats" style="margin-bottom:14px">
      <div class="stat"><div class="k">${s.pending || 0}</div><div class="l">待审</div></div>
      <div class="stat"><div class="k">${s.approved || 0}</div><div class="l">已通过</div></div>
      <div class="stat"><div class="k">${s.rejected || 0}</div><div class="l">已驳回</div></div>
      <div class="stat"><div class="k">${s.total || 0}</div><div class="l">全部审核</div></div>
    </div>
    <div class="card">
      <div class="toolbar">
        <select id="rv_project">${REVIEW.projects.map(p => `<option value="${p.id}">${esc(p.title)}</option>`).join("")}</select>
        <select id="rv_target">${REVIEW_TARGET_OPTS.map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
        <input id="rv_title" placeholder="审核标题，如「第 1 集成片」">
        <input id="rv_ref" placeholder="对象编号（可选）" style="max-width:180px">
        <input id="rv_comment" placeholder="提交说明（可选）">
        <button class="btn" onclick="createReview()">提交审核</button>
      </div>
    </div>
    <div class="card"><div class="table-scroll"><table>
      <thead><tr><th>项目</th><th>审核标题</th><th>对象</th><th>状态</th><th>审核人</th><th>意见</th><th>更新时间</th><th>操作</th></tr></thead>
      <tbody>${REVIEW.items.map(r => `<tr>
        <td>${esc(r.project)}</td><td>${esc(r.title)}</td><td>${esc(r.target_label)}${r.target_ref ? " · " + esc(r.target_ref) : ""}</td>
        <td><span class="pill ${r.status === "通过" ? "ok" : r.status === "驳回" ? "bad" : "gold"}">${esc(r.status)}</span></td>
        <td>${esc(r.reviewer || "—")}</td><td>${esc(r.comment || "—")}</td>
        <td>${esc(fmtDateTime(r.updated_at))}</td>
        <td>${r.status === "待审" ? `<button class="btn sm" onclick="reviewDecision(${r.id},true)">通过</button>
          <button class="btn ghost sm" style="margin-left:4px" onclick="reviewDecision(${r.id},false)">驳回</button>` : ""}
          <button class="btn ghost sm" style="margin-left:4px" onclick="deleteReview(${r.id})">删除</button></td></tr>`).join("")
        || `<tr><td colspan="8" style="text-align:center;color:var(--dim)">还没有审核记录</td></tr>`}</tbody>
    </table></div>
    ${pagerBar(REVIEW, "reviewsGoPage")}
    </div>`,
  }, true);
}
async function createReview() {
  const project_id = Number(($("#rv_project") || {}).value || 0);
  const title = (($("#rv_title") || {}).value || "").trim();
  if (!project_id) return toast("选择项目");
  if (!title) return toast("填写审核标题");
  try {
    await api("/api/reviews", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id, target_type: ($("#rv_target") || {}).value || "project",
        target_ref: ($("#rv_ref") || {}).value || "", title,
        comment: ($("#rv_comment") || {}).value || "" }) });
    toast("已提交审核"); loadReviews();
  } catch (e) { toast("提交失败：" + e.message); }
}
function reviewDecision(id, approve) {
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "reviewmodal";
  modal.innerHTML = `<div class="box" style="max-width:560px">
    <div class="mhead"><h2>${approve ? "通过审核" : "驳回审核"}</h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody"><div class="stack">
      <label class="fld"><small>审核意见（${approve ? "可选" : "建议填写"}）</small>
        <textarea id="rv_note" rows="3" placeholder="填写修改意见或通过理由"></textarea></label>
      <div class="form-actions"><button class="btn" onclick="submitReviewDecision(${id},${approve})">
        ${approve ? "确认通过" : "确认驳回"}</button>
        <button class="btn ghost" onclick="closeModal()">取消</button></div>
    </div></div></div>`;
  document.body.appendChild(modal);
}
async function submitReviewDecision(id, approve) {
  try {
    await api("/api/reviews/" + id, { method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: approve ? "通过" : "驳回",
        comment: ($("#rv_note") || {}).value || "" }) });
    toast(approve ? "已通过" : "已驳回"); closeModal(); loadReviews();
  } catch (e) { toast("操作失败：" + e.message); }
}
function deleteReview(id) {
  confirmDialog("删除审核记录？", "删除后不可恢复。", async () => {
    try { await api("/api/reviews/" + id, { method: "DELETE" }); toast("已删除"); loadReviews(); }
    catch (e) { toast("删除失败：" + e.message); }
  }, "确认删除");
}

/* ---------- 商业化结算台账 ---------- */
const SETTLE = { items: [], summary: {}, channels: [], projects: [],
  total: 0, page: 1, pages: 1, limit: 30 };
async function viewSettlements() {
  SETTLE.page = 1;
  await loadSettlements();
}
async function loadSettlements() {
  try {
    const [d, projs] = await Promise.all([
      api("/api/settlements?limit=" + SETTLE.limit + "&offset=" + ((SETTLE.page - 1) * SETTLE.limit)),
      api("/api/dramas?limit=200&offset=0&sort=title&fields=brief"),
    ]);
    SETTLE.items = d.items || [];
    SETTLE.total = d.total || 0;
    SETTLE.summary = d.summary || {};
    SETTLE.channels = d.channels || [];
    SETTLE.projects = projs.items || [];
    SETTLE.pages = Math.max(1, Math.ceil(SETTLE.total / SETTLE.limit));
    if (SETTLE.page > SETTLE.pages) { SETTLE.page = SETTLE.pages; return loadSettlements(); }
  } catch (e) {
    return setMain({ title: "商业化", body: `<div class="card empty">结算数据加载失败：${esc(e.message)}
      <div style="margin-top:12px"><button class="btn" onclick="viewSettlements()">重试</button></div></div>` });
  }
  renderSettlements();
}
async function settleGoPage(n) {
  if (n < 1 || n > SETTLE.pages || n === SETTLE.page) return;
  SETTLE.page = n;
  await loadSettlements();
}
function settleTypeAmount(type) {
  const row = (SETTLE.summary.by_type || []).find(x => x.type === type);
  return row ? row.amount : 0;
}
function renderSettlements() {
  const s = SETTLE.summary || {};
  const maxCh = Math.max(1, ...(s.by_channel || []).map(x => x.amount || 0));
  setMain({
    title: "商业化",
    top: `<div class="right"><span class="pill">本地登记</span></div>`,
    body: `
    <div class="stats" style="margin-bottom:14px">
      <div class="stat"><div class="k">¥${fmtNum(s.total || 0)}</div><div class="l">总收入</div></div>
      <div class="stat"><div class="k">¥${fmtNum(settleTypeAmount("IAP"))}</div><div class="l">IAP 解锁</div></div>
      <div class="stat"><div class="k">¥${fmtNum(settleTypeAmount("IAA"))}</div><div class="l">IAA 广告</div></div>
      <div class="stat"><div class="k">¥${fmtNum(settleTypeAmount("订阅"))}</div><div class="l">订阅</div></div>
    </div>
    <div class="dist-channels">${(s.by_channel || []).map(c => `
      <div class="dist-channel">
        <div class="dc-head"><b>${esc(c.name)}</b><span class="pill">¥${fmtNum(c.amount)}</span></div>
        <div class="dc-metrics"><span>${c.count || 0} 笔</span><span>本月台账</span></div>
        <div class="bar-track"><i style="width:${Math.round((c.amount || 0) / maxCh * 100)}%"></i></div>
      </div>`).join("")}</div>
    <div class="card">
      <div class="toolbar">
        <select id="st_project">${SETTLE.projects.map(p => `<option value="${p.id}">${esc(p.title)}</option>`).join("")}</select>
        <select id="st_channel">${SETTLE.channels.map(c => `<option value="${c.key}">${esc(c.name)}</option>`).join("")}</select>
        <select id="st_type">${(SETTLE.summary.by_type || []).map(t => `<option value="${esc(t.type)}">${esc(t.type)}</option>`).join("")}</select>
        <input id="st_period" type="month">
        <input id="st_amount" type="number" min="0" step="0.01" placeholder="金额">
        <input id="st_note" placeholder="备注（可选）">
        <button class="btn" onclick="createSettlement()">添加结算</button>
      </div>
      <div class="muted" style="font-size:var(--fs-sm);margin-top:8px">本地台账；未接入平台财务 API 时为示例数据。</div>
    </div>
    <div class="card"><div class="table-scroll"><table>
      <thead><tr><th>项目</th><th>渠道</th><th>类型</th><th>账期</th><th>金额</th><th>备注</th><th>更新时间</th><th>操作</th></tr></thead>
      <tbody>${SETTLE.items.map(x => `<tr>
        <td>${esc(x.project)}</td><td>${esc(x.channel_name)}</td><td>${esc(x.revenue_type)}</td>
        <td>${esc(x.period || "—")}</td><td>¥${fmtNum(x.amount)}</td><td>${esc(x.note || "—")}</td>
        <td>${esc(fmtDateTime(x.updated_at))}</td>
        <td><button class="btn ghost sm" onclick="editSettlement(${x.id})">编辑</button>
          <button class="btn ghost sm" style="margin-left:4px" onclick="deleteSettlement(${x.id})">删除</button></td></tr>`).join("")
        || `<tr><td colspan="8" style="text-align:center;color:var(--dim)">还没有结算记录</td></tr>`}</tbody>
    </table></div>
    ${pagerBar(SETTLE, "settleGoPage")}
    </div>`,
  }, true);
}
async function createSettlement() {
  const project_id = Number(($("#st_project") || {}).value || 0);
  const amount = Number(($("#st_amount") || {}).value || 0);
  if (!project_id) return toast("选择项目");
  if (!amount || amount < 0) return toast("填写金额");
  try {
    await api("/api/settlements", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id, channel_key: ($("#st_channel") || {}).value,
        revenue_type: ($("#st_type") || {}).value, amount,
        period: ($("#st_period") || {}).value || "",
        note: ($("#st_note") || {}).value || "" }) });
    toast("已添加结算"); loadSettlements();
  } catch (e) { toast("添加失败：" + e.message); }
}
function editSettlement(id) {
  const x = SETTLE.items.find(v => v.id === id); if (!x) return;
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "settlemodal";
  modal.innerHTML = `<div class="box" style="max-width:620px">
    <div class="mhead"><h2>编辑结算 · ${esc(x.project)} · ${esc(x.channel_name)}</h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody"><div class="stack">
      <div class="row2">
        <label class="fld"><small>收入类型</small><select id="se_type">
          ${(SETTLE.summary.by_type || []).map(t => `<option ${t.type === x.revenue_type ? "selected" : ""}>${esc(t.type)}</option>`).join("")}</select></label>
        <label class="fld"><small>账期</small><input id="se_period" type="month" value="${esc(x.period || "")}"></label>
      </div>
      <label class="fld"><small>金额</small><input id="se_amount" type="number" min="0" step="0.01" value="${x.amount}"></label>
      <label class="fld"><small>备注</small><input id="se_note" value="${esc(x.note || "")}"></label>
      <div class="form-actions"><button class="btn" onclick="saveSettlement(${x.id})">保存</button>
        <button class="btn ghost" onclick="closeModal()">取消</button></div>
    </div></div></div>`;
  document.body.appendChild(modal);
}
async function saveSettlement(id) {
  try {
    await api("/api/settlements/" + id, { method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ revenue_type: ($("#se_type") || {}).value,
        period: ($("#se_period") || {}).value || "",
        amount: Number(($("#se_amount") || {}).value || 0),
        note: ($("#se_note") || {}).value || "" }) });
    toast("已保存"); closeModal(); loadSettlements();
  } catch (e) { toast("保存失败：" + e.message); }
}
function deleteSettlement(id) {
  confirmDialog("删除结算记录？", "删除后不可恢复。", async () => {
    try { await api("/api/settlements/" + id, { method: "DELETE" }); toast("已删除"); loadSettlements(); }
    catch (e) { toast("删除失败：" + e.message); }
  }, "确认删除");
}

/* ---------- 团队与角色 ---------- */
const TEAM = { items: [], roles: {}, me: {}, summary: {},
  total: 0, page: 1, pages: 1, limit: 30 };
async function viewTeam() {
  return viewSettings("team");
}
async function loadTeam() {
  try {
    const [d, me] = await Promise.all([
      api("/api/team?limit=" + TEAM.limit + "&offset=" + ((TEAM.page - 1) * TEAM.limit)),
      api("/api/auth/me"),
    ]);
    TEAM.items = d.items || [];
    TEAM.total = d.total || 0;
    TEAM.summary = d.summary || {};
    TEAM.roles = d.roles || {};
    TEAM.me = me || {};
    TEAM.pages = Math.max(1, Math.ceil(TEAM.total / TEAM.limit));
    if (TEAM.page > TEAM.pages) { TEAM.page = TEAM.pages; return loadTeam(); }
  } catch (e) {
    toast("团队数据加载失败：" + e.message);
    return;
  }
  if (window._CURRENT_VIEW === "settings") renderSettingsView();
  else renderTeam();
}
async function teamGoPage(n) {
  if (n < 1 || n > TEAM.pages || n === TEAM.page) return;
  TEAM.page = n;
  await loadTeam();
}
function renderTeam() {
  const isAdmin = TEAM.me.role === "admin";
  const roleOpts = Object.entries(TEAM.roles).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
  setMain({
    title: "团队",
    top: `<div class="right"><span class="pill">${esc(TEAM.me.role_label || TEAM.me.role || "")}</span></div>`,
    body: `
    <div class="stats" style="margin-bottom:14px">
      <div class="stat"><div class="k">${TEAM.total}</div><div class="l">成员</div></div>
      <div class="stat"><div class="k">${TEAM.summary.active || 0}</div><div class="l">启用中</div></div>
      <div class="stat"><div class="k">${TEAM.summary.admins || 0}</div><div class="l">管理员</div></div>
      <div class="stat"><div class="k">${TEAM.summary.inactive || 0}</div><div class="l">已停用</div></div>
    </div>
    ${isAdmin ? `<div class="card"><div class="toolbar">
      <input id="tm_user" placeholder="用户名">
      <input id="tm_pass" type="password" placeholder="初始密码（≥6 位）">
      <select id="tm_role">${roleOpts}</select>
      <button class="btn" onclick="createMember()">添加成员</button>
    </div></div>` : ""}
    <div class="card"><div class="table-scroll"><table>
      <thead><tr><th>用户名</th><th>角色</th><th>状态</th><th>创建时间</th>${isAdmin ? "<th>操作</th>" : ""}</tr></thead>
      <tbody>${TEAM.items.map(u => `<tr>
        <td>${esc(u.username)}${u.username === TEAM.me.username ? ' <span class="muted">（我）</span>' : ""}</td>
        <td><span class="pill ${u.role === "admin" ? "gold" : ""}">${esc(u.role_label)}</span></td>
        <td><span class="pill ${u.active ? "ok" : ""}">${u.active ? "启用" : "停用"}</span></td>
        <td>${esc(fmtDateTime(u.created_at))}</td>
        ${isAdmin ? `<td><button class="btn ghost sm" onclick="editMember(${u.id})">编辑</button>
          ${u.username === TEAM.me.username ? "" : `<button class="btn ghost sm" style="margin-left:4px" onclick="deleteMember(${u.id})">删除</button>`}</td>` : ""}
      </tr>`).join("") || `<tr><td colspan="5" style="text-align:center;color:var(--dim)">暂无成员</td></tr>`}</tbody>
    </table></div>
    ${pagerBar(TEAM, "teamGoPage")}
    </div>
    <div class="muted" style="font-size:var(--fs-sm);margin-top:10px">角色：管理员可管理团队与模型配置；法务只读；其余角色可执行制作类写入。</div>`,
  }, true);
}
async function createMember() {
  const username = (($("#tm_user") || {}).value || "").trim();
  const password = ($("#tm_pass") || {}).value || "";
  if (!username) return toast("填写用户名");
  if (password.length < 6) return toast("密码至少 6 位");
  try {
    await api("/api/team", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password, role: ($("#tm_role") || {}).value }) });
    toast("已添加成员"); loadTeam();
  } catch (e) { toast("添加失败：" + e.message); }
}
function editMember(id) {
  const u = TEAM.items.find(x => x.id === id); if (!u) return;
  const roleOpts = Object.entries(TEAM.roles).map(([k, v]) =>
    `<option value="${esc(k)}" ${k === u.role ? "selected" : ""}>${esc(v)}</option>`).join("");
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "teammodal";
  modal.innerHTML = `<div class="box" style="max-width:560px">
    <div class="mhead"><h2>编辑成员 · ${esc(u.username)}</h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody"><div class="stack">
      <label class="fld"><small>角色</small><select id="me_role">${roleOpts}</select></label>
      <label class="fld"><small>状态</small><select id="me_active">
        <option value="true" ${u.active ? "selected" : ""}>启用</option>
        <option value="false" ${!u.active ? "selected" : ""}>停用</option></select></label>
      <label class="fld"><small>重置密码（留空不修改）</small><input id="me_pass" type="password" placeholder="≥6 位"></label>
      <div class="form-actions"><button class="btn" onclick="saveMember(${u.id})">保存</button>
        <button class="btn ghost" onclick="closeModal()">取消</button></div>
    </div></div></div>`;
  document.body.appendChild(modal);
}
async function saveMember(id) {
  const body = { role: ($("#me_role") || {}).value,
    active: ($("#me_active") || {}).value === "true" };
  const pw = ($("#me_pass") || {}).value || "";
  if (pw) body.password = pw;
  try {
    await api("/api/team/" + id, { method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
    toast("已保存"); closeModal(); loadTeam();
  } catch (e) { toast("保存失败：" + e.message); }
}
function deleteMember(id) {
  const u = TEAM.items.find(x => x.id === id); if (!u) return;
  confirmDialog("删除成员？", `将删除成员「${u.username}」，不可恢复。`, async () => {
    try { await api("/api/team/" + id, { method: "DELETE" }); toast("已删除"); loadTeam(); }
    catch (e) { toast("删除失败：" + e.message); }
  }, "确认删除");
}

