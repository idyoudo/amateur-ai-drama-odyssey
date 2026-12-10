// AADO Studio Core: state, API client, theme/toast/modal, auth, SVG icons & shell
/* AADO 控制台 SPA —— 路由 / 项目工作台 / 阶段步骤条 / 资产网格 */
const TK = "aado_token";
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isMediaUrl = u => /^(https?:\/\/|\/media\/)/i.test(u || "");
const hasToken = () => !!localStorage.getItem(TK);

/* 19 个模块阶段的展示元数据（与后端 pipeline 的 stage 名对应） */
/* AADO 五段流程（Development→Delivery） */
const SEGMENTS = [
  ["Development 开发", ["M1 立项", "M2 剧本"]],
  ["Pre-production 前期", ["M3 选角", "M4 分镜"]],
  ["Production 制作", ["M5 摄影", "M6 一致性", "M7 配音", "M8 配乐"]],
  ["Post 后期", ["M9 剪辑", "M11 母版", "M19 VFX"]],
  ["Delivery 交付", ["M10 门禁", "M12 交付", "M14 成本", "M15 存储", "M16 协作", "M17 供应商", "M18 合规", "M13 任务"]],
];
const STAGES = [
  ["M1 立项", "立项", "doc"], ["M2 剧本", "剧本", "doc"], ["M3 选角", "选角", "face"],
  ["M4 分镜", "分镜", "frame"], ["M5 摄影", "摄影", "film"], ["M6 一致性", "一致性", "users"],
  ["M7 配音", "配音", "wave"], ["M8 配乐", "配乐", "music"], ["M9 剪辑", "剪辑", "scissors"],
  ["M10 门禁", "门禁", "gate"], ["M11 母版", "母版", "master"], ["M12 交付", "交付", "box"],
  ["M14 成本", "成本", "pulse"], ["M15 存储", "存储", "layers"], ["M16 协作", "协作", "users"],
  ["M17 供应商", "供应商", "route"], ["M18 合规", "合规", "scales"], ["M19 VFX", "VFX", "sparkle"],
  ["M13 任务", "任务", "clock"],
];

