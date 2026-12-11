// AADO Media & Storyboard: M5 gallery/player, M4 storyboard grid & shot director drawer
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

  const _smM5 = (CUR && CUR.source_meta) || {};
  const _rawCompEp = (_smM5.composed_episodes || {})[String(CUR_EP)] || null;
  const _rawAnimEp = (_smM5.animatic_episodes || {})[String(CUR_EP)] || null;
  const composedEp = (_rawCompEp && isMediaUrl(_rawCompEp.url))
    ? _rawCompEp
    : ((_rawAnimEp && isMediaUrl(_rawAnimEp.url)) ? _rawAnimEp : null);
  const isAnimaticComposed = Boolean(composedEp && composedEp === _rawAnimEp);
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
            <b style="display:inline-flex;align-items:center;gap:6px;font-size:var(--fs-h2)">${ico("film")} 第 ${CUR_EP} 集完整合成成片 <span class="pill ok" style="font-size:11px;font-weight:500">${isAnimaticComposed ? "1080P 动态漫成片" : "MP4 成片"} · ${composedEp.clips}/${composedEp.total_shots} 镜</span></b>
            <div class="muted" style="font-size:var(--fs-meta);margin-top:3px">
              时长 ${compDurLabel} · ${compW}×${compH} @ ${composedEp.fps || 24}fps · ${((composedEp.size_bytes || 0) / 1048576).toFixed(1)} MB · 已混入 ${composedEp.voice_clips || 0} 条配音 &amp; 烧录 ${composedEp.subtitle_clips || 0} 句中文字幕 · 合成于 ${esc(composedEp.composed_at || "")}
            </div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            ${isVerticalEp ? `<button class="btn ghost sm" id="ep_safezone_btn" onclick="togglePhoneSafeZone()">📱 手机安全区遮罩</button>` : ""}
            <a class="btn sm" href="${esc(composedEp.url)}" download="drama-${CUR.id}-ep${String(CUR_EP).padStart(2, "0")}.mp4">⬇ 下载第 ${CUR_EP} 集完整 MP4</a>
            <a class="btn ghost sm" href="${esc(composedEp.url)}" target="_blank">↗ 全屏新窗口播放</a>
            <button class="btn ghost sm" id="ep_recompose_btn" onclick="${isAnimaticComposed ? `generateEpisodeAnimatic(${CUR.id},${CUR_EP})` : "composeEpisodeMp4()"}">↻ 重新合成</button>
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
          <button class="btn sm" data-ep-write-lock="1" onclick="startEpisodeAutoProduce(${CUR.id},${CUR_EP},true,false)">${ico("play")} 启动第 ${CUR_EP} 集制作</button>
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
        <button class="btn" data-ep-write-lock="1" onclick="runDirectorStoryboard()">${ico("sparkle")} AI 导演连续分镜（推荐）</button>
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
          <button class="btn ghost sm" data-ep-write-lock="1" onclick="runDirectorStoryboard()">🎬 AI 导演重排连续分镜</button>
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
        <a class="btn ghost sm" href="/api/dramas/${CUR.id}/production-kit.zip?episode=${CUR_EP}" target="_blank">📦 导出剪映草稿+4轨分轨</a>
        <button class="btn sm" data-ep-write-lock="1" onclick="sbBatch()">${ico("sparkle")} 批量生成所选</button>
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

/* 镜头详情弹窗：Wave 2 导演连续翻页精修抽屉（上一镜/下一镜连续翻页 + 模式切换 + 关键帧抽卡 + 图生视频 + 配音） */
async function sbOpen(shotId, shotNo) {
  closeModal();
  const shots = await api("/api/dramas/" + CUR.id + "/shots?episode=" + CUR_EP);
  SB_SHOTS = Array.isArray(shots) ? shots : [];
  const curIdx = SB_SHOTS.findIndex(x => String(x.id) === String(shotId));
  const sh = curIdx >= 0 ? SB_SHOTS[curIdx] : null;
  if (!sh) return;
  const prevSh = curIdx > 0 ? SB_SHOTS[curIdx - 1] : null;
  const nextSh = (curIdx >= 0 && curIdx < SB_SHOTS.length - 1) ? SB_SHOTS[curIdx + 1] : null;
  const cands = await api("/api/shots/" + shotId + "/candidates");
  const cont = sh.continuity || {};
  const curPin = cont.pin_render_mode || "";
  const curPlanMode = cont.planned_render_mode || cont.render_mode || sh.planned_render_mode || "i2v";
  const vUrl = cont.video_url || "";
  const vIsUrl = isMediaUrl(vUrl);
  const vSt = cont.video_status || "未生成";
  const aUrl = cont.voice_url || "";
  const aIsUrl = isMediaUrl(aUrl);
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "sbmodal";
  modal.innerHTML = `<div class="box" style="max-width:820px">
    <div class="mhead" style="gap:8px;flex-wrap:wrap">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <h2>导演精修抽屉 · 镜 ${sh.shot_no} / ${SB_SHOTS.length} · 场 ${sh.scene_no}</h2>
        <span class="pill ${curPlanMode === "animatic_hybrid" ? "acc" : "gold"}" style="font-size:var(--fs-micro)">${curPlanMode === "animatic_hybrid" ? "2.5D 动态漫" : "真视频 I2V"}${curPin ? " · 已钉选" : ""}</span>
      </div>
      <div style="display:flex;gap:6px;align-items:center">
        <button class="btn ghost sm" ${prevSh ? `onclick="sbOpen('${prevSh.id}', ${prevSh.shot_no})"` : "disabled"}>← 上一镜</button>
        <button class="btn ghost sm" ${nextSh ? `onclick="sbOpen('${nextSh.id}', ${nextSh.shot_no})"` : "disabled"}>下一镜 →</button>
        <button class="btn ghost sm" onclick="closeModal()">关闭</button>
      </div>
    </div>
    <div class="mbody">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 12px;margin-bottom:12px;border:1px solid var(--line);border-radius:var(--radius);background:var(--surface-2)">
        <span class="muted" style="font-size:var(--fs-sm)">商业混动单镜渲染模式：${cont.mouth_hidden_planned ? "<b>已启用藏嘴构图锁</b>" : "按策略自动分配"}</span>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <button class="btn ${curPin === "i2v" ? "" : "ghost"} sm" onclick="pinShotModeFromDrawer('${shotId}','i2v',${sh.shot_no})">⚡ 锁定真视频</button>
          <button class="btn ${curPin === "animatic_hybrid" ? "" : "ghost"} sm" onclick="pinShotModeFromDrawer('${shotId}','animatic_hybrid',${sh.shot_no})">🎬 锁定2.5D动态漫</button>
          ${curPin ? `<button class="btn ghost sm" onclick="pinShotModeFromDrawer('${shotId}','auto',${sh.shot_no})">恢复自动</button>` : ""}
        </div>
      </div>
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
async function pinShotModeFromDrawer(shotId, mode, shotNo) {
  try {
    await api(`/api/shots/${shotId}/render-mode`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ render_mode: mode }),
    });
    toast(mode === "auto" ? "已恢复混动自动分配" : (mode === "i2v" ? "已钉选为真视频 I2V" : "已钉选为 2.5D 动态漫"), "ok");
    await sbOpen(shotId, shotNo);
    refreshShotView();
  } catch (e) { toast("切换渲染模式失败：" + (e.message || e), "bad"); }
}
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

