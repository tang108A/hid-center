/* HID AI 发布包、图片标记与创作链：独立 hcu- 命名空间。 */
(function () {
  "use strict";
  if (window.__HID_CONTENT_UPGRADE__) return;
  window.__HID_CONTENT_UPGRADE__ = "1";

  var BASE = location.protocol + "//" + location.hostname + ":8788";
  var PACK = BASE + "/pack-ext";
  var AUTO = BASE + "/content-auto";
  var PRODUCTION = BASE + "/production-ext";
  var MEDIA = BASE + "/media-ext";
  var current = null;
  var materials = [];
  var editConfig = { enabled: false };
  var selectedTag = -1;
  var polling = false;

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function notify(message) {
    if (typeof window.toast === "function") window.toast(message);
    else console.info("[内容升级]", message);
  }
  function token() {
    return window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : "content-" + Date.now() + "-" + Math.random().toString(16).slice(2);
  }
  async function request(base, path, options) {
    var res = await fetch(base + path, Object.assign({ credentials: "include", headers: { "Content-Type": "application/json" } }, options || {}));
    var text = await res.text(); var data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { detail: text }; }
    if (!res.ok) throw new Error(data.detail || ("内容服务 HTTP " + res.status));
    return data;
  }
  function visible() {
    var root = document.getElementById("page-studio");
    return root && !root.classList.contains("hidden") && document.getElementById("stTopic");
  }
  function panel() { return document.querySelector('[data-hcu="root"]'); }
  function selectedIds() {
    var select = panel() && panel().querySelector('[data-hcu="materials"]');
    return Array.from(select ? select.selectedOptions : []).map(function (x) { return Number(x.value); }).filter(Boolean);
  }
  function platform() { return panel() ? panel().querySelector('[data-hcu="platform"]').value : "douyin"; }
  function imageItems() { return materials.filter(function (x) { return selectedIds().includes(Number(x.id)) && x.kind === "image"; }); }

  function ensure() {
    if (!visible() || panel()) return;
    var root = document.getElementById("page-studio");
    var anchor = root.querySelector('[data-hp="video-panel"]') || root.querySelector('[data-hp="studio-panel"]') || root.querySelector(".layout");
    if (!anchor) return;
    var node = document.createElement("section");
    node.className = "panel hcu-panel"; node.setAttribute("data-hcu", "root");
    node.innerHTML = `<div class="hcu-head"><div><h2>AI 发布包与素材创作</h2><p>集中保存文案、话题与小红书图片标记。生成后仍需确认。</p></div><span class="hcu-safe">真实发布仍封锁</span></div>
      <details class="hcu-section" open><summary>第一步 · AI 发布包与人工备稿确认（标题 / 正文 / 话题 / 小红书图片标记）</summary>
        <div class="hcu-grid hcu-setup">
          <label>发布平台<select data-hcu="platform"><option value="douyin">抖音</option><option value="xhs">小红书</option></select></label>
          <label>素材（最多 9 个，可多选）<select data-hcu="materials" multiple size="4"></select></label>
          <label class="hcu-wide">创作主题<textarea data-hcu="topic" placeholder="从上方创作主题带入，也可以单独修改"></textarea></label>
          <label class="hcu-wide">风格要求<input data-hcu="style" value="真实、自然、不夸张" maxlength="200"></label>
        </div>
        <div class="actions"><button type="button" class="btn" data-hcu="generate">AI 生成新发布包</button><button type="button" class="btn secondary" data-hcu="save">保存人工修改</button><button type="button" class="btn secondary" data-hcu="apply">填回现有草稿表单</button></div>
        <div class="hcu-status" data-hcu="status">尚未生成；点击 AI 生成后会先建立草稿，远程结果不明时也不会自动重试。</div>
        <div class="hcu-grid hcu-copy">
          <label>标题<input data-hcu="title" maxlength="160"></label>
          <label>话题（逗号分隔）<input data-hcu="hashtags" placeholder="台球日常,周末去哪儿"></label>
          <label class="hcu-wide">正文<textarea data-hcu="body"></textarea></label>
          <label class="hcu-wide">首评 / 置顶评论草稿<textarea data-hcu="comment"></textarea></label>
          <label class="hcu-confirm"><input data-hcu="confirmed" type="checkbox"> 已人工核对；保存时冻结为可排程版本（不会自动发布）</label>
          <div class="hcu-wide hcu-final"><b>最终发布文本预览</b><pre data-hcu="final-text">填写正文和话题后在这里预览</pre></div>
        </div>
        <div class="hcu-tags" data-hcu="tags-wrap" hidden>
          <div class="hcu-subhead"><div><h3>小红书图片文字标记</h3><p>选择标记后点击图片可重新定位；@账号和地点只允许手工填写。</p></div><button type="button" class="btn secondary small" data-hcu="add-tag">添加文字标记</button></div>
          <label>当前图片<select data-hcu="tag-image"></select></label>
          <div class="hcu-tag-layout"><div class="hcu-preview" data-hcu="preview"><span>选择图片后在这里定位</span></div><div class="hcu-tag-list" data-hcu="tag-list"></div></div>
        </div>
        <div class="hcu-history"><b>最近发布包</b><div data-hcu="history">暂无</div></div>
      </details>
      <details class="hcu-section"><summary>资料库图片二创与“文字 → 图片 → 本地动态”</summary>
        <div class="hcu-create-grid">
          <section><h3>资料库图片 → AI 二创新图</h3><p>原图与编号不覆盖；新图记录来源。此栏目使用独立模型和 Key。</p>
            <details class="hcu-config"><summary>独立图片二创接口配置</summary>
              <label>Ark Base URL<input data-hcu-edit="base" value="https://ark.cn-beijing.volces.com/api/v3"></label>
              <label>支持参考图的模型 ID<input data-hcu-edit="model" placeholder="例如已开通的 Seedream 图生图模型"></label>
              <label>独立 API Key<input data-hcu-edit="key" type="password" autocomplete="off"></label>
              <label class="hcu-confirm"><input data-hcu-edit="enabled" type="checkbox"> 启用付费图片二创</label>
              <button type="button" class="btn secondary small" data-hcu="save-edit-config">保存二创配置</button>
            </details>
            <label>资料库原图<select data-hcu-edit="source"></select></label>
            <label>二创要求<textarea data-hcu-edit="prompt" placeholder="保留人物和构图，清理背景路人，增强现场灯光，不改变人物特征"></textarea></label>
            <label>输出尺寸<select data-hcu-edit="size"><option value="1024x1536">竖图 1024×1536</option><option value="1024x1024">方图 1024×1024</option><option value="1536x1024">横图 1536×1024</option></select></label>
            <div class="hcu-inline-status" data-hcu-edit="status">正在读取配置</div>
            <button type="button" class="btn" data-hcu="start-edit">生成二创新图</button>
          </section>
          <section><h3>一句文字 → AI 图片 → GIF / MP4</h3><p>先调用现有文生图，再用 FFmpeg 做本地运镜；两段素材都会入库。</p>
            <label>画面描述<textarea data-hcu-chain="prompt" placeholder="可从上方创作主题带入"></textarea></label>
            <label>本地动效<select data-hcu-chain="effect"><option value="zoom_in">平滑缩放</option><option value="pan">电影平移</option></select></label>
            <label>输出格式<select data-hcu-chain="format"><option value="gif">GIF</option><option value="mp4">MP4</option></select></label>
            <label>时长（秒）<input data-hcu-chain="duration" type="number" min="1.5" max="8" step="0.5" value="3"></label>
            <button type="button" class="btn" data-hcu="start-chain">生成图片与本地动态</button>
            <p class="hcu-note">文生图可能收费；动态合成本地完成。第一步结果不明时不会从头自动重试。</p>
          </section>
        </div>
      </details>`;
    anchor.before(node);
    bindInitial(); loadMaterials(); loadEditConfig(); loadPackages();
  }

  function bindInitial() {
    var p = panel(); if (!p) return;
    var topic = document.getElementById("stTopic");
    if (topic && topic.value) p.querySelector('[data-hcu="topic"]').value = topic.value;
    var officialPlatform = document.getElementById("stPlatform");
    if (officialPlatform) p.querySelector('[data-hcu="platform"]').value = officialPlatform.value || "douyin";
    var chain = p.querySelector('[data-hcu-chain="prompt"]');
    if (topic && topic.value) chain.value = topic.value;
    renderPlatform();
  }
  async function loadMaterials() {
    if (!panel()) return;
    try {
      var data = await request(MEDIA, "/materials");
      materials = (data.items || []).filter(function (x) { return x.group === "social"; });
      var options = materials.map(function (x) { return '<option value="' + x.id + '">#' + x.id + " " + esc(x.title || x.kind) + "</option>"; }).join("");
      panel().querySelector('[data-hcu="materials"]').innerHTML = options || '<option value="">抖红素材库暂无素材</option>';
      var images = materials.filter(function (x) { return x.kind === "image"; });
      panel().querySelector('[data-hcu-edit="source"]').innerHTML = images.map(function (x) { return '<option value="' + x.id + '">#' + x.id + " " + esc(x.title || "图片") + "</option>"; }).join("") || '<option value="">暂无静态图</option>';
      renderTagEditor();
    } catch (error) { notify("素材读取失败：" + error.message); }
  }
  async function loadEditConfig() {
    if (!panel()) return;
    try {
      var data = await request(PRODUCTION, "/image-edit-config"); editConfig = data.config || {};
      panel().querySelector('[data-hcu-edit="base"]').value = editConfig.remote_base_url || "https://ark.cn-beijing.volces.com/api/v3";
      panel().querySelector('[data-hcu-edit="model"]').value = editConfig.remote_model || "";
      panel().querySelector('[data-hcu-edit="enabled"]').checked = !!editConfig.enabled;
      panel().querySelector('[data-hcu-edit="key"]').placeholder = editConfig.has_key ? "独立密钥已加密保存，留空不修改" : "填写图片二创专用 Key";
      renderEditState();
    } catch (error) { panel().querySelector('[data-hcu-edit="status"]').textContent = error.message; }
  }
  function renderEditState() {
    if (!panel()) return;
    var status = panel().querySelector('[data-hcu-edit="status"]');
    status.textContent = editConfig.enabled ? "独立模型已启用 · 点击生成可能扣费" : "未启用 · 不会调用远程接口，也不会覆盖文生图配置";
    panel().querySelector('[data-hcu="start-edit"]').disabled = !editConfig.enabled;
  }
  async function saveEditConfig() {
    var enabled = panel().querySelector('[data-hcu-edit="enabled"]').checked;
    if (enabled && !window.confirm("启用后，图片二创可能产生独立模型费用。确认保存？")) return;
    try {
      var data = await request(PRODUCTION, "/image-edit-config", { method: "PUT", body: JSON.stringify({
        remote_base_url: panel().querySelector('[data-hcu-edit="base"]').value,
        remote_model: panel().querySelector('[data-hcu-edit="model"]').value,
        remote_api_key: panel().querySelector('[data-hcu-edit="key"]').value,
        enabled: enabled
      }) });
      editConfig = data.config || {}; panel().querySelector('[data-hcu-edit="key"]').value = "";
      renderEditState(); notify("图片二创独立配置已保存");
    } catch (error) { notify(error.message); }
  }
  function showPackage(value) {
    current = value; selectedTag = -1;
    if (!current || !panel()) return;
    ["topic", "title", "body", "comment"].forEach(function (key) { panel().querySelector('[data-hcu="' + key + '"]').value = current[key] || ""; });
    panel().querySelector('[data-hcu="platform"]').value = current.platform || "douyin";
    panel().querySelector('[data-hcu="hashtags"]').value = (current.hashtags || []).join(",");
    panel().querySelector('[data-hcu="confirmed"]').checked = !!current.confirmed;
    var select = panel().querySelector('[data-hcu="materials"]');
    Array.from(select.options).forEach(function (option) { option.selected = (current.material_ids || []).includes(Number(option.value)); });
    renderPlatform(); renderStatus(); renderFinalText();
  }
  function renderFinalText() {
    if (!panel()) return;
    var host = panel().querySelector('[data-hcu="final-text"]');
    if (!host) return;
    var body = panel().querySelector('[data-hcu="body"]').value.trim();
    var tags = panel().querySelector('[data-hcu="hashtags"]').value.split(/[,，\n]/).map(function (x) { return x.trim().replace(/^#+/, ""); }).filter(Boolean);
    tags = tags.filter(function (x, index) { return tags.indexOf(x) === index; });
    host.textContent = body + (tags.length ? "\n" + tags.map(function (x) { return "#" + x; }).join(" ") : "");
  }
  function renderStatus() {
    if (!panel()) return;
    var host = panel().querySelector('[data-hcu="status"]');
    if (!current) { host.textContent = "尚未生成发布包"; return; }
    var state = current.generation_status;
    var text = { queued: "已建立发布包，等待 AI", running: "AI 正在生成，请不要重复提交", done: "AI 草稿已生成，请人工核对", failed: "AI 生成失败，可手工编辑保存", unknown: "AI 结果不明，已禁止自动重试" }[state] || state;
    host.textContent = "发布包 #" + current.package_id.slice(0, 8) + " · " + text + (current.generation_error ? " · " + current.generation_error : "");
    host.dataset.state = state;
  }
  function renderPlatform() {
    if (!panel()) return;
    const com=panel().querySelector('[data-hcu="comment"]');
    com.disabled=platform()!=="xhs";
    com.closest("label").style.display=com.disabled?"none":"";
    panel().querySelector('[data-hcu="tags-wrap"]').hidden = platform() !== "xhs";
    if (platform() === "xhs") renderTagEditor();
  }
  function renderTagEditor() {
    if (!panel() || platform() !== "xhs") return;
    var images = imageItems();
    var select = panel().querySelector('[data-hcu="tag-image"]');
    var old = Number(select.value);
    select.innerHTML = images.map(function (x) { return '<option value="' + x.id + '">#' + x.id + " " + esc(x.title || "图片") + "</option>"; }).join("") || '<option value="">请在上方选择静态图</option>';
    if (images.some(function (x) { return Number(x.id) === old; })) select.value = String(old);
    renderPreview(); renderTagList();
  }
  function currentImageId() { return Number(panel().querySelector('[data-hcu="tag-image"]').value || 0); }
  function tagsForImage() {
    var mid = currentImageId();
    return (current && current.image_tags || []).map(function (tag, index) { return Object.assign({ _index: index }, tag); }).filter(function (x) { return Number(x.material_id) === mid; });
  }
  function renderPreview() {
    var host = panel().querySelector('[data-hcu="preview"]'); var mid = currentImageId();
    if (!mid) { host.innerHTML = "<span>请选择静态图</span>"; return; }
    var tags = tagsForImage();
    host.innerHTML = '<img src="' + location.protocol + "//" + location.hostname + ':8787/media/' + mid + '" alt="素材 #' + mid + '">' + tags.map(function (tag) {
      return '<button type="button" class="hcu-marker' + (tag._index === selectedTag ? " selected" : "") + '" style="left:' + (tag.x * 100) + '%;top:' + (tag.y * 100) + '%" data-hcu-tag="' + tag._index + '">' + esc(tag.text) + "</button>";
    }).join("");
  }
  function renderTagList() {
    var host = panel().querySelector('[data-hcu="tag-list"]'); var tags = tagsForImage();
    host.innerHTML = tags.map(function (tag) {
      return '<div class="hcu-tag-row' + (tag._index === selectedTag ? " selected" : "") + '" data-hcu-tag-row="' + tag._index + '">' +
        '<input data-tag-field="text" data-index="' + tag._index + '" value="' + esc(tag.text) + '" maxlength="40" aria-label="标记文字">' +
        '<select data-tag-field="kind" data-index="' + tag._index + '"><option value="text"' + (tag.kind === "text" ? " selected" : "") + '>文字</option><option value="account"' + (tag.kind === "account" ? " selected" : "") + '>@账号</option><option value="location"' + (tag.kind === "location" ? " selected" : "") + '>地点</option></select>' +
        '<input data-tag-field="target" data-index="' + tag._index + '" value="' + esc(tag.target || "") + '" placeholder="' + (tag.kind === "text" ? "普通文字无需目标" : tag.kind === "account" ? "手工填写账号" : "手工填写地点") + '"' + (tag.kind === "text" ? " disabled" : "") + '>' +
        '<span>' + Number(tag.x).toFixed(2) + "," + Number(tag.y).toFixed(2) + '</span><button type="button" class="btn mini danger" data-hcu="delete-tag" data-index="' + tag._index + '">删除</button></div>';
    }).join("") || '<div class="hcu-empty">当前图片没有标记。可添加后点击图片定位。</div>';
  }
  function collect() {
    return {
      platform: platform(), topic: panel().querySelector('[data-hcu="topic"]').value,
      material_ids: selectedIds(), title: panel().querySelector('[data-hcu="title"]').value,
      body: panel().querySelector('[data-hcu="body"]').value,
      hashtags: panel().querySelector('[data-hcu="hashtags"]').value.split(/[,，\n]/).map(function (x) { return x.trim(); }).filter(Boolean),
      comment: platform()==="douyin"?"":panel().querySelector('[data-hcu="comment"]').value,
      image_tags: current && platform() === "xhs" ? current.image_tags || [] : [], confirmed: panel().querySelector('[data-hcu="confirmed"]').checked
    };
  }
  async function generate() {
    var topic = panel().querySelector('[data-hcu="topic"]').value.trim();
    if (!topic) { notify("请先填写创作主题"); return; }
    if (!window.confirm("将调用现有文案模型生成一套发布包。确认提交一次？结果不明时系统不会自动重试。")) return;
    try {
      var data = await request(PACK, "/packages/generate", { method: "POST", body: JSON.stringify({
        platform: platform(), topic: topic, material_ids: selectedIds(), style: panel().querySelector('[data-hcu="style"]').value, client_token: token()
      }) });
      showPackage(data.package); pollPackage(data.package.package_id);
    } catch (error) { notify(error.message); }
  }
  async function pollPackage(id) {
    if (polling) return; polling = true;
    try {
      for (var i = 0; i < 180; i += 1) {
        var data = await request(PACK, "/packages/" + id); showPackage(data.package);
        if (["done", "failed", "unknown"].includes(data.package.generation_status)) { loadPackages(); return; }
        await new Promise(function (resolve) { setTimeout(resolve, 1500); });
      }
    } catch (error) { notify(error.message); } finally { polling = false; }
  }
  async function savePackage() {
    if (!current) { notify("请先生成或从历史记录打开一个发布包"); return; }
    try {
      var data = await request(PACK, "/packages/" + current.package_id, { method: "PUT", body: JSON.stringify(collect()) });
      showPackage(data.package); loadPackages();
      if (data.package.confirmed) {
        var frozen = await request(AUTO, "/versions/confirm", { method: "POST", body: JSON.stringify({ package_id: current.package_id }) });
        notify(frozen.duplicate ? "内容未变化，沿用已确认版本；未发布" : "已确认并冻结第 " + frozen.version.version_no + " 版，可加入内容组；未发布");
      } else notify("发布包已保存，尚未确认备稿，也未发布");
    } catch (error) { notify(error.message); }
  }
  async function loadPackages() {
    if (!panel()) return;
    try {
      var data = await request(PACK, "/packages?limit=8"); var items = data.items || [];
      panel().querySelector('[data-hcu="history"]').innerHTML = items.map(function (x) { return '<button type="button" data-hcu="open-package" data-id="' + x.package_id + '">#' + x.package_id.slice(0, 8) + " · " + (x.platform === "xhs" ? "小红书" : "抖音") + " · " + esc(x.title || x.topic || "未命名") + " · " + esc(x.generation_status) + "</button>"; }).join("") || "暂无";
    } catch (_) { /* 面板主体仍可用 */ }
  }
  function applyToDraft() {
    if (!current) { notify("没有可填回的发布包"); return; }
    var values = { stPlatform: current.platform, stTitle: current.title, stKeywords: (current.hashtags || []).join(","), stMatId: (current.material_ids || [])[0] || "" };
    Object.keys(values).forEach(function (id) { var el = document.getElementById(id); if (el) el.value = values[id]; });
    var body = document.getElementById("stBody");
    if (body) body.value = (current.body || "") + ((current.hashtags || []).length ? "\n" + current.hashtags.map(function (x) { return "#" + x; }).join(" ") : "");
    notify("已填回上方草稿表单；请点击原来的保存按钮，系统没有自动保存或发布");
  }
  async function submitProduction(kind, payload) {
    try {
      await request(PRODUCTION, "/jobs", { method: "POST", body: JSON.stringify({ kind: kind, payload: payload, client_token: token() }) });
      notify("制作任务已建立，请在下方制作记录查看真实阶段");
      var refresh = document.querySelector('[data-hp="refresh"]'); if (refresh) refresh.click();
    } catch (error) { notify(error.message); }
  }
  function startEdit() {
    if (!editConfig.enabled) return;
    var payload = { material_id: Number(panel().querySelector('[data-hcu-edit="source"]').value), prompt: panel().querySelector('[data-hcu-edit="prompt"]').value.trim(), size: panel().querySelector('[data-hcu-edit="size"]').value, watermark: false, confirm_paid: "确认付费生成" };
    if (!payload.material_id || !payload.prompt) { notify("请选择原图并填写二创要求"); return; }
    if (window.confirm("这次图片二创可能扣费，原图不会覆盖。确认生成一次？")) submitProduction("image_edit", payload);
  }
  function startChain() {
    var payload = { prompt: panel().querySelector('[data-hcu-chain="prompt"]').value.trim(), effect: panel().querySelector('[data-hcu-chain="effect"]').value, output_format: panel().querySelector('[data-hcu-chain="format"]').value, duration_sec: Number(panel().querySelector('[data-hcu-chain="duration"]').value), confirm_paid: "确认付费生成" };
    if (!payload.prompt) { notify("请填写画面描述"); return; }
    if (window.confirm("文生图步骤可能扣费，随后本地合成动态。确认建立一次串联任务？")) submitProduction("text_motion", payload);
  }

  document.addEventListener("click", function (event) {
    if (!panel()) return;
    var target = event.target;
    if (target.closest('[data-hcu="generate"]')) { generate(); return; }
    if (target.closest('[data-hcu="save"]')) { savePackage(); return; }
    if (target.closest('[data-hcu="apply"]')) { applyToDraft(); return; }
    if (target.closest('[data-hcu="save-edit-config"]')) { saveEditConfig(); return; }
    if (target.closest('[data-hcu="start-edit"]')) { startEdit(); return; }
    if (target.closest('[data-hcu="start-chain"]')) { startChain(); return; }
    if (target.closest('[data-hcu="add-tag"]')) {
      if (!current) { notify("请先生成一个发布包，再添加标记"); return; }
      var mid = currentImageId(); if (!mid) { notify("请先选择静态图"); return; }
      current.image_tags = current.image_tags || []; current.image_tags.push({ material_id: mid, text: "新标记", x: 0.5, y: 0.2, kind: "text", target: "" });
      selectedTag = current.image_tags.length - 1; renderPreview(); renderTagList(); return;
    }
    var open = target.closest('[data-hcu="open-package"]');
    if (open) { request(PACK, "/packages/" + open.dataset.id).then(function (data) { showPackage(data.package); }).catch(function (e) { notify(e.message); }); return; }
    var del = target.closest('[data-hcu="delete-tag"]');
    if (del && current) { current.image_tags.splice(Number(del.dataset.index), 1); selectedTag = -1; renderPreview(); renderTagList(); return; }
    var marker = target.closest('[data-hcu-tag]');
    if (marker) { selectedTag = Number(marker.dataset.hcuTag); renderPreview(); renderTagList(); return; }
    if (target.closest('[data-hcu="preview"]')) {
      if (target.closest("button")) return;
      if (!current || selectedTag < 0 || !current.image_tags[selectedTag]) { notify("请先在右侧选择一个标记，再点击图片定位"); return; }
      var rect = panel().querySelector('[data-hcu="preview"]').getBoundingClientRect();
      current.image_tags[selectedTag].x = Math.max(0.03, Math.min(0.97, (event.clientX - rect.left) / rect.width));
      current.image_tags[selectedTag].y = Math.max(0.03, Math.min(0.97, (event.clientY - rect.top) / rect.height));
      renderPreview(); renderTagList();
    }
  });
  document.addEventListener("change", function (event) {
    if (!panel()) return;
    var el = event.target;
    if (el.matches('[data-hcu="platform"]')) { renderPlatform(); return; }
    if (el.matches('[data-hcu="materials"],[data-hcu="tag-image"]')) { selectedTag = -1; renderTagEditor(); return; }
    if (el.matches('[data-tag-field]') && current) {
      var tag = current.image_tags[Number(el.dataset.index)]; if (!tag) return;
      tag[el.dataset.tagField] = el.value; if (el.dataset.tagField === "kind" && tag.kind === "text") tag.target = "";
      renderPreview(); renderTagList();
    }
  });
  document.addEventListener("input", function (event) {
    if (!panel()) return;
    if (event.target.matches('[data-hcu="body"],[data-hcu="hashtags"]')) { renderFinalText(); return; }
    if (!current || !event.target.matches('[data-tag-field="text"],[data-tag-field="target"]')) return;
    var tag = current.image_tags[Number(event.target.dataset.index)]; if (tag) { tag[event.target.dataset.tagField] = event.target.value; renderPreview(); }
  });

  window.HIDContentPackOpen = async function (packageId) {
    var data = await request(PACK, "/packages/" + packageId);
    showPackage(data.package);
    var root = panel(); if (root) root.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  var observer = new MutationObserver(ensure);
  observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  ensure();
})();
