/* HID 内容制作任务：真实 queued/running/done/failed 阶段、耗时、历史与实况导出。 */
(function () {
  "use strict";
  if (window.__HID_PRODUCTION__) return;
  window.__HID_PRODUCTION__ = "1";

  var BASE = location.protocol + "//" + location.hostname + ":8788";
  var EXT = BASE + "/production-ext";
  var MEDIA = BASE + "/media-ext";
  var jobs = [];
  var loading = false;
  var lastLoad = 0;
  var handled = {};
  var videoConfig = { enabled: false, remote_base_url: "https://ark.cn-beijing.volces.com/api/v3" };
  var kindNames = { copy: "AI 文案", image: "AI 生图", motion: "本地 GIF / MP4", ai_video: "AI 语义图生视频", image_edit: "资料库图片 AI 二创", text_motion: "文字 → 图片 → 本地动态", motion_photo: "小红书实况导出" };
  var buttonKinds = { stGenCopyBtn: "copy", stGenImgBtn: "image", stMakeMotionBtn: "motion" };

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function notify(message) {
    if (typeof window.toast === "function") window.toast(message);
    else console.info("[内容制作]", message);
  }
  async function api(path, options) {
    var res = await fetch(EXT + path, Object.assign({
      credentials: "include", headers: { "Content-Type": "application/json" }
    }, options || {}));
    var text = await res.text(); var data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { detail: text }; }
    if (!res.ok) throw new Error(data.detail || ("制作服务 HTTP " + res.status));
    return data;
  }
  async function mediaApi(path, options) {
    var res = await fetch(MEDIA + path, Object.assign({
      credentials: "include", headers: { "Content-Type": "application/json" }
    }, options || {}));
    var data = await res.json().catch(function () { return {}; });
    if (!res.ok) throw new Error(data.detail || ("素材服务 HTTP " + res.status));
    return data;
  }
  function token() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") return window.crypto.randomUUID();
    return "job-" + Date.now() + "-" + Math.random().toString(16).slice(2);
  }
  function fmtTime(value) {
    if (!value) return "—";
    var date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false });
  }
  function duration(job) {
    var ms = Number(job.duration_ms || 0);
    if (ms < 1000) return (ms / 1000).toFixed(1) + " 秒";
    return (ms / 1000).toFixed(ms >= 10000 ? 0 : 1) + " 秒";
  }
  function stageText(job) {
    if (job.status === "queued") return "已排队，等待执行";
    if (job.status === "done") return "已完成";
    if (job.status === "failed") return "失败";
    if (job.status === "unknown") return "结果不明，请先核对素材库";
    if (job.stage === "composing") return "正在转换 MP4 并封装实况";
    if (job.stage === "submitting_remote") return "正在向 Ark 创建真实视频任务";
    if (job.stage === "waiting_remote") return "Ark 已受理，正在等待语义视频生成" + (job.remote_task_id ? " · 远程任务 " + job.remote_task_id.slice(0, 12) : "");
    if (job.stage === "downloading") return "远端已生成，正在下载、校验并入库";
    if (job.stage === "generating_image") return "正在完成串联任务的 AI 文生图步骤";
    if (job.stage === "composing_motion") return "AI 图片已入库，正在用 FFmpeg 合成本地动态";
    if (job.kind === "ai_video") return "正在处理真实 AI 图生视频任务";
    if (job.kind === "image_edit") return "正在使用独立模型进行资料库图片二创";
    if (job.kind === "copy") return "正在调用 AI 文案接口";
    if (job.kind === "image") return "正在调用 AI 生图并等待入库";
    if (job.kind === "motion") return "主程序正在合成 GIF / MP4";
    return "正在处理";
  }
  function summary(job) {
    var p = job.payload || {};
    if (job.kind === "copy") return (p.platform === "xhs" ? "小红书" : "抖音") + " · " + (p.topic || "");
    if (job.kind === "image") return p.prompt || "";
    if (job.kind === "motion") return "来源 " + (p.material_ids || []).map(function (id) { return "#" + id; }).join("、") + " · " + String(p.output_format || "gif").toUpperCase() + " · " + (p.duration_sec || 3) + " 秒";
    if (job.kind === "ai_video") return "首帧 #" + p.material_id + " · " + p.duration + " 秒 · " + p.ratio + " · " + p.prompt;
    if (job.kind === "image_edit") return "原图 #" + p.material_id + " · 原图不覆盖 · " + p.prompt;
    if (job.kind === "text_motion") return "文生图 → 本地 " + String(p.output_format || "gif").toUpperCase() + " · " + p.prompt;
    return "封面 #" + p.cover_material_id + " · 动态 #" + p.motion_material_id;
  }
  function resultMarkup(job) {
    var result = job.result || {};
    if (job.status === "failed" || job.status === "unknown") return '<div class="hp-error">' + esc(job.error || "请核对后重试") + "</div>";
    if (job.status !== "done") return "";
    if (["image", "motion", "ai_video", "image_edit", "text_motion"].includes(job.kind) && result.material_id) return '<div class="hp-result">已入库：素材 #' + esc(result.material_id) + (result.image_material_id ? " · 中间静态图 #" + esc(result.image_material_id) : "") + (result.source_material_id ? " · 来源原图 #" + esc(result.source_material_id) + "（未覆盖）" : "") + " · 可刷新素材库下载</div>";
    if (job.kind === "copy") return '<div class="hp-result">标题、正文和关键词已生成</div>';
    if (job.kind === "motion_photo" && job.download_url) return '<a class="btn small" href="' + EXT + "/jobs/" + esc(job.job_id) + '/download" download>下载小红书实况 JPG</a><div class="hp-result">' + esc(result.note || "仅导出，未发布") + "</div>";
    return "";
  }
  function jobMarkup(job) {
    return `<article class="hp-job" data-status="${esc(job.status)}">
      <div class="hp-job-head"><b>${esc(kindNames[job.kind] || job.kind)}</b><span class="hp-chip">${esc(job.status)}</span><code>#${esc(job.job_id.slice(0, 8))}</code><time>${esc(fmtTime(job.created_at))}</time></div>
      <div class="hp-summary">${esc(summary(job))}</div>
      <div class="hp-stage"><span class="hp-spinner" aria-hidden="true"></span>${esc(stageText(job))} · 用时 ${esc(duration(job))}</div>
      ${resultMarkup(job)}
    </article>`;
  }
  function studioVisible() {
    var root = document.getElementById("page-studio");
    return root && !root.classList.contains("hidden") && document.getElementById("stGenImgBtn");
  }
  function materialsVisible() {
    var root = document.getElementById("page-materials");
    return root && !root.classList.contains("hidden") && root.querySelector('[data-hm="root"]');
  }
  function renderStudio() {
    var panel = document.querySelector('[data-hp="studio-panel"]');
    if (!panel) return;
    var active = jobs.filter(function (job) { return job.kind !== "motion_photo" && (job.status === "queued" || job.status === "running"); });
    var rows = jobs.filter(function (job) { return job.kind !== "motion_photo"; }).slice(0, 8);
    panel.innerHTML = `<div class="hp-title"><div><h2>制作记录</h2><p>真实阶段与耗时，不显示假百分比；生成入库不等于推相册，更不等于发布。</p></div><button type="button" class="btn secondary small" data-hp="refresh">刷新记录</button></div>
      <div class="hp-note">当前能力：AI 文案 / AI 生图 / 本地运镜 GIF 与 MP4${videoConfig.enabled ? " / 已启用真实 AI 语义图生视频" : " / AI 图生视频待配置"}。</div>
      <div class="hp-list">${rows.map(jobMarkup).join("") || '<div class="hp-empty">还没有制作记录。点击上方 AI 文案、生图或本地合成后，这里会显示过程。</div>'}</div>`;
    Object.keys(buttonKinds).forEach(function (id) {
      var button = document.getElementById(id);
      if (!button) return;
      var busy = active.some(function (job) { return job.kind === buttonKinds[id]; });
      if (!button.dataset.hpLabel) button.dataset.hpLabel = button.textContent;
      button.disabled = busy;
      button.textContent = busy ? "制作中，见下方记录" : button.dataset.hpLabel;
      button.title = busy ? "同类型任务完成前防重复提交" : "";
    });
  }
  function renderVideoState() {
    var panel = document.querySelector('[data-hp="video-panel"]');
    if (!panel) return;
    var active = jobs.some(function (job) { return job.kind === "ai_video" && (job.status === "queued" || job.status === "running"); });
    var status = panel.querySelector('[data-hp="video-status"]');
    status.textContent = videoConfig.enabled ? "已配置并启用 · 真实生成可能扣费" : "未启用 · 不会调用远程接口";
    status.className = videoConfig.enabled ? "hp-video-status on" : "hp-video-status";
    var start = panel.querySelector('[data-hp="start-ai-video"]');
    start.disabled = !videoConfig.enabled || active;
    start.textContent = active ? "AI 视频制作中" : "开始 AI 语义图生视频";
  }
  async function loadVideoPanel() {
    var panel = document.querySelector('[data-hp="video-panel"]');
    if (!panel) return;
    try {
      var results = await Promise.all([api("/video-config"), mediaApi("/materials")]);
      videoConfig = results[0].config || {};
      panel.querySelector('[data-hp-video="base"]').value = videoConfig.remote_base_url || "https://ark.cn-beijing.volces.com/api/v3";
      panel.querySelector('[data-hp-video="model"]').value = videoConfig.remote_model || "";
      panel.querySelector('[data-hp-video="enabled"]').checked = !!videoConfig.enabled;
      panel.querySelector('[data-hp-video="key"]').placeholder = videoConfig.has_key ? "密钥已加密保存，留空不修改" : "填写 Ark API Key";
      var images = (results[1].items || []).filter(function (item) { return item.group === "social" && item.kind === "image"; });
      panel.querySelector('[data-hp-video="source"]').innerHTML = images.map(function (item) {
        return '<option value="' + item.id + '">#' + item.id + " " + esc(item.title || "首帧图片") + "</option>";
      }).join("") || '<option value="">抖红素材库暂无静态图</option>';
      renderVideoState();
    } catch (error) {
      panel.querySelector('[data-hp="video-status"]').textContent = "视频配置读取失败：" + error.message;
    }
  }
  function ensureVideo() {
    if (!studioVisible() || document.querySelector('[data-hp="video-panel"]')) return;
    var root = document.getElementById("page-studio");
    var layout = root.querySelector(".layout");
    if (!layout) return;
    var panel = document.createElement("section");
    panel.className = "panel hp-panel hp-video-panel";
    panel.setAttribute("data-hp", "video-panel");
    panel.innerHTML = `<div class="hp-title"><div><h2>AI 语义图生视频（Ark / Seedance）</h2><p>模型负责理解运动描述并生成新画面；FFmpeg 只负责下载后的解码校验和格式处理。</p></div><span data-hp="video-status" class="hp-video-status">正在读取配置</span></div>
      <details class="hp-video-config"><summary>视频模型接口配置</summary><div class="hp-video-grid">
      <label>Ark Base URL<input data-hp-video="base" value="https://ark.cn-beijing.volces.com/api/v3"></label>
      <label>视频模型 ID<input data-hp-video="model" placeholder="填写已开通的视频模型 ID"></label>
      <label>API Key<input data-hp-video="key" type="password" autocomplete="off"></label>
      <label class="hp-video-enable"><input data-hp-video="enabled" type="checkbox"> 启用真实付费生成</label>
      </div><div class="actions"><button type="button" class="btn secondary small" data-hp="save-video-config">保存视频接口配置</button></div></details>
      <div class="hp-video-grid hp-video-create"><label>首帧图片<select data-hp-video="source"></select></label>
      <label>时长（秒）<input data-hp-video="duration" type="number" min="2" max="15" step="1" value="5"></label>
      <label>画面比例<select data-hp-video="ratio"><option value="adaptive">自适应</option><option value="9:16">9:16 竖屏</option><option value="16:9">16:9 横屏</option><option value="1:1">1:1 方形</option></select></label>
      <label class="hp-video-prompt">运动与画面描述<textarea data-hp-video="prompt" placeholder="例如：镜头缓慢推进，人物自然眨眼，头发轻动，保持主体不变形"></textarea></label>
      <label class="hp-video-enable"><input data-hp-video="watermark" type="checkbox" checked> AI 生成水印</label>
      <label class="hp-video-enable"><input data-hp-video="audio" type="checkbox"> 生成音频</label></div>
      <div class="actions"><button type="button" class="btn" data-hp="start-ai-video">开始 AI 语义图生视频</button></div>
      <p class="hp-note">每次点击真实生成都需要再次确认费用。创建结果不明时不会自动重试；生成成功只代表素材入库，不代表发布。</p>`;
    layout.before(panel);
    loadVideoPanel();
  }
  async function saveVideoSettings() {
    var panel = document.querySelector('[data-hp="video-panel"]');
    if (!panel) return;
    var enabled = panel.querySelector('[data-hp-video="enabled"]').checked;
    if (enabled && !window.confirm("启用后，点击真实生成可能产生 Ark 视频模型费用。确认保存为启用状态？")) return;
    try {
      var data = await api("/video-config", { method: "PUT", body: JSON.stringify({
        remote_base_url: panel.querySelector('[data-hp-video="base"]').value,
        remote_model: panel.querySelector('[data-hp-video="model"]').value,
        remote_api_key: panel.querySelector('[data-hp-video="key"]').value,
        enabled: enabled
      }) });
      videoConfig = data.config || {};
      panel.querySelector('[data-hp-video="key"]').value = "";
      notify("视频接口配置已保存" + (videoConfig.enabled ? "，真实生成已启用" : "，当前仍禁用"));
      await loadVideoPanel();
    } catch (error) { notify(error.message); }
  }
  function startAiVideo() {
    var panel = document.querySelector('[data-hp="video-panel"]');
    if (!panel || !videoConfig.enabled) return;
    var payload = {
      material_id: Number(panel.querySelector('[data-hp-video="source"]').value),
      prompt: panel.querySelector('[data-hp-video="prompt"]').value.trim(),
      duration: Number(panel.querySelector('[data-hp-video="duration"]').value),
      ratio: panel.querySelector('[data-hp-video="ratio"]').value,
      watermark: panel.querySelector('[data-hp-video="watermark"]').checked,
      generate_audio: panel.querySelector('[data-hp-video="audio"]').checked,
      confirm_paid: "确认付费生成"
    };
    if (!payload.material_id || !payload.prompt) { notify("请选择首帧图片并填写运动描述"); return; }
    if (!window.confirm("这次真实 AI 图生视频可能扣费。确认创建一次任务？系统不会因结果不明自动重试。")) return;
    submit("ai_video", payload);
  }

  function ensureStudio() {
    if (!studioVisible() || document.querySelector('[data-hp="studio-panel"]')) return;
    var root = document.getElementById("page-studio");
    var layout = root.querySelector(".layout");
    if (!layout) return;
    var panel = document.createElement("section");
    panel.className = "panel hp-panel";
    panel.setAttribute("data-hp", "studio-panel");
    layout.before(panel);
    renderStudio();
    loadJobs(false);
  }

  function liveModal() { return document.querySelector('[data-hp="live-modal"]'); }
  function ensureLiveExport() {
    if (!materialsVisible()) return;
    var toolbar = document.querySelector('#page-materials .hm-toolbar');
    if (toolbar && !toolbar.querySelector('[data-hp="open-live"]')) {
      var button = document.createElement("button");
      button.type = "button"; button.className = "btn secondary small"; button.setAttribute("data-hp", "open-live");
      button.textContent = "导出小红书实况";
      toolbar.appendChild(button);
    }
    var shell = document.querySelector('#page-materials [data-hm="root"]');
    if (!shell || liveModal()) return;
    var modal = document.createElement("div");
    modal.className = "hp-modal"; modal.hidden = true; modal.setAttribute("data-hp", "live-modal");
    modal.innerHTML = `<div class="hp-backdrop" data-hp="close-live"></div><div class="hp-dialog">
      <div class="hp-title"><div><h2>导出小红书实况</h2><p>JPG 封面 + GIF/MP4 动态来源 → Android Motion Photo JPG</p></div><button type="button" class="btn secondary small" data-hp="close-live">关闭</button></div>
      <div class="hp-form"><label>JPG 封面<select data-hp="live-cover"></select></label><label>动态来源<select data-hp="live-motion"></select></label><button type="button" class="btn" data-hp="start-live">开始导出</button></div>
      <p class="hp-note">只在电脑生成下载文件，不入素材库、不推手机、不发布。小红书是否显示“实况”仍需真机核验。</p>
      <div data-hp="live-history"></div>
    </div>`;
    shell.appendChild(modal);
  }
  async function openLiveExport() {
    ensureLiveExport();
    var modal = liveModal();
    if (!modal) return;
    modal.hidden = false;
    var cover = modal.querySelector('[data-hp="live-cover"]');
    var motion = modal.querySelector('[data-hp="live-motion"]');
    cover.innerHTML = '<option>正在读取...</option>'; motion.innerHTML = '<option>正在读取...</option>';
    try {
      var data = await mediaApi("/materials");
      var items = (data.items || []).filter(function (item) { return item.group === "social"; });
      var covers = items.filter(function (item) { return item.kind === "image" && item.mime === "image/jpeg"; });
      var motions = items.filter(function (item) { return (item.kind === "gif" && item.mime === "image/gif") || (item.kind === "video" && item.mime === "video/mp4"); });
      cover.innerHTML = covers.map(function (item) { return '<option value="' + item.id + '">#' + item.id + " " + esc(item.title || "JPG 封面") + "</option>"; }).join("") || '<option value="">暂无 JPG 封面</option>';
      motion.innerHTML = motions.map(function (item) { return '<option value="' + item.id + '">#' + item.id + " " + esc(item.title || kindNames[item.kind] || item.kind) + " · " + esc(item.kind.toUpperCase()) + "</option>"; }).join("") || '<option value="">暂无 GIF / MP4</option>';
      modal.querySelector('[data-hp="start-live"]').disabled = !covers.length || !motions.length;
      await loadJobs(false);
    } catch (error) { notify(error.message); }
  }
  function renderLiveHistory() {
    var modal = liveModal();
    if (!modal) return;
    var host = modal.querySelector('[data-hp="live-history"]');
    var rows = jobs.filter(function (job) { return job.kind === "motion_photo"; }).slice(0, 5);
    host.innerHTML = rows.map(jobMarkup).join("") || '<div class="hp-empty">还没有实况导出记录。</div>';
    var active = rows.some(function (job) { return job.status === "queued" || job.status === "running"; });
    var start = modal.querySelector('[data-hp="start-live"]');
    if (start && active) start.disabled = true;
  }

  async function assignSocial(materialId) {
    if (!materialId) return;
    await mediaApi("/groups/" + encodeURIComponent(materialId), { method: "PUT", body: JSON.stringify({ group: "social" }) });
  }
  async function afterCompletion(job) {
    if (handled[job.job_id]) return;
    handled[job.job_id] = true;
    if (job.status === "failed" || job.status === "unknown") { notify((kindNames[job.kind] || "制作") + "：" + (job.error || "结果不明")); return; }
    if (job.status !== "done") return;
    if (job.kind === "copy" && studioVisible()) {
      var result = job.result || {};
      var title = document.getElementById("stTitle"); var body = document.getElementById("stBody"); var keywords = document.getElementById("stKeywords");
      if (title) title.value = result.title || "";
      if (body) body.value = result.body || "";
      if (keywords) keywords.value = result.keywords || "";
      notify("文案已填回，请核对后保存草稿");
    } else if (["image", "motion", "ai_video", "image_edit", "text_motion"].includes(job.kind) && studioVisible()) {
      try { await assignSocial(job.result && job.result.material_id); } catch (error) { notify("素材已生成，但归入抖红失败：" + error.message); }
      notify((kindNames[job.kind] || "制作") + "完成：素材 #" + (job.result && job.result.material_id));
      var refresh = document.getElementById("stRefreshBtn");
      if (refresh) refresh.click();
    } else if (job.kind === "motion_photo") {
      notify("实况文件已导出，请在记录中下载");
    }
  }
  async function loadJobs(track) {
    if (loading) return;
    loading = true;
    try {
      var previous = {};
      jobs.forEach(function (job) { previous[job.job_id] = job.status; });
      var data = await api("/jobs?limit=30");
      jobs = data.items || [];
      lastLoad = Date.now();
      renderStudio(); renderLiveHistory(); renderVideoState();
      if (track) {
        var completed = jobs.filter(function (job) {
          return (previous[job.job_id] === "queued" || previous[job.job_id] === "running") && job.status !== previous[job.job_id];
        });
        for (var i = 0; i < completed.length; i += 1) await afterCompletion(completed[i]);
      }
    } catch (error) {
      var panel = document.querySelector('[data-hp="studio-panel"] .hp-list');
      if (panel) panel.innerHTML = '<div class="hp-error">制作记录读取失败：' + esc(error.message) + "</div>";
    } finally { loading = false; }
  }
  async function submit(kind, payload) {
    var duplicate = jobs.some(function (job) { return job.kind === kind && (job.status === "queued" || job.status === "running"); });
    if (duplicate) { notify("同类型制作还在进行，已阻止重复提交"); return; }
    try {
      var data = await api("/jobs", { method: "POST", body: JSON.stringify({ kind: kind, payload: payload, client_token: token() }) });
      var existing = jobs.findIndex(function (job) { return job.job_id === data.job.job_id; });
      if (existing >= 0) jobs[existing] = data.job; else jobs.unshift(data.job);
      renderStudio(); renderLiveHistory(); renderVideoState();
      await loadJobs(true);
    } catch (error) { notify(error.message); }
  }

  document.addEventListener("click", function (event) {
    if (event.target.closest('[data-hp="save-video-config"]')) { saveVideoSettings(); return; }
    if (event.target.closest('[data-hp="start-ai-video"]')) { startAiVideo(); return; }
    var productionButton = event.target.closest("#stGenCopyBtn,#stGenImgBtn,#stMakeMotionBtn");
    if (productionButton && studioVisible()) {
      event.preventDefault(); event.stopImmediatePropagation();
      if (productionButton.disabled) return;
      var kind = buttonKinds[productionButton.id];
      if (kind === "copy") {
        var topic = (document.getElementById("stTopic") || {}).value || "";
        var platform = (document.getElementById("stPlatform") || {}).value || "douyin";
        if (!topic.trim()) { notify("请先输入创作主题"); return; }
        submit("copy", { platform: platform, topic: topic.trim() });
      } else if (kind === "image") {
        var prompt = (document.getElementById("stTopic") || {}).value || "";
        if (!prompt.trim()) { notify("请先在创作主题栏输入画面描述"); return; }
        submit("image", { prompt: prompt.trim(), title: prompt.trim().slice(0, 24) });
      } else {
        var select = document.getElementById("stMotionSrc");
        var ids = Array.from((select && select.selectedOptions) || []).map(function (option) { return Number(option.value); }).filter(Boolean);
        if (!ids.length) { notify("请先选中 1～4 张静态图素材"); return; }
        submit("motion", {
          material_ids: ids,
          effect: (document.getElementById("stMotionEffect") || {}).value || "zoom_in",
          duration_sec: Number((document.getElementById("stMotionDur") || {}).value || 3),
          output_format: (document.getElementById("stMotionFmt") || {}).value || "gif"
        });
      }
      return;
    }
    if (event.target.closest('[data-hp="refresh"]')) { loadJobs(false); return; }
    if (event.target.closest('[data-hp="open-live"]')) { openLiveExport(); return; }
    if (event.target.closest('[data-hp="close-live"]')) { var modal = liveModal(); if (modal) modal.hidden = true; return; }
    if (event.target.closest('[data-hp="start-live"]')) {
      var current = liveModal(); if (!current) return;
      var coverId = Number(current.querySelector('[data-hp="live-cover"]').value);
      var motionId = Number(current.querySelector('[data-hp="live-motion"]').value);
      if (!coverId || !motionId) { notify("请选择 JPG 封面和 GIF / MP4 动态来源"); return; }
      submit("motion_photo", { cover_material_id: coverId, motion_material_id: motionId });
    }
  }, true);

  var observer = new MutationObserver(function () { ensureVideo(); ensureStudio(); ensureLiveExport(); });
  observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  setInterval(function () {
    var active = jobs.some(function (job) { return job.status === "queued" || job.status === "running"; });
    if (active || ((studioVisible() || materialsVisible()) && Date.now() - lastLoad > 15000)) loadJobs(true);
    if (active) { renderStudio(); renderLiveHistory(); }
  }, 1000);
  ensureVideo(); ensureStudio(); ensureLiveExport(); loadJobs(false);
})();
