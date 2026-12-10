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
          <div id="lerr" class="hide" style="padding:8px 10px;border-radius:var(--radius-sm);background:var(--bad-soft);border:1px solid var(--bad-line);color:var(--bad);font-size:var(--fs-sm)"></div>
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

/* ---------- 项目工作台 ---------- */
let CUR = { id: null, stage: null };
let CUR_EP = 1;
async function viewProject(id) {
  if (CUR.id !== null && String(CUR.id) !== String(id)) CUR_EP = 1;
  CUR.id = id;
  let p;
  try { p = await api("/api/dramas/" + id); }
  catch (e) {
    setMain({
      title: "项目未找到",
      body: `<div class="card empty">${esc(e.message)}<div style="margin-top:16px"><button class="btn" onclick="go('projects')">返回项目列表</button></div></div>`,
    });
    return;
  }
  if (CUR_EP > (p.episodes || 1) || CUR_EP < 1) CUR_EP = 1;
  const run = p.last_run;
  CUR.spec = p.delivery_spec || {};
  CUR.source_meta = p.source_meta || {};
  CUR.title = p.title || "";
  CUR.project = p;
  const stages = (run && run.stages) || [];
  const byName = {}; stages.forEach(s => byName[s.stage] = s);
  const pStages = p.progress_stages || [];
  const stByKey = {};
  pStages.forEach(s => { stByKey[s.key] = s; });
  if (!CUR.stage || !STAGES.some(s => s[0] === CUR.stage)) {
    CUR.stage = ((stByKey.video || {}).pct || 0) > 0 ? "M5 摄影" : "M2 剧本";
  }

  const stepCard = (name) => {
    const code = (name.match(/^M\d+/) || [""])[0] || name;
    const title = name.replace(/^M\d+\s*/, "") || name;
    const st = byName[name];
    const cls = st ? (st.status === "passed" ? "ok" : "bad") : "";
    const txt = st ? (st.status === "passed" ? "通过" : "失败") : "0% · 待运行";
    return `<div class="step ${CUR.stage === name ? "on" : ""}" onclick="pickStage('${name}')">
      <div class="n">${esc(code)}</div><div class="t">${esc(title)}</div>
      <div class="s">${st ? `<i class="dot ${cls}"></i> ${txt}` : txt}</div></div>`;
  };
  const stepper = SEGMENTS.map(([seg, mods]) => `<div style="margin-bottom:12px">
      <div style="font-size:var(--fs-meta);color:var(--accent);letter-spacing:.5px;margin-bottom:6px">${seg}</div>
      <div class="stepper">${mods.map(stepCard).join("")}</div></div>`).join("");

  const passed = run ? run.summary.passed : 0, total = 19;
  const dur = fmtDur(p.episode_seconds || (p.minutes || 30) * 60);
  const totalDur = fmtDur(p.total_duration_sec || (p.episodes || 6) * (p.episode_seconds || (p.minutes || 30) * 60));
  const aspect = (p.delivery_spec || {}).master || "";
  const sm = p.source_meta || {};
  const pct = Number(p.progress_pct || 0);
  const u = p.usage || {};
  const srcRow = sm.type === "novel" ? `<div class="k">改编来源</div><div>《${esc(sm.title || p.title)}》${
    sm.author ? " · " + esc(sm.author) : ""}${sm.words_wan ? " · 原作 " + esc(sm.words_wan) + " 万字" : ""}${
    sm.chapters ? " / " + esc(sm.chapters) + " 章" : ""}${sm.filename ? " · " + esc(sm.filename) : ""}</div>`
    : `<div class="k">创作来源</div><div>原创剧本</div>`;

  const totalEps = Math.max(1, Number(p.episodes || 6));
  const coreStages = new Set(["M2 剧本", "M3 选角", "M4 分镜", "M5 摄影", "M14 成本"]);
  const openAllStages = !coreStages.has(CUR.stage);
  const tabBtn = (stage, label, badgeId, badgeHtml) => {
    const on = CUR.stage === stage;
    return `<button class="btn ${on ? "" : "ghost"} sm" style="gap:6px" onclick="pickStage('${stage}')">${label}${badgeId ? `<span id="${badgeId}">${badgeHtml || ""}</span>` : (badgeHtml || "")}</button>`;
  };
  const isUntouched = !(Number(p.scripts_total || 0) > 0);
  setMain({
    title: esc(p.title),
    top: `<div class="right">
        <button class="btn ${isUntouched ? "ghost " : ""}sm" id="kitbtn" title="免费打包下载当前第 ${CUR_EP} 集剧本、SRT 字幕、已生成图片/视频/配音清单">${ico("download")} 导出第 ${CUR_EP} 集剪辑包</button>
        <button class="btn ${isUntouched ? "" : "ghost "}sm" id="runbtn" title="校验 19 项门禁并补齐缺失分集（保护已有真实素材，点击先确认）">${ico("play")} ${isUntouched ? "开始制作 · 运行流水线" : "运行流水线"}</button>
        <button class="btn ghost sm" id="morebtn" title="项目设置、结构体检、营销素材与一键全流程">${ico("gear")} 设置与工具</button></div>`,
    body: `
    <!-- 紧凑业务导航栏：首屏 80% 面积直接留给视频 / 分镜图 / 角色 / 剧本 -->
    <div class="card" style="padding:12px 14px;margin-bottom:14px">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <button class="btn ghost sm" style="padding:0 8px" ${CUR_EP <= 1 ? "disabled" : ""} onclick="pickEp(${id},${Math.max(1, CUR_EP - 1)})" title="上一集">◀</button>
          <select id="ep_select" style="height:32px;padding:0 10px;width:auto;min-width:136px;font-size:var(--fs-sm);font-weight:600" onchange="pickEp(${id}, parseInt(this.value, 10))">
            ${Array.from({ length: totalEps }, (_, i) => i + 1).map(n => `<option value="${n}" ${n === CUR_EP ? "selected" : ""}>第 ${n} 集</option>`).join("")}
          </select>
          <button class="btn ghost sm" style="padding:0 8px" ${CUR_EP >= totalEps ? "disabled" : ""} onclick="pickEp(${id},${Math.min(totalEps, CUR_EP + 1)})" title="下一集">▶</button>
          ${tabBtn("M2 剧本", "剧本", "tab_sc_cnt", "")}
          ${tabBtn("M4 分镜", "分镜图", "tab_kf_cnt", "")}
          ${tabBtn("M5 摄影", "视频与配音", "tab_vid_cnt", "")}
        </div>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <button class="btn ghost sm" onclick="openBatchStudio(${id})" title="500集分季规划与可恢复批次生产">${ico("layers")} 分季与批次工厂</button>
          <span class="muted" style="font-size:11px;margin-right:2px">全剧：</span>
          ${tabBtn("M3 选角", `角色定妆 <span class="muted" style="font-size:11px">${p.characters_locked || 0}/${p.characters_total || 0}</span>`, "", "")}
          ${tabBtn("M14 成本", `账单与进度 <span class="muted" style="font-size:11px">${pct}%</span>`, "", "")}
        </div>
      </div>
      <!-- 500 集 Arc 导航条（按 10 集单元高速分页，支持直达跳集与实时状态圆点） -->
      <div id="arc_nav_bar" class="arc-nav" style="margin-top:10px"></div>
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-top:10px;padding-top:8px;border-top:1px solid var(--line);font-size:12px">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;color:var(--dim)">
          <span>${p.episodes} 集 × ${dur}${aspect ? " · " + esc(aspect) : ""}</span>
          <span>·</span>
          <span>全剧进度 <b style="color:var(--ink)">${pct}%</b></span>
          <span>·</span>
          <span>${esc(p.next_step || "")}</span>
        </div>
        <div id="ep_quick_jump" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          ${(() => {
            const comp = (sm && sm.composed_episodes) || {};
            const eps = Object.keys(comp).filter(k => comp[k] && isMediaUrl(comp[k].url)).sort((a, b) => Number(a) - Number(b));
            if (!eps.length) return "";
            const targetEp = comp[String(CUR_EP)] ? CUR_EP : Number(eps[0]);
            const info = comp[String(targetEp)];
            return `<button class="btn sm" onclick="jumpToComposedEpisode(${targetEp})" style="padding:4px 10px;font-size:12px">▶ 看第 ${targetEp} 集完整成片（${Math.round(info.duration_sec || 0)}s）</button>`;
          })()}
          <span id="ep_vid_jump"></span>
          <span class="muted" style="font-size:11px">百炼累计 ${fmtTokens(u.total_tokens || 0)} Token · ${u.image_count || 0} 图 · ${u.video_seconds || 0}s 视频</span>
        </div>
      </div>
    </div>

    <!-- 本集实时完成进度与待办清单（区分全剧进度，一眼看清本集已完成项与具体缺失镜号） -->
    <div id="ep_progress_panel" class="ep-prog" style="margin-bottom:14px">
      <div class="muted" style="font-size:var(--fs-sm)">正在加载第 ${CUR_EP} 集实时完成进度…</div>
    </div>

    <!-- 主业务工作区（首屏直出：视频播放器 / 分镜画廊 / 角色定妆照 / 剧本编辑） -->
    <div id="stagedetail" style="margin-bottom:18px"></div>

    <!-- 底部折叠：项目详情、模型路由与全部 19 个专业治理模块 -->
    <details class="params" id="projadv" style="margin:14px 0" ${openAllStages ? "open" : ""}>
      <summary>项目详情、模型路由与全部 19 个专业模块（M1–M19 · 已通过 ${passed}/${total}） <span class="muted">· 高级/审核按需展开</span></summary>
      <div style="margin-top:14px">
        <div class="card" style="margin-bottom:14px">
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:14px">
            ${pStages.map(st => `<div style="padding:8px 10px;border:1px solid var(--line);border-radius:8px">
              <div style="display:flex;justify-content:space-between;font-size:var(--fs-micro);margin-bottom:4px">
                <b>${esc(st.label)}</b><span>${st.pct}%</span></div>
              <div class="progress" style="margin-bottom:4px"><i style="width:${Math.min(100, st.pct)}%"></i></div>
              <div class="muted" style="font-size:11px">${esc(st.detail)}</div></div>`).join("")}
          </div>
          <div class="kv">
            <div class="k">Logline</div><div>${esc(p.logline)}</div>
            <div class="k">目标平台与分级</div><div>${esc(p.platform || "—")} · ${esc(p.genre || "—")} · ${esc(p.rating || "—")}${p.hit_formula ? " · 推荐配方：" + esc(p.hit_formula) : ""}</div>
            <div class="k">分集与总时长</div><div>${p.episodes} 集 × ${dur}${aspect ? " · " + esc(aspect) : ""}（预计全剧 ${totalDur} · 剧本 ${p.scripts_total || 0} 集 / ${p.scenes_total || 0} 场 · 角色 ${p.characters_locked || 0}/${p.characters_total || 0} 已定妆）</div>
            ${srcRow}
            <div class="k">交付规格</div><div>${(p.delivery_spec && p.delivery_spec.master) ? `主母版 ${p.delivery_spec.master} · 平台版 ${p.delivery_spec.platform} · 衍生 ${p.delivery_spec.derived}` : "—"}</div>
            <div class="k">时间轴</div><div>创建于 ${fmtTime(p.created_at)} · 更新于 ${fmtTime(p.updated_at)} · 最近运行 ${fmtTime(p.last_run_at)}</div>
            <div class="k">流水线门禁</div><div>${run ? `<span class="pill ${run.summary.deliverable ? "ok" : "bad"}">${passed}/${total} 阶段通过 ${run.summary.deliverable ? "· 可交付" : ""}</span>` : `<span class="pill">尚未运行</span>`}</div>
          </div>
        </div>
        <details class="params" id="modelrouting" style="margin:12px 0">
          <summary>项目专属模型路由（可选 · 默认已继承全局百炼最强模型）</summary>
          <div id="mroutebody" style="margin-top:12px">加载中…</div>
        </details>
        <div style="margin-top:14px">${stepper}</div>
      </div>
    </details>`,
  }, true);
  $("#runbtn").onclick = () => confirmRunPipeline(id);
  $("#kitbtn").onclick = () => downloadProductionKit();
  $("#morebtn").onclick = () => openProjectTools(p, id);
  renderStageDetail(byName[CUR.stage], CUR.stage);
  // 懒加载模型路由（仅展开时请求，减少切换页面冗余请求）
  const mrEl = $("#modelrouting");
  if (mrEl) mrEl.addEventListener("toggle", () => { if (mrEl.open && !mrEl.dataset.loaded) { mrEl.dataset.loaded = "1"; renderModelRouting(id); } });
  // 填充当前分集下拉选项明细、500 集 Arc 导航条与本集实时完成进度面板
  loadEpisodeBoard(id);
  loadArcNavigator(id, Math.floor((CUR_EP - 1) / 10) + 1);
  loadEpisodeProgress(id, CUR_EP);
  // 异步更新导航栏本集徽标与独立单镜视频快捷入口（绝不覆盖完整成片按钮和 Token 统计）
  api("/api/dramas/" + id + "/shots?episode=" + CUR_EP).then(sh => {
    const gen = sh.filter(x => x.status === "已生成" || x.status === "已选定" || isMediaUrl(x.image_key)).length;
    const vid = sh.filter(x => isMediaUrl((x.continuity || {}).video_url)).length;
    const aud = sh.filter(x => isMediaUrl((x.continuity || {}).voice_url)).length;
    const kfEl = $("#tab_kf_cnt");
    if (kfEl) kfEl.innerHTML = `<span style="opacity:.75;font-size:11px">${gen}/${sh.length}</span>`;
    const vidEl = $("#tab_vid_cnt");
    if (vidEl) vidEl.innerHTML = vid > 0
      ? `<span class="pill ok" style="font-size:10px;padding:1px 6px">${vid} 视频</span>`
      : `<span style="opacity:.75;font-size:11px">${vid}视频·${aud}配音</span>`;
    const vj = $("#ep_vid_jump");
    if (vj && vid > 0 && CUR.stage !== "M5 摄影") {
      vj.innerHTML = `<button class="btn ghost sm" style="height:26px;font-size:11px" onclick="pickStage('M5 摄影')">▶ 本集 ${vid} 段视频</button>`;
    }
  }).catch(() => {});
  window.pickStage = (n) => { CUR.stage = n; syncHash(hashFor("project", id, n)); viewProject(id); };
  replaceHash(hashFor("project", id, CUR.stage));
}
function confirmRunPipeline(id) {
  const p = (CUR && String(CUR.id) === String(id) && CUR.project) || {};
  const sm = p.source_meta || {};
  const ch = Number(sm.char_count || 0);
  const eps = Number(p.episodes || 0);
  const notes = [
    "<b>安全保护：</b>已有真实定妆照、关键帧、视频与配音的分集不会丢失。",
    "<b>模型消耗：</b>仅当第 1 集尚未初始化时会调用 <code>qwen4-max</code>（约 3k–5k Token）。",
  ];
  if (ch > 0 && eps > 1 && Math.round(ch / eps) < 200) {
    const recEp = Math.max(1, Math.round(ch / 1000));
    notes.unshift(`<b>短篇分集提醒：</b>当前原著约 ${ch} 字但设为 ${eps} 集（每集仅约 ${Math.max(1, Math.round(ch / eps))} 字），建议先点「设置与工具 → 项目基础设置」改为 ${recEp} 集再运行。`);
  }
  confirmDialog(
    "确认运行流水线？",
    "此操作会校验全部 19 项影视交付门禁，并初始化第 1 集剧本、角色圣经与分镜表；已生成真实图片/视频/配音或已 AI 精写的分集将自动受保护不被覆盖。",
    () => runPipeline(id),
    "确认运行",
    notes
  );
}
let _autoProduceTimer = null;
function startEpisodeAutoProduce(pid, epNo, pauseAfterAssets = false, pauseAfterAnimatic = false) {
  const title = pauseAfterAssets
    ? `启动 Gate 1：第 ${epNo} 集四资产包审核（5% 成本锁颜值+试音+场景+道具）？`
    : (pauseAfterAnimatic
      ? `启动 Gate 2：第 ${epNo} 集零视频费动态漫预演（0 视频模型费用）？`
      : `启动第 ${epNo} 集一键全自动制片？`);
  const desc = pauseAfterAssets
    ? "后台将先完成：AI 剧本/连续分镜 → 商业高颜值角色定妆 + 3 秒角色试音卡 → 场景定景母图 → 核心生物/道具资产图（PROP_01），然后自动暂停等你确认样貌、声线与环境，满意后再进入下一阶段。"
    : (pauseAfterAnimatic
      ? "后台将生成全集关键帧与真实角色情感配音，并合成 1080P 电影推拉微动 + 词级同步字幕 + 4 轨混音的「零视频费动态漫预演（Animatic）」，0 视频大模型消耗，审完故事节奏与声画同步后再决定是否放行视频渲染！"
      : "后台将按当前所选画质流水线自动完成：剧本/分镜 → 角色定妆与试音/场景/道具 → 关键帧 → 情感配音 → 分级视频渲染 → 闭环自愈 → 词级字幕与 4 轨 MP4 交付。");
  const okLabel = pauseAfterAssets
    ? "启动 Gate 1 四资产审核"
    : (pauseAfterAnimatic ? "启动 Gate 2 零费动态漫预演" : "立即后台全自动制作");
  confirmDialog(
    title,
    desc,
    async () => {
      try {
        const r = await api(`/api/dramas/${pid}/episodes/${epNo}/auto-produce`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            pause_after_assets: Boolean(pauseAfterAssets),
            pause_after_animatic: Boolean(pauseAfterAnimatic),
          }),
        });
        toast(r.already_running
          ? "第 " + epNo + " 集制片任务已在后台运行中"
          : (pauseAfterAssets
            ? "已启动 Gate 1 四资产与 3 秒试音包生成"
            : (pauseAfterAnimatic ? "已启动 Gate 2 零视频费动态漫预演" : "已启动第 " + epNo + " 集全自动制片，进度条将实时刷新")));
        loadEpisodeProgress(pid, epNo);
      } catch (e) {
        toast("启动自动制片失败：" + e.message);
      }
    },
    okLabel,
    [
      "<b>防重保护：</b>已生成的定妆照、试音卡、场景/道具图、关键帧、配音和视频会自动跳过，绝不重复扣费。",
      "<b>前置把关：</b>推荐先走「Gate 1 锁资产+听声线」→「Gate 2 看零视频费动态漫预演」→ 最后放行高清视频渲染。",
    ]
  );
}
async function setProjectQualityTier(pid, tierId, epNo, policyOverrides) {
  try {
    const payload = { quality_tier: tierId };
    if (policyOverrides && typeof policyOverrides === "object") {
      payload.production_policy = policyOverrides;
      payload.reset_policy = false;
    }
    const r = await api(`/api/dramas/${pid}/quality-tier`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const ec = r.episode_cost && r.episode_cost.estimated_cny;
    toast("已更新制片策略：" + ((r.tier && r.tier.label) || tierId) + (ec ? `（预估 ¥${ec}/集）` : ""), "ok");
    _apiCache.clear();
    loadEpisodeProgress(pid, epNo || CUR_EP || 1);
  } catch (e) { toast("更新制片策略失败：" + e.message, "bad"); }
}
async function toggleShotRenderMode(shotId, targetMode) {
  try {
    await api(`/api/shots/${shotId}/render-mode`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin_render_mode: targetMode }),
    });
    toast(
      targetMode === "i2v"
        ? "已将该镜置顶锁定为「⚡ 爆点真视频 I2V」"
        : (targetMode === "animatic_hybrid" ? "已将该镜切回「🎬 1080P 动态漫」省成本" : "已恢复自动混动分配"),
      "ok"
    );
    _apiCache.clear();
    if (CUR && CUR.id) {
      loadEpisodeProgress(CUR.id, CUR_EP || 1);
      if (CUR.stage === "M5 摄影" || CUR.stage === "M4 分镜") await refreshShotView();
    }
  } catch (e) { toast("切换渲染模式失败：" + e.message, "bad"); }
}
async function generateEpisodeAnimatic(pid, epNo) {
  try {
    toast("正在合成零视频费动态漫预演（0 视频模型 Token）…", "info");
    const r = await api(`/api/dramas/${pid}/episodes/${epNo}/animatic`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      timeoutMs: API_LONG_TIMEOUT_MS,
      body: JSON.stringify({ ensure_voices: true }),
    });
    toast(r.url ? `动态漫预演已生成（${r.duration_sec || 0} 秒 · 0 视频费）` : "动态漫预演规划完成", "ok");
    _apiCache.clear();
    loadEpisodeProgress(pid, epNo);
  } catch (e) { toast("动态漫预演生成失败：" + e.message, "bad"); }
}
function runProgressAction(pid, epNo, stage, trigger) {
  if (trigger === "compose") return composeEpisodeMp4();
  if (trigger === "scroll_composed") return jumpToComposedEpisode(epNo);
  if (trigger === "run_pipeline") return confirmRunPipeline(pid);
  if (trigger === "auto_produce") return startEpisodeAutoProduce(pid, epNo);
  if (trigger === "auto_produce_status") return loadEpisodeProgress(pid, epNo);
  if (trigger === "refresh_videos") return refreshAllPendingVideos();
  if (trigger === "ai_rewrite") {
    if (CUR.stage !== "M2 剧本") {
      CUR.stage = "M2 剧本";
      syncHash(hashFor("project", pid, "M2 剧本"));
      viewProject(pid).then(() => aiRewriteEpisode());
    } else {
      aiRewriteEpisode();
    }
    return;
  }
  if (trigger === "director_storyboard") {
    if (CUR.stage !== "M4 分镜") {
      CUR.stage = "M4 分镜";
      syncHash(hashFor("project", pid, "M4 分镜"));
      viewProject(pid).then(() => runDirectorStoryboard());
    } else {
      runDirectorStoryboard();
    }
    return;
  }
  const target = stage || "M5 摄影";
  if (CUR.stage === target) {
    const sd = $("#stagedetail");
    if (sd) sd.scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  pickStage(target);
}
async function loadEpisodeProgress(pid, epNo) {
  const box = $("#ep_progress_panel");
  if (!box) return;
  try {
    const d = await api(`/api/dramas/${pid}/episodes/${epNo}/progress`);
    const stCls = st => st === "done" ? "done" : (st === "failed" ? "bad" : (st === "stale" ? "warn" : (st === "in_progress" ? "run" : "")));
    const stBadge = st => ({
      done: `<span style="color:var(--ok)">✓</span>`,
      in_progress: `<span style="color:var(--accent)">进行中</span>`,
      stale: `<span style="color:var(--warn)">需重合成</span>`,
      failed: `<span style="color:var(--bad)">失败</span>`,
      pending: `<span class="muted">待完成</span>`,
    }[st] || "");
    const na = d.next_action || {};
    const ap = d.auto_produce || {};
    const apRunning = ap.status === "running";
    if (_autoProduceTimer) { clearTimeout(_autoProduceTimer); _autoProduceTimer = null; }
    if (apRunning && CUR && String(CUR.id) === String(pid) && Number(CUR_EP) === Number(epNo)) {
      _autoProduceTimer = setTimeout(() => { _apiCache.clear(); loadEpisodeProgress(pid, epNo); }, 4000);
    }
    const onNext = `runProgressAction(${pid},${epNo},'${esc(na.stage || "M5 摄影")}','${esc(na.trigger || "")}')`;
    const todos = d.pending_todos || [];
    const apBanner = apRunning
      ? `<div class="ep-todo-bar ok" style="margin-bottom:8px">
           <div class="ep-todo-item">
             <span><b>⚡ 后台全自动制片执行中：</b>${esc(ap.message || "处理中…")}（页面每 4 秒自动同步进度）</span>
             <span style="display:flex;gap:6px">
               <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="viewProject(${pid})">↻ 同步画面</button>
               <button class="btn ghost sm" style="height:24px;font-size:11px;color:var(--bad)" onclick="cancelEpisodeAutoProduce(${pid},${epNo})">■ 停止</button>
             </span>
           </div>
         </div>`
      : (ap.step === "assets_review"
        ? `<div class="ep-todo-bar ok" style="margin-bottom:8px">
             <div class="ep-todo-item">
               <span><b>🎨 Gate 1 四资产包已就绪（定妆 + 3s试音 + 场景 + 道具）：</b>${esc(ap.message || "请先确认角色颜值、3 秒试音与场景道具造型")}</span>
               <span style="display:flex;gap:6px;flex-wrap:wrap">
                 <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="pickStage('M3 选角')">查看定妆与试音</button>
                 <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,true)">🎬 进入 Gate 2 零费动态漫预演</button>
                 <button class="btn sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)">▶ 直接放行视频出片</button>
               </span>
             </div>
             ${(ap.assets_snapshot && Array.isArray(ap.assets_snapshot.characters) && ap.assets_snapshot.characters.some(c => isMediaUrl(c.voice_sample_url)))
               ? `<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px;padding-top:8px;border-top:1px solid var(--line)">
                   ${ap.assets_snapshot.characters.filter(c => isMediaUrl(c.voice_sample_url)).map(c => `
                     <div style="display:flex;align-items:center;gap:6px;font-size:12px">
                       <b>${esc(c.name)}</b><span class="muted">(${esc(c.voice_key || "")})</span>
                       <audio controls preload="none" src="${esc(c.voice_sample_url)}" style="height:26px;max-width:190px"></audio>
                     </div>`).join("")}
                 </div>` : ""}
           </div>`
        : (ap.step === "animatic_review" || (d.animatic && isMediaUrl(d.animatic.url))
          ? `<div class="ep-todo-bar ok" style="margin-bottom:8px">
               <div class="ep-todo-item">
                 <span><b>🎬 Gate 2 零视频费动态漫预演已就绪（0 视频模型 Token）：</b>${esc(ap.step === "animatic_review" ? (ap.message || "请预览故事节奏、配音与字幕同步") : `已生成 ${(d.animatic && d.animatic.duration_sec) || 0} 秒有声动态漫预演`)}</span>
                 <span style="display:flex;gap:6px;flex-wrap:wrap">
                   <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="generateEpisodeAnimatic(${pid},${epNo})">↻ 刷新动态漫</button>
                   ${!d.is_complete ? `<button class="btn sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)">🚀 预演满意，放行视频渲染</button>` : ""}
                 </span>
               </div>
               ${isMediaUrl(ap.animatic_url || (d.animatic && d.animatic.url))
                 ? `<div style="margin-top:8px;display:flex;align-items:center;gap:12px;flex-wrap:wrap">
                     <video controls preload="metadata" src="${esc(ap.animatic_url || d.animatic.url)}" style="max-height:240px;max-width:100%;border-radius:var(--r-sm);border:1px solid var(--line)"></video>
                     <div class="muted" style="font-size:12px;max-width:340px">
                       <div><b>零视频费验证：</b>本预演直接使用精修关键帧 + 平滑推拉运镜 + 真实角色配音 + 词级同步字幕，<b>消耗 0 视频模型额度</b>。</div>
                       <div style="margin-top:6px">确认剧情、角色声线、字幕对齐和画面构图都满意后，再点「放行视频渲染」即可大幅减少返工损耗。</div>
                     </div>
                   </div>` : ""}
             </div>`
          : (ap.status === "blocked"
            ? `<div class="ep-todo-bar warn" style="margin-bottom:8px">
                 <div class="ep-todo-item">
                   <span style="color:var(--bad)"><b>⛔ 发版门禁已阻断交付（BLOCK）：</b>${esc(ap.error || ap.message || "存在质量门禁阻断项")}</span>
                   <button class="btn sm" style="height:24px;font-size:11px" onclick="pickStage('M11 母版')">查看门禁阻断明细</button>
                 </div>
               </div>`
            : (ap.status === "failed" && ap.error
              ? `<div class="ep-todo-bar warn" style="margin-bottom:8px">
                   <div class="ep-todo-item">
                     <span style="color:var(--bad)"><b>⚠ 上次自动制片中断：</b>${esc(ap.error)}</span>
                     <button class="btn sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)">继续补齐</button>
                   </div>
                 </div>`
              : ""))));
    const todoHtml = d.is_complete
      ? `<div class="ep-todo-bar ok">
          <div class="ep-todo-item">
            <span><b>✓ 第 ${epNo} 集全部 6 个制作步骤已 100% 完成</b>（剧本 · 连续分镜 · 关键帧 · 动态视频 · 台词配音 · 完整 MP4 成片均已就绪）</span>
            <button class="btn sm" onclick="jumpToComposedEpisode(${epNo})">▶ 立即审片 / 下载</button>
          </div>
        </div>`
      : `${apBanner}<div class="ep-todo-bar warn">
          <div style="font-weight:600;color:var(--ink);font-size:12px">待完成事项（${todos.length} 项）</div>
          ${todos.map(t => `<div class="ep-todo-item">
            <span>• ${esc(t.text)}</span>
            <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="runProgressAction(${pid},${epNo},'${esc(t.stage || "M5 摄影")}','${esc(t.trigger || "")}')">${esc(t.action || "去处理")}</button>
          </div>`).join("")}
        </div>`;
    const curAudioMode = d.audio_mode || "first_frame_native";
    const curQualityTier = d.quality_tier || "commercial_hybrid";
    const pol = d.production_policy || {};
    const epCost = d.episode_cost || {};
    const seaCost = d.season_cost || {};
    const qualityTierOpts = [
      ["commercial_hybrid", "🔥 商业混动（默认 · 30%爆点视频+70%动态漫 · ¥18–32/集）"],
      ["hd_flagship", "⚡ 不差钱全高清（100%真视频 · 1080P · ¥140–250/集）"],
      ["standard_draft", "💰 经济全动态（100% 720P单主方案 · ¥40–60/集）"],
      ["animatic_preview", "🎬 零视频费动态漫（0 视频 Token · ¥6–12/集）"],
    ];
    const audioModeOpts = [
      ["first_frame_native", "首帧锁死 · 原生音画（连贯优先）"],
      ["first_frame_tts", "首帧锁死 · 独立童声/角色配音（可控声线）"],
      ["tts_r2v", "全模态音频驱动 R2V（强口型）"],
    ];
    const ratioVal = String(pol.hybrid_video_ratio != null ? pol.hybrid_video_ratio : 0.3);
    const resVal = String(pol.video_gen_resolution || "720P");
    const funnelVal = String(pol.season_funnel_mode || "uniform");
    const estShots = Math.max(1, Number(epCost.shots || 20));
    const est20 = Math.max(1, Math.round(estShots * 0.2));
    const est30 = Math.max(1, Math.round(estShots * 0.3));
    const est50 = Math.max(1, Math.round(estShots * 0.5));
    const totalEps = Math.max(1, Number(d.episodes_total || seaCost.episodes || 1));
    const activeImg = d.active_image || {};
    const activeImgModel = String(activeImg.model || "未配置");
    const hasFlagshipImg = /gemini|seedream|imagen/i.test(activeImgModel);
    const imgBadgeHtml = `<span class="pill ${hasFlagshipImg ? "ok" : "gold"}" style="font-size:11px" title="当前生效生图路由：${esc(activeImgModel)}${(activeImg.fallbacks || []).length ? " → 降级：" + esc(activeImg.fallbacks.join(" → ")) : ""}">生图：${esc(activeImgModel)}</span>${!hasFlagshipImg ? ` <a href="javascript:void(0)" onclick="event.stopPropagation();go('models')" style="font-size:11px;color:var(--accent);text-decoration:underline">去配 Gemini/Seedream</a>` : ""}`;
    const overrideBadgeHtml = d.has_policy_overrides ? `<span class="pill acc" style="font-size:11px">已自定义策略</span>` : "";
    const funnelBadgeHtml = epCost.funnel_boost_applied ? `<span class="pill gold" style="font-size:11px">🔥 前3集漏斗加码 50%</span>` : "";
    const policySummary = epCost.estimated_cny != null
      ? `本集预估 <b>¥${epCost.estimated_cny}</b>（${epCost.video_shots || 0} 镜真视频 ${resVal} + ${epCost.animatic_shots || 0} 镜 1080P 动态漫）${totalEps > 1 && seaCost.season_total_cny != null ? ` · 全季 ${totalEps} 集约 <b>¥${seaCost.season_total_cny}</b>` : ""}`
      : "";
    const policyConfigBar = `
      <details style="margin:8px 0 6px;padding:6px 10px;border:1px solid var(--line);border-radius:var(--r-sm);background:var(--surf-2);font-size:12px">
        <summary style="cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <span style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap">⚙️ 混动比例与成本控制策略 ${imgBadgeHtml} ${overrideBadgeHtml} ${funnelBadgeHtml}</span>
          <span class="muted">${policySummary}</span>
        </summary>
        <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:8px;padding-top:8px;border-top:1px solid var(--line)">
          <label style="display:inline-flex;align-items:center;gap:6px">真视频占比
            <select style="height:26px;font-size:12px;padding:0 6px" onchange="setProjectQualityTier(${pid}, '${esc(curQualityTier)}', ${epNo}, {video_coverage_mode: this.value==='1'?'all_shots':(this.value==='0'?'none_animatic':'hybrid_hero'), hybrid_video_ratio: Number(this.value)})">
              <option value="0" ${pol.video_coverage_mode==="none_animatic"?"selected":""}>0%（纯 1080P 动态漫）</option>
              <option value="0.2" ${pol.video_coverage_mode==="hybrid_hero" && ratioVal==="0.2"?"selected":""}>20% 极省混动（约 ${est20} 镜）</option>
              <option value="0.3" ${pol.video_coverage_mode==="hybrid_hero" && (ratioVal==="0.3" || !["0.2","0.5"].includes(ratioVal))?"selected":""}>30% 商业混动（推荐·约 ${est30} 镜）</option>
              <option value="0.5" ${pol.video_coverage_mode==="hybrid_hero" && ratioVal==="0.5"?"selected":""}>50% 强动感混动（约 ${est50} 镜）</option>
              <option value="1" ${pol.video_coverage_mode==="all_shots"?"selected":""}>100% 全镜头真视频（共 ${estShots} 镜）</option>
            </select>
          </label>
          <label style="display:inline-flex;align-items:center;gap:6px">云端视频分辨率
            <select style="height:26px;font-size:12px;padding:0 6px" onchange="setProjectQualityTier(${pid}, '${esc(curQualityTier)}', ${epNo}, {video_gen_resolution: this.value})">
              <option value="720P" ${resVal==="720P"?"selected":""}>720P 生成 → 1080P 锐化超分（省 60%）</option>
              <option value="1080P" ${resVal==="1080P"?"selected":""}>原生 1080P 直出（高预算顶流）</option>
            </select>
          </label>
          <label style="display:inline-flex;align-items:center;gap:6px">长季漏斗
            <select style="height:26px;font-size:12px;padding:0 6px" ${totalEps < 4 ? 'title="仅在总集数 ≥ 4 集时生效"' : ""} onchange="setProjectQualityTier(${pid}, '${esc(curQualityTier)}', ${epNo}, {season_funnel_mode: this.value})">
              <option value="uniform" ${funnelVal==="uniform"?"selected":""}>全季统一策略</option>
              <option value="hook_first_3" ${funnelVal==="hook_first_3"?"selected":""} ${totalEps < 4 ? "disabled" : ""}>前 3 集 50% 真视频冲完播，第 4 集起商业混动${totalEps < 4 ? "（需 ≥4 集）" : ""}</option>
            </select>
          </label>
          ${d.has_policy_overrides ? `<button type="button" class="btn ghost sm" onclick="setProjectQualityTier(${pid}, '${esc(curQualityTier)}', ${epNo})">恢复档位默认</button>` : ""}
        </div>
      </details>`;
    box.innerHTML = `
      <div class="ep-prog-head">
        <div class="ep-prog-title">
          <b>第 ${epNo} 集完成进度</b>
          <span class="pill ${d.is_complete ? "ok" : (d.overall_pct > 0 ? "acc" : "")}">${d.overall_pct}%${d.is_complete ? " · 已全部完工" : ` · 剩 ${todos.length} 项待办`}</span>
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <select style="height:28px;font-size:12px;padding:0 8px;max-width:280px" title="选择本剧画质与成本控制档位（默认商业混动）" onchange="setProjectQualityTier(${pid}, this.value, ${epNo})">
            ${qualityTierOpts.map(([k, lbl]) => `<option value="${k}" ${curQualityTier === k ? "selected" : ""}>${esc(lbl)}</option>`).join("")}
          </select>
          ${(() => {
            const audioLocked = pol.video_coverage_mode === "hybrid_hero" || pol.video_coverage_mode === "none_animatic";
            if (audioLocked) {
              return `<select style="height:28px;font-size:12px;padding:0 8px;max-width:250px;opacity:.85" disabled title="商业混动/动态漫档强制统一单声源（tts_r2v），避免同一角色在 I2V 与动态漫镜间换声优；切全高清档可自由切换"><option selected>统一角色配音（混动锁单声源）</option></select>`;
            }
            return `<select style="height:28px;font-size:12px;padding:0 8px;max-width:240px" title="选择本剧视频与音频主权模式（影响首帧连贯性与角色配音方式）" onchange="setProjectAudioMode(${pid}, this.value, ${epNo})">${audioModeOpts.map(([k, lbl]) => `<option value="${k}" ${curAudioMode === k ? "selected" : ""}>${esc(lbl)}</option>`).join("")}</select>`;
          })()}
          <button class="btn ghost sm" onclick="_apiCache.clear();loadEpisodeProgress(${pid},${epNo})" title="刷新本集实时进度">↻ 刷新进度</button>
          ${!d.is_complete && !apRunning ? `<button class="btn ghost sm" onclick="startEpisodeAutoProduce(${pid},${epNo},true,false)" title="Gate 1：仅花 5% 成本先锁定角色定妆+3秒试音+场景+道具">🎨 Gate 1 锁资产+试音</button>` : ""}
          ${!d.is_complete && !apRunning ? `<button class="btn ghost sm" onclick="startEpisodeAutoProduce(${pid},${epNo},false,true)" title="Gate 2：零视频费合成 1080P 关键帧推拉+真实配音+字级字幕动态漫预演">🎬 Gate 2 零费动态漫</button>` : ""}
          ${!d.is_complete && !apRunning ? `<button class="btn sm" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)" title="按所选画质流水线后台全自动跑完本集">⚡ 一键自动制作本集</button>` : ""}
          ${na.label && (!apRunning || na.trigger === "scroll_composed") && na.trigger !== "auto_produce" ? `<button class="btn ${d.is_complete ? "sm" : "ghost sm"}" onclick="${onNext}">${esc(na.label)}</button>` : ""}
        </div>
      </div>
      ${policyConfigBar}
      <div class="ep-prog-bar"><i class="${d.is_complete ? "done" : ""}" style="width:${Math.min(100, d.overall_pct || 0)}%"></i></div>
      <div class="ep-prog-steps">
        ${(d.steps || []).map(s => `<button type="button" class="ep-step ${stCls(s.status)}" onclick="pickStage('${esc(s.stage || "M5 摄影")}')" title="${esc(s.detail || "")}">
          <div class="ep-step-top"><span>${esc(s.label)}</span>${stBadge(s.status)}</div>
          <div class="ep-step-det">${esc(s.detail || "")}</div>
        </button>`).join("")}
      </div>
      ${todoHtml}`;
  } catch (e) {
    box.innerHTML = `<div class="muted" style="font-size:var(--fs-sm)">本集进度加载波动：${esc(e.message)}（8 秒后自动重试…）</div>`;
    if (_autoProduceTimer) { clearTimeout(_autoProduceTimer); _autoProduceTimer = null; }
    if (CUR && String(CUR.id) === String(pid) && Number(CUR_EP) === Number(epNo)) {
      _autoProduceTimer = setTimeout(() => { _apiCache.clear(); loadEpisodeProgress(pid, epNo); }, 8000);
    }
  }
}
async function cancelEpisodeAutoProduce(pid, epNo) {
  confirmDialog(
    `确认停止第 ${epNo} 集一键自动制片？`,
    "发送停止信号后，后台将在当前步骤完成后安全暂停；已生成的定妆、关键帧、配音与视频均会保留。",
    async () => {
      try {
        await api(`/api/dramas/${pid}/episodes/${epNo}/auto-produce/cancel`, { method: "POST" });
        toast("已发送停止信号，当前步骤结束后安全停止（已完成资产均保留）");
        _apiCache.clear();
        loadEpisodeProgress(pid, epNo);
      } catch (e) { toast("停止失败：" + e.message); }
    },
    "确认安全停止"
  );
}
async function setProjectAudioMode(pid, mode, epNo) {
  try {
    await api(`/api/dramas/${pid}/audio-mode`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ audio_mode: mode }),
    });
    const labels = {
      first_frame_native: "首帧锁死 · 原生音画",
      first_frame_tts: "首帧锁死 · 独立童声/角色配音",
      tts_r2v: "全模态音频驱动 R2V",
    };
    toast("已切换音画主权模式：" + (labels[mode] || mode));
    _apiCache.clear();
    loadEpisodeProgress(pid, epNo || CUR_EP || 1);
  } catch (e) { toast("切换音画模式失败：" + e.message); }
}

async function loadArcNavigator(pid, arcNo) {
  const bar = $("#arc_nav_bar");
  if (!bar) return;
  try {
    const d = await api(`/api/dramas/${pid}/season/episodes?arc_no=${arcNo}&limit=20&offset=0`);
    const totalArcs = Math.max(1, Number(d.total_arcs || 1));
    const curArc = Math.min(totalArcs, Math.max(1, Number(arcNo || 1)));
    const items = d.items || [];
    const dotCls = st => st === "composed" ? "composed" : (st === "storyboarded" ? "storyboarded" : (st === "scripted" ? "scripted" : (st === "failed" ? "failed" : "")));
    bar.innerHTML = `
      <div class="arc-nav-top">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <button class="btn ghost sm" ${curArc <= 1 ? "disabled" : ""} onclick="loadArcNavigator(${pid},${curArc - 1})">◀ 上一单元</button>
          <span class="pill acc">第 ${curArc} / ${totalArcs} 单元</span>
          <button class="btn ghost sm" ${curArc >= totalArcs ? "disabled" : ""} onclick="loadArcNavigator(${pid},${curArc + 1})">下一单元 ▶</button>
          <span class="muted" style="font-size:11px">${d.planned ? "已规划 " + d.total_episodes + " 集" : "共 " + d.total_episodes + " 集"}</span>
        </div>
        <div style="display:flex;align-items:center;gap:6px">
          <input id="arc_jump_ep" type="number" min="1" max="${d.total_episodes}" placeholder="跳集 #" style="width:76px;height:28px;font-size:12px" onkeydown="if(event.key==='Enter'){const v=parseInt(this.value,10);if(v>=1&&v<=${d.total_episodes})pickEp(${pid},v);}">
          <button class="btn ghost sm" onclick="const v=parseInt(($('#arc_jump_ep')||{}).value,10);if(v>=1&&v<=${d.total_episodes})pickEp(${pid},v);else toast('请输入 1–${d.total_episodes} 集号')">直达</button>
        </div>
      </div>
      <div class="arc-pills">
        ${items.map(it => `<button type="button" class="ep-pill ${Number(it.episode_no) === Number(CUR_EP) ? "on" : ""}" onclick="pickEp(${pid},${it.episode_no})" title="${esc(it.title || "")}${it.chapter_range ? " · " + esc(it.chapter_range) : ""}${it.retention_score ? " · 留存分 " + it.retention_score : ""}">
          <span class="ep-dot ${dotCls(it.status)}"></span>E${it.episode_no}${it.shots ? `<span class="muted" style="font-size:10px">${it.shots}镜</span>` : ""}
        </button>`).join("")}
      </div>`;
  } catch (e) {
    bar.innerHTML = "";
  }
}

async function openBatchStudio(pid) {
  const m = document.createElement("div");
  m.className = "modal";
  m.id = "batch_studio_modal";
  m.innerHTML = `<div class="box" style="max-width:740px">
    <div class="mhead">
      <h2>500 集工业分季规划 & 可恢复批次工厂</h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button>
    </div>
    <div class="mbody" id="batch_studio_body"><div class="muted">加载分季与批次状态中…</div></div>
  </div>`;
  document.body.appendChild(m);
  m.onclick = e => { if (e.target === m) m.remove(); };
  await refreshBatchStudio(pid);
}

async function refreshBatchStudio(pid) {
  const body = $("#batch_studio_body");
  if (!body) return;
  const [epData, batData] = await Promise.all([
    api(`/api/dramas/${pid}/season/episodes?arc_no=1&limit=10`).catch(() => ({ total_episodes: 100, total_arcs: 10, planned: false })),
    api(`/api/dramas/${pid}/season/batch-runs`).catch(() => ({ items: [] })),
  ]);
  const batches = batData.items || [];
  body.innerHTML = `
    <div class="card" style="margin-bottom:14px">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
        <b>① 0 成本确定性全季规划（10–20 万字 → 1–500 集精准段落切分）</b>
        <span class="pill ${epData.planned ? "ok" : ""}">${epData.planned ? `已规划 ${epData.total_episodes} 集 · ${epData.total_arcs} 单元` : "未规划"}</span>
      </div>
      <div class="grid3">
        <label class="fld"><small>全季目标集数（1–600）</small><input id="bs_total_eps" type="number" min="1" max="600" value="${epData.total_episodes || 100}"></label>
        <label class="fld"><small>单集目标时长（秒）</small><select id="bs_ep_sec">
          <option value="120">120 秒（2 分钟）</option>
          <option value="180" selected>180 秒（3 分钟 · 推荐）</option>
          <option value="240">240 秒（4 分钟）</option>
        </select></label>
        <div style="display:flex;align-items:flex-end">
          <button class="btn" style="width:100%" onclick="runSeasonPlanFromStudio(${pid}, this)">${ico("sparkle")} 生成/更新分季规划</button>
        </div>
      </div>
    </div>
    <div class="card" style="margin-bottom:14px">
      <b style="display:block;margin-bottom:10px">② 可恢复批次生产（单批 ≤20 集安全护栏 · 预算硬熔断 · 0 重复续跑）</b>
      <div class="grid3">
        <label class="fld"><small>起始集</small><input id="bs_ep_start" type="number" min="1" max="600" value="1"></label>
        <label class="fld"><small>结束集（每批 ≤20 集）</small><input id="bs_ep_end" type="number" min="1" max="600" value="${Math.min(10, epData.total_episodes || 10)}"></label>
        <label class="fld"><small>预算硬熔断上限（元 CNY）</small><input id="bs_budget_cap" type="number" min="0" step="0.5" value="10"></label>
      </div>
      <div style="display:flex;gap:10px;align-items:center;margin-top:12px;flex-wrap:wrap">
        <button class="btn ghost sm" onclick="estimateBatchCost(${pid})">先做费用预估（Dry-Run）</button>
        <button class="btn sm" onclick="launchSeasonBatch(${pid}, this)">${ico("play")} 启动本批剧本+连续分镜</button>
        <span id="bs_est_out" class="muted" style="font-size:12px"></span>
      </div>
    </div>
    <div>
      <b style="display:block;margin-bottom:8px;font-size:var(--fs-sm)">最近批次任务（${batches.length}）</b>
      ${batches.length ? `<div class="table-scroll"><table>
        <thead><tr><th>批次</th><th>范围</th><th>状态</th><th>进度</th><th>消耗 / 上限</th><th>操作</th></tr></thead>
        <tbody>${batches.map(b => `<tr>
          <td>#${b.id}</td>
          <td>E${b.ep_start}–E${b.ep_end}</td>
          <td><span class="pill ${b.status === "completed" ? "ok" : (b.status === "budget_paused" || b.status === "paused" ? "gold" : (b.status === "failed" ? "bad" : "acc"))}">${esc(b.status)}</span></td>
          <td>完成 ${b.completed_eps} · 跳过 ${b.skipped_eps}${b.failed_eps ? ` · 失败 ${b.failed_eps}` : ""}</td>
          <td>¥${b.spent_cny} / ${b.budget_cap_cny ? "¥" + b.budget_cap_cny : "不限"}</td>
          <td>${(b.status === "budget_paused" || b.status === "paused") ? `<button class="btn sm" onclick="controlBatch(${pid},${b.id},'resume',${Math.max(20, (b.budget_cap_cny || 0) + 10)})">提额续跑</button>` : ""}
              ${b.status === "running" ? `<button class="btn ghost sm" onclick="controlBatch(${pid},${b.id},'pause')">暂停</button>` : ""}</td>
        </tr>`).join("")}</tbody>
      </table></div>` : `<div class="muted" style="font-size:var(--fs-sm)">尚未运行批次生产任务</div>`}
    </div>`;
}

async function runSeasonPlanFromStudio(pid, btn) {
  const target_episodes = parseInt(($("#bs_total_eps") || {}).value || "100", 10);
  const target_episode_seconds = parseInt(($("#bs_ep_sec") || {}).value || "180", 10);
  await withLoading(btn, async () => {
    const r = await api(`/api/dramas/${pid}/season/plan`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_episodes, target_episode_seconds }),
    });
    toast(`已规划 ${r.total_episodes} 集（${r.total_arcs} 单元，0 费用）`);
    await refreshBatchStudio(pid);
    loadArcNavigator(pid, 1);
  });
}

async function estimateBatchCost(pid) {
  const ep_start = parseInt(($("#bs_ep_start") || {}).value || "1", 10);
  const ep_end = parseInt(($("#bs_ep_end") || {}).value || "10", 10);
  const budget_cap_cny = parseFloat(($("#bs_budget_cap") || {}).value || "10");
  try {
    const r = await api(`/api/dramas/${pid}/season/batch-run`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ep_start, ep_end, stages: ["script", "storyboard"], budget_cap_cny, dry_run: true }),
    });
    const el = $("#bs_est_out");
    if (el) el.innerHTML = `预估：<b>${r.total_eps} 集 ≈ ¥${r.estimated_cny}</b>（${r.within_budget ? "在预算内" : "超出当前预算，将自动熔断暂停"}）`;
  } catch (e) { toast("预估失败：" + e.message); }
}

async function launchSeasonBatch(pid, btn) {
  const ep_start = parseInt(($("#bs_ep_start") || {}).value || "1", 10);
  const ep_end = parseInt(($("#bs_ep_end") || {}).value || "10", 10);
  const budget_cap_cny = parseFloat(($("#bs_budget_cap") || {}).value || "10");
  const cnt = Math.max(1, ep_end - ep_start + 1);
  confirmDialog(
    `确认启动第 ${ep_start}–${ep_end} 集分季批量生产？`,
    `本次将批量推进 ${cnt} 集的剧本与分镜生成，预算熔断上限设为 ¥${budget_cap_cny}。`,
    async () => {
      await withLoading(btn, async () => {
        const r = await api(`/api/dramas/${pid}/season/batch-run`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          timeoutMs: API_LONG_TIMEOUT_MS,
          body: JSON.stringify({ ep_start, ep_end, stages: ["script", "storyboard"], budget_cap_cny }),
        });
        toast(`批次 #${r.id} 状态：${r.status}（完成 ${r.completed_eps} · 跳过 ${r.skipped_eps} · 消耗 ¥${r.spent_cny}）`);
        await refreshBatchStudio(pid);
        loadArcNavigator(pid, Math.floor((ep_start - 1) / 10) + 1);
      });
    },
    `确认启动批产（${cnt} 集）`,
    [
      `<b>预算护栏：</b>超过 <code>¥${budget_cap_cny}</code> 将自动熔断暂停，不会静默超支。`,
      "<b>断点保护：</b>已完成的分集会自动跳过，不重复消耗额度。",
    ]
  );
}

