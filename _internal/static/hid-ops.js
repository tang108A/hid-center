/* HID 全局人工总闸 + 今日运行中心。独立注入，不修改官方 app.js。 */
(() => {
  "use strict";
  if (window.__HID_OPS__) return;
  window.__HID_OPS__ = "20261214-OPS1";
  const BASE = location.protocol + "//" + location.hostname + ":8788/ops-ext";
  const $ = (s, r) => (r || document).querySelector(s);
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  let state = null;
  let overview = null;
  let loadError = "";
  let refreshing = false;

  async function request(path, options) {
    const res = await fetch(BASE + path, Object.assign({
      credentials: "include",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
    }, options || {}));
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { detail: text }; }
    if (!res.ok) throw new Error(data.detail || ("HTTP " + res.status));
    return data;
  }

  function toast(message, bad) {
    const el = $("#toast");
    if (!el) { alert(message); return; }
    el.textContent = message;
    el.classList.remove("hidden");
    el.style.borderColor = bad ? "var(--bad)" : "";
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => { el.classList.add("hidden"); el.style.borderColor = ""; }, 3600);
  }

  function isManual() { return !!state && state.manual === true; }

  function blockedWrite(input, init) {
    if (!isManual()) return false;
    let url;
    try { url = new URL(typeof input === "string" ? input : input.url, location.href); } catch (_) { return false; }
    const method = String((init && init.method) || (typeof input !== "string" && input.method) || "GET").toUpperCase();
    if (["GET", "HEAD", "OPTIONS"].includes(method)) return false;
    if (url.hostname === location.hostname && url.port === "8788" && method === "POST" &&
        /^\/api\/admin\/u2\/(?:review\/\d+|verify\/\d+\/stop)$/.test(url.pathname)) return false;
    const mainWrite = url.origin === location.origin && url.pathname.startsWith("/api/admin/");
    const addonTaskWrite = url.port === "8788" && (
      url.pathname.startsWith("/publish-ext/") ||
      url.pathname.startsWith("/api/admin/campaign-schedule") ||
      url.pathname.startsWith("/api/admin/group-join") ||
      url.pathname.startsWith("/api/admin/u2/")
    );
    return mainWrite || addonTaskWrite;
  }

  const nativeFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    if (blockedWrite(input, init)) {
      return Promise.reject(new Error("全局转人工中：手机、账号和自动任务写动作已暂停"));
    }
    return nativeFetch(input, init);
  };

  async function refresh() {
    if (refreshing || $("#appView")?.classList.contains("hidden")) return;
    refreshing = true;
    try {
      const [s, o] = await Promise.all([request("/state"), request("/overview")]);
      state = s;
      overview = o;
      loadError = "";
    } catch (err) {
      loadError = err.message || "扩展连接失败";
    } finally {
      refreshing = false;
      paintGlobal();
      decorateHome();
    }
  }

  function ensureGlobal() {
    const app = $("#appView");
    if (!app || $("#opsGlobalBar")) return;
    const bar = document.createElement("section");
    bar.id = "opsGlobalBar";
    bar.className = "ops-global-bar";
    bar.innerHTML =
      '<div class="ops-global-main"><span class="ops-global-label">全局控制 · U3</span><b class="ops-mode">读取中</b><span class="ops-detail">正在连接本机扩展</span></div>' +
      '<div class="ops-global-meta"><span class="ops-platform">平台闸 —</span><span class="ops-schedule">定时自动化：待制定</span></div>' +
      '<button type="button" class="ops-manual-btn">转人工 · 暂停手机操作</button>';
    const anchor = $("#subbarWrap");
    if (anchor && anchor.parentNode === app) anchor.after(bar); else app.prepend(bar);
    bar.querySelector("button").addEventListener("click", changeManual);
  }

  function paintGlobal() {
    ensureGlobal();
    const bar = $("#opsGlobalBar");
    if (!bar) return;
    const manual = isManual();
    bar.dataset.mode = loadError && !state ? "unknown" : manual ? "manual" : "auto";
    $(".ops-mode", bar).textContent = loadError && !state ? "总闸状态未知" : manual ? "转人工中" : "自动模式";
    $(".ops-detail", bar).textContent = loadError ? "状态读取异常：" + loadError : manual ? (state.detail || "所有自动执行与手机写动作暂停") : "只读监控正常；定时自动化尚未启用";
    $(".ops-platform", bar).textContent = "平台闸：" + ({wechat:"微信",douyin:"抖音",xhs:"小红书",paused:"全部暂停"}[overview?.platform_gate] || "未知");
    const btn = $(".ops-manual-btn", bar);
    btn.textContent = manual ? "结束转人工" : "转人工 · 暂停手机操作";
    btn.classList.toggle("ops-resume", manual);
    document.body.classList.toggle("ops-is-manual", manual);
  }

  async function changeManual() {
    const manual = isManual();
    const message = manual
      ? "结束转人工只解除扩展人工锁。\n平台闸仍保持全部暂停，AI 自动接待仍保持关闭，旧任务不会自动补跑。\n确认结束？"
      : "转人工将暂停主程序任务、AI 接待、平台任务和所有手机写动作。\n只读监控保留；已经发出的动作不会伪写成取消成功。\n确认转人工？";
    if (!confirm(message)) return;
    const btn = $(".ops-manual-btn");
    if (btn) btn.disabled = true;
    try {
      const result = await request(manual ? "/resume" : "/manual", {
        method: "POST",
        body: JSON.stringify({ confirm: manual ? "确认结束转人工" : "确认转人工" }),
      });
      state = result;
      if (!manual && result.errors?.length) {
        toast("本地人工锁已生效，但主程序有项目未同步：" + result.errors.join("；"), true);
      } else {
        toast(manual ? "已结束转人工；平台闸和 AI 接待仍需人工恢复" : "已转人工，所有自动执行与手机写动作暂停");
      }
      await refresh();
      if (window.HIDDeck?.render) window.HIDDeck.render().catch(() => {});
    } catch (err) {
      toast("总闸切换失败：" + err.message, true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function ageText(raw) {
    if (!raw) return "无心跳";
    const text = String(raw);
    const normalized = /[zZ]|[+-]\d\d:?\d\d$/.test(text) ? text : text.replace(" ", "T") + "Z";
    const stamp = Date.parse(normalized);
    if (!Number.isFinite(stamp)) return "时间未知";
    const seconds = Math.max(0, Math.floor((Date.now() - stamp) / 1000));
    if (seconds < 60) return seconds + " 秒前";
    if (seconds < 3600) return Math.floor(seconds / 60) + " 分钟前";
    return Math.floor(seconds / 3600) + " 小时前";
  }

  function deviceState(d) {
    if (d.enabled === false) return ["停用", "off"];
    if (isManual()) return ["全局人工", "manual"];
    if (d.control_mode === "manual") return ["单机人工", "manual"];
    const phone = ageText(d.phone_last_seen);
    const board = ageText(d.esp_last_seen);
    return [phone === "无心跳" ? "手机无心跳" : "手机 " + phone + " · 板子 " + board, "auto"];
  }

  function decorateHome() {
    const root = $("#page-cockpit .cp-root");
    if (!root) return;
    document.body.classList.add("ops-home-active");
    let home = $("#opsHome", root);
    if (!home) {
      home = document.createElement("section");
      home.id = "opsHome";
      home.className = "ops-home";
      root.prepend(home);
    }
    if (!overview) {
      if (home.dataset.signature !== "error") {
        home.dataset.signature = "error";
        home.innerHTML = '<div class="ops-home-error">今日运行中心暂时无法读取扩展数据。原有驾驶舱信息仍可使用。</div>';
      }
      return;
    }
    const signature = JSON.stringify([state?.mode, state?.revision, overview.platform_gate,
      overview.recruiting_enabled, overview.counts, overview.publish, overview.group, overview.devices]);
    if (home.dataset.signature === signature) return;
    home.dataset.signature = signature;
    const c = overview.counts || {};
    const p = overview.publish || {};
    const waiting = Number(c.commands_waiting || 0) + Number(p.queued || 0);
    const review = Number(c.open_reviews || 0) + Number(p.unknown || 0);
    const metric = (label, value, note, tone) => '<div class="ops-metric" data-tone="' + (tone || "") + '"><span>' + esc(label) + '</span><b>' + esc(value) + '</b><small>' + esc(note) + '</small></div>';
    const devices = (overview.devices || []).map((d) => {
      const st = deviceState(d);
      return '<div class="ops-device" data-state="' + st[1] + '"><span class="ops-device-dot"></span><div><b>' + esc(d.name) + '</b><small>' + esc(st[0]) + '</small></div><em>' + (d.control_mode === "manual" ? "人工" : "自动") + '</em></div>';
    }).join("") || '<div class="ops-empty">暂无已注册设备</div>';
    const manual = isManual();
    home.innerHTML =
      '<div class="ops-home-head"><div><h2>今日运行中心</h2><p>' + (manual ? "当前为全局转人工，只保留只读监控" : "真实状态汇总 · 本页不提供立即发送或发布") + '</p></div><span class="ops-home-badge">' + (manual ? "人工" : overview.platform_gate === "paused" ? "平台已暂停" : "自动") + '</span></div>' +
      '<div class="ops-metrics">' +
        metric("当前模式", manual ? "转人工" : "自动", overview.recruiting_enabled ? "AI 接待配置仍开启" : "AI 接待已关闭", manual ? "bad" : "ok") +
        metric("等待执行", waiting, "指令与离线排程", "") +
        metric("待人工处理", review, "私信复核与结果不明", review ? "bad" : "ok") +
        metric("真实作品核验", p.verified || 0, "离线演练不计入", "ok") +
      '</div>' +
      '<div class="ops-home-grid">' +
        '<article class="ops-panel"><div class="ops-panel-head"><h3>设备正在做什么</h3><span>' + (overview.devices || []).length + ' 台已注册</span></div><div class="ops-device-list">' + devices + '</div></article>' +
        '<article class="ops-panel"><div class="ops-panel-head"><h3>统一排程</h3><span>仅预留</span></div><div class="ops-schedule-box"><b>定时自动化待制定</b><p>当前不会按时间触发群发、接待或作品发布。</p><ul><li>微信群发等待 ' + esc(overview.group?.waiting || 0) + '</li><li>进群执行中 ' + esc(overview.group?.running || 0) + '</li><li>抖红离线排队 ' + esc(p.queued || 0) + '</li></ul></div></article>' +
        '<article class="ops-panel"><div class="ops-panel-head"><h3>必须你处理</h3><span>只列人工事项</span></div><div class="ops-review-list"><div><b>' + esc(c.open_reviews || 0) + '</b><span>私信待复核</span></div><div><b>' + esc(p.unknown || 0) + '</b><span>发布结果不明/待复核</span></div><div><b>' + esc(c.manual_devices || 0) + '</b><span>单机人工接管</span></div></div></article>' +
      '</div>';
  }

  function init() {
    ensureGlobal();
    paintGlobal();
    refresh();
    setInterval(refresh, 8000);
    const app = $("#appView");
    if (app) new MutationObserver(() => { ensureGlobal(); paintGlobal(); }).observe(app, { attributes: true, attributeFilter: ["class"] });
    const stage = $(".pages-stage");
    if (stage) new MutationObserver(decorateHome).observe(stage, { childList: true, subtree: true });
    if (typeof window.hidCheckResume === "function") {
      const previous = window.hidCheckResume;
      window.hidCheckResume = async () => {
        await refresh();
        if (isManual()) { toast("请先结束全局转人工，再逐项恢复", true); return false; }
        return previous();
      };
    }
  }

  window.hidOpsState = () => state;
  window.hidOpsRefresh = refresh;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
