const $ = (sel) => document.querySelector(sel);
const pages = ["board", "devices", "tasks", "copies", "queue", "shots", "campaigns", "inbox", "materials", "live", "logs", "recruiting", "ai"];
const titles = { board: "看板", devices: "设备", tasks: "任务", copies: "文案库", queue: "队列", shots: "截图", campaigns: "群发", inbox: "私信", materials: "素材", live: "画面", logs: "日志", recruiting: "自动接待", ai: "AI 接口" };
let groups = [];
let devices = [];
let timer = null;
let liveFrameTimer = null;

const savedInputs = new Map();

function readInputState(key) {
  if (savedInputs.has(key)) return savedInputs.get(key);
  try {
    return JSON.parse(localStorage.getItem("hid:" + key));
  } catch {
    return null;
  }
}

function writeInputState(key, value) {
  savedInputs.set(key, value);
  try {
    if (value === null) localStorage.removeItem("hid:" + key);
    else localStorage.setItem("hid:" + key, JSON.stringify(value));
  } catch {
    // Preserve edits in this tab when browser storage is unavailable.
  }
}

// 私信「已回过」目前只能记在本机：后端没有标记已处理的接口，failed 又是终态。
const HANDLED_INBOX_LIMIT = 500;

function handledInboxIds() {
  const stored = readInputState("handledInbox");
  if (!Array.isArray(stored)) return [];
  return stored.map(Number).filter((id) => id > 0);
}

function inboxHandledSet() {
  return new Set(handledInboxIds());
}

function markInboxHandled(ids) {
  const list = (Array.isArray(ids) ? ids : [ids]).map(Number).filter((id) => id > 0);
  if (!list.length) return;
  const merged = handledInboxIds();
  for (const id of list) if (!merged.includes(id)) merged.push(id);
  writeInputState("handledInbox", merged.slice(-HANDLED_INBOX_LIMIT));
}

function unmarkInboxHandled(id) {
  const value = Number(id);
  writeInputState("handledInbox", handledInboxIds().filter((row) => row !== value));
}

function clearHandledInbox() {
  writeInputState("handledInbox", []);
}

function bindDraft(form) {
  const key = "draft:" + form.id;
  const fields = Array.from(form.elements).filter((field) =>
    field.name && !field.matches("[data-no-draft]") && field.matches("input, textarea, select") &&
    !["password", "file", "hidden"].includes(field.type)
  );
  // 页面永远以服务器数据为准：不再把 localStorage 里的旧草稿填回输入框。
  // 旧行为会拿浏览器里的旧快照盖掉「库里已经改好的值」，用户一点保存就把旧值写回数据库。
  writeInputState(key, null);
  const capture = (event) => {
    const field = event.target;
    if (!fields.includes(field)) return;
    const current = readInputState(key) || {};
    if (field.multiple) current[field.name] = Array.from(field.selectedOptions, (option) => option.value);
    else if (field.type === "checkbox") current[field.name] = field.checked;
    else current[field.name] = field.value;
    writeInputState(key, current);
  };
  form.addEventListener("input", capture);
  form.addEventListener("change", capture);
}

function clearDraft(form) {
  writeInputState("draft:" + form.id, null);
}

// 草稿只用来判断「改了没存就想走」，不再拿来覆盖页面内容。

function parseUtc(value) {
  const text = String(value || "").trim().replace(" ", "T");
  if (!text) return NaN;
  return Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(text) ? text : text + "Z");
}

function pad2(n) { return String(n).padStart(2, "0"); }
function serverTimeToLocal(value) {
  const stamp = parseUtc(value);   // 复用上面设备心跳那套口径，别写第二份
  return Number.isFinite(stamp) ? new Date(stamp) : null;
}
function fmtServerStamp(value) {
  const d = serverTimeToLocal(value);
  if (!d) return value ? String(value) : "—";
  const now = new Date();
  const hhmm = `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  if (d.toDateString() === now.toDateString()) return hhmm;
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (d.toDateString() === yesterday.toDateString()) return `昨天 ${hhmm}`;
  const ymd = `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
  return d.getFullYear() === now.getFullYear() ? `${ymd} ${hhmm}` : `${d.getFullYear()}-${ymd} ${hhmm}`;
}


function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

function toast(text) {
  const node = $("#toast");
  node.textContent = text;
  node.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => node.classList.add("hidden"), 2200);
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const text = await response.text();
  let data = {};
  if (text) {
    try { data = JSON.parse(text); } catch { data = { detail: text }; }
  }
  if (response.status === 401 && !url.endsWith("/api/auth/login")) {
    showLogin();
    throw new Error("未登录");
  }
  if (!response.ok) {
    const detail = data.detail || "请求失败";
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data;
}

function showLogin() {
  $("#loginView").classList.remove("hidden");
  $("#appView").classList.add("hidden");
  stopTimer();
}

function showApp() {
  $("#loginView").classList.add("hidden");
  $("#appView").classList.remove("hidden");
}

function stopTimer() {
  if (timer) clearInterval(timer);
  timer = null;
  if (liveFrameTimer) clearInterval(liveFrameTimer);
  liveFrameTimer = null;
}

function chip(status) {
  if (status === "success" || status === "done") return "ok";
  if (status === "failed") return "bad";
  if (status === "running" || status === "active") return "run";
  return "";
}

async function boot() {
  try {
    await api("/api/auth/me");
    showApp();
    await openPage("board");
  } catch {
    showLogin();
  }
}

$("#loginForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#loginError").textContent = "";
  try {
    await api("/api/auth/login", { method: "POST", body: JSON.stringify({ password: $("#password").value }) });
    showApp();
    await openPage("board");
  } catch (error) {
    $("#loginError").textContent = error.message;
  }
});

$("#logoutBtn").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST", body: "{}" });
  showLogin();
});

document.querySelectorAll("nav button").forEach((button) => {
  button.addEventListener("click", () => openPage(button.dataset.page));
});

async function openPage(name) {
  document.querySelectorAll("nav button").forEach((button) => {
    button.classList.toggle("active", button.dataset.page === name);
  });
  pages.forEach((page) => $("#page-" + page).classList.toggle("hidden", page !== name));
  $("#pageTitle").textContent = titles[name];
  stopTimer();
  if (typeof closeChatDrawer === "function") closeChatDrawer();
  if (name === "board") {
    await renderBoard();
    timer = setInterval(renderBoard, 3000);
  } else if (name === "devices") await renderDevices();
  else if (name === "tasks") {
    await renderTasks();
    if (!$("#page-tasks").classList.contains("hidden")) {
      timer = setInterval(() => refreshTaskList().catch(() => {}), 3000);
    }
  } else if (name === "copies") await renderCopies();
  else if (name === "queue") {
    await renderQueue();
    timer = setInterval(renderQueue, 3000);
  }   else if (name === "shots") await renderShots();
  else if (name === "campaigns") {
    await renderCampaigns();
    if (!$("#page-campaigns").classList.contains("hidden")) {
      timer = setInterval(() => refreshCampaigns().catch(() => {}), 3000);
    }
  }
  else if (name === "inbox") await renderInbox();
  else if (name === "materials") await renderMaterials();
  else if (name === "live") await renderLive();
  else if (name === "logs") await renderLogs();
  else if (name === "recruiting") await renderRecruiting();
  else if (name === "ai") await renderAI();
}

async function loadBasics() {
  const [groupData, deviceData] = await Promise.all([
    api("/api/admin/groups"),
    api("/api/admin/devices"),
  ]);
  groups = groupData.groups;
  devices = deviceData.devices;
}

function deviceOptions(selected) {
  return devices.map((device) => {
    const mark = selected && selected.includes(device.id) ? " selected" : "";
    return `<option value="${device.id}"${mark}>${esc(device.name)}</option>`;
  }).join("");
}

async function renderBoard() {
  const data = await api("/api/admin/dashboard");
  const root = $("#page-board");
  const active = document.activeElement;
  if (active && root.contains(active) && ["INPUT", "TEXTAREA", "SELECT"].includes(active.tagName)) return;
  root.innerHTML = `
    <div class="stats">
      <div class="stat">设备<b>${data.counts.devices}</b></div>
      <div class="stat">在线<b>${data.counts.online}</b></div>
      <div class="stat">执行中<b>${data.counts.running}</b></div>
      <div class="stat">失败<b>${data.counts.failed}</b></div>
    </div>
    <div class="help">
      设备访问地址 <b>${esc(data.public_base_url || ("http://" + data.lan_ip + ":" + data.port))}</b>。
      中控在独立网络。手机和板子在同一个网，板子用 USB 有线 HID 控制手机。两边都填写下面的公网地址来访问中控。
      中控只下发文本，手机端自己写入剪贴板。截图按需触发，先亮屏再拍，图片存在本机 uploads 目录，可在「截图」页回看。
      当前全局并发上限 ${esc(data.max_concurrent)}。手机离线按 45 秒计算：超过 45 秒没有拉取、心跳或上传，就显示离线，不会一直停在旧的在线状态。看板大约每 3 秒刷新。
    </div>
    <form id="runtimeForm" class="panel" style="margin-bottom:12px">
      <div class="row">
        <div class="field"><label>公网访问地址</label><input name="public_base_url" placeholder="http://公网IP:8787" /></div>
        <div class="field"><label>全局并发</label><input name="max_concurrent" type="number" min="0" /></div>
        <div class="field"><label>全局每分钟上限</label><input name="global_rate_per_min" type="number" min="0" /></div>
      </div>
      <div class="row">
        <div class="field"><label>私信后静默秒数</label><input name="private_quiet_sec" type="number" min="0" /></div>
      </div>
      <div class="actions">
        <button class="btn" type="submit">保存地址和并发</button>
        <button id="pauseAll" class="btn secondary" type="button">暂停全部任务和群发</button>
      </div>
    </form>
    <form id="passwordForm" class="panel" style="margin-bottom:12px">
      <div class="row">
        <div class="field"><label>原密码</label><input name="old_password" type="password" /></div>
        <div class="field"><label>新密码（至少 8 位）</label><input name="new_password" type="password" /></div>
      </div>
      <div class="actions"><button class="btn secondary" type="submit">修改管理密码</button></div>
      <p id="passwordError" class="error"></p>
    </form>
    <div class="cards">
      ${data.devices.map((device) => `
        <article class="card">
          <h3><i class="dot ${device.online ? "on" : "off"}"></i>${esc(device.name)}</h3>
          <div class="muted">${device.esp_online ? "板子在线" : "板子离线"} · ${device.phone_online ? "手机在线" : "手机离线"} · ${esc(device.account_key || "未绑账号")}</div>
          <p>${esc(device.phone_label || "未填手机备注")} · ${device.screen_w}×${device.screen_h} · ${device.paste_mode === "long_press" ? "长按粘贴" : "Ctrl+V"} · ${device.input_mode === "accessibility" ? "无障碍补点" : "USB HID"} · ${device.control_mode === "manual" ? "人工接管" : "自动"}</p>
          <div class="muted">最近心跳 ${esc(device.last_seen || "还没有")}</div>
        </article>
      `).join("") || `<div class="card">还没有设备。到「设备」页添加，或一次生成 4 台。</div>`}
    </div>`;
  const runtime = $("#runtimeForm");
  const saved = await api("/api/admin/runtime");
  runtime.public_base_url.value = saved.public_base_url || "";
  runtime.max_concurrent.value = saved.max_concurrent;
  runtime.global_rate_per_min.value = saved.global_rate_per_min || 0;
  runtime.private_quiet_sec.value = saved.private_quiet_sec ?? 180;
  runtime.addEventListener("submit", async (event) => {
    event.preventDefault();
    await api("/api/admin/runtime", {
      method: "PUT",
      body: JSON.stringify({
        public_base_url: runtime.public_base_url.value.trim(),
        max_concurrent: Number(runtime.max_concurrent.value),
        global_rate_per_min: Number(runtime.global_rate_per_min.value),
        command_lease_sec: saved.command_lease_sec,
        command_max_deliveries: saved.command_max_deliveries,
        private_quiet_sec: Number(runtime.private_quiet_sec.value),
      }),
    });
    toast("已保存");
    await renderBoard();
  });
  $("#pauseAll").addEventListener("click", async () => {
    await api("/api/admin/pause-all", { method: "POST", body: "{}" });
    toast("已暂停");
    await renderBoard();
  });
  const passwordForm = $("#passwordForm");
  passwordForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    $("#passwordError").textContent = "";
    try {
      await api("/api/admin/password", {
        method: "POST",
        body: JSON.stringify({
          old_password: passwordForm.old_password.value,
          new_password: passwordForm.new_password.value,
        }),
      });
      toast("密码已修改");
      passwordForm.reset();
    } catch (error) {
      $("#passwordError").textContent = error.message;
    }
  });
}