async function controlBatch(pid, bid, action, newCap) {
  const actLabel = action === "resume" ? "续跑" : (action === "pause" ? "暂停" : (action === "cancel" ? "取消" : action));
  confirmDialog(
    `确认${actLabel}批次 #${bid}？`,
    newCap !== undefined
      ? `将把预算上限调整为 ¥${newCap} 并执行「${actLabel}」。`
      : `将对批次 #${bid} 执行「${actLabel}」操作。`,
    async () => {
      try {
        const r = await api(`/api/dramas/${pid}/season/batch-runs/${bid}/${action}`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          timeoutMs: API_LONG_TIMEOUT_MS,
          body: JSON.stringify(newCap !== undefined ? { budget_cap_cny: newCap } : {}),
        });
        toast(`批次 #${bid} 已${action === "resume" ? "续跑完成" : "更新"}：${r.status}`);
        await refreshBatchStudio(pid);
        loadArcNavigator(pid, Math.floor((CUR_EP - 1) / 10) + 1);
      } catch (e) { toast("操作失败：" + e.message); }
    },
    `确认${actLabel}`
  );
}

const EPBOARD = { project_id: null, page: 1, limit: 30, episodes: 0 };
async function loadEpisodeBoard(id) {
  const sel = $("#ep_select"); if (!sel) return;
  let ep;
  try { ep = await api("/api/dramas/" + id + "/episodes"); }
  catch (e) { return; }
  const total = ep.episodes || 6;
  sel.innerHTML = Array.from({ length: total }, (_, i) => i + 1).map(n => {
    const cnt = (ep.breakdown || {})[String(n)] || 0;
    const sc = (ep.scenes || {})[String(n)] || 0;
    return `<option value="${n}" ${n === CUR_EP ? "selected" : ""}>第 ${n} 集（${sc}场 · ${cnt}镜）</option>`;
  }).join("");
  const scEl = $("#tab_sc_cnt");
  const curSc = (ep.scenes || {})[String(CUR_EP)] || 0;
  if (scEl && curSc) scEl.innerHTML = `<span style="opacity:.75;font-size:11px">${curSc}场</span>`;
}
async function epBoardPage(n) {
  const pages = Math.max(1, Math.ceil(EPBOARD.episodes / EPBOARD.limit));
  if (n < 1 || n > pages || n === EPBOARD.page) return;
  EPBOARD.page = n;
  await loadEpisodeBoard(EPBOARD.project_id);
}
async function renderModelRouting(projectId) {
  const box = $("#mroutebody"); if (!box) return;
  try {
    const d = await api("/api/dramas/" + projectId + "/model-routing");
    box.innerHTML = `<div class="table-scroll"><table><thead><tr>
        <th>类型</th><th>全局模型</th><th>项目覆盖模型</th><th>项目 API URL</th><th>启用</th></tr></thead>
      <tbody>${(d.kinds || []).map(k => `<tr data-kind="${esc(k.kind)}">
        <td>${esc(k.label)}</td>
        <td class="muted">${esc(k.global_model || "—")}${k.global_key_set ? "" : " · 未配置 Key"}</td>
        <td><input class="mr-model" value="${esc(k.model)}" placeholder="${esc(k.global_model || "继承全局")}"></td>
        <td><input class="mr-url" value="${esc(k.api_url)}" placeholder="${esc(k.global_api_url || "继承全局")}"></td>
        <td><input class="mr-enabled" type="checkbox" ${k.enabled ? "checked" : ""} style="width:auto"></td></tr>`).join("")}
      </tbody></table></div>
      <div class="form-actions" style="margin-top:12px">
        <button class="btn sm" onclick="saveModelRouting(${projectId})">保存路由</button>
        <span class="muted" style="font-size:var(--fs-sm)">${esc(d.note || "")}</span></div>`;
  } catch (e) {
    box.innerHTML = `<div class="muted" style="color:var(--bad)">模型路由加载失败：${esc(e.message)}</div>`;
  }
}
async function saveModelRouting(projectId) {
  const routes = {};
  document.querySelectorAll("#mroutebody tr[data-kind]").forEach(tr => {
    routes[tr.dataset.kind] = {
      model: tr.querySelector(".mr-model").value.trim(),
      api_url: tr.querySelector(".mr-url").value.trim(),
      enabled: tr.querySelector(".mr-enabled").checked,
    };
  });
  confirmDialog(
    "确认保存项目专属模型路由？",
    "此设置仅覆盖当前项目的模型路由，留空项将继续沿用全局模型设置。",
    async () => {
      try {
        await api("/api/dramas/" + projectId + "/model-routing", { method: "PUT",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ routes }) });
        toast("项目模型路由已保存"); renderModelRouting(projectId);
      } catch (e) { toast("保存失败：" + e.message); }
    },
    "确认保存",
    [
      "<b>提示：</b>如果你已配置全局百炼最强模型，所有输入框保持留空即可自动继承，无需手动填写。",
    ]
  );
}
async function renderStageDetail(st, stageName) {
  const eff = st || (stageName ? { stage: stageName, status: "pending", artifact: {}, violations: [] } : null);
  await _renderStageDetail(eff);
  attachParams(eff);
}
async function _renderStageDetail(st) {
  const el = $("#stagedetail"); if (!el) return;
  if (!st) { el.innerHTML = `<div class="detail empty">${ico("play")}<div>该阶段尚无运行结果</div><div class="muted" style="font-size:var(--fs-sm);margin-top:4px">点击右上角「运行流水线」生成</div></div>`; return; }
  const art = st.artifact || {};
  const modCode = (st.stage.match(/^M\d+/) || [""])[0];
  const stPill = st.status === "passed"
    ? `<span class="pill ok">✓ 通过</span>`
    : (st.status === "pending" ? `<span class="pill">0% · 未运行流水线</span>` : `<span class="pill bad">✗ 失败</span>`);
  const isEpLinked = ["M2 剧本", "M4 分镜", "M5 摄影"].includes(st.stage);
  const scopePill = isEpLinked
    ? `<span class="pill gold">联动：第 ${CUR_EP} 集</span>`
    : `<span class="pill">全剧共享 · 不随集数变化</span>`;
  const headTitle = st.stage === "M5 摄影" ? `M5 摄影 · 第 ${CUR_EP} 集视频与配音成片台`
    : (st.stage === "M2 剧本" ? `M2 剧本 · 第 ${CUR_EP} 集`
      : (st.stage === "M4 分镜" ? `M4 分镜 · 第 ${CUR_EP} 集关键帧` : st.stage));
  const head = `<div class="head"><h2 style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">${headTitle} ${scopePill}</h2>
      <span style="display:flex;gap:8px;align-items:center">
        <button class="btn ghost sm" onclick="openHelp('${modCode}')">本模块指南</button>
        ${stPill}</span></div>`;
  const viol = (st.violations && st.violations.length) ? `<div style="margin-top:12px;color:var(--bad)">违规：${st.violations.map(esc).join("；")}</div>` : "";
  // 供应商阶段 → 三段式追踪
  if (/供应商/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}<div id="provview"><div class="skeleton" style="width:50%"></div><div class="skeleton"></div></div></div>`;
    return renderProviders();
  }
  // 成本阶段 → 看板
  if (/成本/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}<div id="costview"><div class="skeleton" style="width:50%"></div><div class="skeleton"></div></div></div>`;
    return renderCost();
  }
  // 母版阶段 → 规格 + QC 逐项
  if (/母版/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}<div id="qcview"><div class="skeleton" style="width:60%"></div><div class="skeleton"></div><div class="skeleton" style="width:80%"></div></div></div>`;
    return renderQC();
  }
  // 一致性阶段 → QC 指标 + 连续性表
  if (/一致性/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}${stageBody(st.stage, art)}<div id="contview"></div></div>`;
    return renderContinuity();
  }
  // 选角阶段 → 角色工作台（持久化角色）
  if (/选角/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}<div id="castview"><div class="skeleton" style="width:40%"></div><div class="skeleton"></div></div></div>`;
    return renderCast();
  }
  // 剧本阶段 → 剧本编辑器（可编辑场次 + 结构健康度）
  if (/剧本/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}<div id="scriptview"><div class="skeleton" style="width:40%"></div><div class="skeleton"></div></div></div>`;
    return renderScript();
  }
  // 门禁阶段 → 门禁工作台（AADO 好莱坞级：五门禁署名）
  if (/门禁/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}<div id="gateview">加载门禁…</div></div>`;
    return renderGates();
  }
  // 剪辑阶段 → 时间线视图
  if (/剪辑/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}<div id="tlview">加载时间线…</div></div>`;
    return renderTimeline();
  }
  // 摄影阶段（M5）→ 视频与配音成片直看工作台（支持 0% 进度列出全部分镜 + 直接播放已生成视频/音频）
  if (/摄影/.test(st.stage)) {
    el.innerHTML = `<div class="detail">${head}<div id="mediaview"><div class="skeleton" style="width:40%"></div><div class="skeleton"></div></div></div>`;
    return renderMediaGallery();
  }
  // 分镜阶段（M4）→ 分镜关键帧工作台
  if (/分镜/.test(st.stage)) {
    if (SBCUR !== CUR.id) { SBSEL.clear(); SBCUR = CUR.id; }
    el.innerHTML = `<div class="detail">${head}<div id="sbwork"><div class="skeleton" style="width:40%"></div><div class="skeleton"></div></div></div>`;
    return renderStoryboard();
  }
  const emptyNote = st.status === "pending"
    ? `<div class="muted" style="padding:12px 0">该模块尚未运行流水线（当前进度 0%）。点击右上角「运行流水线」即可完成体检并产出本模块数据。</div>`
    : stageBody(st.stage, art);
  el.innerHTML = `<div class="detail">${head}${emptyNote}${viol}</div>`;
  // 交付阶段 → 版本历史（真实 Run 记录）
  if (/交付/.test(st.stage)) return renderVersions();
}

