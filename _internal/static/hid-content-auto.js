/* HID 内容发布模式 A：独立三级导航、备稿箱、内容组和定时试运行。 */
(function () {
  "use strict";
  if (window.__HID_CONTENT_AUTO__) return;
  window.__HID_CONTENT_AUTO__ = "1";

  var HOST = location.protocol + "//" + location.hostname + ":8788";
  var AUTO = HOST + "/content-auto";
  var PACK = HOST + "/pack-ext";
  var active = false, canQueue=false, allowedPhones=[];
  function gateSchedule(){
    if(!custom||section!=="schedule")return;
    const get=s=>custom.querySelector(s);
    const v=get('[data-ca-run-version]'), phones=selected(get('[data-ca-run-devices]'));
    const why=!canQueue?'全局暂停或状态未同步，不能提交任务':!versions.length?'请先确认稿件版本':'';
    const run=get('[data-ca-run-now]'),live=get('[data-ca-live-now]');
    let note=get('[data-f7-gate]');
    if(!note){note=document.createElement('p');note.dataset.f7Gate='';note.className='ca-warning';custom.prepend(note)}
    note.textContent=why||(run&&(!v?.value||!phones.length)?'请先选择版本和已启用的手机':'');
    note.hidden=!note.textContent;
    if(run)run.disabled=!!why||!v?.value||!phones.length||phones.some(n=>!allowedPhones.includes(n));
    if(live)live.disabled=!!why||!get('[data-ca-live-version]')?.value||!allowedPhones.includes(Number(get('[data-ca-single]')?.value));
    custom.querySelectorAll('[data-ca-sched-now],[data-ca-sched-toggle]').forEach(el=>{
      if(el.dataset.enabled==='1'){el.disabled=false;return}
      const item=schedules.find(s=>s.schedule_id===(el.dataset.caSchedNow||el.dataset.caSchedToggle));
      const group=groups.find(g=>g.group_id===item?.group_id);
      el.disabled=!!why||!group?.items?.length||!item?.device_ids?.length||item.device_ids.some(n=>!allowedPhones.includes(n))
    })
  }
  async function getGate(){
    const status=await api(HOST,'/ops-ext/overview').catch(()=>null);
    canQueue=status?.ops?.manual===false;
    allowedPhones=(status?.devices||[]).filter(d=>d.enabled).map(d=>d.id);
  }
  var section = "drafts";
  var third = "pending";
  var topButton = null;
  var bar = null;
  var custom = null;
  var internalJump = false;
  var packages = [];
  var versions = [];
  var groups = [];
  var schedules = [];
  var runs = [];
  var editor = { group_id: "", name: "", platform: "xhs", version_ids: [] };
  var liveToken = "";

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function notify(message) { if (typeof window.toast === "function") window.toast(message); else console.info("[内容发布]", message); }
  async function api(base, path, options) {
    var response = await fetch(base + path, Object.assign({ credentials: "include", headers: { "Content-Type": "application/json" } }, options || {}));
    var text = await response.text(); var data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { detail: text }; }
    if (!response.ok) throw new Error(data.detail || ("内容发布服务 HTTP " + response.status));
    return data;
  }
  function platformName(value) { return value === "xhs" ? "小红书" : "抖音"; }
  function stateName(value) {
    return { prepared:"已准备 · 未提交", queued: "待执行", submitted: "已进入状态机", simulated: "试运行完成", verified: "真实发布已核验", failed: "失败", unknown: "结果不明", review: "需人工复核", cancelled: "已取消", skipped: "已跳过" }[value] || value;
  }
  function short(value) { return String(value || "").replace("T", " ").replace(/([+-]\d\d:\d\d)$/, ""); }
  function selected(select) { return Array.from(select ? select.selectedOptions : []).map(function (x) { return Number(x.value); }).filter(Boolean); }
  function deviceOptions() { return allowedPhones.map(n=>'<option value="'+n+'">手机'+n+'</option>').join(''); }
  function versionOptions(platform) {
    return versions.filter(function (x) { return !platform || x.platform === platform; }).map(function (x) {
      return '<option value="' + x.version_id + '">' + esc(platformName(x.platform) + " · " + x.title + " · 第" + x.version_no + "版") + '</option>';
    }).join("");
  }
  function groupOptions(platform) {
    return groups.filter(function (x) { return !platform || x.platform === platform; }).map(function (x) {
      return '<option value="' + x.group_id + '">' + esc(x.name + "（" + x.item_count + "篇）") + '</option>';
    }).join("");
  }
  function finalText(snapshot) {
    var tags = snapshot.hashtags || [];
    return (snapshot.body || "") + (tags.length ? "\n" + tags.map(function (x) { return "#" + String(x).replace(/^#+/, ""); }).join(" ") : "");
  }
  function newLiveToken() {
    liveToken = window.crypto && crypto.randomUUID ? crypto.randomUUID() : "live-" + Date.now() + "-" + Math.random().toString(16).slice(2);
  }

  function ensure() {
    var dock = document.querySelector(".mode-dock");
    var stage = document.querySelector(".pages-stage");
    if (!dock || !stage) return;
    if (!topButton) {
      topButton = document.createElement("button");
      topButton.type = "button"; topButton.className = "mode-btn ca-top"; topButton.dataset.caTop = "1";
      topButton.innerHTML = '<span class="dot-inline studio"></span><span>内容工厂</span>';
      var studio = dock.querySelector('[data-ext-page="studio"]');
      dock.insertBefore(topButton, studio || dock.children[2] || null);
      dock.querySelectorAll('[data-ext-page="studio"],[data-ext-page="douyin"],[data-ext-page="xhs"]').forEach(function (x) { x.classList.add("ca-original-top"); });
    }
    if (!bar) {
      bar = document.createElement("div"); bar.id = "contentAutoBar"; bar.className = "ca-bar hidden";
      stage.parentNode.insertBefore(bar, stage);
    }
    if (!custom) {
      custom = document.createElement("section"); custom.id = "page-content-auto"; custom.className = "hidden ca-custom";
      stage.appendChild(custom);
    }
  }

  var secondTabs = [
    ["factory", "内容工厂"], ["drafts", "备稿箱"], ["schedule", "定时发布"],
    ["records", "发布记录"], ["platforms", "平台操作"], ["materials", "素材库"]
  ];
  var thirdTabs = {
    factory: [["pack", "发布包"], ["create", "素材创作"], ["jobs", "制作记录"]],
    drafts: [["pending", "待确认"], ["confirmed", "已确认版本"], ["groups", "内容组"]],
    schedule: [["immediate", "立即试运行"], ["plans", "每日计划"], ["queue", "执行队列"]],
    records: [["all", "全部记录"], ["attention", "异常待处理"]],
    platforms: [["xhs", "小红书"], ["douyin", "抖音"], ["queue", "任务队列"]],
    devices: [["devices", "设备管理"]], materials: [["library", "素材库"]]
  };

  function markActive() {
    ensure(); active = true; document.body.classList.add("ca-mode");
    document.querySelectorAll(".mode-btn").forEach(function (x) { x.classList.remove("active"); });
    topButton.classList.add("active"); bar.classList.remove("hidden");
    document.querySelector(".subbar-wrap") && document.querySelector(".subbar-wrap").classList.add("ca-subbar-hidden");
    renderBar();
  }
  function deactivate() {
    releaseTools();
    window.HIDPipeline?.leave();
    if (!active) return;
    active = false; document.body.classList.remove("ca-mode");
    topButton && topButton.classList.remove("active"); bar && bar.classList.add("hidden");
    custom && custom.classList.add("hidden");
    var sub = document.querySelector(".subbar-wrap"); sub && sub.classList.remove("ca-subbar-hidden");
  }
  function renderBar() {
    if (!bar) return;
    bar.innerHTML = '<div class="ca-flow"><button type="button" class="btn small secondary" data-ca-top>← 返回流水线</button><span>做内容 → 确认备稿 → 设置时间 → 查看结果</span><i>模式 A · 到点不调用 AI</i></div>' +
      '<div class="ca-second">' + secondTabs.map(function (x) { return '<button type="button" data-ca-second="' + x[0] + '" class="' + (section === x[0] ? "active" : "") + '">' + x[1] + '</button>'; }).join("") + '</div>' +
      '<div class="ca-third">' + (thirdTabs[section] || []).map(function (x) { return '<button type="button" data-ca-third="' + x[0] + '" class="' + (third === x[0] ? "active" : "") + '">' + x[1] + '</button>'; }).join("") + '</div>';
  }
  function hideSections() {
    document.querySelectorAll(".pages-stage > section").forEach(function (x) { x.classList.add("hidden"); });
  }
  function setTitle(title, subtitle) {
    var a = document.getElementById("pageTitle"); var b = document.getElementById("pageSubtitle");
    if (a) a.textContent = title; if (b) b.textContent = subtitle;
  }
  function showCustom(next) {
    markActive(); hideSections(); custom.classList.remove("hidden");
    setTitle(next === "drafts" ? "备稿箱" : next === "schedule" ? "定时发布" : "发布记录", "只使用人工确认版本；试运行不推手机、不点击发布");
    renderCustom();
  }
  function showOriginal(page, anchor) {
    internalJump = true;
    var button;
    if (["studio", "douyin", "xhs"].includes(page)) button = document.querySelector('.mode-btn[data-ext-page="' + page + '"]');
    else button = document.querySelector('nav button[data-page="' + page + '"]');
    if (button) button.click();
    internalJump = false; markActive(); hideSections();
    var target = document.getElementById("page-" + page);
    if (target) target.classList.remove("hidden");
    custom.classList.add("hidden");
    setTitle(page === "studio" ? "内容工厂" : page === "xhs" ? "小红书平台操作" : page === "douyin" ? "抖音平台操作" : page === "materials" ? "素材库" : page === "devices" ? "设备管理" : "任务队列", "保留现有功能，内容发布三级菜单统一入口");
    if (anchor) setTimeout(function () { var node = toolWindow?.querySelector(anchor); if(node){var scroller=toolWindow.querySelector(".lf-util-body");scroller.scrollTop+=node.getBoundingClientRect().top-scroller.getBoundingClientRect().top-12;} }, 250);
  }
  var toolWindow=null, parked=[];
  function releaseTools() {
    if(!toolWindow)return;
    parked.forEach(function(pair){pair[0].replaceWith(pair[1])});
    parked=[];
    toolWindow.close();
    toolWindow.remove();
    toolWindow=null;
    document.getElementById("hid-line")?.classList.add("hidden");
    document.body.classList.remove("line-active");
  }
  function showTools(){
    var target=document.querySelector(".pages-stage > section:not(.hidden)");
    if(!target||target.id==="hid-line")return;
    var title=(thirdTabs[section]||[]).find(function(item){return item[0]===third});
    var wrap=document.createElement("dialog");
    wrap.id="lf-utility";wrap.setAttribute("aria-label",title?.[1]||"内容工具");
    wrap.innerHTML='<div class="lf-util-head"><strong>'+esc(title?.[1]||"内容工具")+'</strong><button type="button" data-ca-top autofocus>返回流程图　×</button></div><div class="lf-util-body"></div>';
    document.body.append(wrap);
    toolWindow=wrap;
    function park(el,where){
      if(!el)return;
      var placeholder=document.createComment('factory tool');
      el.before(placeholder);parked.push([placeholder,el]);where.append(el);
    }
    park(bar,wrap.querySelector(".lf-util-head"));
    park(target,wrap.querySelector(".lf-util-body"));
    park(document.getElementById("toast"),wrap);
    document.body.classList.add("line-active");
    document.getElementById("hid-line")?.classList.remove("hidden");
    wrap.addEventListener("cancel",function(event){
      event.preventDefault();
      var sub=wrap.querySelector('.hm-modal:not([hidden]),.hp-modal:not([hidden])');
      if(sub){sub.hidden=true;return}
      line();
    });
    wrap.addEventListener("keydown",function(event){
      if(event.key==="Escape"||event.ctrlKey&&event.key.toLowerCase()==="k")event.stopPropagation();
    });
    wrap.showModal();
  }
  function line() {
    releaseTools();
    markActive(); hideSections(); bar.classList.add("hidden");
    setTitle("内容工厂", "从素材到发布核验");
    section="pipeline";third="";
    window.HIDPipeline.mount(custom.parentNode,go);
  }
  function go(next, sub) {
    if (next==="factory" && !sub && window.HIDPipeline) return line();
    releaseTools();
    window.HIDPipeline?.leave();
    section = next; third = sub || (thirdTabs[next] && thirdTabs[next][0][0]);
    if (next === "factory") showOriginal("studio", third === "pack" ? '[data-hcu="root"]' : third === "create" ? ".hcu-create-grid" : '[data-hp="studio-panel"]');
    else if (next === "platforms") showOriginal(third === "queue" ? "queue" : third, "");
    else if (next === "devices") showOriginal("devices","");
    else if (next === "materials") showOriginal("materials", "");
    else showCustom(next);
    showTools();
  }

  async function refresh() {
    var results = await Promise.all([
      api(PACK, "/packages?limit=100"), api(AUTO, "/versions?limit=200"), api(AUTO, "/groups"),
      api(AUTO, "/schedules"), api(AUTO, "/runs?limit=200"), getGate()
    ]);
    packages = (results[0].items || []).filter(x=>!x.qa_only); versions = results[1].items || []; groups = results[2].items || [];
    schedules = results[3].items || []; runs = results[4].items || [];
  }
  async function renderCustom() {
    if (!custom || custom.classList.contains("hidden") || section==="pipeline") return;
    custom.innerHTML = '<div class="panel ca-loading">正在读取备稿与排程…</div>';
    try { await refresh(); } catch (error) { custom.innerHTML = '<div class="panel error">' + esc(error.message) + '</div>'; return; }
    if(section==="pipeline")return;
    if (section === "drafts") renderDrafts(); else if (section === "schedule") {renderSchedule();gateSchedule()} else renderRecords();
  }
  function packageCard(item) {
    var tags = item.hashtags || [];
    return '<article class="ca-card"><div class="ca-card-head"><div><b>' + esc(item.title || item.topic || "未命名") + '</b><span>' + platformName(item.platform) + ' · #' + esc(item.package_id.slice(0, 8)) + '</span></div><i class="' + (item.confirmed ? "ok" : "warn") + '">' + (item.confirmed ? "已勾选核对" : "待确认") + '</i></div>' +
      '<pre>' + esc((item.body || "") + (tags.length ? "\n" + tags.map(function (x) { return "#" + x; }).join(" ") : "")) + '</pre>' +
      '<div class="ca-card-foot"><span>图片 ' + (item.material_ids || []).length + ' · 标记 ' + (item.image_tags || []).length + '</span><button type="button" class="btn small secondary" data-ca-edit-package="' + item.package_id + '">打开编辑与确认</button></div></article>';
  }
  function versionCard(item, actions) {
    return '<article class="ca-card"><div class="ca-card-head"><div><b>' + esc(item.title) + '</b><span>' + platformName(item.platform) + ' · 第' + item.version_no + '版 · ' + esc(short(item.confirmed_at)) + '</span></div><i class="ok">版本已冻结</i></div>' +
      '<pre>' + esc(finalText(item.snapshot)) + '</pre><div class="ca-card-foot"><span>图片 ' + (item.snapshot.material_ids || []).length + ' · 标记 ' + (item.snapshot.image_tags || []).length + '</span><span>' + (actions || "") + '</span></div></article>';
  }
  function renderDrafts() {
    if (third === "pending") {
      var pending = packages.filter(function (x) { return !x.confirmed; });
      custom.innerHTML = '<div class="panel ca-panel"><div class="ca-head"><div><h2>待确认发布包</h2><p>在内容工厂核对标题、正文、话题和小红书标记，勾选核对并保存后才冻结版本。</p></div><b>' + pending.length + ' 篇待确认</b></div><div class="ca-list">' + (pending.map(packageCard).join("") || '<div class="ca-empty">没有待确认发布包。</div>') + '</div></div>';
    } else if (third === "confirmed") {
      custom.innerHTML = '<div class="panel ca-panel"><div class="ca-head"><div><h2>已确认版本</h2><p>每次内容变化都会生成新版本；定时任务只绑定这里冻结的内容。</p></div><b>' + versions.length + ' 个版本</b></div><div class="ca-list">' + (versions.map(function (x) { return versionCard(x, ""); }).join("") || '<div class="ca-empty">还没有确认版本，请先到内容工厂保存并勾选人工核对。</div>') + '</div></div>';
    } else renderGroups();
  }
  function renderGroups() {
    if (editor.group_id && !groups.some(function (x) { return x.group_id === editor.group_id; })) editor = { group_id: "", name: "", platform: "xhs", version_ids: [] };
    var available = versions.filter(function (x) { return x.platform === editor.platform && !editor.version_ids.includes(x.version_id); });
    custom.innerHTML = '<div class="panel ca-panel"><div class="ca-head"><div><h2>内容组与取稿顺序</h2><p>每次定时执行取下一篇；默认不重复，缺稿跳过，不临时生成。</p></div><button type="button" class="btn small secondary" data-ca-new-group>新建内容组</button></div>' +
      '<div class="ca-group-layout"><section><label>编辑已有内容组<select data-ca-group-select><option value="">新建内容组</option>' + groups.map(function (x) { return '<option value="' + x.group_id + '"' + (editor.group_id === x.group_id ? " selected" : "") + '>' + esc(x.name) + '</option>'; }).join("") + '</select></label>' +
      '<div class="ca-form-grid"><label>内容组名称<input data-ca-group-name value="' + esc(editor.name) + '" placeholder="例如：小红书每日内容"></label><label>平台<select data-ca-group-platform><option value="xhs"' + (editor.platform === "xhs" ? " selected" : "") + '>小红书</option><option value="douyin"' + (editor.platform === "douyin" ? " selected" : "") + '>抖音</option></select></label></div>' +
      '<label>添加确认稿<select data-ca-group-version>' + (available.map(function (x) { return '<option value="' + x.version_id + '">' + esc(x.title + " · 第" + x.version_no + "版") + '</option>'; }).join("") || '<option value="">没有可添加的同平台稿件</option>') + '</select></label><div class="actions"><button type="button" class="btn secondary" data-ca-group-add>加入末尾</button><button type="button" class="btn" data-ca-group-save>保存内容组</button></div></section>' +
      '<section><h3>当前顺序（' + editor.version_ids.length + '篇）</h3><div class="ca-order">' + (editor.version_ids.map(function (id, index) { var v = versions.find(function (x) { return x.version_id === id; }); if (!v) return ""; return '<div class="ca-order-row"><b>' + (index + 1) + '. ' + esc(v.title) + '</b><span><button type="button" data-ca-group-up="' + index + '">上移</button><button type="button" data-ca-group-down="' + index + '">下移</button><button type="button" data-ca-group-remove="' + index + '">移除</button></span></div>'; }).join("") || '<div class="ca-empty">从左侧添加已确认稿件。</div>') + '</div></section></div></div>';
  }
  function renderSchedule() {
    if (third === "immediate") {
      newLiveToken();
      custom.innerHTML = '<div class="panel ca-panel"><div class="ca-head"><div><h2>一键发布 · 安全试运行</h2><p>直接选择冻结版本，不走内容组；试运行不推手机、不点击发布。</p></div><b class="ca-safe">试运行</b></div>' +
        '<div class="ca-form-grid"><label>确认版本<select data-ca-run-version>' + versionOptions("") + '</select></label><label>手机（可多选）<select data-ca-run-devices multiple size="4">' + deviceOptions() + '</select></label><label>多机间隔（分钟）<input data-ca-run-stagger type="number" min="0" max="1440" value="0"></label></div>' +
        '<div class="actions"><button type="button" class="btn" data-ca-run-now>立即试运行</button></div></div>' +
        '<div class="panel ca-panel ca-live-panel"><div class="ca-head"><div><h2>小红书 / 抖音 · 单图或视频私密验收</h2><p>请先在手机打开本人主页。单机人工接管，平台总闸与版本对应，手机和板子在线。一张图片或一条抖音竖版 MP4，首评留空。小红书支持两个不同的普通文字标记。</p></div><b class="warn">仅自己可见</b></div>' +
        '<div class="ca-form-grid"><label>确认版本<select data-ca-live-version>' + versionOptions("") + '</select></label><label>验收设备<select data-ca-single><option value="1">1 号手机</option><option value="2">2 号手机</option></select></label><label>操作<select data-ca-intent><option value="prepare">仅准备，不提交</option><option value="submit">提交一次私密作品</option></select></label><label>本人主页显示名<input data-ca-live-author maxlength="40" placeholder="填写平台账号显示名"></label><label>确认语<input data-ca-live-ack placeholder="确认仅准备 / 确认仅自己可见发布" autocomplete="off"></label></div>' +
        '<div class="ca-warning">准备时输入“确认仅准备”，会操作手机但不提交。私密提交需输入“确认仅自己可见发布”。正文粘贴后请收起键盘。若未自动打开新作，请及时进入作品详情，核验失败不重发。</div>' +
        '<div class="actions"><button type="button" class="btn danger" data-ca-live-now>核对本次操作</button></div></div>' + runTable(runs.slice(0, 12));
    } else if (third === "plans") {
      custom.innerHTML = '<div class="panel ca-panel"><div class="ca-head"><div><h2>每日定时计划</h2><p>支持每天固定时刻，或时间窗口内每天N次。保存不会启用，启用后也只试运行。</p></div><b class="ca-safe">真实循环未开放</b></div>' +
        '<div class="ca-form-grid four"><label>计划名称<input data-ca-sched-name value="小红书每日发布"></label><label>内容组<select data-ca-sched-group>' + groupOptions("") + '</select></label><label>手机（可多选）<select data-ca-sched-devices multiple size="4">' + deviceOptions() + '</select></label><label>多机间隔（分钟）<input data-ca-sched-stagger type="number" min="0" max="1440" value="5"></label>' +
        '<label>重复方式<select data-ca-sched-mode><option value="fixed">每天固定时刻</option><option value="window">窗口内每天N次</option></select></label><label data-ca-fixed>固定时刻（逗号分隔）<input data-ca-sched-times value="10:00,15:00,20:00"></label><label data-ca-window hidden>窗口开始<input data-ca-window-start type="time" value="09:00"></label><label data-ca-window hidden>窗口结束<input data-ca-window-end type="time" value="21:00"></label><label data-ca-window hidden>每天次数<input data-ca-per-day type="number" min="1" max="12" value="3"></label>' +
        '<label>开始日期（可空）<input data-ca-start-date type="date"></label><label>结束日期（可空）<input data-ca-end-date type="date"></label></div><div class="actions"><button type="button" class="btn" data-ca-sched-create>只保存计划</button></div></div>' +
        '<div class="ca-list">' + (schedules.map(scheduleCard).join("") || '<div class="ca-empty">还没有每日计划。</div>') + '</div>';
      syncScheduleMode();
    } else custom.innerHTML = runTable(runs);
  }
  function scheduleCard(item) {
    var when = item.mode === "fixed" ? item.fixed_times.join(" / ") : item.window_start + "～" + item.window_end + " · 每天" + item.times_per_day + "次";
    var group = groups.find(function (x) { return x.group_id === item.group_id; });
    return '<article class="ca-card"><div class="ca-card-head"><div><b>' + esc(item.name) + '</b><span>' + esc(group ? group.name : "内容组不存在") + ' · ' + esc(when) + '</span></div><i class="' + (item.enabled ? "ok" : "warn") + '">' + (item.enabled ? "试运行已启用" : "已停用") + '</i></div>' +
      '<p>手机 ' + item.device_ids.join("、") + ' · 间隔 ' + item.stagger_min + ' 分钟 · 已取稿 ' + item.cursor + ' 次</p><p>下次：' + esc(short(item.next_run_at) || "未安排") + (item.last_result ? ' · 上次：' + esc(item.last_result) : "") + '</p>' +
      '<div class="actions"><button type="button" class="btn small secondary" data-ca-sched-now="' + item.schedule_id + '">立即取下一篇试运行</button><button type="button" class="btn small ' + (item.enabled ? "danger" : "") + '" data-ca-sched-toggle="' + item.schedule_id + '" data-enabled="' + (item.enabled ? "1" : "0") + '">' + (item.enabled ? "停用" : "启用试运行") + '</button></div></article>';
  }
  function renderRecords() {
    var items = third === "attention" ? runs.filter(function (x) { return ["failed", "unknown", "review"].includes(x.state); }) : runs;
    custom.innerHTML = runTable(items);
  }
  function runTable(items) {
    return '<div class="panel ca-panel"><div class="ca-head"><div><h2>执行队列与完整回执</h2><p>试运行不会发布。补核验单列原回执编号，结果不明时禁止重发。</p></div><button type="button" class="btn small secondary" data-ca-refresh>刷新</button></div>' +
      '<div class="tablebox"><table><thead><tr><th>内容 / 平台</th><th>手机</th><th>计划与执行时间</th><th>状态</th><th>说明</th></tr></thead><tbody>' + (items.map(function (x) { return '<tr><td><b>' + esc(x.title || "确认稿") + '</b><br><span class="muted">' + platformName(x.platform) + '</span></td><td>手机' + x.device_id + '</td><td>' + esc(short(x.run_at)) + '</td><td><span class="ca-state ' + esc(x.state) + '">' + esc(x.supplement?'私密已补核验':stateName(x.state)) + '</span></td><td>' + esc(x.supplement?.note || x.error || x.note) + '</td></tr>'; }).join("") || '<tr><td colspan="5" class="ca-empty">暂无执行记录。</td></tr>') + '</tbody></table></div></div>';
  }
  function syncScheduleMode() {
    var mode = custom.querySelector('[data-ca-sched-mode]'); if (!mode) return;
    custom.querySelectorAll('[data-ca-fixed]').forEach(function (x) { x.hidden = mode.value !== "fixed"; });
    custom.querySelectorAll('[data-ca-window]').forEach(function (x) { x.hidden = mode.value !== "window"; });
  }
  function schedulePayload() {
    return {
      name: custom.querySelector('[data-ca-sched-name]').value.trim(), group_id: custom.querySelector('[data-ca-sched-group]').value,
      device_ids: selected(custom.querySelector('[data-ca-sched-devices]')), mode: custom.querySelector('[data-ca-sched-mode]').value,
      fixed_times: custom.querySelector('[data-ca-sched-times]').value.split(/[,，\n]/).map(function (x) { return x.trim(); }).filter(Boolean),
      window_start: custom.querySelector('[data-ca-window-start]').value, window_end: custom.querySelector('[data-ca-window-end]').value,
      times_per_day: Number(custom.querySelector('[data-ca-per-day]').value || 1), stagger_min: Number(custom.querySelector('[data-ca-sched-stagger]').value || 0),
      start_date: custom.querySelector('[data-ca-start-date]').value, end_date: custom.querySelector('[data-ca-end-date]').value, dry_run: true
    };
  }

  document.addEventListener("click", async function (event) {
    var target = event.target;
    if (target.closest('[data-ca-top]')) { go("factory"); return; }
    if (!internalJump && target.closest('.mode-btn[data-group],.mode-btn[data-hm-top]')) { deactivate(); return; }
    var second = target.closest('[data-ca-second]'); if (second) { go(second.dataset.caSecond); return; }
    var thirdButton = target.closest('[data-ca-third]'); if (thirdButton) { go(section, thirdButton.dataset.caThird); return; }
    if (!active) return;
    try {
      const submitControl=target.closest('[data-ca-run-now],[data-ca-live-now],[data-ca-sched-now],[data-ca-sched-toggle][data-enabled="0"]');
      if(submitControl){
        await getGate();gateSchedule();
        if(submitControl.disabled||!submitControl.isConnected)return
      }
      if (target.closest('[data-ca-refresh]')) { await renderCustom(); return; }
      var edit = target.closest('[data-ca-edit-package]');
      if (edit) {
        go("factory", "pack");
        setTimeout(async function () { if (window.HIDContentPackOpen) await window.HIDContentPackOpen(edit.dataset.caEditPackage); }, 500); return;
      }
      if (target.closest('[data-ca-new-group]')) { editor = { group_id: "", name: "", platform: "xhs", version_ids: [] }; renderGroups(); return; }
      if (target.closest('[data-ca-group-add]')) {
        var add = custom.querySelector('[data-ca-group-version]').value;
        if (add && !editor.version_ids.includes(add)) editor.version_ids.push(add);
        editor.name = custom.querySelector('[data-ca-group-name]').value; renderGroups(); return;
      }
      var up = target.closest('[data-ca-group-up]'); var down = target.closest('[data-ca-group-down]'); var remove = target.closest('[data-ca-group-remove]');
      if (up || down || remove) {
        var index = Number((up || down || remove).dataset.caGroupUp || (up || down || remove).dataset.caGroupDown || (up || down || remove).dataset.caGroupRemove);
        if (remove) editor.version_ids.splice(index, 1);
        else { var next = up ? index - 1 : index + 1; if (next >= 0 && next < editor.version_ids.length) { var temp = editor.version_ids[index]; editor.version_ids[index] = editor.version_ids[next]; editor.version_ids[next] = temp; } }
        renderGroups(); return;
      }
      if (target.closest('[data-ca-group-save]')) {
        if (!editor.name.trim()) throw new Error("请填写内容组名称");
        var body = { name: editor.name.trim(), platform: editor.platform, version_ids: editor.version_ids };
        var saved = await api(AUTO, editor.group_id ? "/groups/" + editor.group_id : "/groups", { method: editor.group_id ? "PUT" : "POST", body: JSON.stringify(body) });
        editor.group_id = saved.group.group_id; notify("内容组已保存"); await renderCustom(); return;
      }
      if (target.closest('[data-ca-run-now]')) {
        if (!window.confirm("只试运行选中的确认稿，不操作手机。确认创建？")) return;
        await api(AUTO, "/runs/one-click", { method: "POST", body: JSON.stringify({ version_id: custom.querySelector('[data-ca-run-version]').value, device_ids: selected(custom.querySelector('[data-ca-run-devices]')), stagger_min: Number(custom.querySelector('[data-ca-run-stagger]').value || 0), dry_run: true, request_key: crypto.randomUUID() }) });
        notify("已创建一键试运行"); setTimeout(renderCustom, 800); return;
      }
      var liveButton = target.closest('[data-ca-live-now]');
      if (liveButton) {
        var liveVersion = custom.querySelector('[data-ca-live-version]').value;
        var liveAuthor = custom.querySelector('[data-ca-live-author]').value.trim();
        var liveAck = custom.querySelector('[data-ca-live-ack]').value.trim();
        var selectedVersion = versions.find(function (x) { return x.version_id === liveVersion; });
        if (!selectedVersion) throw new Error("请选择确认版本");
        var phone=Number(custom.querySelector('[data-ca-single]').value);
        var preparing=custom.querySelector('[data-ca-intent]').value==="prepare";
        var expected=preparing?"确认仅准备":"确认仅自己可见发布";
        if(liveAck!==expected)throw new Error("请完整输入“"+expected+"”");
        if(!preparing)await window.HIDFactoryDrafts.verify(liveVersion,phone);
        if(!window.confirm(phone+" 号机 · "+platformName(selectedVersion.platform)+" · "+liveAuthor+"\n《"+selectedVersion.title+"》\n"+selectedVersion.snapshot.final_text+"\n图片编号 "+selectedVersion.snapshot.material_ids.join(",")+"\n"+(preparing?"仅准备，会写入相册和编辑框，不提交。":"将实际发布一次，仅自己可见，未核验不会重发。")+"\n确认继续？"))return;
        liveButton.disabled = true;
        try {
          await api(AUTO, "/runs/one-click", { method: "POST", body: JSON.stringify({
            version_id: liveVersion, device_ids: [phone], prepare_only:preparing, stagger_min: 0, dry_run: false,
            author: liveAuthor, visibility: "private", test_ack: liveAck, request_key: liveToken
          }) });
          notify(preparing?"已请求仅准备，请在记录中查看结果":"已提交私密验收请求，请查看发布记录");
          newLiveToken(); setTimeout(renderCustom, 800);
        } finally { if (liveButton.isConnected) liveButton.disabled = false; }
        return;
      }
      if (target.closest('[data-ca-sched-create]')) {
        await api(AUTO, "/schedules", { method: "POST", body: JSON.stringify(schedulePayload()) }); notify("计划已保存，尚未启用"); await renderCustom(); return;
      }
      var toggle = target.closest('[data-ca-sched-toggle]');
      if (toggle) {
        var enabling = toggle.dataset.enabled !== "1";
        if (!window.confirm(enabling ? "启用后会按设定时间自动创建试运行，不操作手机。确认？" : "停用后不再产生新队列，已提交的回执保留。确认？")) return;
        await api(AUTO, "/schedules/" + toggle.dataset.caSchedToggle + (enabling ? "/enable" : "/disable"), { method: "POST", body: "{}" }); await renderCustom(); return;
      }
      var nowButton = target.closest('[data-ca-sched-now]');
      if (nowButton) {
        if (!window.confirm("将取内容组下一篇立即试运行，不改变每日下次时刻。确认？")) return;
        await api(AUTO, "/schedules/" + nowButton.dataset.caSchedNow + "/run-now", { method: "POST", body: "{}" }); notify("已取下一篇进入试运行"); setTimeout(renderCustom, 800); return;
      }
    } catch (error) { notify(error.message); }
  });

  document.addEventListener("change", function (event) {
    if (!active) return;
    if(section==='schedule')gateSchedule();
    if (event.target.matches('[data-ca-sched-mode]')) syncScheduleMode();
    if (event.target.matches('[data-ca-group-select]')) {
      var group = groups.find(function (x) { return x.group_id === event.target.value; });
      editor = group ? { group_id: group.group_id, name: group.name, platform: group.platform, version_ids: group.items.map(function (x) { return x.version_id; }) } : { group_id: "", name: "", platform: "xhs", version_ids: [] };
      renderGroups();
    }
    if (event.target.matches('[data-ca-group-name]')) editor.name = event.target.value;
    if (event.target.matches('[data-ca-group-platform]')) { editor.platform = event.target.value; editor.version_ids = []; renderGroups(); }
  });
  document.addEventListener("input", function (event) { if (active && event.target.matches('[data-ca-group-name]')) editor.name = event.target.value; });

  new MutationObserver(ensure).observe(document.body, { childList: true, subtree: true });
  ensure();
  setInterval(function () {
    if(active&&section==='schedule'&&custom&&!custom.classList.contains('hidden')&&!document.hidden)getGate().then(gateSchedule);
    var liveList = section === "records" || (section === "schedule" && third === "queue");
    if (active && liveList && custom && !custom.classList.contains("hidden") && !document.hidden) renderCustom();
  }, 10000);
})();