/* ---------- 请求 ---------- */
/* C8：GET 请求短 TTL 缓存 + 在途去重；写操作后整体失效 */
const _apiCache = new Map();
const _apiInflight = new Map();
const API_TTL_MS = 2500;
const API_TIMEOUT_MS = 25000;
const API_LONG_TIMEOUT_MS = 240000;
function apiErrorText(d, status) {
  const det = d && d.detail;
  if (typeof det === "string") return det;
  if (det) return JSON.stringify(det);
  return "HTTP " + status;
}
async function api(path, opt) {
  opt = opt || {};
  const method = (opt.method || "GET").toUpperCase();
  if (method === "GET") {
    const hit = _apiCache.get(path);
    if (hit && Date.now() - hit.t < API_TTL_MS) return hit.v;
    if (_apiInflight.has(path)) return _apiInflight.get(path);
  }
  const timeoutMs = opt.timeoutMs || (method === "GET" ? API_TIMEOUT_MS : API_LONG_TIMEOUT_MS);
  const fetchOpt = Object.assign({}, opt);
  delete fetchOpt.timeoutMs;
  const baseHeaders = Object.assign({}, opt.headers || {});
  const hasCT = Object.keys(baseHeaders).some(k => k.toLowerCase() === "content-type");
  if (!hasCT && typeof opt.body === "string") baseHeaders["Content-Type"] = "application/json";
  fetchOpt.headers = Object.assign(baseHeaders, hasToken() ? { Authorization: "Bearer " + localStorage.getItem(TK) } : {});
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  const p = (async () => {
    let r;
    try { r = await fetch(path, Object.assign({}, fetchOpt, { signal: ctrl.signal })); }
    catch (e) {
      if (e && e.name === "AbortError") throw new Error("请求超时（" + Math.round(timeoutMs / 1000) + " 秒），请重试");
      throw new Error("网络错误，请检查服务是否运行");
    } finally { clearTimeout(timer); }
    if (r.status === 401) { logout(); throw new Error("未授权"); }
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(apiErrorText(d, r.status));
    return d;
  })();
  if (method === "GET") {
    _apiInflight.set(path, p);
    try {
      const v = await p;
      _apiCache.set(path, { t: Date.now(), v });
      return v;
    } finally { _apiInflight.delete(path); }
  }
  _apiCache.clear();           // 写操作后失效全部缓存
  _apiInflight.clear();
  return p;
}
function skeleton(n) {
  const m = $("#main");
  if (!m) return;
  m.innerHTML = `<div class="topbar"><div class="skeleton" style="width:180px;height:20px"></div></div>
    <div class="view"><div class="skeleton" style="width:120px;height:16px"></div>
    <div class="cards">${Array.from({length: n || 6}, () => '<div class="skeleton card"></div>').join("")}</div></div>`;
}
const _THEME_MQ = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
function resolvedTheme(mode) {
  const m = mode || localStorage.getItem("aado_theme") || "light";
  if (m === "system") return (_THEME_MQ && _THEME_MQ.matches) ? "dark" : "light";
  return m === "dark" ? "dark" : "light";
}
function applyTheme() {
  const mode = localStorage.getItem("aado_theme") || "light";
  const eff = resolvedTheme(mode);
  document.body.classList.toggle("dark", eff === "dark");
  document.documentElement.dataset.themeMode = mode;
  const tb = $("#side_theme_btn");
  if (tb) {
    tb.innerHTML = ico(eff === "dark" ? "sun" : "moon");
    tb.title = eff === "dark" ? "切换到浅色主题" : "切换到深色主题";
  }
}
if (_THEME_MQ && _THEME_MQ.addEventListener) {
  _THEME_MQ.addEventListener("change", () => {
    if ((localStorage.getItem("aado_theme") || "light") === "system") applyTheme();
  });
}
function setTheme(mode) {
  const m = ["light", "dark", "system"].includes(mode) ? mode : "light";
  localStorage.setItem("aado_theme", m);
  applyTheme();
  const lbl = { light: "浅色 Light", dark: "深色 Dark", system: "跟随系统 System" }[m];
  toast("外观主题已切换：" + lbl);
  if (window._CURRENT_VIEW === "settings") renderSettingsView();
}
function toggleTheme() {
  const cur = resolvedTheme();
  setTheme(cur === "dark" ? "light" : "dark");
}
document.addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && (e.key === "k" || e.key === "K")) { e.preventDefault(); openCommand(); return; }
  if (e.key === "Escape") { const ms = $$(".modal"); if (ms.length) ms[ms.length - 1].remove(); }
  if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || "")) {
    const s = $("#psearch"); if (s) { e.preventDefault(); s.focus(); }
  }
});
function confirmDialog(title, desc, onOk, okLabel, bullets) {
  const m = document.createElement("div"); m.className = "modal"; m.id = "cfm_" + Date.now();
  const list = Array.isArray(bullets) && bullets.length
    ? `<ul style="margin:0 0 16px;padding-left:18px;font-size:var(--fs-sm);line-height:1.75;color:var(--ink-2)">${bullets.map(b => `<li>${b}</li>`).join("")}</ul>`
    : "";
  m.innerHTML = `<div class="box" style="max-width:480px">
    <div class="mhead"><h2>${esc(title)}</h2><button class="btn ghost sm" id="cfm_x">取消</button></div>
    <div class="mbody">${desc ? `<div class="muted" style="margin-bottom:12px;line-height:1.7">${esc(desc)}</div>` : ""}${list}
      <div style="display:flex;gap:10px;justify-content:flex-end">
        <button class="btn ghost" id="cfm_cancel">取消</button>
        <button class="btn" id="cfm_ok">${esc(okLabel || "确认执行")}</button></div></div></div>`;
  document.body.appendChild(m);
  const closeSelf = () => m.remove();
  m.querySelector("#cfm_x").onclick = closeSelf;
  m.querySelector("#cfm_cancel").onclick = closeSelf;
  m.onclick = (e) => { if (e.target === m) closeSelf(); };
  m.querySelector("#cfm_ok").onclick = () => { closeSelf(); onOk(); };
}
function toast(msg, level) {
  let t = $("#toast"); if (t) t.remove();
  t = document.createElement("div"); t.id = "toast"; t.className = "toast"; t.textContent = msg;
  if (level === "bad") { t.style.borderColor = "var(--bad)"; t.style.color = "var(--bad)"; }
  else if (level === "ok") { t.style.borderColor = "var(--ok)"; }
  document.body.appendChild(t); setTimeout(() => t.remove(), level === "bad" ? 3600 : 2200);
}

