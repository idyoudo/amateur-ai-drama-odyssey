// AADO Casting & Stages: model logs analyzer, M2 script, M3 four-asset studio & M6-M12 stages
/* ---------- 独立大模型调用日志模块（侧栏一级入口 #/model-logs） ---------- */
let _MLOG_INITIAL_PROJECT = "";
let _MLOG_INITIAL_PROJECT_TITLE = "";
let _MLOG_INITIAL_RUN_ID = "";
let _MLOG_INITIAL_STAGE_KEY = "";
function openStandaloneModelLogs(projectId, projectTitle, runId, stageKey) {
  _MLOG_INITIAL_PROJECT = projectId != null && projectId !== "" ? String(projectId) : "";
  _MLOG_INITIAL_PROJECT_TITLE = projectTitle ? String(projectTitle) : "";
  _MLOG_INITIAL_RUN_ID = runId != null && runId !== "" ? String(runId) : "";
  _MLOG_INITIAL_STAGE_KEY = stageKey ? String(stageKey) : "";
  go("model-logs");
}
async function viewModelLogs() {
  window._CURRENT_VIEW = "model-logs";
  let initItems = [];
  let initTotal = 0;
  try {
    const res = await api("/api/dramas?fields=brief&limit=10&offset=0");
    if (Array.isArray(res)) {
      initItems = res.slice(0, 10);
      initTotal = res.length;
    } else if (res && Array.isArray(res.items)) {
      initItems = res.items;
      initTotal = Number(res.total || res.items.length || 0);
    }
  } catch (e) { initItems = []; initTotal = 0; }
  const initPid = _MLOG_INITIAL_PROJECT || "";
  const initTitle = _MLOG_INITIAL_PROJECT_TITLE || "";
  const initRunId = _MLOG_INITIAL_RUN_ID || "";
  const initStageKey = _MLOG_INITIAL_STAGE_KEY || "";
  _MLOG_INITIAL_PROJECT = "";
  _MLOG_INITIAL_PROJECT_TITLE = "";
  _MLOG_INITIAL_RUN_ID = "";
  _MLOG_INITIAL_STAGE_KEY = "";
  setMain({
    title: initRunId ? `调用日志 · 运行 #${initRunId}` : "调用日志",
    top: `<div class="right">
      <button class="btn ghost sm" onclick="loadModelLogsPanel('standalone_model_logs_panel',{preserveState:true})">${ico("refresh")} 刷新</button>
      <button class="btn sm" onclick="exportModelLogsCsv('standalone_model_logs_panel')">导出 CSV</button>
    </div>`,
    body: `<div id="standalone_model_logs_panel"><div class="card empty"><div class="muted">正在加载全站调用日志分析…</div></div></div>`,
  }, true);
  loadModelLogsPanel("standalone_model_logs_panel", {
    standalone: true,
    projects: initItems,
    projectsTotal: initTotal,
    initialProjectId: initPid,
    initialProjectTitle: initTitle,
    initialRunId: initRunId,
    initialStageKey: initStageKey,
    limit: 50,
  });
}

