(() => {
  'use strict';
  const el=s=>document.querySelector(s);
  const endpoint=location.protocol+"//"+location.hostname+":8788/api/admin/unified-status";
  let last=null;
  window.hidSummary=async()=>{
    const res=await fetch(endpoint,{credentials:"include",cache:"no-store",signal:AbortSignal.timeout(4500)});
    if(!res.ok)throw Error();
    const data=await res.json();
    if(!data||typeof data.version!=="string"||!data.inbox||!Array.isArray(data.campaigns))throw Error("扩展回执格式不正确");
    return data;
  };
  window.hidCheckResume=async()=>{
    try{
      const data=await window.hidSummary();
      if(!data.campaigns.length)return true;
      return confirm("仍有群发任务 "+data.campaigns.map(c=>"#"+c.id+"（"+c.pending+" 个群）").join("、")+" 等待处理，恢复后可能继续发送。已核对并继续？");
    }catch(_){alert("无法核对待发群任务，已取消恢复。请检查本机扩展。");return false;}
  };
  function decorate(){
    const rail=el("#hdEntryBox");
    if(!rail)return;
    let panel=el("#hid-unified");
    if(!panel){
      panel=document.createElement("section");
      panel.id="hid-unified";
      panel.className="hd-card";
      panel.innerHTML='<div class="hd-card-h"><b>待核对</b><span>正在核对版本</span></div><div class="hu-body" role="status"></div><button type="button" class="cp-go">查看私信</button>';
      panel.querySelector("button").onclick=()=>window.openPage("inbox");
      rail.after(panel);
    }
    const body=panel.querySelector(".hu-body");
    if(!last){body.textContent="扩展未连接，请在中控电脑打开本机地址并检查服务";return;}
    panel.querySelector(".hd-card-h span").textContent=last.version;
    const c=last.inbox;
    body.textContent=["人工接管 "+last.manual+" 台","私信排队 "+(c.queued||0)+" · 人工 "+(c.manual||0),
      "待人工核对 "+last.open_reviews+" 条","已跳过空好友作业 "+last.skipped+" 条","已存相册待核验 "+last.saved,
      last.no_friend.length?"未找到好友，需复核作业 "+last.no_friend.slice(0,5).map(n=>"#"+n).join("、"):""].filter(Boolean).join("\n");
  }
  async function update(){
    if(document.hidden||el("#appView")?.classList.contains("hidden"))return;
    try{
      last=await window.hidSummary();
    }catch(_){last=null;}
    decorate();
  }
  function init(){
    const approved=new WeakSet();
    document.addEventListener("click",async ev=>{
      const btn=ev.target.closest('#liveResume,[data-manual][data-mode="manual"]');
      if(!btn||approved.delete(btn))return;
      ev.preventDefault();ev.stopImmediatePropagation();
      const device=el("#liveForm [name=device_id]")?.value;
      if(await window.hidCheckResume()&&btn.isConnected&&device===el("#liveForm [name=device_id]")?.value){
        approved.add(btn);btn.click();approved.delete(btn);
      }
    },true);
    new MutationObserver(()=>{if(!el("#appView").classList.contains("hidden"))update()})
       .observe(el("#appView"),{attributes:true,attributeFilter:["class"]});
    document.addEventListener("click",ev=>{
      if(ev.target.closest("nav button,.mode-btn,#hdGoCockpit")){
        if(typeof closeChatDrawer==="function")closeChatDrawer();
        setTimeout(()=>{
          const active=el(".pages-stage > section:not(.hidden)");
          if(!active)return;
          if(["page-group-join","page-campaign-schedule"].includes(active.id)&&!active.querySelector(".hu-notice")){
            const note=document.createElement("p");
            note.className="hu-notice";
            note.textContent="真实任务要求微信总闸开启、设备为自动模式且手机与板子均在线。重启扩展或登录失效后，需要重新启用任务。";
            active.prepend(note);
          }
        },500);
      }
    },true);
    update();setInterval(update,15000);
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init);else init();
})();