/* ---------- 鉴权 ---------- */
function logout() { localStorage.removeItem(TK); renderLogin(); }
function renderLogin() {
  applyTheme();
  const isDark = resolvedTheme() === "dark";
  document.body.innerHTML = `<div class="login-split">
    <section class="login-hero">
      <div class="brand"><div class="mark">${ico("film")}</div>
        <div><div class="name">AADO Studio</div><div class="sub">AMATEUR AI DRAMA ODYSSEY</div></div></div>
      <div>
        <h1>从十万字长篇小说<br>到 500 集电影级竖屏短剧</h1>
        <p style="margin-top:14px">面向商业爆款与工业长篇的下一代 AI 制片工作台：确定性分季规划、AI 导演连续分镜、五维商业留存打分与四轨电影声画合成一体化闭环。</p>
        <div class="login-hero-list">
          <div class="login-hero-item">${ico("sparkle")}<span>黄金 3 秒开炸 + 五维留存评分 + 强断章卡点引擎</span></div>
          <div class="login-hero-item">${ico("shield")}<span>Show Bible 画风母锁 · 场景锚点 · Q1–Q6 成本止血门禁</span></div>
          <div class="login-hero-item">${ico("layers")}<span>20 万字 → 500 集 Arc 编排 · O(1) 滚动记忆 · 预算熔断续跑</span></div>
        </div>
      </div>
      <div class="muted" style="font-size:var(--fs-meta)">AADO Industrial Short-Drama Pipeline · 24fps · 4-Track Mastering</div>
    </section>
    <section class="login-panel">
      <button class="icon-btn" id="login_theme_btn" style="position:absolute;top:20px;right:20px" title="切换深浅色主题" onclick="toggleTheme();renderLogin()">${ico(isDark ? "sun" : "moon")}</button>
      <form class="login-card" id="lf">
        <div style="margin-bottom:24px">
          <h2 style="margin:0 0 6px;font-size:20px;letter-spacing:-.02em">登录制片工作台</h2>
          <p class="muted" style="margin:0;font-size:var(--fs-sm)">输入团队账号以进入项目、资产库与 500 集生产控制台</p>
        </div>
        <div style="display:flex;flex-direction:column;gap:14px">
          <label class="fld"><small>用户名</small><input name="username" placeholder="请输入用户名" value="admin" autocomplete="username" required></label>
          <label class="fld"><small>密码</small>
            <div style="position:relative;display:flex;align-items:center">
              <input name="password" id="lf_pw" type="password" placeholder="请输入密码" autofocus autocomplete="current-password" required style="padding-right:38px">
              <button type="button" class="icon-btn" id="lf_eye" style="position:absolute;right:4px;border:0;background:transparent" title="显示/隐藏密码">${ico("eye")}</button>
            </div>
          </label>
          <div id="lerr" class="hide" style="padding:8px 10px;border-radius:var(--radius);background:var(--bad-soft);border:1px solid var(--bad-line);color:var(--bad);font-size:var(--fs-sm)"></div>
          <button class="btn" type="submit" style="width:100%;height:38px;margin-top:4px">进入工作台</button>
        </div>
      </form>
    </section>
  </div>`;
  const eye = $("#lf_eye"), pw = $("#lf_pw");
  if (eye && pw) eye.onclick = () => { pw.type = pw.type === "password" ? "text" : "password"; };
  $("#lf").onsubmit = async e => {
    e.preventDefault(); const f = new FormData(e.target);
    const btn = e.target.querySelector("button[type=submit]");
    const err = $("#lerr");
    if (err) err.classList.add("hide");
    if (btn) { btn.disabled = true; btn.innerHTML = `<span class="spin"></span>正在验证…`; }
    try {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: f.get("username"), password: f.get("password") }) });
      if (r.ok) { const d = await r.json(); localStorage.setItem(TK, d.token); boot(); }
      else { if (err) { err.classList.remove("hide"); err.textContent = "用户名或密码错误，请重试"; } }
    } finally {
      if (btn && $("#lf")) { btn.disabled = false; btn.textContent = "进入工作台"; }
    }
  };
}