/* ---------- 大模型接口调用日志分析面板（独立模块 + 项目内 + 模型页共用） ---------- */
const _MLOG_STATE = {};
let _MLOG_PICKER_DOC_BOUND = false;
function _mlogEnsurePickerCloseListener() {
  if (_MLOG_PICKER_DOC_BOUND) return;
  _MLOG_PICKER_DOC_BOUND = true;
  document.addEventListener("click", (e) => {
    Object.keys(_MLOG_STATE).forEach(tid => {
      const st = _MLOG_STATE[tid];
      if (!st || !st.picker || !st.picker.open) return;
      const box = document.getElementById(tid);
      const wrap = box && box.querySelector("[data-mlog-picker]");
      if (wrap && wrap.contains(e.target)) return;
      st.picker.open = false;
      const pop = wrap && wrap.querySelector("[data-mlog-picker-pop]");
      if (pop) pop.style.display = "none";
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    Object.keys(_MLOG_STATE).forEach(tid => {
      const st = _MLOG_STATE[tid];
      if (!st || !st.picker || !st.picker.open) return;
      st.picker.open = false;
      const box = document.getElementById(tid);
      const pop = box && box.querySelector("[data-mlog-picker-pop]");
      if (pop) pop.style.display = "none";
    });
  });
}
function _mlogProjectDisplayLabel(st) {
  if (!st || !st.projectId) return "全部项目";
  const pid = String(st.projectId);
  if (st.projectTitle) return `#${pid} ${st.projectTitle}`;
  const found = (st.picker && st.picker.items || []).find(p => String(p.id) === pid);
  if (found && found.title) return `#${pid} ${found.title}`;
  return `项目 #${pid}`;
}
function _mlogRenderPickerBody(targetId) {
  const st = _MLOG_STATE[targetId];
  const box = document.getElementById(targetId);
  if (!st || !st.picker || !box) return;
  const listEl = box.querySelector("[data-mlog-picker-list]");
  const footEl = box.querySelector("[data-mlog-picker-foot]");
  if (!listEl || !footEl) return;
  const pk = st.picker;
  if (pk.loading) {
    listEl.innerHTML = `<div class="muted" style="font-size:var(--fs-sm);padding:12px 8px;text-align:center">正在加载项目…</div>`;
    return;
  }
  const qRaw = String(pk.q || "").trim();
  const qNum = qRaw.replace(/^#/, "");
  const isPureId = /^\d+$/.test(qNum);
  const rows = [];
  if (!qRaw && pk.offset === 0) {
    const onAll = !st.projectId;
    rows.push(`<button type="button" onclick="selectModelLogsProject('${esc(targetId)}','','')" style="width:100%;text-align:left;padding:7px 10px;border:0;border-radius:var(--radius);cursor:pointer;display:flex;align-items:center;justify-content:space-between;font-size:var(--fs-sm);background:${onAll ? "var(--accent-soft)" : "transparent"};color:${onAll ? "var(--accent)" : "var(--ink)"};font-weight:${onAll ? "600" : "400"}">
      <span>全部项目</span>${onAll ? `<span style="font-size:var(--fs-meta)">已选</span>` : ""}</button>`);
  }
  if (isPureId && !(pk.items || []).some(p => String(p.id) === qNum)) {
    const onDirect = String(st.projectId) === qNum;
    rows.push(`<button type="button" onclick="selectModelLogsProject('${esc(targetId)}','${qNum}','')" style="width:100%;text-align:left;padding:7px 10px;border:0;border-radius:var(--radius);cursor:pointer;display:flex;align-items:center;justify-content:space-between;font-size:var(--fs-sm);background:${onDirect ? "var(--accent-soft)" : "var(--surface-2)"};color:${onDirect ? "var(--accent)" : "var(--ink)"}">
      <span>直接按项目 ID <code>#${qNum}</code> 筛选</span></button>`);
  }
  (pk.items || []).forEach(p => {
    const pid = String(p.id);
    const title = String(p.title || "未命名项目");
    const on = String(st.projectId) === pid;
    rows.push(`<button type="button" onclick="selectModelLogsProject('${esc(targetId)}','${pid}',${esc(JSON.stringify(title))})" style="width:100%;text-align:left;padding:7px 10px;border:0;border-radius:var(--radius);cursor:pointer;display:flex;align-items:center;gap:8px;font-size:var(--fs-sm);background:${on ? "var(--accent-soft)" : "transparent"};color:${on ? "var(--accent)" : "var(--ink)"};font-weight:${on ? "600" : "400"}">
      <span class="num muted" style="font-size:var(--fs-meta);flex-shrink:0">#${pid}</span>
      <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1">${esc(title)}</span>
      ${on ? `<span style="font-size:var(--fs-micro);flex-shrink:0">✓</span>` : ""}
    </button>`);
  });
  if (!rows.length) {
    listEl.innerHTML = `<div class="muted" style="font-size:var(--fs-sm);padding:14px 8px;text-align:center">未找到匹配项目</div>`;
  } else {
    listEl.innerHTML = rows.join("");
  }
  const lim = pk.limit || 10;
  const tot = Number(pk.total || 0);
  const page = Math.floor((pk.offset || 0) / lim) + 1;
  const pages = Math.max(1, Math.ceil(tot / lim));
  const hasPrev = (pk.offset || 0) > 0;
  const hasNext = (pk.offset || 0) + (pk.items || []).length < tot;
  footEl.innerHTML = `<span class="muted" style="font-size:var(--fs-micro)">第 ${page}/${pages} 页 · 共 ${tot} 个</span>
    <div style="display:flex;gap:4px">
      <button type="button" class="btn ghost sm" style="padding:3px 8px;font-size:var(--fs-micro)" ${hasPrev ? "" : "disabled"} onclick="pageModelLogsProjects('${esc(targetId)}', ${Math.max(0, (pk.offset || 0) - lim)})">上一页</button>
      <button type="button" class="btn ghost sm" style="padding:3px 8px;font-size:var(--fs-micro)" ${hasNext ? "" : "disabled"} onclick="pageModelLogsProjects('${esc(targetId)}', ${(pk.offset || 0) + lim})">下一页</button>
    </div>`;
}
async function _mlogFetchProjectPage(targetId, q, offset) {
  const st = _MLOG_STATE[targetId];
  if (!st || !st.picker) return;
  const pk = st.picker;
  pk.q = String(q != null ? q : (pk.q || ""));
  pk.offset = Math.max(0, Number(offset || 0));
  pk.reqSeq = (pk.reqSeq || 0) + 1;
  const seq = pk.reqSeq;
  pk.loading = true;
  _mlogRenderPickerBody(targetId);
  const params = new URLSearchParams({ fields: "brief", limit: String(pk.limit || 10), offset: String(pk.offset) });
  if (pk.q.trim()) params.set("q", pk.q.trim());
  try {
    const res = await api("/api/dramas?" + params.toString());
    if ((_MLOG_STATE[targetId] && _MLOG_STATE[targetId].picker && _MLOG_STATE[targetId].picker.reqSeq) !== seq) return;
    if (Array.isArray(res)) {
      pk.items = res.slice(0, pk.limit || 10);
      pk.total = res.length;
    } else {
      pk.items = (res && res.items) || [];
      pk.total = Number((res && res.total) || pk.items.length || 0);
    }
    pk.loadedOnce = true;
  } catch (e) {
    if ((_MLOG_STATE[targetId] && _MLOG_STATE[targetId].picker && _MLOG_STATE[targetId].picker.reqSeq) !== seq) return;
    pk.items = [];
    pk.total = 0;
  } finally {
    if ((_MLOG_STATE[targetId] && _MLOG_STATE[targetId].picker && _MLOG_STATE[targetId].picker.reqSeq) === seq) {
      pk.loading = false;
      _mlogRenderPickerBody(targetId);
    }
  }
}
function toggleModelLogsProjectPicker(targetId, evt) {
  if (evt) evt.stopPropagation();
  _mlogEnsurePickerCloseListener();
  const st = _MLOG_STATE[targetId];
  const box = document.getElementById(targetId);
  if (!st || !st.picker || !box) return;
  const pop = box.querySelector("[data-mlog-picker-pop]");
  if (!pop) return;
  st.picker.open = !st.picker.open;
  pop.style.display = st.picker.open ? "block" : "none";
  if (st.picker.open) {
    if (!st.picker.loadedOnce && !(st.picker.items && st.picker.items.length)) {
      _mlogFetchProjectPage(targetId, st.picker.q || "", 0);
    } else {
      _mlogRenderPickerBody(targetId);
    }
    const inp = pop.querySelector("[data-mlog-picker-q]");
    if (inp) setTimeout(() => inp.focus(), 10);
  }
}
function onModelLogsProjectSearch(targetId, val) {
  const st = _MLOG_STATE[targetId];
  if (!st || !st.picker) return;
  st.picker.q = String(val || "");
  clearTimeout(st.picker.timer);
  st.picker.timer = setTimeout(() => _mlogFetchProjectPage(targetId, st.picker.q, 0), 180);
}
function pageModelLogsProjects(targetId, nextOffset) {
  const st = _MLOG_STATE[targetId];
  if (!st || !st.picker) return;
  _mlogFetchProjectPage(targetId, st.picker.q || "", nextOffset);
}
function selectModelLogsProject(targetId, projectId, projectTitle) {
  const st = _MLOG_STATE[targetId];
  if (!st) return;
  _syncModelLogsFilterInputs(targetId);
  st.projectId = projectId != null ? String(projectId) : "";
  st.projectTitle = projectTitle ? String(projectTitle) : "";
  if (st.picker) st.picker.open = false;
  st.offset = 0;
  loadModelLogsPanel(targetId, { preserveState: true });
}
function _mlogLocalDateStr(offsetDays) {
  const d = new Date(Date.now() + Number(offsetDays || 0) * 86400000);
  const pad = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
function setModelLogsQuickRange(targetId, preset) {
  const st = _MLOG_STATE[targetId] || {};
  if (preset === "today") {
    const t = _mlogLocalDateStr(0);
    st.dateFrom = t; st.dateTo = t;
  } else if (preset === "7d") {
    st.dateFrom = _mlogLocalDateStr(-6); st.dateTo = _mlogLocalDateStr(0);
  } else if (preset === "30d") {
    st.dateFrom = _mlogLocalDateStr(-29); st.dateTo = _mlogLocalDateStr(0);
  } else {
    st.dateFrom = ""; st.dateTo = "";
  }
  st.quickRange = preset;
  st.offset = 0;
  _MLOG_STATE[targetId] = st;
  loadModelLogsPanel(targetId, { preserveState: true });
}
function resetModelLogsFilter(targetId) {
  const st = _MLOG_STATE[targetId] || {};
  if (st.fixedProjectId == null) {
    st.projectId = "";
    st.projectTitle = "";
    if (st.picker) { st.picker.q = ""; st.picker.offset = 0; st.picker.open = false; }
  }
  st.dateFrom = ""; st.dateTo = ""; st.kind = ""; st.status = ""; st.model = "";
  st.runId = ""; st.stageKey = "";
  st.quickRange = "all"; st.offset = 0;
  _MLOG_STATE[targetId] = st;
  loadModelLogsPanel(targetId, { preserveState: true });
}
function drillModelLogsProject(targetId, projectId, projectTitle) {
  const st = _MLOG_STATE[targetId] || {};
  if (st.fixedProjectId != null) return;
  st.projectId = projectId != null ? String(projectId) : "";
  st.projectTitle = projectTitle ? String(projectTitle) : "";
  st.tab = "logs";
  st.offset = 0;
  _MLOG_STATE[targetId] = st;
  loadModelLogsPanel(targetId, { preserveState: true });
}
function switchModelLogsTab(targetId, tabName) {
  const st = _MLOG_STATE[targetId] || {};
  st.tab = tabName || "logs";
  _MLOG_STATE[targetId] = st;
  loadModelLogsPanel(targetId, { preserveState: true, reuseData: true });
}
function _mlogStatusPill(st) {
  const s = String(st || "");
  if (s === "success") return `<span class="pill ok">成功</span>`;
  if (s === "submitted") return `<span class="pill">已提交</span>`;
  if (s === "timeout") return `<span class="pill bad">超时</span>`;
  if (s === "failed") return `<span class="pill bad">失败</span>`;
  return `<span class="pill">${esc(s || "—")}</span>`;
}
function _mlogFmtHms(iso) {
  if (!iso) return "—";
  const s = String(iso);
  const d = new Date(/[zZ]|[+-]\d{2}:\d{2}$/.test(s) ? s : s + "Z");
  if (isNaN(d.getTime())) return s.slice(11, 19);
  const pad = n => String(n).padStart(2, "0");
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}
function _mlogFmtDur(ms) {
  const v = Number(ms || 0);
  if (v < 1000) return v + "ms";
  return (v / 1000).toFixed(2) + "s";
}
function _mlogBriefResult(r) {
  if (r.status === "failed" || r.status === "timeout") {
    return `<span style="color:var(--bad)">${esc((r.error_code ? "[" + r.error_code + "] " : "") + (r.error_message || "调用异常"))}</span>`;
  }
  const rs = r.result_summary || {};
  const parts = [];
  if (r.total_tokens) parts.push(`${fmtTokens(r.total_tokens)} tok`);
  if (r.image_count) parts.push(`${r.image_count} 张图`);
  if (r.video_seconds) parts.push(`${r.video_seconds}s 视频`);
  if (r.audio_chars) parts.push(`${r.audio_chars} 字配音`);
  if (rs.verdict) parts.push(`审片:${rs.verdict}${rs.score != null ? "(" + rs.score + ")" : ""}`);
  if (rs.finish_reason) parts.push(`finish:${rs.finish_reason}`);
  if (rs.text_chars) parts.push(`${rs.text_chars}字输出`);
  if (rs.task_id && r.kind === "video") parts.push(`task:${String(rs.task_id).slice(0, 14)}`);
  if (rs.has_url != null && r.kind === "video") parts.push(rs.has_url ? "已返回URL" : "无URL");
  return parts.length ? esc(parts.join(" · ")) : `<span class="muted">—</span>`;
}
function _mlogQueryParams(targetId, extra) {
  const st = _MLOG_STATE[targetId] || {};
  const q = new URLSearchParams();
  const pid = st.fixedProjectId != null ? st.fixedProjectId : (st.projectId || "");
  if (pid !== "" && pid != null) q.set("project_id", String(pid));
  if (st.dateFrom) q.set("date_from", st.dateFrom);
  if (st.dateTo) q.set("date_to", st.dateTo);
  if (st.kind) q.set("kind", st.kind);
  if (st.status) q.set("status", st.status);
  if (st.model) q.set("model", st.model);
  if (st.runId) q.set("run_id", String(st.runId));
  if (st.stageKey) q.set("stage_key", String(st.stageKey));
  if (extra) Object.entries(extra).forEach(([k, v]) => { if (v != null && v !== "") q.set(k, String(v)); });
  return q.toString();
}
function _syncModelLogsFilterInputs(targetId) {
  const box = document.getElementById(targetId);
  if (!box) return;
  const st = _MLOG_STATE[targetId] || {};
  const g = (s) => { const el = box.querySelector(s); return el ? el.value.trim() : ""; };
  if (st.fixedProjectId == null && box.querySelector("[data-mlf='project_id']")) st.projectId = g("[data-mlf='project_id']");
  if (box.querySelector("[data-mlf='date_from']")) st.dateFrom = g("[data-mlf='date_from']");
  if (box.querySelector("[data-mlf='date_to']")) st.dateTo = g("[data-mlf='date_to']");
  if (box.querySelector("[data-mlf='kind']")) st.kind = g("[data-mlf='kind']");
  if (box.querySelector("[data-mlf='status']")) st.status = g("[data-mlf='status']");
  if (box.querySelector("[data-mlf='model']")) st.model = g("[data-mlf='model']");
  _MLOG_STATE[targetId] = st;
}
function applyModelLogsFilter(targetId) {
  _syncModelLogsFilterInputs(targetId);
  const st = _MLOG_STATE[targetId] || {};
  st.offset = 0;
  _MLOG_STATE[targetId] = st;
  loadModelLogsPanel(targetId, { preserveState: true });
}
function pageModelLogs(targetId, nextOffset) {
  const st = _MLOG_STATE[targetId] || {};
  st.offset = Math.max(0, Number(nextOffset || 0));
  _MLOG_STATE[targetId] = st;
  loadModelLogsPanel(targetId, { preserveState: true });
}
async function exportModelLogsCsv(targetId) {
  try {
    _syncModelLogsFilterInputs(targetId);
    const qs = _mlogQueryParams(targetId);
    const url = "/api/model-logs/export" + (qs ? "?" + qs : "");
    const headers = hasToken() ? { Authorization: "Bearer " + localStorage.getItem(TK) } : {};
    const r = await fetch(url, { headers });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const blob = await r.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    const st = _MLOG_STATE[targetId] || {};
    const pid = st.fixedProjectId != null ? st.fixedProjectId : st.projectId;
    a.download = `model_call_logs${pid ? "_p" + pid : ""}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    toast("已导出模型调用日志 CSV");
  } catch (e) { toast("导出失败：" + e.message); }
}
async function loadModelLogsPanel(targetId, opts) {
  opts = opts || {};
  const box = document.getElementById(targetId);
  if (!box) return;
  if (!opts.preserveState) {
    const prevSeq = (_MLOG_STATE[targetId] && _MLOG_STATE[targetId].reqSeq) || 0;
    const initItems = Array.isArray(opts.projects) ? opts.projects.slice(0, 10) : [];
    const initTotal = opts.projectsTotal != null ? Number(opts.projectsTotal) : initItems.length;
    _MLOG_STATE[targetId] = {
      standalone: !!opts.standalone,
      fixedProjectId: opts.projectId != null ? opts.projectId : null,
      projectId: opts.projectId != null ? String(opts.projectId) : String(opts.initialProjectId || ""),
      projectTitle: String(opts.initialProjectTitle || ""),
      picker: {
        open: false, q: "", offset: 0, limit: 10,
        items: initItems, total: initTotal,
        loading: false, loadedOnce: initItems.length > 0, reqSeq: 0, timer: null,
      },
      dateFrom: "", dateTo: "", kind: "", status: "", model: "",
      runId: String(opts.initialRunId || ""),
      stageKey: String(opts.initialStageKey || ""),
      quickRange: "all", tab: "logs",
      offset: 0, limit: Number(opts.limit || 30),
      reqSeq: prevSeq,
      lastAn: null, lastLs: null,
    };
  }
  const st = _MLOG_STATE[targetId];
  let an = st.lastAn, ls = st.lastLs;
  if (!(opts.reuseData && an && ls)) {
    st.reqSeq = (st.reqSeq || 0) + 1;
    const mySeq = st.reqSeq;
    const qsAn = _mlogQueryParams(targetId);
    const qsLs = _mlogQueryParams(targetId, { limit: st.limit || 30, offset: st.offset || 0 });
    const anUrl = "/api/model-logs/analytics" + (qsAn ? "?" + qsAn : "");
    const lsUrl = "/api/model-logs" + (qsLs ? "?" + qsLs : "");
    try {
      _apiCache.delete(anUrl);
      _apiCache.delete(lsUrl);
      [an, ls] = await Promise.all([api(anUrl), api(lsUrl)]);
    } catch (e) {
      if ((_MLOG_STATE[targetId] || {}).reqSeq !== mySeq) return;
      box.innerHTML = `<div class="muted" style="font-size:var(--fs-sm)">调用日志加载失败：${esc(e.message)}</div>`;
      return;
    }
    if ((_MLOG_STATE[targetId] || {}).reqSeq !== mySeq) return;
    st.lastAn = an;
    st.lastLs = ls;
  }
  const ov = (an && an.overview) || {};
  const byDate = (an && an.by_date) || [];
  const byModel = (an && an.by_model) || [];
  const byAction = (an && an.by_action) || [];
  const byProject = (an && an.by_project) || [];
  const errs = (an && an.recent_errors) || [];
  const items = (ls && ls.items) || [];
  const total = Number((ls && ls.total) || 0);
  const off = Number(st.offset || 0);
  const lim = Number(st.limit || 30);
  const isGlobal = st.fixedProjectId == null;
  const isStandalone = !!st.standalone;

  const projectPickerHtml = !isGlobal ? "" : `<div data-mlog-picker style="position:relative;display:inline-flex;align-items:center">
    <button type="button" onclick="toggleModelLogsProjectPicker('${esc(targetId)}', event)" style="display:inline-flex;align-items:center;justify-content:space-between;gap:8px;min-width:206px;max-width:260px;height:33px;padding:5px 10px;background:var(--surface);border:1px solid ${st.projectId ? "var(--accent-line)" : "var(--line-strong)"};border-radius:var(--radius);color:${st.projectId ? "var(--accent)" : "var(--ink)"};font-size:var(--fs-sm);cursor:pointer;text-align:left">
      <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1">${esc(_mlogProjectDisplayLabel(st))}</span>
      ${st.projectId ? `<span title="清除项目筛选" onclick="event.stopPropagation();selectModelLogsProject('${esc(targetId)}','','')" style="color:var(--dim);padding:0 2px;font-size:var(--fs-sm)">×</span>` : ""}
      <span class="muted" style="font-size:var(--fs-micro);flex-shrink:0">▾</span>
    </button>
    <div data-mlog-picker-pop style="display:none;position:absolute;top:calc(100% + 4px);left:0;z-index:60;width:316px;background:var(--surface);border:1px solid var(--line-strong);border-radius:var(--radius-md);box-shadow:var(--shadow-lg);padding:8px">
      <input data-mlog-picker-q type="text" placeholder="搜索项目名称或输入 ID…" value="${esc((st.picker && st.picker.q) || "")}" oninput="onModelLogsProjectSearch('${esc(targetId)}', this.value)" style="width:100%;padding:6px 10px;font-size:var(--fs-sm);margin-bottom:6px">
      <div data-mlog-picker-list style="max-height:300px;overflow-y:auto;display:flex;flex-direction:column;gap:2px"></div>
      <div data-mlog-picker-foot style="display:flex;align-items:center;justify-content:space-between;border-top:1px solid var(--line);margin-top:6px;padding-top:6px"></div>
    </div>
  </div>`;

  const quickRangeBar = isStandalone ? `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:10px">
    <span class="muted" style="font-size:var(--fs-meta);margin-right:2px">快捷时间：</span>
    ${[["all","全部"],["today","今天"],["7d","近 7 天"],["30d","近 30 天"]].map(([k, lbl]) =>
      `<button type="button" class="btn ${st.quickRange === k ? "acc" : "ghost"} sm" onclick="setModelLogsQuickRange('${esc(targetId)}','${k}')">${lbl}</button>`
    ).join("")}
    ${st.projectId ? `<span class="pill ok" style="margin-left:8px">当前已筛选项目 #${esc(st.projectId)}</span>` : ""}
    ${(st.projectId || st.dateFrom || st.dateTo || st.kind || st.status || st.model)
      ? `<button type="button" class="btn ghost sm" style="margin-left:auto" onclick="resetModelLogsFilter('${esc(targetId)}')">重置筛选</button>` : ""}
  </div>` : "";

  const filterBar = `<div class="card" style="padding:${isStandalone ? "14px 16px" : "12px 14px"};margin-bottom:${isStandalone ? "16px" : "12px"}">
    ${quickRangeBar}
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
      ${projectPickerHtml}
      <input data-mlf="date_from" type="date" value="${esc(st.dateFrom)}" title="开始日期" style="width:138px;padding:5px 8px;font-size:var(--fs-sm)">
      <span class="muted" style="font-size:var(--fs-meta)">至</span>
      <input data-mlf="date_to" type="date" value="${esc(st.dateTo)}" title="结束日期" style="width:138px;padding:5px 8px;font-size:var(--fs-sm)">
      <select data-mlf="kind" style="width:116px;padding:5px 8px;font-size:var(--fs-sm)">
        <option value="">全部类型</option>
        ${["text","vlm","image","video","tts","music","lipsync"].map(k => `<option value="${k}" ${st.kind === k ? "selected" : ""}>${k}</option>`).join("")}
      </select>
      <select data-mlf="status" style="width:108px;padding:5px 8px;font-size:var(--fs-sm)">
        <option value="">全部结果</option>
        ${[["success","成功"],["submitted","已提交"],["failed","失败"],["timeout","超时"]].map(([k, lbl]) => `<option value="${k}" ${st.status === k ? "selected" : ""}>${lbl}</option>`).join("")}
      </select>
      <input data-mlf="model" type="text" placeholder="按模型名筛选…" value="${esc(st.model)}" style="width:170px;padding:5px 8px;font-size:var(--fs-sm)">
      <button class="btn sm" onclick="applyModelLogsFilter('${esc(targetId)}')">查询分析</button>
      ${!isStandalone ? `<button class="btn ghost sm" style="margin-left:auto" onclick="exportModelLogsCsv('${esc(targetId)}')">导出 CSV</button>` : ""}
    </div>
  </div>`;

  const ovStrip = `<div class="stats" style="margin-bottom:${isStandalone ? "18px" : "12px"}">
    <div class="stat"><div class="k">${ov.total_calls || 0}</div><div class="l">总调用次数（成功 ${ov.success_calls || 0} · 提交 ${ov.submitted_calls || 0} · 异常 ${ov.error_calls || 0}）</div></div>
    <div class="stat"><div class="k">${ov.success_rate_pct != null ? ov.success_rate_pct : 0}%</div><div class="l">接口成功率（失败 ${ov.failed_calls || 0} · 超时 ${ov.timeout_calls || 0}）</div></div>
    <div class="stat"><div class="k">${_mlogFmtDur(ov.avg_duration_ms || 0)}</div><div class="l">平均耗时（P95 ${_mlogFmtDur(ov.p95_duration_ms || 0)} · 最长 ${_mlogFmtDur(ov.max_duration_ms || 0)}）</div></div>
    <div class="stat"><div class="k">${fmtTokens(ov.total_tokens || 0)}</div><div class="l">Token（缓命中 ${ov.cache_hit_rate_pct || 0}%）· ${ov.image_count || 0} 图 · ${ov.video_seconds || 0}s 视频${ov.audio_chars ? ` · ${ov.audio_chars} 字配音` : ""}</div></div>
  </div>`;

  const modelTable = byModel.length ? `<div class="table-scroll"><table>
      <thead><tr><th>模型</th><th>厂商 / 类型</th><th>调用数</th><th>成功率</th><th>平均 / 最长耗时</th><th>Token / 媒体产出</th></tr></thead><tbody>
      ${byModel.map(m => `<tr>
        <td><code>${esc(m.model)}</code></td>
        <td><span class="pill" style="font-size:var(--fs-micro)">${esc(m.vendor)}</span> <span class="pill" style="font-size:var(--fs-micro)">${esc(m.kind)}</span></td>
        <td class="num">${m.calls}${m.error_calls ? ` <span style="color:var(--bad)">(${m.error_calls}错)</span>` : ""}</td>
        <td class="num">${m.success_rate_pct}%</td>
        <td class="num">${_mlogFmtDur(m.avg_duration_ms)} / ${_mlogFmtDur(m.max_duration_ms)}</td>
        <td>${m.total_tokens ? fmtTokens(m.total_tokens) + " tok " : ""}${m.image_count ? m.image_count + " 张 " : ""}${m.video_seconds ? m.video_seconds + "s " : ""}${m.audio_chars ? m.audio_chars + " 字" : ""}${(!m.total_tokens && !m.image_count && !m.video_seconds && !m.audio_chars) ? "—" : ""}</td>
      </tr>`).join("")}
      </tbody></table></div>` : `<div class="muted" style="font-size:var(--fs-sm);padding:12px 0">暂无按模型维度的调用记录。</div>`;

  const dateTable = byDate.length ? `<div class="table-scroll"><table>
      <thead><tr><th>日期</th><th>调用次数</th><th>成功率</th><th>异常数</th><th>平均耗时</th><th>Token / 媒体</th></tr></thead><tbody>
      ${byDate.map(d => `<tr>
        <td><b>${esc(d.call_date)}</b></td><td class="num">${d.calls}</td><td class="num">${d.success_rate_pct}%</td>
        <td class="num" style="${d.error_calls ? "color:var(--bad)" : ""}">${d.error_calls}</td>
        <td class="num">${_mlogFmtDur(d.avg_duration_ms)}</td>
        <td>${d.total_tokens ? fmtTokens(d.total_tokens) + " tok " : ""}${d.image_count ? d.image_count + " 张 " : ""}${d.video_seconds ? d.video_seconds + "s " : ""}${d.audio_chars ? d.audio_chars + " 字" : ""}${(!d.total_tokens && !d.image_count && !d.video_seconds && !d.audio_chars) ? "—" : ""}</td>
      </tr>`).join("")}
      </tbody></table></div>` : `<div class="muted" style="font-size:var(--fs-sm);padding:12px 0">暂无按日期维度的调用记录。</div>`;

  const actionTable = byAction.length ? `<div class="table-scroll"><table>
      <thead><tr><th>业务环节</th><th>类型</th><th>调用次数</th><th>异常数</th><th>平均 / 最长耗时</th><th>产出 / Token</th></tr></thead><tbody>
      ${byAction.map(a => `<tr>
        <td><code>${esc(a.action)}</code></td><td><span class="pill" style="font-size:var(--fs-micro)">${esc(a.kind)}</span></td>
        <td class="num">${a.calls}</td><td class="num" style="${a.error_calls ? "color:var(--bad)" : ""}">${a.error_calls}</td>
        <td class="num">${_mlogFmtDur(a.avg_duration_ms)} / ${_mlogFmtDur(a.max_duration_ms)}</td>
        <td>${a.total_tokens ? fmtTokens(a.total_tokens) + " tok " : ""}${a.image_count ? a.image_count + " 张 " : ""}${a.video_seconds ? a.video_seconds + "s" : ""}${(!a.total_tokens && !a.image_count && !a.video_seconds) ? "—" : ""}</td>
      </tr>`).join("")}
      </tbody></table></div>` : `<div class="muted" style="font-size:var(--fs-sm);padding:12px 0">暂无按业务环节的调用记录。</div>`;

  const projectTable = byProject.length ? `<div class="table-scroll"><table>
      <thead><tr><th>项目 ID</th><th>项目名称</th><th>调用次数</th><th>成功率</th><th>累计耗时</th><th>Token / 媒体</th><th>最近调用</th>${isStandalone ? "<th>操作</th>" : ""}</tr></thead><tbody>
      ${byProject.map(p => `<tr>
        <td class="num">${p.project_id != null ? "#" + p.project_id : "—"}</td>
        <td><b>${esc(p.project_title)}</b></td>
        <td class="num">${p.calls}${p.error_calls ? ` <span style="color:var(--bad)">(${p.error_calls}错)</span>` : ""}</td>
        <td class="num">${p.success_rate_pct}%</td>
        <td class="num">${_mlogFmtDur(p.total_duration_ms)}</td>
        <td>${p.total_tokens ? fmtTokens(p.total_tokens) + " tok " : ""}${p.image_count ? p.image_count + " 张 " : ""}${p.video_seconds ? p.video_seconds + "s " : ""}${p.audio_chars ? p.audio_chars + " 字" : ""}${(!p.total_tokens && !p.image_count && !p.video_seconds && !p.audio_chars) ? "—" : ""}</td>
        <td class="muted">${fmtTime(p.last_call_at)}</td>
        ${isStandalone ? `<td>${p.project_id != null ? `<button class="btn ghost sm" onclick="drillModelLogsProject('${esc(targetId)}', ${p.project_id}, ${esc(JSON.stringify(p.project_title || ""))})">只看此项目</button>` : `<span class="muted" style="font-size:var(--fs-micro)">全局</span>`}</td>` : ""}
      </tr>`).join("")}
      </tbody></table></div>` : `<div class="muted" style="font-size:var(--fs-sm);padding:12px 0">暂无按项目维度的调用记录。</div>`;

  const errsTable = errs.length ? `<div class="table-scroll"><table>
      <thead><tr><th>日期 / 时间</th>${isGlobal ? "<th>项目</th>" : ""}<th>模型 / 环节</th><th>状态</th><th>错误码与摘要</th></tr></thead><tbody>
      ${errs.map(e => `<tr>
        <td class="muted" style="white-space:nowrap">${esc(e.call_date)} ${_mlogFmtHms(e.started_at)}</td>
        ${isGlobal ? `<td class="num">${e.project_id != null ? "#" + e.project_id : "—"}</td>` : ""}
        <td><code>${esc(e.model)}</code><div class="muted" style="font-size:var(--fs-micro)">${esc(e.action)} · ${_mlogFmtDur(e.duration_ms)}</div></td>
        <td>${_mlogStatusPill(e.status)}${e.http_status ? ` <span class="muted" style="font-size:var(--fs-micro)">${e.http_status}</span>` : ""}</td>
        <td style="color:var(--bad);font-size:var(--fs-sm)">${esc((e.error_code ? "[" + e.error_code + "] " : "") + (e.error_message || ""))}</td>
      </tr>`).join("")}
      </tbody></table></div>` : `<div class="muted" style="font-size:var(--fs-sm);padding:12px 0">当前筛选条件下无失败或超时记录。</div>`;

  const logsTable = items.length ? `<div class="table-scroll"><table>
      <thead><tr><th>日期 / 起止时间</th><th>耗时</th>${isGlobal ? "<th>项目</th>" : ""}<th>环节 / 类型</th><th>模型 / 厂商</th><th>结果</th><th>关键信息摘要</th></tr></thead><tbody>
      ${items.map(r => `<tr>
        <td class="muted" style="white-space:nowrap"><b>${esc(r.call_date)}</b><div style="font-size:var(--fs-micro)">${_mlogFmtHms(r.started_at)} → ${_mlogFmtHms(r.ended_at)}</div></td>
        <td class="num" style="white-space:nowrap">${_mlogFmtDur(r.duration_ms)}</td>
        ${isGlobal ? `<td style="white-space:nowrap">${r.project_id != null
          ? `<button type="button" class="linkbtn" style="font-size:var(--fs-sm)" onclick="drillModelLogsProject('${esc(targetId)}', ${r.project_id}, ${esc(JSON.stringify(r.project_title || ""))})">#${r.project_id}</button><div class="muted" style="font-size:var(--fs-micro);max-width:120px;overflow:hidden;text-overflow:ellipsis">${esc(r.project_title || "")}</div>`
          : `<span class="muted">—</span>`}</td>` : ""}
        <td><code>${esc(r.action || r.operation)}</code><div class="muted" style="font-size:var(--fs-micro)">${esc(r.kind)}/${esc(r.operation)}${r.episode_id ? " · E" + r.episode_id : ""}${r.shot_id ? " · S" + r.shot_id : ""}</div></td>
        <td><code>${esc(r.model)}</code><div class="muted" style="font-size:var(--fs-micro)">${esc(r.vendor)}</div></td>
        <td>${_mlogStatusPill(r.status)}</td>
        <td style="font-size:var(--fs-sm);max-width:${isStandalone ? "420px" : "340px"}">
          <div>${_mlogBriefResult(r)}</div>
          <details style="margin-top:4px"><summary class="muted" style="font-size:var(--fs-micro);cursor:pointer">查看结构化摘要 JSON</summary>
            <pre style="margin:4px 0 0;padding:6px 8px;background:var(--surface-2);border-radius:var(--radius);font-size:var(--fs-micro);white-space:pre-wrap;word-break:break-all;max-height:180px;overflow:auto">${esc(JSON.stringify({ request: r.request_summary || {}, result: r.result_summary || {} }, null, 2))}</pre>
          </details>
        </td>
      </tr>`).join("")}
      </tbody></table></div>
      <div style="display:flex;gap:8px;align-items:center;justify-content:space-between;margin-top:10px">
        <span class="muted" style="font-size:var(--fs-meta)">共 ${total} 条记录 · 当前显示第 ${off + 1}–${off + items.length} 条</span>
        <div style="display:flex;gap:8px">
          ${off > 0 ? `<button class="btn ghost sm" onclick="pageModelLogs('${esc(targetId)}', ${Math.max(0, off - lim)})">上一页</button>` : ""}
          ${off + items.length < total ? `<button class="btn ghost sm" onclick="pageModelLogs('${esc(targetId)}', ${off + lim})">下一页</button>` : ""}
        </div>
      </div>` : `<div class="muted" style="font-size:var(--fs-sm);padding:16px 0">暂无符合条件的大模型调用日志（触发真实文本 / 视觉审片 / 出图 / 视频 / 配音接口后将自动落库）。</div>`;

  if (isStandalone) {
    const curTab = st.tab || "logs";
    const tabs = [
      ["logs", `调用明细 (${total})`],
      ["projects", `按项目 (${byProject.length})`],
      ["models", `按模型 (${byModel.length})`],
      ["dates", `按日期 (${byDate.length})`],
      ["actions", `按环节 (${byAction.length})`],
      ["errors", `异常排查 (${errs.length})`],
    ];
    const tabBar = `<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;margin-bottom:14px">
      <div class="seg">${tabs.map(([k, lbl]) =>
        `<button type="button" class="seg-item ${curTab === k ? "on" : ""}" onclick="switchModelLogsTab('${esc(targetId)}','${k}')">${lbl}</button>`
      ).join("")}</div>
      ${ov.last_call_at ? `<span class="muted" style="font-size:var(--fs-meta)">最近一次调用：${fmtTime(ov.last_call_at)}</span>` : ""}
    </div>`;
    let tabBody = logsTable;
    if (curTab === "projects") tabBody = projectTable;
    else if (curTab === "models") tabBody = modelTable;
    else if (curTab === "dates") tabBody = dateTable;
    else if (curTab === "actions") tabBody = actionTable;
    else if (curTab === "errors") tabBody = errsTable;
    box.innerHTML = `${filterBar}${ovStrip}${tabBar}<div class="card" style="padding:16px 18px">${tabBody}</div>`;
    return;
  }

  const byModelHtml = byModel.length ? `<details class="meta-fold" open style="margin-bottom:10px">
    <summary><b>按模型 / 厂商维度分析</b><span>${byModel.length} 个模型</span><span style="margin-left:auto">展开/收起 ▾</span></summary>
    <div style="margin-top:8px">${modelTable}</div></details>` : "";

  const byDateHtml = byDate.length ? `<details class="meta-fold" style="margin-bottom:10px">
    <summary><b>按日期趋势分析</b><span>${byDate.length} 天</span><span style="margin-left:auto">展开 ▾</span></summary>
    <div style="margin-top:8px">${dateTable}</div></details>` : "";

  const byActionHtml = byAction.length ? `<details class="meta-fold" style="margin-bottom:10px">
    <summary><b>按业务环节分析</b><span>${byAction.length} 个环节</span><span style="margin-left:auto">展开 ▾</span></summary>
    <div style="margin-top:8px">${actionTable}</div></details>` : "";

  const byProjectHtml = (isGlobal && byProject.length) ? `<details class="meta-fold" open style="margin-bottom:10px">
    <summary><b>按项目分布分析</b><span>${byProject.length} 个项目</span><span style="margin-left:auto">展开/收起 ▾</span></summary>
    <div style="margin-top:8px">${projectTable}</div></details>` : "";

  const errsHtml = errs.length ? `<details class="meta-fold" style="margin-bottom:10px">
    <summary><b style="color:var(--bad)">最近失败与超时记录</b><span>${errs.length} 条</span><span style="margin-left:auto">展开 ▾</span></summary>
    <div style="margin-top:8px">${errsTable}</div></details>` : "";

  const listHtml = `<details class="meta-fold" ${items.length ? "open" : ""}>
    <summary><b>调用日志明细</b><span>共 ${total} 条（当前 ${items.length ? (off + 1) + "-" + (off + items.length) : 0}）</span><span style="margin-left:auto">展开/收起 ▾</span></summary>
    <div style="margin-top:8px">${logsTable}</div>
  </details>`;

  box.innerHTML = `${filterBar}${ovStrip}${byProjectHtml}${byModelHtml}${byDateHtml}${byActionHtml}${errsHtml}${listHtml}`;
}

/* 母版 QC 逐项（M11.5/M11.6） */
async function renderQC() {
  const box = $("#qcview"); if (!box) return;
  let d; try { d = await api("/api/dramas/" + CUR.id + "/qc-report"); }
  catch (e) { box.innerHTML = `<div class="muted">${esc(e.message)}</div>`; return; }
  const nv = d.summary.not_verified || 0;
  const vCls = v => v === "pass" ? "ok" : (v === "not_verified" ? "" : "bad");
  const vTxt = v => v === "pass" ? "通过" : (v === "not_verified" ? "未测" : "失败");
  box.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
      <div class="muted">影视 QC 清单 · ${d.media_probed ? "ffprobe + ebur128 真实实测" : "DB 覆盖检查（尚无实测成片）"}${d.episode ? " · 第 " + d.episode + " 集" : ""}</div>
      <div><span class="pill ${d.summary.failed ? "bad" : (nv ? "" : "ok")}">${d.summary.passed} 通过${d.summary.failed ? " · " + d.summary.failed + " 失败" : ""}${nv ? " · " + nv + " 未测" : ""}</span>
        <button class="btn sm" style="margin-left:8px" onclick="downloadQC()">${ico("download")} 下载报告</button></div></div>
    <div class="card" style="padding:0"><table>
      <thead><tr><th>检查项</th><th>阈值</th><th>实测</th><th>判定</th></tr></thead><tbody>
      ${d.items.map(it => `<tr><td>${esc(it.item)}</td><td class="muted">${esc(it.threshold)}</td>
        <td>${esc(it.measured)}</td>
        <td><span class="pill ${vCls(it.verdict)}">${vTxt(it.verdict)}</span></td></tr>`).join("")}
      </tbody></table></div>
    <div style="margin-top:12px"><span class="pill ${d.summary.failed ? "bad" : (nv ? "" : "ok")}">结论：${esc(d.conclusion)}</span></div>`;
}

/* 连续性表（M6.4 剧本监督） */
async function renderContinuity() {
  const box = $("#contview"); if (!box) return;
  let d; try { d = await api("/api/dramas/" + CUR.id + "/continuity"); } catch (e) { return; }
  if (!d.rows.length) return;
  box.innerHTML = `<h2 style="font-size:var(--fs-table);margin-top:20px">连续性表 <span class="hint">${esc(d.axes)}</span></h2>
    <div style="display:flex;gap:10px;margin-bottom:10px">
      <span class="pill">${d.shots} 镜</span>
      <span class="pill ${d.violations.length ? "bad" : "ok"}">${d.violations.length ? d.violations.length + " 处违规" : "无违规"}</span></div>
    <div class="card" style="padding:0;max-height:340px;overflow:auto"><table>
      <thead><tr><th>镜</th><th>场</th><th>入</th><th>出</th><th>视线</th><th>时</th></tr></thead><tbody>
      ${d.rows.slice(0, 60).map(r => `<tr><td>${r.shot_no}</td><td>${r.scene_no}</td>
        <td>${esc(r.entry_side || "")}</td><td>${esc(r.exit_side || "")}</td>
        <td>${esc(r.eyeline || "")}</td><td>${esc(r.day_night || "")}</td></tr>`).join("")}
      </tbody></table></div>
    ${d.violations.length ? `<div style="color:var(--bad);margin-top:10px;font-size:var(--fs-sm)">${d.violations.slice(0,10).map(v => `镜 ${v.shot_no} · ${esc(v.msg)}`).join("<br>")}</div>` : ""}`;
}

/* 角色工作台（M3：锚点三视图 + 音色 + 定妆门禁） */
const VIEWNAME = { front: "正面", side: "侧面", back: "背面", "3_4": "3/4 侧", full_body: "全身", expression: "表情" };
async function renderCast() {
  const box = $("#castview"); if (!box) return;
  const chars = await api("/api/dramas/" + CUR.id + "/characters");
  const sm = (CUR && CUR.source_meta) || {};
  const vc = sm.visual_constitution || {};
  const curStyle = vc.style_key || "";
  const locs = Array.isArray(sm.locations) ? sm.locations : [];
  const props = Array.isArray(sm.props) ? sm.props : [];
  const styleOpts = [
    ["guoman_3d", "东方现代国漫 3D 电影风（推荐 · 零撞脸）"],
    ["anime_cyber", "暗黑赛博二次元电影风"],
    ["east_asian_original", "东方现代写实 · 原创素人面孔"],
    ["stylized_25d", "2.5D 厚涂插画电影风"],
  ];
  const constitutionCard = `<div class="card" style="margin-bottom:16px;padding:14px 16px;border-color:${curStyle ? "var(--ok)" : "var(--accent)"}">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
      <div>
        <b style="font-size:var(--fs-table)">全剧视觉宪法（Show Bible 画风母锁）</b>
        <div class="muted" style="font-size:var(--fs-meta);margin-top:2px">一旦锁定，全剧角色定妆、场景定景、分镜关键帧与风控重生强制统一画风，彻底杜绝写实与 3D 混剪。</div>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        <select id="vc_style_sel" style="width:auto;min-width:240px">
          ${styleOpts.map(([k, l]) => `<option value="${k}" ${curStyle === k ? "selected" : ""}>${esc(l)}</option>`).join("")}
        </select>
        <button class="btn sm" onclick="lockVisualConstitution()">${curStyle ? "更新并锁定画风" : "锁定全剧画风"}</button>
      </div>
    </div>
  </div>`;
  const locCard = locs.length
    ? `<div class="card" style="margin-bottom:16px;padding:14px 16px">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px">
          <div>
            <b style="font-size:var(--fs-table)">核心场景定景锚点（Location Anchors · ${locs.filter(l => isMediaUrl(l.image_key)).length}/${locs.length} 已定景）</b>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:2px">同场所有镜头共用同一张场景定景图，彻底防止相邻镜头切换时房间装修与光影乱跳。</div>
          </div>
          <button class="btn sm" id="btn_loc_gen" onclick="genLocationAnchors()">${ico("sparkle")} 一键生成未定景场景基准图</button>
        </div>
        <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(220px,1fr))">
          ${locs.map(l => {
            const lid = String(l.location_id || "");
            const hasLocImg = isMediaUrl(l.image_key);
            return `<div class="asset">
            <div class="thumb" style="aspect-ratio:9/16;max-height:220px">${hasLocImg ? `<img src="${esc(l.image_key)}" alt="${esc(l.name)}" style="width:100%;height:100%;object-fit:cover">` : ico("frame")}
              <span class="tag">${esc(lid)} · ${esc(l.time_of_day || "")}/${esc(l.weather || "")}${l.verified_hash ? " · ✓已认证" : ""}</span></div>
            <div class="body"><h4 style="font-size:13px">${esc(l.name)}</h4>
              <div class="muted" style="font-size:11px;margin-top:4px">${esc((l.visual_anchor || l.lighting || "").slice(0, 56))}</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
                <button class="btn ghost sm" id="loc_redraw_${esc(lid)}" data-ep-write-lock="1" onclick="redrawSingleLocation('${esc(lid)}', this.dataset.name)" data-name="${esc(l.name || lid)}">重绘此景</button>
                <button class="btn ghost sm" onclick="pickUploadAssetRef('location','${esc(lid)}')">上传参考图</button>
              </div>
            </div></div>`;
          }).join("")}
        </div>
      </div>`
    : "";
  const propReadyCount = props.filter(pr => isMediaUrl(pr.image_key)).length;
  const propCard = `<div class="card" style="margin-bottom:16px;padding:14px 16px">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px">
        <div>
          <b style="font-size:var(--fs-table)">核心道具与活体资产锚点（PROP_01.. · ${propReadyCount}/${props.length} 已锁图）</b>
          <div class="muted" style="font-size:var(--fs-meta);margin-top:2px">核心大道具/活体生物（如锦鲤、玉佩、法器等）先锁死母图，全剧跨镜头大小与外形 100% 稳定。</div>
        </div>
        <button class="btn sm" id="btn_prop_gen" data-ep-write-lock="1" onclick="genPropAnchors()">${ico("sparkle")} ${props.length ? "一键生成/补全道具母图" : "抽取并生成道具母图"}</button>
      </div>
      ${props.length ? `<div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(220px,1fr))">
        ${props.map(pr => {
          const pid = String(pr.prop_id || "");
          const hasPImg = isMediaUrl(pr.image_key);
          return `<div class="asset">
            <div class="thumb" style="aspect-ratio:1/1;max-height:200px">${hasPImg ? `<img src="${esc(pr.image_key)}" alt="${esc(pr.name)}" style="width:100%;height:100%;object-fit:cover">` : ico("sparkle")}
              <span class="tag">${esc(pid)} · ${hasPImg ? "已锁母图" : "待生成"}</span></div>
            <div class="body"><h4 style="font-size:13px">${esc(pr.name || pid)}</h4>
              <div class="muted" style="font-size:11px;margin-top:4px">${esc((pr.visual_anchor || pr.scale_anchor || "").slice(0, 56))}</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
                <button class="btn ghost sm" onclick="pickUploadAssetRef('prop','${esc(pid)}')">上传参考图</button>
              </div>
            </div></div>`;
        }).join("")}
      </div>` : `<div class="muted" style="font-size:var(--fs-sm)">尚未提取核心道具/活体资产；点击右上角按钮即可从剧本提取并生成母图，或直接生成后上传精修参考图。</div>`}
    </div>`;
  if (!chars.length) {
    box.innerHTML = constitutionCard + locCard + propCard + `<div class="card" style="padding:16px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
      <div class="muted">尚无角色圣经，运行流水线后将自动从原著抽取角色与音色。</div>
      <button class="btn sm" data-ep-write-lock="1" onclick="startEpisodeAutoProduce(${CUR.id},${CUR_EP},true,false)">${ico("play")} 启动 Gate 1 锁资产与角色</button>
    </div>`;
    return;
  }
  const pendingChars = chars.filter(c => !isMediaUrl(c.portrait_url));
  const lockedCount = chars.length - pendingChars.length;
  const voicedCount = chars.filter(c => isMediaUrl(c.voice_sample_url)).length;
  const locReadyCount = locs.filter(l => isMediaUrl(l.image_key)).length;
  const gate1Ready = lockedCount === chars.length && (!locs.length || locReadyCount === locs.length) && (!props.length || propReadyCount === props.length);
  box.innerHTML = `
    ${constitutionCard}
    ${locCard}
    ${propCard}
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px">
      <div class="muted">已定妆 <b>${lockedCount}/${chars.length}</b> 人 · 默认生成单人净版定妆基准图（无九宫格污染），锁定后自动参与同场视觉接力。</div>
      ${pendingChars.length ? `<button class="btn sm" id="btn_cast_batch" data-ep-write-lock="1" onclick="genAllPendingPortraits()">${ico("sparkle")} 一键并发生成剩余 ${pendingChars.length} 名角色净版定妆照</button>` : `<span class="pill ok">✓ 全部角色已锁定定妆照</span>`}
    </div>
    ${chars.map(c => {
      const bib = c.bible || {}, per = bib.persona || {}, vis = bib.visual || {};
      const hasImg = isMediaUrl(c.portrait_url);
      const isPlaceholder = (c.name === "主角" || c.name === "配角") && chars.length > 1;
      return `<div class="card" style="margin-bottom:16px">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px">
          <div><b style="font-size:var(--fs-h2)">${ico("face")} ${esc(c.name)}</b>
            <span class="pill ${hasImg ? "ok" : ""}" style="margin-left:8px">${hasImg ? "已锁定真实定妆照" : esc(c.status)}</span>
            ${isPlaceholder ? `<span class="pill gold" style="margin-left:6px;font-size:11px">占位角 · 可清理</span>` : ""}
            <span class="muted" style="font-size:var(--fs-sm);margin-left:8px">音色：${esc(c.voice_key || "longanlingxin")}</span></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="btn ghost sm" id="cvsamp_${c.id}" onclick="genCharVoiceSample(${c.id}, this.dataset.name)" data-name="${esc(c.name)}">🎙 3 秒声线试听</button>
            <button class="btn ghost sm" onclick="editCharBible(${c.id})">编辑角色圣经</button>
            <button class="btn ghost sm" onclick="pickUploadAssetRef('character','${c.id}')">上传参考图</button>
            <button class="btn sm" id="cport_${c.id}" onclick="genCharPortrait(${c.id}, this.dataset.name)" data-name="${esc(c.name)}">${ico("sparkle")} 生成真实定妆照</button>
            <button class="btn ghost sm" onclick="deleteCharacter(${c.id}, this.dataset.name)" data-name="${esc(c.name)}">删除</button>
          </div>
        </div>
        ${isMediaUrl(c.voice_sample_url) ? `<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px;padding:8px 10px;border:1px solid var(--line);border-radius:var(--radius)">
          <span class="pill ok">Gate 1 声线试音</span>
          <audio controls preload="none" src="${esc(c.voice_sample_url)}" style="height:28px;max-width:240px"></audio>
          <span class="muted" style="font-size:var(--fs-sm)">试音台词：「${esc(c.voice_sample_text || "")}」</span>
        </div>` : ""}
        <div style="display:grid;grid-template-columns:180px 1fr;gap:16px;align-items:start">
          <div class="asset"><div class="thumb" style="aspect-ratio:3/4">${hasImg ? `<img src="${esc(c.portrait_url)}" alt="${esc(c.name)}" style="width:100%;height:100%;object-fit:cover">` : ico("face")}<span class="tag">${hasImg ? "定妆基准图" : "待生成"}</span></div>
            ${hasImg ? `<div class="body" style="padding:8px"><a class="btn ghost sm" href="${esc(c.portrait_url)}" target="_blank">查看高清原图</a></div>` : ""}</div>
          <div class="kv" style="grid-template-columns:100px 1fr;font-size:var(--fs-sm)">
            <div class="k">人设标签</div><div>${esc(per.archetype || "—")}</div>
            <div class="k">反差与执念</div><div>${esc(per.flaw_contrast || "—")} · 执念：${esc(per.obsession || "—")}</div>
            <div class="k">说话风格</div><div>${esc(per.speech_style || "—")}</div>
            <div class="k">外貌锁定词</div><div>${esc(vis.appearance || "—")}</div>
            <div class="k">服装与道具</div><div>${esc(vis.costume || "—")} · 道具：${esc(vis.signature_prop || "—")}
              ${Array.isArray(c.costume_variants) && c.costume_variants.length
                ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">${c.costume_variants.map(cv => `<span class="pill" style="font-size:11px" title="${esc(cv.costume_desc || "")}">👗 ${esc(cv.label || cv.variant_id)}${cv.episodes ? " (" + esc(cv.episodes) + ")" : ""}</span>`).join("")}</div>`
                : ""}
              <div style="margin-top:6px"><button class="btn ghost sm" onclick="addCharCostumeVariant(${c.id}, this.dataset.name)" data-name="${esc(c.name)}">＋ 添加多季服装变体</button></div>
            </div>
            <div class="k">画风基调</div><div>${esc(vis.art_style || "—")}</div>
          </div>
        </div>
      </div>`;
    }).join("")}
    <div class="card"><div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <b style="font-size:var(--fs-table)">Gate 1 四资产包实况门禁（实时盘点）</b>
      <span class="pill ${gate1Ready ? "ok" : "gold"}">${gate1Ready ? "✓ 四资产就绪 · 可开拍" : "待补齐母图资产"}</span>
    </div>
      <div class="kv" style="grid-template-columns:120px 1fr;font-size:var(--fs-sm);margin-top:8px">
        <div class="k">角色定妆</div><div><b>${lockedCount}/${chars.length}</b> 名角色已锁定净版定妆照（支持 AI 生成或上传精修参考图）</div>
        <div class="k">声线试音</div><div><b>${voicedCount}/${chars.length}</b> 名角色已生成 3 秒声线试听卡</div>
        <div class="k">场景定景</div><div><b>${locReadyCount}/${locs.length}</b> 处核心场景已锁定空镜定景母图（支持单景重绘）</div>
        <div class="k">核心道具</div><div><b>${propReadyCount}/${props.length}</b> 件核心道具/活体资产（PROP_01..）已锁定母图</div>
      </div></div>`;
}
async function redrawSingleLocation(locId, locName) {
  if (!CUR || !CUR.id || !locId) return;
  confirmDialog(
    `确认单独重绘场景「${locName || locId}」？`,
    "将按全剧画风母锁强制重抽该场景空镜定景图并清除旧版质检缓存，不影响其他已锁定场景。",
    async () => {
      const btn = $("#loc_redraw_" + locId);
      const orig = btn ? btn.textContent : "";
      if (btn) { btn.disabled = true; btn.textContent = "重绘中…"; }
      try {
        const res = await api(`/api/dramas/${CUR.id}/locations/${encodeURIComponent(locId)}/redraw`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          timeoutMs: API_LONG_TIMEOUT_MS, body: JSON.stringify({}),
        });
        CUR.source_meta = CUR.source_meta || {};
        CUR.source_meta.locations = res.locations || [];
        toast(`场景「${locName || locId}」重绘完成`, "ok");
        await renderCast();
      } catch (e) {
        toast("单景重绘失败：" + (e.message || e), "bad");
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = orig; }
      }
    },
    "确认重绘此景"
  );
}
async function genPropAnchors() {
  if (!CUR || !CUR.id) return;
  const btn = $("#btn_prop_gen");
  const orig = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "正在生成道具母图…"; }
  try {
    const res = await api(`/api/dramas/${CUR.id}/props/anchors`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      timeoutMs: API_LONG_TIMEOUT_MS, body: JSON.stringify({ force: false }),
    });
    CUR.source_meta = CUR.source_meta || {};
    CUR.source_meta.props = res.props || [];
    toast(`核心道具母图已完成（新增 ${res.generated || 0} 件）`, "ok");
    await renderCast();
  } catch (e) {
    toast("道具母图生成失败：" + (e.message || e), "bad");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = orig; }
  }
}
function pickUploadAssetRef(assetType, assetId) {
  if (!CUR || !CUR.id) return;
  const inp = document.createElement("input");
  inp.type = "file";
  inp.accept = "image/png,image/jpeg,image/webp";
  inp.onchange = () => {
    const file = inp.files && inp.files[0];
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) {
      toast("参考图体积请控制在 8MB 以内", "bad");
      return;
    }
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        toast("正在上传并锁定精修参考图…", "info");
        await api(`/api/dramas/${CUR.id}/assets/upload-ref`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ asset_type: assetType, asset_id: String(assetId), data_uri: String(reader.result || "") }),
        });
        toast("已锁定本地精修参考图！", "ok");
        _apiCache.clear();
        await viewProject(CUR.id);
      } catch (e) {
        toast("参考图上传失败：" + (e.message || e), "bad");
      }
    };
    reader.readAsDataURL(file);
  };
  inp.click();
}
async function addCharCostumeVariant(charId, charName) {
  if (!CUR || !CUR.id) return;
  const label = window.prompt(`为角色「${charName}」新增服装变体名称（如：晚宴礼服 / 战损装 / 校服）：`, "");
  if (!label || !label.trim()) return;
  const desc = window.prompt(`填写「${label.trim()}」的视觉服装描述（颜色、款式、配饰，确保换装不换脸）：`, "");
  if (!desc || !desc.trim()) return;
  const eps = window.prompt("适用集数范围（可选，如 E05-E12）：", "") || "";
  try {
    await api(`/api/dramas/${CUR.id}/characters/${charId}/costumes`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label: label.trim(), costume_desc: desc.trim(), episodes: eps.trim() }),
    });
    toast(`已为「${charName}」登记服装变体「${label.trim()}」`, "ok");
    _apiCache.clear();
    await renderCast();
  } catch (e) {
    toast("登记服装变体失败：" + (e.message || e), "bad");
  }
}
async function genCharVoiceSample(charId, charName) {
  if (!CUR || !CUR.id) return;
  const btn = $("#cvsamp_" + charId);
  const orig = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "生成 3 秒试音中…"; }
  try {
    const res = await api(`/api/dramas/${CUR.id}/characters/${charId}/voice-sample`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    toast(`角色「${charName}」3 秒试音已生成（音色 ${res.voice_key || ""}）`, "ok");
    _apiCache.clear();
    await renderCast();
  } catch (e) {
    toast("声线试听生成失败：" + (e.message || e), "bad");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = orig; }
  }
}
async function lockVisualConstitution() {
  if (!CUR || !CUR.id) return;
  const sel = $("#vc_style_sel");
  const styleKey = sel ? sel.value : "guoman_3d";
  try {
    const res = await api("/api/dramas/" + CUR.id + "/visual-constitution", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style_key: styleKey, style_immutable: true, anti_celebrity: true }),
    });
    CUR.source_meta = CUR.source_meta || {};
    CUR.source_meta.visual_constitution = res.visual_constitution;
    toast("已锁定全剧唯一画风母锁：" + (res.visual_constitution.style_label || styleKey), "ok");
    await renderCast();
  } catch (e) {
    toast("锁定画风失败：" + (e.message || e), "bad");
  }
}
async function genLocationAnchors() {
  if (!CUR || !CUR.id) return;
  confirmDialog(
    "确认批量生成核心场景定景图？",
    "将按全剧画风母锁为尚未定景的核心场景生成基准参考图，确保后续多镜头背景风格统一。",
    async () => {
      const btn = $("#btn_loc_gen");
      const orig = btn ? btn.textContent : "";
      if (btn) { btn.disabled = true; btn.textContent = "正在生成场景定景图…"; }
      try {
        toast("正在按全剧画风母锁批量生成核心场景定景基准图…", "info");
        const res = await api("/api/dramas/" + CUR.id + "/locations/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          timeoutMs: API_LONG_TIMEOUT_MS,
          body: JSON.stringify({ force: false }),
        });
        CUR.source_meta = CUR.source_meta || {};
        CUR.source_meta.locations = res.locations || [];
        toast("场景定景图生成完成（新增 " + (res.generated || 0) + " 张）", "ok");
        await renderCast();
      } catch (e) {
        toast("场景定景图生成失败：" + (e.message || e), "bad");
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = orig; }
      }
    },
    "确认生成场景定景图",
    [
      "<b>调用模型：</b>当前生效的图像模型（仅对缺失场景消耗生图额度，已有场景自动跳过）。",
    ]
  );
}
async function deleteCharacter(charId, charName) {
  confirmDialog(
    `确认删除角色「${charName || charId}」？`,
    "删除后该角色将从本项目角色列表中移除（适合清理早期占位「主角/配角」）。",
    async () => {
      try {
        await api(`/api/dramas/${CUR.id}/characters/${charId}`, { method: "DELETE" });
        toast("已删除角色：" + (charName || charId));
        viewProject(CUR.id);
      } catch (e) { toast("删除失败：" + e.message); }
    },
    "确认删除"
  );
}
async function genAllPendingPortraits() {
  const chars = await api("/api/dramas/" + CUR.id + "/characters");
  const pending = chars.filter(c => !isMediaUrl(c.portrait_url));
  if (!pending.length) return toast("所有角色都已有真实定妆照");
  const names = pending.map(c => c.name).join("、");
  confirmDialog(
    `确认一键并发生成 ${pending.length} 名角色的定妆照？`,
    `待生成角色：${names}`,
    async () => {
      const b = $("#btn_cast_batch");
      const t0 = Date.now();
      let done = 0;
      const tick = setInterval(() => {
        if (b) { b.disabled = true; b.textContent = `并发生成中（${done}/${pending.length} · ${Math.round((Date.now() - t0) / 1000)}s）…`; }
      }, 500);
      pending.forEach(c => {
        const cb = $("#cport_" + c.id);
        if (cb) { cb.disabled = true; cb.textContent = "定妆生成中…"; }
      });
      const res = await Promise.allSettled(pending.map(async c => {
        await api(`/api/dramas/${CUR.id}/characters/${c.id}/portrait`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ view: "front_neutral" }), timeoutMs: 240000,
        });
        done += 1;
        const cb = $("#cport_" + c.id);
        if (cb) cb.textContent = "✓ 已完成";
      }));
      clearInterval(tick);
      const ok = res.filter(r => r.status === "fulfilled").length;
      const fail = res.length - ok;
      toast(fail ? `已完成 ${ok} 人，${fail} 人失败（可单独重试）` : `全部 ${ok} 名角色定妆照已生成并锁定！`);
      viewProject(CUR.id);
    },
    `确认并发生成（${pending.length} 张）`,
    [
      `<b>调用模型：</b><code>wan2.7-image-pro</code>（消耗 <b>${pending.length} 次</b>生图额度）。`,
      "<b>并发加速：</b>同时提交全部角色，预计约 <b>35–60 秒</b>全部出图，比逐个点快 3 倍。",
      "<b>完成后：</b>顶部「角色定妆」进度条会自动刷新到 100%。",
    ]
  );
}
async function genCharPortrait(charId, charName) {
  confirmDialog(
    `确认为「${charName || "该角色"}」生成真实定妆照？`,
    "将根据角色圣经的外貌与服装锁定词生成基准定妆图，作为全剧跨镜头不换脸的唯一视觉锚点。",
    async () => {
      const b = $("#cport_" + charId);
      const t0 = Date.now();
      const tick = setInterval(() => { if (b) { b.disabled = true; b.textContent = "定妆生成中 " + Math.round((Date.now() - t0) / 1000) + "s…"; } }, 500);
      try {
        await api(`/api/dramas/${CUR.id}/characters/${charId}/portrait`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ view: "front_neutral" }), timeoutMs: 240000,
        });
        clearInterval(tick);
        toast("已生成并锁定角色定妆照（后续分镜将自动参考此图）");
        viewProject(CUR.id);
      } catch (e) { clearInterval(tick); toast("" + e.message); if (b) { b.disabled = false; b.textContent = "生成真实定妆照"; } }
    },
    "确认生成定妆照",
    [
      "<b>调用模型：</b><code>wan2.7-image-pro</code>（消耗 1 次生图额度，预计约 30–50 秒）。",
      "<b>建议：</b>如果不满意默认外貌描述，可先点「编辑角色圣经」改好再生成。",
    ]
  );
}
async function editCharBible(charId) {
  const chars = await api("/api/dramas/" + CUR.id + "/characters");
  const c = chars.find(x => x.id === charId); if (!c) return;
  const bib = c.bible || {}, per = bib.persona || {}, vis = bib.visual || {};
  const modal = document.createElement("div");
  modal.className = "modal";
  modal.innerHTML = `<div class="box" style="max-width:660px">
    <div class="mhead"><h2>编辑角色圣经 · ${esc(c.name)}</h2><button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody"><div class="stack">
      <div class="prov-form-grid">
        <label class="fld"><small>角色名</small><input id="cb_name" value="${esc(c.name)}"></label>
        <label class="fld"><small>绑定音色（百炼推荐 longanlingxin / longanlufeng）</small><input id="cb_voice" value="${esc(c.voice_key || "longanlingxin")}"></label>
      </div>
      <label class="fld"><small>人设标签</small><input id="cb_arch" value="${esc(per.archetype || "")}"></label>
      <label class="fld"><small>核心反差/缺陷</small><input id="cb_flaw" value="${esc(per.flaw_contrast || "")}"></label>
      <label class="fld"><small>核心执念</small><input id="cb_obs" value="${esc(per.obsession || "")}"></label>
      <label class="fld"><small>说话风格/口癖</small><input id="cb_sp" value="${esc(per.speech_style || "")}"></label>
      <label class="fld"><small>外貌锁定词（生图置顶）</small><textarea id="cb_app" rows="2">${esc(vis.appearance || "")}</textarea></label>
      <label class="fld"><small>固定主色调服装</small><input id="cb_cos" value="${esc(vis.costume || "")}"></label>
      <label class="fld"><small>标志性记忆道具</small><input id="cb_prop" value="${esc(vis.signature_prop || "")}"></label>
      <label class="fld"><small>全局画风约束</small><input id="cb_style" value="${esc(vis.art_style || "")}"></label>
      <div><button class="btn" onclick="saveCharBible(${charId})">保存角色圣经</button></div>
    </div></div></div>`;
  document.body.appendChild(modal);
}
async function saveCharBible(charId) {
  const v = id => ($("#" + id) || {}).value || "";
  try {
    await api(`/api/dramas/${CUR.id}/characters/${charId}`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: v("cb_name"), voice_key: v("cb_voice"), archetype: v("cb_arch"),
        flaw_contrast: v("cb_flaw"), obsession: v("cb_obs"), speech_style: v("cb_sp"),
        appearance: v("cb_app"), costume: v("cb_cos"), signature_prop: v("cb_prop"), art_style: v("cb_style"),
      }),
    });
    toast("角色圣经已更新"); closeModal(); renderCast();
  } catch (e) { toast("保存失败：" + e.message); }
}