async function renderDevices() {
  await loadBasics();
  const lic = await api("/api/admin/license").catch(() => ({ enforced: false, valid: true, reason: "自用模式" }));
  const root = $("#page-devices");
  root.innerHTML = `
    <div class="layout">
      <form id="deviceForm" class="panel">
        <h2>添加设备</h2>
        <div class="field"><label>名称</label><input name="name" required placeholder="手机1" /></div>
        <div class="field"><label>账号标识</label><input name="account_key" required placeholder="account-1，三方绑定用，不能重复" /></div>
        <div class="field"><label>账号名称</label><input name="account_name" placeholder="可选显示名" /></div>
        <div class="field"><label>分组</label><select name="group_id"><option value="">未分组</option>
          ${groups.map((group) => `<option value="${group.id}">${esc(group.name)}</option>`).join("")}
        </select></div>
        <div class="field"><label>新分组</label><input name="new_group" placeholder="留空则用上面的分组" /></div>
        <div class="field"><label>手机备注</label><input name="phone_label" placeholder="motorola edge S30" /></div>
        <div class="row">
          <div class="field"><label>宽</label><input name="screen_w" type="number" value="1080" /></div>
          <div class="field"><label>高</label><input name="screen_h" type="number" value="2400" /></div>
        </div>
        <div class="field"><label>机型</label><input name="model_name" placeholder="motorola edge S30" /></div>
        <div class="field"><label>粘贴方式</label><select name="paste_mode"><option value="ctrl_v">Ctrl+V</option><option value="long_press">长按后点粘贴</option></select></div>
        <div class="field"><label>点击方式</label><select name="input_mode"><option value="hid">板子 USB HID</option><option value="accessibility">手机无障碍补点</option></select></div>
        <div class="field"><label>指针</label><select name="pointer_mode"><option value="digitizer">绝对触摸</option><option value="mouse">相对鼠标</option></select></div>
        <div class="field"><label>系统版本</label><input name="os_version" placeholder="Android 13" /></div>
        <div class="field"><label>线路</label><input name="line_name" placeholder="静态线路 A" /></div>
        <div class="field"><label>回调地址</label><input name="callback_url" placeholder="可选。截图指令生成时中控 POST 一次。地址要中控能访问到；访问不到时手机仍轮询" /></div>
        <div class="actions"><button class="btn" type="submit">保存</button></div>
        <p id="deviceError" class="error"></p>
      </form>
      <div>
        <div class="panel" style="margin-bottom:12px;padding:12px">
          <div class="split">
            <div>
              <strong>硬件授权状态：</strong>
              <span class="chip ${lic.valid ? "ok" : "bad"}">${lic.enforced ? (lic.valid ? `已授权 · ${esc(lic.customer || "")}（到期 ${esc(lic.expires_at || "-")}，上限 ${lic.max_devices} 台）` : `未授权：${esc(lic.reason || "")}`) : "自用/开发模式（未放 license.lic，不限制硬件）"}</span>
            </div>
            <button id="activateLicBtn" class="btn small secondary" type="button">导入/更新授权文件</button>
          </div>
          ${lic.enforced && (lic.allowed_chips || []).length ? `<div class="muted" style="margin-top:6px">已绑定板子芯片ID：${esc((lic.allowed_chips || []).join(" , "))}</div>` : ""}
        </div>
        <div class="panel" style="margin-bottom:12px;padding:12px">
          <div class="split" style="margin-bottom:8px">
            <strong>ESP32-S3 一键配板子（免编译，插串口 1 秒写 WiFi + 令牌）</strong>
            <span id="espProvStatus" class="muted">先填好下方 WiFi，再点对应设备的「一键配板子」</span>
          </div>
          <div class="row" style="align-items:flex-end">
            <div class="field" style="margin:0"><label>WiFi 名称</label><input id="espWifi" placeholder="输入2.4G WiFi名称" value="${esc(localStorage.getItem("esp_wifi") || "")}" /></div>
            <div class="field" style="margin:0"><label>WiFi 密码</label><input id="espPass" placeholder="输入WiFi密码" value="${esc(localStorage.getItem("esp_pass") || "")}" /></div>
            <div class="field" style="margin:0"><label>中控地址（填局域网IP）</label><input id="espServer" placeholder="http://192.168.1.110:8787" value="${esc(localStorage.getItem("esp_server") || (location.hostname === "127.0.0.1" || location.hostname === "localhost" ? "http://192.168.1.110:8787" : location.origin))}" /></div>
          </div>
        </div>
        <div class="split" style="margin-bottom:10px">
          <strong>设备列表</strong>
          <button id="seedBtn" class="btn secondary" type="button">生成 4 台示例</button>
        </div>
        <table>
          <thead><tr><th>设备</th><th>令牌</th><th>状态</th><th></th></tr></thead>
          <tbody>
            ${devices.map((device) => `
              <tr>
                <td><b>${esc(device.name)}</b><div class="muted">${esc(device.account_key)} · ${esc(device.group_name || "未分组")}</div></td>
                <td><div class="token">板 ${esc(device.token)}</div><div class="token">机 ${esc(device.phone_token)}</div>${device.chip_id ? `<div class="muted">芯片ID ${esc(device.chip_id)}</div>` : ""}</td>
                <td><i class="dot ${device.online ? "on" : "off"}"></i>${device.enabled ? (device.online ? "在线" : "离线") : "停用"}${device.control_mode === "manual" ? " · 人工接管" : ""}${device.fw_version ? ` · ${esc(device.fw_version)}` : ""}</td>
                <td>
                  <button class="btn small" data-provision="${esc(device.token)}" data-name="${esc(device.name)}" type="button">一键配板子</button>
                  <button class="btn small secondary" data-copy-json="${esc(device.token)}" type="button">复制串口JSON</button>
                  <button class="btn small secondary" data-copy="${esc(device.token)}" type="button">复制板令牌</button>
                  <button class="btn small secondary" data-copy="${esc(device.phone_token)}" type="button">复制手机令牌</button>
                  <button class="btn small secondary" data-manual="${device.id}" data-mode="${device.control_mode || "auto"}" type="button">${device.control_mode === "manual" ? "恢复自动" : "接管"}</button>
                  <button class="btn small secondary" data-paste="${device.id}" type="button" ${device.control_mode === "manual" ? "" : "disabled"}>手动粘贴</button>
                  <button class="btn small secondary" data-tap="${device.id}" type="button" ${device.control_mode === "manual" ? "" : "disabled"}>点按</button>
                  <button class="btn small secondary" data-swipe="${device.id}" type="button" ${device.control_mode === "manual" ? "" : "disabled"}>滑动</button>
                  <button class="btn small secondary" data-ascii="${device.id}" type="button" ${device.control_mode === "manual" ? "" : "disabled"}>直输</button>
                  <button class="btn small secondary" data-calibrate="${device.id}" type="button">四点校准</button>
                  <button class="btn small secondary" data-origin="${device.id}" type="button">指针回中</button>
                  <button class="btn small secondary" data-toggle="${device.id}" data-enabled="${device.enabled}" type="button">${device.enabled ? "停用" : "启用"}</button>
                  <button class="btn small secondary" data-remove="${device.id}" type="button">删除</button>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>`;

  $("#deviceForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    $("#deviceError").textContent = "";
    try {
      let groupId = form.group_id.value ? Number(form.group_id.value) : null;
      if (form.new_group.value.trim()) {
        const created = await api("/api/admin/groups", { method: "POST", body: JSON.stringify({ name: form.new_group.value.trim() }) });
        groupId = created.id;
      }
      await api("/api/admin/devices", {
        method: "POST",
        body: JSON.stringify({
          name: form.name.value,
          account_key: form.account_key.value,
          account_name: form.account_name.value,
          group_id: groupId,
          phone_label: form.phone_label.value,
          model_name: form.model_name.value,
          paste_mode: form.paste_mode.value,
          input_mode: form.input_mode.value,
          pointer_mode: form.pointer_mode.value,
          os_version: form.os_version.value,
          line_name: form.line_name.value,
          callback_url: form.callback_url.value,
          screen_w: Number(form.screen_w.value),
          screen_h: Number(form.screen_h.value),
          mouse_gain: 4,
        }),
      });
      toast("设备已添加");
      await renderDevices();
    } catch (error) {
      $("#deviceError").textContent = error.message;
    }
  });
  $("#seedBtn").addEventListener("click", async () => {
    const result = await api("/api/admin/devices/seed-demo", { method: "POST", body: "{}" });
    toast(result.created.length ? `已添加 ${result.created.length} 台` : "示例设备已经在了");
    await renderDevices();
  });
  $("#activateLicBtn")?.addEventListener("click", async () => {
    const text = prompt("请粘贴供应商签发的 license.lic 完整内容：");
    if (!text || !text.trim()) return;
    try {
      await api("/api/admin/license", { method: "POST", body: JSON.stringify({ license_text: text.trim() }) });
      toast("商业授权已激活");
      await renderDevices();
    } catch (err) {
      toast("激活失败：" + (err.message || err));
    }
  });
  const getEspCfg = () => {
    const wifi = ($("#espWifi")?.value || "").trim();
    const password = $("#espPass")?.value || "";
    const server = ($("#espServer")?.value || "").trim().replace(/\/+$/, "");
    localStorage.setItem("esp_wifi", wifi);
    localStorage.setItem("esp_pass", password);
    localStorage.setItem("esp_server", server);
    return { wifi, password, server };
  };
  ["#espWifi", "#espPass", "#espServer"].forEach((sel) => {
    $(sel)?.addEventListener("input", getEspCfg);
  });
  root.querySelectorAll("[data-copy-json]").forEach((button) => {
    button.addEventListener("click", async () => {
      const cfg = getEspCfg();
      if (!cfg.wifi || !cfg.server) {
        toast("请先填写 WiFi 名称和中控地址");
        return;
      }
      const line = JSON.stringify({ wifi: cfg.wifi, password: cfg.password, server: cfg.server, token: button.dataset.copyJson });
      await navigator.clipboard.writeText(line);
      toast("串口配置 JSON 已复制");
    });
  });
  root.querySelectorAll("[data-provision]").forEach((button) => {
    button.addEventListener("click", async () => {
      const statusEl = $("#espProvStatus");
      const cfg = getEspCfg();
      if (!cfg.wifi || !cfg.server) {
        toast("请先填写 WiFi 名称和中控地址");
        return;
      }
      if (!("serial" in navigator)) {
        toast("当前浏览器不支持网页串口，请用 Chrome/Edge 访问 http://127.0.0.1:8787 或用桌面一键脚本");
        return;
      }
      let port = null;
      let reader = null;
      let writer = null;
      try {
        statusEl.textContent = `请选择 ${button.dataset.name} 对应的 COM 口...`;
        port = await navigator.serial.requestPort();
        await port.open({ baudRate: 115200 });
        const enc = new TextEncoder();
        const dec = new TextDecoder();
        writer = port.writable.getWriter();
        reader = port.readable.getReader();
        const line = JSON.stringify({ wifi: cfg.wifi, password: cfg.password, server: cfg.server, token: button.dataset.provision }) + "\n";
        statusEl.textContent = `正在写入 ${button.dataset.name} 的 WiFi 和板令牌...`;
        await writer.write(enc.encode(line));
        let buf = "";
        const readFor = async (ms) => {
          const deadline = Date.now() + ms;
          while (Date.now() < deadline) {
            const chunk = await Promise.race([
              reader.read(),
              new Promise((resolve) => setTimeout(() => resolve({ timeout: true }), Math.max(50, deadline - Date.now()))),
            ]);
            if (chunk.timeout || chunk.done) break;
            if (chunk.value) {
              buf += dec.decode(chunk.value, { stream: true });
              if (buf.includes("Board configuration saved") || buf.includes("Wi-Fi:")) break;
            }
          }
        };
        await readFor(2000);
        await new Promise((r) => setTimeout(r, 1500));
        await writer.write(enc.encode("STATUS\n"));
        await readFor(1800);
        const clean = buf.replace(/\r/g, "").trim().split("\n").slice(-2).join(" | ");
        statusEl.textContent = `${button.dataset.name} 写入完成：${clean || "已发送配置，请看设备状态"}`;
        toast(`${button.dataset.name} 板子配置已写入`);
      } catch (err) {
        if (err && err.name === "NotFoundError") {
          statusEl.textContent = "已取消选择串口";
        } else {
          statusEl.textContent = `写入失败：${err.message || err}`;
          toast(`写入失败：${err.message || err}`);
        }
      } finally {
        try { reader?.releaseLock(); } catch {}
        try { writer?.releaseLock(); } catch {}
        try { await port?.close(); } catch {}
      }
    });
  });
  root.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      await navigator.clipboard.writeText(button.dataset.copy);
      toast("令牌已复制");
    });
  });
  root.querySelectorAll("[data-manual]").forEach((button) => {
    button.addEventListener("click", async () => {
      const manual = button.dataset.mode === "manual";
      const path = manual ? "resume" : "manual";
      try {
        await api(`/api/admin/devices/${button.dataset.manual}/${path}`, { method: "POST", body: "{}" });
        toast(manual ? "已恢复自动" : "已接管，其它设备继续跑");
        await renderDevices();
      } catch (error) {
        toast(error.message);
      }
    });
  });
  async function manualAction(id, body, done) {
    try {
      await api(`/api/admin/devices/${id}/manual-action`, { method: "POST", body: JSON.stringify(body) });
      toast(done);
    } catch (error) {
      toast(error.message);
    }
  }
  root.querySelectorAll("[data-tap]").forEach((button) => {
    button.addEventListener("click", async () => {
      const raw = window.prompt("点按坐标 x,y，范围 0 到 1", "0.5,0.5");
      if (!raw) return;
      const [x, y] = raw.split(",").map(Number);
      await manualAction(button.dataset.tap, { action: "tap", x, y }, "已下发点按");
    });
  });
  root.querySelectorAll("[data-swipe]").forEach((button) => {
    button.addEventListener("click", async () => {
      const raw = window.prompt("滑动 x,y,x2,y2", "0.5,0.8,0.5,0.3");
      if (!raw) return;
      const [x, y, x2, y2] = raw.split(",").map(Number);
      await manualAction(button.dataset.swipe, { action: "swipe", x, y, x2, y2 }, "已下发滑动");
    });
  });
  root.querySelectorAll("[data-ascii]").forEach((button) => {
    button.addEventListener("click", async () => {
      const text = window.prompt("英文、数字或符号");
      if (!text) return;
      await manualAction(button.dataset.ascii, { action: "type_ascii", text }, "已下发直输");
    });
  });
  root.querySelectorAll("[data-calibrate]").forEach((button) => {
    button.addEventListener("click", async () => {
      const raw = window.prompt("四个角：左上 右上 右下 左下，每点 x,y", "0.02,0.02 0.98,0.02 0.98,0.98 0.02,0.98");
      if (!raw) return;
      const points = raw.trim().split(/\s+/).flatMap((pair) => pair.split(",").map(Number));
      try {
        await api(`/api/admin/devices/${button.dataset.calibrate}/calibration`, { method: "POST", body: JSON.stringify({ points }) });
        toast("校准已保存");
        await renderDevices();
      } catch (error) {
        toast(error.message);
      }
    });
  });
  root.querySelectorAll("[data-paste]").forEach((button) => {
    button.addEventListener("click", async () => {
      const text = window.prompt("要粘贴的文字");
      if (!text) return;
      try {
        await api(`/api/admin/devices/${button.dataset.paste}/manual-action`, {
          method: "POST",
          body: JSON.stringify({ action: "paste", text }),
        });
        toast("已下发手动粘贴");
      } catch (error) {
        toast(error.message);
      }
    });
  });
  root.querySelectorAll("[data-origin]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await api(`/api/admin/devices/${button.dataset.origin}/origin`, { method: "POST", body: "{}" });
        toast("已下发标定，板子下次拉取时生效");
      } catch (error) {
        toast(error.message);
      }
    });
  });
  root.querySelectorAll("[data-toggle]").forEach((button) => {
    button.addEventListener("click", async () => {
      await api(`/api/admin/devices/${button.dataset.toggle}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: button.dataset.enabled !== "true" }),
      });
      await renderDevices();
    });
  });
  root.querySelectorAll("[data-remove]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await api(`/api/admin/devices/${button.dataset.remove}`, { method: "DELETE" });
        await renderDevices();
      } catch (error) {
        toast(error.message);
      }
    });
  });
}

let taskFilterStatus = "all";
let taskFilterDevice = 0;
let lastTasks = [];
const openTaskDetails = new Set();

const TASK_TYPE_HINT = {
  text: "把固定文案粘进当前聊天并发出去。发给谁、发什么、怎么发都在这一页设置。",
  vision: "让 AI 看截图决定下一步，仅用于联调实验。",
  friends: "收到好友验证后自动通过，再发一次固定开场白。",
};
const TASK_WHAT = {
  text: "把固定文案粘进当前聊天窗口，再按设置发出去。",
  vision: "让 AI 看手机截图，再决定下一步。",
  friends: "有人加微信时自动通过，再发一句开场白。",
  private: "收到私信后由自动接待生成回复；同一条来信重试会复用首轮内容。",
  broadcast: "由群发页创建和管理的群发作业。",
  group_join: "收到进群暗号后，逐张处理对方发来的邀请卡。",
  phone_paste: "从手机端发起的快捷粘贴。",
};