/* ---------- M5 视频与配音成片直看工作台（支持 0 进度列出全镜头 + 直接播放视频/配音） ---------- */
async function renderMediaGallery() {
  const box = $("#mediaview"); if (!box) return;
  let shots = [], pgTasks = [], loadErr = null;
  try {
    const [shRes, pgRes] = await Promise.all([
      api("/api/dramas/" + CUR.id + "/shots?episode=" + CUR_EP),
      api("/api/playground/tasks").catch(() => []),
    ]);
    shots = Array.isArray(shRes) ? shRes : [];
    pgTasks = Array.isArray(pgRes) ? pgRes : [];
  } catch (e) { loadErr = e; }
  if (loadErr) {
    box.innerHTML = `<div class="card empty" style="color:var(--bad)">加载视频与配音失败：${esc(loadErr.message)}
      <div style="margin-top:12px"><button class="btn" onclick="renderMediaGallery()">重试</button></div></div>`;
    return;
  }
  const withImg = shots.filter(s => isMediaUrl(s.image_key));
  const withVideo = shots.filter(s => isMediaUrl((s.continuity || {}).video_url));
  const pendingVideo = shots.filter(s => (s.continuity || {}).video_status === "生成中");
  const failedShots = shots.filter(s => (s.continuity || {}).video_status === "失败");
  const withVoice = shots.filter(s => isMediaUrl((s.continuity || {}).voice_url));
  const vPct = shots.length ? Math.round(withVideo.length / shots.length * 100) : 0;
  const aPct = shots.length ? Math.round(withVoice.length / shots.length * 100) : 0;

  const pgMedia = pgTasks.filter(t => isMediaUrl(t.result_key) && (/视频|配音|音频|video|tts/i.test(t.kind || "") || /\.(mp4|mov|webm|mp3|wav)(\?|$)/i.test(t.result_key || "")));

  EP_PLAYER.shots = withVideo.map(s => {
    const cont = s.continuity || {};
    return {
      id: s.id,
      shot_no: s.shot_no,
      scene_no: s.scene_no,
      size: s.size || "",
      move: s.move || "",
      duration: s.duration || 5,
      characters: s.characters || [],
      dialogue: s.dialogue || "",
      video_url: cont.video_url || "",
      voice_url: isMediaUrl(cont.voice_url) ? cont.voice_url : "",
    };
  });
  if (EP_PLAYER.idx >= EP_PLAYER.shots.length) EP_PLAYER.idx = 0;

  const composedEp = ((CUR && CUR.source_meta && CUR.source_meta.composed_episodes) || {})[String(CUR_EP)] || null;
  const hasComposed = Boolean(composedEp && isMediaUrl(composedEp.url));
  const compW = Number((composedEp && composedEp.width) || 720);
  const compH = Number((composedEp && composedEp.height) || 1280);
  const isVerticalEp = compH >= compW;
  const epDurSec = Number((composedEp && composedEp.duration_sec) || 0);
  const compShots = shots.filter(s => isMediaUrl((s.continuity || {}).video_url) || isMediaUrl(s.image_key));
  const rawClipDurSum = compShots.reduce((acc, s) => acc + Math.max(1, Number((s.continuity || {}).video_duration_req || s.duration || 3)), 0) || 1;
  const compChapters = (() => {
    let acc = 0;
    return compShots.map((s, idx) => {
      const d = Math.max(1, Number((s.continuity || {}).video_duration_req || s.duration || 3));
      const start = epDurSec > 0 ? (acc / rawClipDurSum) * epDurSec : acc;
      acc += d;
      const end = epDurSec > 0 ? (acc / rawClipDurSum) * epDurSec : acc;
      return {
        idx,
        id: s.id,
        shot_no: s.shot_no,
        scene_no: s.scene_no,
        start,
        end,
        dialogue: s.dialogue || "",
        summary: (s.dialogue || s.prompt || "").slice(0, 64),
        hasVoice: isMediaUrl((s.continuity || {}).voice_url),
      };
    });
  })();
  window._COMP_CHAPTERS = compChapters;
  const fmtMMSS = (sec) => {
    const s = Math.max(0, Math.floor(sec || 0));
    return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
  };
  const compDurLabel = epDurSec >= 60
    ? `${Math.floor(epDurSec / 60)} 分 ${Math.round(epDurSec % 60)} 秒`
    : `${Math.round(epDurSec)} 秒`;

  const composedSection = hasComposed
    ? `<div class="card" id="ep_composed_card" style="margin-bottom:18px;padding:18px;border-color:var(--ok);background:linear-gradient(135deg, rgba(16,185,129,.05), rgba(16,185,129,.01) 45%, transparent)">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;flex-wrap:wrap;gap:10px">
          <div>
            <b style="display:inline-flex;align-items:center;gap:6px;font-size:var(--fs-h2)">${ico("film")} 第 ${CUR_EP} 集完整合成成片 <span class="pill ok" style="font-size:11px;font-weight:500">MP4 成片 · ${composedEp.clips}/${composedEp.total_shots} 镜</span></b>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:3px">
              时长 ${compDurLabel} · ${compW}×${compH} @ ${composedEp.fps || 24}fps · ${((composedEp.size_bytes || 0) / 1048576).toFixed(1)} MB · 已混入 ${composedEp.voice_clips || 0} 条配音 &amp; 烧录 ${composedEp.subtitle_clips || 0} 句中文字幕 · 合成于 ${esc(composedEp.composed_at || "")}
            </div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            ${isVerticalEp ? `<button class="btn ghost sm" id="ep_safezone_btn" onclick="togglePhoneSafeZone()">📱 手机安全区遮罩</button>` : ""}
            <a class="btn sm" href="${esc(composedEp.url)}" download="drama-${CUR.id}-ep${String(CUR_EP).padStart(2, "0")}.mp4">⬇ 下载第 ${CUR_EP} 集完整 MP4</a>
            <a class="btn ghost sm" href="${esc(composedEp.url)}" target="_blank">↗ 全屏新窗口播放</a>
            <button class="btn ghost sm" id="ep_recompose_btn" onclick="composeEpisodeMp4()">↻ 重新合成</button>
          </div>
        </div>
        ${isVerticalEp
          ? `<div style="display:flex;flex-wrap:wrap;gap:20px;align-items:stretch">
              <div style="position:relative;flex:0 0 330px;max-width:100%;aspect-ratio:${compW}/${compH};background:#000;border-radius:14px;overflow:hidden;border:1px solid var(--line);box-shadow:0 12px 30px rgba(15,23,42,.14)">
                <video id="ep_composed_vid" src="${esc(composedEp.url)}" controls playsinline ontimeupdate="epComposedSyncTime()" style="width:100%;height:100%;object-fit:contain;display:block;background:#000"></video>
                <div id="ep_safezone_mask" style="display:none;position:absolute;inset:0;pointer-events:none">
                  <div style="position:absolute;top:0;left:0;right:0;height:8%;background:rgba(239,68,68,.22);border-bottom:1px dashed rgba(255,255,255,.7);color:#fff;font-size:10px;padding:4px 8px">顶部状态栏遮挡区 (8%)</div>
                  <div style="position:absolute;right:0;top:45%;bottom:18%;width:18%;background:rgba(239,68,68,.22);border-left:1px dashed rgba(255,255,255,.7);color:#fff;font-size:10px;display:flex;align-items:center;justify-content:center;writing-mode:vertical-rl">右侧互动区</div>
                  <div style="position:absolute;bottom:0;left:0;right:0;height:16%;background:rgba(239,68,68,.26);border-top:1px dashed rgba(255,255,255,.8);color:#fff;font-size:10px;padding:4px 8px">底部文案/进度条遮挡区 (16%) · 字幕需位于此线上方</div>
                </div>
              </div>
              <div style="flex:1 1 380px;min-width:0;display:flex;flex-direction:column;max-height:586px;background:var(--surface,#fff);border:1px solid var(--line);border-radius:12px;overflow:hidden">
                <div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;padding:12px 14px;border-bottom:1px solid var(--line);background:rgba(15,23,42,.015)">
                  <div><div class="muted" style="font-size:11px">成片时长</div><b style="font-size:14px">${compDurLabel}</b></div>
                  <div><div class="muted" style="font-size:11px">镜数覆盖</div><b style="font-size:14px">${composedEp.clips}/${composedEp.total_shots} 镜</b></div>
                  <div><div class="muted" style="font-size:11px">配音 / 字幕</div><b style="font-size:14px">${composedEp.voice_clips || 0} 条 / ${composedEp.subtitle_clips || 0} 句</b></div>
                  <div><div class="muted" style="font-size:11px">画面规格</div><b style="font-size:14px">${compW}×${compH}</b></div>
                </div>
                <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 14px;border-bottom:1px solid var(--line);font-size:12px">
                  <b>成片分镜章节（点任意镜头直跳对应画面）</b>
                  <span class="muted" id="ep_comp_cur_lbl">当前：准备播放</span>
                </div>
                <div id="ep_comp_chapters" style="flex:1;overflow-y:auto;padding:6px 8px">
                  ${compChapters.map(ch => `
                    <div data-comp-idx="${ch.idx}" onclick="epComposedSeek(${ch.idx})" style="display:flex;align-items:flex-start;gap:10px;padding:8px 10px;border-radius:8px;cursor:pointer;border:1px solid transparent;transition:background .12s">
                      <span class="pill" style="font-size:11px;font-variant-numeric:tabular-nums;flex-shrink:0">${fmtMMSS(ch.start)}</span>
                      <div style="min-width:0;flex:1">
                        <div style="display:flex;align-items:center;gap:6px;font-size:12px">
                          <b>镜 ${ch.shot_no}</b>
                          <span class="muted">场 ${ch.scene_no}</span>
                          ${ch.hasVoice ? `<span class="pill ok" style="font-size:10px;padding:1px 6px">配音</span>` : ""}
                        </div>
                        <div class="muted" style="font-size:12px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(ch.summary || "无文字描述")}</div>
                      </div>
                      <button class="btn ghost sm" onclick="event.stopPropagation();sbOpen('${ch.id}', ${ch.shot_no})" style="padding:2px 8px;font-size:11px;flex-shrink:0">单镜</button>
                    </div>`).join("")}
                </div>
              </div>
            </div>`
          : `<div style="background:#000;border-radius:12px;overflow:hidden;width:100%;aspect-ratio:${compW}/${compH};max-height:560px;border:1px solid var(--line);box-shadow:0 12px 30px rgba(15,23,42,.14)">
              <video id="ep_composed_vid" src="${esc(composedEp.url)}" controls playsinline ontimeupdate="epComposedSyncTime()" style="width:100%;height:100%;object-fit:contain;display:block;background:#000"></video>
            </div>`
        }
      </div>`
    : "";

  const theaterInner = withVideo.length
    ? `<div class="card" id="ep_theater_card" style="margin-bottom:18px;padding:16px;border-color:var(--accent)">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;flex-wrap:wrap;gap:8px">
          <div>
            <b style="display:inline-flex;align-items:center;gap:6px;font-size:var(--fs-table)">${ico("film")} 第 ${CUR_EP} 集短剧连播预览台（${withVideo.length} 段成片 · 按镜序自动连播）</b>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:2px">浏览器按镜序即时连播预览，也可点右侧按钮由服务端 ffmpeg 合成带配音与中文字幕的单一成片 MP4。</div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <label style="display:inline-flex;align-items:center;gap:6px;font-size:var(--fs-meta);cursor:pointer;color:var(--dim)">
              <input type="checkbox" id="ep_sync_voice" ${EP_PLAYER.syncVoice ? "checked" : ""} onchange="epPlayerToggleVoice(this.checked)" style="width:auto;margin:0">
              同步播独立配音轨（静音视频原声）
            </label>
            <button class="btn ghost sm" id="ep_compose_btn" onclick="composeEpisodeMp4()">🎬 合成第 ${CUR_EP} 集完整 MP4</button>
            <button class="btn sm" id="ep_play_all_btn" onclick="epPlayerPlayAll()">▶ 连播第 ${CUR_EP} 集预览成片</button>
          </div>
        </div>
        <div style="position:relative;background:#000;border-radius:10px;overflow:hidden;max-width:460px;margin:0 auto 12px;border:1px solid var(--line)">
          <video id="ep_player_vid" src="${esc(EP_PLAYER.shots[EP_PLAYER.idx].video_url)}" controls playsinline onended="epPlayerOnEnded()" style="width:100%;max-height:460px;display:block;background:#000"></video>
          <audio id="ep_player_aud" style="display:none"></audio>
          <div id="ep_player_badge" style="position:absolute;top:10px;left:10px;background:rgba(0,0,0,.68);color:#fff;padding:4px 10px;border-radius:999px;font-size:12px;pointer-events:none"></div>
          <div id="ep_player_sub" style="position:absolute;left:12px;right:12px;bottom:46px;text-align:center;pointer-events:none;display:none">
            <span id="ep_player_sub_txt" style="display:inline-block;background:rgba(0,0,0,.74);color:#fff;padding:6px 14px;border-radius:8px;font-size:var(--fs-h2);font-weight:600;line-height:1.4;max-width:92%;box-shadow:0 2px 10px rgba(0,0,0,.45)"></span>
          </div>
        </div>
        <div style="display:flex;justify-content:center;gap:8px;align-items:center;margin-bottom:10px;flex-wrap:wrap">
          <button class="btn ghost sm" onclick="epPlayerStep(-1)">◀ 上一镜</button>
          <button class="btn sm" onclick="epPlayerPlayPause()" id="ep_pp_btn">▶ 播放 / 暂停</button>
          <button class="btn ghost sm" onclick="epPlayerStep(1)">下一镜 ▶</button>
          <span class="muted" id="ep_player_pos" style="font-size:var(--fs-meta);margin-left:6px"></span>
        </div>
        <div id="ep_player_pills" style="display:flex;gap:6px;flex-wrap:wrap;justify-content:center">
          ${EP_PLAYER.shots.map((s, i) => `<button class="btn ${i === EP_PLAYER.idx ? "" : "ghost"} sm" data-epidx="${i}" onclick="epPlayerJump(${i}, true)" style="padding:3px 9px;font-size:11px">镜 ${s.shot_no}${s.dialogue ? " · 词" : ""}</button>`).join("")}
        </div>
      </div>`
    : "";

  const theaterPlayerSection = withVideo.length
    ? (hasComposed
        ? `${composedSection}<details style="margin-bottom:18px"><summary class="muted" style="cursor:pointer;font-size:var(--fs-sm);padding:6px 2px">展开分镜逐段连播预览台（${withVideo.length} 段 · 调试单镜衔接）</summary><div style="margin-top:8px">${theaterInner}</div></details>`
        : theaterInner)
    : "";

  const videoReadySection = withVideo.length
    ? `${theaterPlayerSection}<details class="params" style="margin-bottom:18px"${hasComposed ? "" : " open"}>
        <summary>展开单镜独立视频卡片（${withVideo.length} 段 · 另有 ${withVoice.length} 条台词配音可在下方清单试听）</summary>
        <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(300px,1fr));margin-top:12px">
          ${withVideo.map(s => {
            const cont = s.continuity || {};
            const vUrl = cont.video_url || "", aUrl = cont.voice_url || "";
            return `<div class="card" style="padding:12px">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
                <b>镜 ${s.shot_no} · 场 ${s.scene_no}</b>
                <div style="display:flex;gap:6px">
                  <a class="btn ghost sm" href="${esc(vUrl)}" target="_blank">下载 MP4</a>
                  <button class="btn ghost sm" onclick="sbOpen('${s.id}', ${s.shot_no})">导演台</button>
                </div>
              </div>
              <video src="${esc(vUrl)}" controls playsinline preload="none" style="width:100%;max-height:280px;border-radius:8px;background:#000;margin-bottom:8px"></video>
              ${isMediaUrl(aUrl) ? `<audio src="${esc(aUrl)}" controls style="width:100%;margin-bottom:6px"></audio>` : ""}
              <div class="muted" style="font-size:12px">${esc(s.dialogue || (s.prompt || "").slice(0, 70))}</div>
            </div>`;
          }).join("")}
        </div>
      </details>`
    : `<div class="card" style="margin-bottom:16px;border-style:dashed">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
          <div>
            <b style="font-size:var(--fs-table)">第 ${CUR_EP} 集尚未生成镜头视频（0 / ${shots.length} 镜）</b>
            <div class="muted" style="font-size:var(--fs-sm);margin-top:4px">
              先在「分镜图」选好静态画面，再点下方任意镜头的「打开导演台 → 用当前关键帧生视频」，完成后就会直接置顶在这里播放。
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="btn ghost sm" onclick="pickStage('M4 分镜')">去分镜图选图</button>
            ${shots.length ? `<button class="btn sm" onclick="sbOpen('${shots[0].id}', ${shots[0].shot_no})">${ico("film")} 打开第 1 镜生视频</button>` : `<button class="btn sm" onclick="genShots()">先派生分镜表</button>`}
          </div>
        </div>
      </div>`;

  const shotListSection = shots.length
    ? `<div style="display:flex;justify-content:space-between;align-items:center;margin:14px 0 10px;flex-wrap:wrap;gap:8px">
        <h3 style="margin:0;font-size:var(--fs-table)">第 ${CUR_EP} 集全部分镜视频与配音清单（${shots.length} 镜）</h3>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          ${failedShots.length ? `<button class="btn sm" onclick="openSafeRegenFailed()">${ico("sparkle")} 一键 AI 防撞脸选风格重生（${failedShots.length} 镜）</button>` : ""}
          ${pendingVideo.length ? `<button class="btn ghost sm" onclick="refreshAllPendingVideos()">刷新 ${pendingVideo.length} 个渲染中视频</button>` : ""}
        </div>
      </div>
      <div class="card" style="padding:0;margin-bottom:16px"><div class="table-scroll"><table>
        <thead><tr><th>镜头</th><th>关键帧</th><th style="min-width:210px">视频状态</th><th>台词配音</th><th style="max-width:220px">台词/画面概要</th><th style="text-align:right">操作</th></tr></thead>
        <tbody>${shots.map(s => {
          const cont = s.continuity || {};
          const hasImg = isMediaUrl(s.image_key);
          const vSt = cont.video_status || "未生成";
          const vErr = cont.video_error || "";
          const hasV = isMediaUrl(cont.video_url);
          const hasA = isMediaUrl(cont.voice_url);
          const rMode = cont.render_mode || s.planned_render_mode || "i2v";
          const isAnimPlanned = rMode === "animatic_hybrid" && !hasV && vSt !== "生成中" && vSt !== "失败";
          const modeReason = s.planned_reason || cont.hybrid_plan_reason || "";
          const vPillCls = vSt === "生成中" ? "gold" : (vSt === "失败" ? "bad" : (hasV ? "ok" : (isAnimPlanned ? (hasImg ? "acc" : "") : "")));
          const vPillTxt = vSt === "生成中"
            ? "云端渲染中"
            : (vSt === "失败"
              ? "生成失败"
              : (hasV
                ? "⚡ 真视频已完成"
                : (isAnimPlanned ? (hasImg ? "🎬 1080P 动态漫就绪" : "🎬 规划为动态漫") : "⚡ 爆点待生视频")));
          const pinBtn = isAnimPlanned
            ? `<button class="btn ghost sm" onclick="toggleShotRenderMode(${s.id}, 'i2v')" title="强制将该镜升级为云端真视频 I2V">↑ 升真视频</button> `
            : (!hasV && vSt !== "生成中"
              ? `<button class="btn ghost sm" onclick="toggleShotRenderMode(${s.id}, 'animatic_hybrid')" title="将该镜切为 1080P 动态漫以省视频费">↓ 切动态漫</button> `
              : "");
          return `<tr>
            <td style="white-space:nowrap"><b>镜 ${s.shot_no}</b> <span class="muted">场 ${s.scene_no} · ${s.duration}s</span></td>
            <td style="white-space:nowrap"><span class="pill ${hasImg ? "ok" : ""}" style="font-size:11px">${hasImg ? "有图" : "待出图"}</span></td>
            <td style="min-width:210px;max-width:270px;white-space:normal">
              <span class="pill ${vPillCls}" style="font-size:11px" title="${esc(modeReason)}">${vPillTxt}</span>
              ${cont.pin_render_mode ? `<span class="pill" style="font-size:10px;margin-left:4px" title="导演手动锁定渲染模式">手动锁</span>` : ""}
              ${vErr ? `<div style="color:var(--bad);font-size:11px;margin-top:4px;line-height:1.45;white-space:normal;word-break:break-word">${esc(vErr)}</div>` : ""}</td>
            <td style="white-space:nowrap">${hasA ? `<audio src="${esc(cont.voice_url)}" controls style="height:28px;max-width:160px"></audio>` : `<span class="muted" style="font-size:11px">未配音</span>`}</td>
            <td class="muted" style="max-width:220px;font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(s.dialogue || s.prompt || "")}">${esc((s.dialogue || s.prompt || "—").slice(0, 42))}</td>
            <td style="white-space:nowrap;text-align:right">
              ${vSt === "生成中" ? `<button class="btn ghost sm" onclick="refreshShotVideo('${s.id}')">刷新</button> ` : ""}
              ${vSt === "失败" ? `<button class="btn sm" onclick="openSafeRegenModal([{id:${s.id},shot_no:${s.shot_no}}])">${ico("sparkle")} AI防撞脸重生</button> ` : ""}
              ${hasV && hasA ? `<button class="btn ghost sm" onclick="runSurgicalLipsync('${s.id}', ${s.shot_no})" title="仅针对本镜执行单镜手术级口型对齐修复">${cont.lipsync_applied ? "✓ 已口型修复" : "👄 口型修复"}</button> ` : ""}
              ${pinBtn}<button class="btn ${hasV || vSt === "失败" || isAnimPlanned ? "ghost" : ""} sm" onclick="sbOpen('${s.id}', ${s.shot_no})">${vSt === "失败" ? "导演台" : (hasV ? "重做" : (isAnimPlanned ? "导演台" : "生视频/配音"))}</button>
            </td>
          </tr>`;
        }).join("")}</tbody></table></div></div>`
    : `<div class="card" style="margin-bottom:16px;padding:16px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <div class="muted">本集尚无分镜表（0 镜）。先启动制作生成剧本与分镜，或前往「分镜图」使用 AI 导演拆镜。</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn sm" onclick="confirmRunPipeline(${CUR.id})">${ico("play")} 运行流水线</button>
          <button class="btn ghost sm" onclick="pickStage('M4 分镜')">前往分镜图</button>
        </div>
      </div>`;

  const pgSection = pgMedia.length
    ? `<details class="params" style="margin-top:14px">
        <summary>全站生成台最近记录（跨项目共享 · 共 ${pgMedia.length} 条可直播）</summary>
        <div style="margin-top:12px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">
            <div class="muted" style="font-size:var(--fs-sm)">以下为全站「生成台」实测生成的真实视频/配音（不归属特定分集，随时可试看或下载）。</div>
            <button class="btn ghost sm" onclick="go('playground')">前往生成台</button>
          </div>
          <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(300px,1fr))">
            ${pgMedia.map(t => {
              const url = t.result_key || "";
              const isVid = /视频|video/i.test(t.kind || "") || /\.(mp4|mov|webm)(\?|$)/i.test(url);
              return `<div class="card" style="padding:12px">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
                  <b>#${t.id} · ${esc(t.kind || "媒体")}</b>
                  <span class="pill ok" style="font-size:11px">${esc(t.model || "")}</span>
                </div>
                ${isVid
                  ? `<video src="${esc(url)}" controls playsinline style="width:100%;max-height:240px;border-radius:8px;background:#000;margin-bottom:8px"></video>
                     <a class="btn ghost sm" href="${esc(url)}" target="_blank">下载视频 MP4</a>`
                  : `<audio src="${esc(url)}" controls style="width:100%;margin-bottom:8px"></audio>
                     <a class="btn ghost sm" href="${esc(url)}" target="_blank">下载音频</a>`}
                <div class="muted" style="font-size:11px;margin-top:8px;line-height:1.5">${esc((t.prompt || "").slice(0, 80))}</div>
              </div>`;
            }).join("")}
          </div>
        </div>
      </details>`
    : "";

  box.innerHTML = `
    ${videoReadySection}
    <div style="display:flex;gap:12px;flex-wrap:wrap;align-items:center;padding:8px 12px;border:1px solid var(--line);border-radius:8px;font-size:var(--fs-sm);color:var(--dim);margin-bottom:12px">
      <span>本集视频 <b style="color:var(--ink)">${withVideo.length}/${shots.length}</b>（${vPct}%）</span>
      <span>·</span>
      <span>配音 <b style="color:var(--ink)">${withVoice.length}/${shots.length}</b>（${aPct}%）</span>
      <span>·</span>
      <span>关键帧 <b style="color:var(--ink)">${withImg.length}/${shots.length}</b></span>
      ${pendingVideo.length ? `<span>·</span><span class="pill gold" style="font-size:11px">${pendingVideo.length} 个云端渲染中</span>` : ""}
    </div>
    ${shotListSection}
    ${pgSection}`;
  if (EP_PLAYER.shots.length) epPlayerSyncUI(false);
}
const EP_PLAYER = { shots: [], idx: 0, syncVoice: false, autoNext: true };
function epPlayerSyncUI(autoplay) {
  const s = EP_PLAYER.shots[EP_PLAYER.idx];
  const vid = $("#ep_player_vid"), aud = $("#ep_player_aud");
  if (!s || !vid) return;
  const badge = $("#ep_player_badge"), sub = $("#ep_player_sub"), subTxt = $("#ep_player_sub_txt"), pos = $("#ep_player_pos");
  if (badge) {
    const ch = (s.characters || []).join("、");
    badge.textContent = `镜 ${s.shot_no} · 场 ${s.scene_no}${ch ? " · " + ch : ""}${s.size ? " · " + s.size : ""}`;
  }
  if (sub && subTxt) {
    if (s.dialogue) {
      subTxt.textContent = s.dialogue;
      sub.style.display = "block";
    } else {
      sub.style.display = "none";
    }
  }
  if (pos) pos.textContent = `第 ${EP_PLAYER.idx + 1} / ${EP_PLAYER.shots.length} 段（镜 ${s.shot_no}）`;
  $$("#ep_player_pills button").forEach((b, i) => {
    b.className = "btn " + (i === EP_PLAYER.idx ? "" : "ghost") + " sm";
  });
  if (vid.getAttribute("src") !== s.video_url) {
    vid.setAttribute("src", s.video_url);
    vid.load();
  }
  vid.muted = Boolean(EP_PLAYER.syncVoice && s.voice_url);
  if (aud) {
    aud.pause();
    if (EP_PLAYER.syncVoice && s.voice_url) {
      aud.setAttribute("src", s.voice_url);
      aud.currentTime = 0;
    } else {
      aud.removeAttribute("src");
    }
  }
  if (autoplay) {
    vid.play().catch(() => {});
    if (aud && EP_PLAYER.syncVoice && s.voice_url) aud.play().catch(() => {});
  }
}
function epPlayerJump(i, autoplay) {
  if (!EP_PLAYER.shots.length) return;
  EP_PLAYER.idx = Math.max(0, Math.min(EP_PLAYER.shots.length - 1, i));
  epPlayerSyncUI(autoplay);
}
async function runSurgicalLipsync(shotId, shotNo) {
  toast(`正在为镜 ${shotNo} 执行手术级口型对齐修复…`, "info");
  try {
    const res = await api(`/api/shots/${shotId}/lipsync`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    toast(`镜 ${shotNo} 口型修复完成${res.real ? "（已替换高清口型视频）" : "（模拟验证模式）"}`, "ok");
    await renderMediaGallery();
  } catch (e) {
    toast(`镜 ${shotNo} 口型修复失败：${e.message || e}`, "bad");
  }
}
function epPlayerPlayAll() {
  if (!EP_PLAYER.shots.length) return;
  EP_PLAYER.autoNext = true;
  epPlayerJump(0, true);
}
async function jumpToComposedEpisode(epNo) {
  if (epNo && Number(epNo) !== Number(CUR_EP)) {
    CUR_EP = Number(epNo);
    const sel = $("#ep_select");
    if (sel) sel.value = String(CUR_EP);
  }
  await pickStage("M5 摄影");
  const card = $("#ep_composed_card");
  if (card && card.scrollIntoView) card.scrollIntoView({ behavior: "smooth", block: "start" });
}
function togglePhoneSafeZone() {
  const mask = $("#ep_safezone_mask");
  const btn = $("#ep_safezone_btn");
  if (!mask) return;
  const on = mask.style.display === "none";
  mask.style.display = on ? "block" : "none";
  if (btn) btn.className = on ? "btn sm" : "btn ghost sm";
}
function epComposedSeek(idx) {
  const chs = window._COMP_CHAPTERS || [];
  const ch = chs[idx];
  const vid = $("#ep_composed_vid");
  if (!ch || !vid) return;
  vid.currentTime = Math.max(0, Number(ch.start || 0));
  vid.play().catch(() => {});
  epComposedSyncTime();
}
function epComposedSyncTime() {
  const chs = window._COMP_CHAPTERS || [];
  const vid = $("#ep_composed_vid");
  if (!chs.length || !vid) return;
  const t = Number(vid.currentTime || 0);
  let active = 0;
  for (let i = 0; i < chs.length; i++) {
    if (t >= chs[i].start - 0.15) active = i;
  }
  const lbl = $("#ep_comp_cur_lbl");
  if (lbl && chs[active]) lbl.textContent = `当前：镜 ${chs[active].shot_no}（场 ${chs[active].scene_no}）`;
  $$("#ep_comp_chapters [data-comp-idx]").forEach(el => {
    const on = Number(el.getAttribute("data-comp-idx")) === active;
    el.style.background = on ? "rgba(16,185,129,.10)" : "transparent";
    el.style.borderColor = on ? "rgba(16,185,129,.35)" : "transparent";
  });
}
async function composeEpisodeMp4() {
  if (!CUR || !CUR.id) return;
  const hasOld = !!(CUR.source_meta && CUR.source_meta.composed_episodes && CUR.source_meta.composed_episodes[String(CUR_EP)]);
  confirmDialog(
    hasOld ? `确认重新合成第 ${CUR_EP} 集完整 MP4？` : `确认合成第 ${CUR_EP} 集完整 MP4？`,
    hasOld
      ? "将基于当前最新镜头视频、配音与字幕重新执行四轨 FFmpeg 合成，并替换本集现有成片文件。"
      : "将把本集所有已完成的镜头视频、配音、连续环境音、BGM 与中文字幕合成为一条完整成片。",
    async () => {
      const btn = $("#ep_compose_btn") || $("#ep_recompose_btn");
      const orig = btn ? btn.textContent : "";
      if (btn) { btn.disabled = true; btn.textContent = "正在三轨合成整集 MP4…"; }
      try {
        toast("正在将第 " + CUR_EP + " 集分镜视频、配音、连续环境音与 BGM 合成为电影级 MP4（约 30–90 秒）…", "info");
        const res = await api("/api/dramas/" + CUR.id + "/episodes/" + CUR_EP + "/compose", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          timeoutMs: API_LONG_TIMEOUT_MS,
          body: JSON.stringify({ burn_subtitles: true, mix_voice: true, enable_bgm: true, enable_ambience: true }),
        });
        if (CUR) {
          CUR.source_meta = CUR.source_meta || {};
          CUR.source_meta.composed_episodes = CUR.source_meta.composed_episodes || {};
          CUR.source_meta.composed_episodes[String(CUR_EP)] = res;
        }
        toast("第 " + CUR_EP + " 集电影级 MP4 合成完成（" + (res.clips || 0) + " 镜 / " + Math.round(res.duration_sec || 0) + " 秒）", "ok");
        await renderMediaGallery();
        loadEpisodeProgress(CUR.id, CUR_EP);
      } catch (e) {
        toast("整集 MP4 合成失败：" + (e.message || e), "bad");
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = orig; }
      }
    },
    hasOld ? "确认重新合成" : "确认开始合成",
    [
      "<b>费用说明：</b>本地 FFmpeg 合成，<b>不消耗</b>模型 API 额度。",
      "<b>耗时预计：</b>约 30–90 秒，完成后会自动刷新成片播放器。",
    ]
  );
}
function epPlayerStep(delta) {
  if (!EP_PLAYER.shots.length) return;
  const nxt = (EP_PLAYER.idx + delta + EP_PLAYER.shots.length) % EP_PLAYER.shots.length;
  epPlayerJump(nxt, true);
}
function epPlayerPlayPause() {
  const vid = $("#ep_player_vid"), aud = $("#ep_player_aud");
  if (!vid) return;
  if (vid.paused) {
    vid.play().catch(() => {});
    if (aud && EP_PLAYER.syncVoice && aud.getAttribute("src")) aud.play().catch(() => {});
  } else {
    vid.pause();
    if (aud) aud.pause();
  }
}
function epPlayerToggleVoice(on) {
  EP_PLAYER.syncVoice = Boolean(on);
  const vid = $("#ep_player_vid");
  epPlayerSyncUI(vid && !vid.paused);
}
function epPlayerOnEnded() {
  const aud = $("#ep_player_aud");
  if (aud) aud.pause();
  if (EP_PLAYER.autoNext && EP_PLAYER.idx + 1 < EP_PLAYER.shots.length) {
    epPlayerJump(EP_PLAYER.idx + 1, true);
  }
}
async function refreshAllPendingVideos() {
  try {
    const shots = await api("/api/dramas/" + CUR.id + "/shots?episode=" + CUR_EP);
    const pending = shots.filter(s => (s.continuity || {}).video_status === "生成中");
    if (!pending.length) return toast("当前没有渲染中的视频");
    toast(`正在并发查询 ${pending.length} 个视频渲染状态…`);
    await Promise.allSettled(pending.map(s => api("/api/shots/" + s.id + "/video/refresh", { method: "POST" })));
    toast("状态已刷新");
    renderMediaGallery();
    loadEpisodeProgress(CUR.id, CUR_EP);
  } catch (e) { toast("刷新失败：" + e.message); }
}

