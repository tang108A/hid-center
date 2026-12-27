(()=>{
'use strict';
const host=location.protocol+'//'+location.hostname,main=host+':8788';
async function request(path,data,fast=false){
 const dest=main;
 const options={cache:'no-store',credentials:'include',signal:AbortSignal.timeout(12000)};
 if(data)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),keepalive:fast&&JSON.stringify(data).length<18500});
 let res;
 try{res=await fetch(dest+'/factory-v4/'+path,options)}
 catch(e){throw Error('草稿服务未连接，请检查本机扩展并重试')}
 const j=await res.json().catch(()=>null);
 if(!res.ok||!j)throw Error(typeof j?.detail==='string'?j.detail:'草稿请求失败（'+res.status+'），请核对内容或刷新');
 return j
}
const key=()=>crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2);
let cacheKey=key(),rev=0,pending=null,timer,job,last='',status='',known=0;
const notify=()=>window.dispatchEvent(new Event('hid-stash'));
function changed(obj){
 const text=JSON.stringify(obj);
 if(last===text){if(pending&&!status.startsWith('正在')){clearTimeout(timer);timer=setTimeout(()=>flush(),500)}return}
 last=text;
 pending={...JSON.parse(text),key:cacheKey,rev:++rev};
 status='正在暂存…';notify();clearTimeout(timer);timer=setTimeout(()=>flush(),600)
}
async function flush(fast=false){
 clearTimeout(timer);
 const value=pending;
 if(!value)return true;
 if(job?.value===value)return job.task;
 const task=request('recovery',value,fast).then(j=>{
   if(pending===value){pending=null;status='已暂存 · '+j.saved.slice(11,19);notify()}
   return true
 }).catch(e=>{if(pending===value){status='暂存失败，请手动保存';notify()}return false});
 job={value,task};try{return await task}finally{if(job?.value===value)job=null}
}
function detach(){
 const id={key:cacheKey,rev};
 cacheKey=key();rev=0;status='';last='';clearTimeout(timer);pending=null;job=null;notify();return id
}
async function finish(){
 const id=detach();if(!id.rev)return;
 await request('forget',id)
}
async function snapshots(){
 const res=await request('recovery');known=res.items.length;notify();return res.items
}
function explanation(r){
 const what=r.exact?'图片、标题与正文相同':r.image&&r.text?'图片和正文相同':r.image?'图片相同':'正文相同';
 return (r.platform==='xhs'?'小红书':'抖音')+' · '+r.device+' 号机 · '+r.date.slice(0,10)+' · '+what+' · '+(r.state==='verified'?'已核验':'有提交记录，待核对')
}
async function verify(version_id,device_id){
 const j=await request('check',{version_id,device_id});
 if(j.blocked)throw Error('已拦截重复提交。'+explanation(j.matches[0]));
 if(j.matches.length&&!confirm('发现相似记录，请核对后再继续。\n'+j.matches.slice(0,3).map(explanation).join('\n')+'\n仍要进入发布确认？'))throw Error('已取消，未提交');
 return j
}
window.HIDFactoryDrafts={request,changed,flush,detach,finish,snapshots,verify,explanation,
 get status(){return status},get key(){return cacheKey},get pending(){return !!pending},get count(){return known},
 async remove(item){
  await request('forget',{key:item.key,rev:item.rev})
 }
};
document.addEventListener('visibilitychange',()=>{if(document.hidden)flush(true)});
window.addEventListener('pagehide',()=>flush(true))
})();