function taskTypeName(type) {
  return ({ text: "固定文案", vision: "视觉联调", friends: "新朋友", private: "私信接待", broadcast: "群发", group_join: "进群", phone_paste: "快捷粘贴" })[type] || type || "";
}
function taskStatusName(status) {
  return ({ active: "运行中", paused: "已暂停", cancelled: "已关闭", done: "已完成" })[status] || status || "";
}
function isSystemTask(task) {
  if (["private", "broadcast", "group_join", "phone_paste"].includes(task.type)) return true;
  return task.type === "friends" && String(task.title || "").includes("自动通过");
}
function taskSourceName(task) {
  return ({
    private: "系统自建 · 私信自动接待",
    broadcast: "系统自建 · 请到群发页管理",
    group_join: "系统自建 · 进群暗号触发",
    phone_paste: "手机发起 · 快捷粘贴",
    friends: "系统自建 · 收到好友验证时自动跑",
  })[task.type] || "系统任务";
}
function taskDevice(item) {
  return devices.find((row) => Number(row.id) === Number(item.device_id))
    || devices.find((row) => String(row.name) === String(item.device_name));
}
function deviceOnline(dev) {
  if (!dev) return false;
  const phone = typeof dev.phone_online === "boolean" ? dev.phone_online : true;
  const board = typeof dev.esp_online === "boolean" ? dev.esp_online : true;
  if (typeof dev.phone_online === "boolean" || typeof dev.esp_online === "boolean") return phone && board;
  const stamp = parseUtc(dev.last_seen);
  return Number.isFinite(stamp) && Date.now() - stamp < 180000;
}
function assignmentNotRun(item) {
  const dev = taskDevice(item);
  if (!dev || deviceOnline(dev)) return false;
  if (["scheduled", "running", "held"].includes(item.status)) return true;
  return item.status === "failed" && /USB HID|无回执|离线|未连接|超时/i.test(String(item.last_error || ""));
}
function taskErrorBlock(text) {
  return text ? `<div class="error">${esc(text)}</div>` : "";
}
function syncTaskFields(form) {
  const type = form.elements.type.value;
  form.querySelectorAll("[data-for]").forEach((node) => {
    node.classList.toggle("hidden", !node.dataset.for.split(",").includes(type));
  });
  const clickSend = (type === "text" || type === "vision") && form.elements.send_mode.value === "click_send";
  form.querySelectorAll("[data-when-click-send]").forEach((node) => node.classList.toggle("hidden", !clickSend));
  const hint = form.querySelector("#taskTypeHint");
  if (hint) hint.textContent = TASK_TYPE_HINT[type] || "";
  const repeatHint = form.querySelector("#taskRepeatHint");
  if (repeatHint) repeatHint.textContent = type === "friends" ? "新朋友流程按轮次执行；固定开场白只发一次。" : "";
}
function taskMetaLine(task) {
  if (task.type === "group_join") {
    const gj = task.group_join || {};
    return `已加 ${gj.joined || 0} 个群 · 第 ${gj.batch_no || 1} 批 · 今天 ${gj.day_count || 0}/10`;
  }
  const bits = [`类型 ${taskTypeName(task.type)}`, `间隔 ${task.interval_sec || 0}s`, `限速 ${task.rate_limit_per_min || 0}/分`];
  if (task.repeat) bits.push("按间隔重复" + (task.repeat_limit ? ` · 上限 ${task.repeat_limit}` : ""));
  if (task.account_slot) bits.push(`槽 ${task.account_slot}`);
  return bits.join(" · ");
}
function taskCard(task, opts) {
  const system = Boolean(opts && opts.system);
  const list = task.assignments || [];
  let okN = 0, badN = 0, runN = 0, waitN = 0, notRunN = 0;
  const offline = new Set();
  list.forEach((item) => {
    if (assignmentNotRun(item)) {
      notRunN += 1;
      offline.add(item.device_name || (taskDevice(item) || {}).name || `手机${item.device_id}`);
    } else if (item.status === "success") okN += 1;
    else if (item.status === "failed") badN += 1;
    else if (item.status === "running") runN += 1;
    else if (["scheduled", "held"].includes(item.status)) waitN += 1;
  });
  const ended = ["cancelled", "done"].includes(task.status);
  const chips = [];
  if (runN) chips.push(`<span class="chip run">正在跑 ${runN}</span>`);
  if (waitN) chips.push(`<span class="chip">排队 ${waitN}</span>`);
  if (notRunN) chips.push(`<span class="chip warn">未执行 ${notRunN}</span>`);
  if (okN) chips.push(`<span class="chip ok">成功 ${okN}</span>`);
  if (badN) chips.push(`<span class="chip bad">失败 ${badN}</span>`);
  const recent = [...list].sort((a, b) => Number(b.id) - Number(a.id)).slice(0, 10);
  const rows = recent.map((item) => {
    const notRun = assignmentNotRun(item);
    const active = ["running", "scheduled", "held"].includes(item.status);
    return `<div class="devrow">
      <div class="devrow-main">
        <b>${esc(item.device_name)}</b>
        <span class="chip ${notRun ? "warn" : chip(item.status)}">${notRun ? "未执行 · 手机/板子离线" : esc(item.step)}</span>
        ${taskErrorBlock(item.last_error)}
      </div>
      <div class="devrow-act">
        ${active && !notRun && !system ? `<button class="btn small" data-debug="${item.id}" type="button">手动走一步</button>` : ""}
        ${active ? `<button class="btn small secondary" data-cancel="${item.id}" type="button">停这条</button>` : ""}
        ${["failed", "success", "cancelled"].includes(item.status) ? `<button class="btn small secondary" data-retry="${item.id}" type="button">重发这台</button>` : ""}
      </div>
    </div>`;
  }).join("");
  const detail = list.length
    ? `<details class="adv" data-task-detail="${task.id}"${openTaskDetails.has(Number(task.id)) ? " open" : ""}><summary>展开每台手机（共 ${list.length} 条${list.length > 10 ? "，只列最近 10 条" : ""}）</summary>${rows}</details>`
    : `<div class="muted">还没派给任何手机。</div>`;
  const manageable = !system || ["friends", "group_join"].includes(task.type);
  return `<article class="card taskcard${system ? " system" : ""}">
    <div class="split"><h3>${esc(task.title)}</h3><span class="chip ${chip(task.status)}">${esc(taskStatusName(task.status))}</span></div>
    <div class="muted">${esc(TASK_WHAT[task.type] || taskTypeName(task.type))}</div>
    <div class="chips" style="margin-top:8px">${chips.join("") || `<span class="muted">还没跑过</span>`}</div>
    ${offline.size ? `<div class="muted" style="margin-top:6px">${esc([...offline].join("、"))} 当前离线，相关分派按「未执行」看；接回设备并核对微信后再重试。</div>` : ""}
    <div class="muted" style="margin-top:6px">${esc(taskMetaLine(task))}</div>
    <p>${esc(String(task.content || task.prompt || "").slice(0, 180))}</p>
    ${detail}
    <div class="tfoot"><span class="muted">${system ? esc(taskSourceName(task)) : "手工下发 · 整条任务"}</span><div>
      ${manageable ? (ended
        ? `<button class="btn small secondary" data-restore="${task.id}" type="button">重新启用</button>`
        : `<button class="btn small secondary" data-pause="${task.id}" type="button">${task.status === "paused" ? "继续跑" : "暂停"}</button>`) : ""}
      ${manageable && !ended ? `<button class="btn small secondary danger" data-cancel-task="${task.id}" data-task-type="${task.type}" type="button">${task.type === "friends" ? "关掉自动通过" : "取消全部"}</button>` : ""}
    </div></div>
  </article>`;
}

async function renderTasks() {
  const [, { copies }] = await Promise.all([loadBasics(), api("/api/admin/copies")]);
  const root = $("#page-tasks");
  root.innerHTML = `
    <div class="card" style="margin-bottom:12px">
      <b>任务指令只管「让手机去微信里做什么」。</b>
      <div class="muted" style="margin-top:4px;line-height:1.7">
        改客户怎么回话去「自动接待」页。这里管发给谁、发什么、怎么发。
        手机或板子离线时，相关分派会标成「未执行」，不代表已经发到微信。
      </div>
    </div>
    <div class="layout">
      <form id="taskForm" class="panel">
        <h2>下发一条任务</h2>
        <div class="field"><label>标题</label><input name="title" required placeholder="例如 12-14 晚场通知" /></div>
        <div class="field"><label>类型</label>
          <select name="type">
            <option value="text">发一段固定的话</option>
            <option value="vision">让 AI 看着屏幕操作（联调）</option>
            <option value="friends">通过新加的好友，再发一句开场白</option>
          </select>
          <small class="muted" id="taskTypeHint"></small>
        </div>
        <h3 class="fsec">1 · 发什么</h3>
        <div class="field" data-for="text,vision,friends"><label>文案库（可多选，一条算一条）</label><select name="copy_ids" multiple size="3" id="taskCopyIds"></select></div>
        <div class="field" data-for="text,vision,friends"><label>或直接写文案，一行一条</label><textarea name="content" placeholder="支持长文本和换行；选了文案库时以文案库为准"></textarea></div>
        <div class="field" data-for="vision"><label>视觉提示词</label><input name="prompt" placeholder="告诉 AI 看什么、怎么算完成" /></div>
        <div class="field" data-for="friends"><label>好友通过后发送的收藏笔记标题（可空）</label><input name="note_title" maxlength="120" /><small>开场白用上面的文案；这里只填收藏中真实存在的标题。</small></div>
        <div class="row" data-for="text,vision">
          <div class="field"><label>发出去的方式</label><select name="send_mode"><option value="enter">粘上再按回车</option><option value="paste_only">只粘上，不发送</option><option value="click_send">点发送按钮</option></select></div>
          <input type="hidden" name="verify_mode" value="none" />
        </div>
        <div class="row" data-when-click-send>
          <div class="field"><label>发送按钮 X</label><input name="send_x" type="number" step="0.01" min="0" max="1" placeholder="0 到 1" /></div>
          <div class="field"><label>发送按钮 Y</label><input name="send_y" type="number" step="0.01" min="0" max="1" placeholder="0 到 1" /></div>
        </div>
        <h3 class="fsec">2 · 发给谁</h3>
        <div class="field"><label>设备（可多选）</label><select name="device_ids" multiple size="3">${deviceOptions()}</select></div>
        <div class="field"><label>或整组</label><select name="group_id"><option value="">不按组</option>${groups.map((group) => `<option value="${group.id}">${esc(group.name)}</option>`).join("")}</select></div>
        <details class="adv"><summary>节奏与重试（一般不用改）</summary>
          <div class="row"><div class="field"><label>两条之间等几秒</label><input name="interval_sec" type="number" step="0.1" value="3" /></div><div class="field"><label>一分钟最多几条</label><input name="rate_limit_per_min" type="number" value="10" /></div></div>
          <div class="row"><div class="field"><label>随机多等 从</label><input name="delay_min_sec" type="number" step="0.1" value="0" /></div><div class="field"><label>到</label><input name="delay_max_sec" type="number" step="0.1" value="1" /></div></div>
          <div class="field"><label>失败自动重试几次（建议 1）</label><input name="max_retries" type="number" value="1" /></div>
          <input type="hidden" name="account_slot" value="" /><input type="hidden" name="shot_chord" value="ctrl+shift+f8" />
        </details>
        <details class="adv"><summary>按间隔重复</summary>
          <label><input type="checkbox" name="repeat" style="width:auto" /> 按间隔重复</label>
          <div class="field"><label>轮次上限，0 为不限</label><input name="repeat_limit" type="number" value="0" /></div>
          <div class="row"><div class="field"><label>只在几点之后跑</label><input name="window_start" placeholder="09:00" /></div><div class="field"><label>到几点停</label><input name="window_end" placeholder="23:00" /></div></div>
          <small class="muted">留空就是全天；建议限制在正常工作时段。</small><small class="muted" id="taskRepeatHint"></small>
        </details>
        <div class="actions"><button class="btn" type="submit">下发</button></div>
        <p id="taskError" class="error"></p>
      </form>
      <div id="taskList"></div>
    </div>`;
  const form = root.querySelector("#taskForm");
  form.elements.copy_ids.innerHTML = copies.map((row) => `<option value="${row.id}">${esc(row.title)}</option>`).join("");
  bindDraft(form);
  form.addEventListener("submit", onTaskSubmit);
  form.elements.type.addEventListener("change", () => syncTaskFields(form));
  form.elements.send_mode.addEventListener("change", () => syncTaskFields(form));
  syncTaskFields(form);
  await refreshTaskList();
}

async function refreshTaskList() {
  const host = $("#taskList");
  if (!host) return;
  const { tasks } = await api("/api/admin/tasks");
  paintTaskList(host, tasks);
}

function paintTaskList(host, tasks) {
  if (!host) return;
  lastTasks = tasks || [];
  const statusOptions = [["all", "全部状态"], ["active", "运行中"], ["paused", "已暂停"], ["ended", "已结束"]]
    .map((pair) => `<option value="${pair[0]}"${taskFilterStatus === pair[0] ? " selected" : ""}>${pair[1]}</option>`).join("");
  const deviceSelect = devices.map((device) => `<option value="${device.id}"${Number(device.id) === Number(taskFilterDevice) ? " selected" : ""}>${esc(device.name)}</option>`).join("");
  const visible = lastTasks.filter((task) => {
    if (taskFilterStatus === "ended" && !["cancelled", "done"].includes(task.status)) return false;
    if (!["all", "ended"].includes(taskFilterStatus) && task.status !== taskFilterStatus) return false;
    if (taskFilterDevice && !(task.assignments || []).some((item) => Number(item.device_id) === Number(taskFilterDevice))) return false;
    return true;
  });
  const system = visible.filter(isSystemTask);
  const mine = visible.filter((task) => !isSystemTask(task));
  host.innerHTML = `
    <div class="taskbar"><select data-tf="status">${statusOptions}</select><select data-tf="device"><option value="0">全部设备</option>${deviceSelect}</select><span class="muted">${visible.length} / ${lastTasks.length} 条</span></div>
    ${system.length ? `<div class="sechead">系统任务 <span class="muted">· 私信、群发、进群和新朋友；按来源分开</span></div>${system.map((task) => taskCard(task, { system: true })).join("")}` : ""}
    <div class="sechead">我手工下发的</div>
    ${mine.length ? mine.map((task) => taskCard(task)).join("") : `<div class="card">当前筛选下没有手工任务。</div>`}`;
  host.querySelectorAll("[data-tf]").forEach((select) => {
    select.addEventListener("change", () => {
      if (select.dataset.tf === "status") taskFilterStatus = select.value;
      else taskFilterDevice = Number(select.value);
      paintTaskList(host, lastTasks);
    });
  });
  host.querySelectorAll("[data-task-detail]").forEach((node) => {
    node.addEventListener("toggle", () => {
      const id = Number(node.dataset.taskDetail);
      if (node.open) openTaskDetails.add(id);
      else openTaskDetails.delete(id);
    });
  });
  host.querySelectorAll("[data-debug]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!window.confirm("手动走一步仅用于联调，会模拟设备回执，可能让后续文案继续发出。确认当前不是真实客户任务吗？")) return;
      button.disabled = true;
      try {
        const result = await api(`/api/admin/assignments/${button.dataset.debug}/debug-step`, { method: "POST", body: "{}" });
        toast(result.message || result.step || "已推进");
        await refreshTaskList();
      } catch (error) { toast(error.message || "推进失败"); button.disabled = false; }
    });
  });
  host.querySelectorAll("[data-retry]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!window.confirm("确认重发这台？\n\n请先接回手机/板子并核对微信。重试可能重复发送；私信会复用首轮话术，不会重新生成另一种说法。")) return;
      button.disabled = true;
      try {
        await api(`/api/admin/assignments/${button.dataset.retry}/resend`, { method: "POST", body: "{}" });
        toast("已重新排队，请核对手机执行结果");
        await refreshTaskList();
      } catch (error) { toast(error.message || "重发失败"); button.disabled = false; }
    });
  });
  host.querySelectorAll("[data-pause]").forEach((button) => {
    button.addEventListener("click", async () => {
      await api(`/api/admin/tasks/${button.dataset.pause}/pause`, { method: "POST", body: "{}" });
      await refreshTaskList();
    });
  });
  host.querySelectorAll("[data-restore]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!window.confirm("重新启用这条任务？启用后，符合条件的待执行作业会继续运行。")) return;
      button.disabled = true;
      try {
        // 后端 pause 是切换式：cancelled -> paused -> active。
        await api(`/api/admin/tasks/${button.dataset.restore}/pause`, { method: "POST", body: "{}" });
        await api(`/api/admin/tasks/${button.dataset.restore}/pause`, { method: "POST", body: "{}" });
        toast("已重新启用");
        await refreshTaskList();
      } catch (error) { button.disabled = false; toast(error.message || "启用失败"); }
    });
  });
  host.querySelectorAll("[data-cancel]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!window.confirm("停止这台手机上的这条分派？已发出的微信消息不会撤回。")) return;
      await api(`/api/admin/assignments/${button.dataset.cancel}/cancel`, { method: "POST", body: "{}" });
      await refreshTaskList();
    });
  });
  host.querySelectorAll("[data-cancel-task]").forEach((button) => {
    button.addEventListener("click", async () => {
      const friends = button.dataset.taskType === "friends";
      const message = friends
        ? "关闭「新朋友自动通过」？之后不会再自动通过好友或发开场白；需要时点「重新启用」。"
        : "取消这条任务的全部待执行分派？已发出的消息不会撤回。";
      if (!window.confirm(message)) return;
      button.disabled = true;
      try {
        await api(`/api/admin/tasks/${button.dataset.cancelTask}/cancel`, { method: "POST", body: "{}" });
        toast(friends ? "已关闭新朋友自动通过" : "已取消全部待执行分派");
        await refreshTaskList();
      } catch (error) { button.disabled = false; toast(error.message || "取消失败"); }
    });
  });
}

