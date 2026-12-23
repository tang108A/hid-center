/* HID 实时画面安全锁：旧帧禁点、指令互斥、回执后等新帧、当前任务联动。 */
(function () {
  "use strict";
  if (window.__HID_LIVE_GUARD__) return;
  window.__HID_LIVE_GUARD__ = "1";

  var nativeFetch = window.fetch.bind(window);
  var pending = {};
  var minFrame = {};
  var lastAction = {};
  var watch = { active: false, device: 0, frameMs: 0, checking: false, task: "" };
  var MAX_AGE = 5000;
  var MIN_GAP = 800;

  function root() { return document.getElementById("page-live"); }
  function visible() { var page = root(); return page && !page.classList.contains("hidden"); }
  function selectedDevice() {
    var form = document.getElementById("liveForm");
    return form ? Number(form.elements.device_id.value || 0) : 0;
  }
  function notify(message) {
    if (typeof window.toast === "function") window.toast(message);
    else console.info("[画面安全]", message);
  }
  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  // 只观察指令状态，不修改请求与响应；手机动作仍由原页面发送。
  window.fetch = function (input, init) {
    var method = String((init && init.method) || (input && input.method) || "GET").toUpperCase();
    var raw = typeof input === "string" ? input : (input && input.url) || "";
    var url;
    try { url = new URL(raw, location.origin); } catch (_) { url = null; }
    var match = url && url.origin === location.origin && method === "POST"
      ? url.pathname.match(/^\/api\/admin\/devices\/(\d+)\/manual-action$/) : null;
    if (!match) return nativeFetch(input, init);
    var id = Number(match[1]);
    var started = Date.now();
    pending[id] = (pending[id] || 0) + 1;
    lastAction[id] = started;
    minFrame[id] = started;
    paint();
    return nativeFetch(input, init).then(function (response) {
      if (!response.ok) minFrame[id] = 0;
      return response;
    }).catch(function (error) {
      minFrame[id] = 0;
      throw error;
    }).finally(function () {
      pending[id] = Math.max(0, (pending[id] || 1) - 1);
      paint();
    });
  };

  function canOperate(id) {
    if (!watch.active || !id || id !== watch.device) return { ok: false, reason: "先开始看画面，并等收到最新帧" };
    if ((pending[id] || 0) > 0) return { ok: false, reason: "上一条指令还没有回执，已阻止连点" };
    if (Date.now() - (lastAction[id] || 0) < MIN_GAP) return { ok: false, reason: "操作间隔太短，请稍候" };
    if (!watch.frameMs || Date.now() - watch.frameMs > MAX_AGE) return { ok: false, reason: "画面超过 5 秒未更新，已禁止点按" };
    if (watch.frameMs < (minFrame[id] || 0)) return { ok: false, reason: "正在等操作后的新画面，确认变化前不能继续点" };
    var state = document.getElementById("liveState");
    if (!state || state.textContent.indexOf("已接管") < 0) return { ok: false, reason: "先接管这台手机，避免与自动任务抢操作" };
    return { ok: true, reason: "可操作" };
  }
  function block(event, message) {
    event.preventDefault();
    event.stopImmediatePropagation();
    notify(message);
    paint();
  }
  ["pointerdown", "pointerup"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      if (!visible() || event.target.id !== "liveImage" || (event.button && event.button !== 0)) return;
      var verdict = canOperate(selectedDevice());
      if (!verdict.ok) block(event, verdict.reason);
    }, true);
  });
  document.addEventListener("click", function (event) {
    if (!visible()) return;
    var quick = event.target.closest("[data-quick]");
    if (quick && quick.dataset.quick !== "shot") {
      var verdict = canOperate(selectedDevice());
      if (!verdict.ok) block(event, verdict.reason);
      return;
    }
    if (event.target.closest('[data-hlg="tasks"]')) {
      if (typeof window.openPage === "function") window.openPage("tasks");
    }
  }, true);
  document.addEventListener("submit", function (event) {
    if (event.target.id !== "liveForm") return;
    watch.device = selectedDevice();
    watch.active = true;
    watch.frameMs = 0;
    minFrame[watch.device] = Date.now(); // 旧磁盘帧不能用于首次点按
    loadTask(); paint();
  }, true);
  document.addEventListener("change", function (event) {
    if (!visible() || !event.target.closest("#liveForm") || event.target.name !== "device_id") return;
    watch.device = selectedDevice();
    watch.frameMs = 0;
    minFrame[watch.device] = Date.now();
    loadTask(); paint();
  }, true);
  document.addEventListener("click", function (event) {
    if (!visible()) return;
    if (event.target.closest("#liveStop")) {
      watch.active = false; watch.frameMs = 0; paint();
    } else if (event.target.closest("#liveAlertFix")) {
      watch.active = true; watch.device = selectedDevice(); watch.frameMs = 0;
      minFrame[watch.device] = Date.now(); paint();
    }
  }, true);

  async function checkFrame() {
    if (!watch.active || !watch.device || !visible() || document.hidden || watch.checking) return;
    watch.checking = true;
    try {
      var response = await nativeFetch("/api/admin/devices/" + watch.device + "/live", {
        method: "HEAD", cache: "no-store", credentials: "same-origin"
      });
      if (response.status === 405 || response.status === 501) {
        response = await nativeFetch("/api/admin/devices/" + watch.device + "/live", { cache: "no-store", credentials: "same-origin" });
      }
      if (!response.ok) {
        watch.frameMs = 0;
      } else {
        var now = Date.now();
        var modified = Date.parse(response.headers.get("Last-Modified") || "");
        var serverNow = Date.parse(response.headers.get("Date") || "") || now;
        if (!modified) watch.frameMs = 0; // 无法证明新鲜度时保持禁点
        else {
          var adjusted = now - Math.max(0, serverNow - modified);
          watch.frameMs = Math.max(watch.frameMs || 0, adjusted);
        }
      }
    } catch (_) {
      // 单次网络异常保留上一轮时间；超过 5 秒自然会锁住。
    } finally {
      watch.checking = false;
      paint();
    }
  }
  async function loadTask() {
    watch.task = "";
    var id = watch.device;
    if (!id) { paint(); return; }
    try {
      var response = await nativeFetch("/api/admin/tasks", { credentials: "same-origin" });
      if (!response.ok) return;
      var data = await response.json();
      var rows = Array.isArray(data) ? data : (data.items || data.tasks || []);
      var active = rows.filter(function (task) {
        return Number(task.device_id) === id && !["done", "success", "stopped", "cancelled", "failed"].includes(String(task.status || ""));
      });
      var task = active[0];
      watch.task = task ? ("当前任务 #" + task.id + " · " + (task.name || task.action || task.kind || "自动任务") + " · " + (task.status || "进行中")) : "当前设备没有进行中的自动任务";
    } catch (_) { watch.task = "任务状态暂时读取失败"; }
    if (watch.device === id) paint();
  }
  function ensure() {
    var page = root();
    var form = document.getElementById("liveForm");
    if (!page || !form) return;
    if (!page.querySelector('[data-hlg="status"]')) {
      var box = document.createElement("div");
      box.className = "hlg-status";
      box.setAttribute("data-hlg", "status");
      form.after(box);
      paint();
    }
    if (page.classList.contains("hidden") && watch.active) {
      watch.active = false; watch.frameMs = 0;
    }
  }
  function paint() {
    var page = root();
    var box = page && page.querySelector('[data-hlg="status"]');
    if (!box) return;
    var id = selectedDevice();
    var verdict = canOperate(id);
    var age = watch.frameMs ? Math.max(0, Math.floor((Date.now() - watch.frameMs) / 1000)) : null;
    var frameText = age === null ? "尚未确认新帧" : "画面 " + age + " 秒前更新";
    box.className = "hlg-status " + (verdict.ok ? "ok" : "locked");
    box.innerHTML = '<div><b>' + (verdict.ok ? "安全锁已核对，可以操作" : "安全锁已锁定") + '</b><span>设备 #' + esc(id || "—") + " · " + esc(frameText) + " · " + esc(verdict.reason) + '</span><small>' + esc(watch.task || "开始看画面后读取当前任务；手动操作前必须接管") + '</small></div><button type="button" class="btn secondary small" data-hlg="tasks">查看任务</button>';
    page.classList.toggle("hlg-locked", !verdict.ok);
  }

  var observer = new MutationObserver(ensure);
  observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  setInterval(function () { ensure(); checkFrame(); if (visible()) paint(); }, 1000);
  ensure();
})();