/* ---------- 分镜工作台（参考 LumenX Storyboard / Toonflow 批量网格） ---------- */
const SBSEL = new Set();
let SBCUR = null;
let SB_SHOTS = [];
async function renderStoryboard() {
  const box = $("#sbwork"); if (!box) return;
  let shots = [], qc = null, loadErr = null;
  try {
    const [shRes, qcRes] = await Promise.all([
      api("/api/dramas/" + CUR.id + "/shots?episode=" + CUR_EP),
      api("/api/dramas/" + CUR.id + "/preflight-qc?episode=" + CUR_EP + "&strict=false").catch(() => null),
    ]);
    shots = Array.isArray(shRes) ? shRes : [];
    SB_SHOTS = shots;
    qc = qcRes;
  } catch (e) { loadErr = e; }
  if (loadErr) {
    box.innerHTML = `<div class="card empty" style="color:var(--bad)">分镜表加载失败：${esc(loadErr.message)}
      <div style="margin-top:12px"><button class="btn" onclick="renderStoryboard()">重试</button></div></div>`;
    return;
  }
  if (!shots.length) {
    box.innerHTML = `<div class="muted" style="margin-bottom:12px">尚无分镜表。可使用 AI 导演连续分镜按真实物理时间轴自动拆镜。</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button class="btn" onclick="runDirectorStoryboard()">${ico("sparkle")} AI 导演连续分镜（推荐）</button>
        <button class="btn ghost" onclick="genShots()">${ico("frame")} 规则派生分镜</button>
      </div>`;
    return;
  }
  const qcBanner = qc
    ? `<div class="card" style="margin-bottom:12px;padding:10px 14px;border-color:${qc.ok ? "var(--ok)" : "var(--bad)"}">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:var(--fs-sm)">
            <b>程序化连续性门禁（Q1–Q6）</b>
            <span class="pill ${qc.ok ? "ok" : "bad"}">${qc.ok ? "✓ 全部通过 · 可安全出图" : `✕ ${qc.blockers.length} 项待修复`}</span>
            ${(qc.checks || []).map(c => `<span class="pill ${c.pass ? "ok" : "bad"}" style="font-size:11px">${esc(c.rule)} ${esc(c.name)}${c.pass ? "" : " (" + c.issues + ")"}</span>`).join("")}
          </div>
          <button class="btn ghost sm" onclick="runDirectorStoryboard()">🎬 AI 导演重排连续分镜</button>
        </div>
        ${(qc.blockers && qc.blockers.length)
          ? `<details style="margin-top:8px"><summary class="muted" style="cursor:pointer;font-size:12px;color:var(--bad)">查看 ${qc.blockers.length} 条连续性拦截明细与一键修复建议</summary>
              <div style="margin-top:6px;font-size:12px;display:flex;flex-direction:column;gap:4px">
                ${qc.blockers.slice(0, 12).map(b => `<div><span class="pill bad" style="font-size:10px">${esc(b.rule)}</span> ${esc(b.detail)} <span class="muted">→ ${esc(b.fix_hint || "")}</span></div>`).join("")}
              </div></details>`
          : ""}
      </div>`
    : "";
  box.innerHTML = `
    ${qcBanner}
    <div class="muted" style="font-size:var(--fs-sm);margin-bottom:10px">操作提示：门禁全绿后勾选镜头点「批量生成所选」，系统将自动挂载场景定景图 + 多角色净图 + 同场上一镜尾帧实现视觉接力。</div>
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;flex-wrap:wrap;gap:10px">
      <div class="muted">第 ${CUR_EP} 集 · 共 <b>${shots.length}</b> 镜 · 有图 ${shots.filter(x => x.status === "已生成" || x.status === "已选定").length} · 有视频 ${shots.filter(x => (x.continuity || {}).video_status === "已完成").length}</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button class="btn ghost sm" onclick="sbSelect('all')">全选</button>
        <button class="btn ghost sm" onclick="sbSelect('none')">取消</button>
        <button class="btn ghost sm" onclick="sbSelect('pending')">选未生成</button>
        <button class="btn sm" onclick="sbBatch()">${ico("sparkle")} 批量生成所选</button>
      </div>
    </div>
    <div class="cards" id="sbshots" style="grid-template-columns:repeat(auto-fill,minmax(210px,1fr))">
      ${shots.map(sbCard).join("")}</div>`;
  $$(".sbcard").forEach(c => c.onclick = e => { if (e.target.tagName !== "INPUT") sbOpen(c.dataset.id, c.dataset.no); });
}
async function runDirectorStoryboard() {
  if (!CUR || !CUR.id) return;
  confirmDialog(
    `用 AI 导演连续分镜重排第 ${CUR_EP} 集？`,
    "由大模型按真实物理时间轴整场连续拆镜，自动绑定多角色、五维光影脚本、场景锚点、变速时长与转场语义，并执行 Q1–Q6 门禁校验。",
    async () => {
      toast("AI 导演正在按物理时间轴连续拆解第 " + CUR_EP + " 集分镜…");
      try {
        const res = await api("/api/dramas/" + CUR.id + "/episodes/" + CUR_EP + "/director-storyboard", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          timeoutMs: API_LONG_TIMEOUT_MS,
          body: JSON.stringify({ use_llm: true }),
        });
        toast("连续分镜完成：共 " + res.shots + " 镜（Q1–Q6 门禁：" + (res.qc && res.qc.ok ? "全绿通过" : (res.qc.blockers.length + " 项待补全")) + "）");
        await renderStoryboard();
        loadEpisodeProgress(CUR.id, CUR_EP);
      } catch (e) {
        toast("AI 导演分镜失败：" + (e.message || e));
      }
    },
    "开始 AI 导演连续分镜",
    [
      "将覆盖第 " + CUR_EP + " 集当前分镜表并生成五维光影与黄金 3 秒钩子。",
      "消耗少量文本模型 Token（不触发图片/视频付费调用）。",
    ]
  );
}
function sbCard(s) {
  const sel = SBSEL.has(String(s.id));
  const isUrl = isMediaUrl(s.image_key);
  const cont = s.continuity || {};
  const vSt = cont.video_status || "";
  const hasVoice = isMediaUrl(cont.voice_url) || !!cont.voice_url;
  const rMode = cont.render_mode || s.planned_render_mode || "i2v";
  const modeReason = s.planned_reason || cont.hybrid_plan_reason || "";
  const modeBadge = vSt === "已完成"
    ? `<span class="pill ok" style="font-size:var(--fs-micro)" title="${esc(modeReason)}">⚡ 真视频</span>`
    : (vSt === "生成中"
      ? `<span class="pill gold" style="font-size:var(--fs-micro)">视频中</span>`
      : (vSt === "失败"
        ? `<span class="pill bad" style="font-size:var(--fs-micro)">视频失败</span>`
        : (rMode === "animatic_hybrid"
          ? `<span class="pill acc" style="font-size:var(--fs-micro)" title="${esc(modeReason || "商业混动：1080P 动态漫推拉运镜")}">🎬 动态漫</span>`
          : `<span class="pill gold" style="font-size:var(--fs-micro)" title="${esc(modeReason || "商业混动：规划为爆点真视频")}">⚡ 爆点真视频</span>`)));
  return `<div class="asset sbcard" data-id="${s.id}" data-no="${s.shot_no}" style="cursor:pointer;${sel ? "border-color:var(--accent)" : ""}">
    <div class="thumb">${isUrl ? `<img src="${esc(s.image_key)}" alt="镜 ${s.shot_no}" style="width:100%;height:100%;object-fit:cover">` : ico(s.status === "已生成" || s.status === "已选定" ? "frame" : "film")}
      <span class="tag">镜 ${s.shot_no}</span>
      <input type="checkbox" ${sel ? "checked" : ""} style="position:absolute;top:8px;right:8px;width:auto" onclick="event.stopPropagation();sbToggle('${s.id}')"></div>
    <div class="body"><h4 style="font-size:var(--fs-table)">场 ${s.scene_no} · ${esc(s.move)}</h4>
      <div class="meta"><span>${esc(s.size)}</span><span>${esc(s.angle)}</span><span>${s.duration}s</span>
        ${(s.characters || []).map(c => `<span>${esc(c)}</span>`).join("")}</div>
      <div style="margin-top:8px;display:flex;gap:4px;flex-wrap:wrap">
        <span class="pill ${s.status === "已生成" || s.status === "已选定" ? "ok" : ""}" style="font-size:var(--fs-micro)">${esc(s.status)}</span>
        ${modeBadge}
        ${hasVoice ? `<span class="pill ok" style="font-size:var(--fs-micro)">有配音</span>` : ""}
      </div></div></div>`;
}
async function downloadProductionKit() {
  try {
    const r = await fetch(`/api/dramas/${CUR.id}/production-kit.zip?episode=${CUR_EP}`, {
      headers: hasToken() ? { Authorization: "Bearer " + localStorage.getItem(TK) } : {},
    });
    if (r.status === 401) { logout(); throw new Error("未授权，请重新登录"); }
    if (!r.ok) throw new Error("导出失败 " + r.status);
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `aado-ep${String(CUR_EP).padStart(2, "0")}-kit.zip`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
    toast("已导出第 " + CUR_EP + " 集剪辑素材包");
  } catch (e) { toast("" + e.message); }
}
function sbToggle(id) {
  id = String(id); if (SBSEL.has(id)) SBSEL.delete(id); else SBSEL.add(id);
  const c = $(`.sbcard[data-id="${id}"]`);
  if (c) { c.style.borderColor = SBSEL.has(id) ? "var(--accent)" : ""; const cb = c.querySelector("input"); if (cb) cb.checked = SBSEL.has(id); }
}
async function sbSelect(mode) {
  const shots = await api("/api/dramas/" + CUR.id + "/shots?episode=" + CUR_EP);
  SBSEL.clear();
  shots.forEach(s => {
    const isPending = s.status !== "已生成" && s.status !== "已选定" && !isMediaUrl(s.image_key);
    if (mode === "all" || (mode === "pending" && isPending)) SBSEL.add(String(s.id));
  });
  renderStoryboard();
}
async function sbBatch() {
  if (!SBSEL.size) return toast("请先勾选需要生成关键帧的镜头");
  const pid = CUR.id;
  const ids = Array.from(SBSEL).map(Number);
  const n = ids.length;
  confirmDialog(
    `确认批量并发生成 ${n} 个镜头的关键帧？`,
    "将调用百炼万相生图模型为所选镜头生成静态关键帧，每完成 1 镜立即入库保存，不会因单镜波动丢失进度。",
    async () => {
      // 按场次分组：跨场最多 3 路并发，同场内严格按镜序串行接力（保证上一镜关键帧传入下一镜实现视觉连续！）
      const byId = new Map((SB_SHOTS || []).map(s => [Number(s.id), s]));
      const sceneMap = new Map();
      ids.slice().sort((a, b) => ((byId.get(a)?.shot_no || a) - (byId.get(b)?.shot_no || b))).forEach(sid => {
        const scNo = Number(byId.get(sid)?.scene_no || 0);
        if (!sceneMap.has(scNo)) sceneMap.set(scNo, []);
        sceneMap.get(scNo).push(sid);
      });
      const sceneQueues = Array.from(sceneMap.values());
      const concurrency = Math.min(3, Math.max(1, sceneQueues.length));
      let qIdx = 0, ok = 0, fail = 0, firstErr = "";
      const t0 = Date.now();
      toast(`已启动跨场 ${concurrency} 路并发（同场串行接力）生成 ${n} 镜关键帧，请稍候…`);
      const worker = async () => {
        while (qIdx < sceneQueues.length) {
          const queue = sceneQueues[qIdx++];
          for (const sid of queue) {
            try {
              await api("/api/dramas/" + pid + "/shots/batch", {
                method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ shot_ids: [sid] }), timeoutMs: 240000,
              });
              ok += 1;
              SBSEL.delete(String(sid));
            } catch (e) {
              fail += 1;
              if (!firstErr) firstErr = (e && e.message) ? e.message : String(e);
            }
            toast(`关键帧进度：${ok + fail}/${n}（成功 ${ok}${fail ? " · 失败 " + fail : ""} · ${Math.round((Date.now() - t0) / 1000)}s）`);
          }
        }
      };
      await Promise.all(Array.from({ length: concurrency }, worker));
      toast(fail ? `批量完成：成功 ${ok} 镜，失败 ${fail} 镜（${firstErr.slice(0, 60)}）` : `全部 ${ok} 镜关键帧已生成！`);
      if (String(CUR.id) === String(pid)) viewProject(pid);
    },
    `确认并发生成（${n} 张）`,
    [
      `<b>调用模型：</b><code>wan2.7-image-pro</code>（消耗约 <b>${n} 次</b>生图额度，3 路并发预计约 ${Math.max(30, Math.ceil(n / 3) * 40)} 秒）。`,
      "<b>断电保护：</b>每完成 1 镜立即保存，单镜重试不影响已生成结果。",
      "<b>人物一致：</b>会自动挂载本镜出场角色的已锁定定妆照作为参考图。",
    ]
  );
}
async function genShots() {
  confirmDialog(
    "确认从当前剧本派生分镜表？",
    "将根据本集场次自动拆分为镜头表（含景别、运镜、时长与出镜角色）。",
    async () => {
      try { const r = await api("/api/dramas/" + CUR.id + "/shots/generate", { method: "POST" });
        toast("已派生 " + r.count + " 镜"); renderStoryboard();
      } catch (e) { toast("" + e.message); }
    },
    "生成分镜表",
    [
      "<b>费用说明：</b>本地结构化拆镜，<b>不消耗</b>百炼生图/视频额度。",
    ]
  );
}