async function onTaskSubmit(event) {
  event.preventDefault();
  const form = event.target;
  const submit = form.querySelector('button[type="submit"]');
  const errorMessage = form.querySelector("#taskError");
  const selected = [...form.device_ids.selectedOptions].map((option) => Number(option.value));
  errorMessage.textContent = "";
  if (!selected.length && !form.group_id.value) {
    errorMessage.textContent = "请选择设备或设备分组";
    return;
  }
  const targetName = form.group_id.value
    ? `分组：${form.group_id.selectedOptions[0].textContent}`
    : `${selected.length} 台手机`;
  if (!window.confirm(`确认下发「${form.title.value.trim()}」？\n\n类型：${taskTypeName(form.type.value)}\n目标：${targetName}\n\n下发后手机会按设置执行，请确认目标与文案无误。`)) return;
  submit.disabled = true;
  try {
    await api("/api/admin/tasks", {
      method: "POST",
      body: JSON.stringify({
        title: form.title.value,
        type: form.type.value,
        content: form.content.value,
        prompt: form.prompt.value,
        note_title: form.note_title.value.trim(),
        device_ids: selected,
        group_id: form.group_id.value ? Number(form.group_id.value) : null,
        interval_sec: Number(form.interval_sec.value),
        delay_min_sec: Number(form.delay_min_sec.value),
        delay_max_sec: Number(form.delay_max_sec.value),
        rate_limit_per_min: Number(form.rate_limit_per_min.value),
        max_retries: Number(form.max_retries.value),
        account_slot: form.account_slot.value ? Number(form.account_slot.value) : null,
        repeat: form.repeat.checked,
        send_mode: form.send_mode.value,
        send_x: form.send_x.value === "" ? null : Number(form.send_x.value),
        send_y: form.send_y.value === "" ? null : Number(form.send_y.value),
        shot_chord: form.shot_chord.value,
        copy_ids: [...form.copy_ids.selectedOptions].map((option) => Number(option.value)),
        repeat_limit: Number(form.repeat_limit.value || 0),
        window_start: form.window_start.value.trim(),
        window_end: form.window_end.value.trim(),
        verify_mode: form.verify_mode.value,
      }),
    });
    clearDraft(form);
    toast("任务已下发");
    form.reset();
    syncTaskFields(form);
    await refreshTaskList().catch(() => {});
  } catch (error) {
    errorMessage.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
}

async function renderCopies() {
  const data = await api("/api/admin/copies");
  $("#page-copies").innerHTML = `
    <div class="layout">
      <form id="copyForm" class="panel">
        <h2>保存一条文案</h2>
        <div class="field"><label>标题</label><input name="title" placeholder="可空，默认取第一行" /></div>
        <div class="field"><label>内容，可含换行和 emoji</label><textarea name="content" required></textarea></div>
        <div class="actions"><button class="btn" type="submit">保存</button></div>
        <p id="copyError" class="error"></p>
      </form>
      <form id="importForm" class="panel">
        <h2>批量导入</h2>
        <p class="muted">多条之间单独一行写 ---。每一条内部的换行和 emoji 会原样保留。</p>
        <div class="field"><label>文本</label><textarea name="text" placeholder="第一条&#10;可换行😀&#10;---&#10;第二条"></textarea></div>
        <div class="actions"><button class="btn" type="submit">导入</button></div>
      </form>
    </div>
    <div class="cards" style="margin-top:12px">
      ${data.copies.map((row) => `
        <article class="card">
          <h3>${esc(row.title)}</h3>
          <pre style="white-space:pre-wrap">${esc(row.content)}</pre>
          <button class="btn small secondary" data-drop-copy="${row.id}" type="button">删除</button>
        </article>
      `).join("") || `<div class="card">文案库是空的。</div>`}
    </div>`;
  $("#copyForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    $("#copyError").textContent = "";
    try {
      await api("/api/admin/copies", { method: "POST", body: JSON.stringify({ title: form.title.value, content: form.content.value }) });
      toast("文案已保存");
      await renderCopies();
    } catch (error) {
      $("#copyError").textContent = error.message;
    }
  });
  $("#importForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    await api("/api/admin/copies/import", { method: "POST", body: JSON.stringify({ text: form.text.value }) });
    toast("已导入");
    await renderCopies();
  });
  document.querySelectorAll("[data-drop-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      await api(`/api/admin/copies/${button.dataset.dropCopy}`, { method: "DELETE" });
      await renderCopies();
    });
  });
}

async function renderQueue() {
  const root = $("#page-queue");
  const current = root.querySelector("[data-bucket].active");
  const bucket = current ? current.dataset.bucket : "pending";
  const data = await api("/api/admin/queue?bucket=" + bucket);
  root.innerHTML = `
    <div class="actions" style="margin-bottom:12px">
      <button class="btn secondary ${bucket === "pending" ? "active" : ""}" data-bucket="pending" type="button">待执行</button>
      <button class="btn secondary ${bucket === "running" ? "active" : ""}" data-bucket="running" type="button">执行中</button>
      <button class="btn secondary ${bucket === "history" ? "active" : ""}" data-bucket="history" type="button">历史</button>
    </div>
    <div class="cards">
      ${data.items.map((item) => `
        <article class="card">
          <h3>${esc(item.device_name)} · ${esc(item.account_key || "")}</h3>
          <div class="muted">${esc(item.task_title || "")} · ${esc(item.step)}</div>
          <p>${esc((item.selected_text || "").slice(0, 120))}</p>
        </article>
      `).join("") || `<div class="card">这个队列是空的。</div>`}
    </div>`;
  root.querySelectorAll("[data-bucket]").forEach((button) => {
    button.addEventListener("click", async () => {
      root.querySelectorAll("[data-bucket]").forEach((node) => node.classList.remove("active"));
      button.classList.add("active");
      await renderQueue();
    });
  });
}

async function renderShots() {
  const data = await api("/api/admin/uploads");
  $("#page-shots").innerHTML = `
    <div class="help">截图按设备和任务归档。回看时能对上哪台设备、哪个账号、哪条任务。文件仍在 data/uploads。</div>
    <div class="cards">
      ${data.uploads.map((row) => `
        <article class="card">
          <img src="/api/admin/uploads/${row.id}" alt="截图 ${row.id}" style="width:100%;border-radius:8px" />
          <div><b>${esc(row.device_name)}</b> · ${esc(row.account_key || "")}</div>
          <div class="muted">${esc(row.task_title || "未关联任务")} · 任务 ${row.task_id || "-"} · 分派 ${row.assignment_id || "-"} · ${esc(row.created_at)}</div>
        </article>
      `).join("") || `<div class="card">还没有截图。</div>`}
    </div>`;
}

async function renderLogs() {
  await loadBasics();
  const root = $("#page-logs");
  const previous = root.querySelector("#logFilter");
  const selectedDevice = previous ? previous.device_id.value : "";
  const selectedLevel = previous ? previous.level.value : "";
  const keyword = previous ? previous.q.value : "";
  const account = previous ? previous.account.value : "";
  root.innerHTML = `
    <form id="logFilter" class="panel" style="margin-bottom:12px">
      <div class="row">
        <div class="field"><label>设备</label><select name="device_id"><option value="">全部</option>
          ${devices.map((device) => `<option value="${device.id}">${esc(device.name)}</option>`).join("")}
        </select></div>
        <div class="field"><label>级别</label><select name="level"><option value="">全部</option><option value="info">info</option><option value="error">error</option></select></div>
        <div class="field"><label>关键字</label><input name="q" /></div>
        <div class="field"><label>账号</label><input name="account" placeholder="账号标识" /></div>
      </div>
      <div class="actions">
        <button class="btn" type="submit">筛选</button>
        <button id="exportBtn" class="btn secondary" type="button">导出 CSV</button>
      </div>
    </form>
    <div id="logTable"></div>`;
  const form = $("#logFilter");
  form.device_id.value = selectedDevice;
  form.level.value = selectedLevel;
  form.q.value = keyword;
  form.account.value = account;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await fillLogs();
  });
  $("#exportBtn").addEventListener("click", () => {
    const params = new URLSearchParams();
    if (form.device_id.value) params.set("device_id", form.device_id.value);
    if (form.level.value) params.set("level", form.level.value);
    if (form.q.value) params.set("q", form.q.value);
    if (form.account.value) params.set("account", form.account.value);
    window.location = "/api/admin/logs/export?" + params.toString();
  });
  await fillLogs();
}

async function fillLogs() {
  const form = $("#logFilter");
  const params = new URLSearchParams();
  if (form.device_id.value) params.set("device_id", form.device_id.value);
  if (form.level.value) params.set("level", form.level.value);
  if (form.q.value) params.set("q", form.q.value);
  if (form.account.value) params.set("account", form.account.value);
  const data = await api("/api/admin/logs?" + params.toString());
  $("#logTable").innerHTML = `
    <table>
      <thead><tr><th>时间</th><th>设备</th><th>账号</th><th>级别</th><th>动作</th><th>内容</th><th>回执时间</th></tr></thead>
      <tbody>
        ${data.logs.map((row) => `<tr><td>${esc(row.created_at)}</td><td>${esc(row.device_name)}</td><td>${esc(row.account_key)}</td><td>${esc(row.level)}</td><td>${esc(row.action)}</td><td>${esc(row.message)}${row.ai_raw ? `<div class="muted">${esc(row.ai_raw.slice(0, 180))}</div>` : ""}</td><td>${esc(row.acked_at)}</td></tr>`).join("")}
      </tbody>
    </table>`;
}