/* 剧本编辑器（M2：紧凑顶部摘要条 + 首屏直出场次编辑 + 可折叠结构与记忆） */
async function renderScript() {
  const box = $("#scriptview"); if (!box) return;
  const d = await api("/api/dramas/" + CUR.id + "/script?episode=" + CUR_EP);
  if (!d.scenes || !d.scenes.length) {
    const proj = (CUR && CUR.project) || {};
    const sm = proj.source_meta || {};
    const chars = Number(sm.char_count || 0);
    const eps = Number(proj.episodes || 1);
    const tooManyEps = chars > 0 && eps > 1 && Math.round(chars / eps) < 200;
    const recEp = tooManyEps ? Math.max(1, Math.round(chars / 1000)) : eps;
    box.innerHTML = `<div class="card" style="padding:18px 20px">
      <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:14px;flex-wrap:wrap">
        <div style="max-width:640px">
          <b style="font-size:var(--fs-h3)">第 ${CUR_EP} 集尚未生成剧本</b>
          <div class="muted" style="font-size:var(--fs-sm);margin-top:6px;line-height:1.65">立项仅保存了原著与规格配置，不会自动扣费；点击下方按钮即可用当前大模型生成第 ${CUR_EP} 集剧本、提取角色圣经并生成初始分镜表。</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn" data-ep-write-lock="1" onclick="startEpisodeAutoProduce(${CUR.id},${CUR_EP},true,false)">${ico("play")} 启动第 ${CUR_EP} 集制作（Gate 1 锁资产）</button>
          ${CUR_EP > 1 || (proj.scripts_total || 0) > 0 ? `<button class="btn ghost" id="btn_rewrite_ep" onclick="aiRewriteEpisode()">${ico("sparkle")} AI 精写第 ${CUR_EP} 集</button>` : ""}
          <button class="btn ghost" onclick="if(CUR&&CUR.project)editProject(CUR.project)">${ico("gear")} 修改分集数 / 设置</button>
        </div>
      </div>
      ${tooManyEps ? `<div style="margin-top:12px;padding:10px 12px;border-radius:var(--radius);background:var(--warn-soft);border:1px solid var(--warn-line);color:var(--warn);font-size:var(--fs-sm);display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
        <span>⚠ 检测到原著仅约 <b>${chars}</b> 字，当前却设置了 <b>${eps} 集</b>（每集仅约 ${Math.max(1, Math.round(chars / eps))} 字）。建议先改为 <b>${recEp} 集</b> 短片再开始制作。</span>
        <button class="btn ghost sm" onclick="if(CUR&&CUR.project)editProject(CUR.project)">去改分集数</button>
      </div>` : ""}
    </div>`;
    return;
  }
  const st = d.structure || {}, viol = st.violations || [];
  const formLabel = d.form === "short_drama" ? "竖屏短剧" : (d.form === "half_hour" ? "标准剧集" : (d.form || "—"));
  box.innerHTML = `
    <div class="meta-strip">
      <div class="meta-strip-items">
        <span>第 ${CUR_EP} 集 <b>${d.scenes.length} 场</b></span>
        <span>形态 <b>${esc(formLabel)}</b></span>
        <span>节拍 <b>15/15</b></span>
        <span>结构 <b style="color:${viol.length ? "var(--bad)" : "var(--ok)"}">${viol.length ? "⚠ " + viol.length + " 项问题" : "✓ 0 问题"}</b></span>
      </div>
      <div class="meta-strip-actions">
        <button class="btn ghost sm" onclick="showScreenplay()">剧本原文</button>
        <button class="btn sm" id="btn_rewrite_ep" onclick="aiRewriteEpisode()">${ico("sparkle")} AI 精写第 ${CUR_EP} 集剧本</button>
      </div>
    </div>
    <details class="meta-fold" ${viol.length ? "open" : ""}>
      <summary>
        <b>结构健康度</b>
        <span>Plot Point I: ${esc(st.ppi != null ? st.ppi : "—")}</span>
        <span>· Midpoint: ${esc(st.midpoint != null ? st.midpoint : "—")}</span>
        <span>· Plot Point II: ${esc(st.ppii != null ? st.ppii : "—")}</span>
        <span>· Truby ${(st.truby || []).length} 节点</span>
        <span style="margin-left:auto;font-size:var(--fs-meta)">展开参考阈值 ▾</span>
      </summary>
      <div class="kv" style="grid-template-columns:130px 1fr;font-size:var(--fs-sm)">
        <div class="k">Plot Point I</div><div>${esc(st.ppi)}（参考 0.22–0.25）</div>
        <div class="k">Midpoint</div><div>${esc(st.midpoint)}（参考 0.48–0.52）</div>
        <div class="k">Plot Point II</div><div>${esc(st.ppii)}（参考 0.78–0.82）</div>
        <div class="k">Truby 四节点</div><div>${(st.truby || []).map(esc).join(" · ")}</div>
      </div>
      ${viol.length ? `<div style="color:var(--bad);margin-top:8px;font-size:var(--fs-sm)">${viol.map(esc).join("；")}</div>` : ""}
    </details>
    <div id="screenplay" class="hide" style="margin-bottom:12px"></div>
    <div class="muted" style="font-size:var(--fs-meta);margin-bottom:8px">场次清单 · 点击任意场次阅读完整剧情与多行编辑（M2.5）</div>
    <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(280px,1fr))">
      ${d.scenes.map(sc => {
        const cleanVal = (v, ph) => { const s = String(v || "").trim(); return (!s || s === ph) ? "" : s; };
        const evTxt = cleanVal(sc.event, "");
        const gTxt = cleanVal(sc.goal, "目标");
        const cTxt = cleanVal(sc.conflict, "冲突");
        const rTxt = cleanVal(sc.result, "结果");
        const turns = Array.isArray(sc.dialogue_turns) ? sc.dialogue_turns : [];
        const locLabel = [sc.location || "", sc.time_of_day || ""].filter(Boolean).join(" · ");
        return `<div class="card" style="cursor:pointer;padding:14px 16px;display:flex;flex-direction:column;gap:8px" onclick="editScene(${sc.number})">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
            <b style="font-size:var(--fs-table)">场 ${sc.number}</b>
            <span class="pill" style="font-size:var(--fs-micro)">${esc((sc.beats || [])[0] || "")}</span>
          </div>
          ${locLabel ? `<div class="muted" style="font-size:var(--fs-micro)">📍 ${esc(locLabel)}</div>` : ""}
          ${evTxt ? `<div style="font-size:var(--fs-sm);line-height:1.65;color:var(--ink);display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden">${esc(evTxt)}</div>` : ""}
          ${turns.length ? `<div style="font-size:var(--fs-meta);line-height:1.55;color:var(--ink-2);background:var(--surface-2);border-radius:var(--radius);padding:8px 10px">${turns.slice(0, 2).map(t => `<div><b>${esc(t.speaker || "角色")}：</b>${esc(t.line || "")}</div>`).join("")}${turns.length > 2 ? `<div class="muted" style="font-size:var(--fs-micro);margin-top:2px">…共 ${turns.length} 轮对白，点开查看全部</div>` : ""}</div>` : ""}
          ${(gTxt || cTxt || rTxt) ? `<div class="muted" style="font-size:var(--fs-meta);line-height:1.6;border-top:1px solid var(--line);padding-top:6px">${gTxt ? `<div><b>目标：</b>${esc(gTxt)}</div>` : ""}${cTxt ? `<div><b>冲突：</b>${esc(cTxt)}</div>` : ""}${rTxt ? `<div><b>结果：</b>${esc(rTxt)}</div>` : ""}</div>` : ""}
        </div>`;
      }).join("")}
    </div>
    <div id="memview" style="margin-top:14px"></div>`;
  renderMemory();
}
async function showScreenplay() {
  const box = $("#screenplay"); if (!box) return;
  if (!box.classList.contains("hide")) { box.classList.add("hide"); return; }
  try { const d = await api("/api/dramas/" + CUR.id + "/screenplay?episode=" + CUR_EP);
    box.classList.remove("hide");
    box.innerHTML = `<pre style="white-space:pre-wrap;font-family:var(--mono);font-size:var(--fs-sm);line-height:1.7;color:var(--ink);background:var(--surface-2);border:1px solid var(--line);border-radius:var(--radius-md);padding:16px;max-height:400px;overflow:auto">${esc(d.text)}</pre>`;
  } catch (e) { toast("" + e.message); }
}
async function aiRewriteEpisode() {
  confirmDialog(
    `确认用 AI 精写第 ${CUR_EP} 集剧本？`,
    "将自动截取对应原著章节（或项目梗概），重写更有钩子与冲突的本集场次，并同步更新分镜表。",
    async () => {
      const b = $("#btn_rewrite_ep"); if (b) { b.disabled = true; b.textContent = "AI 精写中…"; }
      try {
        const r = await api(`/api/dramas/${CUR.id}/script/rewrite`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ episode: CUR_EP, sync_shots: true }),
        });
        toast(`第 ${CUR_EP} 集剧本已精写（${r.scenes} 场 · 同步派生 ${r.shots} 镜）`);
        viewProject(CUR.id);
      } catch (e) { toast("精写失败：" + e.message); if (b) { b.disabled = false; b.textContent = "AI 精写第 " + CUR_EP + " 集剧本"; } }
    },
    `确认精写第 ${CUR_EP} 集`,
    [
      "<b>调用模型：</b><code>qwen4-max</code>（预计耗时 35–45 秒，消耗约 3k–5k Token）。",
      `<b>覆盖提醒：</b>会用新内容替换第 ${CUR_EP} 集现有场次与未定稿分镜；若只想微调某一场，直接点击下方场次卡片手动改即可（免费）。`,
    ]
  );
}
async function renderMemory() {
  const box = $("#memview"); if (!box) return;
  let d; try { d = await api("/api/dramas/" + CUR.id + "/memory"); } catch (e) { return; }
  if (!d.context) return;
  const hasIssue = (d.violations && d.violations.length) || (d.audit && d.audit.length);
  box.innerHTML = `<details class="meta-fold" ${hasIssue ? "open" : ""}>
    <summary>
      <b>长篇连贯性记忆</b>
      <span class="pill ${d.violations.length ? "bad" : "ok"}" style="font-size:var(--fs-micro)">记忆层 ${d.violations.length ? d.violations.length + " 项超限" : "合规"}</span>
      <span class="pill ${d.audit.length ? "bad" : "ok"}" style="font-size:var(--fs-micro)">因果链审计 ${d.audit.length ? d.audit.length + " 处问题" : "通过"}</span>
      <span style="margin-left:auto;font-size:var(--fs-meta)">C1 四层 · 展开查看 ▾</span>
    </summary>
    <pre style="white-space:pre-wrap;font-size:var(--fs-sm);color:var(--ink-2);background:var(--surface-2);border:1px solid var(--line);border-radius:var(--radius-md);padding:12px;margin:0 0 8px">${esc(d.context)}</pre>
    <div class="muted" style="font-size:var(--fs-meta)">因果链变更记录（触发→过程→结果）：${d.change_records.slice(0,2).map(r => `场${r.scene_no}: ${esc(r.trigger)}→${esc(r.process)}→${esc(r.result)}`).join("；") || "—"}</div>
  </details>`;
}
async function editScene(no) {
  const d = await api("/api/dramas/" + CUR.id + "/script?episode=" + CUR_EP);
  const sc = d.scenes.find(x => x.number === no); if (!sc) return;
  const cleanPh = (v, ph) => { const s = String(v || "").trim(); return s === ph ? "" : s; };
  const turns = Array.isArray(sc.dialogue_turns) ? sc.dialogue_turns : [];
  const locInfo = [sc.location || "", sc.time_of_day || "", sc.weather || ""].filter(Boolean).join(" · ");
  const modal = document.createElement("div"); modal.className = "modal"; modal.id = "scmodal";
  modal.innerHTML = `<div class="box" style="max-width:680px">
    <div class="mhead"><h2>场 ${no} · 剧情详情与编辑</h2><button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody">
      <div class="muted" style="font-size:var(--fs-sm);margin-bottom:12px">${locInfo ? `场景：<b>${esc(locInfo)}</b> · ` : ""}单改纪律：多行文本框支持完整阅读与自由拉伸，改后自动复校验结构。</div>
      <div class="stack" style="gap:10px">
        <label class="muted" style="font-size:var(--fs-meta)">事件 / 剧情动作（本场正文）</label>
        <textarea id="s_event" rows="5" style="width:100%;line-height:1.7;resize:vertical;padding:10px 12px" placeholder="描述本场发生的完整可视化动作与剧情推进…">${esc(sc.event || "")}</textarea>
        ${turns.length ? `<div style="background:var(--surface-2);border:1px solid var(--line);border-radius:var(--radius-md);padding:10px 12px;font-size:var(--fs-sm);line-height:1.7">
          <div class="muted" style="font-size:var(--fs-meta);margin-bottom:4px">本场对白（共 ${turns.length} 轮）</div>
          ${turns.map(t => `<div><b>${esc(t.speaker || "角色")}：</b>${esc(t.line || "")}${t.vocal_delivery ? ` <span class="muted" style="font-size:var(--fs-micro)">（${esc(t.vocal_delivery)}）</span>` : ""}</div>`).join("")}
        </div>` : ""}
        <label class="muted" style="font-size:var(--fs-meta)">目标（人物本场想达成什么）</label>
        <textarea id="s_goal" rows="2" style="width:100%;line-height:1.65;resize:vertical;padding:8px 12px" placeholder="例如：林小天想在老柳树下悠闲吹风钓鱼">${esc(cleanPh(sc.goal, "目标"))}</textarea>
        <label class="muted" style="font-size:var(--fs-meta)">冲突（遇到什么阻碍或戏剧反差）</label>
        <textarea id="s_conflict" rows="2" style="width:100%;line-height:1.65;resize:vertical;padding:8px 12px" placeholder="例如：张叔嘲笑竹竿馒头渣钓不到大鱼">${esc(cleanPh(sc.conflict, "冲突"))}</textarea>
        <label class="muted" style="font-size:var(--fs-meta)">结果（本场结局或悬念转折）</label>
        <textarea id="s_result" rows="2" style="width:100%;line-height:1.65;resize:vertical;padding:8px 12px" placeholder="例如：大鱼咬钩把竹竿拉成满弓">${esc(cleanPh(sc.result, "结果"))}</textarea>
        <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:4px">
          <button class="btn ghost" onclick="closeModal()">取消</button>
          <button class="btn" onclick="saveScene(${no})">保存并复校验</button>
        </div>
      </div></div></div>`;
  document.body.appendChild(modal);
}
async function saveScene(no) {
  const body = { event: $("#s_event").value, goal: $("#s_goal").value,
                 conflict: $("#s_conflict").value, result: $("#s_result").value };
  try { const r = await api("/api/dramas/" + CUR.id + "/script/scene/" + no + "?episode=" + CUR_EP, { method: "PUT",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    closeModal();
    toast(r.violations.length ? "保存成功，但结构有 " + r.violations.length + " 处问题" : "已保存，结构合规");
    renderScript();
  } catch (e) { toast("" + e.message); }
}

/* 门禁工作台（AADO 好莱坞级：五门禁署名 + 理由码 + 二元清单） */
async function renderGates() {
  const box = $("#gateview"); if (!box) return;
  const gates = await api("/api/dramas/" + CUR.id + "/gates");
  box.innerHTML = `<div class="muted" style="margin-bottom:12px">五门禁 = 剧本 → 定妆 → 分镜 → 成片 → 母版，每关署名 + 理由码；无署名即视为未通过（D6/EL-10）。</div>
    <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(230px,1fr))">
    ${gates.map(g => `<div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <b style="font-size:var(--fs-body)">${ico("gate")} ${esc(g.label)}</b>
        <span class="pill ${g.decision === "pending" ? "" : "ok"}">${g.decision === "pending" ? "待签" : "已通过"}</span></div>
      <div class="kv" style="grid-template-columns:88px 1fr;font-size:var(--fs-sm);margin-top:10px">
        <div class="k">署名</div><div>${esc(g.approver)}</div>
        <div class="k">岗位</div><div>${esc(g.role)}</div>
        <div class="k">理由码</div><div>${esc(g.reason_code || "—")}</div>
      </div>
      <div style="margin-top:10px;font-size:var(--fs-meta)">${g.checklist.map(c => `<div style="padding:2px 0;color:${c.pass ? "var(--ok)" : "var(--dim)"}">${c.pass ? "✓" : "○"} ${esc(c.item)}</div>`).join("")}</div>
    </div>`).join("")}</div>`;
}

/* 时间线视图（参考 LumenX Timeline / VideoAssembly） */
const SIZE_COLOR = { EWS:"#3b4a63", WS:"#3b4a63", LS:"#41546f", MLS:"#4a5f7d", MS:"#54688a", MCU:"#5e7297", CU:"#6a7ea4", ECU:"#7888ad", OTS:"#5a6d90", POV:"#5a6d90", INSERT:"#4a5f7d" };
async function renderTimeline() {
  const box = $("#tlview"); if (!box) return;
  let d;
  try { d = await api("/api/dramas/" + CUR.id + "/assemble", { method: "POST" }); }
  catch (e) { box.innerHTML = `<div class="muted">${esc(e.message)} · 先在分镜阶段派生镜头表。</div>`; return; }
  const total = d.total_duration;
  const bar = d.timeline.map(sh => {
    const w = (sh.duration / total * 100);
    return `<div title="镜${sh.shot_no} ${sh.size} ${sh.move} ${sh.duration}s" style="flex:0 0 ${w}%;height:44px;background:${SIZE_COLOR[sh.size]||"#4a5f7d"};border-right:1px solid #0a0c10;display:flex;align-items:center;justify-content:center;font-size:var(--fs-micro);color:#cdd7e5;overflow:hidden">${sh.shot_no}</div>`;
  }).join("");
  const markers = d.acts.map(a => `<div style="position:absolute;left:${a.at / total * 100}%;top:-6px;bottom:-20px;border-left:1px dashed var(--accent);font-size:var(--fs-micro);color:var(--accent);padding-left:3px;white-space:nowrap">${esc(a.name)}</div>`).join("");
  box.innerHTML = `
    <div class="stats" style="margin-bottom:16px">
      <div class="stat"><div class="k">${total}s</div><div class="l">成片时长</div></div>
      <div class="stat"><div class="k">${d.shot_count}</div><div class="l">镜头数</div></div>
      <div class="stat"><div class="k">${d.asl}s</div><div class="l">平均镜头长度 ASL</div></div>
      <div class="stat"><div class="k">${d.asl_in_band ? "✓" : "⚠"}</div><div class="l">ASL 在 2–4s 参考带</div></div>
    </div>
    <h2 style="font-size:var(--fs-table)">时间线 <span class="hint">按镜头时长比例 · 虚线为幕结构标记</span></h2>
    <div style="position:relative;margin-top:18px;margin-bottom:26px">
      <div style="display:flex;height:44px;border-radius:8px;overflow:hidden;border:1px solid var(--line)">${bar}</div>
      ${markers}</div>
    <div class="kv">
      <div class="k">幕结构</div><div>${d.acts.map(a => `${esc(a.name)} @ ${a.at}s`).join(" · ")}</div>
      <div class="k">时间线校验</div><div>${d.violations.length ? `<span style="color:var(--bad)">${d.violations.map(esc).join("；")}</span>` : '<span class="pill ok">无重叠/无空洞 · 通过</span>'}</div>
      <div class="k">交付规格</div><div>${d.deliverable_spec && d.deliverable_spec.master ? `主母版 ${esc(d.deliverable_spec.master)}` : "—"}</div>
    </div>`;
}

async function pickCand(cid, shotId) {
  try { await api("/api/candidates/" + cid + "/select", { method: "POST" }); toast("已选定"); closeModal(); refreshShotView(); await sbOpen(shotId); }
  catch (e) { toast("" + e.message); }
}
/* 阶段专属富展示 */
function stageBody(stage, art) {
  // 剧本：场次列表（场次 / 拍 / 目标-冲突-结果）
  if (art.scene_list) {
    return `<div class="muted" style="margin-bottom:10px">形态 <b>${esc(art.form)}</b> · ${art.scenes} 场 · 15 拍覆盖 · Truby 四节点</div>
      <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(190px,1fr))">
      ${art.scene_list.map(sc => `<div class="card"><div style="display:flex;justify-content:space-between">
        <b style="font-size:var(--fs-table)">场 ${sc.no}</b><span class="pill" style="font-size:var(--fs-micro)">${esc((sc.beats||[])[0]||"")}</span></div>
        <div class="muted" style="font-size:var(--fs-meta);margin-top:6px;line-height:1.7">
          目标：${esc(sc.goal)}<br>冲突：${esc(sc.conflict)}<br>结果：${esc(sc.result)}</div></div>`).join("")}</div>`;
  }
  // 选角：角色工作台（参考 LumenX CharacterWorkbench / Cast）
  if (art.character && art.anchors) {
    const VIEWNAME = { front: "正面", side: "侧面", back: "背面", "3_4": "3/4 侧", full_body: "全身", expression: "表情" };
    return `<div class="muted" style="margin-bottom:10px">角色定妆 = 后续所有画面的唯一视觉事实来源。锚点图集是与一致性检测（M6）共享的基准。</div>
      <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px">
        ${art.anchors.map(a => `<div class="asset"><div class="thumb" style="aspect-ratio:3/4">${ico("face")}
          <span class="tag">${esc(VIEWNAME[a] || a)}</span></div>
          <div class="body"><div class="muted" style="font-size:var(--fs-meta)">锚点 · ${esc(a)}</div></div></div>`).join("")}
      </div>
      <div class="kv" style="margin-top:16px">
        <div class="k">角色</div><div>${esc(art.character)}</div>
        <div class="k">音色绑定</div><div><span class="pill gold">${esc(art.voice)}</span></div>
        <div class="k">锚点数量</div><div>${art.anchor_count} 张（≥3 达标）</div>
        <div class="k">定妆门禁</div><div><span class="pill ok">署名 + 理由码齐备</span></div>
      </div>`;
  }
  // 立项：包型 + 交付规格
  if (art.package !== undefined && art.title !== undefined) {
    const ds = CUR.spec || {};
    const target = ds.master ? `${ds.master} 主母版 · ${ds.platform} 平台版 · ${ds.derived} 衍生（EL-01）`
      : "2.39:1 主母版 · 16:9 平台版 · 9:16 衍生（EL-01）";
    return `<div class="kv">
        <div class="k">片名</div><div>${esc(art.title)}</div>
        <div class="k">包型</div><div><span class="pill gold">${esc(art.package)}</span></div>
        <div class="k">交付目标</div><div>${esc(target)}</div>
        <div class="k">生成母版口径</div><div>16:9 open gate 唯一生成母版，其他画幅由同一素材派生</div>
      </div>`;
  }
  // 存储：母版唯一 + 派生血缘树
  if (art.master && art.derived) {
    const derived = ["2.39:1 主母版", "16:9 平台版", "9:16 竖屏衍生", "HDR10（可选）", "5.1 环绕（可选）", "48fps（可选）"];
    return `<div class="muted" style="margin-bottom:12px">一次生成、多端派生：所有版本由同一生成母版派生，禁止单画幅重复生成（EL-01）。</div>
      <div style="display:flex;flex-direction:column;gap:8px">
        <div class="card" style="border-color:var(--accent);background:var(--accent-soft)">
          <b>${ico("master")} 生成母版</b> <span class="pill gold">${esc(art.master)}</span>
          <div class="muted" style="font-size:var(--fs-meta);margin-top:4px">唯一 · 16:9 open gate 最高可用分辨率</div></div>
        <div style="text-align:center;color:var(--dim);font-size:var(--fs-h3)">↓ 派生</div>
        <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px">
          ${derived.map(d => `<div class="card" style="padding:12px"><div style="font-size:var(--fs-sm)">${esc(d)}</div>
            <div class="muted" style="font-size:var(--fs-micro);margin-top:4px">parent → 生成母版</div></div>`).join("")}
        </div>
      </div>
      <div class="kv" style="margin-top:14px">
        <div class="k">血缘规则</div><div>派生必须指向母版，可回溯；母版唯一约束（EL-01）</div>
        <div class="k">内容寻址</div><div>按 sha256 索引，跨镜/跨集/跨项目复用</div>
      </div>`;
  }
  // 协作：RBAC
  if (art.rbac) {
    return `<div class="kv">
        <div class="k">权限矩阵</div><div>${esc(art.rbac)}</div>
        <div class="k">岗位</div><div>showrunner · 导演 · 编剧 · 剪辑 · 声音 · 调色 · QC · 法务</div>
        <div class="k">门禁署名</div><div>岗位绑定 + 自审自批禁令 + 理由码</div>
        <div class="k">审计</div><div>谁/何时/何操作/为何（可追溯）</div>
      </div>`;
  }
  // 供应商：能力矩阵 + 路由
  if (art.kinds && art.route) {
    return `<div class="kv">
        <div class="k">接入类型</div><div>${esc(art.kinds)}</div>
        <div class="k">路由</div><div>${esc(art.route)}</div>
        <div class="k">能力矩阵</div><div>参考图/首尾帧/多镜头/运镜/焦距景深/原生音频…</div>
        <div class="k">许可</div><div><span class="pill bad">GPL 不内置</span> <span class="pill bad">InsightFace 非商用</span></div>
      </div>`;
  }
  // VFX：物理骨架 + 修复优先级
  if (art.skeleton !== undefined) {
    return `<div class="kv">
        <div class="k">物理骨架</div><div>${esc(art.skeleton)}</div>
        <div class="k">修复优先级</div><div>局部修复 → 局部重生成 → 整镜重抽（E-35）</div>
        <div class="k">VFX 门禁</div><div>未完成 VFX 不进成片</div>
        <div class="k">工具许可</div><div>GPL 传染风险不得内置分发</div>
      </div>`;
  }
  // 配音：音画同步 + 电平
  if (art.offset_ms !== undefined) {
    return `<div class="stats">
        <div class="stat"><div class="k">${art.offset_ms}ms</div><div class="l">音画偏移（目标 ≤±25ms）</div></div>
        <div class="stat"><div class="k">✓</div><div class="l">ITU 容差 +90/−185ms</div></div>
        <div class="stat"><div class="k">≤1dB</div><div class="l">角色间对白电平差</div></div>
        <div class="stat"><div class="k">独立轨</div><div class="l">旁白与对白分离</div></div>
      </div>
      <div class="muted" style="margin-top:10px">音色全剧显式绑定，未绑定即阻断出片；口型仅做近景正脸镜。</div>`;
  }
  // 配乐：Cue + 授权
  if (art.platform && art.cue !== undefined) {
    return `<div class="kv">
        <div class="k">配乐平台</div><div><span class="pill gold">${esc(art.platform)}</span></div>
        <div class="k">授权状态</div><div><span class="pill ok">可商用（档位合规）</span></div>
        <div class="k">总线</div><div>四层 stem：对白 D / 音乐 M / 音效 E / 环境 Amb（逐帧等长）</div>
        <div class="k">响度</div><div>归档母版 −23.0 LUFS / ≤−1 dBTP</div>
        <div class="k">可懂度</div><div>对白高于稳态掩蔽 ≥15 dB</div>
      </div>`;
  }
  // 合规：权利链 + AI 标识
  if (art.ai_label) {
    return `<div class="kv">
        <div class="k">AI 标识</div><div><span class="pill ok">${esc(art.ai_label)}</span></div>
        <div class="k">交付前合规</div><div><span class="pill ok">${esc(art.compliance)}</span></div>
        <div class="k">权利链</div><div>作品 → 改编 → 素材 → 成片（可追溯）</div>
        <div class="k">工会边界</div><div>AI 不得署名 writer；AI 材料不计入 source material</div>
        <div class="k">数字替身</div><div>书面同意 + 补偿 + 范围（缺一禁止生成）</div>
      </div>`;
  }
  // 一致性：QC 指标卡
  if (art.face_verdict && art.face_threshold !== undefined) {
    return `<div class="stats">
        <div class="stat"><div class="k">${esc(art.face_verdict)}</div><div class="l">人脸一致性判定</div></div>
        <div class="stat"><div class="k">${art.face_threshold}</div><div class="l">通过阈值（余弦）</div></div>
        <div class="stat"><div class="k">${art.same_frame_limit}</div><div class="l">同框角色上限</div></div>
        <div class="stat"><div class="k">${esc(art.axis_check)}</div><div class="l">越轴检查（告警不否决）</div></div>
      </div>
      <div class="muted" style="margin-top:10px">检测方法论：按批次分位截断（低于本集 P10 进复核），绝对阈值仅兜底（D-37）。</div>`;
  }
  // 母版：规格 QC 清单
  if (art.codec && art.tc) {
    return `<div style="margin-bottom:12px"><button class="btn" onclick="downloadQC()">${ico("download")} 下载 QC 报告</button></div>
      <div class="kv">
        <div class="k">母版编码</div><div><span class="pill gold">${esc(art.codec)}</span></div>
        <div class="k">音频</div><div>${esc(art.audio)}</div>
        <div class="k">时间码起点</div><div>${esc(art.tc)}</div>
        <div class="k">色彩一致性</div><div>ΔE ${esc(art.color_de)}</div>
        <div class="k">字幕合规</div><div>${esc(art.subtitle_rule)}</div>
        <div class="k">平台拒收项</div><div><span class="pill ok">无硬字幕/无上混/无 letterbox</span></div>
      </div>`;
  }
  // 成本：预算与北极星
  if (art.budget && art.warn_level) {
    return `<div class="stats">
        <div class="stat"><div class="k">¥${art.budget}</div><div class="l">项目预算上限</div></div>
        <div class="stat"><div class="k">¥${art.reserved}</div><div class="l">已预占</div></div>
        <div class="stat"><div class="k">${esc(art.warn_level)}</div><div class="l">预算预警级别</div></div>
        <div class="stat"><div class="k">${art.duplicate_paid}</div><div class="l">重复付费调用</div></div>
      </div>
      <div class="muted" style="margin-top:10px">北极星指标：可交付母版分钟数 ÷ 总成本；超预算硬阻断，不静默超支。</div>`;
  }
  // 交付：交付单视图
  if (art.spec && art.release) {
    const ds = CUR.spec || {};
    const master = ds.master || "2.39:1", plat = ds.platform || "16:9", derived = ds.derived || "9:16";
    const versions = [
      { n: `${master} 主母版`, s: "保证" }, { n: `${plat} 平台版`, s: "保证" }, { n: `${derived} 衍生`, s: "保证" },
      { n: "HDR10", s: "可选" }, { n: "5.1 环绕", s: "可选" }, { n: "48fps", s: "可选" }];
    return `<div style="margin-bottom:12px"><button class="btn" onclick="previewSheet()">在线预览交付单</button>
        <button class="btn ghost" onclick="downloadSheet()" style="margin-left:8px">${ico("download")} 下载</button>
        <button class="btn ghost" onclick="downloadReceipt()" style="margin-left:8px">${ico("shield")} 签名收据</button></div>
      <div id="versionbox" style="margin-bottom:16px"></div>
      <div class="muted" style="margin-bottom:10px">交付版本清单（标注保证 / 可选 / 需确认，EL-11）</div>
      <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-bottom:16px">
        ${versions.map(v => `<div class="card" style="padding:12px"><div style="font-size:var(--fs-sm)">${esc(v.n)}</div>
          <span class="pill ${v.s === "保证" ? "ok" : "gold"}" style="font-size:var(--fs-micro);margin-top:6px">${esc(v.s)}</span></div>`).join("")}
      </div>
      <div class="kv">
        <div class="k">交付画幅</div><div><span class="pill gold">${esc(master)}</span> 主母版 · <span class="pill">${esc(plat)}</span> 平台版</div>
        <div class="k">分发放行</div><div><span class="pill ok">${esc(art.release)}</span></div>
        <div class="k">可选交付标注</div><div>保证 / 可选 / 需确认（EL-11）</div>
        <div class="k">交付单字段</div><div>规格 · 版本 · 时长 · QC 结论 · 权利 · AI 标识 · 分级 · 语言 · 色彩标签（齐备）</div>
      </div>`;
  }
  // 通用 KV
  if (Object.keys(art).length) {
    return `<div class="kv">${Object.entries(art).map(([k, v]) =>
      `<div class="k">${esc(k)}</div><div>${esc(typeof v === "object" ? JSON.stringify(v) : v)}</div>`).join("")}</div>`;
  }
  return `<div class="muted">无附加产物。</div>`;
}
function openProjectTools(p, id) {
  const modal = document.createElement("div"); modal.className = "modal"; modal.id = "ptoolsmodal";
  modal.innerHTML = `<div class="box" style="max-width:580px">
    <div class="mhead"><h2>项目设置与工具</h2><button class="btn ghost sm" id="pt_close">关闭</button></div>
    <div class="mbody">
      <div class="muted" style="font-size:var(--fs-sm);margin-bottom:14px">这里收纳了项目参数修改、体检、营销与批量初始化工具；每项均标明了用途和是否消耗额度。</div>
      <div class="stack" style="gap:10px">
        <div class="card click" style="padding:12px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px" id="pt_edit">
          <div><b style="font-size:var(--fs-table)">${ico("gear")} 项目基础设置</b> <span class="pill ok" style="font-size:10px;margin-left:6px">免费</span>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:4px">修改片名、梗概（Logline）、目标平台、题材、分级与单集时长，仅保存配置，不会自动重跑</div></div>
          <span class="pill">修改</span></div>
        <div class="card click" style="padding:12px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px" id="pt_pipeline">
          <div><b style="font-size:var(--fs-table)">${ico("shield")} 19 项影视交付体检与剧本初始化</b> <span class="pill ok" style="font-size:10px;margin-left:6px">保护已有素材</span>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:4px">原「运行流水线」：仅校验 M1–M19 门禁并补齐第 1 集剧本/角色/分镜表，不生图、不覆盖已付费资产（适合精修创作者）</div></div>
          <span class="pill">执行</span></div>
        <div class="card click" style="padding:12px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px" id="pt_hit">
          <div><b style="font-size:var(--fs-table)">${ico("pulse")} 爆款结构体检</b> <span class="pill ok" style="font-size:10px;margin-left:6px">免费</span>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:4px">检测当前剧本的黄金 3 秒钩子、中点反转、爽点密度与卡点位置，找出拖沓场次</div></div>
          <span class="pill">进入</span></div>
        <div class="card click" style="padding:12px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px" id="pt_mkt">
          <div><b style="font-size:var(--fs-table)">${ico("sparkle")} 营销宣发素材</b> <span class="pill ok" style="font-size:10px;margin-left:6px">免费</span>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:4px">基于本剧信息生成抖音/红果/快手发布标题、钩子文案与宣发排期</div></div>
          <span class="pill">进入</span></div>
        <div class="card click" style="padding:12px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px;border-color:var(--line-strong)" id="pt_prod">
          <div><b style="font-size:var(--fs-table)">${ico("film")} 一键全流程（批量/演示）</b> <span class="pill gold" style="font-size:10px;margin-left:6px">会覆盖分镜</span>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:4px">一口气跑完 19 阶段 + 重建分镜 + 批量抽卡 + 组装时间线；<b>日常精修推荐按页面「5 步导航」逐步操作</b></div></div>
          <span class="pill gold">执行</span></div>
      </div>
    </div></div>`;
  document.body.appendChild(modal);
  const closeSelf = () => modal.remove();
  modal.querySelector("#pt_close").onclick = closeSelf;
  modal.onclick = (e) => { if (e.target === modal) closeSelf(); };
  modal.querySelector("#pt_edit").onclick = () => { closeSelf(); editProject(p); };
  modal.querySelector("#pt_pipeline").onclick = () => { closeSelf(); confirmRunPipeline(id); };
  modal.querySelector("#pt_hit").onclick = () => { closeSelf(); window._HIT_PROJECT = String(id); go("hits"); };
  modal.querySelector("#pt_mkt").onclick = () => { closeSelf(); window._MKT_PROJECT = String(id); go("marketing"); };
  modal.querySelector("#pt_prod").onclick = () => {
    closeSelf();
    confirmDialog(
      "确认执行「一键全流程」？",
      "这是一键批量初始化/演示操作，会连续执行多个阶段并覆盖已有分镜和候选图。",
      () => produceAll(id),
      "仍然执行全流程",
      [
        "<b>执行步骤：</b>19 阶段流水线 → 重建分镜表 → 批量抽卡候选 → 时间线组装。",
        "<b>覆盖警告：</b>当前已手动调整过的镜头参数和候选选图会被覆盖。",
        "<b>推荐做法：</b>如果你正在精修真实短剧，点「取消」并按页面 ①→⑤ 五步逐项操作更可控、更省额度。",
      ]
    );
  };
}
function editProject(p) {
  const curMin = Number(p.minutes || 2);
  const curEps = Number(p.episodes || 1);
  const minOpts = Array.from(new Set([1, 2, 3, 4, 5, 10, 22, 30, 45, curMin])).sort((a, b) => a - b);
  const modal = document.createElement("div"); modal.className = "modal"; modal.id = "pmmodal";
  modal.innerHTML = `<div class="box" style="max-width:580px">
    <div class="mhead"><h2>项目基础设置</h2><button class="btn ghost sm" id="pm_close">关闭</button></div>
    <div class="mbody"><div class="muted" style="font-size:var(--fs-sm);margin-bottom:12px">这里仅保存项目基础信息，<b>不会自动重跑</b>或消耗模型额度；如需让修改生效到剧本，保存后可按需点「运行流水线」或「AI 精写」。</div>
    <div class="stack">
      <label class="muted" style="font-size:var(--fs-meta)">片名</label><input id="e_title" value="${esc(p.title)}">
      <label class="muted" style="font-size:var(--fs-meta)">一句话梗概（Logline，建议 ≤120 字，决定剧本主线与门禁校验）</label><input id="e_logline" value="${esc(p.logline)}">
      <div class="row2">
        <div><label class="muted" style="font-size:var(--fs-meta)">目标发布平台（如 红果漫剧 / 抖音 / YouTube）</label><input id="e_platform" value="${esc(p.platform || "")}"></div>
        <div><label class="muted" style="font-size:var(--fs-meta)">题材类型（影响爆款结构体检配方）</label><input id="e_genre" value="${esc(p.genre || "")}"></div></div>
      <div class="row2">
        <div><label class="muted" style="font-size:var(--fs-meta)">内容分级（决定合规审核口径）</label><select id="e_rating">
          ${["全龄","12+","16+"].map(r => `<option ${r === p.rating ? "selected" : ""}>${r}</option>`).join("")}</select></div>
        <div><label class="muted" style="font-size:var(--fs-meta)">总分集数（1–600 · 短篇建议 1–3 集）</label><input id="e_episodes" type="number" min="1" max="600" value="${curEps}" data-orig="${curEps}"></div></div>
      <div class="row2">
        <div><label class="muted" style="font-size:var(--fs-meta)">单集目标时长（微短剧常用 1–3 分钟）</label><select id="e_minutes" data-orig="${curMin}">
          ${minOpts.map(m => `<option value="${m}" ${m === curMin ? "selected" : ""}>${m} 分钟/集</option>`).join("")}</select></div>
        <div></div></div>
      <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:6px">
        <button class="btn ghost" id="pm_cancel">取消</button>
        <button class="btn" onclick="saveProject(${p.id})">保存设置</button></div>
    </div></div></div>`;
  document.body.appendChild(modal);
  const closeSelf = () => modal.remove();
  modal.querySelector("#pm_close").onclick = closeSelf;
  modal.querySelector("#pm_cancel").onclick = closeSelf;
  modal.onclick = (e) => { if (e.target === modal) closeSelf(); };
}
async function saveProject(id) {
  const minEl = $("#e_minutes");
  const epsEl = $("#e_episodes");
  const newMin = parseInt(minEl.value, 10);
  const origMin = parseInt(minEl.dataset.orig || "0", 10);
  const newEps = epsEl ? parseInt(epsEl.value, 10) : 0;
  const origEps = epsEl ? parseInt(epsEl.dataset.orig || "0", 10) : 0;
  const body = { title: $("#e_title").value, logline: $("#e_logline").value,
    platform: $("#e_platform").value, genre: $("#e_genre").value,
    rating: $("#e_rating").value };
  if (newMin && newMin !== origMin) body.minutes = newMin;
  if (newEps && newEps !== origEps) body.episodes = newEps;
  try { await api("/api/dramas/" + id, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    closeModal(); toast("项目设置已保存"); viewProject(id);
  } catch (e) { toast("" + e.message); }
}
function pickEp(id, n) {
  CUR_EP = n;
  if (!["M2 剧本", "M4 分镜", "M5 摄影"].includes(CUR.stage)) CUR.stage = "M2 剧本";
  viewProject(id);
}
async function produceAll(id) {
  const b = $("#prodbtn") || $("#ws_primary_btn") || $("#runbtn");
  const orig = b ? b.innerHTML : "";
  if (b) b.disabled = true;
  const t0 = Date.now();
  toast("一键全流程已启动，请稍候…");
  const tick = setInterval(() => { if (b) b.textContent = "全流程制作中… " + Math.round((Date.now() - t0) / 1000) + "s"; }, 500);
  try { const r = await api("/api/dramas/" + id + "/produce", { method: "POST" });
    toast("完成：" + r.stages_passed + "/" + r.stages_total + " 阶段 · " + r.shots + " 镜 · 成片 " + r.total_duration + "s");
    CUR.stage = "M4 分镜"; viewProject(id);
  } catch (e) { toast("" + e.message); }
  clearInterval(tick);
  if (b) { b.disabled = false; b.innerHTML = orig || (ico("play") + " 运行流水线"); }
}
async function runPipeline(id) {
  const b = $("#ws_primary_btn") || $("#runbtn");
  if (b) b.disabled = true;
  const t0 = Date.now();
  const tick = setInterval(() => { if (b) b.textContent = "运行中… " + Math.round((Date.now() - t0) / 1000) + "s"; }, 500);
  try {
    const r = await api("/api/dramas/" + id + "/run", { method: "POST" });
    const lm = r.llm_metrics || {};
    if (lm.real_llm) {
      toast(`第 1 集 AI 剧本与连续分镜已就绪（${r.summary.passed}/${r.summary.total}），可点「⚡ 一键自动制作本集」继续出图/配音/视频`);
    } else if (lm.fallback_reason) {
      toast("⚠ 大模型调用回退为骨架草稿：" + lm.fallback_reason);
    } else {
      toast("流水线完成 " + r.summary.passed + "/" + r.summary.total);
    }
    viewProject(id);
  } catch (e) { toast("" + e.message); if (b) { b.disabled = false; b.innerHTML = ico("play") + " 运行流水线"; } }
  finally { clearInterval(tick); }
}

