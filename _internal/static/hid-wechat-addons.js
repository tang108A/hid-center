/* HID 当前版独立扩展：只加「进群任务」「定时群发」两个页面。 */
(function () {
  "use strict";
  if (window.__HID_WECHAT_ADDONS__) return;
  window.__HID_WECHAT_ADDONS__ = "1";

  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
  const BASE = location.protocol + "//" + location.hostname + ":8788";
  const CUSTOM = ["group-join", "campaign-schedule", "wechat-status"];
  let devices = [];
  let materials = [];
  let scheduleCfg = null;
  let groupCfg = null;
  let refreshTimer = null;

  function note(text, isError) {
    if (typeof window.toast === "function") window.toast(text);
    else alert(text);
    if (isError) console.warn(text);
  }

  async function mainApi(url, options) {
    if (typeof window.api === "function") return window.api(url, options || {});
    const res = await fetch(url, {
      credentials: "same-origin", headers: { "Content-Type": "application/json" },
      ...(options || {}),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || ("HTTP " + res.status));
    return data;
  }

  async function extApi(url, options) {
    const res = await fetch(BASE + url, {
      credentials: "include", headers: { "Content-Type": "application/json" },
      ...(options || {}),
    });
    const text = await res.text();
    let data = {};
    if (text) { try { data = JSON.parse(text); } catch { data = { detail: text }; } }
    if (!res.ok) {
      const detail = data.detail;
      throw new Error(typeof detail === "string" ? detail : (detail ? JSON.stringify(detail) : "扩展服务 HTTP " + res.status));
    }
    return data;
  }

  function post(url, body, method) {
    return extApi(url, { method: method || "POST", body: JSON.stringify(body || {}) });
  }

  function fmtTime(value) {
    if (!value) return "—";
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return "—";
    const p = (n) => String(n).padStart(2, "0");
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
  }

  function deviceOptions(selected) {
    const chosen = new Set((selected || []).map(Number));
    return devices.map((d) => '<option value="' + d.id + '"' + (chosen.has(Number(d.id)) ? " selected" : "") + ">" +
      esc(d.name) + (d.phone_online ? "（手机在线）" : "") + "</option>").join("");
  }

  function selectedIds(select) {
    return Array.from(select.selectedOptions || []).map((o) => Number(o.value));
  }

  function stopAddonTimer() {
    if (refreshTimer) clearInterval(refreshTimer);
    refreshTimer = null;
  }

  function hideCustom() {
    stopAddonTimer();
    CUSTOM.forEach((name) => {
      const sec = $("#page-" + name);
      if (sec) sec.classList.add("hidden");
    });
  }

  function syncCustomNav(group) {
    CUSTOM.forEach((name) => {
      const btn = $('nav button[data-page="' + name + '"]');
      if (btn) btn.classList.toggle("group-hidden", group !== "wechat");
    });
  }

  async function openCustom(name) {
    if (!CUSTOM.includes(name)) return;
    if (typeof window.stopTimer === "function") window.stopTimer();
    hideCustom();
    $$(".pages-stage > section").forEach((s) => s.classList.add("hidden"));
    $$("nav button[data-page]").forEach((b) => {
      b.classList.toggle("active", b.dataset.page === name);
      b.removeAttribute("aria-current");
    });
    const active = $('nav button[data-page="' + name + '"]');
    if (active) active.setAttribute("aria-current", "page");
    const wrap = $("#subbarWrap");
    if (wrap) wrap.classList.remove("ext-mode");
    $$(".mode-btn[data-group]").forEach((b) => b.classList.toggle("active", b.dataset.group === "wechat"));
    $$("nav button[data-page]").forEach((b) => b.classList.toggle("group-hidden", b.dataset.group !== "wechat"));
    const sec = $("#page-" + name);
    if (sec) sec.classList.remove("hidden");
    const title = name === "wechat-status" ? "运行核对" : name === "group-join" ? "进群任务" : "定时群发";
    const subtitle = name === "wechat-status" ? "看每台手机卡在哪一步；这里不会发送或重发任何内容" : name === "group-join"
      ? "按来源联系人处理群邀请卡；默认暂停，启用后才执行"
      : "使用现有群发通道按时间执行；默认试运行，不真实发送";
    $("#pageTitle").textContent = title;
    $("#pageSubtitle").textContent = subtitle;
    if (name === "wechat-status") await renderStatus();
    else if (name === "group-join") await renderGroupJoin();
    else await renderSchedule();
  }

  function installShell() {
    const nav = $(".subnav");
    const stage = $(".pages-stage");
    if (!nav || !stage || $('nav button[data-page="group-join"]')) return false;
    const campaigns = $('nav button[data-page="campaigns"]');
    if (!campaigns) return false;
    const groupBtn = document.createElement("button");
    groupBtn.type = "button";
    groupBtn.dataset.page = "group-join";
    groupBtn.dataset.group = "wechat";
    groupBtn.innerHTML = "<span>进群任务</span>";
    const schedBtn = document.createElement("button");
    schedBtn.type = "button";
    schedBtn.dataset.page = "campaign-schedule";
    schedBtn.dataset.group = "wechat";
    schedBtn.innerHTML = "<span>定时群发</span>";
    const statusBtn = document.createElement("button");
    statusBtn.type = "button";
    statusBtn.dataset.page = "wechat-status";
    statusBtn.dataset.group = "wechat";
    statusBtn.innerHTML = "<span>运行核对</span>";
    campaigns.after(groupBtn, schedBtn, statusBtn);
    [groupBtn, schedBtn, statusBtn].forEach((btn) => btn.addEventListener("click", () => window.openPage(btn.dataset.page)));
    CUSTOM.forEach((name) => {
      const sec = document.createElement("section");
      sec.id = "page-" + name;
      sec.className = "hidden";
      stage.appendChild(sec);
    });
    $$(".mode-btn[data-group]").forEach((btn) => btn.addEventListener("click", () => {
      syncCustomNav(btn.dataset.group);
      if (btn.dataset.group !== "wechat") hideCustom();
    }));
    $$(".mode-btn[data-ext-page]").forEach((btn) => btn.addEventListener("click", hideCustom));
    const activeGroup = $(".mode-btn.active[data-group]");
    syncCustomNav(activeGroup ? activeGroup.dataset.group : "monitor");
    return true;
  }

  function wrapOpenPage() {
    if (window.__wxaOpenWrapped || typeof window.openPage !== "function") return;
    const original = window.openPage;
    window.openPage = async function (name) {
      if (CUSTOM.includes(name)) return openCustom(name);
      hideCustom();
      return original.apply(this, arguments);
    };
    window.__wxaOpenWrapped = "1";
  }

  /* ---------------- 定时群发 ---------------- */
  const resultNames = {
    stale:"错过执行时间，已跳过",gate:"未开启微信总闸，已跳过", unavailable:"本轮无可用设备，查看各机原因", ok: "已创建批次，各手机实际结果见「运行核对」", dry: "试运行完成（未发送）", busy: "等待上一轮结束",
    waiting:"其他手机排队中",posting:"正在核对是否创建批次",partial:"部分手机需人工核对，其余已派发",manual:"全局人工，未执行",login:"登录已过期，请重新启用计划",offline: "所选手机离线，未执行", "no-device": "没有选择设备",
    "bad-config": "配置有误", reject: "中控拒绝", error: "执行失败",
  };

  function scheduleStatus(cfg) {
    const result = String(cfg.last_result || "");
    const key = result.split(":")[0];
    const parts = [cfg.enabled ? '<b class="wxa-ok">已启用</b>' : "未启用"];
    if (cfg.slot35?.manual?.length) parts.push("转人工设备 " + esc(cfg.slot35.manual.join("、")));
    if (cfg.slot35?.left?.length) parts.push("等待设备 " + esc(cfg.slot35.left.join("、")));
    if (cfg.next_run) parts.push("下次：" + esc(fmtTime(cfg.next_run)));
    if (cfg.last_run) parts.push("上次：" + esc(fmtTime(cfg.last_run)) + "（" + esc(resultNames[key] || result || "—") + "）");
    parts.push(cfg.dry_run !== false ? '<b class="wxa-ok">试运行，不会发送</b>' : '<b class="wxa-bad">真实群发</b>');
    return parts.join(" · ");
  }

  function schedulePayload(root) {
    const form = $("#wxaSchedPayload", root);
    const mode = form.elements.send_mode.value;
    return {
      title: form.elements.title.value.trim() || "定时群发",
      content: form.elements.content.value,
      names: mode === "directory" ? [] : form.elements.names.value.split(/\n/).map((x) => x.trim()).filter(Boolean),
      device_ids: selectedIds(form.elements.device_ids),
      material_id: form.elements.material_id.value ? Number(form.elements.material_id.value) : null,
      send_mode: mode,
      search_x: Number(form.elements.search_x.value || 0.5),
      search_y: Number(form.elements.search_y.value || 0.08),
      result_x: Number(form.elements.result_x.value || 0.5),
      result_y: Number(form.elements.result_y.value || 0.22),
    };
  }

  function scheduleBody(root, enabled) {
    const cfg = scheduleCfg || {};
    const body = {
      mode: $("#wxaSchedMode", root).value,
      start_time: $("#wxaSchedStart", root).value || "21:00",
      interval_min: Number($("#wxaSchedInterval", root).value || 120),
      duration_hours: Number($("#wxaSchedHours", root).value || 6),
      repeat_daily: $("#wxaSchedRepeat", root).checked,
      dry_run: $("#wxaSchedDry", root).checked,
      payload: schedulePayload(root),
    };
    if (enabled !== undefined) body.enabled = enabled;
    if (!body.dry_run && enabled === true) {
      body.confirm_real = "确认真实群发";
    }
    return body;
  }

  async function saveSchedule(root, enabled) {
    if (enabled === true && !$("#wxaSchedDry", root).checked) {
      if (!window.confirm("你已关闭试运行。启用后会按设定时间真实群发，确定继续吗？")) return null;
    }
    if (enabled === true && !schedulePayload(root).device_ids.length) throw new Error("请先选择设备");
    const body = scheduleBody(root, enabled);
    if (enabled === true && !body.dry_run) body.confirm_real = "确认真实群发";
    const res = await post("/api/admin/campaign-schedule", body);
    scheduleCfg = res.cfg;
    $("#wxaSchedStatus", root).innerHTML = scheduleStatus(scheduleCfg);
    return res;
  }

  async function renderSchedule() {
    const root = $("#page-campaign-schedule");
    root.innerHTML = '<div class="panel"><h2>定时群发</h2><p class="muted">正在读取配置…</p></div>';
    try {
      const [devData, matData, data] = await Promise.all([
        mainApi("/api/admin/devices"), mainApi("/api/admin/materials"), extApi("/api/admin/campaign-schedule"),
      ]);
      devices = devData.devices || [];
      materials = matData.materials || [];
      scheduleCfg = data.cfg || {};
      const payload = scheduleCfg.payload || {};
      root.innerHTML = `
        <form id="wxaSchedPayload" class="panel wxa-panel">
          <h2>群发内容</h2>
          <p class="muted">使用通讯录模式时逐个发送，包括已免打扰的群。异常只暂停本机，其他手机继续。</p>
          <div class="wxa-grid">
            <div class="field"><label>标题</label><input name="title" required value="${esc(payload.title || "定时群发")}"></div>
            <div class="field"><label>素材</label><select name="material_id"><option value="">不选素材</option>
              ${materials.map((m) => '<option value="' + m.id + '"' + (Number(payload.material_id) === Number(m.id) ? " selected" : "") + ">" + esc(m.title || m.name || ("素材 " + m.id)) + "</option>").join("")}
            </select></div>
          </div>
          <div class="field"><label>文字内容</label><textarea name="content" rows="7">${esc(payload.content || "")}</textarea></div>
          <div class="field"><label>设备（可多选）</label><select name="device_ids" multiple size="4">${deviceOptions(payload.device_ids)}</select></div>
          <div class="wxa-grid">
            <div class="field"><label>群发方式</label><select name="send_mode">
              <option value="directory">按通讯录群聊顺序</option>
              <option value="wechat">手动填写群名</option>
              <option value="enter">按坐标发送</option>
            </select></div>
            <div class="field wxa-names"><label>群名，一行一个</label><textarea name="names" rows="3">${esc((payload.names || []).join("\n"))}</textarea></div>
          </div>
          <details class="wxa-coords"><summary>坐标参数（仅按坐标发送时使用）</summary><div class="wxa-grid wxa-four">
            <div class="field"><label>搜索框 X</label><input name="search_x" type="number" step="0.01" min="0" max="1" value="${esc(payload.search_x ?? 0.5)}"></div>
            <div class="field"><label>搜索框 Y</label><input name="search_y" type="number" step="0.01" min="0" max="1" value="${esc(payload.search_y ?? 0.08)}"></div>
            <div class="field"><label>首条结果 X</label><input name="result_x" type="number" step="0.01" min="0" max="1" value="${esc(payload.result_x ?? 0.5)}"></div>
            <div class="field"><label>首条结果 Y</label><input name="result_y" type="number" step="0.01" min="0" max="1" value="${esc(payload.result_y ?? 0.22)}"></div>
          </div></details>
        </form>
        <div class="panel wxa-panel">
          <h2>执行时间</h2>
          <div class="wxa-grid wxa-four">
            <div class="field"><label>重复方式</label><select id="wxaSchedMode">
              <option value="daily">每天定时</option><option value="interval">只跑一轮窗口</option>
            </select></div>
            <div class="field"><label>开始时间</label><input id="wxaSchedStart" type="time" value="${esc(scheduleCfg.start_time || "21:00")}"></div>
            <div class="field"><label>每隔（分钟）</label><input id="wxaSchedInterval" type="number" min="1" max="10080" value="${esc(scheduleCfg.interval_min || 120)}"></div>
            <div class="field"><label>持续（小时）</label><input id="wxaSchedHours" type="number" min="0.5" max="168" step="0.5" value="${esc(scheduleCfg.duration_hours || 6)}"></div>
          </div>
          <label class="wxa-check"><input id="wxaSchedRepeat" type="checkbox" ${scheduleCfg.repeat_daily !== false ? "checked" : ""}> 每天重复（只跑一轮窗口时无效）</label>
          <label class="wxa-check wxa-safe"><input id="wxaSchedDry" type="checkbox" ${scheduleCfg.dry_run !== false ? "checked" : ""}> 试运行：只记录结果，不真实群发</label>
          <div class="actions wxa-actions">
            <button id="wxaSchedSave" class="btn secondary" type="button">只保存</button>
            <button id="wxaSchedEnable" class="btn" type="button">保存并启用</button>
            <button id="wxaSchedDisable" class="btn secondary" type="button">停用定时</button>
            <button id="wxaSchedNow" class="btn secondary" type="button">立即试一次</button>
          </div>
          <p id="wxaSchedStatus" class="muted wxa-status">${scheduleStatus(scheduleCfg)}</p>
        </div>`;
      const form = $("#wxaSchedPayload", root);
      form.elements.send_mode.value = payload.send_mode || "directory";
      const syncMode = () => {
        const directory = form.elements.send_mode.value === "directory";
        $(".wxa-names", root).classList.toggle("hidden", directory);
        $(".wxa-coords", root).classList.toggle("hidden", form.elements.send_mode.value !== "enter");
      };
      form.elements.send_mode.addEventListener("change", syncMode);
      syncMode();
      $("#wxaSchedSave", root).onclick = async () => {
        try { await saveSchedule(root); note("定时群发配置已保存"); } catch (e) { note(e.message, true); }
      };
      $("#wxaSchedEnable", root).onclick = async () => {
        try { if (await saveSchedule(root, true)) note(scheduleCfg.dry_run ? "已启用（试运行）" : "已启用真实定时群发"); } catch (e) { note(e.message, true); }
      };
      $("#wxaSchedDisable", root).onclick = async () => {
        try { await saveSchedule(root, false); note("已停用定时群发"); } catch (e) { note(e.message, true); }
      };
      $("#wxaSchedNow", root).onclick = async () => {
        try {
          await saveSchedule(root);
          const real = scheduleCfg.dry_run === false;
          if (real && !window.confirm("当前不是试运行。立即执行会真实群发，确定吗？")) return;
          const res = await post("/api/admin/campaign-schedule/run-now", real ? { confirm_real: "确认真实群发" } : {});
          scheduleCfg = res.cfg;
          $("#wxaSchedStatus", root).innerHTML = scheduleStatus(scheduleCfg);
          note(resultNames[String(res.result || "").split(":")[0]] || res.result || "已执行");
        } catch (e) { note(e.message, true); }
      };
    } catch (e) {
      root.innerHTML = '<div class="panel"><h2>定时群发</h2><p class="error">' + esc(e.message) + '</p><p class="muted">请确认两项扩展服务已启动，然后重新打开本页。</p></div>';
    }
  }

  /* ---------------- 进群任务 ---------------- */
  const groupStatuses = {
    paused: "已暂停", waiting: "等待执行", running: "执行中", done: "已完成",
    failed: "需人工处理", cancelled: "已取消",
  };

  function groupBody(root, enabled) {
    const after = {
      mute: $("#wxaGroupMute", root).checked,
      collapse: $("#wxaGroupCollapse", root).checked,
      save_contacts: $("#wxaGroupSave", root).checked,
    };
    const body = {
      listen_codes: $("#wxaGroupListen", root).checked,
      codes: $("#wxaGroupCodes", root).value.split(/[,，\n]/).map((x) => x.trim()).filter(Boolean),
      first_delay_minutes: Number($("#wxaGroupFirst", root).value || 30),
      batch_size: Number($("#wxaGroupBatch", root).value || 5),
      batch_gap_minutes: Number($("#wxaGroupGap", root).value || 180),
      daily_cap: Number($("#wxaGroupCap", root).value || 10),
      card_timeout_sec: Number($("#wxaGroupTimeout", root).value || 90),
      join_gap_sec_min: Number($("#wxaGroupMin", root).value || 20),
      join_gap_sec_max: Number($("#wxaGroupMax", root).value || 60),
      after_join: after,
      devices: selectedIds($("#wxaGroupDevices", root)),
    };
    if (enabled !== undefined) body.enabled = enabled;
    if (enabled === true) body.confirm_execute = "确认进群";
    return body;
  }

  async function saveGroup(root, enabled) {
    if (enabled === true && !window.confirm("启用后，等待中的进群任务会真实操作手机。确定启用吗？")) return null;
    const res = await post("/api/admin/group-join", groupBody(root, enabled));
    groupCfg = res.cfg;
    paintGroupStatus(root);
    return res;
  }

  function paintGroupStatus(root) {
    const box = $("#wxaGroupStatus", root);
    if (!box || !groupCfg) return;
    box.innerHTML = (groupCfg.enabled ? '<b class="wxa-ok">进群已启用</b>' : "进群未启用（任务不会执行）") +
      " · 免打扰 " + (groupCfg.after_join.mute ? "开" : "关") +
      " · 保存通讯录 " + (groupCfg.after_join.save_contacts ? "开" : "关") +
      " · 折叠群聊 " + (groupCfg.after_join.collapse ? '开' : "关") +
      " · 暗号监听 " + (groupCfg.listen_codes ? "开" : "关");
  }

  function taskRows(tasks) {
    if (!tasks.length) return '<div class="wxa-empty">等待新私信暗号 8877进群。好友申请和普通私信不触发。</div>';
    return `<div class="wxa-table-wrap"><table><thead><tr><th>编号 / 设备</th><th>来源联系人</th><th>进度</th><th>状态 / 下次</th><th>说明</th><th>操作</th></tr></thead><tbody>
      ${tasks.map((t) => `<tr>
        <td>#${t.id}<div class="muted">${esc((devices.find((d) => Number(d.id) === Number(t.device_id)) || {}).name || ("设备 " + t.device_id))}</div></td>
        <td>${esc(t.contact)}</td>
        <td>新进 ${t.joined} · 已在群 ${t.already} · 失败 ${t.failed}</td>
        <td>${esc(groupStatuses[t.status] || t.status)}<div class="muted">${t.next_run_at ? esc(fmtTime(t.next_run_at)) : "—"}</div></td>
        <td>${esc(t.last_error || (t.command_id ? "指令 #" + t.command_id : ""))}</td>
        <td><div class="wxa-row-actions">
          ${t.status === "waiting" || t.status === "running" ? '<button class="btn small secondary" data-gtask="' + t.id + '" data-action="pause">暂停</button>' : ""}
          ${t.status === "paused" ? '<button class="btn small" data-gtask="' + t.id + '" data-action="resume">' + "继续" + "</button>" : ""}
          ${!t.command_id && !["done", "cancelled"].includes(t.status) ? '<button class="btn small secondary" data-gtask="' + t.id + '" data-action="cancel">取消</button>' : ""}
          ${!t.command_id && ["done","failed","cancelled"].includes(t.status) ? '<button class="btn small secondary" data-gtask="' + t.id + '" data-action="delete">删除</button>' : ""}
        </div></td>
      </tr>`).join("")}
    </tbody></table></div>`;
  }

  async function refreshGroupTasks(root) {
    const data = await extApi("/api/admin/group-join");
    groupCfg = data.cfg;
    paintGroupStatus(root);
    const box = $("#wxaGroupTasks", root);
    if (box) box.innerHTML = taskRows(data.tasks || []);
  }

  async function renderGroupJoin() {
    const root = $("#page-group-join");
    root.innerHTML = '<div class="panel"><h2>进群任务</h2><p class="muted">正在读取配置…</p></div>';
    try {
      const [devData, data] = await Promise.all([mainApi("/api/admin/devices"), extApi("/api/admin/group-join")]);
      devices = devData.devices || [];
      groupCfg = data.cfg || {};
      const after = groupCfg.after_join || {};
      root.innerHTML = `
        <div class="panel wxa-panel">
          <h2>进群设置</h2>
          <p class="muted">新老好友私信暗号后，只处理该联系人发来的邀请卡。同一账号和联系人最多下发一次。</p>
          <div class="field"><label>私信包含暗号</label><input readonly id="wxaGroupCodes" value="8877进群"></div>
          <label class="wxa-check"><input id="wxaGroupListen" type="checkbox" ${groupCfg.listen_codes ? "checked" : ""}> 监听新来信暗号并自动建任务</label>
          <p class="muted wxa-warning">暗号不进入 AI 回复。静默联系人仅留存。已进群、已在群或结果不明均锁定。删除列表记录不会解除锁定。</p>
          <div class="field"><label>允许使用暗号的设备（不选表示全部）</label><select id="wxaGroupDevices" multiple size="4">${deviceOptions(groupCfg.devices)}</select></div>
          <div class="wxa-grid wxa-four">
            <div class="field"><label>首次等待（分钟）</label><input id="wxaGroupFirst" type="number" min="0" value="${esc(groupCfg.first_delay_minutes)}"></div>
            <div hidden><label>每批数量</label><input id="wxaGroupBatch" type="number" min="1" value="${esc(groupCfg.batch_size)}"></div>
            <div hidden><label>批间隔（分钟）</label><input id="wxaGroupGap" type="number" min="1" value="${esc(groupCfg.batch_gap_minutes)}"></div>
            <div class="field"><label>每天新进上限</label><input id="wxaGroupCap" type="number" min="1" value="${esc(groupCfg.daily_cap)}"></div>
            <div class="field"><label>单卡超时（秒）</label><input id="wxaGroupTimeout" type="number" min="30" value="${esc(groupCfg.card_timeout_sec)}"></div>
            <div hidden><label>卡间隔下限（秒）</label><input id="wxaGroupMin" type="number" min="1" value="${esc(groupCfg.join_gap_sec_min)}"></div>
            <div hidden><label>卡间隔上限（秒）</label><input id="wxaGroupMax" type="number" min="1" value="${esc(groupCfg.join_gap_sec_max)}"></div>
          </div>
          <div class="wxa-checks">
            <label class="wxa-check"><input id="wxaGroupMute" type="checkbox" checked disabled> 进群后开消息免打扰</label>
            <label class="wxa-check"><input id="wxaGroupSave" type="checkbox" checked disabled> 保存到通讯录</label>
            <label class="wxa-check"><input id="wxaGroupCollapse" type="checkbox" checked disabled> 折叠该群聊天</label>
          </div>
          <div class="actions wxa-actions">
            <button id="wxaGroupSaveCfg" class="btn secondary" type="button">只保存</button>
            <button id="wxaGroupEnable" class="btn" type="button">保存并启用进群</button>
            <button id="wxaGroupDisable" class="btn secondary" type="button">停用进群</button>
          </div>
          <p id="wxaGroupStatus" class="muted wxa-status"></p>
        </div>
        <div class="panel wxa-panel"><h2>任务列表</h2><div id="wxaGroupTasks">${taskRows(data.tasks || [])}</div></div>`;
      paintGroupStatus(root);
      $("#wxaGroupSaveCfg", root).onclick = async () => {
        try { await saveGroup(root); note("进群设置已保存，执行开关未变"); } catch (e) { note(e.message, true); }
      };
      $("#wxaGroupEnable", root).onclick = async () => {
        try { if (await saveGroup(root, true)) note("进群已启用"); } catch (e) { note(e.message, true); }
      };
      $("#wxaGroupDisable", root).onclick = async () => {
        try { await saveGroup(root, false); note("进群已停用"); } catch (e) { note(e.message, true); }
      };
      $("#wxaGroupTasks", root).onclick = async (event) => {
        const btn = event.target.closest("[data-gtask]");
        if (!btn) return;
        const id = btn.dataset.gtask;
        const action = btn.dataset.action;
        if (action === "delete" && !window.confirm("只删除这条进群记录，确定吗？")) return;
        try {
          if (action === "delete") await extApi("/api/admin/group-join/tasks/" + id, { method: "DELETE" });
          else await post("/api/admin/group-join/tasks/" + id + "/" + action, {});
          await refreshGroupTasks(root);
        } catch (e) { note(e.message, true); }
      };
      stopAddonTimer();
      refreshTimer = setInterval(() => {
        if (!$("#page-group-join") || $("#page-group-join").classList.contains("hidden")) return stopAddonTimer();
        refreshGroupTasks(root).catch(() => {});
      }, 5000);
    } catch (e) {
      root.innerHTML = '<div class="panel"><h2>进群任务</h2><p class="error">' + esc(e.message) + '</p><p class="muted">请确认两项扩展服务已启动，然后重新打开本页。</p></div>';
    }
  }

  /* ---------------- 运行核对（W31） ---------------- */
  const pageNames = { none: "暂无记录", home: "已在微信首页", unconfirmed: "正在核对首页", stuck: "未确认，已暂停" };
  const batchNames = { sent: "完成", failed: "失败", stopped: "已停止", running: "进行中", pending: "排队" };
  const utc = (v) => v ? fmtTime(String(v).replace(" ", "T").slice(0, 19) + "Z") : "—";
  const table = (head, rows, empty) => rows.length ? '<div class="wxa-table-wrap"><table><thead><tr>' + head.map((h) => "<th>" + h + "</th>").join("") +
    "</tr></thead><tbody>" + rows.map((r) => "<tr>" + r.map((v) => "<td>" + v + "</td>").join("") + "</tr>").join("") + "</tbody></table></div>" : '<div class="wxa-empty">' + empty + "</div>";
  const btn = (attrs, text, second) => '<button type="button" class="btn small' + (second ? " secondary" : "") + '" ' + attrs + ">" + text + "</button>";

  // W32: notification receipt, friend acceptance and conversation are different results.
  function friendRows32(d) {
    const events = new Map();
    const jobs = new Map((d.friends || []).map(f => [f.assignment,f]));
    const seen = new Set();
    const states = {expired:"已过期，未执行",inactive:"未启用",new:"等待处理",armed:"待分派",muted:"已静默",checking:"核验中",ready:"等待发送",stopped:"已停止",identity:"申请人不明，待核对",executed:"手机已执行"};
    const out=[];
    for (const item of (d.log || [])) {
      if(item.event !== "friend32") continue;
      const [key,state] = String(item.detail).split(":");
      if(!/^\d+$/.test(key) || events.has(key)) continue;
      const f = jobs.get(item.assignment);
      const row = {inbox:Number(key),device:item.device, at:item.at, assignment:item.assignment, accepted:"未确认",
        greeting:"未发送", home:"—", last_error:states[state] || state, ...f};
      if(f && f.greeting==="已送达") row.greeting="手机已执行发送";
      if(f && f.greeting==="未发送" && !f.last_error && ["ready","checking"].includes(state)) row.greeting=states[state];
      if(!f && item.assignment) {row.greeting="待查回执";row.last_error="请查历史任务";}
      if(!f && !item.assignment && ["expired","inactive","muted"].includes(state))row.accepted="未执行";
      events.set(key,row); out.push(row);
      if(item.assignment)seen.add(item.assignment);
    }
    for(const f of jobs.values()) if(!seen.has(f.assignment))
      out.push({...f,at:f.created_at,greeting:f.greeting==="已送达"?"手机已执行发送":f.greeting});
    return out.sort((a,b)=>String(b.at).localeCompare(String(a.at)));
  }
  let recent32=null;
  window.hidFriendState32=async ()=>{
    if(!recent32 || Date.now()-recent32.time>3000)
      recent32={time:Date.now(),data:extApi("/api/admin/w31/status").then(friendRows32)};
    return recent32.data;
  };
  function statusHtml(d) {
    const name = (id) => esc((d.devices.find((x) => Number(x.id) === Number(id)) || {}).name || "设备 " + id);
    return '<div class="panel wxa-panel"><h2>微信沟通 · W36</h2><div class="actions"><button type="button" class="primary" data-w36-open>沟通复盘与接待设置</button><span class="muted">补充回复、语音转写、日常沟通与人工处理</span></div></div>' +
     '<div class="panel wxa-panel"><h2>手机</h2>'  + table(["手机", "心跳", "领任务", "页面", "提醒"], d.devices.map((x) => [
      name(x.id), x.phone ? "正常" : "离线", (x.waiting ? x.waiting + " 条等待领取" : "没有积压") + '<div class="muted">最近领取 ' + utc(x.last_claim && x.last_claim.delivered_at) + "</div>",
      esc(pageNames[x.page] || x.page) + '<div class="muted">' + esc(x.page_reason || "") + "</div>",
      (x.alert ? '<b class="wxa-bad">' + esc(x.alert) + "</b>" : "—") + (x.page === "stuck" ? "<div>" + btn('data-w31-page="' + x.id + '"', "手机已处理，重新核对") + "</div>" : ""),
    ]), "没有设备") + "</div>" +
    ((d.busy||[]).length||(d.wait||[]).length||(d.uncertain||[]).length ? '<div class="panel wxa-panel"><h2>待核对与排队</h2>' +
      (d.busy||[]).map(x=>'<p class="wxa-bad">'+name(x.device)+' 已转人工 · '+esc(x.reason)+'</p>').join('') +
      (d.wait||[]).map(x=>'<p>'+name(x.device)+' · '+Number(x.n)+' 条来信等群发结束并核实首页</p>').join('') +
      ((d.uncertain||[]).length ? table(["手机","联系人","指令","结果未知，先核对手机"], d.uncertain.map(x=>[name(x.device),esc(x.name),'#'+Number(x.cmd),btn('data-w35-checked="'+Number(x.cmd)+'"', "已核对，只恢复新来信")]),"") : "")+'</div>' : '') +
    '<div class="panel wxa-panel"><h2>首次来信，等你核实</h2><p class="muted">中控看不到这些联系人是否被免打扰或屏蔽，所以没有打开聊天。核实后只影响以后的来信，旧消息不会补发。</p>' +
      '<label class="wxa-check"><input id="w31First" type="checkbox" ' + (d.first_contact === "hold" ? "checked" : "") + "> 首次来信先等人工核实</label>" +
      table(["手机", "联系人", "时间", "操作"], d.first.map((x) => [name(x.device_id), esc(x.contact), utc(x.created_at), '<div class="wxa-row-actions">' +
        btn('data-w31-inbox="' + x.id + '" data-act="allow"', "可以接待") + btn('data-w31-inbox="' + x.id + '" data-act="silent"', "已免打扰", 1) + btn('data-w31-inbox="' + x.id + '" data-act="blocked"', "已屏蔽", 1) + "</div>"]), "没有待核实的联系人") +
      '<p class="muted">另有 ' + Number(d.notices) + " 条微信系统提示只做了记录，没有当成来信。</p></div>" +
    '<div class="panel wxa-panel"><h2>最近群发，按手机看</h2><p class="muted">一台失败不代表整批失败。已成功的手机不用重发。</p>' +
      table(["批次", "手机", "已发", "结果", "卡在哪"], d.batches.flatMap((b) => b.devices.map((x) => ["#" + b.id + " " + esc(b.title) + '<div class="muted">' + utc(b.created_at) + "</div>", name(x.device), x.sent + " 个群", esc(batchNames[x.status] || x.status),
        esc(x.why || "") + '<div class="muted">' + esc([x.step, x.error].filter(Boolean).join(" · ")) + "</div>"])), "还没有群发记录") + "</div>" +
    ((d.follows||[]).length ? '<div class="panel wxa-panel"><h2>最近跟进</h2><p class="muted">满 24 小时后，在 10:00–20:00 跟进一次。停止或取消的消息不会补发。</p>'+
      table(["手机","最早跟进时间","状态","任务"],d.follows.map(x=>[name(x.device),utc(x.due),esc(x.state==="waiting"&&!x.capable ? "等待 1.6.8 核实首页" : ({waiting:"等待时间与接待条件",cancelled:"来信或接待状态变化",paused:"到期时已暂停",scheduled:"已排队",stopped:"未核实，停止",executed:"手机已执行",expired:"已过期",skipped:"已跳过"})[x.state]||x.state),x.task?"#"+Number(x.task):"—"]),"")+'</div>' : '') +
    '<div class="panel wxa-panel"><h2>好友接待明细 · W35</h2><p class="muted">收到好友通知只表示入库。发送以手机操作回执为准，未确认对方已读。</p>' +
    table(["手机 / 时间","来信 / 任务","通过好友","开场白","回到首页","原因"],friendRows32(d).map(x=>[name(x.device)+'<div class="muted">'+utc(x.at)+'</div>', (x.inbox?"#"+x.inbox:"—")+" / "+(x.assignment?"#"+Number(x.assignment):"—"),esc(x.accepted),esc(x.greeting),esc(x.home),esc(x.last_error || "")]),"还没有记录") + "</div>";
  }

  async function renderStatus() {
    const root = $("#page-wechat-status");
    const draw = async () => { root.innerHTML = statusHtml(await extApi("/api/admin/w31/status")); };
    root.innerHTML = '<div class="panel"><p class="muted">正在读取…</p></div>';
    root.onclick = async (event) => {
      if (event.target.closest('[data-w36-open]')) { window.hidConversation36({extApi,post,esc}); return; }
      const b = event.target.closest("[data-w31-page],[data-w31-inbox],[data-w35-checked]");
      if (!b) return;
      b.disabled = true;
      try {
        if (b.dataset.w35Checked) {
          if (!confirm("已经核对手机上的发送结果？恢复后只接收新的来信，旧消息不会重发。")) { b.disabled=false; return; }
          await post("/api/admin/w35/checked/"+b.dataset.w35Checked);note("已解除本次发送保护，未重发");
        } else if (b.dataset.w31Page) { await post("/api/admin/w31/page/" + b.dataset.w31Page + "/recheck"); note("会让手机重新核对一次首页"); }
        else { await post("/api/admin/w31/contact/" + b.dataset.w31Inbox, { action: b.dataset.act }); note("已登记，旧消息没有补发"); }
        await draw();
      } catch (e) { b.disabled = false; note(e.message, true); }
    };
    root.onchange = async (event) => {
      if (event.target.id !== "w31First") return;
      const hold = event.target.checked;
      if (!hold && !window.confirm("关闭后，首次来信会直接打开聊天，可能误开已屏蔽的联系人。确定关闭？")) { event.target.checked = true; return; }
      try { await post("/api/admin/w31/first-contact", { mode: hold ? "hold" : "open" }); note("已保存"); } catch (e) { event.target.checked = !hold; note(e.message, true); }
    };
    try { await draw(); } catch (e) { root.innerHTML = '<div class="panel"><p class="error">' + esc(e.message) + "</p></div>"; return; }
    stopAddonTimer();
    refreshTimer = setInterval(() => {
      if (root.classList.contains("hidden")) return stopAddonTimer();
      draw().catch(() => {});
    }, 5000);
  }

  function boot() {
    const ok = installShell();
    wrapOpenPage();
    return ok;
  }

  if (!boot()) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
    else { setTimeout(boot, 80); setTimeout(boot, 600); }
  }
  window.HIDWechatAddons = { boot, statusHtml, open: openCustom, health: () => extApi("/api/health") };
})();