async function renderRecruiting() {
  const [cfg, contactData] = await Promise.all([
    api("/api/admin/recruiting"),
    api("/api/admin/contacts"),
  ]);
  // The legacy contacts endpoint predates F18. Merge the explicit mute registry
  // from the local extension without treating an unavailable extension as unmuted.
  try {
    const response = await fetch(`${location.protocol}//${location.hostname}:8788/api/admin/contact-mute`, { credentials: "include", cache: "no-store" });
    if (response.ok) {
      const registry = await response.json();
      const byId = new Map((registry.contacts || []).map((row) => [Number(row.id), row]));
      contactData.contacts = (contactData.contacts || []).map((row) => ({ ...row, ...(byId.get(Number(row.id)) || {}) }));
    }
  } catch (_) { /* Keep the legacy list visible; actions fail closed below. */ }
  const fieldLabels = cfg.field_labels || {
    base: "底薪", settlement: "结算方式", product_price: "产品价格",
    commission: "提成规则", deposit: "押金", hotel: "住宿", work_time: "上班时间", travel: "路费", task_req: "任务要求",
  };
  const fieldKeys = Object.keys(fieldLabels);
  // 草稿键里带上服务端门店数：后台增删门店后，浏览器里的旧门店草稿自动失效，
  // 避免「已删除的门店被旧草稿带回页面、一点保存又写回数据库」。
  const storeDraftKey = "draft:recruiting-stores-" + ((cfg.stores || []).length);
  const storeDraft = readInputState(storeDraftKey);
  let stores = Array.isArray(storeDraft) ? storeDraft : (cfg.stores || []);
  const openStores = new Set();
  const cityNotesText = (cfg.city_notes || [])
    .map((r) => `${(r.keywords || [r.city]).join("/")}=${(r.notes || []).join(" + ")}`)
    .join("\n");
  const keywordRepliesText = (cfg.keyword_replies || [])
    .map((r) => `${(r.keywords || []).join("/")}=${r.reply || ""}`)
    .join("\n");

  const root = $("#page-recruiting");
  root.innerHTML = `
    <div class="secnav">
      <span class="muted" style="font-size:12px;margin-right:2px">跳到</span>
      <a href="#rec-sec0">零 · 人设与跟进</a>
      <a href="#rec-sec1">一 · 固定话术</a>
      <a href="#rec-sec2">二 · 关键词</a>
      <a href="#rec-sec3">三 · 城市笔记</a>
      <a href="#rec-sec4">四 · 门店薪资库</a>
      <a href="#rec-sec5">五 · 接待状态</a>
    </div>
    <form id="recFormV2" class="panel" style="margin-bottom:16px">
      <h2>微信招聘自动接待方案（全部可在后台直接修改）</h2>
      <p class="muted">关键节点（开场白、发笔记、收到照片闭环、闭环在忙）走固定话术；开启「模式B」后，中间阶段聊天/答疑由扣子 AI 按下方人设自然生成回复。<b>2026-12-09 起：AI 没话说就一句不发、静默等人工，不再用关键词或兜底话术替 AI 说话。</b></p>
      <div class="row" style="align-items:center;margin-bottom:8px">
        <label style="display:flex;align-items:center;gap:6px"><input type="checkbox" name="enabled" style="width:auto" ${cfg.enabled ? "checked" : ""} /> 启用招聘自动接待 6 阶段流程</label>
        <label style="display:flex;align-items:center;gap:6px"><input type="checkbox" name="ai_natural_chat" style="width:auto" ${cfg.ai_natural_chat !== false ? "checked" : ""} /> 中间沟通放开扣子按人设自然回复（模式B）</label>
        <label style="display:flex;align-items:center;gap:6px"><input type="checkbox" name="pause_on_ai_error" style="width:auto" ${cfg.pause_on_ai_error ? "checked" : ""} /> AI 超时/非法 JSON 时自动暂停该账号防错发</label>
        <div class="field" style="max-width:140px;margin:0"><label>默认主推城市</label><input name="default_city" value="${esc(cfg.default_city || "东莞")}" placeholder="东莞" /></div>
        <div class="field" style="max-width:170px;margin:0"><label>闭环“在忙”最多回几次</label><input name="busy_max_replies" type="number" min="0" max="10" value="${Number(cfg.busy_max_replies ?? 2)}" /></div>
        <div class="field" style="max-width:170px;margin:0"><label>状态记忆有效期（小时）</label><input name="state_expire_hours" type="number" min="1" max="720" value="${Number(cfg.state_expire_hours ?? 72)}" /></div>
      </div>

      <section id="rec-sec0">
      <h3 style="margin-top:12px">零、AI 人设设定（已停用，空的正常）</h3>
      <div class="field">
        <textarea name="persona" rows="4" placeholder="此栏已停用：真正生效的人设在「AI 接口」栏（霖哥），这里留空即可，不要再填。"></textarea>
      </div>

      <h3 style="margin-top:12px">未成交用户分层跟进设置（仅工作时段、单人最多 1 次）</h3>
      <div class="row" style="align-items:center">
        <label style="display:flex;align-items:center;gap:6px" title="手机端目前无法按联系人名主动进会话，这条链路尚未接通，勾选也暂不发送"><input type="checkbox" name="followup_enabled" style="width:auto" ${cfg.followup_enabled ? "checked" : ""} /> 启用未成交分层跟进 <b style="color:#c0392b">（未接通，勾了也不发）</b></label>
        <div class="field" style="max-width:130px"><label>工作开始</label><input name="followup_work_start" value="${esc(cfg.followup_work_start || "10:00")}" /></div>
        <div class="field" style="max-width:130px"><label>工作结束</label><input name="followup_work_end" value="${esc(cfg.followup_work_end || "22:30")}" /></div>
      </div>
      <div class="row">
        <div class="field" style="max-width:160px"><label>只问城市无下文（小时）</label><input name="followup_city_hours" type="number" min="1" max="168" value="${Number(cfg.followup_city_hours ?? 24)}" /></div>
        <div class="field"><label>只问城市跟进话术</label><input name="followup_city_text" value="${esc(cfg.followup_city_text || "")}" /></div>
      </div>
      <div class="row">
        <div class="field" style="max-width:160px"><label>问了待遇未发资料（小时）</label><input name="followup_salary_hours" type="number" min="1" max="168" value="${Number(cfg.followup_salary_hours ?? 12)}" /></div>
        <div class="field"><label>问了待遇跟进话术</label><input name="followup_salary_text" value="${esc(cfg.followup_salary_text || "")}" /></div>
      </div>

      </section>
      <section id="rec-sec1">
      <h3 style="margin-top:12px">一、分阶段固定话术池（每行一条，自动随机抽取）</h3>
      <div class="row">
        <div class="field"><label>阶段1：新好友开场白池（G1~G3）</label><textarea name="greetings" rows="4">${esc((cfg.greetings || []).join("\n"))}</textarea></div>
        <div class="field"><label>阶段2：发笔记前过渡语池（N1~N3）</label><textarea name="note_transitions" rows="4">${esc((cfg.note_transitions || []).join("\n"))}</textarea></div>
      </div>
      <div class="row">
        <div class="field"><label>阶段3：发完 1 条笔记追问</label><input name="mode_ask_single" value="${esc(cfg.mode_ask_single || "")}" /></div>
        <div class="field"><label>阶段3：发完 2 条笔记追问</label><input name="mode_ask_two" value="${esc(cfg.mode_ask_two || "")}" /></div>
        <div class="field"><label>阶段3：发完 3+ 条笔记追问</label><input name="mode_ask_multi" value="${esc(cfg.mode_ask_multi || "")}" /></div>
      </div>
      <div class="row">
        <div class="field"><label>阶段4：信息不全索要资料池（M1~M3）</label><textarea name="material_requests" rows="4">${esc((cfg.material_requests || []).join("\n"))}</textarea></div>
        <div class="field"><label>阶段5：收到照片/笔记/资料闭环池（R1~R3）</label><textarea name="material_received" rows="4">${esc((cfg.material_received || []).join("\n"))}</textarea></div>
      </div>
      <div class="row">
        <div class="field"><label>阶段6：闭环后追问固定回复</label><input name="busy_reply" value="${esc(cfg.busy_reply || "")}" /></div>
        <div class="field"><label>未识别城市兜底引导（已停用）</label><input name="fallback_city_reply" value="${esc(cfg.fallback_city_reply || "")}" /><small>2026-12-09 起不再发送：AI 没话就直接静默。此栏留着只作存档。</small></div>
        <div class="field"><label>暂无笔记城市兜底引导</label><input name="no_note_city_reply" value="${esc(cfg.no_note_city_reply || "")}" /></div>
      </div>

      </section>
      <section id="rec-sec2">
      <h3 style="margin-top:12px">二、自定义关键词固定回复（每行一条：关键词1/关键词2=固定回复内容）</h3>
      <p class="muted" style="background:#fff8e1;border-left:3px solid #f5a623;padding:8px 10px"><b>已停用（2026-12-09）：</b>下面的关键词已不再参与回复，AI 没话说时直接静默等人工。规则仍保存在库里，将来要启用只需改一行代码。</p>
      <div class="field">
        <textarea name="keyword_replies_text" rows="9" placeholder="包吃/吃饭/管饭=这边不包吃哈，附近吃饭很方便，一顿十几块&#10;收费/收钱/中介费/押金给你们=我们不收任何费用，面试也不收费@人工&#10;地址/位置/在哪=地址笔记里有写，你翻下笔记，找不到我再发定位||地址在笔记里，导航搜店名就行&#10;试岗/试一天/试工=可以先来看看，合适再定">${esc(keywordRepliesText)}</textarea>
        <small>命中左侧任意关键词就原话秒回，不经 AI、绝不改写。规则从上往下优先，同一条里长关键词优先；<b>回复末尾加 @人工</b> 表示回完这条就把该客户转人工、不再自动接话；多条随机候选用 <b>||</b>。</small>
        <small>已做保护：全角/大小写/空格自动忽略；「不要收费」「不用交钱」这类否定句不会套用肯定话术，交回 AI；单字关键词（好/行）只在整句就是这个词时才命中。客户已发资料后问门店/待遇，仍优先用薪资库口径，不会被通用话术顶掉。</small>
      </div>

      </section>
      <section id="rec-sec3">
      <h3 style="margin-top:12px">三、城市 → 微信收藏笔记映射（每行一条：关键词1/关键词2=笔记1 + 笔记2）</h3>
      <div class="field">
        <textarea name="city_notes_text" rows="10" placeholder="深圳/宝安=#深圳.宝安区.不抹零门店 + 深圳宝安流塘店">${esc(cityNotesText)}</textarea>
        <small>同一城市配置多条笔记用 + 分隔，中控会按顺序逐条发送，发完后自动追问有底/无底。</small>
      </div>

      </section>
      <section id="rec-sec4">
      <div class="split" style="margin-top:14px">
        <h3>四、门店薪资资料库（AI 问答内部框架，可直接增删改）</h3>
        <div class="actions" style="margin:0">
          <button id="toggleStoresBtn" class="btn small secondary" type="button">全部展开</button>
          <button id="addStoreBtn" class="btn small secondary" type="button">+ 新增门店</button>
        </div>
      </div>
      <p class="muted" style="font-size:12px;margin:6px 0 0">默认折叠，点门店名展开编辑。折叠不会丢数据，保存时照样一起提交。</p>
      <div id="storeEditorList"></div>
      </section>

      <div class="actions" style="margin-top:14px">
        <button class="btn" type="submit">保存自动接待方案</button>
      </div>
      <p id="recError" class="error"></p>
    </form>

    <div class="panel" id="rec-sec5">
      <div class="split">
        <h2>五、求职者接待状态（按单个联系人独立闭环）</h2>
        <button id="refreshContactsBtn" class="btn small secondary" type="button">刷新状态</button>
      </div>
      <div class="contact-filter">
        <input id="contactSearch" placeholder="搜联系人 / 设备 / 城市" style="max-width:240px" />
        <label style="display:flex;align-items:center;gap:6px;font-size:13px"><input id="contactOnlyOpen" type="checkbox" style="width:auto" /> 只看未闭环</label>
        <span id="contactCount" class="muted" style="font-size:12px"></span>
      </div>
      <div id="contactStateTable" class="tablebox" style="margin-top:10px"></div>
    </div>
  `;

  function storeFilled(st) {
    let n = 0;
    fieldKeys.forEach((k) => {
      if ((((st.with_base || {})[k]) || "").trim()) n += 1;
      if ((((st.no_base || {})[k]) || "").trim()) n += 1;
    });
    return n;
  }

  function paintStores() {
    const host = $("#storeEditorList");
    host.innerHTML = stores.map((st, idx) => `
      <details class="store" data-store-idx="${idx}"${openStores.has(idx) ? " open" : ""}>
        <summary>
          <span><b>#${idx + 1} ${esc(st.name || "未命名门店")}</b> <span class="muted">${esc(st.city || "未填城市")} · ${esc(st.roles || "未填岗位")}</span></span>
          <span class="muted">${storeFilled(st)}/${fieldKeys.length * 2} 项已填</span>
        </summary>
        <div class="store-body">
          <div class="split">
            <b>门店 #${idx + 1} 明细</b>
            <button class="btn small secondary" data-del-store="${idx}" type="button">删除门店</button>
          </div>
          <div class="row" style="margin-top:6px">
            <div class="field"><label>store_id（英文简称）</label><input data-sf="store_id" value="${esc(st.store_id || "")}" /></div>
            <div class="field"><label>门店名称</label><input data-sf="name" value="${esc(st.name || "")}" /></div>
            <div class="field"><label>所属城市</label><input data-sf="city" value="${esc(st.city || "")}" /></div>
            <div class="field"><label>招聘岗位</label><input data-sf="roles" value="${esc(st.roles || "")}" /></div>
          </div>
          <div class="row">
            <div style="flex:1">
              <div class="muted" style="margin-bottom:4px"><b>有底模式</b></div>
              ${fieldKeys.map((k) => `<div class="field" style="margin-bottom:4px"><label>${esc(fieldLabels[k])}</label><input data-wb="${k}" value="${esc((st.with_base || {})[k] || "")}" /></div>`).join("")}
            </div>
            <div style="flex:1">
              <div class="muted" style="margin-bottom:4px"><b>无底模式</b></div>
              ${fieldKeys.map((k) => `<div class="field" style="margin-bottom:4px"><label>${esc(fieldLabels[k])}</label><input data-nb="${k}" value="${esc((st.no_base || {})[k] || "")}" /></div>`).join("")}
            </div>
          </div>
        </div>
      </details>
    `).join("") || `<div class="muted" style="margin-top:8px">暂无门店，点击右上角“+ 新增门店”添加。</div>`;

    host.querySelectorAll("[data-del-store]").forEach((btn) => {
      btn.addEventListener("click", () => {
        collectStoresFromDom();
        stores.splice(Number(btn.dataset.delStore), 1);
        openStores.clear();
        writeInputState(storeDraftKey, stores);
        paintStores();
      });
    });
    host.querySelectorAll("details.store").forEach((node) => {
      node.addEventListener("toggle", () => {
        const idx = Number(node.dataset.storeIdx);
        if (node.open) openStores.add(idx);
        else openStores.delete(idx);
      });
    });
  }

  function collectStoresFromDom() {
    const cards = [...$("#storeEditorList").querySelectorAll("[data-store-idx]")];
    stores = cards.map((card, i) => {
      const get = (sel) => (card.querySelector(sel)?.value || "").trim();
      const with_base = {};
      const no_base = {};
      fieldKeys.forEach((k) => {
        with_base[k] = get(`[data-wb="${k}"]`);
        no_base[k] = get(`[data-nb="${k}"]`);
      });
      return {
        store_id: get('[data-sf="store_id"]') || `store_${i + 1}`,
        name: get('[data-sf="name"]'),
        city: get('[data-sf="city"]'),
        roles: get('[data-sf="roles"]'),
        with_base,
        no_base,
      };
    });
  }

  let contactsAll = contactData.contacts || [];
  function paintContacts() {
    const host = $("#contactStateTable");
    const search = $("#contactSearch");
    const onlyOpenBox = $("#contactOnlyOpen");
    const q = ((search && search.value) || "").trim().toLowerCase();
    const onlyOpen = !!(onlyOpenBox && onlyOpenBox.checked);
    const filtered = contactsAll.filter((c) => {
      if (onlyOpen && (c.closed_for_manual || c.muted)) return false;
      if (!q) return true;
      return [c.contact, c.device_name, c.account_key, c.city, c.store_id, c.stage, c.mode]
        .map((x) => String(x || "")).join(" ").toLowerCase().includes(q);
    });
    const shown = filtered.slice(0, 80);
    if (!contactsAll.length) {
      host.innerHTML = `<div class="muted" style="padding:10px">暂无联系人接待记录，收到新私信后会自动显示在这里。</div>`;
      $("#contactCount").textContent = "";
      return;
    }
    $("#contactCount").textContent = `共 ${contactsAll.length} 条，命中 ${filtered.length} 条${filtered.length > shown.length ? `（只显示前 ${shown.length} 条）` : ""}，表格内可滚动`;
    if (!shown.length) {
      host.innerHTML = `<div class="muted" style="padding:10px">没有匹配的联系人，换个关键词或取消“只看未闭环”。</div>`;
      return;
    }
    host.innerHTML = `
      <table>
        <thead><tr><th>设备/账号</th><th>联系人</th><th>当前阶段</th><th>城市/门店/模式</th><th>已发笔记</th><th>闭环状态</th><th>操作</th></tr></thead>
        <tbody>
          ${shown.map((c) => `
            <tr>
              <td>${esc(c.device_name || c.account_key)}</td>
              <td><b>${esc(c.contact)}</b></td>
              <td><span class="chip">${esc(c.stage)}</span></td>
              <td>${esc(c.city || "-")} / ${esc(c.store_id || "-")} / ${esc(c.mode || "未知")}</td>
              <td>${esc((c.sent_notes || []).join(" + ") || "-")}</td>
              <td>${c.muted ? `<span class="chip bad">免打扰 · 禁止主动回复</span>` : c.closed_for_manual ? `<span class="chip bad">已闭环等待人工（在忙已回 ${c.busy_reply_count} 次）</span>` : `<span class="chip ok">自动接待中</span>`}${c.muted_at ? `<div class="muted">同步于 ${esc(c.muted_at)}</div>` : ""}${c.last_error ? `<div class="muted">${esc(c.last_error)}</div>` : ""}</td>
              <td>
                <button class="btn small ${c.muted ? "" : "secondary"}" data-mute-contact="${c.id}" data-muted="${c.muted ? 1 : 0}" type="button">${c.muted ? "解除免打扰" : "同步为免打扰"}</button>
                ${c.muted ? "" : c.closed_for_manual
                  ? `<button class="btn small" data-reset-contact="${c.id}" type="button">恢复自动</button>`
                  : `<button class="btn small secondary" data-manual-contact="${c.id}" type="button">转人工闭环</button>`}
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>`;
    host.querySelectorAll("[data-mute-contact]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const row = contactsAll.find((item) => Number(item.id) === Number(btn.dataset.muteContact));
        const muted = btn.dataset.muted !== "1";
        if (!confirm(`${muted ? "开启" : "解除"}「${row?.contact || "该联系人"}」的免打扰接待门禁？${muted ? "开启后系统禁止主动回复，并取消未完成接待指令。" : "解除只恢复允许接待；旧任务不会自动补发。"}`)) return;
        btn.disabled = true;
        try {
          const response = await fetch(`${location.protocol}//${location.hostname}:8788/api/admin/contact-mute/${btn.dataset.muteContact}`, {
            method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ muted, source: "中控人工同步", note: "联系人在手机微信的免打扰状态由人工同步" })
          });
          const result = await response.json();
          if (!response.ok) throw Error(result.detail || "免打扰状态保存失败");
          toast(muted ? "已记录免打扰，后续主动回复已禁止" : "已解除免打扰；旧任务未补发");
          const fresh = await api("/api/admin/contacts");
          const registryResponse = await fetch(`${location.protocol}//${location.hostname}:8788/api/admin/contact-mute`, { credentials: "include", cache: "no-store" });
          const registry = registryResponse.ok ? await registryResponse.json() : { contacts: [] };
          const byId = new Map((registry.contacts || []).map((item) => [Number(item.id), item]));
          contactsAll = (fresh.contacts || []).map((item) => ({ ...item, ...(byId.get(Number(item.id)) || {}) }));
          paintContacts();
        } catch (error) { toast(error.message || String(error)); }
        finally { btn.disabled = false; }
      });
    });
    host.querySelectorAll("[data-reset-contact]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/admin/contacts/${btn.dataset.resetContact}/reset`, { method: "POST", body: "{}" });
        toast("该联系人已恢复自动接待");
        const fresh = await api("/api/admin/contacts");
        contactsAll = fresh.contacts || [];
        paintContacts();
      });
    });
    host.querySelectorAll("[data-manual-contact]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/admin/contacts/${btn.dataset.manualContact}/manual`, { method: "POST", body: "{}" });
        toast("该联系人已设为人工闭环");
        const fresh = await api("/api/admin/contacts");
        contactsAll = fresh.contacts || [];
        paintContacts();
      });
    });
  }

  paintStores();
  paintContacts();
  $("#storeEditorList").addEventListener("input", () => {
    collectStoresFromDom();
    writeInputState(storeDraftKey, stores);
  });

  $("#addStoreBtn").addEventListener("click", () => {
    collectStoresFromDom();
    stores.push({
      store_id: `store_${stores.length + 1}`,
      name: "",
      city: "",
      roles: "香槟模特、BGo点舞",
      with_base: {},
      no_base: {},
    });
    openStores.add(stores.length - 1);
    writeInputState(storeDraftKey, stores);
    paintStores();
    $("#toggleStoresBtn").textContent = "全部收起";
  });

  $("#toggleStoresBtn").addEventListener("click", () => {
    collectStoresFromDom();
    const expand = openStores.size === 0;
    openStores.clear();
    if (expand) stores.forEach((_, idx) => openStores.add(idx));
    paintStores();
    $("#toggleStoresBtn").textContent = expand ? "全部收起" : "全部展开";
  });

  $("#contactSearch").addEventListener("input", paintContacts);
  $("#contactOnlyOpen").addEventListener("change", paintContacts);

  $("#refreshContactsBtn").addEventListener("click", async () => {
    const fresh = await api("/api/admin/contacts");
    contactsAll = fresh.contacts || [];
    paintContacts();
    toast("已刷新");
  });

  bindDraft($("#recFormV2"));
  $("#recFormV2").addEventListener("submit", async (event) => {
    event.preventDefault();
    $("#recError").textContent = "";
    collectStoresFromDom();
    const form = event.target;
    const payload = {
      enabled: form.enabled.checked,
      ai_natural_chat: form.ai_natural_chat.checked,
      default_city: (form.default_city.value || "东莞").trim(),
      pause_on_ai_error: form.pause_on_ai_error.checked,
      busy_max_replies: Number(form.busy_max_replies.value || 2),
      state_expire_hours: Number(form.state_expire_hours.value || 72),
      persona: form.persona.value,
      followup_enabled: form.followup_enabled.checked,
      followup_work_start: form.followup_work_start.value,
      followup_work_end: form.followup_work_end.value,
      followup_city_hours: Number(form.followup_city_hours.value || 24),
      followup_city_text: form.followup_city_text.value,
      followup_salary_hours: Number(form.followup_salary_hours.value || 12),
      followup_salary_text: form.followup_salary_text.value,
      greetings: form.greetings.value,
      note_transitions: form.note_transitions.value,
      mode_ask_single: form.mode_ask_single.value,
      mode_ask_two: form.mode_ask_two.value,
      mode_ask_multi: form.mode_ask_multi.value,
      material_requests: form.material_requests.value,
      material_received: form.material_received.value,
      busy_reply: form.busy_reply.value,
      fallback_city_reply: form.fallback_city_reply.value,
      no_note_city_reply: form.no_note_city_reply.value,
      keyword_replies: form.keyword_replies_text.value,
      city_notes: form.city_notes_text.value,
      stores: stores.filter((s) => s.name),
    };
    try {
      await api("/api/admin/recruiting", { method: "PUT", body: JSON.stringify(payload) });
      clearDraft(form);
      writeInputState(storeDraftKey, null);
      toast("自动接待方案已保存，立即生效");
      await renderRecruiting();
    } catch (error) {
      $("#recError").textContent = error.message;
    }
  });
}