/* 镜头详情弹窗：导演单镜工作台（编辑参数 + 关键帧抽卡 + 图生视频 + 台词配音） */
async function sbOpen(shotId, shotNo) {
  const shots = await api("/api/dramas/" + CUR.id + "/shots?episode=" + CUR_EP);
  const sh = shots.find(x => String(x.id) === String(shotId));
  if (!sh) return;
  const cands = await api("/api/shots/" + shotId + "/candidates");
  const cont = sh.continuity || {};
  const vUrl = cont.video_url || "";
  const vIsUrl = isMediaUrl(vUrl);
  const vSt = cont.video_status || "未生成";
  const aUrl = cont.voice_url || "";
  const aIsUrl = isMediaUrl(aUrl);
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "sbmodal";
  modal.innerHTML = `<div class="box" style="max-width:780px">
    <div class="mhead"><h2>导演单镜台 · 镜 ${sh.shot_no} · 场 ${sh.scene_no}</h2>
      <button class="btn ghost sm" onclick="closeModal()">关闭</button></div>
    <div class="mbody">
      <div class="prov-form-grid" style="margin-bottom:10px">
        <label class="fld"><small>景别（画面远近）</small><select id="sh_size">${[["WS","WS 全景"],["LS","LS 远景"],["MLS","MLS 中远景"],["MS","MS 中景"],["MCU","MCU 中近景"],["CU","CU 特写"],["ECU","ECU 大特写"]].map(([v,l]) => `<option value="${v}"${v===sh.size?" selected":""}>${l}</option>`).join("")}</select></label>
        <label class="fld"><small>拍摄角度</small><select id="sh_angle">${[["eye_level","平视 (eye_level)"],["low","仰拍 (low)"],["high","俯拍 (high)"],["over_shoulder","过肩 (over_shoulder)"],["dutch","倾斜 (dutch)"]].map(([v,l]) => `<option value="${v}"${v===sh.angle?" selected":""}>${l}</option>`).join("")}</select></label>
        <label class="fld"><small>运镜方式</small><select id="sh_move">${["固定","推","拉","摇","移","跟","升降","环绕"].map(o => `<option${o===sh.move?" selected":""}>${o}</option>`).join("")}</select></label>
        <label class="fld"><small>时长（秒，建议 3–10）</small><input id="sh_dur" type="number" min="1" max="30" value="${sh.duration || 3}"></label>
      </div>
      <div class="stack" style="margin-bottom:14px">
        <label class="fld"><small>画面提示词（出场角色：${(sh.characters || []).map(esc).join("、") || "空镜"}）</small>
          <textarea id="sh_prompt" rows="3">${esc(sh.prompt || "")}</textarea></label>
        <label class="fld"><small>本镜台词（用于 AI 配音与剪映 SRT 字幕导出）</small>
          <input id="sh_dial" value="${esc(sh.dialogue || "")}" placeholder="填写本镜角色台词或旁白"></label>
        <div><button class="btn ghost sm" onclick="saveShotEdit('${shotId}')">保存镜头参数</button></div>
      </div>

      <div style="display:flex;justify-content:space-between;align-items:center;margin:14px 0 10px">
        <b style="font-size:var(--fs-table)">① 关键帧候选（抽卡，自动带角色定妆图参考）</b>
        <button class="btn sm" id="btn_cands" onclick="genCands('${shotId}', ${sh.shot_no})">${ico("sparkle")} 生成关键帧候选</button></div>
      <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(140px,1fr))">
        ${cands.length ? cands.map(c => {
          const isUrl = isMediaUrl(c.image_key);
          return `<div class="cand ${c.selected ? "on" : ""}" onclick="pickCand('${c.id}','${shotId}')">
          <div class="thumb">${isUrl ? `<img src="${esc(c.image_key)}" alt="候选 ${c.idx}" style="width:100%;height:100%;object-fit:cover">` : ico("frame")}${c.selected ? '<span class="pick">已选</span>' : ""}<span class="score">${c.score}</span></div>
          ${isUrl ? `<div style="padding:4px 6px;font-size:11px"><a href="${esc(c.image_key)}" target="_blank" onclick="event.stopPropagation()">查看原图</a></div>` : ""}</div>`;
        }).join("")
          : `<div class="muted" style="padding:14px">尚无关键帧，先点击「生成关键帧候选」出图选定。</div>`}
      </div>

      <div style="display:flex;justify-content:space-between;align-items:center;margin:18px 0 10px;flex-wrap:wrap;gap:8px">
        <b style="font-size:var(--fs-table)">② 图生视频（Wan 3.0 · 原生音频） <span class="pill ${vSt==="已完成"?"ok":(vSt==="生成中"?"gold":(vSt==="失败"?"bad":""))}">${esc(vSt)}</span></b>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          ${vSt === "生成中" ? `<button class="btn ghost sm" onclick="refreshShotVideo('${shotId}')">刷新视频状态</button>` : ""}
          <button class="btn ghost sm" onclick="openSafeRegenModal([{id:${sh.id},shot_no:${sh.shot_no}}])">${ico("sparkle")} AI 选风格防撞脸重生</button>
          <button class="btn sm" id="btn_svid" onclick="genShotVideo('${shotId}', ${sh.shot_no})">${ico("film")} 用当前关键帧生视频</button>
        </div>
      </div>
      ${cont.video_error ? `<div style="color:var(--bad);font-size:var(--fs-sm);margin-bottom:10px;padding:10px 12px;border:1px solid var(--bad);border-radius:8px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <span style="flex:1;min-width:200px;line-height:1.5">${esc(cont.video_error)}</span>
        <button class="btn sm" onclick="openSafeRegenModal([{id:${sh.id},shot_no:${sh.shot_no}}])">${ico("sparkle")} 一键 AI 选风格修复</button></div>` : ""}
      ${vIsUrl ? `<div style="margin-bottom:12px"><video src="${esc(vUrl)}" controls playsinline style="width:100%;max-height:320px;border-radius:8px;background:#000"></video>
        <div style="margin-top:6px"><a class="btn ghost sm" href="${esc(vUrl)}" target="_blank">下载本镜视频 MP4</a></div></div>`
        : `<div class="muted" style="font-size:var(--fs-sm);margin-bottom:12px">${vSt === "生成中" ? "视频正在云端渲染（约 1–2 分钟），稍后点「刷新视频状态」。" : "选好关键帧后，点击「用当前关键帧生视频」即可直出动态视频。"}</div>`}

      <div style="display:flex;justify-content:space-between;align-items:center;margin:16px 0 10px;flex-wrap:wrap;gap:8px">
        <b style="font-size:var(--fs-table)">③ 台词配音（Qwen 3.0 TTS Plus）</b>
        <button class="btn ghost sm" id="btn_svoice" onclick="genShotVoice('${shotId}', ${sh.shot_no})">${ico("wave")} 生成本镜配音</button>
      </div>
      ${aIsUrl ? `<div><audio src="${esc(aUrl)}" controls style="width:100%"></audio>
        <div style="margin-top:6px"><a class="btn ghost sm" href="${esc(aUrl)}" target="_blank">下载配音 MP3</a></div></div>`
        : `<div class="muted" style="font-size:var(--fs-sm)">先在上方填写台词并保存，再点「生成本镜配音」。</div>`}
    </div></div>`;
  document.body.appendChild(modal);
}
function closeModal() { $$(".modal").forEach(m => m.remove()); }
function refreshShotView() {
  if (CUR.stage === "M5 摄影") return renderMediaGallery();
  return renderStoryboard();
}
async function openSafeRegenFailed() {
  try {
    const shots = await api("/api/dramas/" + CUR.id + "/shots?episode=" + CUR_EP);
    const failed = shots.filter(s => (s.continuity || {}).video_status === "失败");
    if (!failed.length) return toast("本集没有失败镜头");
    openSafeRegenModal(failed.map(s => ({ id: s.id, shot_no: s.shot_no })));
  } catch (e) { toast("读取镜头失败：" + e.message); }
}
async function openSafeRegenModal(items) {
  if (!items || !items.length) return;
  let presets = [
    { key: "guoman_3d", label: "东方现代国漫 3D 电影风（推荐）", badge: "通过率最高", desc: "追光/深海级 3D 国漫电影 CG 渲染，全新原创东亚虚构角色建模，彻底规避真人演员撞脸。" },
    { key: "anime_cyber", label: "暗黑赛博二次元电影风", badge: "风格鲜明", desc: "高细节电影级二次元动画，赛璐璐戏剧光影，悬疑奇幻氛围强且零真人撞脸风险。" },
    { key: "east_asian_original", label: "东方现代写实 · 原创素颜面孔", badge: "保留写实", desc: "保留都市写实电影感，但将人物彻底重构为普通原创东亚青年/中年面孔，避开欧美知名演员。" },
    { key: "stylized_25d", label: "2.5D 厚涂插画电影风", badge: "高质感", desc: "电影级 2.5D 半厚涂数字绘画质感，光影层次极强，适合奇幻/悬疑短剧大片感。" },
  ];
  try {
    const d = await api("/api/safe-style-presets");
    if (d && Array.isArray(d.presets) && d.presets.length) presets = d.presets;
  } catch (e) {}

  const lockedStyle = (CUR && CUR.source_meta && CUR.source_meta.visual_constitution && CUR.source_meta.visual_constitution.style_key) || "";
  let picked = lockedStyle && presets.some(p => p.key === lockedStyle) ? lockedStyle : presets[0].key;
  const labelShots = items.length === 1 ? `镜 ${items[0].shot_no}` : `${items.length} 个风控失败镜头（${items.map(x => "镜" + x.shot_no).join("、")}）`;
  const m = document.createElement("div");
  m.className = "modal";
  m.id = "saferegen_" + Date.now();
  m.innerHTML = `<div class="box" style="max-width:620px">
    <div class="mhead"><h2>✨ AI 防撞脸选风格并自动重生</h2><button class="btn ghost sm" id="sr_x">取消</button></div>
    <div class="mbody">
      ${lockedStyle ? `<div class="card" style="padding:8px 12px;margin-bottom:10px;border-color:var(--ok);font-size:12px">✓ 本剧已锁定全剧画风母锁（<b>${esc(lockedStyle)}</b>），为避免单镜切画风导致撕裂，系统已默认沿用该画风仅做脱敏重写。</div>` : `<div class="card" style="padding:8px 12px;margin-bottom:10px;border-color:var(--warn, #f59e0b);font-size:12px">⚠ 建议先在「角色与场景」锁定全剧唯一画风母锁，避免局部改风格导致写实与 3D 混剪。</div>`}
      <div class="muted" style="font-size:var(--fs-sm);margin-bottom:12px;line-height:1.6">
        目标：<b>${esc(labelShots)}</b>。系统将自动剥离易触发演员肖像风控的知名 IP 人名，用你选中的风格由 AI 重写安全提示词，并自动重抽无撞脸关键帧、重新提交视频。
      </div>
      <div style="font-size:var(--fs-meta);color:var(--dim);margin-bottom:8px">第 1 步：选择防撞脸视觉风格（点击切换）</div>
      <div id="sr_presets" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px;margin-bottom:14px">
        ${presets.map(pr => `<div class="card click sr-opt" data-key="${esc(pr.key)}" style="padding:10px 12px;${pr.key === picked ? "border-color:var(--accent);background:var(--surface-3)" : ""}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px">
            <b style="font-size:var(--fs-sm)">${esc(pr.label)}</b>
            <span class="pill ${pr.key === "guoman_3d" ? "ok" : ""}" style="font-size:10px">${esc(pr.badge || "")}</span>
          </div>
          <div class="muted" style="font-size:11px;line-height:1.5">${esc(pr.desc)}</div>
        </div>`).join("")}
      </div>
      <div class="stack" style="gap:10px;margin-bottom:14px">
        <label class="fld"><small>导演补充要求（可选，如：黑发少年戴银边眼镜、雨夜霓虹街景）</small>
          <input id="sr_hint" placeholder="留空则按原剧情动作与所选画风由 AI 自动生成"></label>
        <div style="display:flex;gap:16px;flex-wrap:wrap;font-size:var(--fs-sm)">
          <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer">
            <input type="checkbox" id="sr_ai" checked style="width:auto;margin:0"> AI 智能重写提示词（自动脱敏 IP 人名）</label>
          <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer">
            <input type="checkbox" id="sr_img" checked style="width:auto;margin:0"> 自动重抽防撞脸新关键帧</label>
          <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer">
            <input type="checkbox" id="sr_vid" checked style="width:auto;margin:0"> 出图后立即重提交视频</label>
        </div>
      </div>
      <div id="sr_status" class="muted" style="font-size:var(--fs-sm);margin-bottom:12px"></div>
      <div style="display:flex;gap:10px;justify-content:flex-end">
        <button class="btn ghost" id="sr_cancel">取消</button>
        <button class="btn" id="sr_go">${ico("sparkle")} 确认由 AI 自动生成（${items.length} 镜）</button>
      </div>
    </div></div>`;
  document.body.appendChild(m);
  const closeSelf = () => m.remove();
  m.querySelector("#sr_x").onclick = closeSelf;
  m.querySelector("#sr_cancel").onclick = closeSelf;
  m.onclick = (e) => { if (e.target === m) closeSelf(); };
  m.querySelectorAll(".sr-opt").forEach(el => {
    el.onclick = () => {
      picked = el.dataset.key;
      m.querySelectorAll(".sr-opt").forEach(o => {
        const on = o.dataset.key === picked;
        o.style.borderColor = on ? "var(--accent)" : "";
        o.style.background = on ? "var(--surface-3)" : "";
      });
    };
  });
  m.querySelector("#sr_go").onclick = async () => {
    const goBtn = m.querySelector("#sr_go");
    const stEl = m.querySelector("#sr_status");
    const body = {
      style_key: picked,
      custom_hint: (m.querySelector("#sr_hint").value || "").trim(),
      use_ai_rewrite: m.querySelector("#sr_ai").checked,
      regenerate_image: m.querySelector("#sr_img").checked,
      regenerate_video: m.querySelector("#sr_vid").checked,
    };
    goBtn.disabled = true;
    let ok = 0, fail = 0, firstErr = "";
    const t0 = Date.now();
    const tick = setInterval(() => {
      goBtn.textContent = `AI 自动生成中（${ok + fail}/${items.length} · ${Math.round((Date.now() - t0) / 1000)}s）…`;
    }, 500);
    let idx = 0;
    const conc = Math.min(2, items.length);
    const worker = async () => {
      while (idx < items.length) {
        const it = items[idx++];
        stEl.textContent = `正在处理 镜 ${it.shot_no}（重写安全提示词 → 重抽关键帧 → 提交视频）…`;
        try {
          await api(`/api/shots/${it.id}/safe-regenerate`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body), timeoutMs: 240000,
          });
          ok += 1;
        } catch (e) {
          fail += 1;
          if (!firstErr) firstErr = (e && e.message) ? e.message : String(e);
        }
      }
    };
    await Promise.all(Array.from({ length: conc }, worker));
    clearInterval(tick);
    if (fail && !ok) {
      goBtn.disabled = false;
      goBtn.innerHTML = `${ico("sparkle")} 重试（${items.length} 镜）`;
      stEl.style.color = "var(--bad)";
      stEl.textContent = firstErr;
      toast(firstErr);
      return;
    }
    closeSelf();
    toast(fail ? `已完成 ${ok} 镜，${fail} 镜失败（${firstErr.slice(0, 50)}）` : `全部 ${ok} 镜已完成防撞脸重生并提交视频！`);
    const wasSbOpen = !!$("#sbmodal");
    if (wasSbOpen && items.length === 1) { closeModal(); refreshShotView(); await sbOpen(items[0].id, items[0].shot_no); }
    else { refreshShotView(); }
  };
}
async function saveShotEdit(shotId) {
  try {
    await api("/api/shots/" + shotId, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        size: ($("#sh_size") || {}).value, angle: ($("#sh_angle") || {}).value,
        move: ($("#sh_move") || {}).value, duration: Number(($("#sh_dur") || {}).value || 3),
        prompt: ($("#sh_prompt") || {}).value || "", dialogue: ($("#sh_dial") || {}).value || "",
      }),
    });
    toast("镜头参数已保存");
    refreshShotView();
  } catch (e) { toast("保存失败：" + e.message); }
}
async function genCands(shotId, shotNo) {
  confirmDialog(
    `确认为镜 ${shotNo || shotId} 生成关键帧候选？`,
    "将根据本镜提示词与出场角色定妆照生成静态候选图，方便你挑选最满意的一张。",
    async () => {
      const b = $("#btn_cands"); if (b) { b.disabled = true; b.textContent = "生图中…"; }
      try { await api("/api/shots/" + shotId + "/candidates", { method: "POST" }); closeModal(); refreshShotView(); await sbOpen(shotId, shotNo); }
      catch (e) { toast("" + e.message); if (b) { b.disabled = false; b.textContent = "生成关键帧候选"; } }
    },
    "确认生图",
    [
      "<b>调用模型：</b><code>wan2.7-image-pro</code>（消耗生图额度，预计约 30–45 秒）。",
      "<b>自动防换脸：</b>若角色已在「② 角色定妆」锁定定妆照，本次生图会自动带入参考。",
    ]
  );
}
async function genShotVideo(shotId, shotNo) {
  const dur = Number(($("#sh_dur") || {}).value || 5);
  confirmDialog(
    `确认提交镜 ${shotNo || shotId} 的图生视频任务？`,
    "将基于当前已选定的静态关键帧，调用百炼视频模型生成动态画面与原生环境音。",
    async () => {
      const b = $("#btn_svid"); if (b) { b.disabled = true; b.textContent = "提交中…"; }
      try {
        const prompt = ($("#sh_prompt") || {}).value || "";
        const r = await api("/api/shots/" + shotId + "/video", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt }),
        });
        toast(r.status === "生成中" ? "已提交 Wan 3.0 视频任务，约 2–4 分钟后刷新查看" : "视频已生成");
        closeModal(); refreshShotView(); await sbOpen(shotId, shotNo);
      } catch (e) { toast("" + e.message); if (b) { b.disabled = false; b.textContent = "用当前关键帧生视频"; } }
    },
    "确认生视频",
    [
      `<b>调用模型：</b><code>wan3.0-video</code>（消耗约 ${Math.max(5, Math.min(10, dur))} 秒视频额度）。`,
      "<b>异步不卡顿：</b>提交后任务在云端渲染约 2–4 分钟，你可以先关弹窗继续操作，稍后点「刷新视频状态」。",
      "<b>提示：</b>请确保上方①已选定满意的关键帧，避免浪费视频额度。",
    ]
  );
}
async function refreshShotVideo(shotId) {
  const wasOpen = !!$("#sbmodal");
  try {
    const r = await api("/api/shots/" + shotId + "/video/refresh", { method: "POST" });
    toast("视频状态：" + r.status);
    if (wasOpen) { closeModal(); refreshShotView(); await sbOpen(shotId); }
    else { refreshShotView(); }
  } catch (e) { toast("查询失败：" + e.message); }
}
async function genShotVoice(shotId, shotNo) {
  const text = (($("#sh_dial") || {}).value || "").trim();
  if (!text) return toast("请先在上方填写本镜台词");
  confirmDialog(
    `确认为镜 ${shotNo || shotId} 生成台词配音？`,
    `台词预览：「${text.slice(0, 60)}${text.length > 60 ? "…" : ""}」`,
    async () => {
      const b = $("#btn_svoice"); if (b) { b.disabled = true; b.textContent = "配音中…"; }
      try {
        await api("/api/shots/" + shotId + "/voice", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text }),
        });
        toast("配音已生成");
        closeModal(); refreshShotView(); await sbOpen(shotId, shotNo);
      } catch (e) { toast("" + e.message); if (b) { b.disabled = false; b.textContent = "生成本镜配音"; } }
    },
    "确认配音",
    [
      `<b>调用模型：</b><code>qwen-audio-3.0-tts-plus</code>（约 ${text.length} 字，耗时约 3–6 秒，生成 MP3）。`,
    ]
  );
}
/* 供应商三段式追踪（M17.5-F02） */
async function costPreview() {
  const d = await api("/api/dramas/" + CUR.id + "/cost-preview", { method: "POST",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
  const pv = d.preview;
  document.getElementById("costprev").innerHTML =
    `<div class="kv" style="margin-bottom:10px">${pv.items.map(it =>
      `<div class="k">${esc(it.kind)}</div><div>${it.count ? it.count + " 次" : (it.seconds || 0) + " 秒"} · ¥${it.cost_cny}</div>`).join("")}
      <div class="k"><b>合计</b></div><div><b>¥${pv.total_cny}</b></div></div>
     <button class="btn" onclick="costConfirm()">确认并放行</button> <span class="muted" style="font-size:var(--fs-meta)">未确认前不产生付费调用</span>`;
}
async function costConfirm() {
  const d = await api("/api/dramas/" + CUR.id + "/cost-preview", { method: "POST",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirmed: true }) });
  toast(d.blocked.length ? "仍未放行：需确认" : "已放行生成");
}
async function renderProviders() {
  const box = $("#provview"); if (!box) return;
  let d; try { d = await api("/api/dramas/" + CUR.id + "/provider-tasks"); } catch (e) { return; }
  if (!d.kinds.length) { box.innerHTML = `<div class="muted">尚无供应商调用记录，先运行流水线。</div>`; return; }
  const ICON = { text: "doc", image: "frame", video: "film", tts: "wave", music: "music", lipsync: "face" };
  box.innerHTML = `<div class="muted" style="margin-bottom:12px">${esc(d.note)}</div>
    <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(240px,1fr))">
    ${d.kinds.map(k => `<div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <b>${ico(ICON[k.kind] || "route")} ${esc(k.kind)}</b>
        <span class="pill ${k.configured ? "ok" : ""}">${k.configured ? "已接入" : "未接入"}</span></div>
      <div style="display:flex;align-items:center;gap:6px;margin-top:12px">
        ${k.stages.map((st, i) => `<span class="pill ok" style="font-size:var(--fs-meta)">${esc(st.stage)} ✓</span>${i < k.stages.length - 1 ? '<span class="muted">→</span>' : ""}`).join("")}
      </div></div>`).join("")}</div>`;
}

