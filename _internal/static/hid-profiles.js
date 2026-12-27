/* HID 手机 1-10 多人设：独立 hpr- 命名空间。 */
(function () {
  "use strict";
  if (window.__HID_PROFILES__) return;
  window.__HID_PROFILES__ = "1";

  var BASE = location.protocol + "//" + location.hostname + ":8788/profile-ext";
  var busy = false;

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function notify(message) {
    if (typeof window.toast === "function") window.toast(message);
    else console.info("[多人设]", message);
  }
  async function api(path, options) {
    var response = await fetch(BASE + path, Object.assign({
      credentials: "include", headers: { "Content-Type": "application/json" }
    }, options || {}));
    var text = await response.text();
    var data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { detail: text }; }
    if (!response.ok) throw new Error(data.detail || ("人设服务 HTTP " + response.status));
    return data;
  }
  function visible() {
    var page = document.getElementById("page-ai");
    return page && !page.classList.contains("hidden") && document.getElementById("aiForm");
  }
  function profileOptions(selected) {
    return '<option value="0"' + (Number(selected) === 0 ? " selected" : "") + '>默认人设 A（现有）</option>' +
      '<option value="2"' + (Number(selected) === 2 ? " selected" : "") + '>第二套人设 B</option>';
  }
  function deviceRow(device, readyB) {
    var selected = Number(device.profile_id);
    var status = !device.registered ? "已预留，等设备接入" : Number(device.actual_profile_id) === selected ? "已生效" : "待同步";
    var online = device.registered ? (device.phone_online ? "手机在线" : "手机离线") : "待接入";
    if (selected === 2 && !readyB) status += " · 保护性静默";
    return '<tr><td><b>' + esc(device.name) + '</b><div class="hpr-sub">' + esc(online) + '</div></td>' +
      '<td><select data-hpr-device="' + device.id + '">' + profileOptions(selected) + '</select></td>' +
      '<td><span class="hpr-chip ' + (device.registered ? "on" : "reserved") + '">' + esc(status) + '</span></td></tr>';
  }
  function render(root, data) {
    var a = data.profiles[0];
    var b = data.profiles[1];
    root.innerHTML = '<div class="hpr-head"><div><h2>手机 1–10 人设与知识库分配</h2>' +
      '<p>每台手机可独立选择人设、话术和知识库。5–10 号只是预留位，不会伪造设备或令牌。</p></div>' +
      '<button type="button" class="btn secondary small" data-hpr="reload">刷新</button></div>' +
      '<div class="hpr-summary"><div><b>默认 A</b><span>' + esc(a.persona_length) + ' / ' + esc(a.script_length) + ' / ' + esc(a.knowledge_length) + ' 字</span><small>人设指纹 ' + esc(a.persona_md5) + ' · 沿用现有配置</small></div>' +
      '<div><b>第二套 B</b><span class="' + (b.ready ? "hpr-ready" : "hpr-wait") + '">' + (b.ready ? "资料完整，已启用真实 AI" : "待填写 · 保护性静默") + '</span><small>' + esc(b.persona_length) + ' / ' + esc(b.script_length) + ' / ' + esc(b.knowledge_length) + ' 字</small></div></div>' +
      '<div class="hpr-warning">B 的人设、话术、知识库未全部填好前，绑定 B 的手机不会自动回复，也不会错用 A。不要在上方官方表单重复填写 B。</div>' +
      '<div class="hpr-grid"><section><h3>第二套人设资料（可分批保存草稿）</h3>' +
      '<label>业务线名称<input data-hpr-field="name" maxlength="80" value="' + esc(b.name) + '"></label>' +
      '<label>人设<textarea data-hpr-field="persona" placeholder="以后填写：身份、语气、表达习惯、不能承诺的事项"></textarea></label>' +
      '<label>话术<textarea data-hpr-field="script" placeholder="以后填写：各场景的标准回复和兜底话术"></textarea></label>' +
      '<label>知识库<textarea data-hpr-field="knowledge" placeholder="以后填写：允许引用的事实、业务资料、关键词与笔记标题"></textarea></label>' +
      '<div class="hpr-actions"><button type="button" class="btn" data-hpr="save-profile">保存第二套资料</button><span>' + (b.ready ? "当前使用真实 AI" : "当前 mock 静默保护") + '</span></div></section>' +
      '<section><h3>手机绑定</h3><div class="hpr-tablebox"><table><thead><tr><th>手机</th><th>选择人设</th><th>状态</th></tr></thead><tbody>' +
      data.devices.map(function (device) { return deviceRow(device, b.ready); }).join("") +
      '</tbody></table></div><div class="hpr-actions"><button type="button" class="btn" data-hpr="save-bindings">保存手机绑定</button><span>默认：1–7 选 A，8–10 选 B</span></div></section></div>' +
      '<p class="hpr-foot">保存只改配置，不发送消息。已注册手机会立即同步；未注册手机保存为预留绑定。切换正在进行的会话前，建议先人工接管并核对上下文。</p>';
    root.querySelector('[data-hpr-field="persona"]').value = b.persona || "";
    root.querySelector('[data-hpr-field="script"]').value = b.script || "";
    root.querySelector('[data-hpr-field="knowledge"]').value = b.knowledge || "";
  }
  async function load() {
    var root = document.querySelector('[data-hpr="root"]');
    if (!root) return;
    try {
      var data = await api("/state");
      if (root.isConnected && visible()) render(root, data);
    } catch (error) {
      root.innerHTML = '<div class="hpr-error">多人设配置读取失败：' + esc(error.message) + '</div>';
    }
  }
  function ensure() {
    if (!visible() || document.querySelector('[data-hpr="root"]')) return;
    var form = document.getElementById("aiForm");
    var root = document.createElement("section");
    root.className = "panel hpr-panel";
    root.setAttribute("data-hpr", "root");
    root.innerHTML = '<div class="hpr-loading">正在读取手机 1–10 人设绑定...</div>';
    form.before(root);
    load();
  }
  async function run(action) {
    if (busy) return;
    var root = document.querySelector('[data-hpr="root"]');
    if (!root) return;
    busy = true;
    root.querySelectorAll("button,select,input,textarea").forEach(function (el) { el.disabled = true; });
    try {
      if (action === "save-profile") {
        var payload = {};
        ["name", "persona", "script", "knowledge"].forEach(function (key) {
          payload[key] = root.querySelector('[data-hpr-field="' + key + '"]').value;
        });
        await api("/profiles/2", { method: "PUT", body: JSON.stringify(payload) });
        notify("第二套资料已保存；未填完整时仍保持静默保护");
      } else if (action === "save-bindings") {
        var bindings = {};
        root.querySelectorAll("[data-hpr-device]").forEach(function (select) {
          bindings[select.dataset.hprDevice] = Number(select.value);
        });
        await api("/bindings", { method: "PUT", body: JSON.stringify({ bindings: bindings }) });
        notify("手机 1–10 人设绑定已保存，未发送任何消息");
      }
      await load();
    } catch (error) {
      notify(error.message);
      await load();
    } finally {
      busy = false;
      var current = document.querySelector('[data-hpr="root"]');
      if (current) current.querySelectorAll("button,select,input,textarea").forEach(function (el) { el.disabled = false; });
    }
  }
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-hpr]");
    if (!button || !visible()) return;
    var action = button.dataset.hpr;
    if (action === "reload") load();
    if (action === "save-profile" || action === "save-bindings") run(action);
  });
  new MutationObserver(ensure).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  ensure();
})();