/* ---------- SVG 图标（无 emoji，线宽统一） ---------- */
const ICONS = {
  home:'<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/>',
  film:'<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>',
  sparkle:'<path d="M12 3v4M12 17v4M3 12h4M17 12h4"/><path d="M12 8.5 13.6 12 12 15.5 10.4 12z"/><circle cx="12" cy="12" r="1.4"/>',
  lab:'<path d="M9 3h6M10 3v6l-4.5 8.2A2 2 0 0 0 7.3 21h9.4a2 2 0 0 0 1.8-2.8L14 9V3"/><path d="M7.5 15h9"/>',
  list:'<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1.2"/><circle cx="3.5" cy="12" r="1.2"/><circle cx="3.5" cy="18" r="1.2"/>',
  sliders:'<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  gear:'<circle cx="12" cy="12" r="3.2"/><path d="M12 2.5v2.4M12 19.1v2.4M4.2 7l2.1 1.2M17.7 15.8l2.1 1.2M4.2 17l2.1-1.2M17.7 8.2l2.1-1.2"/>',
  play:'<path d="M7 4.5 19 12 7 19.5z"/>',
  download:'<path d="M12 3v12M7.5 10.5 12 15l4.5-4.5M4 20h16"/>',
  shield:'<path d="M12 3 5 6v6c0 4.2 3 7.6 7 9 4-1.4 7-4.8 7-9V6z"/><path d="M9.2 12l2 2 3.6-3.6"/>',
  check:'<path d="M4.5 12.5 10 18 19.5 6.5"/>',
  x:'<path d="M6 6l12 12M18 6 6 18"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  face:'<circle cx="12" cy="12" r="9"/><path d="M9 10h.01M15 10h.01M8.5 15c1 1 2.2 1.5 3.5 1.5S14.5 16 15.5 15"/>',
  frame:'<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M3.5 14.5h17"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/>',
  layers:'<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  pulse:'<path d="M3 12h4l2.5-6 4 12 2.5-6h5"/>',
  box:'<path d="M12 3 4 7v10l8 4 8-4V7z"/><path d="M4 7l8 4 8-4M12 11v10"/>',
  users:'<circle cx="9" cy="8" r="3"/><path d="M3.5 20a5.5 5.5 0 0 1 11 0"/><path d="M16 5.5a3 3 0 0 1 0 5.8M17 20a5.5 5.5 0 0 0-2-4.2"/>',
  scales:'<path d="M12 4v16M7 20h10M6 7h12M6 7 3.5 13h5zM18 7l-2.5 6h5z"/>',
  wand:'<path d="M4 20 15 9M14 4l1 2 2 1-2 1-1 2-1-2-2-1 2-1zM19 12l.7 1.3L21 14l-1.3.7L19 16l-.7-1.3L17 14l1.3-.7z"/>',
  doc:'<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 13h6M9 17h6"/>',
  music:'<circle cx="7" cy="17.5" r="2.5"/><circle cx="17" cy="15.5" r="2.5"/><path d="M9.5 17.5V7l10-2v10.5"/>',
  wave:'<path d="M3 12h2l2-5 3 10 3-7 2 4h6"/>',
  scissors:'<circle cx="6.5" cy="7" r="2.5"/><circle cx="6.5" cy="17" r="2.5"/><path d="M8.7 8.7 20 18M8.7 15.3 20 6"/>',
  gate:'<path d="M5 21V6l7-3 7 3v15"/><path d="M9 21v-6h6v6"/>',
  master:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18M7 5v4M11 5v4M15 5v4"/>',
  inbox:'<path d="M3 12h5l1.5 3h5L16 12h5"/><path d="M4 5h16l1 7v6H3v-6z"/>',
  route:'<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8.5 6h5a4 4 0 0 1 4 4v5.5"/>',
  cap:'<path d="M3 8.5 12 4l9 4.5-9 4.5z"/><path d="M7 11v5c0 1.5 2.2 3 5 3s5-1.5 5-3v-5"/><path d="M21 9.5V15"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/>',
  moon:'<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
  monitor:'<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
  logout:'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
  eye:'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/>',
  refresh:'<path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/>',
};
function ico(name, cls) {
  const p = ICONS[name] || ICONS.box;
  return `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" ` +
    `stroke-linecap="round" stroke-linejoin="round" style="vertical-align:-2px;flex-shrink:0"${cls ? ` class="${cls}"` : ""}>${p}</svg>`;
}

