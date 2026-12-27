/* ==========================================================================
   HID 界面补丁 · hid-restore.js
   补的是 12-12 版砍掉的三块操作能力，全部在浏览器里「加法」实现：
     · 私信页：状态筛选 / 搜索 / 时间列 / 看对话抽屉
     · 画面页：接管、恢复自动、上滑、下滑、长按、粘贴、刷新、重连 + 操作日志
     · 接待页：搜索、阶段筛选、只看未闭环、折叠
   三条铁律：
     1. 不修改 app.js / app.css 一个字符，不改整体布局（抖音、小红书页零影响）
     2. 只往官方页面里插控件、做 DOM 过滤
     3. 命名空间统一 hr-*，不与官方类名冲突
   依赖：
     · 8787 主程序：/api/admin/inbox、/devices/{id}/manual|resume|manual-action|view|view-stop、/contacts
     · 8789 只读对话接口（_internal/extensions/dialogue_api.py）
   ========================================================================== */
(function () {
  "use strict";
  if (window.__HID_RESTORE__) return;
  window.__HID_RESTORE__ = "1";

  var DLG = location.protocol + "//" + location.hostname + ":8789";

  /* ------------------------------------------------------------------ 工具 */
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function api(url, opt) {
    var init = Object.assign({ credentials: "same-origin", headers: { "Content-Type": "application/json" } }, opt || {});
    return fetch(url, init).then(function (res) {
      return res.text().then(function (t) {
        var d = {};
        if (t) { try { d = JSON.parse(t); } catch (e) { d = { detail: t }; } }
        if (!res.ok) throw new Error(d.detail || ("HTTP " + res.status));
        return d;
      });
    });
  }
  var toastTimer = 0;
  function toast(msg, bad) {
    var el = $("#hrToast");
    if (!el) {
      el = document.createElement("div");
      el.id = "hrToast";
      document.body.appendChild(el);
    }
    el.className = bad ? "hr-toast bad show" : "hr-toast show";
    el.textContent = msg;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.className = "hr-toast"; }, 2600);
  }
  /* 库内时间是 UTC 无时区字符串，必须补 Z 再换算 */
  function localTime(s) {
    if (!s) return "-";
    var raw = String(s).replace(" ", "T").replace(/\.\d+$/, "") + "Z";
    var d = new Date(raw);
    if (isNaN(d.getTime())) return String(s);
    var p = function (n) { return (n < 10 ? "0" : "") + n; };
    return p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds());
  }
  function visible(page) { return !!page && !page.classList.contains("hidden"); }

  /* ------------------------------------------------------- 私信页：状态与渲染 */
  var inbox = { items: [], status: "", auto: true, loading: 0 };

  function inboxSkeleton() {
    return '<div class="hr-inbox" data-hr="inbox">'
      + '<div class="hr-bar">'
      + '<select data-hr="st"><option value="">全部状态</option>'
      + '<option value="queued">queued 待处理</option><option value="sent">sent 已发送</option>'
      + '<option value="manual">manual 转人工</option><option value="failed">failed 失败</option>'
      + '<option value="done">done 已完成</option></select>'
      + '<input data-hr="q" type="search" placeholder="搜联系人 / 内容 / 账号" />'
      + '<button class="btn small secondary" data-hr="refresh" type="button">刷新</button>'
      + '<label class="hr-auto"><input type="checkbox" data-hr="auto" checked /> 5 秒自动刷新</label>'
      + '<span class="hr-count" data-hr="count"></span>'
      + '</div>'
      + '<div data-hr="list" class="hr-list"></div>'
      + '</div>';
  }

  function paintInbox(host) {
    var root = host || $('[data-hr="inbox"]');
    if (!root) return;
    var list = $('[data-hr="list"]', root);
    var st = $('[data-hr="st"]', root).value;
    var q = ($('[data-hr="q"]', root).value || "").trim().toLowerCase();
    var rows = inbox.items.filter(function (it) {
      if (st && String(it.status) !== st) return false;
      if (q) {
        var hay = [it.contact, it.text, it.account_key, it.kind, it.status].join(" ").toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      return true;
    });
    $('[data-hr="count"]', root).textContent = "共 " + inbox.items.length + " 条，当前显示 " + rows.length + " 条";
    if (!rows.length) {
      list.innerHTML = '<div class="card muted">没有符合条件的来信。</div>';
      return;
    }
    list.innerHTML = '<table><thead><tr>'
      + '<th style="width:132px">时间</th><th style="width:118px">账号</th><th style="width:150px">联系人</th>'
      + '<th style="width:70px">类型</th><th>内容</th><th style="width:96px">状态</th><th style="width:92px">操作</th>'
      + '</tr></thead><tbody>'
      + rows.map(function (it) {
        return '<tr>'
          + '<td class="muted">' + esc(localTime(it.created_at)) + '</td>'
          + '<td class="muted">' + esc(it.account_key || "-") + '</td>'
          + '<td><b>' + esc(it.contact || "-") + '</b></td>'
          + '<td>' + esc(it.kind || "-") + '</td>'
          + '<td>' + esc(it.text || "") + '</td>'
          + '<td><span class="chip">' + esc(it.status || "-") + '</span></td>'
          + '<td><button class="btn mini secondary" data-hr-dlg="' + it.id + '" type="button">看对话</button></td>'
          + '</tr>';
      }).join("")
      + '</tbody></table>';
    $$('[data-hr-dlg]', list).forEach(function (btn) {
      btn.addEventListener("click", function () {
        var id = Number(btn.dataset.hrDlg);
        var item = inbox.items.filter(function (x) { return x.id === id; })[0];
        if (item) openDrawer(item);
      });
    });
  }

  function loadInbox() {
    inbox.loading = Date.now();
    /* 8789 只读接口带 created_at（主程序 /inbox 不返回时间）；服务没起就回退主程序 */
    return fetch(DLG + "/inbox?limit=1000", { credentials: "omit" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (data) {
        if (!data || !data.items) throw new Error("空返回");
        inbox.items = data.items.slice().sort(function (a, b) {
          return String(b.created_at || "").localeCompare(String(a.created_at || ""));
        });
        paintInbox();
      })
      .catch(function () {
        return api("/api/admin/inbox").then(function (data) {
          inbox.items = (data.items || []).slice().sort(function (a, b) { return (b.id || 0) - (a.id || 0); });
          paintInbox();
        });
      })
      .catch(function (e) {
        var root = $('[data-hr="inbox"]');
        if (root) $('[data-hr="list"]', root).innerHTML = '<div class="card hr-err">来信读取失败：' + esc(e.message) + '</div>';
      });
  }

  function bindInbox(root) {
    $('[data-hr="st"]', root).addEventListener("change", function (e) { inbox.status = e.target.value; paintInbox(); });
    $('[data-hr="q"]', root).addEventListener("input", function () { paintInbox(); });
    $('[data-hr="refresh"]', root).addEventListener("click", function () { loadInbox(); toast("已刷新来信"); });
    $('[data-hr="auto"]', root).addEventListener("change", function (e) { inbox.auto = e.target.checked; });
  }

  function ensureInbox() {
    var page = $("#page-inbox");
    if (!visible(page)) return;
    if (page.querySelector('[data-hr="inbox"]')) return;
    page.innerHTML = inboxSkeleton();
    bindInbox(page);
    loadInbox();
  }

  /* ------------------------------------------------------------ 对话抽屉 */
  function closeDrawer() {
    var mask = $("#hrMask"), drawer = $("#hrDrawer");
    if (mask) mask.remove();
    if (drawer) drawer.remove();
  }

  function openDrawer(item) {
    closeDrawer();
    var mask = document.createElement("div");
    mask.id = "hrMask";
    mask.className = "hr-mask";
    mask.addEventListener("click", closeDrawer);

    var drawer = document.createElement("aside");
    drawer.id = "hrDrawer";
    drawer.className = "hr-drawer";
    drawer.innerHTML = '<div class="hr-drawer-head">'
      + '<div><b>' + esc(item.contact || "未知联系人") + '</b>'
      + '<div class="muted">' + esc(item.account_key || "-") + ' · ' + esc(localTime(item.created_at)) + '</div></div>'
      + '<button class="btn small secondary" type="button" data-hr-close>关闭</button>'
      + '</div>'
      + '<div class="hr-drawer-body" data-hr-body><div class="muted">读取中…</div></div>'
      + '<div class="hr-drawer-foot muted" data-hr-foot></div>';
    document.body.appendChild(mask);
    document.body.appendChild(drawer);
    $("[data-hr-close]", drawer).addEventListener("click", closeDrawer);

    var url = DLG + "/dialogue?account_key=" + encodeURIComponent(item.account_key || "")
      + "&contact=" + encodeURIComponent(item.contact || "")
      + "&anchor=" + encodeURIComponent(item.created_at || "")
      + "&limit=150&hours=6";

    fetch(url, { credentials: "omit" }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (data) {
      var body = $('[data-hr-body]', drawer);
      var items = (data.items || []);
      if (!items.length) {
        body.innerHTML = '<div class="muted">没有查到对话记录。</div>';
        return;
      }
      body.innerHTML = items.map(function (m) {
        var mine = m.role === "out";
        var src = m.source ? '<span class="chip hr-src">' + esc(m.source) + '</span>' : "";
        return '<div class="hr-msg ' + (mine ? "out" : "in") + '">'
          + '<div class="hr-bubble">' + esc(m.text || "") + '</div>'
          + '<div class="hr-meta">' + esc(localTime(m.created_at)) + src + '</div>'
          + '</div>';
      }).join("");
      $('[data-hr-foot]', drawer).textContent = "数据源：8789 只读接口 · 模式 " + (data.mode || "-")
        + (data.note ? " · " + data.note : "");
      body.scrollTop = body.scrollHeight;
    }).catch(function (e) {
      var body = $('[data-hr-body]', drawer);
      body.innerHTML = '<div class="hr-err">读不到对话：' + esc(e.message)
        + '<br><span class="muted">如果提示 Failed to fetch，说明 8789 只读对话服务没启动。</span></div>';
    });
  }

  /* ------------------------------------------------------------ 画面操作台 */
  function liveDeviceId() {
    var sel = $("#liveForm select[name=device_id]");
    return sel ? Number(sel.value || 0) : 0;
  }

  function liveLog(bar, text, bad) {
    var box = $('[data-hr="log"]', bar);
    if (!box) return;
    var p = document.createElement("div");
    p.className = bad ? "hr-logline bad" : "hr-logline";
    p.textContent = localTime(new Date().toISOString().replace("T", " ").replace("Z", "")) + "　" + text;
    box.insertBefore(p, box.firstChild);
    while (box.childNodes.length > 40) box.removeChild(box.lastChild);
  }

  function manualAction(dev, payload) {
    return api("/api/admin/devices/" + dev + "/manual-action", { method: "POST", body: JSON.stringify(payload) });
  }

  function ensureLive() {
    var page = $("#page-live");
    if (!visible(page)) return;
    if (!page.querySelector("#liveImage")) return;
    if (page.querySelector('[data-hr="liveops"]')) return;

    var bar = document.createElement("div");
    bar.className = "hr-liveops";
    bar.setAttribute("data-hr", "liveops");
    bar.innerHTML = ''
      + '<div class="hr-alert" data-hr="alert" hidden></div>'
      + '<div class="hr-ops">'
      + '<button class="btn small" data-hr-act="manual" type="button">接管</button>'
      + '<button class="btn small secondary" data-hr-act="resume" type="button">恢复自动</button>'
      + '<button class="btn small secondary" data-hr-act="up" type="button">上滑·下一屏</button>'
      + '<button class="btn small secondary" data-hr-act="down" type="button">下滑·上一屏</button>'
      + '<button class="btn small secondary" data-hr-act="long" type="button">长按上次位置</button>'
      + '<button class="btn small secondary" data-hr-act="view" type="button">刷新画面</button>'
      + '<button class="btn small secondary" data-hr-act="reconnect" type="button">重连画面</button>'
      + '</div>'
      + '<div class="hr-ops">'
      + '<span class="hr-tip">坐标 x/y 为 0~1 比例，默认中心。也可直接点画面 = 轻点。</span>'
      + '<input data-hr="x" type="number" step="0.01" min="0" max="1" value="0.5" class="hr-num" />'
      + '<input data-hr="y" type="number" step="0.01" min="0" max="1" value="0.5" class="hr-num" />'
      + '<input data-hr="text" type="text" placeholder="要粘贴的文字" class="hr-text" />'
      + '<button class="btn small" data-hr-act="paste" type="button">粘贴文字</button>'
      + '</div>'
      + '<div class="hr-logbox" data-hr="log"></div>';

    var anchor = page.querySelector("#liveForm") || page.querySelector("#liveImage");
    if (anchor && anchor.parentNode === page) anchor.insertAdjacentElement("afterend", bar);
    else page.insertBefore(bar, page.firstChild);

    var last = { x: 0.5, y: 0.5 };
    $$('[data-hr-act]', bar).forEach(function (btn) {
      btn.addEventListener("click", function () {
        act(btn.dataset.hrAct, bar, last);
      });
    });
    var img = page.querySelector("#liveImage");
    if (img) {
      img.addEventListener("click", function (ev) {
        var dev = liveDeviceId();
        if (!dev) return toast("先选设备", true);
        var r = img.getBoundingClientRect();
        if (!r.width || !r.height) return;
        var x = (ev.clientX - r.left) / r.width;
        var y = (ev.clientY - r.top) / r.height;
        last.x = Math.min(1, Math.max(0, x));
        last.y = Math.min(1, Math.max(0, y));
        $('[data-hr="x"]', bar).value = last.x.toFixed(3);
        $('[data-hr="y"]', bar).value = last.y.toFixed(3);
        manualAction(dev, { action: "tap", x: last.x, y: last.y })
          .then(function () { liveLog(bar, "轻点 (" + last.x.toFixed(2) + "," + last.y.toFixed(2) + ") 已下发"); })
          .catch(function (e) { liveLog(bar, "轻点失败：" + e.message, true); toast(e.message, true); });
      });
    }
    refreshLiveAlert(bar);
  }

  function act(name, bar, last) {
    var dev = liveDeviceId();
    if (!dev) return toast("先选设备", true);
    var x = Number($('[data-hr="x"]', bar).value || 0.5);
    var y = Number($('[data-hr="y"]', bar).value || 0.5);
    var text = ($('[data-hr="text"]', bar).value || "").trim();
    last = last || { x: 0.5, y: 0.5 };

    var task;
    if (name === "manual") task = api("/api/admin/devices/" + dev + "/manual", { method: "POST", body: "{}" });
    else if (name === "resume") task = api("/api/admin/devices/" + dev + "/resume", { method: "POST", body: "{}" });
    else if (name === "up") task = manualAction(dev, { action: "swipe", x: 0.5, y: 0.78, x2: 0.5, y2: 0.28, hold_ms: 320 });
    else if (name === "down") task = manualAction(dev, { action: "swipe", x: 0.5, y: 0.28, x2: 0.5, y2: 0.78, hold_ms: 320 });
    else if (name === "long") task = manualAction(dev, { action: "long_press", x: last.x, y: last.y, hold_ms: 700 });
    else if (name === "paste") {
      if (!text) return toast("先在输入框写要粘贴的文字", true);
      task = manualAction(dev, { action: "paste", text: text });
    } else if (name === "view") task = api("/api/admin/devices/" + dev + "/view", { method: "POST", body: JSON.stringify({ minutes: 10 }) });
    else if (name === "reconnect") {
      task = api("/api/admin/devices/" + dev + "/view-stop", { method: "POST", body: "{}" })
        .then(function () { return api("/api/admin/devices/" + dev + "/view", { method: "POST", body: JSON.stringify({ minutes: 10 }) }); });
    } else return;

    task.then(function () {
      liveLog(bar, name + " 已下发");
      toast(name + " 已下发");
      if (name === "manual" || name === "resume") setTimeout(function () { refreshLiveAlert(bar); }, 600);
    }).catch(function (e) {
      liveLog(bar, name + " 失败：" + e.message, true);
      toast(e.message, true);
    });
  }

  function refreshLiveAlert(bar) {
    var box = $('[data-hr="alert"]', bar);
    if (!box) return;
    api("/api/admin/devices").then(function (data) {
      var list = data.items || data.devices || [];
      var id = liveDeviceId();
      var dev = list.filter(function (d) { return Number(d.id) === id; })[0];
      if (!dev) { box.hidden = true; return; }
      var manual = String(dev.control_mode || "").toLowerCase() === "manual";
      box.hidden = false;
      box.className = manual ? "hr-alert warn" : "hr-alert ok";
      box.textContent = manual
        ? "该设备当前是「人工接管」：自动接待已停，画面按钮可直接操作。"
        : "该设备当前是「自动」：要点画面按钮，先按「接管」。";
    }).catch(function () { box.hidden = true; });
  }

  /* ------------------------------------------------------------ 接待状态增强 */
  function recBar() {
    var page = $("#page-recruiting");
    if (!visible(page)) return null;
    var tbl = page.querySelector("#contactStateTable");
    if (!tbl) return null;
    var host = tbl.parentNode;
    var bar = host.querySelector('[data-hr="recbar"]');
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "hr-recbar";
      bar.setAttribute("data-hr", "recbar");
      bar.innerHTML = ''
        + '<input data-hr="rq" type="search" placeholder="搜联系人 / 城市 / 门店" />'
        + '<select data-hr="rstage"><option value="">全部阶段</option></select>'
        + '<label class="hr-auto"><input type="checkbox" data-hr="open" /> 只看未闭环</label>'
        + '<label class="hr-auto"><input type="checkbox" data-hr="fold" checked /> 每阶段只显示前 5 条</label>'
        + '<button class="btn small secondary" data-hr="rexpand" type="button">全部展开</button>'
        + '<span class="hr-count" data-hr="rcount"></span>';
      host.insertBefore(bar, tbl);
      bindRec(bar);
    }
    return { bar: bar, tbl: tbl };
  }

  function bindRec(bar) {
    var reapply = function () { applyRec(); };
    $('[data-hr="rq"]', bar).addEventListener("input", reapply);
    $('[data-hr="rstage"]', bar).addEventListener("change", reapply);
    $('[data-hr="open"]', bar).addEventListener("change", reapply);
    $('[data-hr="fold"]', bar).addEventListener("change", reapply);
    $('[data-hr="rexpand"]', bar).addEventListener("click", function () {
      var fold = $('[data-hr="fold"]', bar);
      fold.checked = !fold.checked;
      applyRec();
    });
  }

  function applyRec() {
    var ctx = recBar();
    if (!ctx) return;
    var bar = ctx.bar, tbl = ctx.tbl;
    var q = ($('[data-hr="rq"]', bar).value || "").trim().toLowerCase();
    var stage = $('[data-hr="rstage"]', bar).value;
    var onlyOpen = $('[data-hr="open"]', bar).checked;
    var fold = $('[data-hr="fold"]', bar).checked;
    var rows = $$("tbody tr", tbl);
    var stages = {};
    rows.forEach(function (tr) {
      var chip = tr.querySelector("td:nth-child(3) .chip");
      var s = chip ? chip.textContent.trim() : "-";
      stages[s] = 1;
    });
    var sel = $('[data-hr="rstage"]', bar);
    var keep = sel.value;
    var opts = Object.keys(stages).sort();
    if (sel.dataset.built !== opts.join("|")) {
      sel.innerHTML = '<option value="">全部阶段</option>' + opts.map(function (s) {
        return '<option value="' + esc(s) + '">' + esc(s) + '</option>';
      }).join("");
      sel.value = keep && stages[keep] ? keep : "";
      sel.dataset.built = opts.join("|");
    }

    var shown = 0, hiddenByFold = 0, seen = {};
    rows.forEach(function (tr) {
      var hay = tr.textContent.toLowerCase();
      var chip = tr.querySelector("td:nth-child(3) .chip");
      var s = chip ? chip.textContent.trim() : "-";
      var closed = tr.textContent.indexOf("已闭环") >= 0;
      var ok = true;
      if (q && hay.indexOf(q) < 0) ok = false;
      if (stage && s !== stage) ok = false;
      if (onlyOpen && closed) ok = false;
      if (!ok) { tr.style.display = "none"; return; }
      seen[s] = (seen[s] || 0) + 1;
      if (fold && seen[s] > 5) { tr.style.display = "none"; hiddenByFold++; return; }
      tr.style.display = "";
      shown++;
    });
    $('[data-hr="rcount"]', bar).textContent = "显示 " + shown + " 条"
      + (hiddenByFold ? "（另有 " + hiddenByFold + " 条被折叠）" : "");
  }

  /* ------------------------------------------------------------ 调度 */
  var tickCount = 0;
  function tick() {
    ensureInbox();
    ensureLive();
    if (tickCount++ % 2 === 0) applyRec();
  }

  var inboxRaf = 0;
  function watchInbox() {
    var page = $("#page-inbox");
    if (!page) return;
    new MutationObserver(function () {
      if (inboxRaf) return;
      inboxRaf = requestAnimationFrame(function () {
        inboxRaf = 0;
        ensureInbox();
      });
    }).observe(page, { childList: true });
  }

  function watchContacts() {
    var host = document.body;
    new MutationObserver(function () {
      if (!visible($("#page-recruiting"))) return;
      if (!recBar()) return;
      // 官方重写表格后，工具条还在，只需重新应用过滤
      if (document.body.dataset.hrRecBusy) return;
      document.body.dataset.hrRecBusy = "1";
      setTimeout(function () {
        document.body.dataset.hrRecBusy = "";
        applyRec();
      }, 60);
    }).observe(host, { childList: true, subtree: true });
  }

  function boot() {
    watchInbox();
    watchContacts();
    setInterval(tick, 700);
    setInterval(function () {
      if (!inbox.auto) return;
      if (!visible($("#page-inbox"))) return;
      if (Date.now() - inbox.loading < 4500) return;
      loadInbox();
    }, 5000);
    tick();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