/* 成本看板（M14.7） */
function _routingProfileOptions(profiles, selectedId) {
  const opts = [`<option value="">跟随当前主方案（默认）</option>`];
  (profiles || []).forEach(p => {
    const vm = (p.models || {}).video || "";
    const tag = !p.api_key_set ? " · 未设 Key" : (!vm ? " · 未填视频模型" : (" · " + vm));
    opts.push(`<option value="${p.id}" ${String(selectedId || "") === String(p.id) ? "selected" : ""}>${esc(p.name)}${esc(tag)}</option>`);
  });
  return opts.join("");
}
async function saveProjectBudgetPolicy(resetToGlobal) {
  const body = resetToGlobal ? { reset_to_global: true } : {
    enabled: !!($("#pb_enabled") && $("#pb_enabled").checked),
    budget_cap_cny: Number(($("#pb_cap") || {}).value || 5000),
    warn_pct: Number(($("#pb_warn") || {}).value || 80),
    hard_stop: !!($("#pb_hard") && $("#pb_hard").checked),
    tier_profiles: {
      standard: ($("#pb_tp_standard") || {}).value || null,
      dialogue_closeup: ($("#pb_tp_dialogue_closeup") || {}).value || null,
      action: ($("#pb_tp_action") || {}).value || null,
      multi_character: ($("#pb_tp_multi_character") || {}).value || null,
    },
    tier_takes: {
      standard: Number(($("#pb_tk_standard") || {}).value || 1),
      dialogue_closeup: Number(($("#pb_tk_dialogue_closeup") || {}).value || 1),
      action: Number(($("#pb_tk_action") || {}).value || 1),
      multi_character: Number(($("#pb_tk_multi_character") || {}).value || 1),
    },
  };
  try {
    await api("/api/dramas/" + CUR.id + "/budget-policy", {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    toast(resetToGlobal ? "已恢复继承全局混编与预算策略" : "本项目混编路由与预算护栏已保存");
    renderCost();
  } catch (e) { toast("保存失败：" + e.message); }
}
async function renderCost() {
  const box = $("#costview"); if (!box) return;
  let d; try { d = await api("/api/dramas/" + CUR.id + "/cost-dashboard"); }
  catch (e) { box.innerHTML = `<div class="muted">${esc(e.message)}</div>`; return; }
  const bar = (v) => `<div class="progress" style="margin-top:6px"><i style="width:${Math.min(v, 100)}%"></i></div>`;
  const ru = d.real_usage || {};
  const byModel = ru.by_model || [];
  const recent = ru.recent || [];
  const pol = d.budget_policy || {};
  const est = d.mixed_estimate || {};
  const tiers = d.routing_tiers || [];
  const estByTier = {};
  (est.tiers || []).forEach(t => { estByTier[t.tier] = t; });
  const profs = d.profiles || [];
  const lvlCls = est.budget_level === "over" ? "bad" : (est.budget_level === "warn" ? "gold" : "ok");
  const lvlTxt = est.budget_level === "over" ? "超预算上限" : (est.budget_level === "warn" ? "接近预警线" : "预算健康");
  box.innerHTML = `
    <h2 style="font-size:var(--fs-table);margin-top:0">百炼与多供应商真实消耗 <span class="hint">${esc(ru.source || "供应商接口实测回传")}</span></h2>
    <div class="stats" style="margin-bottom:14px">
      <div class="stat"><div class="k">${fmtTokens(ru.text_total_tokens || ru.total_tokens || 0)}</div><div class="l">文本 LLM Token（入 ${fmtTokens(ru.text_prompt_tokens || 0)} / 出 ${fmtTokens(ru.text_completion_tokens || 0)}）</div></div>
      <div class="stat"><div class="k">${ru.text_cache_hit_rate != null ? ru.text_cache_hit_rate : (ru.cache_hit_rate || 0)}%</div><div class="l">前缀缓存命中（省 ${fmtTokens(ru.text_cached_tokens || ru.cached_tokens || 0)}）</div></div>
      <div class="stat"><div class="k">${ru.image_count || 0} 张 · ${ru.video_seconds || 0}s</div><div class="l">真实生图 / 视频时长</div></div>
      <div class="stat"><div class="k">${ru.calls || 0} 次</div><div class="l">真实调用 · 配音 ${ru.audio_chars || 0} 字 · 耗时 ${((ru.total_elapsed_ms || 0) / 1000).toFixed(1)}s</div></div>
    </div>
    ${byModel.length ? `<div class="card" style="padding:0;margin-bottom:14px"><table>
      <thead><tr><th>模型</th><th>调用次数</th><th>输入/输出 Token</th><th>缓存命中</th><th>图/视频/配音</th></tr></thead><tbody>
      ${byModel.map(m => `<tr><td><b>${esc(m.model)}</b> <span class="pill" style="font-size:11px">${esc(m.kind)}</span></td>
        <td>${m.calls}</td><td>${fmtTokens(m.prompt_tokens)} / ${fmtTokens(m.completion_tokens)}</td>
        <td>${fmtTokens(m.cached_tokens)}</td>
        <td>${m.image_count ? m.image_count + " 张 " : ""}${m.video_seconds ? m.video_seconds + "s " : ""}${m.audio_chars ? m.audio_chars + " 字" : ""}${(!m.image_count && !m.video_seconds && !m.audio_chars) ? "—" : ""}</td></tr>`).join("")}
      </tbody></table></div>` : `<div class="muted" style="font-size:var(--fs-sm);margin-bottom:12px">本项目尚无真实供应商调用记录（执行剧本精写、定妆照、分镜生图、视频或配音后将自动记账）。</div>`}
    ${recent.length ? `<details class="meta-fold"><summary><b>最近真实调用明细</b><span>${recent.length} 条</span><span style="margin-left:auto">展开 ▾</span></summary>
      <div class="table-scroll"><table>
        <thead><tr><th>时间</th><th>动作</th><th>模型</th><th>消耗</th><th>耗时</th></tr></thead><tbody>
        ${recent.map(r => `<tr><td class="muted">${fmtTime(r.created_at)}</td><td>${esc(r.action)}</td><td>${esc(r.model)}</td>
          <td>${r.total_tokens || (r.image_count ? r.image_count + "张图" : (r.video_seconds ? r.video_seconds + "s视频" : (r.audio_chars ? r.audio_chars + "字" : "—")))}</td>
          <td>${(r.elapsed_ms / 1000).toFixed(1)}s</td></tr>`).join("")}
        </tbody></table></div></details>` : ""}

    <h2 style="font-size:var(--fs-table);display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px">
      <span>本项目混编路由与预算控制 <span class="pill ${pol.inherited ? "" : "ok"}" style="margin-left:6px">${pol.inherited ? "继承全局" : "项目独立配置"}</span> <span class="pill ${lvlCls}">${lvlTxt}</span></span>
      <button class="btn ghost sm" onclick="go('models')">去「模型与预算」录入 Seedance / Kling / Vidu / Veo Key →</button>
    </h2>
    <div class="stats" style="margin-bottom:12px">
      <div class="stat"><div class="k">¥${est.mixed_total_cny != null ? est.mixed_total_cny : d.north_star.est_cost_cny}</div><div class="l">当前策略预估（${est.total_shots || 0} 镜 · ${est.total_seconds || 0}s）</div></div>
      <div class="stat"><div class="k">¥${est.all_default_cny != null ? est.all_default_cny : "—"}</div><div class="l">纯主方案预估</div></div>
      <div class="stat"><div class="k">¥${est.all_premium_cny != null ? est.all_premium_cny : "—"}</div><div class="l">全片顶流参考（混编省 ${est.saved_vs_all_premium_pct || 0}%）</div></div>
      <div class="stat"><div class="k">¥${pol.budget_cap_cny || 5000}</div><div class="l">预算上限（已占 ${est.budget_ratio_pct || 0}% · 预警 ${pol.warn_pct || 80}%）</div></div>
    </div>
    <div class="card" style="margin-bottom:14px;padding:14px 16px">
      <div style="display:flex;gap:14px;flex-wrap:wrap;align-items:center;margin-bottom:12px">
        <label style="display:flex;align-items:center;gap:6px;font-size:var(--fs-sm);font-weight:600">
          <input type="checkbox" id="pb_enabled" ${pol.enabled ? "checked" : ""} style="width:auto"> 启用本项目按镜头混编路由</label>
        <label style="display:flex;align-items:center;gap:6px;font-size:var(--fs-sm)">
          <span class="muted">预算上限 ¥</span>
          <input id="pb_cap" type="number" min="0" step="100" value="${pol.budget_cap_cny != null ? pol.budget_cap_cny : 5000}" style="width:110px;padding:5px 8px"></label>
        <label style="display:flex;align-items:center;gap:6px;font-size:var(--fs-sm)">
          <span class="muted">预警线 %</span>
          <input id="pb_warn" type="number" min="10" max="100" value="${pol.warn_pct || 80}" style="width:72px;padding:5px 8px"></label>
        <label style="display:flex;align-items:center;gap:6px;font-size:var(--fs-sm)">
          <input type="checkbox" id="pb_hard" ${pol.hard_stop !== false ? "checked" : ""} style="width:auto"> 超预算硬阻断</label>
      </div>
      <div class="table-scroll"><table>
        <thead><tr><th>镜头档位</th><th>本项目分布</th><th>绑定配置方案</th><th>抽卡</th><th>当前模型 / 预估</th></tr></thead><tbody>
        ${tiers.map(t => {
          const et = estByTier[t.id] || {};
          const selPid = (pol.tier_profiles || {})[t.id] || "";
          const tk = (pol.tier_takes || {})[t.id] || 1;
          return `<tr>
            <td><b>${esc(t.label)}</b><div class="muted" style="font-size:var(--fs-micro)">推荐：${esc(t.recommend)}</div></td>
            <td class="num">${et.shots || 0} 镜 · ${et.seconds || 0}s</td>
            <td><select id="pb_tp_${t.id}" style="min-width:200px;padding:5px 8px;font-size:var(--fs-sm)">${_routingProfileOptions(profs, selPid)}</select></td>
            <td><select id="pb_tk_${t.id}" style="width:72px;padding:5px 8px;font-size:var(--fs-sm)">${[1,2,3,4].map(n => `<option value="${n}" ${tk === n ? "selected" : ""}>${n} 次</option>`).join("")}</select></td>
            <td><span class="pill ${et.routed ? "ok" : ""}" style="font-size:var(--fs-micro)">${esc(et.model || "—")}</span> <b class="num" style="margin-left:6px">¥${et.cost_cny || 0}</b>${et.fallback ? '<div class="muted" style="font-size:11px;color:var(--warn)">未设 Key，自动降级主方案</div>' : ""}</td>
          </tr>`;
        }).join("")}
        </tbody></table></div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:12px">
        <button class="btn sm" onclick="saveProjectBudgetPolicy(false)">保存本项目预算与路由</button>
        ${!pol.inherited ? `<button class="btn ghost sm" onclick="saveProjectBudgetPolicy(true)">恢复继承全局</button>` : ""}
        <span class="muted" style="font-size:var(--fs-meta)">${esc(est.price_note || "单价为参考估算值，未绑定方案的档位自动走当前生效主方案")}</span>
      </div>
    </div>

    <details class="meta-fold">
      <summary><b>过程指标与生成前确认闸（C6）</b><span>规模：${d.scale.episodes} 集 · ${d.scale.shots} 镜 · ${d.scale.characters} 角色</span><span style="margin-left:auto">展开 ▾</span></summary>
      <div class="row2" style="margin-bottom:12px">
        <div class="card" style="padding:14px">${d.process.map(x => `<div style="margin-bottom:8px">
          <div style="display:flex;justify-content:space-between;font-size:var(--fs-sm)"><span>${esc(x.name)}</span><b>${x.value}${x.name.includes("调用") ? "" : "%"}</b></div>
          ${bar(x.value)}</div>`).join("")}</div>
        <div class="card" style="padding:14px">${d.film_process.map(x => `<div style="margin-bottom:8px">
          <div style="display:flex;justify-content:space-between;font-size:var(--fs-sm)"><span>${esc(x.name)}</span><b>${x.value}%</b></div>
          ${bar(x.value)}</div>`).join("")}</div>
      </div>
      <div id="costprev"><button class="btn ghost sm" onclick="costPreview()">预估本项目生成成本（C6 确认闸）</button></div>
    </details>

    <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-top:20px;margin-bottom:8px">
      <h2 style="font-size:var(--fs-table);margin:0">大模型接口调用日志与多维分析 <span class="hint">按起止时间、日期、项目 ID 与受控关键结果摘要自动记录</span></h2>
      <button class="btn ghost sm" onclick="openStandaloneModelLogs(${CUR.id}, ${esc(JSON.stringify(CUR.title || ""))})">打开独立调用日志模块 →</button>
    </div>
    <div id="proj_model_logs_panel"><div class="muted" style="font-size:var(--fs-sm)">正在加载本项目调用日志分析…</div></div>`;
  loadModelLogsPanel("proj_model_logs_panel", { projectId: CUR.id });
}

/* ---------- 独立大模型调用日志模块（侧栏一级入口 #/model-logs） ---------- */
let _MLOG_INITIAL_PROJECT = "";
let _MLOG_INITIAL_PROJECT_TITLE = "";
function openStandaloneModelLogs(projectId, projectTitle) {
  _MLOG_INITIAL_PROJECT = projectId != null && projectId !== "" ? String(projectId) : "";
  _MLOG_INITIAL_PROJECT_TITLE = projectTitle ? String(projectTitle) : "";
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
  _MLOG_INITIAL_PROJECT = "";
  _MLOG_INITIAL_PROJECT_TITLE = "";
  setMain({
    title: "调用日志",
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
          ${locs.map(l => `<div class="asset">
            <div class="thumb" style="aspect-ratio:9/16;max-height:220px">${isMediaUrl(l.image_key) ? `<img src="${esc(l.image_key)}" alt="${esc(l.name)}" style="width:100%;height:100%;object-fit:cover">` : ico("frame")}
              <span class="tag">${esc(l.location_id || "")} · ${esc(l.time_of_day || "")}/${esc(l.weather || "")}</span></div>
            <div class="body"><h4 style="font-size:13px">${esc(l.name)}</h4>
              <div class="muted" style="font-size:11px;margin-top:4px">${esc((l.visual_anchor || l.lighting || "").slice(0, 56))}</div>
            </div></div>`).join("")}
        </div>
      </div>`
    : "";
  if (!chars.length) {
    box.innerHTML = constitutionCard + locCard + `<div class="card" style="padding:16px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
      <div class="muted">尚无角色圣经，运行流水线后将自动从原著抽取角色与音色。</div>
      <button class="btn sm" onclick="confirmRunPipeline(${CUR.id})">${ico("play")} 立即运行流水线抽取角色</button>
    </div>`;
    return;
  }
  const pendingChars = chars.filter(c => !isMediaUrl(c.portrait_url));
  const lockedCount = chars.length - pendingChars.length;
  box.innerHTML = `
    ${constitutionCard}
    ${locCard}
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px">
      <div class="muted">已定妆 <b>${lockedCount}/${chars.length}</b> 人 · 默认生成单人净版定妆基准图（无九宫格污染），锁定后自动参与同场视觉接力。</div>
      ${pendingChars.length ? `<button class="btn sm" id="btn_cast_batch" onclick="genAllPendingPortraits()">${ico("sparkle")} 一键并发生成剩余 ${pendingChars.length} 名角色净版定妆照</button>` : `<span class="pill ok">✓ 全部角色已锁定定妆照</span>`}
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
            <button class="btn sm" id="cport_${c.id}" onclick="genCharPortrait(${c.id}, this.dataset.name)" data-name="${esc(c.name)}">${ico("sparkle")} 生成真实定妆照</button>
            <button class="btn ghost sm" onclick="deleteCharacter(${c.id}, this.dataset.name)" data-name="${esc(c.name)}">删除</button>
          </div>
        </div>
        ${isMediaUrl(c.voice_sample_url) ? `<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px;padding:8px 10px;border:1px solid var(--line);border-radius:var(--r-sm)">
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
            <div class="k">服装与道具</div><div>${esc(vis.costume || "—")} · 道具：${esc(vis.signature_prop || "—")}</div>
            <div class="k">画风基调</div><div>${esc(vis.art_style || "—")}</div>
          </div>
        </div>
      </div>`;
    }).join("")}
    <div class="card"><b style="font-size:var(--fs-table)">定妆门禁</b>
      <div class="kv" style="grid-template-columns:120px 1fr;font-size:var(--fs-sm);margin-top:8px">
        <div class="k">署名</div><div>showrunner（唯一署名审批人）</div>
        <div class="k">理由码</div><div>pass_with_condition</div>
        <div class="k">二元清单</div><div>三视图齐备 · 五官一致 · 无真人相似风险 · 嵌入已入库</div>
      </div></div>`;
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
          body: JSON.stringify({ view: "sheet" }), timeoutMs: 240000,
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
          body: JSON.stringify({ view: "sheet" }), timeoutMs: 240000,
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
          <button class="btn" onclick="confirmRunPipeline(${CUR.id})">${ico("play")} 立即开始制作（运行流水线）</button>
          ${CUR_EP > 1 || (proj.scripts_total || 0) > 0 ? `<button class="btn ghost" id="btn_rewrite_ep" onclick="aiRewriteEpisode()">${ico("sparkle")} AI 精写第 ${CUR_EP} 集</button>` : ""}
          <button class="btn ghost" onclick="if(CUR&&CUR.project)editProject(CUR.project)">${ico("gear")} 修改分集数 / 设置</button>
        </div>
      </div>
      ${tooManyEps ? `<div style="margin-top:12px;padding:10px 12px;border-radius:var(--radius-sm);background:var(--warn-soft);border:1px solid var(--warn-line);color:var(--warn);font-size:var(--fs-sm);display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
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
          ${turns.length ? `<div style="font-size:var(--fs-meta);line-height:1.55;color:var(--ink-2);background:var(--surface-2);border-radius:var(--radius-sm);padding:8px 10px">${turns.slice(0, 2).map(t => `<div><b>${esc(t.speaker || "角色")}：</b>${esc(t.line || "")}</div>`).join("")}${turns.length > 2 ? `<div class="muted" style="font-size:var(--fs-micro);margin-top:2px">…共 ${turns.length} 轮对白，点开查看全部</div>` : ""}</div>` : ""}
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
    box.innerHTML = `<pre style="white-space:pre-wrap;font-family:var(--font-mono);font-size:var(--fs-sm);line-height:1.7;color:var(--ink);background:var(--bg-subtle);border:1px solid var(--line);border-radius:var(--radius-md);padding:16px;max-height:400px;overflow:auto">${esc(d.text)}</pre>`;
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
  const b = $("#prodbtn") || $("#runbtn");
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
  const b = $("#runbtn");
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

/* ---------- 营销素材 ---------- */
const MKT = { projects: [], project_id: "", kit: null };
let _mktRecording = false;
async function viewMarketing() {
  try {
    const d = await api("/api/dramas?limit=200&offset=0&sort=title&fields=brief");
    MKT.projects = d.items || [];
    MKT.projects_total = d.total || 0;
  }
  catch (e) { return setMain({ title: "营销", body: `<div class="card empty">项目加载失败：${esc(e.message)}</div>` }); }
  if (!MKT.projects.length) {
    return setMain({ title: "营销", body: `<div class="card empty">${ico("sparkle")}<div>还没有项目</div>
      <div style="margin-top:14px"><button class="btn" onclick="go('new-project')">新建项目</button></div></div>` });
  }
  if (!MKT.project_id) MKT.project_id = String(window._MKT_PROJECT || MKT.projects[0].id);
  await loadMarketingKit();
}
async function loadMarketingKit() {
  try { MKT.kit = await api("/api/dramas/" + MKT.project_id + "/marketing-kit"); }
  catch (e) { return toast("营销素材加载失败：" + e.message); }
  renderMarketing();
}
function mktProjectOptions() {
  const extra = (MKT.projects_total || 0) > MKT.projects.length
    ? `<option disabled>… 另有 ${MKT.projects_total - MKT.projects.length} 个项目，请在项目页搜索</option>` : "";
  return MKT.projects.map(p => `<option value="${p.id}" ${String(MKT.project_id) === String(p.id) ? "selected" : ""}>${esc(p.title)}</option>`).join("") + extra;
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast("已复制"); }
  catch (e) { toast("复制失败，请手动选择"); }
}
function mktCopyRow(label, text) {
  return `<div class="mkt-copy-row"><div><b>${esc(label)}</b><p class="muted">${esc(text)}</p></div>
    <button class="btn ghost sm" data-text="${esc(text)}" onclick="copyText(this.dataset.text)">复制</button></div>`;
}
function renderMarketing() {
  const k = MKT.kit;
  if (!k) return;
  const dataUrl = svg => "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  setMain({
    title: "营销",
    top: `<div class="right">
      <button class="btn ghost sm" onclick="openMarketingPromo()">打开动态预览</button>
      <button class="btn sm" onclick="downloadMarketingZip()">下载素材包</button></div>`,
    body: `
    <div class="card" style="margin-bottom:16px">
      <div class="toolbar">
        <select id="mkt_project" onchange="switchMarketingProject()">${mktProjectOptions()}</select>
        <span class="muted" style="font-size:var(--fs-sm)">文案、海报与预告分镜由项目数据生成；视频为浏览器录制 WebM。</span>
      </div>
    </div>
    <div class="mkt-layout">
      <div class="stack" style="gap:20px">
        <div class="card">
          <h2>标题与钩子</h2>
          ${k.titles.map((t, i) => mktCopyRow("标题 " + (i + 1), t)).join("")}
          ${k.hooks.map((h, i) => mktCopyRow("钩子 " + (i + 1), h)).join("")}
          ${k.formula && k.formula.name ? mktCopyRow("爆款配方 · " + k.formula.name, k.formula.desc) : ""}
        </div>
        <div class="card">
          <h2>平台文案</h2>
          ${Object.values(k.captions).map(c => mktCopyRow(c.channel, c.title + "\n" + c.body)).join("")}
          ${mktCopyRow("话题标签", k.hashtags)}
        </div>
        <div class="card table-scroll">
          <h2>预告片分镜 <span class="hint">约 ${k.trailer.total_seconds} 秒</span></h2>
          <table><thead><tr><th>#</th><th>时长</th><th>画面/字幕</th><th>转场</th><th>来源</th></tr></thead>
            <tbody>${k.trailer.beats.map((b, i) => `<tr>
              <td>${i + 1}</td><td>${b.duration}s</td><td>${esc(b.caption)}</td>
              <td>${esc(b.transition)}</td><td>${b.shot_no ? "E" + (b.episode_id || 1) + " · 镜" + b.shot_no : "文案"}</td>
            </tr>`).join("")}</tbody></table>
        </div>
      </div>
      <aside class="stack" style="gap:20px">
        <div class="card">
          <h2>竖屏海报</h2>
          <img class="mkt-poster" src="${dataUrl(k.posters.portrait)}" alt="9:16 海报">
          <button class="btn ghost sm" style="margin-top:10px" onclick="downloadMarketingPoster('portrait')">下载 9:16 SVG</button>
        </div>
        <div class="card">
          <h2>横屏海报</h2>
          <img class="mkt-poster" src="${dataUrl(k.posters.landscape)}" alt="16:9 海报">
          <button class="btn ghost sm" style="margin-top:10px" onclick="downloadMarketingPoster('landscape')">下载 16:9 SVG</button>
        </div>
        <div class="card">
          <h2>视频素材</h2>
          <canvas id="mktcanvas" width="540" height="960" class="mkt-canvas"></canvas>
          <div class="sub-actions" style="margin-top:10px">
            <button class="btn sm" onclick="recordMarketingVideo()">录制 WebM（9:16）</button>
          </div>
          <div id="mktvidstatus" class="muted" style="font-size:var(--fs-sm);margin-top:8px">约 ${k.trailer.total_seconds + 3} 秒 · 浏览器录制，平台如需 MP4 请转码</div>
        </div>
      </aside>
    </div>
    <div class="muted" style="font-size:var(--fs-sm);margin-top:14px">${esc(k.disclaimer)}</div>`,
  }, true);
}
async function switchMarketingProject() {
  MKT.project_id = ($("#mkt_project") || {}).value || MKT.project_id;
  window._MKT_PROJECT = MKT.project_id;
  await loadMarketingKit();
}
function downloadMarketingPoster(kind) {
  if (!MKT.kit) return;
  const svg = kind === "portrait" ? MKT.kit.posters.portrait : MKT.kit.posters.landscape;
  const blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(blob); const a = document.createElement("a");
  a.href = url; a.download = kind === "portrait" ? "poster-9x16.svg" : "poster-16x9.svg";
  a.click(); URL.revokeObjectURL(url);
}
async function openMarketingPromo() {
  try {
    const r = await fetch("/api/dramas/" + MKT.project_id + "/marketing-kit/promo.html",
      { headers: hasToken() ? { Authorization: "Bearer " + localStorage.getItem(TK) } : {} });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const url = URL.createObjectURL(new Blob([await r.text()], { type: "text/html;charset=utf-8" }));
    window.open(url, "_blank");
  } catch (e) { toast("打开预览失败：" + e.message); }
}
async function downloadMarketingZip() {
  try {
    const r = await fetch("/api/dramas/" + MKT.project_id + "/marketing-kit.zip",
      { headers: hasToken() ? { Authorization: "Bearer " + localStorage.getItem(TK) } : {} });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a"); a.href = url; a.download = "marketing-kit.zip";
    a.click(); URL.revokeObjectURL(url); toast("素材包已下载");
  } catch (e) { toast("下载失败：" + e.message); }
}
function wrapCanvasText(ctx, text, x, y, maxW, lineH, maxLines) {
  const chars = String(text || "").split("");
  let line = "", lines = [];
  for (const ch of chars) {
    const test = line + ch;
    if (ctx.measureText(test).width > maxW && line) { lines.push(line); line = ch; }
    else line = test;
    if (lines.length >= maxLines) break;
  }
  if (line && lines.length < maxLines) lines.push(line);
  lines.forEach((ln, i) => ctx.fillText(ln, x, y + i * lineH));
  return y + lines.length * lineH;
}
function drawMarketingFrame(ctx, w, h, kit, seq, t, per, total) {
  const g = ctx.createLinearGradient(0, 0, w, h);
  g.addColorStop(0, "#101018"); g.addColorStop(1, "#26263f");
  ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = "#8b8bf0"; ctx.fillRect(w * 0.08, h * 0.27, w * 0.12, 5);
  const idx = Math.min(seq.length - 1, Math.floor(t / per));
  const item = seq[idx] || { t: kit.project.title, p: kit.hooks[0] || "" };
  ctx.fillStyle = "#ffffff";
  ctx.font = idx === 0 ? "600 42px 'PingFang SC','Microsoft YaHei',sans-serif"
    : "600 34px 'PingFang SC','Microsoft YaHei',sans-serif";
  const endY = wrapCanvasText(ctx, item.t, w * 0.08, h * 0.48, w * 0.84, 48, 4);
  ctx.fillStyle = "#c9c9d6"; ctx.font = "20px 'PingFang SC','Microsoft YaHei',sans-serif";
  wrapCanvasText(ctx, item.p, w * 0.08, endY + 14, w * 0.84, 30, 3);
  ctx.fillStyle = "rgba(255,255,255,.15)"; ctx.fillRect(0, h - 4, w, 4);
  ctx.fillStyle = "#8b8bf0"; ctx.fillRect(0, h - 4, w * Math.min(1, t / total), 4);
  ctx.fillStyle = "#8a8a96"; ctx.font = "14px 'PingFang SC',sans-serif";
  ctx.fillText(kit.project.format || "", w * 0.08, h - 26);
  ctx.fillText("AADO · AI 生成内容", w * 0.54, h - 26);
}
async function recordMarketingVideo() {
  if (_mktRecording || !MKT.kit) return;
  const canvas = $("#mktcanvas");
  if (!canvas || !window.MediaRecorder) return toast("当前浏览器不支持视频录制");
  const ctx = canvas.getContext("2d");
  const kit = MKT.kit;
  const seq = [{ t: kit.project.title, p: kit.hooks[0] || "" }]
    .concat(kit.trailer.beats.map(b => ({ t: b.caption, p: b.transition })));
  const per = 2.6, total = seq.length * per;
  const stream = canvas.captureStream(30);
  let mime = "video/webm";
  if (MediaRecorder.isTypeSupported("video/webm;codecs=vp9")) mime = "video/webm;codecs=vp9";
  const rec = new MediaRecorder(stream, { mimeType: mime });
  const chunks = [];
  rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
  const stopped = new Promise(res => { rec.onstop = res; });
  const status = $("#mktvidstatus");
  if (status) status.textContent = "录制中…";
  _mktRecording = true; rec.start(100);
  const start = performance.now();
  await new Promise(resolve => {
    function frame(now) {
      const t = (now - start) / 1000;
      drawMarketingFrame(ctx, canvas.width, canvas.height, kit, seq, t, per, total);
      if (t < total) requestAnimationFrame(frame); else resolve();
    }
    requestAnimationFrame(frame);
  });
  rec.stop(); await stopped; _mktRecording = false;
  const blob = new Blob(chunks, { type: "video/webm" });
  const url = URL.createObjectURL(blob); const a = document.createElement("a");
  a.href = url; a.download = "promo.webm"; a.click(); URL.revokeObjectURL(url);
  if (status) status.textContent = "已生成 WebM（约 " + Math.round(total) + " 秒）";
  toast("视频素材已生成（WebM）");
}