/* ---------- 外壳（核心导航菜单，独立呈现调用日志分析模块） ---------- */
const NAV = [
  ["制作", [["overview","概览","home"],["projects","项目","film"],["assets","资产库","layers"],["playground","试片台","lab"]]],
  ["系统", [["models","模型与预算","sliders"],["model-logs","调用日志","pulse"],["settings","设置与团队","gear"]]],
];
function shell(active) {
  let sb = $("#sidebar");
  let main = $("#main");
  if (!sb || !main) {
    document.body.innerHTML = `<aside class="sidebar" id="sidebar">
        <div class="brand"><div class="mark">${ico("film")}</div>
          <div><div class="name">AADO</div><div class="sub">Drama Odyssey</div></div></div>
        <nav class="nav">${NAV.map(([sec, items]) => `<div class="nav-sec">
          <div class="nav-label">${sec}</div>
          ${items.map(([id, l, ic]) => `<div class="nav-item ${id === active ? "on" : ""}" data-go="${id}">${ico(ic)}<span>${l}</span></div>`).join("")}
        </div>`).join("")}</nav>
        <div class="side-foot">
          <div class="dotline" style="margin-bottom:8px"><i class="dot ok"></i><span>引擎在线 · 4轨母版</span></div>
          <div class="side-foot-user">
            <button type="button" class="side-user-btn" onclick="go('settings')" title="账户与外观设置">
              <span class="avatar" id="side_av">A</span>
              <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
                <b id="side_uname" style="display:block;font-size:var(--fs-sm);color:var(--ink);font-weight:500">admin</b>
                <span id="side_urole" style="display:block;font-size:11px;color:var(--dim)">制片工作台</span>
              </span>
            </button>
            <button type="button" class="icon-btn" id="side_theme_btn" onclick="toggleTheme()" title="切换深浅色主题">${ico(resolvedTheme() === "dark" ? "sun" : "moon")}</button>
          </div>
        </div>
      </aside>
      <div class="main" id="main"></div>`;
    sb = $("#sidebar");
    main = $("#main");
    $$("#sidebar [data-go]").forEach(el => el.onclick = () => go(el.dataset.go));
    api("/api/auth/me").then(me => {
      if (!me) return;
      window._ME = me;
      const un = $("#side_uname"), ur = $("#side_urole"), av = $("#side_av");
      if (un) un.textContent = me.username || "admin";
      if (ur) ur.textContent = me.role_label || me.role || "制片工作台";
      if (av) av.textContent = String(me.username || "A").slice(0, 1).toUpperCase();
    }).catch(() => {});
  } else {
    $$(".modal").forEach(m => m.remove());
    sb.classList.remove("open");
    $$("#sidebar [data-go]").forEach(el => el.classList.toggle("on", el.dataset.go === active));
    main.scrollTop = 0;
  }
  const onEl = sb && sb.querySelector(".nav-item.on");
  if (onEl && typeof onEl.scrollIntoView === "function") {
    onEl.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
}
function setMain(html, wide) {
  const m = $("#main");
  if (!m) return;
  let top = String(html.top || "");
  const helpBtn = `<button class="help-btn bell-btn" title="待办与通知" id="bell" onclick="openNotifications()">${ico("pulse")}<span class="bell-count hide" id="bellcount"></span></button>` +
    `<button class="btn ghost sm" title="查看操作教程、模型配置与字段说明" onclick="openLearnMenu()">${ico("doc")} 教程与帮助</button>`;
  if (top.includes("</div>")) {
    const i = top.lastIndexOf("</div>");
    top = top.slice(0, i) + helpBtn + top.slice(i);
  } else {
    top = `<div class="right">${helpBtn}</div>` + top;
  }
  const title = html.title ? `<span class="topbar-title">${html.title}</span>` : "";
  const leading = `<div class="topbar-leading">${title}${html.left || ""}</div>`;
  m.innerHTML = `<div class="topbar">${leading}${top}</div><div class="view ${wide ? "wide" : ""}">${html.body}</div>`;
  refreshBell();
}
let _bellCache = { t: 0, count: 0 };
async function refreshBell(force) {
  const el = $("#bellcount");
  if (!force && _bellCache.t && Date.now() - _bellCache.t < 15000) {
    if (el) {
      if (_bellCache.count > 0) { el.textContent = _bellCache.count > 99 ? "99+" : _bellCache.count; el.classList.remove("hide"); }
      else el.classList.add("hide");
    }
    return;
  }
  try {
    const d = await api("/api/notifications");
    _bellCache = { t: Date.now(), count: d.count || 0 };
    if (!el) return;
    if (d.count > 0) { el.textContent = d.count > 99 ? "99+" : d.count; el.classList.remove("hide"); }
    else el.classList.add("hide");
  } catch (e) {
    const b = $("#bell");
    if (b) b.title = "待办加载失败：" + e.message + "（点击重试）";
  }
}
async function openNotifications() {
  let d; try { d = await api("/api/notifications"); } catch (e) { return toast("加载失败：" + e.message); }
  const modal = document.createElement("div"); modal.className = "modal"; modal.id = "notifmodal";
  const items = d.items || [];
  modal.innerHTML = `<div class="box" style="max-width:560px">
    <div class="mhead"><h2>待办与通知</h2><button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody">
      ${items.length ? items.map(it => `<div class="notif-item" onclick="closeModal();go('project:${it.link_project}')">
        <span class="pill ${it.severity === "bad" ? "bad" : "gold"}">${esc(it.title)}</span>
        <div class="notif-detail">${esc(it.detail)}</div></div>`).join("")
        : `<div class="empty">${ico("check")}<div>没有待办，一切正常</div></div>`}
    </div></div>`;
  document.body.appendChild(modal);
}
function openLearnMenu() {
  const modal = document.createElement("div"); modal.className = "modal"; modal.id = "learnmodal";
  const items = [
    ["guide", "doc", "新手 5 步落地指南", "从导入小说到导出剪映成片，按业务顺序一步步上手"],
    ["model-guide", "sliders", "模型与百炼 API 设置指南", "一个百炼 Key 跑通剧本、生图、视频与配音的方法"],
    ["academy", "cap", "短剧制作课程", "黄金 3 秒钩子、中点反转、镜头语言与人物弧光技巧"],
    ["videos", "play", "实操视频课", "分步骤界面演示与成片剪辑示范"],
  ];
  modal.innerHTML = `<div class="box" style="max-width:560px">
    <div class="mhead"><h2>教程与帮助</h2><button class="btn ghost sm" id="lm_close">关闭</button></div>
    <div class="mbody">
      <div class="muted" style="font-size:var(--fs-sm);margin-bottom:14px">不熟悉按钮或制作流程？挑一个对应指南查看，不会影响当前项目数据。</div>
      <div class="stack" style="gap:10px">
        ${items.map(([r, ic, t, d]) => `<div class="card click" style="padding:12px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px" data-lgo="${r}">
          <div><b style="font-size:var(--fs-table)">${ico(ic)} ${esc(t)}</b>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:4px">${esc(d)}</div></div>
          <span class="pill">打开</span></div>`).join("")}
        <div class="card click" style="padding:12px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px" id="lm_help">
          <div><b style="font-size:var(--fs-table)">${ico("list")} 专业模块字段手册（M1–M19）</b>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:4px">查看每个影视模块、参数与质量门禁的详细含义</div></div>
          <span class="pill">查看</span></div>
      </div>
    </div></div>`;
  document.body.appendChild(modal);
  const closeSelf = () => modal.remove();
  modal.querySelector("#lm_close").onclick = closeSelf;
  modal.onclick = (e) => { if (e.target === modal) closeSelf(); };
  modal.querySelectorAll("[data-lgo]").forEach(el => {
    el.onclick = () => { closeSelf(); go(el.dataset.lgo); };
  });
  modal.querySelector("#lm_help").onclick = () => { closeSelf(); openHelp(); };
}
/* E1：hash 深链（#/project/12/M4%20%E5%88%86%E9%95%9C），刷新/分享/前进后退不丢视图 */
const ROUTE_NAMES = new Set(["guide", "overview", "projects", "project", "new-project", "hits", "hit-analyze", "assets", "subtitles", "templates", "playground", "distribution", "reviews", "settlements", "marketing", "jobs", "tools", "team", "models", "model-logs", "model-add", "model-guide", "academy", "videos", "help", "settings"]);
const SKELETON_ROUTES = new Set(["overview", "projects", "project", "new-project", "hits", "hit-analyze", "assets", "subtitles", "templates", "playground", "distribution", "reviews", "settlements", "marketing", "jobs", "team", "models", "model-logs"]);
let _settingHash = false;
function hashFor(name, param, stage) {
  if (name === "project") return "#/project/" + encodeURIComponent(param) + (stage ? "/" + encodeURIComponent(stage) : "");
  if (name === "model-add") return "#/model-add/" + encodeURIComponent(param || "");
  return "#/" + encodeURIComponent(name);
}
function decodePart(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }
function parseHash() {
  const raw = String(location.hash || "").replace(/^#\/?/, "");
  if (!raw) return { name: "overview" };
  const parts = raw.split("/").map(decodePart);
  if (parts[0] === "project") {
    if (!parts[1]) return { name: "__notfound" };
    return { name: "project", param: parts[1], stage: parts[2] || null };
  }
  if (parts[0] === "model-add") {
    if (!parts[1]) return { name: "__notfound" };
    return { name: "model-add", param: parts[1] };
  }
  if (ROUTE_NAMES.has(parts[0])) return { name: parts[0] };
  return { name: "__notfound" };
}
function syncHash(h) {
  if (location.hash === h) return;
  _settingHash = true;
  location.hash = h;
}
function replaceHash(h) {
  if (location.hash === h) return;
  try { history.replaceState(null, "", h); } catch (e) {}
}
function viewError(e, retry) {
  const msg = (e && e.message) ? e.message : String(e);
  setMain({
    title: "出错了",
    body: `<div class="card empty">${esc(msg)}<div style="margin-top:16px"><button class="btn" id="retrybtn">重试</button></div></div>`,
  });
  const btn = $("#retrybtn"); if (btn && retry) btn.onclick = retry;
}
async function go(route) {
  const parts = String(route).split(":");
  const name = parts[0], param = parts[1];
  syncHash(hashFor(name, param));
  try { return await navigate(name, param); }
  catch (e) { viewError(e, () => go(route)); }
}
async function navigate(name, param) {
  stopJobsPoll();
  if (name === "__notfound") {
    shell("overview");
    setMain({
    title: "页面未找到",
      body: `<div class="card empty">${ico("x")}<div>没有这个页面</div>
        <div class="muted" style="font-size:var(--fs-sm);margin-top:4px">检查地址，或回到概览继续操作</div>
        <div style="margin-top:16px"><button class="btn" onclick="go('overview')">回到概览</button></div></div>`,
    });
    return;
  }
  shell(name === "project" || name === "new-project" ? "projects"
    : name === "hit-analyze" ? "hits"
      : (name === "model-add" || name === "model-guide") ? "models" : name);
  if (SKELETON_ROUTES.has(name)) skeleton();
  return routeView(name, param);
}
async function routeView(name, param) {
  if (name === "guide") return viewGuide();
  if (name === "overview") return viewOverview();
  if (name === "projects") return viewProjects();
  if (name === "project") return viewProject(param);
  if (name === "new-project") return viewProjectCreate();
  if (name === "hits") return viewHits();
  if (name === "hit-analyze") return viewHitAnalyze();
  if (name === "assets") return viewAssets();
  if (name === "subtitles") return viewSubtitles();
  if (name === "templates") return viewTemplates();
  if (name === "playground") return viewPlayground();
  if (name === "distribution") return viewDistribution();
  if (name === "reviews") return viewReviews();
  if (name === "settlements") return viewSettlements();
  if (name === "marketing") return viewMarketing();
  if (name === "jobs") return viewJobs();
  if (name === "tools") return viewTools();
  if (name === "team") return viewTeam();
  if (name === "models") return viewModels();
  if (name === "model-logs") return viewModelLogs();
  if (name === "model-add") return viewModelAdd(param);
  if (name === "model-guide") return viewModelGuide();
  if (name === "academy") return viewAcademy();
  if (name === "videos") return viewVideos();
  if (name === "help") return viewHelp();
  if (name === "settings") return viewSettings();
  return navigate("__notfound");
}
window.addEventListener("hashchange", () => {
  if (_settingHash) { _settingHash = false; return; }
  if (!hasToken()) return renderLogin();
  const r = parseHash();
  if (r.name === "project") CUR.stage = r.stage || null;
  const retry = () => navigate(r.name, (r.name === "project" || r.name === "model-add") ? r.param : undefined);
  retry().catch(viewError);
});