// 进群（老板口径：拉群）。总开关放最上面，下面是节奏、生效手机和正在跑的进群任务。
// 配置存在后端 AppSetting("group_join")；手机端要 1.6.0 以上才会点邀请卡，老版本会停在「等升级」。

async function renderAI() {
  const data = await api("/api/admin/ai");
  $("#page-ai").innerHTML = `
    <form id="aiForm" class="panel" style="max-width:640px">
      <h2>AI 适配</h2>
      <p class="muted">扣子是字节的机器人搭建网站 coze.cn。人设和知识库在扣子上搭好后发布到 API。中控不写死扣子，地址、令牌、模型名、超时都可以改，以后能换其他能看图的模型。对话由中控按账号传入最近几条，不靠扣子自己记。</p>
      <p class="muted">模型只返回一个对象：action 为 reply、click、wait 或 finish。坐标只用 0 到 1。下面的人设、话术、知识库会和截图一起传给扣子。重试次数用任务上的最多尝试。</p>
      <div class="field"><label>提供方</label>
        <select name="provider">
          <option value="mock">mock 模拟</option>
          <option value="coze">扣子</option>
          <option value="generic_http">generic_http 通用</option>
          <option value="openai_vision">openai_vision 兼容</option>
        </select>
      </div>
      <div class="field"><label>地址</label><input name="base_url" placeholder="扣子填 https://api.coze.cn" /></div>
      <div class="field"><label>访问令牌</label><input name="api_key" type="password" placeholder="${data.api_key_set ? "已设置 " + esc(data.api_key_hint) + "，留空不修改" : "扣子填个人访问令牌"}" /></div>
      <div class="field"><label id="modelLabel">模型 / Bot ID</label><input name="model" placeholder="扣子填 Bot ID" /></div>
      <div class="field"><label>超时（秒）</label><input name="timeout_sec" type="number" /></div>
      <div class="field"><label>带上最近几条对话，0 为不带</label><input name="history_limit" type="number" min="0" max="50" /></div>
      <div class="field"><label>人设</label><textarea name="persona" placeholder="这个账号对外是谁、什么语气"></textarea></div>
      <div class="field"><label>话术</label><textarea name="script" placeholder="回复时要遵守的说法"></textarea></div>
      <div class="field"><label>知识库</label><textarea name="knowledge" placeholder="可引用的事实，模型只按这里回答"></textarea></div>
      <div class="actions"><button class="btn" type="submit">保存</button></div>
      <p id="aiError" class="error"></p>
    </form>`;
  const form = $("#aiForm");
  form.provider.value = data.provider;
  form.base_url.value = data.base_url;
  form.model.value = data.model;
  form.timeout_sec.value = data.timeout_sec;
  form.history_limit.value = data.history_limit;
  form.persona.value = data.persona || "";
  form.script.value = data.script || "";
  form.knowledge.value = data.knowledge || "";
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    $("#aiError").textContent = "";
    const payload = {
      provider: form.provider.value,
      base_url: form.base_url.value,
      model: form.model.value,
      timeout_sec: Number(form.timeout_sec.value),
      history_limit: Number(form.history_limit.value || 0),
      persona: form.persona.value,
      script: form.script.value,
      knowledge: form.knowledge.value,
    };
    if (form.api_key.value) payload.api_key = form.api_key.value;
    try {
      await api("/api/admin/ai", { method: "PUT", body: JSON.stringify(payload) });
      toast("AI 设置已保存");
      await renderAI();
    } catch (error) {
      $("#aiError").textContent = error.message;
    }
  });
}

async function renderCampaigns() {
  await loadBasics();
  const root = $("#page-campaigns");
  root.innerHTML = `
    <form id="campaignForm" class="panel" style="margin-bottom:12px">
      <h2>新建群发</h2>
      <div class="field"><label>标题</label><input name="title" required placeholder="招聘群发" /></div>
      <div id="campaignNames" class="field hidden"><label>群名，一行一个</label><textarea name="names" placeholder="群一\n群二"></textarea></div>
      <div class="field"><label>文字内容</label><textarea name="content" placeholder="长文、符号、emoji。微信收藏笔记使用素材编号"></textarea></div>
      <div class="field"><label>素材编号，可空</label><input name="material_id" placeholder="素材页里的编号" /></div>
      <div class="field"><label>设备</label><select name="device_id" multiple size="4">${devices.map((device) => `<option value="${device.id}">${esc(device.name)}</option>`).join("")}</select></div>
      <div class="field">
        <label for="campaignMode">群发方式</label>
        <select id="campaignMode" name="send_mode">
          <option value="directory">按通讯录群聊顺序</option>
          <option value="wechat">手动填写群名</option>
          <option value="enter">按坐标发送（兼容原图片素材）</option>
        </select>
      </div>
      <div id="campaignCoordinates" class="row hidden">
        <div class="field"><label>搜索框 X</label><input name="search_x" type="number" step="0.01" min="0" max="1" value="0.5" /></div>
        <div class="field"><label>搜索框 Y</label><input name="search_y" type="number" step="0.01" min="0" max="1" value="0.08" /></div>
        <div class="field"><label>第一条结果 X</label><input name="result_x" type="number" step="0.01" min="0" max="1" value="0.5" /></div>
        <div class="field"><label>第一条结果 Y</label><input name="result_y" type="number" step="0.01" min="0" max="1" value="0.22" /></div>
      </div>
      <div class="actions"><button class="btn" type="submit">开始群发</button></div>
      <p id="campaignError" class="error"></p>
    </form>
    <div id="campaignList"></div>`;
  const form = $("#campaignForm");
  form.send_mode.addEventListener("change", () => {
    const directory = form.send_mode.value === "directory";
    $("#campaignNames").classList.toggle("hidden", directory);
    $("#campaignCoordinates").classList.toggle("hidden", form.send_mode.value !== "enter");
    form.names.required = !directory;
  });
  $("#campaignForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    $("#campaignError").textContent = "";
    const submit = form.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      await api("/api/admin/campaigns", {
        method: "POST",
        body: JSON.stringify({
          title: form.title.value,
          names: form.send_mode.value === "directory" ? [] : form.names.value.split(/\n/).map((item) => item.trim()).filter(Boolean),
          content: form.content.value,
          material_id: form.material_id.value ? Number(form.material_id.value) : null,
          device_ids: [...form.device_id.selectedOptions].map((option) => Number(option.value)),
          send_mode: form.send_mode.value,
          search_x: Number(form.search_x.value),
          search_y: Number(form.search_y.value),
          result_x: Number(form.result_x.value),
          result_y: Number(form.result_y.value),
        }),
      });
      toast("群发已排入");
      await refreshCampaigns();
    } catch (error) {
      $("#campaignError").textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
  root.querySelector("#campaignList").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-stop], [data-retry]");
    if (!button) return;
    const url = button.dataset.stop
      ? `/api/admin/campaigns/${button.dataset.stop}/stop`
      : `/api/admin/chat-groups/${button.dataset.retry}/retry`;
    try {
      await api(url, { method: "POST", body: "{}" });
      await refreshCampaigns();
    } catch (error) {
      toast(error.message);
    }
  });
  await refreshCampaigns();
}

const campaignStatuses = {
  active: "运行中", done: "已完成", failed: "失败", paused: "已停止",
  stopped: "已停止", pending: "排队中", running: "进行中", sent: "已完成",
};

async function refreshCampaigns() {
  const root = $("#campaignList");
  if (!root) return;
  const data = await api("/api/admin/campaigns");
  const markup = data.campaigns.map((row) => `
    <article class="card">
      <h3>${esc(row.title)}</h3>
      ${row.directory ? `
        <div class="muted">${esc(campaignStatuses[row.status] || row.status)} · 已发送 ${row.counts.sent} 群</div>
        ${row.groups.map((group) => `
          <div>${esc(devices.find((device) => device.id === group.device_id)?.name || group.device_id)}
            · ${esc(campaignStatuses[group.status] || group.status)} · 已发 ${group.sent_count} 群
            ${group.current_name ? ` · 当前群 ${esc(group.current_name)}` : ""}
            ${group.last_error ? `<div class="error">${esc(group.last_error)}</div>` : ""}
          </div>
        `).join("")}
        ${row.status === "active" ? `<button class="btn small secondary" data-stop="${row.id}" type="button">停止这次群发</button>` : ""}
      ` : `
        <div class="muted">待发 ${row.counts.pending} · 进行 ${row.counts.running} · 已发 ${row.counts.sent} · 失败 ${row.counts.failed}</div>
        ${row.groups.map((group) => `<div>${esc(group.name)} · ${esc(campaignStatuses[group.status] || group.status)} <button class="btn small secondary" data-retry="${group.id}" type="button">补跑</button>${group.last_error ? `<div class="error">${esc(group.last_error)}</div>` : ""}</div>`).join("")}
      `}
    </article>
  `).join("") || `<div class="card">还没有群发。</div>`;
  if (root.dataset.rendered !== markup) {
    root.innerHTML = markup;
    root.dataset.rendered = markup;
  }
}

const INBOX_KIND_NAME = { text: "文字", voice: "语音", note: "笔记", image: "图片", friend: "好友验证", video: "视频" };
const INBOX_STATUS_NAME = { queued: "排队中", pending: "待处理", skipped: "已跳过", failed: "失败", manual: "转人工", done: "已回" };
const INBOX_OPEN_STATES = ["manual", "queued", "pending"];

let lastInbox = [];
let inboxFilter = "all";
let inboxKeyword = "";
const inboxExpanded = new Set();

