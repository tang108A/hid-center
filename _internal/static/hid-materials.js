/* HID 素材库：顶端只承载抖红；微信素材归入批量群发。保留编号、绑定与去重。 */
(function () {
  "use strict";
  if (window.__HID_MATERIALS_V2__) return;
  window.__HID_MATERIALS_V2__ = "1";

  var EXT = location.protocol + "//" + location.hostname + ":8788/media-ext";
  var MAX_FILE = 8 * 1024 * 1024;
  var state = {
    items: [], group: "social", search: "", kind: "", sort: "new", folders: {},
    desktop: [], desktopGroup: "", desktopHost: null, busy: false, wxSearch: ""
  };
  var page = document.getElementById("page-materials");
  var oldEntry = document.querySelector('nav button[data-page="materials"]');
  var studioEntry = document.querySelector('.mode-btn[data-ext-page="studio"]');
  if (!page || !studioEntry) return;

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function notify(message) {
    if (typeof window.toast === "function") window.toast(message);
    else console.info("[素材库]", message);
  }
  function extApi(path, options) {
    options = options || {};
    options.credentials = "include";
    options.headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    return fetch(EXT + path, options).then(async function (res) {
      var text = await res.text();
      var data = {};
      try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { detail: text }; }
      if (!res.ok) throw new Error(data.detail || ("素材服务 HTTP " + res.status));
      return data;
    });
  }
  function fmtTime(value) {
    if (!value) return "-";
    var raw = String(value).trim();
    var date = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(raw) ? raw : raw.replace(" ", "T") + "Z");
    if (Number.isNaN(date.getTime())) return raw;
    return date.toLocaleString("zh-CN", { hour12: false });
  }
  function fmtSize(size) {
    if (size >= 1024 * 1024) return (size / 1024 / 1024).toFixed(2) + " MB";
    return Math.max(1, Math.round(size / 1024)) + " KB";
  }
  function kindName(kind) {
    return { text: "文字", note: "微信笔记", image: "图片", gif: "动图", video: "视频", live: "实况图" }[kind] || kind || "素材";
  }
  function groupName(group) {
    return { wechat: "微信使用", social: "抖音 / 小红书使用", pending: "待整理" }[group] || group;
  }
  function downloadButton(item) {
    if (!item.download_url) return "";
    return '<a class="btn secondary small" href="' + EXT + item.download_url + '" download>下载</a>';
  }
  function mediaMarkup(item) {
    if (item.preview_url && ["image", "gif", "live"].includes(item.kind)) {
      return '<img loading="lazy" src="' + EXT + item.preview_url + '" alt="' + esc(item.title) + '" />';
    }
    if (item.preview_url && item.kind === "video") {
      return '<video controls preload="metadata" src="' + EXT + item.preview_url + '"></video>';
    }
    return '<div class="hm-note"><b>' + esc(kindName(item.kind)) + '</b><span>' + esc(item.content || "无文字内容") + '</span></div>';
  }

  // 业务候选素材仍按用途过滤；扩展异常时安全显示为空，不串用微信与抖红素材。
  var nativeFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    var method = String((init && init.method) || (input && input.method) || "GET").toUpperCase();
    var rawUrl = typeof input === "string" ? input : (input && input.url) || "";
    var url;
    try { url = new URL(rawUrl, location.origin); } catch (_) { url = null; }
    if (!url || url.origin !== location.origin || url.pathname !== "/api/admin/materials" || method !== "GET") {
      return nativeFetch(input, init);
    }
    var group = "";
    ["studio", "douyin", "xhs"].forEach(function (name) {
      var section = document.getElementById("page-" + name);
      if (section && !section.classList.contains("hidden")) group = "social";
    });
    ["campaigns", "campaign-schedule"].forEach(function (name) {
      var section = document.getElementById("page-" + name);
      if (!group && section && !section.classList.contains("hidden")) group = "wechat";
    });
    if (!group) return nativeFetch(input, init);
    return nativeFetch(input, init).then(async function (response) {
      if (!response.ok) return response;
      try {
        var meta = await extApi("/materials");
        var allowed = new Set((meta.items || []).filter(function (item) { return item.group === group; }).map(function (item) { return Number(item.id); }));
        var data = await response.clone().json();
        if (Array.isArray(data)) data = data.filter(function (item) { return allowed.has(Number(item.id)); });
        else if (Array.isArray(data.materials)) data.materials = data.materials.filter(function (item) { return allowed.has(Number(item.id)); });
        else if (Array.isArray(data.items)) data.items = data.items.filter(function (item) { return allowed.has(Number(item.id)); });
        return new Response(JSON.stringify(data), { status: response.status, headers: { "Content-Type": "application/json" } });
      } catch (_) {
        notify("分类服务不可用，已暂停显示候选素材。请检查统一扩展");
        return new Response(JSON.stringify({ items: [], materials: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
    });
  };

  var topEntry = document.createElement("button");
  topEntry.type = "button";
  topEntry.className = "mode-btn hm-mode-btn";
  topEntry.setAttribute("data-hm-top", "materials");
  topEntry.innerHTML = '<span class="hm-mode-dot"></span><span>抖红素材库</span>';
  studioEntry.insertAdjacentElement("afterend", topEntry);
  if (oldEntry) oldEntry.classList.add("hm-old-entry");

  function deactivateTop() {
    topEntry.classList.remove("active");
    page.classList.remove("hm-native-active");
  }
  document.querySelectorAll('.mode-btn:not([data-hm-top]), nav button[data-page]:not([data-page="materials"])').forEach(function (button) {
    button.addEventListener("click", deactivateTop);
  });
  function openMaterials() {
    if (typeof window.stopTimer === "function") window.stopTimer();
    document.querySelectorAll('section[id^="page-"]').forEach(function (section) { section.classList.add("hidden"); });
    document.querySelectorAll("nav button[data-page]").forEach(function (button) { button.classList.remove("active"); });
    document.querySelectorAll(".mode-btn").forEach(function (button) { button.classList.remove("active"); });
    state.group = state.group === "pending" ? "pending" : "social";
    page.classList.remove("hidden");
    page.classList.add("hm-native-active");
    topEntry.classList.add("active");
    var subbar = document.getElementById("subbarWrap");
    if (subbar) subbar.classList.add("ext-mode");
    var title = document.getElementById("pageTitle");
    var subtitle = document.getElementById("pageSubtitle");
    if (title) title.textContent = "抖红素材库";
    if (subtitle) subtitle.textContent = "内容工厂与抖音 / 小红书共用 · 编号、历史绑定和去重保持不变";
    renderShell();
    loadMaterials();
  }
  topEntry.addEventListener("click", openMaterials);
  var openOther = window.openPage;
  window.openPage = async function (name) {
    if (name === "materials") return openMaterials();
    deactivateTop();
    return openOther.apply(this, arguments);
  };
  document.addEventListener("click", function (ev) {
    if (ev.target.closest('.mode-btn:not([data-hm-top]), nav button[data-page]:not([data-page="materials"])')) deactivateTop();
  }, true);

  function desktopModalMarkup() {
    return `<div class="hm-modal" data-hm="modal" hidden>
      <div class="hm-backdrop" data-hm="close"></div>
      <div class="hm-dialog">
        <div class="hm-dialog-head"><div><h2>从桌面文件夹导入</h2><p data-hm="desktop-path"></p></div><button type="button" class="btn secondary small" data-hm="close">关闭</button></div>
        <div class="hm-dialog-tools"><label><input type="checkbox" data-hm="select-all" checked /> 选择全部未导入图片</label><span data-hm="desktop-count"></span></div>
        <div class="hm-desktop-list" data-hm="desktop-list"></div>
        <div class="hm-dialog-foot"><span>只读取选中的图片；桌面原文件不移动、不删除。</span><button type="button" class="btn" data-hm="import">导入选中图片</button></div>
      </div>
    </div>`;
  }
  function renderShell() {
    if (page.querySelector('[data-hm="root"]')) return;
    page.innerHTML = `
      <div class="hm-shell" data-hm="root">
        <div class="hm-toolbar">
          <div class="hm-tabs"><button type="button" data-hm-group="social">抖红素材</button><button type="button" data-hm-group="pending">待整理</button></div>
          <input data-hm="search" type="search" placeholder="搜名称或素材编号" />
          <select data-hm="kind" aria-label="素材类型"><option value="">全部类型</option><option value="image">图片</option><option value="gif">动图</option><option value="video">视频</option><option value="live">实况图</option></select>
          <select data-hm="sort" aria-label="排序"><option value="new">最新优先</option><option value="old">最早优先</option><option value="id">编号从大到小</option></select>
          <button type="button" class="btn secondary small" data-hm="refresh">刷新</button>
          <button type="button" class="btn secondary small" data-clean-open="media">清理 / 回收站</button>
        </div>
        <div class="hm-location" data-hm="location"></div>
        <details class="hm-upload" data-hm="upload">
          <summary>新增抖红图片（本机上传 / 桌面文件夹）</summary>
          <div class="hm-upload-head">
            <div><strong>上传到抖红素材库</strong><small>新增图片沿用原编号规则；内容相同的图片自动跳过</small></div>
            <div class="actions"><button type="button" class="btn secondary" data-hm="desktop">读取桌面文件夹</button><button type="button" class="btn" data-hm="pick">选择图片上传</button><input data-hm="file" type="file" accept="image/jpeg,image/png,image/webp" multiple hidden /></div>
          </div>
          <div class="hm-drop" data-hm="drop">把 JPG / PNG / WebP 图片拖到这里（可多选，单张不超过 8MB）</div>
          <div class="hm-folder" data-hm="folder"></div>
        </details>
        <div class="hm-status" data-hm="status"></div>
        <div class="hm-list" data-hm="list"><div class="card">正在读取素材...</div></div>
        ${desktopModalMarkup()}
      </div>`;
    bindTopShell();
  }
  function bindDesktopModal(root) {
    var all = root.querySelector('[data-hm="select-all"]');
    if (all) all.addEventListener("change", function (event) {
      root.querySelectorAll("[data-hm-file]:not(:disabled)").forEach(function (box) { box.checked = event.target.checked; });
    });
  }
  function bindTopShell() {
    var root = page.querySelector('[data-hm="root"]');
    root.addEventListener("click", function (event) {
      var groupButton = event.target.closest("[data-hm-group]");
      if (groupButton) {
        state.group = groupButton.getAttribute("data-hm-group");
        state.search = "";
        root.querySelector('[data-hm="search"]').value = "";
        renderAll(); return;
      }
      var move = event.target.closest("[data-hm-move]");
      if (move) { changeGroup(Number(move.getAttribute("data-id")), move.getAttribute("data-hm-move")); return; }
      if (event.target.closest('[data-hm="refresh"]')) loadMaterials();
      if (event.target.closest('[data-hm="pick"]')) root.querySelector('[data-hm="file"]').click();
      if (event.target.closest('[data-hm="desktop"]')) openDesktop(state.group, root);
      if (event.target.closest('[data-hm="close"]')) closeDesktop();
      if (event.target.closest('[data-hm="import"]')) importDesktop();
    });
    root.querySelector('[data-hm="search"]').addEventListener("input", function (event) { state.search = event.target.value.trim().toLowerCase(); renderList(); });
    root.querySelector('[data-hm="kind"]').addEventListener("change", function (event) { state.kind = event.target.value; renderList(); });
    root.querySelector('[data-hm="sort"]').addEventListener("change", function (event) { state.sort = event.target.value; renderList(); });
    root.querySelector('[data-hm="file"]').addEventListener("change", async function (event) {
      var files = Array.from(event.target.files || []); event.target.value = ""; await uploadFiles(files, "social");
    });
    bindDesktopModal(root);
    var drop = root.querySelector('[data-hm="drop"]');
    ["dragenter", "dragover"].forEach(function (name) { drop.addEventListener(name, function (event) { event.preventDefault(); drop.classList.add("drag"); }); });
    ["dragleave", "drop"].forEach(function (name) { drop.addEventListener(name, function (event) { event.preventDefault(); drop.classList.remove("drag"); }); });
    drop.addEventListener("drop", async function (event) { await uploadFiles(Array.from(event.dataTransfer.files || []), "social"); });
  }

  function loadMaterials() {
    var list = page.querySelector('[data-hm="list"]');
    if (list) list.innerHTML = '<div class="card">正在读取素材...</div>';
    return extApi("/materials").then(function (data) {
      state.items = data.items || [];
      state.folders = data.folders || {};
      renderAll();
      renderCampaignMaterials();
      return data;
    }).catch(function (error) {
      if (list) list.innerHTML = '<div class="card hm-error">素材服务连接失败：' + esc(error.message) + '<br>请确认 8788 统一扩展已启动，然后点“刷新”。</div>';
      setStatus(error.message, true);
      throw error;
    });
  }
  function renderAll() {
    var root = page.querySelector('[data-hm="root"]');
    if (!root) return;
    ["social", "pending"].forEach(function (group) {
      var count = state.items.filter(function (item) { return item.group === group; }).length;
      var tab = root.querySelector('[data-hm-group="' + group + '"]');
      tab.classList.toggle("active", state.group === group);
      tab.textContent = (group === "social" ? "抖红素材" : "待整理") + "（" + count + "）";
    });
    var wxCount = state.items.filter(function (item) { return item.group === "wechat"; }).length;
    root.querySelector('[data-hm="location"]').textContent = "微信素材 " + wxCount + " 份已归入「微信接待 → 批量群发」；这里的待整理只用于旧素材归类。";
    var pending = state.group === "pending";
    root.querySelector('[data-hm="upload"]').hidden = pending;
    root.querySelector('[data-hm="folder"]').textContent = "桌面文件夹：" + (state.folders.social || "尚未读取");
    root.querySelectorAll('[data-hm="desktop"],[data-hm="pick"]').forEach(function (button) { button.disabled = state.busy; });
    renderList();
  }
  function renderList() {
    var list = page.querySelector('[data-hm="list"]');
    if (!list) return;
    var items = state.items.filter(function (item) {
      if (item.group !== state.group || (state.kind && item.kind !== state.kind)) return false;
      if (!state.search) return true;
      return (String(item.id) + " " + String(item.title || "") + " " + String(item.content || "")).toLowerCase().includes(state.search);
    });
    items.sort(function (a, b) {
      if (state.sort === "old") return String(a.created_at).localeCompare(String(b.created_at));
      if (state.sort === "id") return Number(b.id) - Number(a.id);
      return String(b.created_at).localeCompare(String(a.created_at));
    });
    if (!items.length) {
      list.innerHTML = '<div class="card hm-empty">' + (state.search || state.kind ? "没有匹配的素材。" : "这个板块暂时没有素材。") + "</div>"; return;
    }
    list.innerHTML = items.map(function (item) {
      var moves = item.group === "pending"
        ? '<button class="btn small" data-hm-move="wechat" data-id="' + item.id + '">归入微信</button><button class="btn small" data-hm-move="social" data-id="' + item.id + '">归入抖红</button>'
        : '<button class="btn secondary small" data-hm-move="wechat" data-id="' + item.id + '">移到微信</button><button class="btn secondary small" data-hm-move="pending" data-id="' + item.id + '">待整理</button>';
      return `<article class="hm-card">
        <div class="hm-thumb">${mediaMarkup(item)}</div>
        <div class="hm-card-body"><div class="hm-card-title"><b>#${item.id} ${esc(item.title || "未命名")}</b><span>${esc(kindName(item.kind))}</span></div>
        <div class="hm-card-meta">${esc(fmtTime(item.created_at))} · ${esc(item.mime || "文字素材")}</div>
        <div class="hm-card-actions">${downloadButton(item)}<details class="hm-more"><summary class="btn secondary small">更多</summary><div>${moves}</div></details></div></div>
      </article>`;
    }).join("");
  }
  function setStatus(message, isError) {
    var el = page.querySelector('[data-hm="status"]');
    if (!el) return;
    el.textContent = message || "";
    el.classList.toggle("hm-error", !!isError);
  }
  function changeGroup(id, group) {
    if (state.busy) return;
    setStatus("正在调整素材 #" + id + " 的用途...");
    extApi("/groups/" + id, { method: "PUT", body: JSON.stringify({ group: group }) }).then(function () {
      var item = state.items.find(function (row) { return row.id === id; });
      if (item) { item.group = group; item.group_source = "manual"; }
      setStatus("素材 #" + id + " 已归入「" + groupName(group) + "」。", false);
      renderAll(); renderCampaignMaterials();
    }).catch(function (error) { setStatus(error.message, true); notify(error.message); });
  }

  function openDesktop(group, host) {
    if (group !== "social" && group !== "wechat") { notify("待整理区不能上传，请先归入业务板块"); return; }
    state.desktopGroup = group;
    state.desktopHost = host;
    var modal = host.querySelector('[data-hm="modal"]');
    modal.hidden = false;
    host.querySelector('[data-hm="desktop-list"]').innerHTML = '<div class="hm-empty">正在读取桌面文件夹...</div>';
    extApi("/desktop?group=" + encodeURIComponent(group)).then(function (data) {
      if (state.desktopHost !== host) return;
      state.desktop = data.items || [];
      host.querySelector('[data-hm="desktop-path"]').textContent = data.folder;
      renderDesktop();
    }).catch(function (error) {
      host.querySelector('[data-hm="desktop-list"]').innerHTML = '<div class="hm-error">' + esc(error.message) + "</div>";
    });
  }
  function closeDesktop() {
    if (state.desktopHost) {
      var modal = state.desktopHost.querySelector('[data-hm="modal"]');
      if (modal) modal.hidden = true;
    }
  }
  function renderDesktop() {
    var host = state.desktopHost;
    if (!host) return;
    var items = state.desktop;
    var available = items.filter(function (item) { return item.valid && !item.imported_material_id; }).length;
    host.querySelector('[data-hm="desktop-count"]').textContent = "共 " + items.length + " 张，可导入 " + available + " 张";
    if (!items.length) {
      host.querySelector('[data-hm="desktop-list"]').innerHTML = '<div class="hm-empty">文件夹里还没有 JPG / PNG / WebP 图片。把图片放进去后，再重新读取。</div>'; return;
    }
    host.querySelector('[data-hm="desktop-list"]').innerHTML = items.map(function (item) {
      var disabled = !item.valid || !!item.imported_material_id;
      var note = item.imported_material_id ? "已导入 #" + item.imported_material_id : (item.reason || "待导入");
      var src = EXT + "/desktop/preview?group=" + encodeURIComponent(state.desktopGroup) + "&name=" + encodeURIComponent(item.name);
      return `<label class="hm-file-card ${disabled ? "disabled" : ""}">
        <input type="checkbox" data-hm-file="${esc(item.name)}" ${disabled ? "disabled" : "checked"} />
        <img loading="lazy" src="${src}" alt="${esc(item.name)}" /><span class="hm-file-name">${esc(item.name)}</span><small>${fmtSize(item.size)} · ${esc(item.modified_at)}</small><b>${esc(note)}</b>
      </label>`;
    }).join("");
  }
  function fileHash(file) {
    return file.arrayBuffer().then(function (buffer) {
      return crypto.subtle.digest("SHA-256", buffer).then(function (hash) {
        return Array.from(new Uint8Array(hash)).map(function (byte) { return byte.toString(16).padStart(2, "0"); }).join("");
      });
    });
  }
  function bytesToFile(data) {
    var binary = atob(data.base64);
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return new File([bytes], data.name, { type: data.mime });
  }
  async function uploadOne(file, sourceName, knownHash, group) {
    if (!file || !["image/jpeg", "image/png", "image/webp"].includes(file.type)) throw new Error((file && file.name || "文件") + "：只支持 JPG、PNG、WebP");
    if (file.size > MAX_FILE) throw new Error(file.name + "：超过 8MB");
    var sha256 = knownHash || await fileHash(file);
    var check = await extApi("/imports/check?sha256=" + sha256);
    if (check.duplicate) return { skipped: true, name: file.name, id: check.item.material_id };
    var body = new FormData();
    body.set("title", file.name.replace(/\.[^.]+$/, ""));
    body.set("kind", "image"); body.set("content", ""); body.set("file", file, file.name);
    var response = await nativeFetch("/api/admin/materials", { method: "POST", credentials: "same-origin", body: body });
    var text = await response.text(); var payload = {};
    try { payload = text ? JSON.parse(text) : {}; } catch (_) { payload = { detail: text }; }
    if (!response.ok) throw new Error(file.name + "：" + (payload.detail || ("上传 HTTP " + response.status)));
    var materialId = Number(payload.id);
    try {
      await extApi("/imports/complete", { method: "POST", body: JSON.stringify({ material_id: materialId, group: group, sha256: sha256, source_name: sourceName || file.name }) });
    } catch (error) {
      return { id: materialId, name: file.name, warning: "图片已上传为 #" + materialId + "，但分组记录失败，请在待整理里手动归类" };
    }
    return { id: materialId, name: file.name };
  }
  async function uploadFiles(files, group) {
    if (state.busy || !files.length) return;
    if (group !== "social" && group !== "wechat") return;
    state.busy = true; renderAll();
    var messages = [];
    try {
      for (var i = 0; i < files.length; i += 1) {
        setStatus("正在上传 " + (i + 1) + "/" + files.length + "：" + files[i].name, false);
        try {
          var result = await uploadOne(files[i], files[i].name, "", group);
          if (result.skipped) messages.push(files[i].name + " 已存在（#" + result.id + "），已跳过。若找不到可查看回收站");
          else messages.push(files[i].name + " → 素材 #" + result.id + (result.warning ? "；" + result.warning : ""));
        } catch (error) { messages.push(error.message); }
      }
    } finally {
      state.busy = false;
      try { await loadMaterials(); } catch (_) { /* 已显示连接错误 */ }
      setStatus(messages.join("；"), messages.some(function (text) { return text.includes("失败") || text.includes("超过") || text.includes("只支持"); }));
      notify(messages.join("；") || "上传完成");
    }
  }
  async function importDesktop() {
    var group = state.desktopGroup;
    var host = state.desktopHost;
    if (!host || state.busy || (group !== "social" && group !== "wechat")) return;
    var names = Array.from(host.querySelectorAll("[data-hm-file]:checked:not(:disabled)")).map(function (box) { return box.getAttribute("data-hm-file"); });
    if (!names.length) { notify("请先勾选要导入的图片"); return; }
    state.busy = true; renderAll();
    var messages = [];
    try {
      for (var i = 0; i < names.length; i += 1) {
        setStatus("正在读取并导入 " + (i + 1) + "/" + names.length + "：" + names[i], false);
        try {
          var data = await extApi("/desktop/read", { method: "POST", body: JSON.stringify({ group: group, name: names[i] }) });
          var result = await uploadOne(bytesToFile(data), names[i], data.sha256, group);
          if (result.skipped) messages.push(names[i] + " 已存在（#" + result.id + "），已跳过。若找不到可查看回收站");
          else messages.push(names[i] + " → 素材 #" + result.id + (result.warning ? "；" + result.warning : ""));
        } catch (error) { messages.push(error.message); }
      }
    } finally {
      state.busy = false; closeDesktop();
      try { await loadMaterials(); } catch (_) { /* 已显示连接错误 */ }
      setStatus(messages.join("；"), messages.some(function (text) { return text.includes("失败") || text.includes("超过") || text.includes("只支持"); }));
    }
  }

  /* ---------------- 微信接待 → 批量群发：新建 / 素材 / 记录 ---------------- */
  function campaignRoot() { return document.getElementById("page-campaigns"); }
  function campaignInput() {
    var root = campaignRoot();
    return root && root.querySelector('input[name="material_id"]');
  }
  function setCampaignTab(name) {
    var root = campaignRoot();
    if (!root) return;
    root.querySelectorAll("[data-hm-ctab]").forEach(function (button) { button.classList.toggle("active", button.getAttribute("data-hm-ctab") === name); });
    var form = root.querySelector("#campaignForm");
    var library = root.querySelector('[data-hm="wx-library"]');
    var records = root.querySelector("#campaignList");
    if (form) form.classList.toggle("hidden", name !== "new");
    if (library) library.classList.toggle("hidden", name !== "materials");
    if (records) records.classList.toggle("hidden", name !== "records");
    if (name === "materials") renderCampaignMaterials();
  }
  function selectCampaignMaterial(id) {
    var input = campaignInput();
    if (!input) return;
    input.value = id ? String(id) : "";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    var item = state.items.find(function (row) { return Number(row.id) === Number(id) && row.group === "wechat"; });
    var root = campaignRoot();
    var selected = root && root.querySelector('[data-hm="wx-selected"]');
    if (selected) selected.textContent = item ? ("已选 #" + item.id + " · " + (item.title || kindName(item.kind))) : "不选素材";
    var picker = root && root.querySelector('[data-hm="wx-picker"]');
    if (picker) picker.hidden = true;
    setCampaignTab("new");
  }
  function renderCampaignMaterials() {
    var root = campaignRoot();
    if (!root || !root.querySelector('[data-hm="wx-library"]')) return;
    var items = state.items.filter(function (item) {
      if (item.group !== "wechat") return false;
      if (!state.wxSearch) return true;
      return (String(item.id) + " " + String(item.title || "") + " " + String(item.content || "")).toLowerCase().includes(state.wxSearch);
    });
    var markup = items.map(function (item) {
      return `<article class="hm-wx-card"><div class="hm-wx-thumb">${mediaMarkup(item)}</div><div class="hm-wx-info"><b>#${item.id} ${esc(item.title || "未命名")}</b><span>${esc(kindName(item.kind))} · ${esc(fmtTime(item.created_at))}</span><p>${esc(String(item.content || "").slice(0, 100))}</p><div class="hm-card-actions"><button type="button" class="btn small" data-hm-wx-select="${item.id}">选用</button>${downloadButton(item)}<button type="button" class="btn secondary small" data-hm-move="social" data-id="${item.id}">移到抖红</button></div></div></article>`;
    }).join("") || '<div class="hm-empty">没有匹配的微信素材。可在这里新增图片、文字或收藏笔记。</div>';
    var grid = root.querySelector('[data-hm="wx-grid"]');
    if (grid) grid.innerHTML = markup;
    var picker = root.querySelector('[data-hm="wx-picker-grid"]');
    if (picker) picker.innerHTML = '<button type="button" class="hm-wx-choice" data-hm-wx-select="">不选素材</button>' + items.map(function (item) {
      return '<button type="button" class="hm-wx-choice" data-hm-wx-select="' + item.id + '"><b>#' + item.id + " " + esc(item.title || kindName(item.kind)) + '</b><span>' + esc(kindName(item.kind)) + '</span></button>';
    }).join("");
    var input = campaignInput();
    if (input && input.value) {
      var chosen = state.items.find(function (row) { return Number(row.id) === Number(input.value) && row.group === "wechat"; });
      var selected = root.querySelector('[data-hm="wx-selected"]');
      if (selected) selected.textContent = chosen ? ("已选 #" + chosen.id + " · " + (chosen.title || kindName(chosen.kind))) : "当前编号不属于微信素材，请重新选择";
    }
  }
  async function addTextMaterial(root) {
    if (state.busy) return;
    var title = root.querySelector('[data-hm="wx-text-title"]').value.trim();
    var kind = root.querySelector('[data-hm="wx-text-kind"]').value;
    var content = root.querySelector('[data-hm="wx-text-content"]').value.trim();
    if (!content) { notify("请填写文字内容或收藏笔记标题"); return; }
    state.busy = true;
    try {
      var body = new FormData();
      body.set("title", title || content.slice(0, 30)); body.set("kind", kind); body.set("content", content);
      var response = await nativeFetch("/api/admin/materials", { method: "POST", credentials: "same-origin", body: body });
      var payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "保存失败");
      await extApi("/groups/" + payload.id, { method: "PUT", body: JSON.stringify({ group: "wechat" }) });
      root.querySelector('[data-hm="wx-text-title"]').value = "";
      root.querySelector('[data-hm="wx-text-content"]').value = "";
      await loadMaterials();
      notify("已保存到微信素材，编号 #" + payload.id);
    } catch (error) { notify(error.message); }
    finally { state.busy = false; }
  }
  function setupCampaign() {
    var root = campaignRoot();
    var form = root && root.querySelector("#campaignForm");
    var records = root && root.querySelector("#campaignList");
    if (!root || !form || !records || root.querySelector('[data-hm="campaign-tabs"]')) return;
    var tabs = document.createElement("div");
    tabs.className = "hm-campaign-tabs";
    tabs.setAttribute("data-hm", "campaign-tabs");
    tabs.innerHTML = '<button type="button" class="active" data-hm-ctab="new">新建群发</button><button type="button" data-hm-ctab="materials">群发素材</button><button type="button" data-hm-ctab="records">群发记录</button>';
    form.before(tabs);
    var library = document.createElement("section");
    library.className = "hm-wx-library hidden";
    library.setAttribute("data-hm", "wx-library");
    library.innerHTML = `<div class="hm-wx-head"><div><h2>微信群发素材</h2><p>文字、收藏笔记与偶尔群发的图片统一在这里；编号和历史绑定不变。</p></div><div class="actions"><button type="button" class="btn secondary" data-hm="wx-desktop">读取微信桌面文件夹</button><button type="button" class="btn" data-hm="wx-pick">上传微信图片</button><input data-hm="wx-file" type="file" accept="image/jpeg,image/png,image/webp" multiple hidden /></div></div>
      <div class="hm-wx-tools"><input data-hm="wx-search" type="search" placeholder="搜微信素材名称、内容或编号" /><span>桌面：${esc(state.folders.wechat || "读取后显示")}</span></div>
      <details class="hm-wx-text"><summary>新增微信文字 / 收藏笔记</summary><div class="hm-text-grid"><input data-hm="wx-text-title" placeholder="素材名称" maxlength="120" /><select data-hm="wx-text-kind"><option value="note">微信收藏笔记</option><option value="text">文字</option></select><textarea data-hm="wx-text-content" rows="3" placeholder="文字内容，或微信收藏里的笔记标题"></textarea><button type="button" class="btn secondary" data-hm="wx-add-text">保存到微信素材</button></div></details>
      <div class="hm-wx-grid" data-hm="wx-grid"><div class="hm-empty">正在读取微信素材...</div></div>${desktopModalMarkup()}`;
    records.before(library);
    var input = form.querySelector('input[name="material_id"]');
    if (input) {
      input.type = "hidden";
      var field = input.closest(".field");
      if (field) {
        var label = field.querySelector("label");
        if (label) label.textContent = "群发素材（微信素材库）";
        var box = document.createElement("div");
        box.className = "hm-wx-selectbox";
        box.innerHTML = '<span data-hm="wx-selected">不选素材</span><button type="button" class="btn secondary small" data-hm="wx-open-picker">选择素材</button><div class="hm-wx-picker" data-hm="wx-picker" hidden><div data-hm="wx-picker-grid"></div></div>';
        field.appendChild(box);
      }
    }
    root.addEventListener("click", function (event) {
      var tab = event.target.closest("[data-hm-ctab]");
      if (tab) { setCampaignTab(tab.getAttribute("data-hm-ctab")); return; }
      var selected = event.target.closest("[data-hm-wx-select]");
      if (selected) { selectCampaignMaterial(selected.getAttribute("data-hm-wx-select")); return; }
      if (event.target.closest('[data-hm="wx-open-picker"]')) {
        var picker = root.querySelector('[data-hm="wx-picker"]'); picker.hidden = !picker.hidden; renderCampaignMaterials(); return;
      }
      var move = event.target.closest("[data-hm-move]");
      if (move) { changeGroup(Number(move.getAttribute("data-id")), move.getAttribute("data-hm-move")); return; }
      if (event.target.closest('[data-hm="wx-pick"]')) root.querySelector('[data-hm="wx-file"]').click();
      if (event.target.closest('[data-hm="wx-desktop"]')) openDesktop("wechat", library);
      if (event.target.closest('[data-hm="wx-add-text"]')) addTextMaterial(library);
      if (event.target.closest('[data-hm="close"]')) closeDesktop();
      if (event.target.closest('[data-hm="import"]')) importDesktop();
    });
    root.querySelector('[data-hm="wx-file"]').addEventListener("change", async function (event) {
      var files = Array.from(event.target.files || []); event.target.value = ""; await uploadFiles(files, "wechat");
    });
    root.querySelector('[data-hm="wx-search"]').addEventListener("input", function (event) { state.wxSearch = event.target.value.trim().toLowerCase(); renderCampaignMaterials(); });
    bindDesktopModal(library);
    setCampaignTab("new");
    loadMaterials().catch(function () { /* 页面内已有错误提示 */ });
  }

  var observer = new MutationObserver(function () {
    var root = campaignRoot();
    if (root && !root.classList.contains("hidden") && root.querySelector("#campaignForm")) setupCampaign();
  });
  observer.observe(document.body, { childList: true, subtree: true });
  setupCampaign();
})();