/* ---------- 任务队列（PG SKIP LOCKED 队列的运维视图） ---------- */
const JOB_STATUS_COLOR = { queued: "muted", running: "gold", completed: "ok", failed: "bad", waiting_human: "gold", retry_exhausted: "bad", cancelled: "muted" };
const JOB_STATUS_LABEL = { queued: "排队中", running: "运行中", completed: "已完成", failed: "失败", waiting_human: "待人工", retry_exhausted: "重试耗尽", cancelled: "已取消" };
const JOB_TYPE_LABEL = { adapt: "剧本开发", casting: "选角定妆", shot_video: "镜头生成", generate_voice: "配音", music: "配乐" };
let _jobsTimer = null;
function stopJobsPoll() {
  if (_jobsTimer) { clearInterval(_jobsTimer); _jobsTimer = null; }
}
function jobActionHtml(j) {
  if (j.status === "failed" || j.status === "retry_exhausted")
    return `<button class="btn ghost sm" onclick="jobRetry(${j.id})">重试</button>`;
  if (j.status === "queued" || j.status === "running")
    return `<button class="btn ghost sm" onclick="jobCancel(${j.id},${j.lease_epoch || 0})">取消</button>`;
  if (j.status === "waiting_human")
    return `<button class="btn sm" onclick="jobResolve(${j.id},true)">通过</button>
      <button class="btn ghost sm" style="margin-left:4px" onclick="jobResolve(${j.id},false)">驳回</button>`;
  return "—";
}
function jobRowsHtml(jobs) {
  if (!jobs.length) return `<tr><td colspan="8" style="text-align:center;color:var(--dim)">队列为空</td></tr>`;
  return jobs.map(j => {
    const pv = Math.max(0, Math.min(100, Number(j.progress) || 0));
    return `<tr><td>${j.id}</td><td>${esc(j.project || "—")}</td>
    <td>${esc(JOB_TYPE_LABEL[j.type] || j.type)}</td>
    <td><span class="pill ${JOB_STATUS_COLOR[j.status] || "muted"}">${esc(JOB_STATUS_LABEL[j.status] || j.status)}</span></td>
    <td style="min-width:110px"><div class="progress"><i style="width:${pv}%"></i></div>
      <span class="muted" style="font-size:var(--fs-meta)">${pv}%</span></td>
    <td>${j.attempts || 0}/${j.attempt_limit || 0}</td>
    <td>${j.error_code ? `<span class="muted" title="${esc(j.error_class || "")}">${esc(j.error_code)}</span>` : "—"}</td>
    <td>${jobActionHtml(j)}</td></tr>`;
  }).join("");
}
const JOBS = { items: [], total: 0, page: 1, pages: 1, limit: 30, status: "" };
const JOB_STATUS_LABELS = { queued: "排队中", running: "运行中", completed: "已完成",
  failed: "失败", cancelled: "已取消" };