function inboxStatusChip(status, handled) {
  if (handled) return `<span class="chip ok">已回 · 本机记录</span>`;
  if (status === "failed") return `<span class="chip bad">失败 · 没回上</span>`;
  if (status === "manual") return `<span class="chip warn">转人工</span>`;
  if (status === "skipped") return `<span class="chip warn">已跳过</span>`;
  if (status === "queued" || status === "pending") return `<span class="chip run">排队中</span>`;
  if (status === "done") return `<span class="chip ok">已回</span>`;
  return `<span class="chip">${esc(INBOX_STATUS_NAME[status] || status || "")}</span>`;
}

function paintInboxList() {
  const host = $("#inboxList");
  if (!host) return;
  const handled = inboxHandledSet();
  const keyword = inboxKeyword.trim().toLowerCase();
  const deviceName = (id) => (devices.find((row) => Number(row.id) === Number(id)) || {}).name || ("手机" + id);
  const rows = lastInbox.filter((row) => {
    const done = handled.has(Number(row.id));
    if (inboxFilter === "handled" && !done) return false;
    if (inboxFilter === "failed" && (done || row.status !== "failed")) return false;
    if (inboxFilter === "open" && (done || INBOX_OPEN_STATES.indexOf(row.status) < 0)) return false;
    if (!keyword) return true;
    return `${row.contact || ""} ${row.text || ""} ${row.account_key || ""} ${deviceName(row.device_id)}`.toLowerCase().includes(keyword);
  });
  const openCount = lastInbox.filter((row) => !handled.has(Number(row.id)) && INBOX_OPEN_STATES.indexOf(row.status) >= 0).length;
  const failCount = lastInbox.filter((row) => !handled.has(Number(row.id)) && row.status === "failed").length;
  const handledCount = lastInbox.filter((row) => handled.has(Number(row.id))).length;
  const count = $("#inboxCount");
  if (count) count.textContent = `共 ${lastInbox.length} 条 · 待处理 ${openCount} · 失败 ${failCount} · 已回 ${handledCount}`;
  if (!lastInbox.length) {
    host.innerHTML = `<div class="card">还没有来信。群发期间跳过来的消息会出现在这里：文字可自动回复，语音跳过，收到笔记会暂停本设备等人工。</div>`;
    return;
  }
  if (!rows.length) {
    host.innerHTML = `<div class="card">这个筛选下没有来信。</div>`;
    return;
  }
  host.innerHTML = `
    <table class="inboxtable"><thead><tr><th>时间</th><th>手机</th><th>联系人</th><th>类型</th><th>内容</th><th>状态</th><th>操作</th></tr></thead><tbody>
    ${rows.map((row) => {
      const done = handled.has(Number(row.id));
      const text = String(row.text || "");
      const long = text.length > 120;
      const open = inboxExpanded.has(Number(row.id));
      return `<tr>
        <td class="inboxtime">${esc(fmtServerStamp(row.created_at))}</td>
        <td>${esc(deviceName(row.device_id))}<div class="inboxnum">${esc(row.account_key || "")}</div></td>
        <td>${esc(row.contact || "未知")}${row.priority > 0 ? `<div class="inboxnum"><span class="chip warn">优先</span></div>` : ""}</td>
        <td>${esc(INBOX_KIND_NAME[row.kind] || row.kind || "")}</td>
        <td><div class="inboxtext${long && !open ? " clamp" : ""}">${esc(text || "[非文字消息]")}</div>
          ${long ? `<button class="btn mini secondary" data-inbox-toggle="${row.id}" type="button">${open ? "收起" : "展开全文"}</button>` : ""}</td>
        <td>${inboxStatusChip(row.status, done)}</td>
        <td><div class="rowact">
          <button class="btn mini" data-inbox-chat="${row.id}" type="button">看对话</button>
          ${done
            ? `<button class="btn mini secondary" data-inbox-undo="${row.id}" type="button">撤销</button>`
            : `<button class="btn mini secondary" data-inbox-done="${row.id}" type="button">我已回过</button>`}
          <button class="btn mini secondary" data-inbox-copy="${row.id}" type="button">复制</button>
        </div></td>
      </tr>`;
    }).join("")}
    </tbody></table>
    <p class="muted" style="margin:8px 0 0">列表为最近 100 条来信，暂不支持翻页。点「看对话」可以看这个客户和 AI 的完整来往，每句话后面标了是 AI 直答、固定话术还是发笔记；没回的轮次会标成「静默」。「已回过」只记在本机浏览器，不会改服务器记录。</p>`;
  host.querySelectorAll("[data-inbox-chat]").forEach((button) => {
    button.addEventListener("click", () => {
      const row = lastInbox.find((item) => String(item.id) === String(button.dataset.inboxChat));
      if (row) openChatDrawer(row);
    });
  });
  host.querySelectorAll("[data-inbox-done]").forEach((button) => {
    button.addEventListener("click", () => {
      markInboxHandled(button.dataset.inboxDone);
      paintInboxList();
    });
  });
  host.querySelectorAll("[data-inbox-undo]").forEach((button) => {
    button.addEventListener("click", () => {
      unmarkInboxHandled(button.dataset.inboxUndo);
      paintInboxList();
    });
  });
  host.querySelectorAll("[data-inbox-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const id = Number(button.dataset.inboxToggle);
      if (inboxExpanded.has(id)) inboxExpanded.delete(id);
      else inboxExpanded.add(id);
      paintInboxList();
    });
  });
  host.querySelectorAll("[data-inbox-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      const row = lastInbox.find((item) => String(item.id) === String(button.dataset.inboxCopy));
      try {
        await navigator.clipboard.writeText(row ? String(row.text || "") : "");
        toast("已复制");
      } catch (error) {
        toast("浏览器不允许复制，请手动选中");
      }
    });
  });
}

let chatDrawerEl = null;

function closeChatDrawer() {
  if (chatDrawerEl && chatDrawerEl.parentNode) chatDrawerEl.parentNode.removeChild(chatDrawerEl);
  chatDrawerEl = null;
}

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && chatDrawerEl) closeChatDrawer();
});

function chatDeviceName(id) {
  const found = (typeof devices !== "undefined" ? devices : []).find((row) => Number(row.id) === Number(id));
  return found && found.name ? found.name : ("手机" + id);
}

function chatLineHtml(item) {
  const stamp = esc(fmtServerStamp(item.t));
  if (item.role === "event") {
    return `<div class="chatline event">
      <span class="chip warn">${item.source === "ai_error" ? "超时" : "静默"}</span>
      <span class="chatevent">${esc(item.text)}</span>
      <span class="chattime">${stamp}</span>
    </div>`;
  }
  const out = item.role === "out";
  const label = out ? (item.source || "我方") : "客户";
  return `<div class="chatline ${out ? "out" : "in"}">
    <div class="chatmeta">${stamp} · ${esc(label)}</div>
    <div class="chattext">${esc(item.text || "")}</div>
  </div>`;
}

async function openChatDrawer(row) {
  closeChatDrawer();
  if (!row.contact) {
    toast("这条来信没有联系人名字，看不到对话");
    return;
  }
  const el = document.createElement("div");
  el.className = "chatdrawer";
  el.innerHTML = `
    <div class="chatdrawer-head">
      <div class="chatdrawer-title">
        <strong>${esc(row.contact)}</strong>
        <div class="muted" style="font-size:12px">${esc(chatDeviceName(row.device_id))} · ${esc(row.account_key || "")}</div>
      </div>
      <button class="btn mini secondary" type="button" data-chat-close="1">关闭</button>
    </div>
    <div class="chatdrawer-body"><div class="muted">正在读取对话…</div></div>`;
  document.body.appendChild(el);
  chatDrawerEl = el;
  el.querySelector("[data-chat-close]").addEventListener("click", closeChatDrawer);
  const body = el.querySelector(".chatdrawer-body");
  try {
    const data = await api(`/api/admin/dialogue?contact=${encodeURIComponent(row.contact)}&device_id=${Number(row.device_id) || 0}&limit=200`);
    const items = data.items || [];
    if (!items.length) {
      body.innerHTML = `<div class="muted">这个联系人还没有对话记录。注意：12 月 7 日以前的旧对话没存联系人名字，翻不出来；你们自己在手机上手动回的话也不在系统里。</div>`;
      return;
    }
    const silentCount = items.filter((it) => it.role === "event").length;
    const talkCount = items.length - silentCount;
    body.innerHTML = `
      <div class="chatdrawer-stat muted">共 ${talkCount} 句 · 静默/超时 ${silentCount} 次（从上往下按时间）</div>
      ${items.map(chatLineHtml).join("")}`;
    body.scrollTop = body.scrollHeight;
  } catch (error) {
    body.innerHTML = `<div class="muted">读取失败：${esc(error && error.message ? error.message : String(error))}</div>`;
  }
}

async function renderInbox() {
  const [data] = await Promise.all([api("/api/admin/inbox"), loadBasics()]);
  lastInbox = data.items || [];
  const root = $("#page-inbox");
  root.innerHTML = `
    <div class="inboxbar">
      <select id="inboxStatus">
        <option value="all">全部状态</option>
        <option value="open">未处理 · 转人工与排队</option>
        <option value="failed">只看失败</option>
        <option value="handled">已回过</option>
      </select>
      <input id="inboxSearch" placeholder="搜联系人、内容、账号或手机" />
      <span class="muted" id="inboxCount"></span>
    </div>
    <div id="inboxList"></div>`;
  const statusSel = root.querySelector("#inboxStatus");
  statusSel.value = inboxFilter;
  statusSel.addEventListener("change", () => {
    inboxFilter = statusSel.value;
    paintInboxList();
  });
  const search = root.querySelector("#inboxSearch");
  search.value = inboxKeyword;
  search.addEventListener("input", () => {
    inboxKeyword = search.value;
    paintInboxList();
  });
  paintInboxList();
}

async function renderMaterials() {
  const data = await api("/api/admin/materials");
  const root = $("#page-materials");
  root.innerHTML = `
    <form id="materialForm" class="panel" style="margin-bottom:12px">
      <h2>添加素材</h2>
      <div class="field"><label>名称</label><input name="title" placeholder="招聘长文" /></div>
      <div class="field"><label>类型</label><select name="kind"><option value="text">文字</option><option value="note">笔记</option><option value="image">图片</option></select></div>
      <div class="field"><label>文字内容或微信收藏中的笔记标题</label><textarea name="content"></textarea></div>
      <div class="field"><label>图片文件</label><input name="file" type="file" accept="image/png,image/jpeg,image/webp" /></div>
      <div class="actions"><button class="btn" type="submit">保存素材</button></div>
      <p id="materialError" class="error"></p>
    </form>
    <table><thead><tr><th>编号</th><th>名称</th><th>类型</th></tr></thead><tbody>
      ${data.materials.map((item) => `<tr><td>${item.id}</td><td>${esc(item.title)}</td><td>${esc(item.kind)}</td></tr>`).join("")}
    </tbody></table>`;
  $("#materialForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    $("#materialError").textContent = "";
    const body = new FormData();
    body.set("title", form.title.value);
    body.set("kind", form.kind.value);
    body.set("content", form.content.value);
    if (form.file.files[0]) body.set("file", form.file.files[0]);
    try {
      const response = await fetch("/api/admin/materials", { method: "POST", credentials: "same-origin", body });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "保存失败");
      toast(`素材编号 ${payload.id}`);
      await renderMaterials();
    } catch (error) {
      $("#materialError").textContent = error.message;
    }
  });
}

function liveRound(value) {
  return Math.round(value * 1000) / 1000;
}

// 截图按 object-fit: contain 显示，左右/上下可能有黑边；点击位置要按「真正画出来的那块」换算，
// 否则点边缘会偏。box 是 img 的 getBoundingClientRect()。
function liveUnitPoint(box, naturalW, naturalH, clientX, clientY) {
  const nw = naturalW || 1080;
  const nh = naturalH || 2400;
  const width = box.width || nw;
  const height = box.height || nh;
  const scale = Math.min(width / nw, height / nh) || 1;
  const shownW = nw * scale;
  const shownH = nh * scale;
  const left = box.left + (width - shownW) / 2;
  const top = box.top + (height - shownH) / 2;
  const clamp = (value) => Math.max(0, Math.min(1, value));
  return { x: clamp((clientX - left) / (shownW || 1)), y: clamp((clientY - top) / (shownH || 1)) };
}

function livePointLabel(point) {
  return `${point.x.toFixed(3)},${point.y.toFixed(3)}`;
}

