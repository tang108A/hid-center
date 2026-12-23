(()=>{
'use strict';
const ext=location.protocol+'//'+location.hostname+':8788',labels={media:'素材',pack:'草稿',job:'制作记录',sim:'试运行',bin:'回收站'};
const esc=t=>String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const modal=document.createElement('dialog');modal.id='hid-bin';modal.setAttribute('aria-labelledby','hc-title');document.body.append(modal);
modal.innerHTML=`<header><h2 id="hc-title">内容清理</h2><button data-close aria-label="关闭">×</button></header>
<div class="hc-sub">移入回收站后，项目会从相应列表隐藏，可随时恢复。保留原文件和执行凭证，不释放磁盘空间。</div>
<div class="hc-tabs"></div>
<div class="hc-bar"><input type="search" placeholder="搜索名称、编号、日期" aria-label="搜索清理项目"><label><input type="checkbox" data-free> 只看可清理</label><button data-refresh>刷新</button></div>
<div class="hc-head"><label><input data-all type="checkbox"> 全选可操作项</label><span></span></div>
<div class="hc-list"></div>
<footer><span role="status"></span><button data-close>关闭</button><button data-apply></button></footer>`;
const $=s=>modal.querySelector(s),ctx=()=>window.HIDPipeline?.cleaningContext?.()||{};
let tab,items=[],shown=[],busy=false,selected=new Set();
const status=t=>$('footer span').textContent=t;
const type=r=>r.key.split(':')[0];
function lock(r){
 if(tab==='bin')return '';
 if(r.lock)return r.lock;
 const c=ctx();
 if(type(r)==='media'&&c.ids?.includes(+r.key.slice(6)))return '当前稿件已选用';
 if(r.key==='pack:'+c.packageId&&(c.dirty||c.loading))return '本页正在编辑';
 return ''
}
async function request(body){
 const res=await fetch(ext+'/factory-cleanup',{credentials:'include',cache:'no-store',signal:AbortSignal.timeout(20000),...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 const data=await res.json().catch(()=>({}));
 if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'读取失败，请检查登录和扩展服务');
 return data
}
function pickable(){return shown.filter(r=>!lock(r))}
function buttons(){
 const count=pickable().length,n=selected.size,bin=tab==='bin';
 $('[data-all]').disabled=!count;
 $('[data-all]').checked=!!n&&n===count;
 $('[data-all]').indeterminate=n>0&&n<count;
 $('[data-apply]').textContent=(bin?'恢复所选':'移入回收站')+'（'+n+'）';
 $('[data-apply]').disabled=!n;
 $('.hc-head span').textContent='共 '+shown.length+' 条 · 可'+(bin?'恢复':'清理')+' '+count+' 条'
}
function draw(){
 const rows=k=>items.filter(r=>k==='bin'?r.removed:!r.removed&&type(r)===k);
 $('.hc-tabs').innerHTML=Object.entries(labels).map(([k,t])=>'<button data-tab="'+k+'" aria-pressed="'+(tab===k)+'">'+t+' <b>'+rows(k).length+'</b></button>').join('');
 const term=$('input[type=search]').value.trim().toLowerCase();
 $('[data-free]').parentElement.hidden=tab==='bin';
 shown=rows(tab).filter(r=>(tab==='bin'||!$('[data-free]').checked||!lock(r))&&[r.title,r.key,r.info,r.date,r.removed].join(' ').toLowerCase().includes(term));
 if(tab==='bin')shown.sort((a,b)=>b.removed.localeCompare(a.removed));
 $('.hc-list').innerHTML=shown.map((r,i)=>{
  const why=lock(r),k=type(r),thumb=k==='media'&&/image|gif|live/i.test(r.info);
  const when=(r.removed||r.date||'').replace('T',' ').slice(0,16);
  return '<label class="hc-item"><input type="checkbox" data-row="'+i+'" '+(why?'disabled':selected.has(r.key)?'checked':'')+'>'+
   (thumb?'<img loading="lazy" alt="" src="'+ext+'/media-ext/media/'+Number(r.key.slice(6))+'">':'<i>'+labels[k]+'</i>')+
   '<div><strong>'+esc(r.title)+'</strong><small>'+esc(r.info)+'　'+(r.removed?'移入于 ':'')+esc(when)+'</small></div><span class="'+(why?'locked':'')+'">'+esc(why|| (r.removed?'可恢复':'可清理'))+'</span></label>'
 }).join('')||'<p>'+(term?'没有匹配项':tab==='bin'?'回收站为空':'暂无符合条件的项目')+'</p>';
 buttons()
}
async function reload(msg=''){
 busy=true;modal.inert=true;selected.clear();items=[];draw();status('正在核对引用关系…');
 try{items=(await request()).items;draw();status(msg||'仅处理勾选的项目，每批最多 200 条。')}
 catch(e){status(e.message)}finally{busy=false;modal.inert=false}
}
async function apply(){
 const rows=shown.filter(r=>selected.has(r.key)),bin=tab==='bin';
 if(ctx().busy||rows.some(lock)){status('稿件状态有变化，请刷新');return}
 if(!rows.length||rows.length>200){status('每批请选择 1 至 200 条');return}
 const preview=rows.slice(0,4).map(x=>x.title.slice(0,52)).join('\n');
 if(!confirm((bin?'确认恢复 ':'确认移入回收站 ')+rows.length+' 条？\n'+preview+(rows.length>4?'\n……':'')+(bin?'':'\n随时可从回收站恢复。')))return;
 busy=true;modal.inert=true;status('正在处理…');
 try{
  await request({action:bin?'restore':'remove',items:Object.fromEntries(rows.map(r=>[r.key,r.token]))});
  await window.HIDPipeline?.cleaned?.(bin?[]:[...selected]);
  document.querySelector('#page-materials:not(.hidden) [data-hm="refresh"]')?.click();
  await reload((bin?'已恢复 ':'已移入回收站 ')+rows.length+' 条。')
 }catch(e){status(e.message+'，请刷新核对。');selected.clear();draw()}
 finally{busy=false;modal.inert=false}
}
function reset(k){tab=k;selected.clear();$('input[type=search]').value='';$('[data-free]').checked=false;status('');draw();$('.hc-list').scrollTop=0}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-clean-open]');if(!b||busy||modal.open)return;
 reset(b.dataset.cleanOpen==='media'?'media':ctx().packageId?'pack':'media');modal.showModal();reload()
});
modal.addEventListener('cancel',e=>{if(busy)e.preventDefault()});
modal.addEventListener('click',e=>{
 if(busy)return;
 const b=e.target.closest('button');if(!b)return;
 if(b.hasAttribute('data-close'))modal.close();
 if(b.dataset.tab)reset(b.dataset.tab);
 if(b.hasAttribute('data-refresh'))reload();
 if(b.hasAttribute('data-apply'))apply()
});
modal.addEventListener('input',e=>{
 const t=e.target;if(busy)return;
 if(t.type==='search'||t.hasAttribute('data-free')){selected.clear();draw()}
 if(t.hasAttribute('data-all')){selected=new Set(t.checked?pickable().slice(0,200).map(r=>r.key):[]);draw()}
 if(t.dataset.row!==undefined){
 const k=shown[+t.dataset.row].key;
 if(t.checked&&selected.size>=200){t.checked=false;status('每批最多 200 条');return}
 if(t.checked)selected.add(k);else selected.delete(k);buttons()
 }
});
})();