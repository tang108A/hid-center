(()=>{
'use strict';
const base=location.protocol+'//'+location.hostname+':8788/api/admin/u2';
const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!=null)n.textContent=txt;if(cls)n.className=cls;return n};
async function req(url,body){
 const r=await fetch(base+url,{credentials:'include',cache:'no-store',...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 const value=await r.json();
 if(!r.ok)throw Error(value.detail||'请求失败');return value;
}
const button=(txt,action)=>{const b=el('button',txt,'btn mini secondary');b.type='button';b.onclick=async()=>{
 b.disabled=true;try{await action()}catch(e){alert(e.message)}finally{b.disabled=false}
};return b};
const local=ts=>ts?new Date(ts.replace(' ','T')+'Z').toLocaleString('zh-CN',{hour12:false}):'';
const locationOK=()=>['localhost','127.0.0.1'].includes(location.hostname);
let handled=new Set();
const localSet=window.inboxHandledSet;
if(localSet)window.inboxHandledSet=()=>new Set([...localSet(),...handled]);
let viewClosed=false,offset=0,repeatView=false,oldest=false,held=new Set();
async function review(host){
 if(!host.isConnected)return;
 const seq=host.seq=(host.seq||0)+1;
 try{
 const data=await req('/review?closed='+viewClosed+'&repeated='+repeatView+'&oldest='+oldest+'&offset='+offset);
 if(!host.isConnected||host.seq!==seq)return;
 handled=new Set(data.done);held=new Set(data.repeats||[]);
 const summary=host.querySelector('summary');
 summary.textContent=(viewClosed?'已核对 ':repeatView?'疑似重复 ':'待人工核对 ')+data.total+' 条　·　疑似重复待核 '+held.size+' 条　·　跳过空好友作业 '+data.skipped+' 条　·　重复对话已归档 '+data.duplicates+' 条';
 const list=host.querySelector('.u2-list');list.replaceChildren();
 const reload=async()=>{if(offset>=data.total-1&&offset)offset-=15;await review(host)};
 const actions=el('div',null,'u2-line');
 actions.append(button(viewClosed?'查看待核对':'查看已核对',()=>{offset=0;repeatView=false;viewClosed=!viewClosed;return review(host)}),
 button(repeatView?'返回待核对':'疑似重复 ('+held.size+')',()=>{offset=0;repeatView=!repeatView;viewClosed=false;return review(host)}),
 button(oldest?'最新优先':'最早优先',()=>{offset=0;oldest=!oldest;return review(host)}),button('刷新',()=>review(host)));
 if(offset)actions.append(button('上一页',()=>{offset-=15;return review(host)}));
 if(offset+15<data.total)actions.append(button('下一页',()=>{offset+=15;return review(host)}));
 actions.append(el('span','第 '+(1+offset/15)+' 页 · 仅登记结果，不发送消息','muted'));
 list.append(actions);
 for(const row of data.items){
  const line=el('div',null,'u2-record'),msg=el('div');
  msg.append(el('strong','#'+row.id+' · '+row.device_id+' 号机 · '+(row.contact||'姓名待核对')),
   el('p',row.text||'['+row.kind+']'),el('small',local(row.created_at)+'  '+(row.reason||row.kind)+'  '+({ignored:'无需回复',replied:'人工已回复'}[row.decision]||''),'muted'));
  const ops=el('div',null,'u2-line');
  async function record(action){
   if(action==='swap'&&!confirm('确认将联系人改为「'+row.text+'」，正文改为「'+row.contact+'」？不会发送。'))return;
   if(action==='delete'){
    if(!confirm('确认删除本机中控私信 #'+row.id+'？\n'+(row.contact||'姓名待核对')+'：'+(row.text||'['+row.kind+']')+'\n\n删除后本机列表不可恢复；不会删除手机微信聊天，也不会发送任何消息。已关联接待作业或作为重复组首条的记录会被保护。'))return;
    await req('/review/'+row.id,{action,confirm:'删除本机私信记录',text:row.text,contact:row.contact});
    await window.renderInbox();const box=document.getElementById('u2-review');if(box)box.open=true;
    return reload();
   }
   await req('/review/'+row.id,{action,text:row.text,contact:row.contact});
   if(action==='swap'||action==='undo')return window.renderInbox().then(()=>{const x=document.getElementById('u2-review');if(x)x.open=true;});
   return reload();
  }
  if(viewClosed)ops.append(button('撤销登记',()=>record('undo')));
  else{
   if(row.first_id)ops.append(button('移回待核对',()=>record('separate')));
   else if(row.kind==='text'&&row.text&&row.text.length<=120&&!/已更正|已人工更正/.test(row.reason||''))ops.append(button('对调姓名和正文',()=>record('swap')));
   ops.append(button('已人工处理',()=>record('replied')),button('无需回复',()=>record('ignored')));
  }
  ops.append(button('删除本机记录',()=>record('delete')));
  line.append(msg,ops);list.append(line);
 }
 if(typeof window.paintInboxList==='function')window.paintInboxList();
 }catch(e){host.querySelector('summary').textContent='人工核对暂不可用，请检查本机扩展';}
}
function bindInbox(){
 const root=document.getElementById('page-inbox');if(!root)return;
 const setup=()=>{
  if(!root.querySelector('#inboxList')||root.querySelector('#u2-review'))return;
  const host=el('details',null,'panel u2-review');host.id='u2-review';
  host.append(el('summary','读取人工核对记录…'),el('div',null,'u2-list'));root.prepend(host);
  review(host);
 };
 new MutationObserver(setup).observe(root,{childList:true});setup();
 const paint=window.paintInboxList;
 if(paint)window.paintInboxList=function(){
  paint();
  for(const btn of root.querySelectorAll('[data-inbox-chat]')){
   const id=Number(btn.dataset.inboxChat), tr=btn.closest('tr');
   const r=lastInbox.find(i=>i.id===id);
   const action=tr.querySelector('[data-inbox-done],[data-inbox-undo]');
   if(handled.has(id)){
    tr.cells[5].textContent='已人工处理';
    action?.replaceWith(button('查看登记',()=>{repeatView=false;viewClosed=true;offset=0;const box=root.querySelector('#u2-review');box.open=true;return review(box)}));
   }else if(held.has(id)){
    tr.cells[5].textContent='疑似重复 · 暂停回复';
    action?.replaceWith(button('查看重复组',()=>{repeatView=true;viewClosed=false;offset=0;const box=root.querySelector('#u2-review');box.open=true;return review(box)}));
   }else if(r?.kind==='friend'&&r.status==='done')tr.cells[5].textContent='通知已登记';
   else if(action?.dataset.inboxDone&&['manual','failed'].includes(r?.status)){
    action.replaceWith(button('已人工处理',async()=>{await req('/review/'+id,{action:'replied'});await review(root.querySelector('#u2-review'))}));
   }
  }
  const cells32=[...root.querySelectorAll('[data-inbox-chat]')].map(btn=>{
    const id=Number(btn.dataset.inboxChat), item=lastInbox.find(i=>Number(i.id)===id);
    return item?.kind==="friend" && !handled.has(id) && !held.has(id) ? [id,btn.closest('tr').cells[5]] : null;
  }).filter(Boolean);
  if(cells32.length && window.hidFriendState32) window.hidFriendState32().then(events=>{
    for(const [id,cell] of cells32){
      const v=events.find(x=>x.inbox===id);
      if(!v || !cell.isConnected) continue;
      cell.textContent=v.assignment ? [v.accepted,v.greeting,v.home].join(" · ") : v.last_error;
      cell.title=v.last_error || "";
    }
  }).catch(()=>{});
 };
}
function bindProof(platform){
 const root=document.getElementById('page-'+platform);
 const selector=platform==='douyin'?'#dyDevSelect':'#xhsDevSelect';
 if(!root)return;
 const setup=()=>{
  const sel=root.querySelector(selector);if(!sel||root.querySelector('.u2-proof'))return;
  const panel=el('details',null,'panel u2-proof');panel.id='u2-'+platform;
  panel.innerHTML='<summary>发布结果自动核验　·　只读手机画面</summary><p class="muted">先选择上方目标手机，打开本人作品详情页。系统将在 110 秒内核对两次新画面。仅识别最近 10 分钟内的作品。小红书公开笔记请展开可见范围菜单。不会点击发布。</p><div class="u2-fields"><label>关联草稿<select name="draft"><option value="">不关联，仅核对详情</option></select></label><label>作品页作者名<input name="author" placeholder="按页面显示填写"></label><label>特征文案<input name="anchor" placeholder="作品中连续可见的 6～48 个字"></label><label>预期范围<select name="goal"><option value="private">仅自己可见</option><option value="public">公开</option></select></label></div><div class="u2-line"></div><p role="status"></p><div class="u2-results"></div>';
  const field=k=>panel.querySelector('[name='+k+']');
  const info=panel.querySelector('[role=status]'),results=panel.querySelector('.u2-results');
  let docs=[],timer=0,seq=0;
  const update=async()=>{
   clearTimeout(timer);
   if(!panel.isConnected||root.classList.contains('hidden')||!panel.open)return;
   try{
    const data=await req('/verify');results.replaceChildren();
    const filtered=data.items.filter(i=>i.platform===platform&&(!sel.value||Number(sel.value)===i.device_id));
    for(const item of filtered.slice(0,6)){
     const record=el('div',null,'u2-record');
     const label={verified:'已核验详情',mismatch:'可见范围不符',review:'需人工复核',watching:'核验中'}[item.state];
     const tag=el('strong',label,'chip '+(item.state==='verified'?'ok':item.state==='watching'?'run':'bad'));
     const range=r=>r==='public'?'公开':r==='private'?'私密':'未确认';
     record.append(tag,el('span',item.device_id+' 号机'+(item.draft_id?' · 草稿 #'+item.draft_id:'')+' · '+local(item.started)+' · 预期'+range(item.expected)+' / 识别'+range(item.actual)+' · '+item.reason));
     if(item.proof){const a=el('a','查看核验图','btn mini secondary');a.href=base+'/verify/'+item.id+'/proof';a.target='_blank';a.rel='noopener';record.append(a)}
     if(item.state==='watching')record.append(button('停止',async()=>{await req('/verify/'+item.id+'/stop',{});await update()}));
     results.append(record);
    }
    if(!filtered.length)results.append(el('span','暂无核验记录','muted'));
    if(filtered.some(r=>r.state==='watching'))timer=setTimeout(update,2500);
   }catch(e){info.textContent='请检查本机核验服务，暂时无法读取记录';}
  };
  const refresh=async()=>{
   const n=++seq;field('draft').length=1;field('anchor').value='';field('author').value='';info.textContent='';
   if(!panel.open)return;
   await update();
   try{
    const res=await fetch('/api/admin/drafts',{cache:'no-store'});
    if(!res.ok)throw Error();
    const {items}=await res.json();if(seq!==n)return;
    docs=items.filter(d=>d.platform===platform&&d.status==='album_saved'&&Number(d.target_device_id)===Number(sel.value));
    for(const doc of docs)field('draft').append(new Option('#'+doc.id+' '+doc.title,doc.id));
   }catch(_){info.textContent='草稿读取失败，暂时仅能独立核验';}
  };
  field('draft').onchange=()=>{const d=docs.find(x=>x.id===Number(field('draft').value));field('anchor').value=d?(d.title||d.body||'').slice(0,12):'';};
  panel.querySelector('.u2-line').append(button('开始自动核验',async()=>{
    const id=Number(sel.value);if(!id){info.textContent='请先选择目标手机';return;}
    try{
     const params={device:id,platform};
     for(const k of ['draft','author','anchor','goal'])params[k]=field(k).value.trim();
     const job=await req('/verify',params);
     try{
      if(!panel.isConnected||root.classList.contains('hidden')||id!==Number(sel.value))throw Error('页面或设备已切换');
      const live=await fetch('/api/admin/devices/'+id+'/view',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"minutes":2}'});
      if(!live.ok)throw Error('手机画面启动失败');
     }catch(e){await req('/verify/'+job.id+'/stop',{});throw e}
     info.textContent='正在核验，请保持作品详情页可见。画面请求两分钟后自动结束。';await update();
    }catch(e){info.textContent=e.message}
  }),button('刷新记录',update));
  panel.ontoggle=()=>panel.open?refresh():clearTimeout(timer);
  sel.addEventListener('change',refresh);
  const block=sel.closest('.field')||sel.parentElement;
  block.after(panel);
 };
 new MutationObserver(setup).observe(root,{childList:true});setup();
}
if(locationOK()){bindInbox();bindProof('douyin');bindProof('xhs')}
})();