function jobsQuery() {
  const params = new URLSearchParams({ limit: String(JOBS.limit),
    offset: String((JOBS.page - 1) * JOBS.limit) });
  if (JOBS.status) params.set("status", JOBS.status);
  return params.toString();
}
async function viewJobs() {
  JOBS.page = 1; JOBS.status = "";
  await reloadJobs();
  stopJobsPoll();
  _jobsTimer = setInterval(refreshJobRows, 5000);
}
async function reloadJobs() {
  const sel = $("#job_status"); if (sel) JOBS.status = sel.value || "";
  let d;
  try { d = await api("/api/jobs/summary?" + jobsQuery()); }
  catch (e) { toast("任务加载失败：" + e.message); return; }
  JOBS.items = d.jobs || []; JOBS.total = d.total || 0;
  JOBS.pages = Math.max(1, Math.ceil(JOBS.total / JOBS.limit));
  renderJobs();
}
async function jobsGoPage(n) {
  if (n < 1 || n > JOBS.pages || n === JOBS.page) return;
  JOBS.page = n;
  await reloadJobs();
}
function jobsPager() { return pagerBar(JOBS, "jobsGoPage"); }
async function renderJobs() {
  setMain({
    title: "任务",
    top: `<div class="right"><span class="muted" style="font-size:var(--fs-sm)">每 5 秒刷新</span></div>`,
    body: `<div class="card">
      <div class="toolbar">
        <input id="job_pid" placeholder="项目 ID" style="max-width:180px">
        <select id="job_type" style="max-width:180px">
          <option value="adapt">剧本开发</option><option value="casting">选角定妆</option>
          <option value="shot_video">镜头生成</option><option value="generate_voice">配音</option><option value="music">配乐</option></select>
        <button class="btn" onclick="submitJob()">入队任务</button>
        <select id="job_status" style="max-width:150px" onchange="jobsChangeFilter()">
          <option value="">全部状态</option>
          ${Object.entries(JOB_STATUS_LABELS).map(([k, v]) => `<option value="${k}" ${JOBS.status === k ? "selected" : ""}>${v}</option>`).join("")}</select>
      </div></div>
    <div class="card"><div class="table-scroll"><table><thead><tr><th>#</th><th>项目</th><th>类型</th><th>状态</th><th>进度</th><th>尝试</th><th>失败原因</th><th>操作</th></tr></thead>
      <tbody id="jobstbl">${jobRowsHtml(JOBS.items)}</tbody></table></div>
      <div id="jobspager">${jobsPager()}</div></div>`,
  }, true);
}
function jobsChangeFilter() { JOBS.page = 1; reloadJobs(); }
async function refreshJobRows() {
  if (document.hidden || document.querySelector(".modal")) return;
  try {
    const d = await api("/api/jobs/summary?" + jobsQuery());
    JOBS.items = d.jobs || []; JOBS.total = d.total || 0;
    JOBS.pages = Math.max(1, Math.ceil(JOBS.total / JOBS.limit));
    const t = $("#jobstbl"); if (!t) { stopJobsPoll(); return; }
    t.innerHTML = jobRowsHtml(JOBS.items);
    const pg = $("#jobspager"); if (pg) pg.innerHTML = jobsPager();
  } catch (e) { /* 轮询失败保留上次好数据，不打断操作 */ }
}
async function submitJob(btn) {
  const pid = ($("#job_pid") || {}).value, type = ($("#job_type") || {}).value;
  if (!pid) return toast("填项目 ID");
  try { await api("/api/drama-jobs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: pid, type: type, idempotency_key: pid + ":" + type + ":" + Date.now() }) });
    toast("已入队"); reloadJobs();
  } catch (e) { toast("" + e.message); }
}
async function jobRetry(id) {
  try { await api("/api/drama-jobs/" + id + "/retry", { method: "POST" }); toast("已重试"); reloadJobs(); }
  catch (e) { toast("" + e.message); }
}
async function jobCancel(id, epoch) {
  confirmDialog("取消任务？", "任务 #" + id + " 将被标记为已取消（epoch " + epoch + "）；如需继续可重新入队。",
    async () => {
      try {
        await api("/api/drama-jobs/" + id + "/cancel", { method: "POST",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ epoch }) });
        toast("已取消"); reloadJobs();
      } catch (e) { toast("取消失败：" + e.message); }
    }, "确认取消");
}
async function jobResolve(id, approve) {
  try {
    await api("/api/drama-jobs/" + id + "/resolve", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approve, reason_code: approve ? null : "operator_reject" }) });
    toast(approve ? "已通过" : "已驳回"); reloadJobs();
  } catch (e) { toast("操作失败：" + e.message); }
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && $("#jobstbl")) refreshJobRows();
});

async function downloadReceipt() {
  try { const d = await api("/api/dramas/" + CUR.id + "/receipt", { method: "POST" });
    const blob = new Blob([JSON.stringify(d, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob); const a = document.createElement("a");
    a.href = url; a.download = (d.project || "project") + "_receipt.json"; a.click(); URL.revokeObjectURL(url);
    toast("收据已生成（签名" + (d.signature ? "已签" : "无密钥") + "）");
  } catch (e) { toast("" + e.message); }
}
async function downloadQC() {
  try {
    const d = await api("/api/dramas/" + CUR.id + "/qc-report");
    const blob = new Blob([JSON.stringify(d, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url;
    a.download = (d.project || "project") + "_qc_report.json"; a.click();
    URL.revokeObjectURL(url); toast("QC 报告已下载（" + d.summary.passed + "/" + d.summary.total + " 通过）");
  } catch (e) { toast("" + e.message); }
}
async function downloadSheet() {
  try {
    const d = await api("/api/dramas/" + CUR.id + "/delivery-sheet");
    const blob = new Blob([JSON.stringify(d, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url;
    a.download = (d.project.title || "project") + "_delivery_sheet.json"; a.click();
    URL.revokeObjectURL(url); toast("交付单已下载");
  } catch (e) { toast("" + e.message); }
}

/* ---------- 生成台 Playground（参考 LumenX Playground，已接百炼等真实模型 + 自动轮询） ---------- */
let PG_KIND = "图像生成";
let PG_DRAFT_PROMPT = "";
let PG_DRAFT_REF = "";
let PG_POLL_TIMER = null;
const PG_PRESETS = [
  ["雨夜悬疑男主", "图像生成", "[角色身份锁定：林渊]，28岁冷峻东亚男性，左眉尾浅疤，深炭灰长风衣，雨夜霓虹旧剧院门口，电影级写实光影，9:16竖屏剧照，自然皮肤纹理"],
  ["缓慢推镜图生视频", "图生视频", "电影级实拍质感，缓慢推进镜头（Slow Push-in）。雨丝斜落，人物微微抬眼看向镜头，衣角随夜风轻摆，眼神从克制转为锐利。环境音效：密集雨滴声与远处低沉雷声，画面稳定无闪烁。"],
  ["古风打脸开场", "文生视频", "9:16竖屏国漫电影质感，低机位推镜。雕梁画栋的家族议事堂，黑衣少年握紧裂纹玉佩直视高座长老，袖口风动，灵气微光炸裂。原生环境声：衣袂猎猎、茶盏碎裂声，高对比冷暖光影。"],
  ["高张力台词配音", "配音", "你以为毁掉那盘磁带，就能抹掉三年前旧剧院的真相吗？游戏，才刚刚开始。"],
];
function pgClearPoll() { if (PG_POLL_TIMER) { clearTimeout(PG_POLL_TIMER); PG_POLL_TIMER = null; } }
function pgApplyPreset(idx) {
  const p = PG_PRESETS[idx]; if (!p) return;
  PG_KIND = p[1]; PG_DRAFT_PROMPT = p[2];
  viewPlayground();
}
function pgSendToI2V(imgUrl) {
  PG_KIND = "图生视频";
  PG_DRAFT_REF = imgUrl;
  PG_DRAFT_PROMPT = PG_PRESETS[1][2];
  toast("已自动填入参考图链接与电影运镜提示词，直接点「生成」即可出视频");
  viewPlayground();
}
function pgRenderMedia(t) {
  const rk = String(t.result_key || "");
  const isUrl = isMediaUrl(rk);
  const icon = ico({ "图像生成":"frame","文生视频":"film","图生视频":"film","参考生视频":"film","配音":"wave","配乐":"music" }[t.kind] || "lab");
  if (!isUrl) return icon;
  if (t.kind === "图像生成") {
    return `<img src="${esc(rk)}" alt="生成结果" style="width:100%;height:100%;object-fit:cover">`;
  }
  if (t.kind === "文生视频" || t.kind === "图生视频" || t.kind === "参考生视频") {
    return `<video src="${esc(rk)}" controls playsinline style="width:100%;height:100%;object-fit:cover"></video>`;
  }
  if (t.kind === "配音" || t.kind === "配乐") {
    return `<audio src="${esc(rk)}" controls style="width:92%"></audio>`;
  }
  return icon;
}
async function viewPlayground() {
  pgClearPoll();
  const d = await api("/api/playground/kinds");
  const tasks = await api("/api/playground/tasks");
  const needRef = (PG_KIND === "图生视频" || PG_KIND === "参考生视频");
  const running = tasks.filter(t => t.status === "生成中");
  setMain({
    title: "生成台",
    top: `<div class="right">${running.length ? `<span class="pill gold">${running.length} 个云端渲染中（自动刷新）</span>` : ""}<span class="pill">${tasks.length} 次生成</span></div>`,
    body: `
    <div class="card">
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">
        ${d.kinds.map(k => `<span class="pill ${k === PG_KIND ? "gold" : ""}" style="cursor:pointer" onclick="PG_KIND='${k}';viewPlayground()">${k}</span>`).join("")}</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:12px">
        <span class="muted" style="font-size:var(--fs-micro)">爆款模板一键填入：</span>
        ${PG_PRESETS.map((p, i) => `<button class="btn ghost sm" onclick="pgApplyPreset(${i})">${esc(p[0])}</button>`).join("")}
      </div>
      <div class="stack">
        <textarea id="pg_prompt" rows="3" placeholder="输入提示词（已配置真实模型时直接出真图/真视频/真配音；未配置时走演示数据）">${esc(PG_DRAFT_PROMPT)}</textarea>
        ${needRef ? `<input id="pg_ref" value="${esc(PG_DRAFT_REF)}" placeholder="参考图 URL（可选：点下方图片的「一键送去图生视频」可自动填入）">` : ""}
        <div><button class="btn" id="pg_btn" onclick="pgGenerate()">生成「${PG_KIND}」</button></div>
      </div>
    </div>
    <h2>生成历史 <span class="hint">最近 50 次</span></h2>
    ${tasks.length ? `<div class="cards">${tasks.map(t => {
      const rk = String(t.result_key || "");
      const isUrl = isMediaUrl(rk);
      const isRunning = t.status === "生成中";
      const badgeCls = t.status === "已完成" ? "ok" : (t.status === "失败" ? "bad" : "gold");
      return `<div class="asset"><div class="thumb">${pgRenderMedia(t)}
        <span class="tag">${esc(t.kind)}</span></div>
        <div class="body"><div class="desc">${esc(t.prompt)}</div>
          <div class="meta"><span>${esc(t.model)}</span><span class="pill ${badgeCls}" style="font-size:var(--fs-micro)">${esc(t.status)}</span></div>
          <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;font-size:var(--fs-micro)">
            ${isRunning ? `<button class="btn ghost sm" onclick="pgRefresh(${t.id})">立即刷新</button>` : ""}
            ${isUrl && t.kind === "图像生成" ? `<button class="btn ghost sm" data-url="${esc(rk)}" onclick="pgSendToI2V(this.dataset.url)">一键送去图生视频</button>` : ""}
            ${isUrl ? `<a class="btn ghost sm" href="${esc(rk)}" target="_blank">打开/下载</a>` : ""}
          </div></div></div>`;
    }).join("")}</div>`
      : `<div class="card empty">${ico("lab")}<div>还没有生成记录</div><div class="muted" style="font-size:var(--fs-sm);margin-top:4px">选一个模式或点上方爆款模板，输入提示词即可生成</div></div>`}`,
  }, true);
  if (running.length) {
    PG_POLL_TIMER = setTimeout(async () => {
      if ((location.hash || "").indexOf("playground") === -1) return;
      for (const rt of running) {
        try { await api("/api/playground/tasks/" + rt.id + "/refresh", { method: "POST" }); } catch (e) {}
      }
      if ((location.hash || "").indexOf("playground") !== -1) viewPlayground();
    }, 10000);
  }
}
async function pgGenerate() {
  const prompt = ($("#pg_prompt") || {}).value || "";
  const ref = (($("#pg_ref") || {}).value || "").trim();
  if (!prompt.trim()) return toast("请输入提示词");
  PG_DRAFT_PROMPT = prompt; PG_DRAFT_REF = ref;
  confirmDialog(
    `确认在生成台提交「${PG_KIND}」？`,
    `提示词预览：「${prompt.trim().slice(0, 70)}${prompt.trim().length > 70 ? "…" : ""}」`,
    async () => {
      const btn = $("#pg_btn");
      if (btn) { btn.disabled = true; btn.textContent = "生成中…"; }
      try {
        const r = await api("/api/playground/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ kind: PG_KIND, prompt, reference_image: ref }),
        });
        PG_DRAFT_PROMPT = "";
        toast(r.status === "生成中" ? "已提交异步生成任务，系统将每 10 秒自动刷新进度" : "已生成");
        viewPlayground();
      } catch (e) {
        toast("" + e.message);
        if (btn) { btn.disabled = false; btn.textContent = "生成「" + PG_KIND + "」"; }
      }
    },
    `确认生成「${PG_KIND}」`,
    [
      "<b>费用提示：</b>若已配置真实模型 Key，本次提交将直接调用云端接口并产生对应额度消耗。",
    ]
  );
}
async function pgRefresh(id) {
  try {
    const r = await api("/api/playground/tasks/" + id + "/refresh", { method: "POST" });
    toast("当前状态：" + r.status);
    viewPlayground();
  } catch (e) { toast("刷新失败：" + e.message); }
}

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
      <div id="pf_url_preview" class="muted" style="font-size:var(--fs-meta);padding:8px 10px;border:1px solid var(--line);border-radius:var(--radius-sm);background:var(--surface-2);overflow-wrap:anywhere">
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
  const usageStrip = `<div class="stats" style="margin-bottom:16px">
    <div class="stat"><div class="k">${fmtTokens(us.total_tokens || 0)}</div><div class="l">累计实耗 Token（入 ${fmtTokens(us.prompt_tokens || 0)} / 出 ${fmtTokens(us.completion_tokens || 0)}）</div></div>
    <div class="stat"><div class="k">${us.cache_hit_rate || 0}%</div><div class="l">前缀缓存命中率（节省 ${fmtTokens(us.cached_tokens || 0)} Token）</div></div>
    <div class="stat"><div class="k">${us.image_count || 0} 张 / ${us.video_seconds || 0}s</div><div class="l">累计出图与视频时长</div></div>
    <div class="stat"><div class="k">${us.calls || 0}</div><div class="l">供应商真实调用次数</div></div>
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
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:7px 10px;border-radius:var(--radius-sm);background:${info.specialized ? "var(--ok-soft)" : "var(--surface-2)"};border:1px solid ${info.specialized ? "var(--ok-line)" : "var(--line)"}">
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
      <summary><b>累计调用与用量统计</b><span style="margin-left:auto;font-size:var(--fs-meta)">调用 ${us.calls || 0} 次 · 出图 ${us.image_count || 0} 张 · 视频 ${us.video_seconds || 0}s ▾</span></summary>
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
