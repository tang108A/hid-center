/* ==========================================================================
   HID 三平台指挥舱 · 三栏 + 驾驶舱（运行时注入，不修改 app.js）
   文件：hid-deck.js
   为什么这样做：
     app.js / app.css / index.html 是师傅每次发版都会覆盖的官方文件。
     这里用「运行时注入」——只在 index.html 里挂两行引用，其余全部在浏览器里
     动态拼装。师傅下次覆盖 app.js/app.css，本文件照旧生效，不会丢功能。
     真的连 index.html 都被覆盖了，跑一次 hid-deck-install.py 就恢复。
   依赖：/api/admin/dashboard  devices  inbox  campaigns  queue  tasks
         logs  runtime  recruiting  + pause-all / devices/{id}/manual|resume
   ========================================================================== */
(function () {
  "use strict";
  if (window.__HID_DECK__) return;          // 防重复注入
  window.__HID_DECK__ = "1";

  /* ---------------------------------------------------------------- 工具 */
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const esc = (v) => String(v == null ? "" : v)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

  async function api(url, opt) {
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      ...(opt || {}),
    });
    const text = await res.text();
    let data = {};
    if (text) { try { data = JSON.parse(text); } catch { data = { detail: text }; } }
    if (!res.ok) throw new Error(data.detail || ("HTTP " + res.status));
    return data;
  }

  /* --------------------------------------------------- 页面跳转（唯一入口）

     中控有两类页面，路径完全不同，混用就出事：
       原生 13 页  → app.js 的 openPage(name)，pages / titles 里都有
       抖音 / 小红书 → 外挂页，只有 sci-fx.js 的 openExtPage() 会渲染内容

     12-11 我图省事，卡片统一调 openPage("douyin")，结果是必然白屏：
       openPage 遍历 pages（13 个原生页）全加 hidden，douyin 不在 pages 里，
       #page-douyin 保持隐藏 → 全屏空白；紧接着 titles["douyin"] 是 undefined，
       标题直接显示 "undefined"。

     正确做法不是复制 openExtPage 的逻辑（它是 IIFE 内部函数、没挂 window），
     而是去「点官方那个按钮」—— 一条路径，永远不用同步两份代码。            */
  function goPage(name) {
    if (name === "douyin" || name === "xhs") {
      const ext = document.querySelector('.mode-btn[data-ext-page="' + name + '"]');
      if (ext) {
        ext.click();
        // sci-fx 每次进页会重写 innerHTML，我们的板子面板会被冲掉 → 立刻补回
        setTimeout(installBoardPanels, 80);
        setTimeout(installBoardPanels, 400);
        setTimeout(installBoardPanels, 1200);
        return true;
      }
    }
    if (typeof window.openPage === "function") {
      window.openPage(name).catch(function () {});
      return true;
    }
    return false;
  }

  /* 从抖音/小红书外挂页回驾驶舱时，顶栏还高亮着「抖音矩阵」、子导航被 ext-mode 藏空了。
     这里把顶栏复位成「态势监控」，和驾驶舱的语义一致。 */
  function resetTopNav() {
    $$(".mode-btn").forEach(function (b) {
      b.classList.toggle("active", b.dataset.group === "monitor");
    });
    const sw = $("#subbarWrap");
    if (sw) sw.classList.remove("ext-mode");
    $$(".subnav button").forEach(function (b) {
      b.classList.toggle("group-hidden", b.dataset.group !== "monitor");
    });
  }

  /* 中控的时间字段是 UTC 无时区字符串。
     12-11 我就是在这里算错的（拿本地时间减 UTC，每台都「晚了 8 小时」）。
     所以这里只有一个入口，强制补 Z 再比。 */
  function agoText(iso) {
    if (!iso) return "从未上报";
    const raw = String(iso).trim();
    const t = Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(raw) ? raw : raw.replace(" ", "T") + "Z");
    if (!Number.isFinite(t)) return "时间无效";
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 60) return Math.floor(s) + " 秒前";
    if (s < 3600) return Math.floor(s / 60) + " 分钟前";
    if (s < 86400) return Math.floor(s / 3600) + " 小时前";
    return Math.floor(s / 86400) + " 天前";
  }
  const FRESH = 120;                                       // 心跳新鲜阈值（秒）
  function beatAge(iso) {
    if (!iso) return null;
    const raw = String(iso).trim();
    const t = Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(raw) ? raw : raw.replace(" ", "T") + "Z");
    return Number.isFinite(t) ? (Date.now() - t) / 1000 : null;
  }

  function hhmm(iso) {
    if (!iso) return "--:--";
    const raw = String(iso).trim();
    const t = Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(raw) ? raw : raw.replace(" ", "T") + "Z");
    if (!Number.isFinite(t)) return "--:--";
    const d = new Date(t);
    return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  }

  function toneOf(name) {
    const s = String(name || "");
    if (/小红书|xhs/i.test(s)) return "xhs";
    if (/抖音|douyin|dy/i.test(s)) return "dy";
    return "wx";
  }

  /* ---------------------------------------------------- 一、三栏骨架注入 */
  function buildShell() {
    if ($(".hd-body")) return true;
    const view = $("#appView");
    const main = $(".deck-main");
    if (!view || !main || !main.parentNode) return false;

    const body = document.createElement("div");
    body.className = "hd-body";
    main.parentNode.insertBefore(body, main);
    body.appendChild(main);

    const left = document.createElement("aside");
    left.className = "hd-rail hd-rail-l";
    left.id = "hdRailLeft";
    left.innerHTML =
      '<div class="hd-card" id="hdEntryBox">' +
        '<div class="hd-card-h"><b>指挥台</b><span id="hdEntryHint">按此查看驾驶舱</span></div>' +
        '<button class="cp-go" id="hdGoCockpit" type="button">◆ 进入驾驶舱</button>' +
      '</div>' +
      '<div class="hd-card">' +
        '<div class="hd-card-h"><b>设备墙</b><span id="hdDevCount">—</span></div>' +
        '<div class="hd-devs" id="hdDevs"><div class="hd-empty">读取中…</div></div>' +
      '</div>' +
      '<div class="hd-card">' +
        '<div class="hd-card-h"><b>设备业务标签</b><span>实时</span></div>' +
        '<div class="hd-devs" id="hdLines"></div>' +
      '</div>';

    const right = document.createElement("aside");
    right.className = "hd-rail hd-rail-r";
    right.id = "hdRailRight";
    right.innerHTML =
      '<div class="hd-card">' +
        '<div class="hd-card-h"><b>任务与设备</b><span id="hdGateHint">—</span></div>' +
        '<div class="hd-gate-row">' +
          '<button class="hd-gate" type="button" data-tone="stop" id="hdPauseAll">⏸ 暂停任务</button>' +
          '<button class="hd-gate" type="button" data-tone="go" id="hdResumeAll">▶ 恢复自动</button>' +
        '</div>' +
        '<div class="hd-toggles" id="hdDevToggles"></div>' +
        '<div class="hd-fine" id="hdGateFine"></div>' +
      '</div>' +
      '<div class="hd-card">' +
        '<div class="hd-card-h"><b>接待闸</b><span id="hdRecHint">—</span></div>' +
        '<div class="hd-toggles" id="hdRecTog"></div>' +
        '<div class="hd-fine">关闭后 AI 不再自动回，所有来信落到人工。<br>改的是中控「自动接待」总开关，等同接待页那个按钮。</div>' +
      '</div>' +
      '<div class="hd-card">' +
        '<div class="hd-card-h"><b>运行参数</b><span>只读</span></div>' +
        '<div class="hd-fine" id="hdRuntime">—</div>' +
      '</div>';

    body.insertBefore(left, main);
    body.appendChild(right);

    left.addEventListener("click", onRailClick);
    right.addEventListener("click", onRailClick);
    return true;
  }

  /* -------------------------------------------------- 二、注册驾驶舱页 */
  let cockpitSection = null;
  function ensureCockpitSection() {
    if (cockpitSection && cockpitSection.isConnected) return cockpitSection;
    const stage = $(".pages-stage");
    if (!stage) return null;
    let sec = $("#page-cockpit");
    if (!sec) {
      sec = document.createElement("section");
      sec.id = "page-cockpit";
      sec.className = "hidden";
      stage.appendChild(sec);
    }
    cockpitSection = sec;

    // app.js 的 `const pages` / `const titles` 是词法声明，不挂在 window 上，
    // 所以「往 pages 里 push」这条路走不通（12-11 之后第一次实测就在这里空屏）。
    // 改为：包装 openPage，进驾驶舱时自己管显隐 + 标题，其余页仍走原生逻辑。
    if (!window.__hdOpenWrapped && typeof window.openPage === "function") {
      const orig = window.openPage;
      let hdCur = null;                       // 当前目标页（防 await 回来时把别的页盖掉）
      window.openPage = async function (name) {
        hdCur = name;
        if (name !== "cockpit") {
          // 关键：必须在 await 之前就隐藏驾驶舱。
          // 原生的 openPage 里有一堆 await（取数），回来时若再藏一次，
          // 会把已经切过去的驾驶舱又盖成空白 —— 第一版实测就空在这。
          const sec0 = $("#page-cockpit");
          if (sec0) sec0.classList.add("hidden");
          stopCockpitTimer();
          setEntryHint(false);
          const out = await orig.apply(this, arguments);
          if (hdCur !== "cockpit") refreshRails();
          return out;
        }
        // —— 进入驾驶舱 ——
        if (typeof window.stopTimer === "function") window.stopTimer();   // 停掉看板那支 3 秒轮询
        resetTopNav();        // 从抖音/小红书外挂页回来，顶栏和子导航要复位，否则子导航是空的
        $$(".pages-stage > section").forEach((s) => {
          if (s.id !== "page-cockpit") s.classList.add("hidden");
        });
        const sec = ensureCockpitSection();
        if (sec) sec.classList.remove("hidden");
        $$("nav button[data-page]").forEach((b) => {
          b.classList.remove("active");
          b.removeAttribute("aria-current");
        });
        const t = $("#pageTitle");
        if (t) t.textContent = "驾驶舱";
        const sub = $("#pageSubtitle");
        if (sub) sub.textContent = "一屏看完：谁在干活、谁卡住了、总闸在哪";
        setEntryHint(true);
        await renderCockpit();
        if(hdCur!=="cockpit"||sec.classList.contains("hidden"))return;
        startCockpitTimer();
        refreshRails();
      };
      window.__hdOpenWrapped = "1";
    }
    return sec;
  }

  function setEntryHint(inside) {
    const el = $("#hdEntryHint");
    if (el) el.textContent = inside ? "当前已在驾驶舱" : "按此查看驾驶舱";
    const btn = $("#hdGoCockpit");
    if (btn) {
      btn.disabled = !!inside;
      btn.style.opacity = inside ? "0.55" : "";
      btn.textContent = inside ? "◆ 驾驶舱（当前）" : "◆ 进入驾驶舱";
    }
  }

  /* -------------------------------------------------- 三、驾驶舱渲染 */
  let cpTimer = null;
  function startCockpitTimer() {
    stopCockpitTimer();
    cpTimer = setInterval(() => {
      if ($("#page-cockpit") && !$("#page-cockpit").classList.contains("hidden")) {
        renderCockpit().catch(() => {});
        refreshRails();
      }
    }, 4000);
  }
  function stopCockpitTimer() { if (cpTimer) clearInterval(cpTimer); cpTimer = null; }

  async function grab() {
    const [dash, inbox, camps, queue, tasks, logs, rt, rec, gate, summary] = await Promise.all([
      api("/api/admin/dashboard").catch(() => null),
      api("/api/admin/inbox").catch(() => null),
      api("/api/admin/campaigns").catch(() => null),
      api("/api/admin/queue").catch(() => null),
      api("/api/admin/tasks").catch(() => null),
      api("/api/admin/logs?limit=40").catch(() => null),
      api("/api/admin/runtime").catch(() => null),
      api("/api/admin/recruiting").catch(() => null),
      api("/api/admin/platform-gate").catch(()=>null),
      window.hidSummary().catch(()=>null)
    ]);
    return { dash, inbox, camps, queue, tasks, logs, rt, rec, gate, summary };
  }

  async function renderCockpit() {
    const sec = ensureCockpitSection();
    if (!sec) return;
    let d;
    try { d = await grab(); }
    catch (e) {
      sec.innerHTML = '<div class="cp-root"><div class="cp-fail">驾驶舱取数失败：' + esc(e.message) + '<br>中控可能刚重启，稍等 4 秒自动重试。</div></div>';
      return;
    }
    const dash = d.dash || {};
    const devs = dash.devices || [];
    const counts = dash.counts || {};

    const inboxItems = d.inbox && d.inbox.items ? d.inbox.items : [];
    const summary=d.summary;
    const mode=d.gate?.active_platform;
    const manualN=summary?.inbox?.manual??"—";
    const pendingInbox = inboxItems.filter((x) => x.status !== "done" && x.status !== "manual").length;

    const camps = (d.camps && (d.camps.campaigns || d.camps.items)) || [];
    const campActive = camps.filter((c) => c.status === "active").length;
    const campFail = camps.filter((c) => c.status === "failed").length;

    const queueItems = (d.queue && d.queue.items) || [];
    const taskList = d.tasks?.tasks || d.tasks?.items || [];
    const taskActive = taskList.filter((t) => t.status === "active").length;
    const taskPaused = taskList.filter((t) => t.status === "paused").length;

    const onlineDevs = devs.filter((x) => x.enabled !== false && x.online);
    const manualDevs = devs.filter((x) => x.control_mode === "manual");
    const staleDevs = devs.filter((x) => x.enabled !== false && x.online && (function () {
      const a = beatAge(x.phone_last_seen);
      return a !== null && a > FRESH;
    })());

    const mx = (window.Math && Math) || Math;
    const pct = counts.devices ? mx.round((onlineDevs.length / counts.devices) * 100) : 0;

    /* --- 指标带 --- */
    const metric = (name, val, unit, sub, tone) =>
      '<div class="cp-metric"' + (tone ? ' data-tone="' + tone + '"' : "") + '>' +
        '<span>' + esc(name) + '</span>' +
        '<b>' + esc(val) + (unit ? '<i>' + esc(unit) + '</i>' : "") + '</b>' +
        (sub ? '<em>' + esc(sub) + '</em>' : "") +
      '</div>';

    const metrics =
      metric("人工记录",manualN,"条","全部历史记录","normal") +
      metric("设备在线", onlineDevs.length, "/ " + (counts.devices || 0), "在线率 " + pct + "%", pct >= 50 ? "ok" : "bad") +
      metric("执行中", counts.running || 0, "条", taskActive ? taskActive + " 个任务开着" : "没有任务在跑", "normal") +
      metric("待发指令",summary?.queued??"—","条","待领取","normal") +
      metric("累计失败", counts.failed || 0, "次", "历史计数，不清零", (counts.failed || 0) > 30 ? "bad" : "normal");

    /* --- 告警 --- */
    const alerts = [];
    if (staleDevs.length) {
      alerts.push('<div class="cp-alert" data-tone="bad"><div><b>' + staleDevs.length +
        ' 台显示在线但心跳已停</b>　' + staleDevs.map((x) => esc(x.name) + "（" + agoText(x.phone_last_seen) + "）").join("、") +
        '<br>中控判在线只看设备表，不看心跳新鲜度。这些机器大概率收不到新指令。</div></div>');
    }
    if (manualDevs.length) {
      alerts.push('<div class="cp-alert"><div><b>' + manualDevs.length + ' 台在人工接管</b>　' +
        manualDevs.map((x) => esc(x.name)).join("、") + '<br>人工模式下 AI 不会自动回复，需要点右侧开关切回自动。</div></div>');
    }
    if (campFail) {
      alerts.push('<div class="cp-alert" data-tone="bad"><div><b>' + campFail + ' 批群发失败</b>　请在「批量群发」核对历史记录。</div></div>');
    }
    if(!mode||!summary)alerts.push('<div class="cp-alert" data-tone="bad"><div>状态读取不全，请检查中控与本机扩展。</div></div>');
    if(summary?.campaigns.length)alerts.push('<div class="cp-alert"><div><b>群发等待处理</b>　'+esc(summary.campaigns.map(c=>"#"+c.id+" · "+c.pending+" 个群待处理").join("，"))+'。恢复微信前请到批量群发核对。</div></div>');
    if(summary?.late)alerts.push('<div class="cp-alert" data-tone="bad"><div>'+summary.late+' 条指令超过两分钟未完成，请检查执行队列。</div></div>');
    if(summary?.inbox?.queued)alerts.push('<div class="cp-alert"><div>微信有 '+summary.inbox.queued+' 条消息排队，切换平台不会自动清理历史消息。</div></div>');

    /* --- 三条业务道 --- */
    const lane = (key, name, tag, tagOn, nums, miss, foots) =>
      '<article class="cp-lane" data-k="' + key + '">' +
        '<div class="cp-lane-h"><span class="cp-led"></span><b>' + esc(name) + '</b>' +
          '<span class="cp-tag"' + (tagOn == null ? "" : ' data-on="' + (tagOn ? 1 : 0) + '"') + '>' + esc(tag) + '</span></div>' +
        '<div class="cp-nums">' + nums.map((n) =>
          '<div><b>' + esc(n[1]) + '</b><span>' + esc(n[0]) + '</span></div>').join("") + '</div>' +
        '<ul class="cp-miss">' + miss.map((m) =>
          '<li' + (m[1] ? ' class="ok"' : "") + '>' + m[0] + '</li>').join("") + '</ul>' +
        '<div class="cp-lane-f">' + foots.map((f) =>
          '<button class="cp-go" type="button" data-go="' + esc(f[1]) + '">' + esc(f[0]) + '</button>').join("") + '</div>' +
      '</article>';

    const ready=onlineDevs.filter(x=>x.control_mode==="auto"&&x.phone_online&&x.esp_online);
    const wxOn=mode==="wechat"&&!!d.rec?.enabled&&ready.length>0;
    const laneWx=lane("wx","微信接待", !mode?"状态未知":mode!=="wechat"?"总闸暂停":!d.rec?.enabled?"接待关闭":ready.length?"自动可用":"无自动设备",wxOn,
      [["消息排队",summary?.inbox?.queued??"—"],["自动设备",ready.length],["群发启用",campActive]],
      [["人工接管 "+manualDevs.length+" 台",!manualDevs.length],["历史失败群发 "+campFail+" 批",!campFail],["空好友作业已跳过 "+(summary?.skipped??"—")+" 条",summary?.no_friend?.length===0]],
      [["私信会话","inbox"],["批量群发","campaigns"]]);
    function social(key,label,channel){
      const c=summary?.drafts[key];
      return lane(channel,label,!mode?"状态未知":mode===key?"总闸开启":"总闸暂停",mode===key,
         [["草稿总数",c?.total??"—"],["已存相册",c?.saved??"—"],["失败",c?.failed??"—"]],
         [["双端在线 "+devs.filter(x=>x.enabled&&x.phone_online&&x.esp_online).length+" 台",true],
          [key==="xhs"?"图片标记支持查找与横滑":"可推送图片和动图",true],["发布结果请在账号内核验",false]],
         [[label.replace("矩阵","控制台"),key],["设备矩阵","devices"]]);
    }
    const laneDy=social("douyin","抖音矩阵","dy"),laneXhs=social("xhs","小红书矩阵","xhs");

    /* --- 时间线 --- */
    const logItems = (d.logs && (d.logs.items || d.logs.logs)) || [];
    const timeHtml = logItems.length
      ? '<div class="cp-time"><h3>最近动作</h3><ul>' + logItems.slice(0, 8).map((l) => {
          const txt = l.message || l.text || l.action || l.event || JSON.stringify(l).slice(0, 80);
          const who = l.device_name || l.device || l.source || "";
          return '<li><time>' + hhmm(l.created_at || l.ts || l.at) + '</time><span>' + esc(String(txt).slice(0, 90)) + '</span>' +
            (who ? '<em>' + esc(who) + '</em>' : "") + '</li>';
        }).join("") + '</ul></div>'
      : "";

    sec.innerHTML =
      '<div class="cp-root">' +
        '<div class="cp-metrics">' + metrics + '</div>' +
        '<div class="cp-alerts">' + alerts.join("") + '</div>' +
        '<div class="cp-lanes">' + laneWx + laneDy + laneXhs + '</div>' +
        timeHtml +
      '</div>';

    sec.addEventListener("click", onCockpitClick);
    fillRails(d);
  }

  function onCockpitClick(ev) {
    const btn = ev.target.closest("[data-go]");
    if (!btn) return;
    ev.preventDefault();
    const target = btn.getAttribute("data-go");
    goPage(target);
  }

  /* -------------------------------------------------- 四、侧栏渲染 */
  function fillRails(d) {
    const dash = d.dash || {};
    const devs = dash.devices || [];
    const counts = dash.counts || {};

    /* 设备墙 */
    const wall = $("#hdDevs");
    if (wall) {
      if (!devs.length) {
        wall.innerHTML = '<div class="hd-empty">还没有设备</div>';
      } else {
        wall.innerHTML = devs.map((x) => {
          const beat = beatAge(x.phone_last_seen);
          let state = "off";
          if (x.enabled === false) state = "dis";
          else if (x.online && beat !== null && beat <= FRESH) state = "live";
          else if (x.online) state = "idle";     // 在线但心跳不新鲜 → 蓝点，不装绿
          const tone = toneOf(x.line_name || x.account_name || "");
          const lineTxt = x.line_name || (/xhs/i.test(x.account_name || "") ? "小红书" : /dy/i.test(x.account_name || "") ? "抖音" : "微信");
          const act = x.enabled === false ? "已停用"
            : (state === "off" ? "离线" : (state === "live" ? (x.control_mode === "manual" ? "人工接管" : "空闲") : "心跳超时"));
          return '<div class="hd-dev" data-state="' + state + '" data-id="' + esc(x.id) + '" data-go="devices" title="' +
            esc(x.name + " · " + (x.phone_label || "") + " · 心跳 " + agoText(x.phone_last_seen)) + '">' +
            '<span class="hd-dot"></span>' +
            '<div class="hd-dev-main"><b>' + esc(x.name) + '</b><span>' + esc(act) + ' · ' + esc(agoText(x.phone_last_seen)) + '</span></div>' +
            '<em class="tone-' + tone + '">' + esc(lineTxt) + '</em>' +
          '</div>';
        }).join("");
      }
      const cnt = $("#hdDevCount");
      if (cnt) cnt.textContent = (devs.filter((x) => x.enabled !== false).length) + " 台 / 在线 " +
        devs.filter((x) => x.enabled !== false && x.online).length;
    }

    /* 设备业务标签 */
    const lines = $("#hdLines");
    if (lines) {
      const buckets = { wx: { n: 0, on: 0 }, dy: { n: 0, on: 0 }, xhs: { n: 0, on: 0 } };
      devs.forEach((x) => {
        if (x.enabled === false) return;
        const k = toneOf(x.line_name || x.account_name || "");
        buckets[k].n += 1;
        if (x.online) buckets[k].on += 1;
      });
      const row = (tone, name) =>
        '<div class="hd-dev" data-state="' + (buckets[tone].on ? "idle" : "dis") + '">' +
          '<span class="hd-dot"></span>' +
          '<div class="hd-dev-main"><b>' + name + '</b><span>在线 ' + buckets[tone].on + ' / ' + buckets[tone].n + '</span></div>' +
          '<em class="tone-' + tone + '">' + buckets[tone].n + ' 台</em>' +
        '</div>';
      lines.innerHTML = row("wx", "微信") + row("dy", "抖音") + row("xhs", "小红书");
    }

    /* 右栏：单机开关 */
    const togs = $("#hdDevToggles");
    if (togs) {
      togs.innerHTML = devs.slice(0, 12).map((x) => {
        const on = x.control_mode !== "manual";
        return '<div class="hd-tog" data-dev="' + esc(x.id) + '" data-on="' + (on ? 1 : 0) + '" data-go="device-toggle" title="' +
          (on ? "当前自动：AI 会自己回" : "当前人工：AI 不回") + '">' +
          '<div class="hd-tog-main"><b>' + esc(x.name) + '</b><span>' + (on ? "自动" : "人工接管") + '</span></div>' +
          '<div class="hd-sw"></div>' +
        '</div>';
      }).join("") || '<div class="hd-empty">没有设备</div>';
    }

    /* 右栏：接待总开关 */
    const recTog = $("#hdRecTog");
    if (recTog) {
      const on = !!(d.rec && d.rec.enabled);
      recTog.innerHTML =
        '<div class="hd-tog" data-act="rec-toggle" data-on="' + (on ? 1 : 0) + '">' +
          '<div class="hd-tog-main"><b>AI 自动接待</b><span>' + (on ? "已启用，受总闸和接管状态限制" : "关着，全部落人工") + '</span></div>' +
          '<div class="hd-sw"></div>' +
        '</div>';
      const hint = $("#hdRecHint");
      if (hint) hint.textContent = on ? "已开" : "已关";
    }

    /* 右栏：运行参数 */
    const rt = $("#hdRuntime");
    if (rt && d.rt) {
      rt.innerHTML =
        "并发上限 <b>" + esc(d.rt.max_concurrent) + "</b> · 指令租约 <b>" + esc(d.rt.command_lease_sec) + "s</b><br>" +
        "投递重试 <b>" + esc(d.rt.command_max_deliveries) + "</b> 次 · 私信静默 <b>" + esc(d.rt.private_quiet_sec) + "s</b><br>" +
        "局域网 <b>" + esc((d.dash && d.dash.lan_ip) || "—") + ":" + esc((d.dash && d.dash.port) || "—") + "</b>";
    }

    /* 右栏：总闸提示 */
    const git = $("#hdGateHint");
    if (git) {
      const running = (counts.running || 0);
      git.textContent = running ? "运行中 " + running : "空闲";
    }
    const gf = $("#hdGateFine");
    if (gf) {
      const activeT = ((d.tasks && d.tasks.tasks) || []).filter((t) => t.status === "active").length;
      gf.innerHTML = "此处只控制主程序任务、群发和设备模式。切换平台请使用顶部总闸。";
    }
  }

  async function refreshRails() {
    try {
      const [dash, rt, rec] = await Promise.all([
        api("/api/admin/dashboard").catch(() => null),
        api("/api/admin/runtime").catch(() => null),
        api("/api/admin/recruiting").catch(() => null),
      ]);
      fillRails({ dash, rt, rec });
    } catch (e) { /* 静默 */ }
  }

  /* -------------------------------------------------- 五、交互 */
  async function onRailClick(ev) {
    const goBtn = ev.target.closest("[data-go]");
    const devTog = ev.target.closest('.hd-tog[data-dev]');
    const recTog = ev.target.closest('.hd-tog[data-act="rec-toggle"]');

    if (recTog) { await toggleRecruiting(recTog); return; }
    if (devTog) { await toggleDevice(devTog); return; }
    if (goBtn && goBtn.getAttribute("data-go") === "devices") {
      goPage("devices");
      return;
    }

    const el = ev.target.closest("button");
    if (!el) return;
    if (el.id === "hdPauseAll") return pauseAll(el);
    if (el.id === "hdResumeAll") return resumeAll(el);
    if (el.id === "hdGoCockpit") {
      if (typeof window.openPage === "function") window.openPage("cockpit").catch(() => {});
      return;
    }
  }

  async function pauseAll(btn) {
    if (!confirm("会停掉主程序中进行的任务和群发。\n设备的人工/自动模式不受影响。\n确定？")) return;
    btn.disabled = true;
    try {
      const r = await api("/api/admin/pause-all", { method: "POST", body: "{}" });
      toast("已暂停：" + (r.paused_tasks != null ? r.paused_tasks + " 个任务" : "") +
        (r.paused_campaigns != null ? "、" + r.paused_campaigns + " 批群发" : ""));
      await refreshRails();
      const sec = $("#page-cockpit");
      if (sec && !sec.classList.contains("hidden")) renderCockpit().catch(() => {});
    } catch (e) { toast("暂停失败：" + e.message, true); }
    finally { btn.disabled = false; }
  }

  async function resumeAll(btn) {
    if(!await window.hidCheckResume())return;
    if (!confirm("将在线且已接管的设备切回自动。\n已暂停的任务不会自动恢复，需要去任务页逐个启用。\n确定？")) return;
    btn.disabled = true;
    try {
      const devs = (await api("/api/admin/devices")).items
        || (await api("/api/admin/devices")).devices
        || [];
      const mans = devs.filter((x) => x.control_mode === "manual" && x.enabled && x.phone_online && x.esp_online);
      let ok = 0, fail = 0;
      for (const x of mans) {
        try { await api("/api/admin/devices/" + x.id + "/resume", { method: "POST", body: "{}" }); ok++; }
        catch (e) { fail++; }
      }
      toast(mans.length ? ("已恢复 " + ok + " 台" + (fail ? "，失败 " + fail + " 台" : "")) : "没有可恢复的在线设备");
      await refreshRails();
    } catch (e) { toast("恢复失败：" + e.message, true); }
    finally { btn.disabled = false; }
  }

  async function toggleDevice(row) {
    const id = row.getAttribute("data-dev");
    const on = row.getAttribute("data-on") === "1";
    if(!on && !await window.hidCheckResume())return;
    row.style.opacity = "0.5";
    try {
      await api("/api/admin/devices/" + id + (on ? "/manual" : "/resume"), { method: "POST", body: "{}" });
      row.setAttribute("data-on", on ? "0" : "1");
      const sub = $(".hd-tog-main span", row);
      if (sub) sub.textContent = on ? "人工接管" : "自动";
      toast(on ? "已切人工：AI 不再回这台" : "已切自动，请核对总闸和接待开关");
      await refreshRails();
    } catch (e) { toast("切换失败：" + e.message, true); }
    finally { row.style.opacity = ""; }
  }

  async function toggleRecruiting(row) {
    const on = row.getAttribute("data-on") === "1";
    if(!on && !await window.hidCheckResume())return;
    row.style.opacity = "0.5";
    try {
      // 必须 GET 全量再 PUT 回全量：后端有默认值，少传字段会被覆盖成默认。
      const cur = await api("/api/admin/recruiting");
      const next = Object.assign({}, cur, { enabled: !on });
      await api("/api/admin/recruiting", { method: "PUT", body: JSON.stringify(next) });
      row.setAttribute("data-on", on ? "0" : "1");
      const sub = $(".hd-tog-main span", row);
      if (sub) sub.textContent = on ? "关着，全部落人工" : "已启用，受总闸和接管状态限制";
      toast(on ? "AI 自动接待已关" : "AI 自动接待已开");
      await refreshRails();
    } catch (e) { toast("切换失败：" + e.message, true); }
    finally { row.style.opacity = ""; }
  }

  function toast(text, bad) {
    const t = $("#toast");
    if (!t) return;
    t.textContent = text;
    t.classList.remove("hidden");
    t.style.borderColor = bad ? "var(--bad)" : "";
    clearTimeout(toast._t);
    toast._t = setTimeout(() => { t.classList.add("hidden"); t.style.borderColor = ""; }, 2600);
  }

  /* ------------------------------------- 七、板子通道（抖音 / 小红书页内）

     为什么单独做这一套：
       这两页原有按钮全部打 /api/admin/devices/{id}/phone-command，而手机端
       只放行 6 个动作（wechat / deliver_text / set_clipboard / verify_text /
       inject_touch / stage_image）。hid_click / hid_swipe / hid_back /
       dump_ui / push_media / phone_paste 一律不投递 → 点了没反应、日志一片红。

     板子（ESP32）那条通道不吃白名单，走 manual-action 立刻落地：
       tap / swipe / paste   三类就够把「返回、下滑、点任意位置、写文字、点发送」
       全跑起来。实测：文字进输入框、点发送、绿气泡出现，都是秒级回执。
     前提：设备要在「接管（manual）」状态，否则接口回「先接管这台设备」。   */

  const BOARD_PAGES = {
    douyin: { host: "#page-douyin", sel: "#dyDevSelect" },
    xhs: { host: "#page-xhs", sel: "#xhsDevSelect" },
  };
  const BOARD_DEFAULT_SEND = { douyin: { x: 0.92, y: 0.86 }, xhs: { x: 0.92, y: 0.945 } };
  const boardLast = {};                                     // 每页最后点过的归一化坐标
  const boardDraft = {};                                    // 每页输入框草稿（重渲染后还原）

  function boardDevId(key) {
    const cfg = BOARD_PAGES[key];
    const sel = cfg && $(cfg.sel);
    const v = sel && sel.value ? parseInt(sel.value, 10) : NaN;
    if (Number.isFinite(v)) return v;                       // 页面自带设备下拉优先
    return null;
  }

  async function boardAct(key, body) {
    const id = boardDevId(key);
    if (!id) { toast("没有可用设备", true); return false; }
    try {
      const panel=$('.hd-board[data-key="'+key+'"]');
      const [gate,ds]=await Promise.all([api('/api/admin/platform-gate'),api('/api/admin/devices')]);
      const dev=(ds.items||ds.devices||ds).find(x=>Number(x.id)===id);
      if(gate.active_platform!==key)throw new Error("平台总闸未开启");
      if(!dev?.phone_online||!dev.esp_online||dev.enabled===false||dev.control_mode!=="manual")
        throw new Error("需手机与板子在线且已接管");
      if(!panel?.isConnected||panel.closest("section.hidden")||id!==boardDevId(key)||
         panel.__device!==id||!panel.__stamp||Date.now()-panel.__stamp>5000||panel.__until<Date.now())
        throw new Error("先点击看屏幕，确认所选设备的最新画面");
      panel.__stamp=0;panel.__min=Date.now();
      await api("/api/admin/devices/" + id + "/manual-action", {
        method: "POST", body: JSON.stringify(body),
      });
      return true;
    } catch (e) {
      const m = String(e.message || e);
      if (m.indexOf("接管") >= 0) toast("板子通道需要先在「设备」页接管这台手机", true);
      else toast("板子执行失败：" + m, true);
      return false;
    }
  }

  function boardTap(key, x, y) {
    boardLast[key] = { x: x, y: y };
    return boardAct(key, { action: "tap", x: x, y: y });
  }

  function boardSendPoint(key) {
    try {
      const raw = localStorage.getItem("hd-board-send-" + key + "-" + boardDevId(key));
      if (raw) {
        const o = JSON.parse(raw);
        if (o && Number.isFinite(o.x) && Number.isFinite(o.y)) return o;
      }
    } catch (e) { /* 忽略坏数据 */ }
    return BOARD_DEFAULT_SEND[key] || { x: 0.92, y: 0.94 };
  }

  function boardView(key) {
    const id = boardDevId(key);
    if (!id) { toast("没有可用设备", true); return; }
    api("/api/admin/devices/" + id + "/view", {
      method: "POST", body: JSON.stringify({ minutes: 5 }),
    }).then(function () {
      const panel = $('.hd-board[data-key="' + key + '"]');
      if (panel) {
        if(boardDevId(key)!==id||panel.closest("section.hidden"))return;
        panel.__device=id; panel.__min=Date.now();panel.__stamp=0;
        panel.__until = Date.now() + 5 * 60 * 1000;
        const img = $(".hd-shot img", panel);
        if (img) img.style.opacity = "";
        const hint = $(".hd-shot i", panel);
        if (hint) hint.textContent = "点画面任意位置=板子点那里；长按=记为发送位置";
      }
      toast("已开「看屏幕」5 分钟，画面每 2 秒刷新");
      boardShotLoop(key);
    }).catch(function (e) { toast("开看屏幕失败：" + e.message, true); });
  }

  function boardShotLoop(key) {
    const panel = $('.hd-board[data-key="' + key + '"]');
    if (!panel) return;
    const img = $(".hd-shot img", panel);
    if (!img) return;
    const beat = function () {
      if (!document.body.contains(panel)||panel.closest("section.hidden")||boardDevId(key)!==panel.__device||$("#appView").classList.contains("hidden")) {
        panel.__stamp=0;img.removeAttribute("src");
        if (panel.__shot) clearInterval(panel.__shot);
        panel.__shot = null;
        return;
      }
      // 看屏幕只开 5 分钟：过了就别再拉图，避免拿旧帧当实时画面去点
      if (!panel.__until || Date.now() > panel.__until) {
        if (panel.__shot) clearInterval(panel.__shot);
        panel.__shot = null;
        img.style.opacity = "0.28";
        const hint = $(".hd-shot i", panel);
        if (hint) hint.textContent = "看屏幕已过期，点右上「看屏幕」再看 5 分钟";
        return;
      }
      const id = boardDevId(key);
      if (!id||panel.__pending||document.hidden)return;
      panel.__pending=true;
      const hint=$(".hd-shot i",panel);
      fetch("/api/admin/devices/"+id+"/live?t="+Date.now(),{cache:"no-store"}).then(async r=>{
        const stamp=Date.parse(r.headers.get("Last-Modified")||"");
        if(!r.ok||!stamp||stamp<panel.__min||Date.now()-stamp>5000)throw Error();
        const blob=await r.blob();
        if(!blob.type.startsWith("image/"))throw Error();
        const url=URL.createObjectURL(blob);
        try{
          panel.__stamp=0;
          img.src=url;await img.decode();
          if(id!==boardDevId(key)||id!==panel.__device||stamp<panel.__min||!panel.isConnected)throw Error();
          panel.__stamp=stamp;img.style.opacity="1";hint.textContent="设备 "+id+" · 点按前请核对当前画面";
        }finally{URL.revokeObjectURL(url);}
      }).catch(()=>{panel.__stamp=0;img.style.opacity=".28";hint.textContent="等待最新画面，暂不能操作";})
        .finally(()=>{panel.__pending=false;});
    };
    beat();
    if (!panel.__shot) panel.__shot = setInterval(beat, 2000);
  }

  function installBoardPanel(key) {
    const cfg = BOARD_PAGES[key];
    const host = cfg && $(cfg.host);
    if (!host) return;
    if ($('.hd-board[data-key="' + key + '"]', host)) return;

    const box = document.createElement("div");
    box.className = "hd-board";
    box.setAttribute("data-key", key);
    box.innerHTML =
      '<div class="hd-board-h">' +
        '<b>板子通道</b>' +
        '<span>需已接管并打开实时画面</span>' +
        '<button type="button" class="hd-bx" data-act="view">看屏幕</button>' +
      '</div>' +
      '<div class="hd-shot"><img alt="手机实时画面"><i>点画面任意位置=板子点那里；长按=记为发送位置</i></div>' +
      '<div class="hd-board-row">' +
        '<button type="button" class="hd-bx" data-act="back">↩ 返回</button>' +
        '<button type="button" class="hd-bx" data-act="swipe">↑ 下滑一屏</button>' +
        '<button type="button" class="hd-bx" data-act="paste">✍ 写入文字</button>' +
        '<button type="button" class="hd-bx" data-act="send">📤 点发送</button>' +
      '</div>' +
      '<textarea class="hd-board-ta" placeholder="要写进手机输入框的文字（中文走剪贴板，板子 Ctrl+V 贴进去）"></textarea>';
    host.appendChild(box);

    const taEl = $(".hd-board-ta", box);
    if (taEl) {
      taEl.value = boardDraft[key] || "";
      taEl.addEventListener("input", function () { boardDraft[key] = taEl.value; });
    }

    const img = $(".hd-shot img", box);
    let holdTimer = 0;

    img.addEventListener("mousedown", function (ev) {
      const r = img.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const x = Math.round(((ev.clientX - r.left) / r.width) * 1000) / 1000;
      const y = Math.round(((ev.clientY - r.top) / r.height) * 1000) / 1000;
      if (x < 0 || x > 1 || y < 0 || y > 1) return;
      holdTimer = setTimeout(function () {
        holdTimer = 0;
        try { localStorage.setItem("hd-board-send-" + key + "-" + boardDevId(key), JSON.stringify({ x: x, y: y })); } catch (e) { /* 忽略 */ }
        toast("已把这里记为「发送」位置（" + x + ", " + y + "）");
      }, 560);
    });
    img.addEventListener("mouseup", function (ev) {
      if (!holdTimer) return;                 // 已经当成「长按」处理了
      clearTimeout(holdTimer);
      holdTimer = 0;
      const r = img.getBoundingClientRect();
      const x = Math.round(((ev.clientX - r.left) / r.width) * 1000) / 1000;
      const y = Math.round(((ev.clientY - r.top) / r.height) * 1000) / 1000;
      if (x >= 0 && x <= 1 && y >= 0 && y <= 1) boardTap(key, x, y);
    });
    img.addEventListener("mouseleave", function () {
      if (holdTimer) { clearTimeout(holdTimer); holdTimer = 0; }
    });

    box.addEventListener("click", async function (ev) {
      const btn = ev.target.closest("button[data-act]");
      if (!btn) return;
      const act = btn.getAttribute("data-act");
      if (act === "view") { boardView(key); return; }
      if (act === "back") { await boardTap(key, 0.055, 0.035); return; }
      if (act === "swipe") {
        await boardAct(key, { action: "swipe", x: 0.5, y: 0.78, x2: 0.5, y2: 0.3, hold_ms: 320 });
        return;
      }
      if (act === "paste") {
        const ta = $(".hd-board-ta", box);
        const text = ((ta && ta.value) || "").trim();
        if (!text) { toast("先在上面框里写要发的文字", true); return; }
        if (await boardAct(key, { action: "paste", text: text })) toast("粘贴请求已提交，请核对画面");
        return;
      }
      if (act === "send") {
        const p = boardSendPoint(key);
        if(!confirm("即将点击 "+boardDevId(key)+" 号机的发送位置，可能直接发布或发送。已核对账号、内容和可见范围？"))return;
        if (await boardTap(key, p.x, p.y)) toast("点按请求已排队，请核验结果（" + p.x + ", " + p.y + "）");
        return;
      }
    });

    // 不自动拉图：先让人点「看屏幕」，确认是实时帧再点画面，绝不拿旧图去盲点
    img.style.opacity = "0.28";
  }

  function installBoardPanels() {
    installBoardPanel("douyin");
    installBoardPanel("xhs");
  }

  /* -------------------------------------------------- 六、启动 */
  function boot() {
    if (!buildShell()) return false;
    ensureCockpitSection();
    // 抖音 / 小红书是懒渲染的外挂页，页面节点出现后才挂得上板子面板
    installBoardPanels();
    new MutationObserver(()=>{
      const hidden=$("#page-cockpit")?.classList.contains("hidden");
      setEntryHint(!hidden);
      if(hidden)stopCockpitTimer();
    }).observe($("#page-cockpit"),{attributes:true,attributeFilter:["class"]});
    if (!boot.__boardTimer) boot.__boardTimer = setInterval(installBoardPanels, 800);
    const app = $("#appView");
    let lastHidden = app ? app.classList.contains("hidden") : true;

    // 登录成功后自动进驾驶舱（监听 appView 从 hidden 变可见）
    const ob = new MutationObserver(() => {
      if (!app) return;
      const hidden = app.classList.contains("hidden");
      if (lastHidden && !hidden) {
        buildShell();
        ensureCockpitSection();
        setEntryHint(true);
        if (typeof window.openPage === "function") window.openPage("cockpit").catch(() => {});
      }
      lastHidden = hidden;
    });
    if (app) ob.observe(app, { attributes: true, attributeFilter: ["class"] });

    // 已经登录状态进来（刷新页面）：直接进驾驶舱
    if (app && !app.classList.contains("hidden")) {
      setEntryHint(true);
      if (typeof window.openPage === "function") window.openPage("cockpit").catch(() => {});
    }
    // 定时刷新侧栏（无论在哪一页，设备墙要活）
    setInterval(() => {
      if (app && !app.classList.contains("hidden")) refreshRails();
    }, 8000);
    return true;
  }

  // app.js 是先加载的，但如果它还没跑完（DOM 尚未就绪），延迟到 DOMContentLoaded
  if (!boot()) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", boot);
    } else {
      setTimeout(boot, 60);
      setTimeout(boot, 600);
    }
  }
  window.HIDDeck = { render: renderCockpit, rails: refreshRails, boot: boot };
})();
