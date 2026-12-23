/* HID 三平台智能指挥舱 · 导航联动 + 独立抖音矩阵页 + 独立小红书矩阵页 + Ctrl+K 直达 + 粒子画布 */
(function () {
  "use strict";

  const PAGE_META = {
    board:      { group: "monitor", title: "总览看板",   sub: "实时监控多台真机集群心跳、未读私信与 HID 硬件总线状态" },
    devices:    { group: "monitor", title: "设备矩阵",   sub: "管理每台手机、ESP32-S3 板子配网、授权与业务线 profile_id" },
    live:       { group: "monitor", title: "实时画面",   sub: "低延迟远程查看手机画面并进行触控点按与滑动接管" },
    shots:      { group: "monitor", title: "截图回传",   sub: "回溯每台手机的探针截图、任务截图与校验留痕" },
    tasks:      { group: "monitor", title: "任务指令",   sub: "编排与下发单机或多机自动化任务" },
    queue:      { group: "monitor", title: "执行队列",   sub: "实时追踪指令排队、下发、回执与异常重跑状态" },
    recruiting: { group: "wechat",  title: "微信自动接待", sub: "配置微信自动接待策略、必发笔记规则与 AI 智能对话" },
    inbox:      { group: "wechat",  title: "微信私信会话", sub: "集中查看未读来信、AI 回复记录并随时人工接管对话" },
    campaigns:  { group: "wechat",  title: "微信批量群发", sub: "按通讯录与群组策略批量投递文字与图片素材" },
    copies:     { group: "wechat",  title: "文案库",     sub: "管理高频话术与多轮追问文案，支持手机通知栏一键粘贴" },
    materials:  { group: "wechat",  title: "媒体素材",   sub: "管理静态图、循环动图 (GIF) 与实况图 (Live) 投放素材" },
    logs:       { group: "system",  title: "运行日志",   sub: "实时检索中控、手机端与 ESP32 硬件全链路事件日志" },
    ai:         { group: "system",  title: "AI 接口",    sub: "配置大模型 / Coze 接口密钥、模型参数与连通性测试" },
    studio:     { group: "studio",  title: "多模态内容工厂", sub: "多 AI 槽位（文案/生图/本地零成本动图合成）· 音乐参考 · 内容草稿审核箱" },
    douyin:     { group: "douyin",  title: "抖音矩阵控制台", sub: "P0 探针自检 · P1 素材直推手机相册 (DCIM/HID) · P2 界面树抓取 · P9 无障碍写文案" },
    xhs:        { group: "xhs",     title: "小红书矩阵控制台", sub: "图片标记 · AI 短句 · 画面控制 · 素材推送" },
  };

  const modeBtns = Array.from(document.querySelectorAll(".mode-btn"));
  const navBtns = Array.from(document.querySelectorAll("nav button[data-page]"));
  const subbarWrap = document.getElementById("subbarWrap");
  const titleEl = document.getElementById("pageTitle");
  const subEl = document.getElementById("pageSubtitle");
  const extSections = {
    studio: document.getElementById("page-studio"),
    douyin: document.getElementById("page-douyin"),
    xhs: document.getElementById("page-xhs"),
  };

  function escHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg) {
    const t = document.getElementById("toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(t._sciTimer);
    t._sciTimer = setTimeout(() => t.classList.add("hidden"), 2600);
  }

  async function apiJson(url, opts) {
    const res = await fetch(url, Object.assign({
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
    }, opts || {}));
    const txt = await res.text();
    let data = {};
    try { data = JSON.parse(txt); } catch (_) {}
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    return data;
  }

  function setGroupVisible(groupId) {
    modeBtns.forEach((b) => {
      const isMatch = b.dataset.group === groupId || b.dataset.extPage === groupId;
      b.classList.toggle("active", isMatch);
    });
    const isExt = groupId === "studio" || groupId === "douyin" || groupId === "xhs";
    if (subbarWrap) subbarWrap.classList.toggle("ext-mode", isExt);
    if (!isExt) {
      navBtns.forEach((b) => b.classList.toggle("group-hidden", b.dataset.group !== groupId));
    }
  }

  function hideExtPages() {
    Object.values(extSections).forEach((el) => el && el.classList.add("hidden"));
  }

  function openExtPage(extKey) {
    if(typeof stopTimer==="function")stopTimer();
    // Hide all native page sections
    document.querySelectorAll('section[id^="page-"]').forEach((sec) => sec.classList.add("hidden"));
    navBtns.forEach((b) => b.classList.remove("active"));
    setGroupVisible(extKey);
    const sec = extSections[extKey];
    if (sec) sec.classList.remove("hidden");
    const meta = PAGE_META[extKey];
    if (meta) {
      if (titleEl) titleEl.textContent = meta.title;
      if (subEl) subEl.textContent = meta.sub;
    }
    if (extKey === "studio") renderStudioPage();
    if (extKey === "douyin") renderDouyinPage();
    if (extKey === "xhs") renderXhsPage();
  }

  // ==================== 常驻三平台总闸互斥控制器 ====================
  const gateBtns = Array.from(document.querySelectorAll("#mutexGateBar .gate-btn"));
  function paintGate(activePlat) {
    if (activePlat === "wechat") {
      fetch("http://" + location.hostname + ":8788/api/admin/w30/gate",{method:"POST", credentials:"include",headers:{"Content-Type":"application/json"},body:"{}"})
        .then(r=>{if(!r.ok)throw Error();}).catch(()=>showToast("微信扩展没有连接，请检查进群授权"));
    }
    gateBtns.forEach((b) => b.classList.toggle("active", b.dataset.gate === activePlat));
  }
  async function syncPlatformGate() {
    try {
      const g = await apiJson("/api/admin/platform-gate");
      paintGate(g.active_platform);
    } catch (_) { paintGate(null); }
  }
  gateBtns.forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = btn.dataset.gate;
      if(target==="wechat"&&!await window.hidCheckResume())return;
      try {
        const g = await apiJson("/api/admin/platform-gate", {
          method: "PUT",
          body: JSON.stringify({ active_platform: target, strict_mutex: true }),
        });
        paintGate(g.active_platform);
        const names = { wechat: "微信模式（已暂停抖/红）", douyin: "抖音模式（已暂停微信/小红书）", xhs: "小红书模式（已暂停微信/抖音）", paused: "全部暂停" };
        showToast(`总闸已切换：${names[g.active_platform] || g.active_platform}`);
      } catch (e) {
        showToast("总闸切换失败：" + e.message);
      }
    });
  });
  // Sync gate once logged in (observe appView visibility)
  const appViewEl = document.getElementById("appView");
  if (appViewEl) {
    const appObs = new MutationObserver(() => {
      if (!appViewEl.classList.contains("hidden")) syncPlatformGate();
    });
    appObs.observe(appViewEl, { attributes: true, attributeFilter: ["class"] });
    if (!appViewEl.classList.contains("hidden")) syncPlatformGate();
  }

  function syncFromActiveNav() {
    const active = navBtns.find((b) => b.classList.contains("active"));
    if (!active) return;
    hideExtPages();
    const page = active.dataset.page;
    const meta = PAGE_META[page];
    if (meta) {
      setGroupVisible(meta.group);
      if (subEl) subEl.textContent = meta.sub;
    }
  }

  // 点击顶部模式按钮
  modeBtns.forEach((btn) => {
    btn.addEventListener("click", function () {
      if (btn.dataset.extPage) {
        openExtPage(btn.dataset.extPage);
        return;
      }
      const grp = btn.dataset.group;
      hideExtPages();
      setGroupVisible(grp);
      const first = navBtns.find((b) => b.dataset.group === grp);
      if (first) first.click();
    });
  });

  // 监听 app.js 的 nav 切换
  const obs = new MutationObserver(syncFromActiveNav);
  navBtns.forEach((b) => obs.observe(b, { attributes: true, attributeFilter: ["class"] }));
  syncFromActiveNav();

  function jumpToNative(page) {
    hideExtPages();
    const target = navBtns.find((b) => b.dataset.page === page);
    if (target) target.click();
  }
  document.querySelectorAll("[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => jumpToNative(btn.dataset.jump));
  });
  document.querySelectorAll("[data-ext-jump]").forEach((btn) => {
    btn.addEventListener("click", () => openExtPage(btn.dataset.extJump));
  });

  // ==================== 通用下发函数：调用 /api/admin/devices/{id}/phone-command ====================
  async function sendPhoneCmd(deviceId, action, payload, logBox) {
    if (!deviceId) {
      showToast("请先选择一台设备");
      return;
    }
    const ts = new Date().toLocaleTimeString();
    try {
      const platform=logBox?.id==="dyCmdLog"?"douyin":logBox?.id==="xhsCmdLog"?"xhs":"";
      if(!platform || logBox.closest("section")?.classList.contains("hidden"))throw new Error("目标页面已切换");
      await gateFor(platform);
      if(logBox.closest("section")?.classList.contains("hidden") || !logBox.isConnected)throw new Error("目标页面已切换");
      if(Number(document.getElementById(platform==='douyin'?'dyDevSelect':'xhsDevSelect')?.value)!==Number(deviceId))
        throw new Error("目标手机已切换");
      const res = await apiJson('/api/admin/devices/'+deviceId+'/phone-command', {
        method: "POST",
        body: JSON.stringify({ action, payload: payload || {} }),
      });
      const line = `[${ts}] 已排队 ${action} → 指令 #${res.command_id}（设备 #${deviceId}）`;
      if (logBox) logBox.textContent = line + "\n" + logBox.textContent;
      showToast(`已下发 ${action} (#${res.command_id})`);
    } catch (err) {
      const line = `[${ts}] ✖ 下发失败 ${action}：${err.message}`;
      if (logBox) logBox.textContent = line + "\n" + logBox.textContent;
      showToast(`下发失败：${err.message}`);
    }
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("读取本地文件失败"));
      reader.readAsDataURL(file);
    });
  }

  async function fetchDevicesAndMaterials() {
    const [devRes, matRes] = await Promise.all([
      apiJson("/api/admin/devices").catch(() => ({ devices: [] })),
      apiJson("/api/admin/materials").catch(() => ({ materials: [] })),
    ]);
    const devices = Array.isArray(devRes) ? devRes : (devRes.devices || devRes.items || []);
    const allMats = Array.isArray(matRes) ? matRes : (matRes.materials || matRes.items || []);
    const materials=allMats.filter(m=>Object.hasOwn(mediaTypes,m.kind));
    return {devices,materials,noteCount:allMats.filter(m=>["note","text"].includes(m.kind)).length};
  }

  function renderDeviceOptions(devices) {
    if (!devices.length) return `<option value="">暂无设备（请先在设备矩阵添加）</option>`;
    return devices.map((d) => {
      const st=(d.phone_online?"手机在线":"手机离线")+" · "+(d.esp_online?"板子在线":"板子离线");
      const prof = d.profile_id ? ` · 业务线#${d.profile_id}` : "";
      return `<option value="${d.id}">${st} ${escHtml(d.name)} (${escHtml(d.account_key || "")}${prof})</option>`;
    }).join("");
  }

  function renderMaterialOptions(materials) {
    if (!materials.length) return `<option value="">暂无素材（可下方选本地文件或填 URL）</option>`;
    return `<option value="">-- 从中控素材库选择 --</option>` + materials.map((m) => {
      return `<option value="${m.id}">#${m.id} ${escHtml(m.title || m.name || m.filename || "素材")} (${escHtml(mediaTypes[m.kind] || m.mime || "")})</option>`;
    }).join("");
  }

  function fmtUtcLocal(isoStr) {
    if (!isoStr) return "暂无";
    const s = String(isoStr).trim();
    const normalized = /[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : s.replace(" ", "T") + "Z";
    const d = new Date(normalized);
    if (Number.isNaN(d.getTime())) return s;
    return d.toLocaleString("zh-CN", { hour12: false });
  }

  function renderDeviceCardsHtml(devices, platformBadge) {
    if (!devices.length) return `<div class="muted">暂无已注册设备，请先在「设备矩阵」添加手机。</div>`;
    return `<div class="cards">${devices.map((d) => `
      <div class="card">
        <div class="split">
          <h3><span class="dot ${d.phone_online ? "on" : "off"}"></span>${escHtml(d.name)}</h3>
          <span class="chip ${d.phone_online ? "ok" : "bad"}">${d.phone_online ? "手机在线" : "手机离线"}</span>
        </div>
        <div class="muted" style="font-size:12px;margin-top:4px">
          账号：${escHtml(d.account_key || "-")} · 分辨率：${d.screen_w || 1080}×${d.screen_h || 2340} · 业务线：#${d.profile_id || 0}
        </div>
        <div class="muted" style="font-size:11.5px;margin-top:4px">
          板子：${d.esp_online?"在线":"离线"} · 无障碍：未核验<br>手机心跳：${escHtml(fmtUtcLocal(d.phone_last_seen))}
        </div>
        <div class="actions" style="margin-top:10px">
          <span class="chip run">${platformBadge}</span>
          <button type="button" class="btn small secondary" data-pick-dev="${d.id}">选中操控</button>
        </div>
      </div>
    `).join("")}</div>`;
  }

  // ==================== 0. 多模态内容工厂 + 审核草稿箱 ====================
const mediaTypes = {image:"图片",gif:"动图",video:"视频",live:"实况图"};
  const draftStates = {
    draft:"待审核", approved:"已审批", rejected:"已退回",
    published:"历史记录 · 发布未核验", media_queued:"已排队，等待手机领取",
    media_delivered:"手机已领取，等待回执", media_done:"手机回报完成，平台发布未核验",
    album_saved:"手机已存相册，平台发布未核验", detail_verified:"已核验作品详情与可见范围",
    media_failed:"手机回报失败", media_cancelled:"指令已取消", media_unknown:"未匹配回执，请核对"
  };
  const pending = d => ["media_queued","media_delivered"].includes(d.status);
  function draftCells(d, materials) {
    const bound = materials.some(m=>m.id===d.material_id);
    const reviewable = ["draft","rejected","media_cancelled","media_failed"].includes(d.status);
    const replaceable = reviewable || d.status==="approved";
    const canSend = bound && d.status==="approved";
    const state = !bound && replaceable ? "待绑定媒体" : (draftStates[d.status] || "状态待核验");
    const note = [d.target_device_name, d.last_error].filter(Boolean).join(" · ");
    return '<td><span class="chip '+(canSend?'ok':/failed|cancelled|unknown/.test(d.status)?'bad':'run')+'">'+escHtml(state)+'</span>'+
      (note?'<div class="muted">'+escHtml(note)+'</div>':'')+'</td><td><div class="rowact">'+
      (!bound && replaceable?'<button class="btn mini secondary" type="button" data-bind-media="'+d.id+'">补绑素材</button>':'')+
      (bound && reviewable?'<button class="btn mini" type="button" data-draft-approve="'+d.id+'">通过</button>':'')+
      (canSend?'<button class="btn mini secondary" type="button" data-draft-dispatch="'+d.id+'">推手机相册</button>':'')+
      (!pending(d)?'<button class="btn mini danger" type="button" data-draft-del="'+d.id+'">删除</button>':'')+
      '</div></td>';
  }
  const formIds = ['stPlatform','stMusic','stTopic','stTitle','stBody','stKeywords','stMatId','stMotionEffect','stMotionDur','stMotionFmt','stDispatchDev','stMotionSrc'];
  let savedForm={}, studioSeq=0, receiptTimer=0;
  function rememberForm() {
    for(const id of formIds){
      const el=document.getElementById(id);
      if(el) savedForm[id]=el.multiple?Array.from(el.selectedOptions,x=>x.value):el.value;
    }
  }
  function restoreForm() {
    for(const id of formIds){
      const el=document.getElementById(id);
      const val=savedForm[id];
      if(!el || val===undefined)continue;
      if(el.multiple) {for(const opt of el.options)opt.selected=val.includes(opt.value);}
      else if(!el.options || Array.from(el.options).some(opt=>opt.value===val)) el.value=val;
      else if(id==='stDispatchDev') el.value='';
    }
  }
  function watchReceipts(seq,drafts) {
    if(!drafts.some(pending))return;
    const version=rows=>JSON.stringify(rows.map(d=>[d.id,d.status,d.updated_at]));
    const check=async()=>{
      if(seq!==studioSeq || extSections.studio.classList.contains("hidden") || appViewEl?.classList.contains("hidden"))return;
      if(!document.hidden){
        try{
          const r=await apiJson('/api/admin/drafts');
          if(seq!==studioSeq)return;
          if(Array.isArray(r.items) && version(r.items)!==version(drafts)){
            if(!document.getElementById("cfgImgKey")?.value && !extSections.studio.querySelector('[id^="cfg"]:focus')){
              await renderStudioPage();
              return;
            }
          }
        }catch(e){showToast("回执更新失败，请手动刷新");return;}
      }
      if(seq===studioSeq)receiptTimer=setTimeout(check,4000);
    };
    receiptTimer=setTimeout(check,4000);
  }
  async function gateFor(platform) {
    const gate=await apiJson('/api/admin/platform-gate');
    paintGate(gate.active_platform);
    if(gate.active_platform!==platform) throw new Error("当前总闸与目标平台不一致，未下发");
  }
  function connectDrafts(root,drafts,materials,seq) {
    root.querySelectorAll('[data-bind-media],[data-draft-approve],[data-draft-dispatch],[data-draft-del]').forEach(btn=>{
      btn.addEventListener('click',async()=>{
        const data=btn.dataset;
        const id=Number(data.bindMedia||data.draftApprove||data.draftDispatch||data.draftDel);
        const draft=drafts.find(d=>d.id===id);
        const endpoint='/api/admin/drafts/'+id;
        const group=btn.closest('tr').querySelectorAll('button');
        if(!draft || btn.disabled)return;
        group.forEach(b=>b.disabled=true);
        try {
          const chosen=Number(document.getElementById('stMatId').value);
          const devId=Number(document.getElementById('stDispatchDev').value);
          const current=(await apiJson('/api/admin/drafts')).items.find(d=>d.id===id);
          if(seq!==studioSeq || !current || current.updated_at!==draft.updated_at || current.status!==draft.status || current.material_id!==draft.material_id){
            throw new Error('草稿已变化，请刷新后核对');
          }
          if(data.bindMedia){
            const m=materials.find(x=>x.id===chosen);
            if(!m)throw new Error('先在左侧“绑定素材”选择一份图片、动图或视频');
            if(!confirm('将 #'+chosen+' '+(m.title||'')+' 绑定到草稿 #'+id+' 并转回待审核？'))return;
            await apiJson(endpoint,{method:'PATCH',body:JSON.stringify({material_id:chosen,media_kind:m.kind,status:'draft'})});
            showToast('已绑定，核对素材后请重新审核');
          }else if(data.draftApprove){
            await apiJson(endpoint,{method:'PATCH',body:JSON.stringify({status:'approved'})});
            showToast('草稿已审批，尚未推送');
          }else if(data.draftDispatch){
            if(!devId)throw new Error('请先选择目标手机');
            const r=await apiJson('/api/admin/devices');
            const device=(Array.isArray(r)?r:r.devices||r.items||[]).find(x=>x.id===devId);
            if(!device?.phone_online || device.enabled===false)throw new Error("目标手机离线或已停用，未下发");
            if(!confirm('将草稿 #'+id+' 的素材 #'+draft.material_id+' 推到 '+device.name+' 的相册？此操作不会发布作品。'))return;
            await gateFor(draft.platform);
            if(seq!==studioSeq || root.classList.contains('hidden') || Number(document.getElementById('stDispatchDev').value)!==devId)throw new Error('页面或设备已切换，未下发');
            const result=await apiJson(endpoint+'/dispatch',{method:'POST',body:JSON.stringify({device_id:devId})});
            showToast('指令 #'+result.command_id+' 已排队，等待手机回执');
          }else{
            if(!confirm('确认删除草稿 #'+id+'？'))return;
            await apiJson(endpoint,{method:'DELETE'});
            showToast('已删除草稿');
          }
          if(seq===studioSeq)await renderStudioPage();
        }catch(e){showToast(e.message||'操作失败，请刷新核对');}
        finally { group.forEach(b=>b.disabled=false); }
      });
    });
    watchReceipts(seq,drafts);
  }
  document.addEventListener('error', event=>{
    const img=event.target;
    if(img instanceof HTMLImageElement && img.closest('#page-shots') && img.getAttribute('src')?.startsWith('/api/admin/uploads/')){
      const notice=document.createElement('div');
      notice.className='muted';
      notice.textContent=img.alt+' 暂时无法读取，请检查归档文件';
      img.replaceWith(notice);
    }
  },true);
  setInterval(()=>{
    if(!document.hidden && appViewEl && !appViewEl.classList.contains('hidden')) syncPlatformGate();
  },10000);

  async function renderStudioPage(clearDraft=false) {
    const seq=++studioSeq;
    clearTimeout(receiptTimer);
    rememberForm();
    if(clearDraft===true)for(const id of ['stTopic','stTitle','stBody','stKeywords','stMatId','stMusic'])delete savedForm[id];
    const root = extSections.studio;
    if (!root) return;
    root.innerHTML = `<div class="panel"><div class="muted">正在加载多模态内容工厂与草稿审核箱...</div></div>`;
    const [{ devices, materials, noteCount }, mmCfg, draftRes] = await Promise.all([
      fetchDevicesAndMaterials(),
      apiJson("/api/admin/multimodal/config").catch(() => ({ copywriter: {}, image_gen: {}, motion_gen: {}, music_library: [] })),
      apiJson("/api/admin/drafts").catch(()=>null),
    ]);
    if(seq!==studioSeq)return;
    if(!Array.isArray(draftRes?.items)){
      root.innerHTML='<div class="panel">草稿加载失败，原草稿未修改。<button type="button" class="btn">重试</button></div>';
      root.querySelector("button").onclick=()=>renderStudioPage();return;
    }
    const drafts=draftRes.items;
    const ready=d=>materials.some(m=>m.id===d.material_id);
    const imgMats = materials.filter((m) => (m.kind === "image" || (m.mime || "").startsWith("image/")) && m.kind !== "gif");
    const approvedCnt = drafts.filter((d) => d.status === "approved" && ready(d)).length;
    const pendingCnt = drafts.filter((d) => d.status === "draft" || (d.status==="approved"&&!ready(d))).length;
    const musicOpts = (mmCfg.music_library || []).map((m) =>
      `<option value="${escHtml(m.name)}">${escHtml(m.name)}（${escHtml(m.keyword || m.tag || "热门")}）</option>`
    ).join("");

    root.innerHTML = `
      <div class="stats">
        <div class="stat"><span class="muted">待审核或补绑</span><b>${pendingCnt}</b></div>
        <div class="stat"><span class="muted">已审批待推相册</span><b>${approvedCnt}</b></div>
        <div class="stat"><span class="muted">媒体素材</span><b>${materials.length}</b><div class="muted">图片 ${imgMats.length} · 动图 ${materials.filter(m=>m.kind==="gif").length} · 视频 ${materials.filter(m=>m.kind==="video").length} · 文字 ${noteCount}</div></div>
        <div class="stat"><span class="muted">本地动图引擎</span><b>${mmCfg.ffmpeg_available ? "FFmpeg + Pillow" : "Pillow 内置零成本"}</b></div>
      </div>

      <div class="layout">
        <div style="display:grid;gap:16px">
          <!-- 多模态 AI 生产面板 -->
          <div class="panel">
            <h2>✨ AI 内容生成（文案 + 生图 + 本地动图合成）</h2>
            <div class="row">
              <div class="field">
                <label>目标平台</label>
                <select id="stPlatform">
                  <option value="douyin">🎵 抖音发布（动图 + 音乐 + 关键词）</option>
                  <option value="xhs">📕 小红书笔记（图文 + 软文 + 关键词）</option>
                </select>
              </div>
              <div class="field">
                <label>音乐参考（仅记名称）</label>
                <select id="stMusic"><option value="">-- 不指定音乐 --</option>${musicOpts}</select>
              </div>
            </div>
            <div class="field">
              <label>创作主题 / 卖点关键词</label>
              <input id="stTopic" placeholder="例如：东莞万江真实直招、无押金包住宿、下班日结" />
            </div>
            <div class="actions" style="margin-top:4px;margin-bottom:12px">
              <button type="button" class="btn" id="stGenCopyBtn">🤖 AI 生成标题与软文</button>
              <button type="button" class="btn secondary" id="stGenImgBtn">🖼 AI 生图入库</button>
            </div>

            <div class="field"><label>草稿标题</label><input id="stTitle" placeholder="AI 生成或手工填写标题..." /></div>
            <div class="field"><label>正文软文 / 话题标签</label><textarea id="stBody" placeholder="AI 生成或手工填写正文与 #话题..."></textarea></div>
            <div class="row">
              <div class="field"><label>匹配关键词</label><input id="stKeywords" placeholder="关键词1, 关键词2" /></div>
              <div class="field"><label>绑定素材（也可在右侧补绑到已有草稿）</label><select id="stMatId">${renderMaterialOptions(materials)}</select></div>
            </div>
            <div class="actions">
              <button type="button" class="btn" id="stSaveDraftBtn">📥 保存进入草稿审核箱</button>
            </div>
          </div>

          <!-- 本地零成本循环动图合成器 -->
          <div class="panel">
            <h2>🎞 本地零成本动图合成器（静图 → 循环动图 GIF${mmCfg.ffmpeg_available ? " / MP4" : ""}）</h2>
            <div class="field">
              <label>选择 1~4 张静态图素材（按住 Ctrl 可多选，单张自动加运镜缩放，多张自动渐变轮播）</label>
              <select id="stMotionSrc" multiple style="min-height:92px">
                ${imgMats.map((m) => `<option value="${m.id}">#${m.id} ${escHtml(m.title || "图片")} (${escHtml(m.mime || "图片")})</option>`).join("") || `<option disabled>暂无静态图素材，请先在「媒体素材」上传图片</option>`}
              </select>
            </div>
            <div class="row">
              <div class="field">
                <label>运镜动效</label>
                <select id="stMotionEffect">
                  <option value="zoom_in">平滑呼吸缩放（单图爆款）</option>
                  <option value="pan">左右电影平移</option>
                  <option value="slideshow">多图柔光轮播</option>
                </select>
              </div>
              <div class="field">
                <label>时长 (秒)</label>
                <input id="stMotionDur" type="number" step="0.5" min="1.5" max="8" value="3" />
              </div>
              <div class="field">
                <label>输出格式</label>
                <select id="stMotionFmt">
                  <option value="gif">循环动图 GIF（免装依赖）</option>
                  ${mmCfg.ffmpeg_available ? `<option value="mp4">高清 MP4 短视频</option>` : ""}
                </select>
              </div>
            </div>
            <div class="actions">
              <button type="button" class="btn" id="stMakeMotionBtn">⚡ 一键合成动图并入素材库</button>
            </div>
          </div>
        </div>

        <div style="display:grid;gap:16px">
          <!-- 内容草稿审核箱 -->
          <div class="panel">
            <div class="split" style="margin-bottom:10px">
              <h2 style="margin:0">📋 内容草稿审核箱（相册回执与平台发布分开记录）</h2>
              <div style="display:flex;gap:8px;align-items:center">
                <select id="stDispatchDev" style="width:auto;min-width:160px;max-width:260px"><option value="">请选择目标手机</option>${renderDeviceOptions(devices)}</select>
                <button type="button" class="btn small secondary" id="stRefreshBtn">刷新</button>
              </div>
            </div>
            <div class="tablebox" style="max-height:460px">
              <table>
                <thead><tr><th>ID / 平台</th><th>标题与正文</th><th>素材 / 音乐</th><th>状态</th><th>审核与推送</th></tr></thead>
                <tbody>
                  ${drafts.map((d) => `
                    <tr>
                      <td>
                        <b>#${d.id}</b><br/>
                        <span class="chip ${d.platform === "douyin" ? "bad" : "warn"}">${d.platform === "douyin" ? "抖音" : "小红书"}</span>
                      </td>
                      <td>
                        <div><b>${escHtml(d.title || "(无标题)")}</b></div>
                        <div class="muted" style="font-size:12px;max-width:340px;white-space:pre-wrap">${escHtml((d.body || "").slice(0, 120))}</div>
                        ${d.keywords ? `<div class="muted" style="font-size:11px;margin-top:2px">词：${escHtml(d.keywords)}</div>` : ""}
                      </td>
                      <td>
                        <div style="font-size:12px">${d.material_id ? `#${d.material_id} ${escHtml(d.material_title || d.media_kind)}` : "<span class='muted'>未绑素材</span>"}</div>
                        ${d.music_name ? `<div class="muted" style="font-size:11px">🎵 ${escHtml(d.music_name)}</div>` : ""}
                      </td>
                      ${draftCells(d,materials)}







                    </tr>
                  `).join("") || `<tr><td colspan="5" class="muted" style="text-align:center;padding:24px">草稿箱为空，可在左侧一键 AI 生成或手工新建草稿</td></tr>`}
                </tbody>
              </table>
            </div>
          </div>

          <!-- 多模态 AI 槽位配置 + 数据库维护 -->
          <div class="panel">
            <h2>⚙ 多模态 AI 槽位配置（独立于微信 Kimi） & 数据库瘦身</h2>
            <div class="row">
              <div class="field">
                <label>槽位 1 · 文案引擎</label>
                <select id="cfgReuseKimi">
                  <option value="1" ${mmCfg.copywriter?.reuse_kimi !== false ? "selected" : ""}>直接复用主「AI 接口」Kimi 密钥（推荐）</option>
                  <option value="0" ${mmCfg.copywriter?.reuse_kimi === false ? "selected" : ""}>使用下方独立文案模型</option>
                </select>
              </div>
              <div class="field">
                <label>槽位 2 · AI 生图接口地址（豆包 Seedream / 万相 / OpenAI 兼容）</label>
                <input id="cfgImgUrl" value="${escHtml(mmCfg.image_gen?.base_url || "")}" placeholder="https://ark.cn-beijing.volces.com/api/v3" />
              </div>
            </div>
            <div class="row">
              <div class="field">
                <label>生图模型名</label>
                <input id="cfgImgModel" value="${escHtml(mmCfg.image_gen?.model || "")}" placeholder="doubao-seedream-3-0-t2i-250415" />
              </div>
              <div class="field">
                <label>生图 API Key ${mmCfg.image_gen?.has_key ? "(已加密保存，留空不改)" : "(未填)"}</label>
                <input id="cfgImgKey" type="password" placeholder="填入生图 API Key..." />
              </div>
            </div>
            <div class="actions">
              <button type="button" class="btn" id="stSaveCfgBtn">💾 保存多模态槽位配置</button>
              <button type="button" class="btn secondary" id="stCleanupBtn">🧹 清理 7 天前旧日志与历史截图</button>
            </div>
          </div>
        </div>
      </div>
    `;

    document.getElementById("stRefreshBtn")?.addEventListener("click", renderStudioPage);
    document.getElementById("stGenCopyBtn")?.addEventListener("click", async () => {
      const topic = (document.getElementById("stTopic")?.value || "").trim();
      const platform = document.getElementById("stPlatform")?.value || "douyin";
      if (!topic) { showToast("请先输入创作主题"); return; }
      showToast("正在调用 AI 生成文案...");
      try {
        const res = await apiJson("/api/admin/multimodal/generate-copy", {
          method: "POST",
          body: JSON.stringify({ platform, topic }),
        });
        document.getElementById("stTitle").value = res.title || "";
        document.getElementById("stBody").value = res.body || "";
        document.getElementById("stKeywords").value = res.keywords || "";
        showToast("文案生成完成，核对后可保存到草稿箱");
      } catch (e) { showToast(e.message); }
    });
    document.getElementById("stGenImgBtn")?.addEventListener("click", async () => {
      const prompt = (document.getElementById("stTopic")?.value || "").trim();
      if (!prompt) { showToast("请先在创作主题栏输入画面描述"); return; }
      showToast("正在调用生图引擎...");
      try {
        const res = await apiJson("/api/admin/multimodal/generate-image", {
          method: "POST",
          body: JSON.stringify({ prompt, title: prompt.slice(0, 24) }),
        });
        showToast(`生图成功：素材 #${res.material_id}`);
        await renderStudioPage();
      } catch (e) { showToast(e.message); }
    });
    document.getElementById("stMakeMotionBtn")?.addEventListener("click", async () => {
      const sel = document.getElementById("stMotionSrc");
      const ids = Array.from(sel?.selectedOptions || []).map((o) => Number(o.value)).filter(Boolean);
      if (!ids.length) { showToast("请先选中 1~4 张静态图素材"); return; }
      showToast("正在本地零成本合成循环动图...");
      try {
        const res = await apiJson("/api/admin/multimodal/make-motion", {
          method: "POST",
          body: JSON.stringify({
            material_ids: ids,
            effect: document.getElementById("stMotionEffect")?.value || "zoom_in",
            duration_sec: Number(document.getElementById("stMotionDur")?.value || 3),
            output_format: document.getElementById("stMotionFmt")?.value || "gif",
          }),
        });
        showToast(`动图合成成功：素材 #${res.material_id} (${res.kind})`);
        await renderStudioPage();
      } catch (e) { showToast(e.message); }
    });
    document.getElementById("stSaveDraftBtn")?.addEventListener("click", async () => {
      try {
        await apiJson("/api/admin/drafts", {
          method: "POST",
          body: JSON.stringify({
            platform: document.getElementById("stPlatform")?.value || "douyin",
            title: document.getElementById("stTitle")?.value || "",
            body: document.getElementById("stBody")?.value || "",
            keywords: document.getElementById("stKeywords")?.value || "",
            music_name: document.getElementById("stMusic")?.value || "",
            material_id: Number(document.getElementById("stMatId")?.value || 0) || null,
          }),
        });
        showToast("已保存至草稿审核箱");
        await renderStudioPage(true);
      } catch (e) { showToast(e.message); }
    });
    document.getElementById("stSaveCfgBtn")?.addEventListener("click", async () => {
      try {
        await apiJson("/api/admin/multimodal/config", {
          method: "PUT",
          body: JSON.stringify({
            copywriter: { reuse_kimi: document.getElementById("cfgReuseKimi")?.value === "1" },
            image_gen: {
              base_url: document.getElementById("cfgImgUrl")?.value || "",
              model: document.getElementById("cfgImgModel")?.value || "",
              api_key: document.getElementById("cfgImgKey")?.value || "",
            },
          }),
        });
        showToast("多模态 AI 槽位配置已保存");
        await renderStudioPage();
      } catch (e) { showToast(e.message); }
    });
    document.getElementById("stCleanupBtn")?.addEventListener("click", async () => {
      try {
        const r = await apiJson("/api/admin/maintenance/cleanup", { method: "POST", body: JSON.stringify({ days: 7 }) });
        showToast(`已清理 ${r.removed_logs} 条旧日志、${r.removed_uploads} 张旧截图`);
      } catch (e) { showToast(e.message); }
    });
    restoreForm();
    connectDrafts(root,drafts,materials,seq);


























  }

  // ==================== 1. 抖音矩阵工作台 ====================
  async function renderDouyinPage() {
    const root = extSections.douyin;
    if (!root) return;
    root.innerHTML = `<div class="panel"><div class="muted">正在加载设备矩阵与抖音控制台...</div></div>`;
    const { devices, materials } = await fetchDevicesAndMaterials();
    const onlineCnt = devices.filter((d) => d.phone_online).length;

    root.innerHTML = `
      <div class="stats">
        <div class="stat"><span class="muted">接入手机总数</span><b>${devices.length}</b></div>
        <div class="stat"><span class="muted">手机端在线</span><b>${onlineCnt}</b></div>
        <div class="stat"><span class="muted">可用媒体素材</span><b>${materials.length}</b></div>
        <div class="stat"><span class="muted">手机和板子均在线</span><b>${devices.filter(d=>d.phone_online&&d.esp_online).length}</b></div>
      </div>

      <div class="layout">
        <div class="panel">
          <h2>🎵 抖音单机操控台</h2>
          <div class="field">
            <label>选择目标手机</label>
            <select id="dyDevSelect"><option value="">请选择目标手机</option>${renderDeviceOptions(devices)}</select>
          </div>

          <div class="fsec">第一步 · 探针与界面树自检（P0 / P2）</div>
          <div class="actions" style="margin-top:6px">
            <button type="button" class="btn" id="dyProbeBtn">🔍 拉起抖音探针 (probe_douyin)</button>
            <button type="button" class="btn secondary" id="dyDumpBtn">🌳 抓当前界面树 (dump_ui)</button>
          </div>

          <div class="fsec">第二步 · 视频/动图推入手机相册 DCIM/HID（P1 push_media）</div>
          <div class="field">
            <label>方式 A：选素材库</label>
            <select id="dyMatSelect">${renderMaterialOptions(materials)}</select>
          </div>
          <div class="field">
            <label>方式 B：直接选电脑本地图片 / GIF / MP4 视频</label>
            <input type="file" id="dyLocalFile" accept="image/*,video/mp4" />
          </div>
          <div class="actions" style="margin-top:6px">
            <button type="button" class="btn" id="dyPushMediaBtn">📥 推送到相册 (push_media)</button>
            <button type="button" class="btn secondary" id="dyStageGifBtn">🎞 动图入剪贴板 (stage_media)</button>
          </div>

          <div class="fsec">第三步 · 无障碍直写文案 & 快捷手势（P3 / P9）</div>
          <div class="field">
            <label>作品标题 / 话题 / 评论内容（请先聚焦输入框，输入后核对）</label>
            <textarea id="dyTextInput" placeholder="输入抖音作品文案或评论，例如：#东莞招聘 真实有效，欢迎私信了解~"></textarea>
          </div>
          <div class="actions" style="margin-top:6px">
            <button type="button" class="btn" id="dyPasteBtn">✍ 无障碍直写输入框</button>
            <button type="button" class="btn secondary small" id="dySwipeNextBtn">👆 刷下一条</button>
            <button type="button" class="btn secondary small" id="dyBackBtn">⬅ 返回</button>
          </div>
        </div>

        <div style="display:grid;gap:16px">
          <div class="panel">
            <div class="split" style="margin-bottom:10px">
              <h2 style="margin:0">📡 抖音指令提交记录</h2>
              <button type="button" class="btn small secondary" id="dyRefreshBtn">刷新设备状态</button>
            </div>
            <pre id="dyCmdLog" class="sci-terminal">等待下发抖音指令...（下发后可在「执行队列」或「截图回传」查看结果）</pre>
          </div>
          <div class="panel">
            <h2>📱 可操控手机矩阵</h2>
            ${renderDeviceCardsHtml(devices, "抖音 · com.ss.android.ugc.aweme")}
          </div>
        </div>
      </div>
    `;

    const sel = document.getElementById("dyDevSelect");
    const log = document.getElementById("dyCmdLog");
    const getDev = () => Number(sel && sel.value) || 0;

    root.querySelectorAll("[data-pick-dev]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (sel) { sel.value=btn.dataset.pickDev;sel.dispatchEvent(new Event("change")); }
        showToast(`已选中设备 #${btn.dataset.pickDev}`);
      });
    });
    document.getElementById("dyRefreshBtn")?.addEventListener("click", renderDouyinPage);
    document.getElementById("dyProbeBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "probe_douyin", { wait_ms: 3000 }, log));
    document.getElementById("dyDumpBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "dump_ui", { filename: "douyin.xml" }, log));
    document.getElementById("dyPushMediaBtn")?.addEventListener("click", async () => {
      const fileInput = document.getElementById("dyLocalFile");
      const matId = Number(document.getElementById("dyMatSelect")?.value || 0);
      if (fileInput?.files?.length) {
        const f = fileInput.files[0];
        if (f.size > 15 * 1024 * 1024) { showToast("本地直传请小于 15MB，大视频请先上传素材库"); return; }
        const b64 = await fileToBase64(f);
        await sendPhoneCmd(getDev(), "push_media", { base64: b64, filename: f.name, mime: f.type }, log);
      } else if (matId > 0) {
        await sendPhoneCmd(getDev(), "push_media", { material_id: matId }, log);
      } else {
        showToast("请先选择素材库条目或本地文件");
      }
    });
    document.getElementById("dyStageGifBtn")?.addEventListener("click", () => {
      const matId = Number(document.getElementById("dyMatSelect")?.value || 0);
      if (!matId) { showToast("请先从素材库选择一条动图/图片素材"); return; }
      sendPhoneCmd(getDev(), "stage_media", { material_id: matId, kind: "gif" }, log);
    });
    document.getElementById("dyPasteBtn")?.addEventListener("click", () => {
      const text = (document.getElementById("dyTextInput")?.value || "").trim();
      if (!text) { showToast("请先输入要写入的文案"); return; }
      sendPhoneCmd(getDev(), "phone_paste", { text }, log);
    });
    document.getElementById("dySwipeNextBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "hid_swipe", { x1: 0.5, y1: 0.78, x2: 0.5, y2: 0.24, duration_ms: 320 }, log));
    document.getElementById("dyBackBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "hid_back", {}, log));
  }

  // ==================== 2. 小红书矩阵工作台 ====================
function xhsMarkerPanel() {
    return '<section class="panel" id="xhsMarker">' +
      '<h2>发笔记 · 图片标记</h2>' +
      '<p class="muted">选好图片后先把短句备到手机剪贴板。在图片编辑页找「标记」，打开实时画面并允许控制后，点「查找并打开标记」。识别不准时可手动横拖。进入标记框，点输入法里的剪贴板候选，核对文字后点「完成」。</p>' +
      '<div class="field"><label for="xhsMarkerTopic">图片主题</label><input id="xhsMarkerTopic" placeholder="例如：简单的色卡示意图" /></div>' +
      '<div class="actions"><button type="button" class="btn secondary" id="xhsMarkerAi">AI 生成短句</button></div>' +
      '<div class="field"><label for="xhsMarkerText">标记文字</label><input id="xhsMarkerText" placeholder="可编辑 AI 建议，也可手填" /></div>' +
      '<div class="actions"><button type="button" class="btn" id="xhsMarkerClip">备到手机剪贴板</button>' +
      '<button type="button" class="btn secondary" id="xhsMarkerOpen">查看实时画面</button>' +
      '<button type="button" class="btn secondary" id="xhsMarkerStop" disabled>关闭画面</button></div>' +
      '<p class="muted" id="xhsMarkerStatus" role="status"></p>' +
      '<div class="hidden" id="xhsMarkerView"><p class="muted">在实时画面上点击控件，或沿手机底部工具栏横向拖动。先确认画面已经刷新。</p>' +
      '<label><input type="checkbox" id="xhsMarkerControl" /> 允许点按或横滑手机</label><button type="button" class="btn secondary" id="xhsMarkerFind">查找并打开标记（最多左滑两次）</button>' +
      '<div><img id="xhsMarkerFrame" alt="手机实时画面" draggable="false" style="display:block;max-width:100%;max-height:640px;width:auto;height:auto;touch-action:none;user-select:none;background:#10141d" /></div></div></section>';
  }

  let disposeXhsMarker = null;
  let xhsMarkerInputs = {topic:"", text:""};
  function wireXhsMarker(root, select, getDeviceId) {
    const panel = root.querySelector('#xhsMarker');
    const byId = id => panel.querySelector('#xhsMarker' + id);
    const topic = byId('Topic'), mark = byId('Text');
    const frame = byId('Frame'), control = byId('Control');
    const status = message => byId('Status').textContent = message;
    topic.value = xhsMarkerInputs.topic;
    mark.value = xhsMarkerInputs.text;
    const saveInputs = () => { xhsMarkerInputs = {topic:topic.value,text:mark.value}; };
    topic.addEventListener('input',saveInputs);
    mark.addEventListener('input',saveInputs);

    let viewing = 0, viewGeneration = 0, timer = 0, viewStarted = 0;
    let newestFrame = 0, minFrame = 0, frameUrl = '', pointer = null, busy = false;
    const isActive = () => panel.isConnected && !root.classList.contains('hidden') && !appViewEl?.classList.contains('hidden');
    function clearFrame() {
      if(frameUrl)URL.revokeObjectURL(frameUrl);
      frameUrl = '';
      newestFrame = 0;
      frame.removeAttribute('src');
    }
    function closePreview() {
      const id = viewing;
      viewing = 0;
      ++viewGeneration;
      clearTimeout(timer);
      if(frameUrl)clearFrame();
      control.checked = false;
      byId('View').classList.add('hidden');
      byId('Stop').disabled = true;
      if(!id)return Promise.resolve();
      return apiJson('/api/admin/devices/'+id+'/view-stop',{method:'POST',body:'{}'});
    }
    const leave = () => closePreview().catch(() => {});
    const observer = new MutationObserver(() => {
      if(!isActive())leave();
    });
    observer.observe(root,{attributes:true,attributeFilter:['class']});
    if(appViewEl)observer.observe(appViewEl,{attributes:true,attributeFilter:['class']});
    disposeXhsMarker = () => { observer.disconnect();leave(); };
    select.addEventListener('change',() => {
      if(viewing){status('已切换手机，请重新打开画面');leave();}
    });

    async function checkDevice(id, channel) {
      if(!id || !isActive())throw new Error('请在小红书矩阵选择目标手机');
      const response = await apiJson('/api/admin/devices');
      const device = (Array.isArray(response)?response:response.devices||response.items||[]).find(row=>row.id===id);
      if(!device?.phone_online || device.enabled===false)throw new Error('目标手机离线或已停用');
      if(channel==='board' && (!device.esp_online || device.control_mode!=='manual')){
        throw new Error('点按和横滑需要板子在线，并在设备矩阵接管该手机');
      }
      if(!isActive() || getDeviceId()!==id)throw new Error('页面或手机已切换');
    }
    async function run(button, fn) {
      if(busy)return;
      busy = true;
      if(button)button.disabled=true;
      try { await fn(); }
      catch(e){status(e.message || '操作失败，请核对');}
      finally{busy=false;if(button)button.disabled=false;}
    }
    function fresh() {
      return frameUrl && newestFrame >= minFrame && Date.now()-newestFrame <= 5000;
    }
    async function readFrame(id,generation) {
      if(!isActive() || id!==viewing || generation!==viewGeneration)return;
      if(Date.now()-viewStarted>=5*60000){
        status('画面会话已到期，请重新打开');
        await closePreview().catch(()=>{});return;
      }
      try {
        if(!document.hidden) {
          const r=await fetch('/api/admin/devices/'+id+'/live?t='+Date.now(),{credentials:'same-origin',cache:'no-store'});
          const stamp=Date.parse(r.headers.get('Last-Modified') || '');
          if(r.ok && Number.isFinite(stamp) && stamp>=minFrame && Date.now()-stamp<=5000 && stamp>=newestFrame) {
            const blob=await r.blob();
            if(!isActive() || generation!==viewGeneration)return;
            if(blob.type.startsWith('image/')) {
              if(frameUrl)URL.revokeObjectURL(frameUrl);
              frameUrl=URL.createObjectURL(blob);
              newestFrame=stamp;
              frame.src=frameUrl;
            }
          }
        }
      } catch(_) { /* A stale frame stays view-only until the next good frame. */ }
      if(generation===viewGeneration)timer=setTimeout(()=>readFrame(id,generation),900);
    }
    byId('Open').onclick = () => run(byId('Open'),async () => {
      const id=getDeviceId();
      await checkDevice(id,'phone');
      await closePreview();
      const generation=++viewGeneration;
      viewStarted=Date.now();
      minFrame=Math.floor(viewStarted/1000)*1000+1000;
      await apiJson('/api/admin/devices/'+id+'/view',{method:'POST',body:'{"minutes":5}'});
      if(!isActive() || generation!==viewGeneration || getDeviceId()!==id){
        await apiJson('/api/admin/devices/'+id+'/view-stop',{method:'POST',body:'{}'});return;
      }
      viewing=id;
      byId('View').classList.remove('hidden');
      byId('Stop').disabled=false;
      status('已请求手机画面，等画面刷新后操作');
      readFrame(id,generation);
    });
    byId('Stop').onclick = () => run(null,async () => {
      await closePreview();
      status('已关闭画面');
    });
    byId('Ai').onclick = () => run(byId('Ai'),async () => {
      const subject=topic.value.trim();
      if(!subject)throw new Error('请先填写图片主题');
      const original=mark.value;
      status('正在生成标记建议');
      const r=await apiJson('/api/admin/multimodal/generate-copy',{
        method:'POST', body:JSON.stringify({platform:'xhs',topic:subject,
          style:'用于图片上的自定义文字标记。title 只写一条准确的中文短句，建议 4 到 10 个字，直接描述图片。不要话题、表情、引号、承诺或虚构细节。body、keywords、music_keyword 留空。'})
      });
      if(!isActive() || mark.value!==original || topic.value.trim()!==subject)return;
      const suggestion=String(r.title||'').trim();
      if(!suggestion)throw new Error('未生成短句，请重试或手填');
      mark.value=suggestion;
      saveInputs();
      status('短句已生成，可修改后再备到手机剪贴板');
    });
    byId('Clip').onclick = () => run(byId('Clip'),async () => {
      const text=mark.value.trim();
      const id=getDeviceId();
      if(!text)throw new Error('请先填写标记文字');
      await checkDevice(id,'phone');
      await gateFor('xhs');
      if(!isActive() || getDeviceId()!==id || mark.value.trim()!==text)throw new Error('手机或标记文字已变化，请重新提交');
      const r=await apiJson('/api/admin/devices/'+id+'/phone-command',{
        method:'POST',body:JSON.stringify({action:'set_clipboard',payload:{text}})
      });
      if(isActive()&&getDeviceId()===id)clipId=r.command_id;
      status('剪贴板指令 #'+r.command_id+' 已排队。进入标记框后核对候选文字再点选');
    });

    // 使用编辑页工具图标与文字的亮度特征，不收集或上传画面。
    function locateToolbar(image) {
      const w=360,h=Math.round(w*image.naturalHeight/image.naturalWidth);
      if(!Number.isFinite(h)||h<495||h>1000)return null;
      const canvas=document.createElement("canvas");
      canvas.width=w;canvas.height=h;
      const ctx=canvas.getContext("2d");
      ctx.drawImage(image,0,0,w,h);
      const pixels=ctx.getImageData(0,0,w,h).data;
      const red=(x,y)=>{let i=(y*w+x)*4;return pixels[i]>190 && pixels[i+1]<108 && pixels[i+2]<152};
      const bright=(x,y,t)=>{let i=(y*w+x)*4;return pixels[i+1]>t&&pixels[i]>t&&pixels[i+2]>t};
      const patterns={"next":["00000000000000000000000000000000000000000","00000000000000000000000000000000001000000","00111111111111000000000000000010011000000","00000001100000000000000000000011011111100","00000001100000000000000000000011011000000","00000001110000000000000000001111111111100","00000001111000011111111111101111111111110","00000001101100000000000001000001011000000","00000001100110000000000000000011011001100","00000001000000000000000000000110011111000","00000001100000000000000000000100011110000","00000001100000000000000000000011111000000","00000001000000000000000000001111100000000","00000000000000000000000000000000000000000","00000000000000000000000000000000000000000"],"label":["0000000000000000000","0010000000100111000","0010000000010000000","0010000000100000000","0011011000100111000","0111110100000000000","0010100100011000000","0010010000111101100","0000010000000000000"],"tag":["000000000000000000000","000000001111111110000","000000011111111111000","000000111000000011100","000001110000000001100","000011100000000001100","000111000000110001100","001110000000110001100","011100000000000001100","011000000000000001110","011000000000000001100","011000000000000001100","011000000000000011000","001100000000000110000","001110000000001100000","000111000000111000000","000011100001110000000","000001111111100000000","000000111111000000000","000000000000000000000","000000000000000000000"],"text":["000000000000000000000","000000000000000000000","000111111111111110000","000111111111111110000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000110000000000","000000000000000000000","000000000000000000000","000000000000000000000"],"sticker":["000000000000000000000","000011111111111100000","001111111111111111000","001100000000000001100","011000000000000001100","011000000000000001100","011000000000000001100","011000010000010001100","011000110000111001100","011000110000110001100","011000000000000001100","011000001001000001100","011000001111000001100","011000000010000001100","011000000000001111100","011000000000001111100","001000000000001111100","001111111111111111000","000111111111111110000","000000000000000000000","000000000000000000000"],"crop":["000000000000000000000","000110000000000000000","000110000000000000000","011111111111111000000","111111111111111100000","000110000000000110000","000110000000000110000","000110000000000110000","000110000000000110000","000110000000000110000","000110000000000110000","000110000000000110000","000110000000000110000","000110000000000110000","000110000000000110000","000011111111111111110","000001111111111111110","000000000000000110000","000000000000000110000","000000000000000110000","000000000000000000000"],"adjust":["000000000000000000000","000000000000000000000","000000111100000000000","000001111110000000000","011111000111111111100","011111000111111111100","000001101110000000000","000000111100000000000","000000000000000000000","000000000000000000000","000000000000000000000","000000000000000000000","000000000001110000000","000000000011111000000","001111111110001111100","011111111110001111100","000000000111011100000","000000000011111000000","000000000000100000000","000000000000000000000","000000000000000000000"],"grid":["000000000000000000000","000011111111111100000","001111111111111111000","001100000110000001100","011000000110000001100","011000000110000001100","011000000110000001100","011000000110000001100","011000000110000001100","011000000111111111100","011000000111111111100","011000000110000001100","011000000110000001100","011000000110000001100","011000000110000001100","011000000110000001100","011000000110000001100","001111111111111111000","000111111111111110000","000000000000000000000","000000000000000000000"]};
      function score(key,x,y,s) {
        let hit=0, lit=0, n=0;
        const rows=patterns[key];
        for(let j=0;j<rows.length;j++){
          let py=Math.round(y+(j-(rows.length-1)/2)*s);
          for(let k=0;k<rows[j].length;k++){
            const b=bright(Math.round(x+(k-(rows[j].length-1)/2)*s),py,key==='label'?60:100);
            const a=rows[j][k]==="1";
            if(a)n++;
            if(b)lit++;
            if(a&&b)hit++;
          }
        }
        return 2*hit/(n+lit);
      }
      let best=0, base;
      for(let y=h-100;y<h-18;y++)for(let x=291;x<=324;x++){
        if(!red(x-24,y)||!red(x+24,y)||!red(x,y-13)||!red(x,y+13))continue;
        for(const scale of [.8,.9,1,1.1,1.2]){
          const value=score('next',x,y,scale);
          if(value>best){best=value;base={x,y,scale};}
        }
      }
      if(best<.69)return null;
      const {x,y,scale}=base;
      const cy=Math.round(y-8*scale),right=Math.floor(x-39*scale);
      const matches=[];
      for(let u=11;u<right-9;u++){
        for(let v=cy-3;v<=cy+3;v++){
          const icon=score('tag',u,v,scale);
          if(icon<.68)continue;
          const label=Math.max(...[-1,0,1].map(k=>score('label',u,Math.round(v+22*scale)+k,scale)));
          if(label>=.59)matches.push({u,v,q:icon+label});
        }
      }
      matches.sort((a,b)=>b.q-a.q);
      if(matches.length && matches.every(t=>Math.abs(t.u-matches[0].u)<5))return {x:matches[0].u/w,y:matches[0].v/h};
      let tools=0;
      for(const name of ['text','sticker','crop','adjust','grid']){
        let found=false;
        for(let u=11;u<right-9&&!found;u++)for(let v=cy-3;v<=cy+3;v++){
          if(score(name,u,v,scale)>.76){tools++;found=true;break;}
        }
      }
      return tools>=2 ? {swipe:true,x:(right-23)/w,y:cy/h}:null;
    }

    byId("Find").onclick=()=>run(byId("Find"),async()=>{
      const id=getDeviceId(), gen=viewGeneration;
      const validate=()=>{
        if(!isActive()||!id||id!==viewing||gen!==viewGeneration||id!==getDeviceId()||!fresh()||
           !control.checked||!frame.complete||!frame.naturalWidth)
          throw new Error("请先打开实时画面、允许控制并等待最新画面");
      };
      for(let attempt=0;attempt<=2;attempt++){
        await checkDevice(id,'board');
        await gateFor('xhs');
        validate();
        const pos=locateToolbar(frame);
        if(!pos)throw new Error("未识别到图片编辑工具栏，已停下。请核对页面后手动横滑");
        if(pos.swipe&&attempt===2)throw new Error("已左滑两次，仍无法确认标记，请手动核对");
        validate();
        const action=pos.swipe?{action:'swipe',x:pos.x,y:pos.y,x2:.12,y2:pos.y,hold_ms:380}:
                               {action:'tap',x:pos.x,y:pos.y};
        minFrame=Math.floor(Date.now()/1000)*1000+1000;
        const res=await apiJson('/api/admin/devices/'+id+'/manual-action',{method:'POST',body:JSON.stringify(action)});
        if(!pos.swipe){if(isActive()&&getDeviceId()===id)tapId=res.command_id;status("已定位标记，点按指令 #"+res.command_id+" 已排队。请核对标记框后点剪贴板候选");return;}
        status("已请求左滑工具栏，等待新画面再次识别");
        await new Promise(ok=>setTimeout(ok,1500));
        for(let i=0;i<16&&!fresh()&&gen===viewGeneration;i++)await new Promise(ok=>setTimeout(ok,250));
        validate();
      }
    });

    let clipId=0,tapId=0;
    const labelTest=document.createElement('button');
    labelTest.className='btn secondary';labelTest.type='button';labelTest.textContent='完成后核验标记';
    byId('Find').after(labelTest);
    const labelHistory=document.createElement('p');labelHistory.className='muted';
    labelTest.after(labelHistory);
    const verifyEndpoint=location.protocol+'//'+location.hostname+':8788/api/admin/u2/markcheck';
    async function historyLabels(){
      try{
        const r=await fetch(verifyEndpoint,{credentials:'include',cache:'no-store'});
        if(!r.ok)return;
        const data=await r.json();
        labelHistory.textContent=data.items.slice(0,4).map(i=>i.device_id+' 号机 '+i.model+' · '+i.width+'×'+i.height+' · '+(i.matched?'文字匹配':'待复核')).join(' / ')||'暂无真机核验记录';
      }catch(_){}
    }
    select.addEventListener('change',()=>{clipId=0;tapId=0});
    historyLabels();
    labelTest.onclick=()=>run(labelTest,async()=>{
      const device=getDeviceId();
      if(!clipId||!tapId||!fresh()||!device||viewing!==device)throw Error('请在本次画面中使用备到剪贴板和查找标记，点击完成并等新画面');
      const r=await fetch(verifyEndpoint,{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},
         body:JSON.stringify({device,clip:clipId,tap:tapId,label:mark.value.trim()})});
      const result=await r.json();
      if(!isActive()||device!==getDeviceId())return;
      if(!r.ok)throw Error(result.detail||'未能核验');
      status(result.matched?'标记文字与两条回执均匹配，已记录机型和画面尺寸':'未能确认图上标记文字，请人工核对，未判定通过');
      await historyLabels();
    });

    const point = event => {
      const rect=frame.getBoundingClientRect();
      const unit=value=>Math.max(0,Math.min(1,value));
      return {x:unit((event.clientX-rect.left)/rect.width),y:unit((event.clientY-rect.top)/rect.height)};
    };
    frame.addEventListener('pointerdown',event => {
      pointer=null;
      if(!control.checked || !fresh() || !viewing || !frame.complete || !frame.naturalWidth || busy || event.button!==0)return;
      pointer={...point(event),id:viewing,token:event.pointerId,at:Date.now()};
      frame.setPointerCapture?.(event.pointerId);
    });
    frame.addEventListener('pointercancel',()=>{pointer=null;});
    frame.addEventListener('pointerup',event => {
      const start=pointer;
      pointer=null;
      if(!start || event.pointerId!==start.token || start.id!==viewing || !control.checked)return;
      const end=point(event);
      const dx=Math.abs(end.x-start.x), dy=Math.abs(end.y-start.y);
      let action;
      if(dx>=0.07 && dy<0.035) action={action:'swipe',x:start.x,y:start.y,x2:end.x,y2:start.y};
      else if(dx<0.025 && dy<0.015) action={action:'tap',x:start.x,y:start.y};
      else {status('请点按，或沿工具栏做水平横滑');return;}
      run(null,async () => {
        await checkDevice(start.id,'board');
        await gateFor('xhs');
        if(!isActive() || viewing!==start.id || getDeviceId()!==start.id || !control.checked || !fresh()){
          throw new Error('画面未更新或设备已切换，请等新画面后重试');
        }
        minFrame=Math.floor(Date.now()/1000)*1000+1000;
        const r=await apiJson('/api/admin/devices/'+start.id+'/manual-action',{method:'POST',body:JSON.stringify(action)});
        status((action.action==='swipe'?'横滑':'点按')+'指令 #'+r.command_id+' 已排队，等画面刷新后核对');
      });
    });
  }

  async function renderXhsPage() {
    const root = extSections.xhs;
    if (!root) return;
    disposeXhsMarker?.();
    disposeXhsMarker = null;
    root.innerHTML = `<div class="panel"><div class="muted">正在加载设备矩阵与小红书控制台...</div></div>`;
    const { devices, materials } = await fetchDevicesAndMaterials();
    if(root.classList.contains("hidden"))return;
    const onlineCnt = devices.filter((d) => d.phone_online).length;

    root.innerHTML = `
      <div class="stats">
        <div class="stat"><span class="muted">接入手机总数</span><b>${devices.length}</b></div>
        <div class="stat"><span class="muted">手机端在线</span><b>${onlineCnt}</b></div>
        <div class="stat"><span class="muted">手机和板子均在线</span><b>${devices.filter(d=>d.phone_online&&d.esp_online).length}</b></div>
        <div class="stat"><span class="muted">无障碍状态</span><b>未核验</b></div>
      </div>

      <div class="layout">
        <div class="panel">
          <h2>📕 小红书养号与评论操控台</h2>
          <div class="field">
            <label>选择目标手机</label>
            <select id="xhsDevSelect"><option value="">请选择目标手机</option>${renderDeviceOptions(devices)}</select>
          </div>

          ${xhsMarkerPanel()}

          <div class="fsec">一 · 拉起小红书 & 界面树探针（P0 / P2）</div>
          <div class="actions" style="margin-top:6px">
            <button type="button" class="btn" id="xhsProbeBtn">🔍 拉起小红书探针 (probe_xhs)</button>
            <button type="button" class="btn secondary" id="xhsDumpBtn">🌳 抓当前界面树 (dump_ui)</button>
          </div>

          <div class="fsec">二 · 小红书快捷养号互动（基于小米 1080×2340 实测坐标）</div>
          <div class="actions" style="margin-top:6px">
            <button type="button" class="btn secondary small" id="xhsLikeBtn">❤️ 点赞笔记</button>
            <button type="button" class="btn secondary small" id="xhsFavBtn">⭐ 收藏笔记</button>
            <button type="button" class="btn secondary small" id="xhsCommentBoxBtn">💬 点评论框</button>
            <button type="button" class="btn secondary small" id="xhsScrollBtn">👆 瀑布流下滑</button>
            <button type="button" class="btn secondary small" id="xhsBackBtn">⬅ 返回</button>
          </div>

          <div class="fsec">三 · 无障碍直写文字评论（P9 phone_paste，请先聚焦输入框，粘贴后核对内容）</div>
          <div class="field">
            <label>评论内容（先点开评论框，再点一键直写）</label>
            <textarea id="xhsCommentInput" placeholder="输入中英文评论，例如：这个看起来太实用了！请问怎么联系了解下？"></textarea>
          </div>
          <div class="actions" style="margin-top:6px">
            <button type="button" class="btn" id="xhsPasteCommentBtn">✍ 无障碍直写评论</button>
          </div>

          <div class="fsec">四 · 推送图文/动图到手机相册 DCIM/HID（P1 push_media）</div>
          <div class="field">
            <select id="xhsMatSelect">${renderMaterialOptions(materials)}</select>
          </div>
          <div class="field">
            <input type="file" id="xhsLocalFile" accept="image/*,video/mp4" />
          </div>
          <div class="actions" style="margin-top:6px">
            <button type="button" class="btn secondary" id="xhsPushMediaBtn">📥 推送素材到相册</button>
          </div>
        </div>

        <div style="display:grid;gap:16px">
          <div class="panel">
            <div class="split" style="margin-bottom:10px">
              <h2 style="margin:0">📡 小红书指令提交记录</h2>
              <button type="button" class="btn small secondary" id="xhsRefreshBtn">刷新设备状态</button>
            </div>
            <pre id="xhsCmdLog" class="sci-terminal">等待下发小红书指令...（提交后请在执行队列核对回执）</pre>
          </div>
          <div class="panel">
            <h2>📱 可操控手机矩阵</h2>
            ${renderDeviceCardsHtml(devices, "小红书 · com.xingin.xhs")}
          </div>
        </div>
      </div>
    `;

    const sel = document.getElementById("xhsDevSelect");
    const log = document.getElementById("xhsCmdLog");
    const getDev = () => Number(sel && sel.value) || 0;
    wireXhsMarker(root,sel,getDev);

    root.querySelectorAll("[data-pick-dev]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (sel) { sel.value = btn.dataset.pickDev; sel.dispatchEvent(new Event("change")); }
        showToast(`已选中设备 #${btn.dataset.pickDev}`);
      });
    });
    document.getElementById("xhsRefreshBtn")?.addEventListener("click", renderXhsPage);
    document.getElementById("xhsProbeBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "probe_xhs", { wait_ms: 3000 }, log));
    document.getElementById("xhsDumpBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "dump_ui", { filename: "xhs.xml" }, log));
    document.getElementById("xhsLikeBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "hid_click", { x: 0.581, y: 0.927 }, log));
    document.getElementById("xhsFavBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "hid_click", { x: 0.751, y: 0.927 }, log));
    document.getElementById("xhsCommentBoxBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "hid_click", { x: 0.253, y: 0.933 }, log));
    document.getElementById("xhsScrollBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "hid_swipe", { x1: 0.5, y1: 0.76, x2: 0.5, y2: 0.28, duration_ms: 360 }, log));
    document.getElementById("xhsBackBtn")?.addEventListener("click", () =>
      sendPhoneCmd(getDev(), "hid_back", {}, log));
    document.getElementById("xhsPasteCommentBtn")?.addEventListener("click", () => {
      const text = (document.getElementById("xhsCommentInput")?.value || "").trim();
      if (!text) { showToast("请先输入评论文字"); return; }
      sendPhoneCmd(getDev(), "phone_paste", { text }, log);
    });
    document.getElementById("xhsPushMediaBtn")?.addEventListener("click", async () => {
      const fileInput = document.getElementById("xhsLocalFile");
      const matId = Number(document.getElementById("xhsMatSelect")?.value || 0);
      if (fileInput?.files?.length) {
        const f = fileInput.files[0];
        if (f.size > 15 * 1024 * 1024) { showToast("本地直传请小于 15MB"); return; }
        const b64 = await fileToBase64(f);
        await sendPhoneCmd(getDev(), "push_media", { base64: b64, filename: f.name, mime: f.type }, log);
      } else if (matId > 0) {
        await sendPhoneCmd(getDev(), "push_media", { material_id: matId }, log);
      } else {
        showToast("请先选择素材库条目或本地文件");
      }
    });
  }

  // ==================== Ctrl+K 快捷直达指令面板 ====================
  const cmdModal = document.getElementById("cmdModal");
  const cmdBtn = document.getElementById("cmdPaletteBtn");
  const cmdInput = document.getElementById("cmdSearchInput");
  const cmdResults = document.getElementById("cmdResults");

  function renderCmdList(query) {
    if (!cmdResults) return;
    const q = (query || "").trim().toLowerCase();
    const items = Object.entries(PAGE_META).filter(([key, m]) => {
      if (!q) return true;
      return key.includes(q) || m.title.toLowerCase().includes(q) || m.sub.toLowerCase().includes(q);
    });
    cmdResults.innerHTML = items.map(([key, m]) =>
      `<button type="button" class="cmd-item" data-cmd-key="${key}">
        <div><b>${escHtml(m.title)}</b><div><span>${escHtml(m.sub)}</span></div></div>
        <span>↵</span>
      </button>`
    ).join("") || `<div style="padding:18px;text-align:center;color:var(--muted)">未找到匹配模块</div>`;
    cmdResults.querySelectorAll("[data-cmd-key]").forEach((el) => {
      el.addEventListener("click", function () {
        const k = el.dataset.cmdKey;
        if (k === "studio" || k === "douyin" || k === "xhs") openExtPage(k);
        else jumpToNative(k);
        closeCmd();
      });
    });
  }
  function openCmd() {
    if (!cmdModal) return;
    cmdModal.classList.remove("hidden");
    renderCmdList("");
    if (cmdInput) { cmdInput.value = ""; setTimeout(() => cmdInput.focus(), 20); }
  }
  function closeCmd() { if (cmdModal) cmdModal.classList.add("hidden"); }
  if (cmdBtn) cmdBtn.addEventListener("click", openCmd);
  if (cmdInput) cmdInput.addEventListener("input", () => renderCmdList(cmdInput.value));
  if (cmdModal) cmdModal.addEventListener("click", (e) => { if (e.target === cmdModal) closeCmd(); });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (cmdModal && cmdModal.classList.contains("hidden")) openCmd(); else closeCmd();
    } else if (e.key === "Escape") closeCmd();
  });

  // 三主题切换
  const THEMES = [
    { id: "cyber", label: "✦ 赛博深空" },
    { id: "aurora", label: "◈ 极光青蓝" },
    { id: "light", label: "☀ 明亮简洁" },
  ];
  const rootEl = document.documentElement;
  const themeBtn = document.getElementById("themeToggleBtn");
  let themeIdx = THEMES.findIndex((t) => t.id === (localStorage.getItem("hid_ui_theme") || "cyber"));
  if (themeIdx < 0) themeIdx = 0;
  function applyTheme(idx) {
    themeIdx = idx % THEMES.length;
    const t = THEMES[themeIdx];
    rootEl.setAttribute("data-theme", t.id);
    localStorage.setItem("hid_ui_theme", t.id);
    if (themeBtn) themeBtn.textContent = t.label;
  }
  applyTheme(themeIdx);
  if (themeBtn) themeBtn.addEventListener("click", () => applyTheme(themeIdx + 1));

  // 全屏
  const fsBtn = document.getElementById("fullscreenBtn");
  if (fsBtn) {
    fsBtn.addEventListener("click", () => {
      if (!document.fullscreenElement) document.documentElement.requestFullscreen?.().catch(() => {});
      else document.exitFullscreen?.().catch(() => {});
    });
  }

  // 时钟
  const clockEl = document.getElementById("hdClock");
  function tick() {
    if (!clockEl) return;
    const d = new Date();
    const p = (n) => String(n).padStart(2, "0");
    clockEl.textContent = `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }
  tick();
  setInterval(tick, 1000);

  // 7x24 节能模式（一键开关背景动画画布，降低挂机浏览器 CPU/内存）
  let ecoMode = localStorage.getItem("hid_eco_mode") === "1";
  const ecoBtn = document.getElementById("ecoModeBtn");
  const canvas = document.getElementById("sciCanvas");
  function applyEco() {
    if (canvas) canvas.style.display = ecoMode ? "none" : "block";
    if (ecoBtn) {
      ecoBtn.classList.toggle("eco-on", ecoMode);
      ecoBtn.title = ecoMode ? "已开启 7×24 节能模式（点击恢复动效）" : "7×24 挂机节能模式（关闭背景动画省内存）";
    }
    localStorage.setItem("hid_eco_mode", ecoMode ? "1" : "0");
  }
  applyEco();
  if (ecoBtn) ecoBtn.addEventListener("click", () => { ecoMode = !ecoMode; applyEco(); showToast(ecoMode ? "已开启 7×24 挂机节能模式" : "已恢复背景科技动效"); });

  // 动态星云粒子画布
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext("2d");
  let w = 0, h = 0;
  const nodes = [];
  function resize() {
    w = canvas.width = window.innerWidth;
    h = canvas.height = window.innerHeight;
    if (!nodes.length) {
      for (let i = 0; i < 38; i++) {
        nodes.push({ x: Math.random() * w, y: Math.random() * h, vx: (Math.random() - 0.5) * 0.32, vy: (Math.random() - 0.5) * 0.32, r: 1.2 + Math.random() * 1.4 });
      }
    }
  }
  resize();
  window.addEventListener("resize", resize);
  let skip = 0;
  function draw() {
    requestAnimationFrame(draw);
    if (document.hidden || ecoMode) return;
    skip = (skip + 1) % 2;
    if (skip !== 0) return;
    ctx.clearRect(0, 0, w, h);
    const theme = rootEl.getAttribute("data-theme");
    const rgb = theme === "aurora" ? "45,212,191" : theme === "light" ? "37,99,235" : "56,189,248";
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      a.x += a.vx; a.y += a.vy;
      if (a.x < 0 || a.x > w) a.vx *= -1;
      if (a.y < 0 || a.y > h) a.vy *= -1;
      ctx.beginPath(); ctx.arc(a.x, a.y, a.r, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(${rgb},0.65)`; ctx.fill();
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const dist = Math.hypot(a.x - b.x, a.y - b.y);
        if (dist < 150) {
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y);
          ctx.strokeStyle = `rgba(${rgb},${((1 - dist / 150) * 0.18).toFixed(3)})`;
          ctx.lineWidth = 0.85; ctx.stroke();
        }
      }
    }
  }
  requestAnimationFrame(draw);
})();