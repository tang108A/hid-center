
(function () {
  "use strict";
  if (window.__HID_PUBLISH_GUARD__) return;
  window.__HID_PUBLISH_GUARD__ = "1";
  var BASE = location.protocol + "//" + location.hostname + ":8788/publish-ext";
  var panels = {};

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function notify(message) { if (typeof window.toast === "function") window.toast(message); }
  async function api(path, options) {
    var response = await fetch(BASE + path, Object.assign({ credentials: "include", headers: { "Content-Type": "application/json" } }, options || {}));
    var text = await response.text(); var data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { detail: text }; }
    if (!response.ok) throw new Error(data.detail || ("发布状态服务 HTTP " + response.status));
    return data;
  }
  function token() { return window.crypto && crypto.randomUUID ? crypto.randomUUID() : "dry-" + Date.now() + "-" + Math.random().toString(16).slice(2); }
  function stateName(state) {
    return { prepared:"已准备 · 未提交", queued: "排队", preparing: "预检", ready_to_publish: "待发布动作", publishing: "发布动作登记", verifying: "核验中", simulated: "离线演练完成", verified: "真实作品已核验", unknown: "结果不明", review: "需人工复核", cancelled: "已取消", failed: "失败" }[state] || state;
  }
  function deviceOptions(multiple) {
    return Array.from({ length: 10 }, function (_, index) {
      var id = index + 1;
      return '<option value="' + id + '">手机' + id + (id > 4 ? "（待接入）" : "") + "</option>";
    }).join("");
  }
  function jobRow(job) {
    return '<article class="hpp-job"><div><b>#' + esc(job.job_id.slice(0, 8)) + ' · 手机' + job.device_id + '</b>' +
      '<span class="hpp-chip ' + esc(job.state) + '">' + esc(stateName(job.state)) + '</span></div>' +
      '<p>' + esc(job.note) + (job.error ? " · " + esc(job.error) : "") + '</p>' +
      '<small>尝试次数 ' + job.publish_attempted + ' · ' + esc(job.created_at) + (job.batch_id ? ' · 排程 ' + esc(job.batch_id.slice(0, 8)) : "") + '</small></article>';
  }
  async function refresh(platform) {
    var panel = panels[platform];
    if (!panel || !panel.isConnected) return;
    try {
      var data = await api("/jobs?platform=" + platform + "&limit=12");
      panel.querySelector(".hpp-list").innerHTML = (data.items || []).map(jobRow).join("") || '<div class="hpp-empty">还没有离线演练记录。</div>';
    } catch (error) { panel.querySelector(".hpp-list").innerHTML = '<div class="hpp-error">' + esc(error.message) + "</div>"; }
  }
  async function createSingle(platform) {
    var panel = panels[platform];
    try {
      await api("/jobs", { method: "POST", body: JSON.stringify({
        platform: platform, device_id: Number(panel.querySelector('[data-hpp="device"]').value),
        draft_id: Number(panel.querySelector('[data-hpp="draft"]').value || 0), mode: "dry_run",
        client_token: token()
      }) });
      notify("已创建离线演练，不会操作手机"); await refresh(platform);
    } catch (error) { notify(error.message); }
  }
  async function createBatch(platform) {
    var panel = panels[platform];
    var selected = Array.from(panel.querySelector('[data-hpp="batch-devices"]').selectedOptions).map(function (option) { return Number(option.value); });
    if (!selected.length) { notify("请选择至少一台离线演练手机"); return; }
    try {
      await api("/batches", { method: "POST", body: JSON.stringify({
        platform: platform, items: selected.map(function (id) { return { device_id: id, draft_id: 0 }; }),
        stagger_min: Number(panel.querySelector('[data-hpp="stagger"]').value || 5), mode: "dry_run", client_token: token()
      }) });
      notify("离线多机排程已创建，不会操作手机"); await refresh(platform);
    } catch (error) { notify(error.message); }
  }
  function ensure(platform) {
    var root = document.getElementById("page-" + platform);
    if (!root || root.classList.contains("hidden") || panels[platform] && panels[platform].isConnected) return;
    var panel = document.createElement("section");
    panel.className = "panel hpp-panel";
    panel.innerHTML = '<h2 class="hpp-title">发布状态机与多机排程 · 离线演练</h2>' +
      '<div class="hpp-warning">这里只验证设备锁、最多一次尝试、结果不明转人工和排程。终态 simulated 不表示已发布；真实单次验收请去“内容发布 → 定时发布 → 立即试运行”，每日真实循环仍封锁。</div>' +
      '<div class="hpp-grid"><section><h3>单机离线演练</h3><div class="hpp-form"><label>手机<select data-hpp="device">' + deviceOptions(false) + '</select></label>' +
      '<label>草稿编号（可空）<input data-hpp="draft" type="number" min="0" placeholder="0"></label></div>' +
      '<button type="button" class="btn small" data-hpp="start-single">开始离线演练</button></section>' +
      '<section><h3>多机离线排程</h3><div class="hpp-form"><label>手机（可多选）<select data-hpp="batch-devices" multiple>' + deviceOptions(true) + '</select></label>' +
      '<label>间隔（分钟）<input data-hpp="stagger" type="number" min="0" max="1440" step="0.1" value="5"></label></div>' +
      '<button type="button" class="btn small secondary" data-hpp="start-batch">创建离线排程</button></section></div>' +
      '<div class="hpp-list"></div>';
    root.insertBefore(panel, root.children[1] || null);
    panels[platform] = panel;
    refresh(platform);
  }
  document.addEventListener("click", function (event) {
    var single = event.target.closest('[data-hpp="start-single"]');
    var batch = event.target.closest('[data-hpp="start-batch"]');
    if (!single && !batch) return;
    var panel = (single || batch).closest(".hpp-panel");
    var platform = panel.closest("#page-douyin") ? "douyin" : "xhs";
    if (single) createSingle(platform); else createBatch(platform);
  });
  new MutationObserver(function () { ensure("douyin"); ensure("xhs"); }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  setInterval(function () { ["douyin", "xhs"].forEach(function (platform) {
    var panel = panels[platform];
    if (panel && panel.isConnected && !panel.closest("#page-" + platform).classList.contains("hidden") && !document.hidden) refresh(platform);
  }); }, 3000);
  ensure("douyin"); ensure("xhs");
})();
