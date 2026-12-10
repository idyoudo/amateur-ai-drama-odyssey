// AADO Marketing & Queue: marketing kit, PG job queue & playground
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

