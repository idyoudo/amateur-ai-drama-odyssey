// AADO Workspace: project shell, episode progress, hybrid policy bar & 500-ep season factory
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
        <button class="btn ghost sm" id="kitbtn" ${isUntouched ? "disabled" : ""} title="${isUntouched ? "尚未生成剧本或素材，生成后可导出剪辑包" : `免费打包下载当前第 ${CUR_EP} 集剧本、SRT 字幕、已生成图片/视频/配音清单`}">${ico("download")} 导出第 ${CUR_EP} 集剪辑包</button>
        <div class="ws-split" id="ws_flow_split">
          <button class="btn sm ws-main" id="ws_primary_btn" title="按当前阶段执行第 ${CUR_EP} 集推荐制作动作">${ico("play")} ${isUntouched ? `启动第 ${CUR_EP} 集制作` : `继续第 ${CUR_EP} 集制作`}</button>
          <button class="btn sm ws-caret" id="ws_flow_menu_btn" type="button" title="切换制作模式：Gate 1 锁资产 / Gate 2 零费动态漫 / 一键直出 / 仅剧本与体检">▾</button>
          <div class="ws-menu" id="ws_flow_menu" hidden></div>
        </div>
        <button class="btn ghost sm" id="morebtn" title="项目设置、19 项交付体检、爆款体检与营销素材">${ico("gear")} 设置与工具</button></div>`,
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
          <span id="ws_summary_next">${esc(p.next_step || "")}</span>
          <span id="ws_other_running" style="display:inline-flex;gap:6px;align-items:center;flex-wrap:wrap"></span>
        </div>
        <div id="ep_quick_jump" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          ${(() => {
            const comp = Object.assign({}, (sm && sm.animatic_episodes) || {}, (sm && sm.composed_episodes) || {});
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
  $("#ws_primary_btn").onclick = () => startEpisodeAutoProduce(id, CUR_EP, true, false);
  $("#ws_flow_menu_btn").onclick = (ev) => {
    ev.stopPropagation();
    const menu = $("#ws_flow_menu");
    if (!menu) return;
    menu.hidden = !menu.hidden;
  };
  if (!window._wsFlowDocClickWired) {
    window._wsFlowDocClickWired = true;
    document.addEventListener("click", (ev) => {
      const split = $("#ws_flow_split");
      const menu = $("#ws_flow_menu");
      if (menu && !menu.hidden && (!split || !split.contains(ev.target))) menu.hidden = true;
    });
  }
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
  window.pickStage = (n) => { CUR.stage = n; syncHash(hashFor("project", id, n)); return viewProject(id); };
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
window._EP_PROG_CACHE = window._EP_PROG_CACHE || {};
window._EP_PREV_FLOW = window._EP_PREV_FLOW || {};
window._isCurEpRunning = function () {
  if (!CUR || !CUR.id) return false;
  const cached = window._EP_PROG_CACHE[`${CUR.id}:${CUR_EP}`];
  return Boolean(cached && cached.flow_state === "running");
};
function _isUserEditingWorkspace() {
  if ($("#sbmodal") || $("#pmmodal") || $("#ptoolsmodal") || $("#confirm_modal")) return true;
  const ae = document.activeElement;
  const sd = $("#stagedetail");
  if (ae && sd && sd.contains(ae)) {
    const tag = (ae.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || ae.isContentEditable) return true;
  }
  return false;
}
function applyEpWriteLocks() {
  const locked = window._isCurEpRunning();
  const sd = $("#stagedetail");
  if (!sd) return;
  sd.querySelectorAll('[data-ep-write-lock="1"]').forEach(el => {
    if (locked) {
      if (el.dataset.wsOrigTitle === undefined) el.dataset.wsOrigTitle = el.getAttribute("title") || "";
      if (el.dataset.wsOrigDisabled === undefined) el.dataset.wsOrigDisabled = el.disabled ? "1" : "0";
      el.disabled = true;
      el.setAttribute("title", `第 ${CUR_EP} 集后台自动制片执行中，已临时锁定防冲突（可自由浏览或切至其他分集，停止后恢复）`);
    } else if (el.dataset.wsOrigDisabled !== undefined) {
      el.disabled = el.dataset.wsOrigDisabled === "1";
      el.setAttribute("title", el.dataset.wsOrigTitle || "");
      delete el.dataset.wsOrigDisabled;
      delete el.dataset.wsOrigTitle;
    }
  });
}
window.applyEpWriteLocks = applyEpWriteLocks;
function _renderFlowSplitMenu(pid, epNo, d) {
  const menu = $("#ws_flow_menu");
  if (!menu) return;
  const pol = d.production_policy || {};
  const isAnimOnly = pol.video_coverage_mode === "none_animatic";
  const closeMenu = () => { menu.hidden = true; };
  const items = [
    {
      title: "🎨 Gate 1：锁资产 + 3 秒试音（推荐）",
      desc: "约 5% 成本先出剧本/定妆/3秒试音/场景/道具并暂停审核，满意再放行",
      onClick: () => { closeMenu(); startEpisodeAutoProduce(pid, epNo, true, false); },
    },
    ...(!isAnimOnly ? [{
      title: "🎬 Gate 2：零视频费动态漫预演（¥0 视频费）",
      desc: "先看 1080P 关键帧推拉 + 真实配音 + 字幕成片节奏，满意再烧视频费",
      onClick: () => { closeMenu(); startEpisodeAutoProduce(pid, epNo, false, true); },
    }] : []),
    {
      title: isAnimOnly ? "⚡ 一键直出 1080P 动态漫成片（¥0 视频费）" : "⚡ 一键全自动直出本集成片",
      desc: isAnimOnly ? "不停顿自动完成剧本、定妆、关键帧、配音与动态漫 MP4 合成" : "跳过中途门禁暂停，按当前画质档位后台一条龙出完整 MP4",
      onClick: () => { closeMenu(); startEpisodeAutoProduce(pid, epNo, false, false); },
    },
    { sep: true },
    {
      title: "📝 仅生成剧本与 19 项交付体检（精修模式）",
      desc: "不生图、不覆盖已付费素材；适合想先逐场修改台词与分镜的创作者",
      onClick: () => { closeMenu(); confirmRunPipeline(pid); },
    },
  ];
  menu.innerHTML = items.map((it, idx) => it.sep
    ? `<div class="ws-menu-sep"></div>`
    : `<button type="button" class="ws-menu-item" data-mi="${idx}"><b>${esc(it.title)}</b><span>${esc(it.desc)}</span></button>`
  ).join("");
  items.forEach((it, idx) => {
    if (it.sep) return;
    const btn = menu.querySelector(`[data-mi="${idx}"]`);
    if (btn) btn.onclick = it.onClick;
  });
}
function syncWorkspaceFlowState(pid, epNo, d) {
  if (!CUR || String(CUR.id) !== String(pid) || Number(CUR_EP) !== Number(epNo)) return;
  const flowState = d.flow_state || (d.is_complete ? "complete" : "idle");
  const ap = d.auto_produce || {};
  const pol = d.production_policy || {};
  const isAnimOnly = pol.video_coverage_mode === "none_animatic";
  const split = $("#ws_flow_split");
  const mainBtn = $("#ws_primary_btn");
  const caretBtn = $("#ws_flow_menu_btn");
  const menu = $("#ws_flow_menu");
  const kitBtn = $("#kitbtn");
  const sumNext = $("#ws_summary_next");
  const otherRunEl = $("#ws_other_running");

  // 1) 分级开放导出剪辑包：0 剧本且 0 镜置灰；有已落库素材（含运行中）即可导出当前快照
  if (kitBtn) {
    const canExport = Boolean(d.export_ready);
    kitBtn.disabled = !canExport;
    kitBtn.className = `btn ${flowState === "complete" ? "" : "ghost "}sm`;
    const sumTag = d.export_summary ? `（${d.export_summary}）` : "";
    kitBtn.innerHTML = `${ico("download")} 导出第 ${epNo} 集剪辑包`;
    kitBtn.title = !canExport
      ? "尚未生成剧本或素材，生成后即可免费导出剪辑包"
      : (flowState === "running"
        ? `可导出当前已落库素材快照${sumTag}，不影响后台制片`
        : `免费打包下载第 ${epNo} 集剪辑素材包${sumTag}`);
  }

  // 2) 顶栏唯一阶段驱动主按钮（6 态严格同步）
  if (mainBtn && caretBtn && split) {
    _renderFlowSplitMenu(pid, epNo, d);
    if (menu) menu.hidden = true;
    const setSingle = (isSingle) => {
      split.classList.toggle("single", Boolean(isSingle));
      caretBtn.hidden = Boolean(isSingle);
      caretBtn.disabled = Boolean(isSingle);
    };
    if (flowState === "running") {
      setSingle(true);
      mainBtn.disabled = true;
      mainBtn.className = "btn ghost sm ws-main";
      mainBtn.innerHTML = `⏳ 第 ${epNo} 集制片中…`;
      mainBtn.title = `后台自动制片执行中：${ap.message || "处理中…"}（可在下方点「安全停止」，或切换其他分集继续工作）`;
      mainBtn.onclick = null;
    } else if (flowState === "paused_gate1") {
      setSingle(false);
      mainBtn.disabled = false;
      mainBtn.className = "btn sm ws-main";
      mainBtn.innerHTML = isAnimOnly ? `🎬 放行合成动态漫` : `🎬 进入 Gate 2 预演`;
      mainBtn.title = isAnimOnly
        ? "Gate 1 四资产包已审毕，放行合成 1080P 零视频费动态漫成片"
        : "Gate 1 四资产包已就绪，进入 Gate 2 零视频费动态漫预演（点右侧 ▾ 可直接放行视频出片）";
      mainBtn.onclick = () => startEpisodeAutoProduce(pid, epNo, false, !isAnimOnly);
    } else if (flowState === "paused_gate2") {
      setSingle(false);
      mainBtn.disabled = false;
      mainBtn.className = "btn sm ws-main";
      if (isAnimOnly) {
        mainBtn.innerHTML = `▶ 审片与下载`;
        mainBtn.title = "零视频费动态漫档已合成，点击查看成片与下载";
        mainBtn.onclick = () => jumpToComposedEpisode(epNo);
      } else {
        mainBtn.innerHTML = `🚀 放行视频渲染`;
        mainBtn.title = "动态漫预演已确认，放行本集云端视频渲染与成片合成";
        mainBtn.onclick = () => startEpisodeAutoProduce(pid, epNo, false, false);
      }
    } else if (flowState === "blocked") {
      setSingle(true);
      mainBtn.disabled = false;
      mainBtn.className = "btn sm ws-main";
      mainBtn.innerHTML = `⛔ 查看门禁阻断`;
      mainBtn.title = ap.error || "发版门禁拦截，前往 M11 母版查看阻断明细";
      mainBtn.onclick = () => pickStage("M11 母版");
    } else if (flowState === "failed") {
      setSingle(false);
      mainBtn.disabled = false;
      mainBtn.className = "btn sm ws-main";
      mainBtn.innerHTML = `↻ 断点续跑第 ${epNo} 集`;
      mainBtn.title = "从失败/缺失步骤继续补齐，已生成的定妆/关键帧/配音/视频自动跳过不重复扣费";
      mainBtn.onclick = () => startEpisodeAutoProduce(pid, epNo, false, false);
    } else if (flowState === "stale") {
      setSingle(false);
      mainBtn.disabled = false;
      mainBtn.className = "btn sm ws-main";
      mainBtn.innerHTML = `↻ 重新合成第 ${epNo} 集`;
      mainBtn.title = "已有更新素材，重新合成最新完整 MP4 成片";
      mainBtn.onclick = () => composeEpisodeMp4(pid, epNo);
    } else if (flowState === "complete") {
      setSingle(false);
      mainBtn.disabled = false;
      mainBtn.className = "btn sm ws-main";
      mainBtn.innerHTML = `▶ 审片与下载`;
      mainBtn.title = `第 ${epNo} 集已 100% 完工，直达审片播放器与下载（点右侧 ▾ 可按需体检）`;
      mainBtn.onclick = () => jumpToComposedEpisode(epNo);
    } else {
      // idle：按资产就绪度智能推荐，既保护新手不乱烧钱，也保留右侧 ▾ 一键直出 / 精修模式
      setSingle(false);
      mainBtn.disabled = false;
      mainBtn.className = "btn sm ws-main";
      if (!d.assets_locked) {
        mainBtn.innerHTML = `🎨 启动第 ${epNo} 集 · Gate 1`;
        mainBtn.title = "推荐先走 Gate 1（5% 成本锁剧本、角色定妆、3秒试音与场景）；点右侧 ▾ 可选一键全自动直出或仅跑剧本";
        mainBtn.onclick = () => startEpisodeAutoProduce(pid, epNo, true, false);
      } else if (!isAnimOnly && !(d.animatic && isMediaUrl(d.animatic.url))) {
        mainBtn.innerHTML = `🎬 进入 Gate 2 预演`;
        mainBtn.title = "资产已锁定，推荐先看零视频费动态漫预演；点右侧 ▾ 可一键全自动出片";
        mainBtn.onclick = () => startEpisodeAutoProduce(pid, epNo, false, true);
      } else {
        mainBtn.innerHTML = isAnimOnly ? `⚡ 合成第 ${epNo} 集动态漫` : `⚡ 继续制作第 ${epNo} 集`;
        mainBtn.title = "按当前画质档位补齐剩余步骤并合成成片";
        mainBtn.onclick = () => startEpisodeAutoProduce(pid, epNo, false, false);
      }
    }
  }

  // 3) 摘要行与跨集后台运行提示（E1 跑着切去 E2 时，E2 全解锁但顶部清晰提醒 E1 正在跑）
  if (sumNext) {
    const sumMap = {
      running: `⚡ 第 ${epNo} 集后台自动制片中：${ap.message || "执行中…"}`,
      paused_gate1: `🎨 Gate 1 四资产包已就绪，请审看定妆与试音后放行下一步`,
      paused_gate2: isAnimOnly ? `🎬 零视频费动态漫已就绪，可审片下载` : `🎬 Gate 2 动态漫预演已就绪，审完节奏后可放行视频渲染`,
      blocked: `⛔ 发版门禁已阻断交付，请查看 M11 阻断明细`,
      failed: `⚠ 第 ${epNo} 集自动制片中断，可点「断点续跑」跳过已完成资产补齐`,
      stale: `↻ 已有更新素材，建议重新合成第 ${epNo} 集最新成片`,
      complete: `✓ 第 ${epNo} 集已 100% 完工，可审片下载或导出剪辑包`,
    };
    if (sumMap[flowState]) {
      sumNext.textContent = sumMap[flowState];
    } else if (d.assets_locked) {
      sumNext.textContent = `资产已锁定，可继续 Gate 2 预演或一键出片`;
    } else {
      sumNext.textContent = `尚未启动第 ${epNo} 集制作 · 先选右侧档位，再点 Gate 1 锁资产或一键直出`;
    }
  }
  if (otherRunEl) {
    const others = (d.running_episodes || []).filter(n => Number(n) !== Number(epNo));
    otherRunEl.innerHTML = others.map(n =>
      `<button type="button" class="pill acc" style="cursor:pointer;border:1px solid var(--accent-line)" onclick="pickEp(${pid},${n})" title="点击切回第 ${n} 集查看实时制片进度">● E${n} 制片中</button>`
    ).join("");
  }

  // 4) 仅锁定当前运行集的写操作按钮，不锁浏览与跨集编辑
  applyEpWriteLocks();
}
function startEpisodeAutoProduce(pid, epNo, pauseAfterAssets = false, pauseAfterAnimatic = false) {
  const cached = window._EP_PROG_CACHE[`${pid}:${epNo}`] || {};
  const epCost = cached.episode_cost || {};
  const pol = cached.production_policy || {};
  const tierInfo = cached.quality_tier_info || {};
  const isAnimOnly = pol.video_coverage_mode === "none_animatic";
  const estLine = epCost.estimated_cny != null
    ? `<b>预计本集费用：</b>约 <b>¥${epCost.estimated_cny}</b>（档位：${esc(tierInfo.label || cached.quality_tier || "默认")} · ${epCost.video_shots || 0} 镜真视频 + ${epCost.animatic_shots || 0} 镜 1080P 动态漫）。`
    : "";
  const title = pauseAfterAssets
    ? `启动 Gate 1：第 ${epNo} 集四资产包审核（约 5% 成本锁颜值+试音+场景+道具）？`
    : (pauseAfterAnimatic
      ? `启动 Gate 2：第 ${epNo} 集零视频费动态漫预演（¥0 视频模型费）？`
      : (isAnimOnly ? `启动第 ${epNo} 集零视频费动态漫全自动制作？` : `启动第 ${epNo} 集一键全自动制片？`));
  const desc = pauseAfterAssets
    ? "后台将先完成：AI 剧本/连续分镜 → 商业高颜值角色定妆 + 3 秒角色试音卡 → 场景定景母图 → 核心生物/道具资产图（PROP_01），然后自动暂停等你确认样貌、声线与环境，满意后再进入下一阶段。"
    : (pauseAfterAnimatic
      ? "后台将生成全集关键帧与真实角色情感配音，并合成 1080P 电影推拉微动 + 词级同步字幕 + 4 轨混音的「零视频费动态漫预演（Animatic）」，0 视频大模型消耗，审完故事节奏与声画同步后再决定是否放行视频渲染！"
      : (isAnimOnly
        ? "后台将按「零视频费动态漫档」自动完成：剧本/分镜 → 角色定妆与场景 → 1080P 关键帧 → 真实情感配音 → 电影推拉动效与 4 轨 MP4 合成（0 次视频大模型调用）。"
        : "后台将按当前所选画质流水线自动完成：剧本/分镜 → 角色定妆与试音/场景/道具 → 关键帧 → 情感配音 → 分级视频渲染 → 闭环自愈 → 词级字幕与 4 轨 MP4 交付。"));
  const okLabel = pauseAfterAssets
    ? "启动 Gate 1 四资产审核"
    : (pauseAfterAnimatic ? "启动 Gate 2 零费动态漫预演" : (isAnimOnly ? "立即合成动态漫成片" : "确认放行全自动制作"));
  const notes = [
    ...(estLine ? [estLine] : []),
    "<b>防重保护：</b>已生成的定妆照、试音卡、场景/道具图、关键帧、配音和视频会自动跳过，绝不重复扣费。",
    "<b>运行期间：</b>仅锁定本集策略与冲突写操作；你仍可自由浏览、播片、导出已有快照，或切换至其他分集继续创作。",
  ];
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
    notes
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
async function refreshEpisodeWorkspace(pid, epNo) {
  _apiCache.clear();
  if (_isUserEditingWorkspace()) {
    await loadEpisodeProgress(pid, epNo);
    toast("进度已刷新（当前有未保存编辑，下方画面暂未覆盖）");
    return;
  }
  const savedY = window.scrollY || 0;
  await viewProject(pid);
  window.scrollTo(0, savedY);
}
window.refreshEpisodeWorkspace = refreshEpisodeWorkspace;
function _fmtDurSec(sec) {
  const s = Math.max(0, Math.round(Number(sec || 0)));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}分${String(r).padStart(2, "0")}秒`;
}
let _wfTickTimer = null;
function _stopWfTicker() {
  if (_wfTickTimer) { clearInterval(_wfTickTimer); _wfTickTimer = null; }
}
function _startWfTicker() {
  _stopWfTicker();
  _wfTickTimer = setInterval(() => {
    const els = document.querySelectorAll("[data-wf-start]");
    if (!els.length) { _stopWfTicker(); return; }
    const nowSec = Date.now() / 1000;
    els.forEach(el => {
      const st = Number(el.getAttribute("data-wf-start") || 0);
      if (!st) return;
      el.textContent = _fmtDurSec(Math.max(0, Math.floor(nowSec - st)));
    });
  }, 1000);
}
async function loadEpisodeProgress(pid, epNo) {
  const box = $("#ep_progress_panel");
  if (!box) return;
  const wasPolicyOpen = Boolean(box.querySelector(".ep-policy-bar") && box.querySelector(".ep-policy-bar").open);
  try {
    const d = await api(`/api/dramas/${pid}/episodes/${epNo}/progress`);
    const cacheKey = `${pid}:${epNo}`;
    const prevFlow = window._EP_PREV_FLOW[cacheKey];
    window._EP_PROG_CACHE[cacheKey] = d;
    const ap = d.auto_produce || {};
    const wf = d.workflow || null;
    const flowState = d.flow_state || (ap.status === "running" ? "running" : (d.is_complete ? "complete" : "idle"));
    window._EP_PREV_FLOW[cacheKey] = flowState;
    const apRunning = flowState === "running";
    const pol = d.production_policy || {};
    const isAnimOnly = pol.video_coverage_mode === "none_animatic";

    if (_autoProduceTimer) { clearTimeout(_autoProduceTimer); _autoProduceTimer = null; }
    if (apRunning && CUR && String(CUR.id) === String(pid) && Number(CUR_EP) === Number(epNo)) {
      _autoProduceTimer = setTimeout(() => { _apiCache.clear(); loadEpisodeProgress(pid, epNo); }, 2500);
    } else {
      _stopWfTicker();
    }

    const stCls = s => {
      const base = s.status === "done" ? "done" : (s.status === "failed" ? "bad" : (s.status === "stale" ? "warn" : (s.status === "in_progress" ? "run" : "")));
      return s.active ? `${base || "run"} active-pulse` : base;
    };
    const stBadge = s => s.active
      ? `<span style="color:var(--accent)">● 执行中</span>`
      : ({
        done: `<span style="color:var(--ok)">✓</span>`,
        in_progress: `<span style="color:var(--accent)">进行中</span>`,
        stale: `<span style="color:var(--warn)">需重合成</span>`,
        failed: `<span style="color:var(--bad)">失败</span>`,
        pending: `<span class="muted">待完成</span>`,
      }[s.status] || "");
    const todos = d.pending_todos || [];

    // 严格按 6 态优先级渲染顶部状态横幅：running > blocked > failed > paused_gate1 > paused_gate2 > stale > complete
    const _wfHealth = (wf && wf.health_state) || (apRunning ? "active" : "idle");
    const _wfDotCls = (_wfHealth === "stall_warning" || _wfHealth === "rate_limited") ? "warn" : (_wfHealth === "waiting_upstream" ? "wait" : "");
    const _wfBarCls = (_wfHealth === "stall_warning" || _wfHealth === "rate_limited") ? "warn" : "ok";
    const _wfMetaBits = [];
    if (wf && wf.elapsed_sec != null) _wfMetaBits.push(`已耗时 <b class="mono">${_fmtDurSec(wf.elapsed_sec)}</b>`);
    if (apRunning && wf && wf.eta_sec != null && wf.eta_sec > 0) _wfMetaBits.push(`预计剩余 <b class="mono">~${_fmtDurSec(wf.eta_sec)}</b>`);
    if (wf && wf.actual_cny > 0) _wfMetaBits.push(`本次实耗 <b class="mono">¥${Number(wf.actual_cny).toFixed(2)}</b>`);
    if (apRunning && wf && wf.last_progress_sec_ago != null) _wfMetaBits.push(`${wf.last_progress_sec_ago <= 3 ? "刚刚推进" : `${wf.last_progress_sec_ago}s 前推进`}`);
    const _wfDrillBtn = (wf && wf.run_id)
      ? `<button class="btn ghost sm" style="height:24px;font-size:11px" onclick="openStandaloneModelLogs(${pid},${JSON.stringify((CUR && CUR.title) || "")},${Number(wf.run_id)})">调用日志 #${Number(wf.run_id)}</button>`
      : "";
    let apBanner = "";
    if (flowState === "running") {
      const liveText = (wf && wf.stall_warning && wf.stall_warning.message)
        ? wf.stall_warning.message
        : (wf && wf.rate_limit_sec_left > 0
          ? `供应商限流冷却中（剩余 ${wf.rate_limit_sec_left}s 后继续）`
          : (ap.message || (wf && wf.active_message) || "处理中…"));
      apBanner = `<div class="wf-pulse-bar ${_wfBarCls}">
           <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0">
             <span class="wf-dot ${_wfDotCls}"></span>
             <span><b>⚡ 后台全自动制片执行中：</b>${esc(liveText)}</span>
             ${_wfMetaBits.length ? `<span class="muted" style="font-size:var(--fs-meta)">${_wfMetaBits.join(" · ")}</span>` : ""}
           </div>
           <span style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
             ${_wfDrillBtn}
             <span class="muted" style="font-size:11px;white-space:nowrap">2.5s 自动同步</span>
           </span>
         </div>`;
    } else if (flowState === "blocked") {
      apBanner = `<div class="ep-todo-bar warn" style="margin-bottom:8px">
           <div class="ep-todo-item">
             <span style="color:var(--bad)"><b>⛔ 发版门禁已阻断交付（BLOCK）：</b>${esc(ap.error || ap.message || "存在质量门禁阻断项，请先修复后放行")}</span>
             <button class="btn sm" style="height:24px;font-size:11px" onclick="pickStage('M11 母版')">查看门禁阻断明细</button>
           </div>
         </div>`;
    } else if (flowState === "failed") {
      const failCnt = Number((wf && wf.failed_items_count) || 0);
      const retryItemsBtn = (wf && wf.run_id && failCnt > 0)
        ? `<button class="btn ghost sm" style="height:24px;font-size:11px" onclick="retryWorkflowFailedItems(${Number(wf.run_id)},${pid},${epNo})">↻ 仅重试 ${failCnt} 个失败项</button>`
        : "";
      apBanner = `<div class="ep-todo-bar warn" style="margin-bottom:8px">
           <div class="ep-todo-item">
             <span style="color:var(--bad)"><b>⚠ 上次自动制片中断：</b>${esc(ap.error || ap.message || "部分步骤执行失败")}</span>
             <span style="display:flex;gap:6px;flex-wrap:wrap">
               ${retryItemsBtn}
               <button class="btn sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)">↻ 断点续跑补齐</button>
             </span>
           </div>
         </div>`;
    } else if (flowState === "paused_gate1") {
      apBanner = `<div class="ep-todo-bar ok" style="margin-bottom:8px">
           <div class="ep-todo-item">
             <span><b>🎨 Gate 1 四资产包待确认（定妆 + 3s试音 + 场景 + 道具）：</b>${esc(ap.message || "请先确认角色颜值、3 秒试音与场景道具造型")}</span>
             <span style="display:flex;gap:6px;flex-wrap:wrap">
               <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="pickStage('M3 选角')">查看定妆与试音</button>
               ${isAnimOnly
                 ? `<button class="btn sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)">🎬 放行合成动态漫成片（¥0 视频费）</button>`
                 : `<button class="btn sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,true)">🎬 进入 Gate 2 零费动态漫预演</button>
                    <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)">⚡ 跳过预演直接出视频</button>`}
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
         </div>`;
    } else if (flowState === "paused_gate2") {
      apBanner = `<div class="ep-todo-bar ok" style="margin-bottom:8px">
           <div class="ep-todo-item">
             <span><b>🎬 Gate 2 零视频费动态漫预演待审（¥0 视频费）：</b>${esc(ap.message || "请预览故事节奏、配音与字幕同步")}</span>
             <span style="display:flex;gap:6px;flex-wrap:wrap">
               <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="generateEpisodeAnimatic(${pid},${epNo})">↻ 重新生成预演</button>
               ${isAnimOnly
                 ? `<button class="btn sm" style="height:24px;font-size:11px" onclick="jumpToComposedEpisode(${epNo})">▶ 审片与下载</button>`
                 : `<button class="btn sm" style="height:24px;font-size:11px" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)">🚀 预演满意，放行视频渲染</button>`}
             </span>
           </div>
           ${isMediaUrl(ap.animatic_url || (d.animatic && d.animatic.url))
             ? `<div style="margin-top:8px;display:flex;align-items:center;gap:12px;flex-wrap:wrap">
                 <video controls preload="metadata" src="${esc(ap.animatic_url || d.animatic.url)}" style="max-height:240px;max-width:100%;border-radius:var(--radius);border:1px solid var(--line)"></video>
                 <div class="muted" style="font-size:12px;max-width:340px">
                   <div><b>零视频费验证：</b>本预演直接使用精修关键帧 + 平滑推拉运镜 + 真实角色配音 + 词级同步字幕，<b>消耗 0 视频模型额度</b>。</div>
                   <div style="margin-top:6px">${isAnimOnly ? "当前为「零视频费动态漫档」，确认满意后即可直接下载交付。" : "确认剧情、角色声线、字幕对齐和画面构图都满意后，再点「放行视频渲染」即可大幅减少返工损耗。"}</div>
                 </div>
               </div>` : ""}
         </div>`;
    } else if (flowState === "stale") {
      apBanner = `<div class="ep-todo-bar warn" style="margin-bottom:8px">
           <div class="ep-todo-item">
             <span><b>↻ 已有更新素材，当前 MP4 为旧版：</b>无需重跑全集，直接重新合成即可同步最新镜头与配音</span>
             <button class="btn sm" style="height:24px;font-size:11px" onclick="composeEpisodeMp4(${pid},${epNo})">↻ 重新合成 MP4</button>
           </div>
         </div>`;
    }

    // 历史动态漫仅作附属回看条（绝不压死 blocked/failed 主告警）
    const histAnimBar = (flowState !== "paused_gate2" && flowState !== "complete" && d.animatic && isMediaUrl(d.animatic.url))
      ? `<details style="margin-top:8px;padding:6px 10px;border:1px solid var(--line);border-radius:var(--radius);background:var(--surface-2);font-size:12px">
           <summary style="cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:8px">
             <span>🎬 已有零视频费动态漫预演（${d.animatic.duration_sec || 0} 秒）· 点此展开回看</span>
             <span class="muted">不阻塞当前流程</span>
           </summary>
           <div style="margin-top:8px"><video controls preload="metadata" src="${esc(d.animatic.url)}" style="max-height:200px;max-width:100%;border-radius:var(--radius);border:1px solid var(--line)"></video></div>
         </details>`
      : "";

    // L2 可折叠实时执行流抽屉（展示正在进行的外部模型调用实时读秒 + 最近关键事件时间线）
    let wfDrawerHtml = "";
    if (wf && ((wf.in_flight && wf.in_flight.length) || (wf.recent_events && wf.recent_events.length))) {
      const inF = Array.isArray(wf.in_flight) ? wf.in_flight : [];
      const evs = Array.isArray(wf.recent_events) ? wf.recent_events : [];
      const drawerKey = `wf_drawer_${pid}_${epNo}`;
      const isOpen = window._WF_DRAWER_OPEN && window._WF_DRAWER_OPEN[drawerKey] != null
        ? !!window._WF_DRAWER_OPEN[drawerKey]
        : (apRunning && (inF.length > 0 || _wfHealth === "stall_warning" || _wfHealth === "rate_limited"));
      const inflightHtml = inF.length
        ? `<div class="wf-inflight">${inF.map(c => {
            const overSla = Number(c.elapsed_sec || 0) >= Number(c.soft_sla_sec || 48);
            const lbl = c.label || c.action || c.kind || "模型调用";
            return `<span class="wf-inflight-chip ${overSla ? "warn" : ""}">
              <span class="wf-dot ${overSla ? "warn" : "wait"}"></span>
              <span>${esc(lbl)}</span>
              ${c.model ? `<span class="muted mono">${esc(c.model)}</span>` : ""}
              <b class="mono" data-wf-start="${Number(c.started_at || 0)}">${_fmtDurSec(c.elapsed_sec || 0)}</b>
            </span>`;
          }).join("")}</div>`
        : "";
      const evListHtml = evs.length
        ? `<div class="wf-ev-list">${evs.slice(0, 16).map(ev => {
            const tm = ev.created_at ? _mlogFmtHms(ev.created_at) : "";
            return `<div class="wf-ev-row ${esc(ev.severity || "info")}">
              <span>${ev.stage_key ? `<span class="muted mono">[${esc(ev.stage_key)}]</span> ` : ""}${esc(ev.message || ev.event_type)}</span>
              <span class="muted mono" style="flex:none">${esc(tm)}</span>
            </div>`;
          }).join("")}</div>`
        : `<div class="muted" style="padding-top:6px;font-size:var(--fs-meta)">暂无执行事件</div>`;
      wfDrawerHtml = `<details class="wf-drawer" ${isOpen ? "open" : ""} ontoggle="window._WF_DRAWER_OPEN=window._WF_DRAWER_OPEN||{};window._WF_DRAWER_OPEN['${drawerKey}']=this.open">
          <summary>
            <span>实时执行流 · 运行 #${Number(wf.run_id)}（${inF.length ? `${inF.length} 个模型调用进行中` : `最近 ${evs.length} 条轨迹`}）</span>
            <span style="display:inline-flex;align-items:center;gap:8px">
              ${_wfMetaBits.length && !apRunning ? `<span class="muted" style="font-size:var(--fs-meta)">${_wfMetaBits.join(" · ")}</span>` : ""}
              ${!apRunning ? _wfDrillBtn : ""}
            </span>
          </summary>
          ${inflightHtml}
          ${evListHtml}
        </details>`;
    }

    let todoHtml = "";
    if (flowState === "complete") {
      todoHtml = `<div class="ep-todo-bar ok">
          <div class="ep-todo-item">
            <span><b>✓ 第 ${epNo} 集全部制作步骤已 100% 完成</b>（剧本 · 连续分镜 · 资产锚定 · 关键帧 · 台词配音 · ${isAnimOnly ? "动态漫运镜" : "画面渲染"} · 完整 MP4 成片均已就绪）</span>
            <button class="btn sm" onclick="jumpToComposedEpisode(${epNo})">▶ 审片与下载</button>
          </div>
        </div>${wfDrawerHtml}`;
    } else if (flowState === "running") {
      todoHtml = `${apBanner}${wfDrawerHtml}${todos.length ? `<div class="ep-todo-bar muted-queue">
          <div style="font-weight:600;font-size:12px">后台队列按序执行中（待完成 ${todos.length} 项 · 无需重复点击）</div>
          ${todos.map(t => `<div class="ep-todo-item"><span>• ${esc(t.text)}</span><span class="muted" style="font-size:11px">自动排队中</span></div>`).join("")}
        </div>` : ""}${histAnimBar}`;
    } else if (flowState === "paused_gate1" || flowState === "paused_gate2") {
      // 门禁待审态不暴露可绕过门禁的烧钱待办按钮
      todoHtml = `${apBanner}${wfDrawerHtml}${histAnimBar}`;
    } else if (flowState === "idle" && !d.export_ready) {
      // 全新 0 镜空项目：简洁只读引导，不再重复堆 2 个打架的「运行流水线」按钮
      todoHtml = `<div class="ep-todo-bar muted-queue">
          <div style="font-weight:600;color:var(--ink);font-size:12px">尚未启动第 ${epNo} 集制作</div>
          <div style="font-size:12px">推荐先在上方选好画质档位，然后点击 <b>🎨 Gate 1 锁资产+试音</b>（仅花约 5% 成本先审角色颜值与声线），或点击右上角 <b>▾</b> 直接一键全自动出片 / 仅生成剧本精修。</div>
        </div>${wfDrawerHtml}`;
    } else {
      todoHtml = `${apBanner}${wfDrawerHtml}${todos.length ? `<div class="ep-todo-bar warn">
          <div style="font-weight:600;color:var(--ink);font-size:12px">待完成事项（${todos.length} 项）</div>
          ${todos.map(t => `<div class="ep-todo-item">
            <span>• ${esc(t.text)}</span>
            <button class="btn ghost sm" style="height:24px;font-size:11px" onclick="runProgressAction(${pid},${epNo},'${esc(t.stage || "M5 摄影")}','${esc(t.trigger || "")}')">${esc(t.action || "去处理")}</button>
          </div>`).join("")}
        </div>` : ""}${histAnimBar}`;
    }
    const curAudioMode = d.audio_mode || "first_frame_native";
    const curQualityTier = d.quality_tier || "commercial_hybrid";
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
    const tierShortMap = {
      commercial_hybrid: "🔥 商业混动",
      hd_flagship: "⚡ 全高清 1080P",
      standard_draft: "💰 经济全动态",
      animatic_preview: "🎬 零视频费动态漫",
    };
    const audioLocked = pol.video_coverage_mode === "hybrid_hero" || pol.video_coverage_mode === "none_animatic";
    const audioShortMap = {
      first_frame_native: "原生音画",
      first_frame_tts: "独立角色配音",
      tts_r2v: "统一角色配音",
    };
    const tierBadgeHtml = `<span class="pill" style="font-size:11px">${esc(tierShortMap[curQualityTier] || curQualityTier)}</span>`;
    const audioBadgeHtml = `<span class="pill" style="font-size:11px">${esc(audioLocked ? "统一角色配音" : (audioShortMap[curAudioMode] || curAudioMode))}</span>`;
    const imgBadgeHtml = `<span class="pill ${hasFlagshipImg ? "ok" : "gold"}" style="font-size:11px" title="当前生效生图路由：${esc(activeImgModel)}${(activeImg.fallbacks || []).length ? " → 降级：" + esc(activeImg.fallbacks.join(" → ")) : ""}">生图：${esc(activeImgModel)}</span>${!hasFlagshipImg ? ` <a href="javascript:void(0)" onclick="event.stopPropagation();go('models')" style="font-size:11px;color:var(--accent);text-decoration:underline">去配 Gemini/Seedream</a>` : ""}`;
    const overrideBadgeHtml = d.has_policy_overrides ? `<span class="pill acc" style="font-size:11px">已自定义</span>` : "";
    const funnelBadgeHtml = epCost.funnel_boost_applied ? `<span class="pill gold" style="font-size:11px">🔥 前3集加码</span>` : "";
    const lockAttr = apRunning ? 'disabled title="后台自动制片运行中已锁定策略，安全停止后可修改"' : "";
    const costBreakdown = isAnimOnly
      ? `${epCost.animatic_shots || 0} 镜 1080P 动态漫 · ¥0 视频费`
      : `${epCost.video_shots || 0} 镜真视频 ${resVal} + ${epCost.animatic_shots || 0} 镜 1080P 动态漫`;
    const policySummary = epCost.estimated_cny != null
      ? `本集预估 <b>¥${epCost.estimated_cny}</b>（${costBreakdown}）${totalEps > 1 && seaCost.season_total_cny != null ? ` · 全季 ${totalEps} 集约 <b>¥${seaCost.season_total_cny}</b>` : ""}`
      : "";
    const policyConfigBar = `
      <details class="ep-policy-bar" ${wasPolicyOpen ? "open" : ""}>
        <summary>
          <span style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap">⚙️ 制片策略 ${tierBadgeHtml} ${audioBadgeHtml} ${imgBadgeHtml} ${overrideBadgeHtml} ${funnelBadgeHtml} ${apRunning ? `<span class="pill">运行中已锁定</span>` : ""}</span>
          <span class="muted" style="display:inline-flex;align-items:center;gap:8px"><span>${policySummary}</span><span style="color:var(--accent);font-size:11px">${apRunning ? "查看 ▾" : "调整 ▾"}</span></span>
        </summary>
        <div class="ep-policy-grid">
          <label>画质档位
            <select style="max-width:270px" ${apRunning ? 'disabled title="后台自动制片运行中已锁定画质档位，安全停止后可修改"' : 'title="选择本剧画质与成本控制档位（默认商业混动）"'} onchange="setProjectQualityTier(${pid}, this.value, ${epNo})">
              ${qualityTierOpts.map(([k, lbl]) => `<option value="${k}" ${curQualityTier === k ? "selected" : ""}>${esc(lbl)}</option>`).join("")}
            </select>
          </label>
          <label>音画模式
            ${audioLocked
              ? `<select style="max-width:220px;opacity:.85" disabled title="商业混动/动态漫档强制统一单声源（tts_r2v），避免同一角色换声优；切全高清档可自由切换"><option selected>统一角色配音（混动锁单声源）</option></select>`
              : `<select style="max-width:220px" ${apRunning ? 'disabled title="后台自动制片运行中已锁定音频模式，安全停止后可修改"' : 'title="选择本剧视频与音频主权模式"'} onchange="setProjectAudioMode(${pid}, this.value, ${epNo})">${audioModeOpts.map(([k, lbl]) => `<option value="${k}" ${curAudioMode === k ? "selected" : ""}>${esc(lbl)}</option>`).join("")}</select>`}
          </label>
          <label>真视频占比
            <select ${lockAttr} onchange="setProjectQualityTier(${pid}, '${esc(curQualityTier)}', ${epNo}, {video_coverage_mode: this.value==='1'?'all_shots':(this.value==='0'?'none_animatic':'hybrid_hero'), hybrid_video_ratio: Number(this.value)})">
              <option value="0" ${pol.video_coverage_mode==="none_animatic"?"selected":""}>0%（纯 1080P 动态漫）</option>
              <option value="0.2" ${pol.video_coverage_mode==="hybrid_hero" && ratioVal==="0.2"?"selected":""}>20% 极省混动（约 ${est20} 镜）</option>
              <option value="0.3" ${pol.video_coverage_mode==="hybrid_hero" && (ratioVal==="0.3" || !["0.2","0.5"].includes(ratioVal))?"selected":""}>30% 商业混动（推荐·约 ${est30} 镜）</option>
              <option value="0.5" ${pol.video_coverage_mode==="hybrid_hero" && ratioVal==="0.5"?"selected":""}>50% 强动感混动（约 ${est50} 镜）</option>
              <option value="1" ${pol.video_coverage_mode==="all_shots"?"selected":""}>100% 全镜头真视频（共 ${estShots} 镜）</option>
            </select>
          </label>
          ${!isAnimOnly ? `<label>云端视频分辨率
            <select ${lockAttr} onchange="setProjectQualityTier(${pid}, '${esc(curQualityTier)}', ${epNo}, {video_gen_resolution: this.value})">
              <option value="720P" ${resVal==="720P"?"selected":""}>720P 生成 → 1080P 锐化超分（省 60%）</option>
              <option value="1080P" ${resVal==="1080P"?"selected":""}>原生 1080P 直出（高预算顶流）</option>
            </select>
          </label>` : ""}
          <label>长季漏斗
            <select ${apRunning ? lockAttr : (totalEps < 4 ? 'title="仅在总集数 ≥ 4 集时生效"' : "")} onchange="setProjectQualityTier(${pid}, '${esc(curQualityTier)}', ${epNo}, {season_funnel_mode: this.value})">
              <option value="uniform" ${funnelVal==="uniform"?"selected":""}>全季统一策略</option>
              <option value="hook_first_3" ${funnelVal==="hook_first_3"?"selected":""} ${totalEps < 4 ? "disabled" : ""}>前 3 集 50% 真视频冲完播，第 4 集起商业混动${totalEps < 4 ? "（需 ≥4 集）" : ""}</option>
            </select>
          </label>
          ${d.has_policy_overrides && !apRunning ? `<button type="button" class="btn ghost sm" onclick="setProjectQualityTier(${pid}, '${esc(curQualityTier)}', ${epNo})">恢复档位默认</button>` : ""}
        </div>
      </details>`;
    const pillTextMap = {
      running: `${d.overall_pct}% · 后台制片中`,
      paused_gate1: `${d.overall_pct}% · Gate 1 待确认`,
      paused_gate2: `${d.overall_pct}% · Gate 2 待审`,
      blocked: `${d.overall_pct}% · 门禁阻断`,
      failed: `${d.overall_pct}% · 中断待续跑`,
      stale: `${d.overall_pct}% · 需重新合成`,
      complete: `100% · 已全部完工`,
      idle: `${d.overall_pct}% · 剩 ${todos.length} 项待办`,
    };
    const pillCls = flowState === "complete" ? "ok" : (flowState === "blocked" || flowState === "failed" ? "bad" : (flowState === "running" || d.overall_pct > 0 ? "acc" : ""));
    // 卡片头部操作区：单行不折行，合并刷新与同步画面，消除与下方横幅/顶栏的重复按钮
    const refreshBtnHtml = `<button class="btn ghost sm" onclick="refreshEpisodeWorkspace(${pid},${epNo})" title="同步最新进度与当前页面素材（不覆盖未保存编辑）">↻ 刷新</button>`;
    const cardActionsHtml = flowState === "running"
      ? `${refreshBtnHtml}
         <button class="btn ghost sm" style="color:var(--bad)" onclick="cancelEpisodeAutoProduce(${pid},${epNo})">■ 安全停止</button>`
      : (flowState === "complete" || flowState === "paused_gate1" || flowState === "paused_gate2" || flowState === "blocked" || flowState === "stale"
        ? refreshBtnHtml
        : `${refreshBtnHtml}
           <button class="btn ${!d.assets_locked ? "" : "ghost "}sm" onclick="startEpisodeAutoProduce(${pid},${epNo},true,false)" title="Gate 1：仅花约 5% 成本先锁定角色定妆+3秒试音+场景+道具">🎨 Gate 1 锁资产</button>
           ${!isAnimOnly ? `<button class="btn ${d.assets_locked && !(d.animatic && isMediaUrl(d.animatic.url)) ? "" : "ghost "}sm" onclick="startEpisodeAutoProduce(${pid},${epNo},false,true)" title="Gate 2：零视频费合成 1080P 关键帧推拉+真实配音+字级字幕动态漫预演">🎬 Gate 2 预演</button>` : ""}
           <button class="btn ${d.assets_locked && (isAnimOnly || (d.animatic && isMediaUrl(d.animatic.url))) ? "" : "ghost "}sm" onclick="startEpisodeAutoProduce(${pid},${epNo},false,false)" title="跳过门禁暂停，按当前画质档位后台全自动跑完本集">${isAnimOnly ? "⚡ 合成动态漫" : "⚡ 一键制作"}</button>`);
    box.innerHTML = `
      <div class="ep-prog-head">
        <div class="ep-prog-title">
          <b>第 ${epNo} 集完成进度</b>
          <span class="pill ${pillCls}">${pillTextMap[flowState] || `${d.overall_pct}%`}</span>
        </div>
        <div class="ep-prog-actions">${cardActionsHtml}</div>
      </div>
      ${policyConfigBar}
      <div class="ep-prog-bar"><i class="${d.is_complete ? "done" : ""}" style="width:${Math.min(100, d.overall_pct || 0)}%"></i></div>
      <div class="ep-prog-steps">
        ${(d.steps || []).map(s => {
          const durTxt = s.duration_ms && s.duration_ms >= 1000 ? ` · ${_fmtDurSec(s.duration_ms / 1000)}` : "";
          const pctVal = Math.max(0, Math.min(100, Number(s.pct || 0)));
          return `<button type="button" class="ep-step ${stCls(s)}" onclick="pickStage('${esc(s.stage || "M5 摄影")}')" title="${esc(s.detail || "")}">
          <div class="ep-step-top"><span>${esc(s.label)}</span>${stBadge(s)}</div>
          <div class="ep-step-det">${esc(s.detail || "")}${durTxt ? `<span class="mono">${esc(durTxt)}</span>` : ""}</div>
          <div class="ep-step-mini"><i style="width:${pctVal}%"></i></div>
        </button>`;
        }).join("")}
      </div>
      ${todoHtml}`;
    if (apRunning && wf && wf.in_flight && wf.in_flight.length) {
      _startWfTicker();
    } else {
      _stopWfTicker();
    }

    // 同步全页顶栏、摘要条、跨集运行角标与当前集写锁
    syncWorkspaceFlowState(pid, epNo, d);

    // 运行态结束自动无感刷新下方素材（防冲稿：正在编辑/开弹窗时不强制重绘）
    if (prevFlow === "running" && flowState !== "running" && CUR && String(CUR.id) === String(pid) && Number(CUR_EP) === Number(epNo)) {
      if (_isUserEditingWorkspace()) {
        toast(`第 ${epNo} 集后台制片已更新（${pillTextMap[flowState] || flowState}），请保存当前编辑后点「↻ 刷新」`);
      } else {
        const savedY = window.scrollY || 0;
        _apiCache.clear();
        viewProject(pid).then(() => { window.scrollTo(0, savedY); }).catch(() => {});
      }
    }
  } catch (e) {
    box.innerHTML = `<div class="muted" style="font-size:var(--fs-sm)">本集进度加载波动：${esc(e.message)}（8 秒后自动重试…）</div>`;
    if (_autoProduceTimer) { clearTimeout(_autoProduceTimer); _autoProduceTimer = null; }
    if (CUR && String(CUR.id) === String(pid) && Number(CUR_EP) === Number(epNo)) {
      _autoProduceTimer = setTimeout(() => { _apiCache.clear(); loadEpisodeProgress(pid, epNo); }, 8000);
    }
  }
}
async function retryWorkflowFailedItems(runId, pid, epNo) {
  try {
    toast(`正在精准重试运行 #${runId} 的失败项（已完成资产 0 重复付费）…`);
    const r = await api(`/api/runs/${runId}/retry-failed`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ resume_pipeline: true }),
    });
    toast(`精准重试完成：成功 ${r.succeeded || 0}/${r.retried || 0}${r.resumed ? "，已自动续跑后续步骤" : ""}`);
    _apiCache.clear();
    loadEpisodeProgress(pid, epNo);
  } catch (e) { toast("精准重试失败：" + e.message); }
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
  applyEpWriteLocks();
}
async function _renderStageDetail(st) {
  const el = $("#stagedetail"); if (!el) return;
  if (!st) { el.innerHTML = `<div class="detail empty">${ico("play")}<div>该阶段尚无运行结果</div><div class="muted" style="font-size:var(--fs-sm);margin-top:4px">点击右上角启动制作，或在「设置与工具」中运行 19 项交付体检</div></div>`; return; }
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
    ? `<div class="muted" style="padding:12px 0">该模块尚未运行体检（当前进度 0%）。可在右上角「设置与工具 → 19 项影视交付体检」运行并产出本模块数据。</div>`
    : stageBody(st.stage, art);
  el.innerHTML = `<div class="detail">${head}${emptyNote}${viol}</div>`;
  // 交付阶段 → 版本历史（真实 Run 记录）
  if (/交付/.test(st.stage)) return renderVersions();
}