async function renderLive() {
  await loadBasics();
  const root = $("#page-live");
  const remembered = Number(readInputState("liveDevice") || 0);
  const options = devices.map((device) => {
    const picked = device.id === remembered ? " selected" : "";
    return `<option value="${device.id}"${picked}>${esc(device.name)} · ${esc(device.account_key)}</option>`;
  }).join("");
  const liveTipText = "单击＝点按，按住 0.7 秒＝长按，拖动＝滑动。板子固件 1.5 已支持触摸，点按与滑动实测可用（滑动做了轴向补偿）；长按暂未验证。";
  root.innerHTML = `
    <form id="liveForm" class="panel" style="margin-bottom:12px">
      <div class="livehead">
        <div class="field" style="margin:0"><label>设备</label><select name="device_id">${options || `<option value="0">还没有设备</option>`}</select></div>
        <div class="actions" style="margin:0">
          <button class="btn" type="submit">开始看画面</button>
          <button id="liveStop" class="btn secondary" type="button">停止</button>
          <button id="liveManual" class="btn secondary" type="button">接管</button>
          <button id="liveResume" class="btn secondary" type="button">恢复自动</button>
        </div>
      </div>
      <div id="liveState" class="livestate"></div>
    </form>
    <div class="panel">
      <div class="livebar">
        <button class="btn small secondary" data-quick="up" type="button">上滑 · 下一屏</button>
        <button class="btn small secondary" data-quick="down" type="button">下滑 · 上一屏</button>
        <button class="btn small secondary" data-quick="long" type="button">长按上次位置</button>
        <button class="btn small secondary" data-quick="paste" type="button">粘贴文字</button>
        <button class="btn small secondary" data-quick="shot" type="button">刷新画面</button>
      </div>
      <div id="liveAlert" class="livealert hidden">
        <span class="livealarm">！</span>
        <span id="liveAlertText"></span>
        <button id="liveAlertFix" class="btn small" type="button">重新连接画面</button>
      </div>
      <div id="liveStage" class="livewrap">
        <img id="liveImage" alt="设备画面" />
        <div id="liveGhost" class="liveghost hidden"></div>
        <div id="liveDot" class="livedot hidden"></div>
      </div>
      <div id="liveTip" class="livetip">${liveTipText}</div>
      <div id="liveLog" class="livelog muted"></div>
    </div>`;
  const stateNode = $("#liveState");
  const logNode = $("#liveLog");
  const tipNode = $("#liveTip");
  const image = $("#liveImage");
  const ghost = $("#liveGhost");
  const dot = $("#liveDot");
  const alertNode = $("#liveAlert");
  const alertTextNode = $("#liveAlertText");
  let deviceId = Number($("#liveForm").elements.device_id.value) || 0;
  let lastPoint = null;
  let dragging = false;
  let dragStart = null;
  let longTimer = null;
  let longFired = false;

  // —— 画面冻住检测 ——
  // 后端 /live 只是把 data/live/{id}.jpg 原样回出去：手机断线、微信退到后台、看画面到期之后，
  // 它不报错，仍旧返回最后一张图。页面上就是「图还在，但永远不动」，很容易误判成界面卡了。
  // 这里用 HEAD 读 Last-Modified（手机每上传一帧这个时间就变），把「这张图多久没被覆盖」显示出来。
  const FREEZE_WARN_S = 6;   // 6 秒没动 → 黄色提醒
  const FREEZE_BAD_S = 20;   // 20 秒没动 → 红色冻结 + 建议重连
  let frameWrittenMs = 0;    // 最后一帧的写入时刻（已换算成浏览器时钟）
  let frameKnown = false;    // 是否已经拿到过帧时间
  let frozenLogged = false;  // 冻结提示是否已写过日志（用于恢复时补一条）
  let graceUntil = 0;        // 刚点过「重新连接」，给手机几秒上传新帧的宽限

  function current() {
    return devices.find((device) => device.id === deviceId) || null;
  }

  function hydrate() {
    if (!deviceId) return;
    image.src = `/api/admin/devices/${deviceId}/live?t=${Date.now()}`;
  }

  function frameAge() {
    if (!frameKnown || !frameWrittenMs) return null;
    return Math.max(0, Math.floor((Date.now() - frameWrittenMs) / 1000));
  }

  function paintAlert() {
    if (!timer) {
      alertNode.className = "livealert hidden";
      return;
    }
    const age = frameAge();
    if (age === null) {
      alertNode.className = "livealert warn";
      alertTextNode.textContent = "还没有画面。手机要在线、微信要在前台；点右边「重新连接画面」重新要一帧。";
      return;
    }
    // 刚点过重连：老帧还在磁盘上，先别急着继续报冻结，等手机把新帧传上来
    if (Date.now() < graceUntil && age >= 3) {
      alertNode.className = "livealert";
      alertTextNode.textContent = "已重新请求画面，正在等手机上传新的一帧……（手机需在线、微信在前台）";
      return;
    }
    if (age < FREEZE_WARN_S) {
      alertNode.className = "livealert hidden";
      if (frozenLogged) {
        frozenLogged = false;
        logNode.insertAdjacentHTML("afterbegin", `<div class="muted">画面已恢复更新（刚收到新帧）</div>`);
      }
      return;
    }
    const bad = age >= FREEZE_BAD_S;
    const device = current();
    const offline = Boolean(device && !device.phone_online);
    alertNode.className = `livealert ${bad ? "bad" : "warn"}`;
    alertTextNode.textContent = bad
      ? `画面已经冻结 ${age} 秒。${offline ? "手机现在显示离线，" : ""}常见原因：手机断网或锁屏、微信退到后台、看画面的 15 分钟到期了。`
      : `画面 ${age} 秒没有更新，可能正要冻住。`;
    frozenLogged = true;
  }

  // HEAD 只取响应头，不传图；万一某版后端不认 HEAD 就退回 GET（只读头，图丢掉）。
  async function checkFrame() {
    if (!deviceId) return;
    const url = `/api/admin/devices/${deviceId}/live`;
    try {
      let res = await fetch(url, { method: "HEAD", cache: "no-store", credentials: "same-origin" });
      if (res.status === 405 || res.status === 501) {
        res = await fetch(url, { cache: "no-store", credentials: "same-origin" });
      }
      const checkedAt = Date.now();
      if (!res.ok) {
        frameKnown = false;
        frameWrittenMs = 0;
        paintAlert();
        return;
      }
      const lastMod = res.headers.get("Last-Modified");
      const serverDate = res.headers.get("Date");
      if (!lastMod) {
        // 后端没给 Last-Modified 就别乱报冻结，按「刚刚有帧」处理。
        frameKnown = true;
        frameWrittenMs = checkedAt;
        paintAlert();
        return;
      }
      const written = Date.parse(lastMod);
      const serverNow = serverDate ? Date.parse(serverDate) : checkedAt;
      const ageMs = Math.max(0, serverNow - written);
      frameKnown = true;
      frameWrittenMs = checkedAt - ageMs; // 用两边时钟的差值折算，避免本机与服务器时差
      paintAlert();
    } catch (error) {
      // 网络抖一下不改状态，等下一轮
    }
  }

  function startFrameWatch() {
    if (liveFrameTimer) clearInterval(liveFrameTimer);
    liveFrameTimer = setInterval(checkFrame, 1000);
    checkFrame();
  }

  function stopFrameWatch() {
    if (liveFrameTimer) clearInterval(liveFrameTimer);
    liveFrameTimer = null;
    frameKnown = false;
    frameWrittenMs = 0;
    frozenLogged = false;
    graceUntil = 0;
    alertNode.className = "livealert hidden";
  }

  function paintState() {
    const device = current();
    if (!device) {
      stateNode.innerHTML = `<span class="chip warn">还没有设备</span>`;
      return;
    }
    const manual = device.control_mode === "manual";
    const channel = device.input_mode === "accessibility" ? "手机无障碍" : "板子 HID";
    stateNode.innerHTML = `
      <span class="chip ${device.enabled ? (device.online ? "ok" : "bad") : "warn"}">${device.enabled ? (device.online ? "在线" : "离线") : "停用"}</span>
      <span class="chip ${manual ? "ok" : "warn"}">${manual ? "已接管 · 人在操作" : "自动跑任务中"}</span>
      <span class="chip">点按通道：${channel}</span>
      <span class="chip ${device.calibrated ? "ok" : "warn"}">${device.calibrated ? "已四点校准" : "未校准"}</span>
      <span class="chip">${device.screen_w || 1080}×${device.screen_h || 2400}</span>
      <span class="chip">${device.fw_version ? esc(device.fw_version) : "板子版本未知"}</span>`;
    root.querySelectorAll("[data-quick]").forEach((button) => {
      const blocked = button.dataset.quick !== "shot" && !manual;
      button.disabled = blocked;
      button.title = blocked ? "先点「接管」" : "";
    });
  }

  // 板子固件 1.5（usb-1.5-efuse）的 hid_swipe 把 X/Y 接反了：实测横滑会竖向滚动，
  // 交换参数下发后竖向滑动恢复正常。固件修好后把这里改成 false（或删掉这段）即可。
  const SWIPE_SWAPS_AXES = true;

  async function sendAction(body, label) {
    if (!deviceId) {
      toast("先选设备");
      return;
    }
    const device = current();
    if (device && device.control_mode !== "manual") {
      toast("先点「接管」，不然自动队列会抢");
      return;
    }
    // 后端 /manual-action 的滑参数字段是 x,y,x2,y2（不是 x1,y1），缺字段会让 float(None) 抛 500；
    // 另外板子固件 1.5 的 hid_swipe 把 X/Y 接反（横滑会竖向滚），这里一并把轴向换回来。
    let payload = body;
    if (body && body.action === "swipe") {
      payload = SWIPE_SWAPS_AXES
        ? { action: "swipe", x: body.y1, y: body.x1, x2: body.y2, y2: body.x2, hold_ms: body.hold_ms }
        : { action: "swipe", x: body.x1, y: body.y1, x2: body.x2, y2: body.y2, hold_ms: body.hold_ms };
    }
    try {
      const result = await api(`/api/admin/devices/${deviceId}/manual-action`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      logNode.innerHTML = `已下发 <b>${esc(label)}</b> · 指令 #${esc(result.command_id)} · ${esc(JSON.stringify(payload))}`;
      toast(`已下发：${label}`);
      setTimeout(hydrate, 700);
      setTimeout(hydrate, 1800);
    } catch (error) {
      logNode.innerHTML = `<b class="bad">${esc(label)} 失败</b> · ${esc(error.message || "")}`;
      toast(error.message || "下发失败");
    }
  }

  function stagePoint(event) {
    return liveUnitPoint(image.getBoundingClientRect(), image.naturalWidth, image.naturalHeight, event.clientX, event.clientY);
  }

  function drawGhost(start, end) {
    const wrap = $("#liveStage").getBoundingClientRect();
    const box = image.getBoundingClientRect();
    const toPage = (point) => ({ x: box.left + point.x * box.width, y: box.top + point.y * box.height });
    const a = toPage(start);
    const b = toPage(end);
    ghost.style.left = `${Math.min(a.x, b.x) - wrap.left}px`;
    ghost.style.top = `${Math.min(a.y, b.y) - wrap.top}px`;
    ghost.style.width = `${Math.abs(b.x - a.x)}px`;
    ghost.style.height = `${Math.abs(b.y - a.y)}px`;
    ghost.classList.remove("hidden");
  }

  function markDot(point) {
    const wrap = $("#liveStage").getBoundingClientRect();
    const box = image.getBoundingClientRect();
    dot.style.left = `${box.left + point.x * box.width - wrap.left - 7}px`;
    dot.style.top = `${box.top + point.y * box.height - wrap.top - 7}px`;
    dot.classList.remove("hidden");
  }

  function resetDrag() {
    dragging = false;
    dragStart = null;
    longFired = false;
    clearTimeout(longTimer);
    ghost.classList.add("hidden");
  }

  $("#liveForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    deviceId = Number(event.target.device_id.value) || 0;
    if (!deviceId) {
      toast("还没有设备");
      return;
    }
    writeInputState("liveDevice", deviceId);
    try {
      await api(`/api/admin/devices/${deviceId}/view`, { method: "POST", body: JSON.stringify({ minutes: 15 }) });
    } catch (error) {
      toast(error.message || "打开画面失败");
    }
    hydrate();
    if (timer) clearInterval(timer);
    timer = setInterval(hydrate, 500);
    tipNode.textContent = liveTipText;
    paintState();
    frozenLogged = false;
    frameKnown = false;
    frameWrittenMs = 0;
    startFrameWatch();
  });

  $("#liveForm").elements.device_id.addEventListener("change", (event) => {
    deviceId = Number(event.target.value) || 0;
    writeInputState("liveDevice", deviceId);
    paintState();
    hydrate();
    frozenLogged = false;
    frameKnown = false;
    frameWrittenMs = 0;
    if (timer) startFrameWatch();
  });

  $("#liveAlertFix").addEventListener("click", async () => {
    if (!deviceId) {
      toast("先选设备");
      return;
    }
    try {
      await api(`/api/admin/devices/${deviceId}/view`, { method: "POST", body: JSON.stringify({ minutes: 15 }) });
      frozenLogged = false;
      frameKnown = false;
      frameWrittenMs = 0;
      graceUntil = Date.now() + 8000;
      alertNode.className = "livealert";
      hydrate();
      if (timer) clearInterval(timer);
      timer = setInterval(hydrate, 500);
      startFrameWatch();
      toast("已重新请求画面，授权 15 分钟");
    } catch (error) {
      toast(error.message || "重新连接失败");
    }
  });

  $("#liveStop").addEventListener("click", async () => {
    if (timer) clearInterval(timer);
    timer = null;
    stopFrameWatch();
    if (!deviceId) return;
    try {
      await api(`/api/admin/devices/${deviceId}/view-stop`, { method: "POST", body: "{}" });
      toast("已停止，手机不再上传画面");
    } catch (error) {
      toast(error.message || "停止失败");
    }
  });

  $("#liveManual").addEventListener("click", async () => {
    if (!deviceId) return;
    try {
      await api(`/api/admin/devices/${deviceId}/manual`, { method: "POST", body: "{}" });
      await loadBasics();
      paintState();
      toast("已接管：自动队列暂停，这台手机现在听你的");
    } catch (error) {
      toast(error.message || "接管失败");
    }
  });

  $("#liveResume").addEventListener("click", async () => {
    if (!deviceId) return;
    try {
      await api(`/api/admin/devices/${deviceId}/resume`, { method: "POST", body: "{}" });
      await loadBasics();
      paintState();
      toast("已恢复自动");
    } catch (error) {
      toast(error.message || "恢复失败");
    }
  });

  root.querySelectorAll("[data-quick]").forEach((button) => {
    button.addEventListener("click", () => {
      const kind = button.dataset.quick;
      if (kind === "shot") {
        hydrate();
        return;
      }
      if (kind === "up") return sendAction({ action: "swipe", x1: 0.5, y1: 0.72, x2: 0.5, y2: 0.3 }, "上滑翻页");
      if (kind === "down") return sendAction({ action: "swipe", x1: 0.5, y1: 0.3, x2: 0.5, y2: 0.72 }, "下滑翻页");
      if (kind === "long") {
        if (!lastPoint) {
          toast("先在画面上点一个位置");
          return;
        }
        return sendAction({ action: "long_press", x: liveRound(lastPoint.x), y: liveRound(lastPoint.y), hold_ms: 600 }, `长按 ${livePointLabel(lastPoint)}`);
      }
      if (kind === "paste") {
        const text = window.prompt("要粘贴到输入框的文字（会先写进手机剪贴板，再由板子 Ctrl+V）");
        if (!text) return;
        return sendAction({ action: "paste", text }, "粘贴文字");
      }
    });
  });

  image.addEventListener("pointerdown", (event) => {
    if (!deviceId || (event.button && event.button !== 0)) return;
    const device = current();
    if (device && device.control_mode !== "manual") {
      toast("先点「接管」，不然自动队列会抢");
      return;
    }
    dragging = true;
    longFired = false;
    dragStart = stagePoint(event);
    if (image.setPointerCapture) image.setPointerCapture(event.pointerId);
    ghost.classList.add("hidden");
    clearTimeout(longTimer);
    longTimer = setTimeout(() => {
      if (!dragging || longFired || !dragStart) return;
      longFired = true;
      markDot(dragStart);
      sendAction({ action: "long_press", x: liveRound(dragStart.x), y: liveRound(dragStart.y), hold_ms: 700 }, `长按 ${livePointLabel(dragStart)}`);
    }, 700);
  });

  image.addEventListener("pointermove", (event) => {
    if (!dragging || longFired || !dragStart) return;
    const now = stagePoint(event);
    if (Math.hypot(now.x - dragStart.x, now.y - dragStart.y) < 0.02) return;
    clearTimeout(longTimer);
    drawGhost(dragStart, now);
  });

  image.addEventListener("pointerup", (event) => {
    if (!dragging || !dragStart) return;
    const start = dragStart;
    const wasLong = longFired;
    const end = stagePoint(event);
    resetDrag();
    if (wasLong) return;
    if (Math.hypot(end.x - start.x, end.y - start.y) >= 0.02) {
      sendAction(
        { action: "swipe", x1: liveRound(start.x), y1: liveRound(start.y), x2: liveRound(end.x), y2: liveRound(end.y) },
        `滑动 ${livePointLabel(start)}→${livePointLabel(end)}`
      );
      return;
    }
    lastPoint = start;
    markDot(start);
    sendAction({ action: "tap", x: liveRound(start.x), y: liveRound(start.y) }, `点按 ${livePointLabel(start)}`);
  });

  image.addEventListener("pointercancel", resetDrag);
  image.addEventListener("error", () => {
    tipNode.textContent = "还没有画面。点「开始看画面」让手机上传；手机需在线、微信在前台。";
    frameKnown = false;
    frameWrittenMs = 0;
    paintAlert();
  });

  paintState();
}

boot();
