(()=>{
'use strict';
const ext=location.protocol+'//'+location.hostname+':8788', auto='/content-auto',pack='/pack-ext/packages';
const $=q=>root.querySelector(q), esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const labels=['选择素材','发布平台','创作主题','编辑文案','图片标记','确认版本','目标设备','执行方式','提交任务','结果核验'];
const icons=['M3 4h18v16H3z M3 16l5-5 4 4 3-3 6 6 M16 8h1','', 'M4 20l10-10m-3 3 3 3 6-6-3-3-6 6z M6 3v6M3 6h6M18 16v6m-3-3h6','M13 5H4v15h16v-9M10 14l1-4 8-8 3 3-8 8-4 1z','M3 3h10l9 9-10 10-9-9z M8 8h1','M6 3h12v18H6z M9 12l2 2 5-5','M6 2h12v20H6z M11 18h2','', 'M3 11l18-8-8 18-2-8-8-2z M11 13 21 3','M12 2l9 4v6q-1 7-9 10-8-3-9-10V6z M8 12l3 3 5-6'];
const plat={xhs:'小红书',douyin:'抖音'},modes={dry:'试运行',prep:'仅准备',live:'私密提交'};
const states={queued:'排队中',submitted:'等待执行回执',simulated:'试运行完成，未发布',prepared:'已准备，未提交',verified:'作品已核验',unknown:'结果不明，禁止重发',review:'待人工核对',failed:'执行失败',cancelled:'已取消',skipped:'已跳过'};
const fresh=()=>({material_ids:[],platform:'',topic:'',style:'自然、简洁、符合平台语气',title:'',body:'',hashtags:[],comment:'',image_tags:[]});
let root,go,draft=fresh(),step=1,device=0,mode='',author='',items=[],packages=[],versions=[],runs=[],overview=null,dirty=false,busy=false,warning='',fault='',timer,seq=0,ready=false,asked=false,runId='',pending='',generationKey='',taskKey='',detail=null;
const uid=()=>crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2);
const clean=s=>[...String(s||'').normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu,'')];
const liveOnline=(dev,key)=>{let ts=String(dev?.[key]||'').replace(' ','T');if(!/(Z|[+-]\d\d:\d\d)$/i.test(ts))ts+='Z';const age=Date.now()-Date.parse(ts);return age>=-10000&&age<=70000};
const loading=()=>['queued','running'].includes(draft.generation_status);
const pic=id=>items.find(i=>i.id===Number(id)),url=id=>ext+'/media-ext/media/'+Number(id);
const btn=(text,op,cls='',disabled=false)=>'<button type="button" data-op="'+esc(op)+'" class="'+cls+'" '+(disabled?'disabled':'')+'>'+esc(text)+'</button>';
const field=(name,title,value,placeholder='',multi=false)=>'<label>'+title+(multi?'<textarea rows="3" data-field="'+name+'" placeholder="'+esc(placeholder)+'">'+esc(value)+'</textarea>':'<input autocomplete="off" data-field="'+name+'" value="'+esc(value)+'" placeholder="'+esc(placeholder)+'">')+'</label>';
const note=text=>'<div class="lf-note">'+esc(text)+'</div>';
const path=v=>encodeURIComponent(v);
async function api(endpoint,payload,method='POST'){
 const ctrl=new AbortController(),t=setTimeout(()=>ctrl.abort(),18000);
 try{const resp=await fetch(ext+endpoint,{credentials:'include',cache:'no-store',signal:ctrl.signal,...(payload?{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}:{})});
 const j=await resp.json();if(!resp.ok)throw Error(typeof j.detail==='string'?j.detail:'请求失败 '+resp.status);return j}finally{clearTimeout(t)}
}
function content(x){return {platform:x.platform,topic:x.topic.trim(),material_ids:x.material_ids,title:x.title.trim(),body:x.body.trim(),hashtags:x.hashtags,comment:x.platform==='douyin'?'':x.comment.trim(),image_tags:x.platform==='xhs'?x.image_tags:[]}}
const stable=x=>JSON.stringify(content(x),(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b))):v);
const equal=(a,b)=>stable(a)===stable(b);
function version(){return !dirty&&draft.confirmed&&versions.find(v=>v.package_id===draft.package_id&&v.snapshot&&equal(v.snapshot,draft))}
function history(){const v=version();return v?runs.filter(r=>r.version_id===v.version_id&&(!device||device===r.device_id)):[]}
function current(){const list=history().filter(r=>!mode||runmode(r)===mode);return list.find(r=>r.run_id===runId)||list[0]}
const runmode=r=>r.mode==='dry_run'?'dry':r.prepare_only?'prep':'live';
const drafts=window.HIDFactoryDrafts;
let manual=true,recovered=[],comparison=null,comparisonId=0;
function stash(){
 if(!dirty||loading())return;
 const dto=Object.fromEntries(Object.keys(fresh()).map(k=>[k,draft[k]]));
 drafts.changed({draft:dto,step:Math.min(step,6),manual,skip:asked})
}
function drawStatus(){
 if(!active())return;
 const msg=dirty?(drafts.status||'尚未暂存'):version()?'已确认 · 第 '+version().version_no+' 版':draft.package_id?'已载入稿件':'尚未保存';
 for(const el of root.querySelectorAll('#lf-save,#lf-summary small'))el.textContent=msg;
 const b=$('[data-op="recovery"]');
 if(b){const count=recovered.filter(r=>r.key!==drafts.key).length;b.textContent='恢复草稿'+(count?' · '+count:'')}
}
window.addEventListener('hid-stash',drawStatus);
async function syncList(){
 recovered=await drafts.snapshots();drawStatus()
}
async function clearSaved(){
 try{await drafts.finish();await syncList()}catch(_){warning='原暂存未清理，可在恢复草稿中核对'}
}
function recoveryHtml(){
 return '<div class="lf-audit-head"><b>自动暂存 · 最近 30 份</b><span>恢复为独立新稿，不覆盖原稿。不会恢复设备、执行方式和发布确认语。</span></div>'+
 (recovered.length?'<div class="lf-history">'+recovered.map((obj,i)=>{
 const x=obj.draft;
 return '<div><div><b>'+esc(x.title||x.topic||'未命名稿件')+'</b><small>'+esc(obj.saved.slice(0,19).replace('T',' ')+'　'+(plat[x.platform]||'未选平台')+'　'+x.material_ids.length+' 项素材　'+number(obj.step)+' '+labels[obj.step-1])+'</small><p>'+esc(x.body.slice(0,95))+'</p></div>'+
 (obj.key===drafts.key?'<small>当前编辑中</small>':btn('恢复为新稿','restore:'+i,'primary')+btn('移除','forget:'+i))+'</div>'
 }).join('')+'</div>':note('还没有暂存记录。编辑后会自动保存到本机。'))
}
// F5 uses the existing package, schedule and receipt APIs. No task endpoints.
let studio5;
function createStudio5(){
 const dlg=document.createElement('dialog');
 dlg.id='lf-studio5';dlg.setAttribute('aria-labelledby','v5-heading');document.body.append(dlg);
 const q=sel=>dlg.querySelector(sel);
 const actionBtn=(label,cmd,cl='',disabled=false)=>'<button type="button" class="'+cl+'" data-v5="'+esc(cmd)+'" '+(disabled?'disabled':'')+'>'+esc(label)+'</button>';
 const input=(label,name,value,limit,lines=0)=>'<label>'+label+(lines?'<textarea rows="'+lines+'" maxlength="'+limit+'" data-form="'+name+'">'+esc(value)+'</textarea>':'<input maxlength="'+limit+'" data-form="'+name+'" value="'+esc(value)+'">')+'</label>';
 const opt=(id,label,value)=>'<option value="'+esc(id)+'" '+(String(id)===String(value)?'selected':'')+'>'+esc(label)+'</option>';
 const val=k=>q('[data-form="'+k+'"]').value.trim();
 const notice=t=>{if(q('.v5-status'))q('.v5-status').textContent=t};
 const header={templates:'提示词模板库',duo:'一稿双平台',calendar:'发布日历'};
 let view='',locked=false,touched=false,watch,source=null;
 function frame(html,actions='',tip=''){
  dlg.dataset.view=view;
  dlg.innerHTML='<div class="v5-head"><h2 id="v5-heading">'+header[view]+'</h2><span>'+esc(tip)+'</span><button data-v5="exit" aria-label="关闭">'+glyph(symbols.close,20)+'</button></div><div class="v5-content">'+html+'</div><div class="v5-foot"><span role="status" class="v5-status"></span>'+actions+actionBtn('返回','exit')+'</div>';
 }
 function writable(){return active()&&!busy&&!loading()}
 function exit(force=false){
  if(!force&&touched&&!confirm('放弃弹窗中尚未保存的修改？'))return false;
  clearTimeout(watch);touched=false;view='';dlg.close();dlg.replaceChildren();schedule();return true
 }
 function open(k){
  if(!writable()&&k!=='calendar'){warning='请等待当前稿件生成完成';update();return}
  if(locked||dlg.open)return;
  ++seq;clearTimeout(timer);view=k;touched=false;
  if(view==='templates'){readTemplates();editTemplate(library[0])}
  if(view==='duo')initDuo();
  if(view==='calendar'){initCalendar();reloadCalendar()}
  dlg.showModal()
 }
 const builtins=[
 ['日常分享','生活记录','用第一人称记录具体场景，开头写一个真实细节。两到三段，语气自然，结尾留一个可以回答的问题。'],
 ['岗位介绍','招聘','先写岗位、工作地点与工作内容，再说排班、待遇、要求。只写已提供的信息，缺失项不编造，不承诺收入，不虚构入职体验。'],
 ['门店探访','本地生活','围绕地点、体验与注意事项展开，写出画面可见的具体细节。地址、价格、营业时间以提供的信息为准，不编造亲身经历。'],
 ['产品体验','产品介绍','从一个使用场景切入，介绍两个有依据的特点和一个适用限制。不虚构销量、评价或效果。'],
 ['实用清单','知识分享','从读者要解决的问题开始，按顺序列出可执行的步骤和易错点。避免术语堆砌，收尾用一句话总结。']
 ].map(([name,group,style],i)=>({id:'preset'+i,name,group,style,fixed:true}));
 const storage='hid.factory.templates.v1';
 let library=[],currentTemplate=null;
 function readTemplates(){
  let mine=[];
  try{mine=JSON.parse(localStorage.getItem(storage)||'[]').filter(x=>x&&['name','group','style','id'].every(k=>typeof x[k]==='string')&&!x.fixed)}catch(_){}
  library=[...mine,...builtins]
 }
 function writeTemplates(list){
  localStorage.setItem(storage,JSON.stringify(list.filter(x=>!x.fixed)));library=list
 }
 function editTemplate(x){
  currentTemplate=x;touched=false;
  const menu=library.map(t=>'<button data-v5="selectTemplate:'+esc(t.id)+'" aria-pressed="'+(x.id===t.id)+'"><strong>'+esc(t.name)+'</strong><small>'+esc(t.group)+' · '+(t.fixed?'内置':'我的')+'</small></button>').join('');
  frame('<div class="v5-library"><div class="v5-template-list">'+actionBtn('＋ 新模板','newTemplate','v5-quiet')+menu+'</div><div class="v5-editor"><div class="v5-two">'+input('模板名称','name',x.name,36)+input('业务类型','group',x.group,24)+'</div>'+
  input('提示词 · 最多 200 字','style',x.style,200,6)+
  '<small>模板只替换风格提示词。应用后回到第 03 步，确认生成前不会调用模型。</small>'+
  '<div class="v5-inline">'+actionBtn('使用当前稿件风格','take')+(x.id&&!x.fixed?actionBtn('删除模板','deleteTemplate','v5-remove'):'')+'</div></div></div>',
  actionBtn(x.fixed?'另存为我的模板':'保存模板','saveTemplate')+actionBtn('应用到当前稿件','applyTemplate','v5-main'),'自建模板保存在当前浏览器')
 }
 function templateAction(cmd,id){
  if(cmd==='newTemplate'||cmd==='selectTemplate'){
   if(touched&&!confirm('放弃本次模板修改？'))return;
   editTemplate(library.find(t=>t.id===id)||{name:'',group:'',style:''});return
  }
  if(cmd==='take'){q('[data-form=style]').value=draft.style;touched=true;return}
  if(cmd==='deleteTemplate'){
   if(!currentTemplate.fixed&&confirm('删除“'+currentTemplate.name+'”？已应用的稿件不会改变。')){
    writeTemplates(library.filter(t=>t.id!==currentTemplate.id));editTemplate(library[0]);notice('模板已删除')
   }return
  }
  const style=val('style');
  if(!style)throw Error('请填写提示词');
  if(cmd==='saveTemplate'){
   const name=val('name'),group=val('group')||'通用';
   if(!name)throw Error('请填写模板名称');
   const t={id:!currentTemplate.fixed&&currentTemplate.id||uid(),name,group,style};
   if(library.some(z=>!z.fixed&&z.id!==t.id&&z.name===name&&z.group===group))throw Error('这个业务类型下已有同名模板');
   writeTemplates([t,...library.filter(z=>z.id!==t.id)]);editTemplate(t);notice('已保存在当前浏览器');return
  }
  if(cmd==='applyTemplate'){
   if(!writable())throw Error('当前稿件不可编辑');
   if(touched&&!confirm('仅应用这次修改，不保存为模板，继续？'))return;
   exit(true);manual=false;draft.style=style;popup='step';step=3;edit();paint()
  }
 }
 const platforms=Object.keys(plat);
 const tone={xhs:'小红书图文，先给明确主题，分段写实用细节，语气自然。最多两个不同普通图片标记，首评留空。',douyin:'抖音图文，第一句话点明亮点，短句，节奏紧凑。不要标记、评论或联系方式。'};
 function styled(base,p){
  const value=[base.trim(),tone[p]].filter(Boolean).join(' ');
  return value.length<=200?value:base.trim()
 }
 let batch=null;
 function initDuo(){
  readTemplates();
  const token=JSON.stringify([draft.package_id,content(draft),draft.style]);
  if(!batch||batch.token!==token){
   const direction=draft.topic||draft.title||'';
   batch={token,topic:direction,source:draft.body,ids:[...draft.material_ids],style:{},jobs:{},req:{}};
   for(const p of platforms){
    batch.style[p]=styled(draft.style,p);
    batch.req[p]=uid()
   }
  }
  drawDuo();watchResults()
 }
 function rememberForm(){
  if(view!=='duo'||!q('[data-form=topic]'))return;
  batch.topic=val('topic');batch.source=val('source');
  platforms.forEach(p=>{if(q('[data-form='+p+']'))batch.style[p]=val(p)})
 }
 function outcome(p){
  const job=batch.jobs[p];
  if(!job)return '';
  if(job.uncertain)return '<div class="v5-error">'+esc(job.uncertain)+'</div>';
  if(['running','queued'].includes(job.generation_status))return '<div class="v5-wait">正在生成，等待结果…</div>';
  if(job.generation_status!=='done')return '<div class="v5-error">'+esc(job.generation_error||'生成未完成，请核对记录')+'</div>';
  return '<div class="v5-copy"><small>草稿已保存 · 待审核</small><b>'+esc(job.title||job.topic)+'</b><p>'+esc(job.body||'已保存主题，可继续编辑')+'</p><small>'+esc((job.hashtags||[]).map(t=>'#'+t).join(' '))+'</small></div>'+actionBtn('打开这份草稿 →','openCopy:'+p,'v5-main')
 }
 function drawDuo(){
  const started=Object.keys(batch.jobs).length>0;
  const media=batch.ids.map(id=>'<span class="v5-file">#'+Number(id)+'</span>').join('');
  const cards=platforms.map(p=>'<section class="v5-platform '+p+'"><h3><i></i>'+plat[p]+'</h3>'+
  (started?outcome(p):'<select data-prompt="'+p+'" aria-label="'+plat[p]+'提示词模板"><option value="">选择提示词模板</option>'+library.map(t=>opt(t.id,t.group+' / '+t.name,'')).join('')+'</select>'+input('本平台风格 · 最多 200 字',p,batch.style[p],200,3))+'</section>').join('');
  const paused=overview?.ops?.manual!==false||overview?.aiReady===false||!!fault;
  frame('<div class="v5-duo"><div class="v5-inline"><strong>共用素材</strong>'+(media||'<span>请先在第 01 步选素材</span>')+'</div>'+
   (started?'<h3>'+esc(batch.topic)+'</h3>':input('共同主题','topic',batch.topic,1000)+input('正文参考 · 手动建稿直接使用这段文字','source',batch.source,5000,2))+
   '<div class="v5-two">'+cards+'</div><small>'+(started?'两边分别显示结果。已保存的草稿需单独审核和确认版本。结果不明时先核对备稿箱，避免重复建稿。':
   '手动建稿会复制正文，不自动改写。AI 改写分别调用两次模型，可能产生费用。抖音稿不含图片标记。'+(paused?' 当前 AI 暂不可用，仍可手动建稿。':''))+'</small></div>',
   started?actionBtn('刷新结果','reloadPair')+actionBtn('开始另一组','resetPair'):
   actionBtn('复制为两份手动稿','createPair:manual','',!batch.ids.length)+actionBtn(paused?'AI 生成已暂停':'分别用 AI 生成','createPair:ai','v5-main',paused||!batch.ids.length),'独立草稿 · 不会发布')
 }
 async function watchResults(){
  clearTimeout(watch);
  if(view!=='duo'||!Object.values(batch.jobs).some(x=>['queued','running'].includes(x.generation_status)))return;
  watch=setTimeout(async()=>{
   if(view!=='duo')return;
   if(locked||document.hidden){watchResults();return}
   try{await refreshPair()}catch(e){notice('结果读取失败，请手动刷新')}
  },3500)
 }
 async function refreshPair(){
  const prev=batch;
  const data=await Promise.allSettled(platforms.map(p=>batch.jobs[p]?.package_id?api(pack+'/'+path(batch.jobs[p].package_id)):null));
  if(view!=='duo'||prev!==batch)return;
  data.forEach((x,i)=>{
   const item=x.value?.package;
   if(!item)return;
   batch.jobs[platforms[i]]=item;
   packages=[item,...packages.filter(t=>t.package_id!==item.package_id)]
  });
  drawDuo();watchResults();
  if(data.some(x=>x.status==='rejected'))notice('部分结果读取失败，已保留上次状态。请刷新核对。')
 }
 async function makePair(method){
  if(!writable()||Object.keys(batch.jobs).length)throw Error('当前无法创建，请核对两份结果');
  rememberForm();
  const ai=method==='ai',ids=batch.ids;
  if(!ids.length||ids.some(id=>!pic(id)))throw Error('请先选择有效素材');
  if(!batch.topic)throw Error('请填写共同主题');
  if(batch.topic.length>1000||batch.source.length>5000)throw Error('共同主题最多 1000 字，正文参考最多 5000 字');
  const prompt=[batch.topic,batch.source].filter(Boolean).join('\n参考原稿：');
  if(ai&&prompt.length>1000)throw Error('主题和正文参考合计超过生成接口的 1000 字限制，请缩短');
  if(ai&&(overview?.ops?.manual!==false||overview?.aiReady===false||fault))throw Error('AI 生成暂停');
  if(platforms.some(p=>batch.style[p].length>200))throw Error('请将各平台的风格提示词控制在 200 字以内');
  if(!ai&&draft.image_tags.some(t=>!t.text.trim()))throw Error('请先填写或移除空白标记');
  if(!confirm(ai?'将使用相同素材，请求小红书和抖音各生成一份新稿，最多两次模型调用，可能产生费用。继续？':'将新增小红书和抖音两份未确认草稿。保留原稿，不调用模型、不发布。继续？'))return;
  if(dirty&&!await drafts.flush())throw Error('原稿暂存失败，请先保存');
  notice(ai?'已请求两份文案…':'正在保存两份草稿…');
  const next={};
  await Promise.all(platforms.map(async p=>{
   const req={platform:p,topic:ai?prompt:batch.topic,material_ids:ids,style:batch.style[p],client_token:batch.req[p]};
   try{
    if(ai)next[p]=(await api(pack+'/generate',req)).package;
    else{
     const r=await drafts.request('manual',{...content(draft),...req,title:draft.title||batch.topic.slice(0,160),body:batch.source,comment:'',image_tags:p==='xhs'?draft.image_tags:[]});
     next[p]={package_id:r.package_id};
     next[p]=(await api(pack+'/'+path(r.package_id))).package
    }
   }catch(e){next[p]={...next[p],uncertain:e.message+'。请先核对备稿箱，不自动重试。'}}
  }));
  batch.jobs=next;touched=false;
  for(const item of Object.values(next))if(item.package_id&&!item.uncertain)packages=[item,...packages.filter(t=>t.package_id!==item.package_id)];
  drawDuo();paint();watchResults()
 }
 async function openCopy(p){
  const item=batch.jobs[p];
  if(!item?.package_id||!await reset())return;
  const live=(await api(pack+'/'+path(item.package_id))).package;
  exit(true);load(live);step=4;popup='step';paint()
 }
 const pad=n=>String(n).padStart(2,'0');
 const dateKey=t=>t.getFullYear()+'-'+pad(t.getMonth()+1)+'-'+pad(t.getDate());
 const minute=x=>{const [h,m]=x.split(':').map(Number);return h*60+m};
 let cal,calTicket=0;
 function initCalendar(){
  const now=new Date();cal={month:new Date(now.getFullYear(),now.getMonth(),1),day:dateKey(now),device:'',platform:'',disabled:false,plans:[],actual:[]};
  frame('<p>正在读取计划与回执…</p>')
 }
 async function reloadCalendar(){
  const ticket=++calTicket;
  try{
   const [a,b]=await Promise.all([api(auto+'/schedules'),api(auto+'/runs?limit=200')]);
   if(ticket!==calTicket||view!=='calendar')return;
   cal.plans=a.items;cal.actual=b.items;drawCalendar()
  }catch(e){if(ticket===calTicket&&view==='calendar'){frame('<p>无法读取日程</p>',actionBtn('重试','reloadCal'));notice(e.message)}}
 }
 function daySlots(plan){
  if(plan.mode==='fixed')return [...new Set(plan.fixed_times.map(minute))];
  const low=minute(plan.window_start),high=minute(plan.window_end),n=Math.max(1,plan.times_per_day);
  return Array.from({length:n},(_,i)=>low+(high-low)*i/Math.max(n-1,1))
 }
 function collect(first){
  const days=new Map(),keys=new Set(),now=Date.now();
  function add(time,row){
   if(isNaN(time)||cal.device&&+cal.device!==row.device||cal.platform&&cal.platform!==row.platform)return;
   const k=dateKey(time),list=days.get(k)||[];
   list.push({...row,time});days.set(k,list)
  }
  for(const x of cal.actual){
   const t=new Date(x.run_at||x.slot_at);
   keys.add(x.schedule_id+'|'+x.device_id+'|'+Math.floor(new Date(x.slot_at).getTime()/1000));
   add(t,{title:x.title||'任务 '+x.run_id.slice(0,8),platform:x.platform,device:x.device_id,kind:x.mode==='dry_run'?'trial':x.prepare_only?'prepare':'live',text:states[x.state]||x.state})
  }
  const start=dateKey(first),last=dateKey(new Date(first.getFullYear(),first.getMonth(),first.getDate()+41));
  for(const p of cal.plans){
   if(!p.enabled&&!cal.disabled)continue;
   const clocks=daySlots(p);
   const from=new Date(p.next_run_at||0).getTime();
   for(let off=-Math.ceil((p.device_ids.length-1)*p.stagger_min/1440);off<42;off++){
    const date=new Date(first.getFullYear(),first.getMonth(),first.getDate()+off),key=dateKey(date);
    if((p.start_date&&key<p.start_date)||(p.end_date&&key>p.end_date))continue;
    for(const m of clocks){
     const slot=date.getTime()+Math.round(m*60000);
     if(slot<now||p.enabled&&slot+1000<from)continue;
     p.device_ids.forEach((id,i)=>{
      const when=new Date(slot+Math.round(i*p.stagger_min*60000));
      if(dateKey(when)<start||dateKey(when)>last||keys.has(p.schedule_id+'|'+id+'|'+Math.floor(slot/1000)))return;
      add(when,{title:p.name,platform:p.platform,device:id,kind:p.enabled?'plan':'disabled',text:p.enabled?'计划试运行':'未启用 · 仅预览'})
     })
    }
   }
  }
  return days
 }
 function drawCalendar(){
  const m=cal.month,first=new Date(m.getFullYear(),m.getMonth(),1-(m.getDay()+6)%7);
  const days=collect(first),today=dateKey(new Date()),selected=cal.day,rows=(days.get(selected)||[]).sort((a,b)=>a.time-b.time);
  const ids=[...new Set([...(overview?.devices||[]).map(z=>z.id),...cal.actual.map(r=>r.device_id),...cal.plans.flatMap(s=>s.device_ids)])].sort((a,b)=>a-b);
  const filters='<div class="v5-calendarbar">'+actionBtn('‹','month:-1')+'<b>'+m.getFullYear()+' 年 '+pad(m.getMonth()+1)+' 月</b>'+actionBtn('›','month:1')+actionBtn('今天','today')+
   '<select aria-label="筛选平台" data-cal="platform">'+opt('','全部平台',cal.platform)+Object.entries(plat).map(([id,n])=>opt(id,n,cal.platform)).join('')+'</select><select data-cal="device" aria-label="筛选设备">'+opt('','全部设备',cal.device)+ids.map(id=>opt(id,id+' 号机',cal.device)).join('')+'</select>'+
   '<label><input type="checkbox" data-cal="disabled" '+(cal.disabled?'checked':'')+'> 预览未启用</label></div>';
  const cells=Array.from({length:42},(_,i)=>{
   const t=new Date(first.getFullYear(),first.getMonth(),first.getDate()+i),date=dateKey(t),events=days.get(date)||[];
   const live=events.filter(e=>e.kind==='live').length,off=events.filter(e=>e.kind==='disabled').length;
   const trial=events.length-live-off;
   return '<button data-v5="day:'+date+'" aria-pressed="'+(selected===date)+'" aria-label="'+date+' 共 '+events.length+' 项" class="'+(t.getMonth()!==m.getMonth()?'outside ':'')+(today===date?'today':'')+'"><b>'+t.getDate()+(today===date?' · 今':'')+'</b><span>'+
    (live?'<i class="live">实 '+live+'</i>':'')+(trial?'<i>演 '+trial+'</i>':'')+(off?'<i class="disabled">停 '+off+'</i>':'')+'</span></button>'
  }).join('');
  const detail=rows.map(x=>'<div class="v5-slot '+x.kind+'"><div><b>'+pad(x.time.getHours())+':'+pad(x.time.getMinutes())+'</b> '+esc(plat[x.platform]||x.platform)+' · '+x.device+' 号机</div><strong>'+esc(x.title)+'</strong><small>'+esc((x.kind==='live'?'真机 · ':x.kind==='prepare'?'仅准备 · ':x.kind==='trial'?'试运行 · ':'')+x.text)+'</small></div>').join('');
  frame(filters+'<div class="v5-calendar"><div class="v5-month">'+[...'一二三四五六日'].map(x=>'<strong>周'+x+'</strong>').join('')+cells+'</div><div class="v5-agenda"><h3>'+selected.slice(5)+'　'+rows.length+' 项</h3><div>'+(detail||'<p>当天暂无安排</p>')+'</div></div></div>'+
   '<div class="v5-inline v5-key"><span>实 · 真机记录</span><span>演 · 试运行、仅准备及预计试运行</span><span>停 · 未启用</span></div>',
   actionBtn('刷新','reloadCal')+actionBtn('管理定时计划','plans','v5-main'),'按本机时间 · 最近 200 条流水线记录');
  notice(overview?.ops?.manual?'全局暂停中。计划时间仅供预览，不代表已执行。':'定时仅支持试运行。预计安排不代表已发布。')
 }
 async function command(cmd,id){
  if(cmd==='exit')exit();
  else if(view==='templates')templateAction(cmd,id);
  else if(cmd==='createPair')await makePair(id);
  else if(cmd==='openCopy')await openCopy(id);
  else if(cmd==='reloadPair')await refreshPair();
  else if(cmd==='resetPair'&&confirm('原稿和已创建的草稿都会保留。若结果还未返回，请先检查备稿箱，避免重复生成。开始新一组？')){batch=null;initDuo()}
  else if(cmd==='reloadCal')await reloadCalendar();
  else if(cmd==='today'){const t=new Date();cal.month=new Date(t.getFullYear(),t.getMonth(),1);cal.day=dateKey(t);drawCalendar()}
  else if(cmd==='month'){cal.month=new Date(cal.month.getFullYear(),cal.month.getMonth()+Number(id),1);cal.day=dateKey(cal.month);drawCalendar()}
  else if(cmd==='day'){cal.day=id;drawCalendar()}
  else if(cmd==='plans'){exit(true);if(popup)closePopup();go('schedule','plans')}
 }
 dlg.addEventListener('click',async e=>{
  const op=e.target.closest('[data-v5]')?.dataset.v5;
  if(!op||locked)return;
  locked=true;dlg.setAttribute('aria-busy','true');
  const [cmd,id]=op.split(':');
  try{await command(cmd,id)}catch(err){notice(err.message)}
  finally{locked=false;dlg.removeAttribute('aria-busy')}
 });
 dlg.addEventListener('input',e=>{if(e.target.dataset.form)touched=true});
 dlg.addEventListener('change',e=>{
  const el=e.target;
  if(el.dataset.cal){cal[el.dataset.cal]=el.type==='checkbox'?el.checked:el.value;drawCalendar()}
  if(el.dataset.prompt){
   const t=library.find(t=>t.id===el.value);
   if(t){q('[data-form='+el.dataset.prompt+']').value=styled(t.style,el.dataset.prompt);touched=true}
  }
 });
 dlg.addEventListener('cancel',e=>{e.preventDefault();if(!locked)exit()});
 dlg.addEventListener('keydown',e=>{if(e.key==='Escape'||e.ctrlKey&&e.key.toLowerCase()==='k')e.stopPropagation()});
 return {open,active:()=>dlg.open,close:()=>{if(dlg.open)exit(true)}}
}
let markIndex=-1;
function markPanel(){
 const ids=draft.material_ids.filter(id=>pic(id)?.kind==='image');
 const id=ids.includes(draft.material_ids[mediaIndex])?draft.material_ids[mediaIndex]:ids[0];
 if(!id)return note('请先在第 01 步选择静态图片。')+btn('选择素材','step:1')+btn('不添加标记','skip');
 mediaIndex=draft.material_ids.indexOf(id);
 const list=draft.image_tags.map((t,i)=>({...t,i})).filter(t=>t.material_id===id);
 if(!list.some(t=>t.i===markIndex))markIndex=list[0]?.i??-1;
 const marks=list.map(t=>'<button type="button" class="v5-pin" aria-label="拖动标记 '+(t.i+1)+'" data-pin="'+t.i+'" aria-pressed="'+(markIndex===t.i)+'" style="left:'+Number(t.x)*100+'%;top:'+Number(t.y)*100+'%"><span>'+esc(t.text||'标记文字')+'</span></button>').join('');
 const fields=list.map(t=>'<div class="lf-tag" data-pin-edit="'+t.i+'">'+field('tag:'+t.i,'标记 '+(t.i+1)+' · '+esc(({text:'文字',account:'账号',location:'地点'})[t.kind]||t.kind),t.text)+
 '<small data-coord="'+t.i+'">'+coord(t)+'</small>'+btn('居中','center:'+t.i)+btn('移除','del:'+t.i)+'</div>').join('');
 return '<div class="lf-row"><div class="v5-photos">'+ids.map(mid=>btn('图片 #'+mid,'photo:'+mid,id===mid?'chosen':'')).join('')+'</div>'+btn('＋ 新增标记','tag:'+id,'primary',list.length>=4||loading())+'</div>'+
 '<div class="v5-stage"><div class="v5-image"><img alt="标记位置预览" draggable="false" src="'+url(id)+'">'+marks+'</div></div>'+
 '<small>拖动圆点或用方向键调整位置。坐标保存在稿件中，手机端仍由小红书放置。真机最多两个普通文字标记，逐条验证。</small>'+
 fields+btn('不添加标记','skip')
}
const coord=t=>'X '+Math.round(t.x*100)+'%　Y '+Math.round(t.y*100)+'%';
function positionPin(el){
 const i=+el.dataset.pin,t=draft.image_tags[i];if(!t)return;
 el.style.left=t.x*100+'%';el.style.top=t.y*100+'%';
 el.querySelector('span').textContent=t.text||'标记文字';
 const box=el.parentElement,txt=el.querySelector('span');
 const w=box.clientWidth,h=box.clientHeight;
 txt.style.maxWidth=Math.max(16,w-8)+'px';
 txt.style.left=Math.min(w-t.x*w-txt.offsetWidth-2,Math.max(2-t.x*w,12))+'px';
 txt.style.top=t.y*h<txt.offsetHeight+6?'12px':(-txt.offsetHeight-7)+'px';
 const pos=$('[data-coord="'+i+'"]');if(pos)pos.textContent=coord(t)
}
function pinEvents(){
 const each=()=>{
  const img=$('.v5-image img');
  if(img?.naturalWidth&&img.naturalHeight){
   const stage=img.closest('.v5-stage');
   const k=Math.min(stage.clientWidth/img.naturalWidth,stage.clientHeight/img.naturalHeight);
   img.parentElement.style.width=img.naturalWidth*k+'px';img.parentElement.style.height=img.naturalHeight*k+'px'
  }
  root.querySelectorAll('[data-pin]').forEach(positionPin)
 };
 root.addEventListener('load',ev=>{if(ev.target.matches('.v5-image img'))each()},true);
 window.addEventListener('resize',each);
 let drag=null;
 function select(el){markIndex=+el.dataset.pin;root.querySelectorAll('[data-pin]').forEach(p=>p.setAttribute('aria-pressed',String(p===el)))}
 function move(el,x,y){
  const t=draft.image_tags[+el.dataset.pin];if(!t||loading()||busy)return;
  const clamp=v=>Math.round(10000*Math.min(.97,Math.max(.03,v)))/10000;
  const a=clamp(x),b=clamp(y);
  if(t.x===a&&t.y===b)return;
  t.x=a;t.y=b;positionPin(el);edit();update()
 }
 root.addEventListener('pointerdown',ev=>{
  const el=ev.target.closest('[data-pin]');if(!el||ev.button!==0||!ev.isPrimary||busy||loading())return;
  select(el);const rect=el.parentElement.getBoundingClientRect();if(!rect.width||!rect.height)return;
  const t=draft.image_tags[markIndex];
  drag={el,rect,pointer:ev.pointerId,startX:ev.clientX,startY:ev.clientY,x:t.x,y:t.y};el.setPointerCapture(ev.pointerId)
 });
 root.addEventListener('pointermove',ev=>{
  if(!drag||ev.pointerId!==drag.pointer)return;
  const {el,rect,startX,startY,x,y}=drag;
  move(el,x+(ev.clientX-startX)/rect.width,y+(ev.clientY-startY)/rect.height)
 });
 for(const type of ['pointerup','pointercancel','lostpointercapture'])root.addEventListener(type,e=>{if(drag?.pointer===e.pointerId)drag=null});
 root.addEventListener('keydown',ev=>{
  const el=ev.target.closest('[data-pin]');if(!el||!ev.key.startsWith('Arrow'))return;
  ev.preventDefault();select(el);const t=draft.image_tags[markIndex],v=ev.shiftKey?.05:.01;
  move(el,t.x+(ev.key==='ArrowLeft'?-v:ev.key==='ArrowRight'?v:0),t.y+(ev.key==='ArrowUp'?-v:ev.key==='ArrowDown'?v:0))
 });
 root.addEventListener('focusin',ev=>{const i=ev.target.closest('[data-pin-edit]')?.dataset.pinEdit;if(i!=null){const el=$('[data-pin="'+i+'"]');if(el)select(el)}})
}

function selectMethod(){
 return '<div class="lf-method">'+btn('手动创作','method:manual',manual?'chosen':'',loading())+btn('AI 生成','method:ai',!manual?'chosen':'',loading())+'</div>'+
 field('topic',manual?'创作主题（可选）':'创作主题',draft.topic,manual?'不填时使用标题':'这条内容想表达什么？',true)+
 (manual?note('可以直接进入下一步写文案。保存草稿后进入备稿箱，不调用 AI，不操作手机。'):
 field('style','文案风格',draft.style)+btn(loading()?'生成中…':draft.package_id?'另生成一稿':'生成文案','generate','primary',loading()||overview?.ops?.manual!==false||overview?.aiReady===false||!!fault||!checks()[0]||!draft.platform)+note('生成会调用现有 AI 模型，可能产生费用。生成后可以修改标题、正文和话题。'))
}
function forgetComparison(){comparison=null;++comparisonId}
async function inspectCopy(){
 const turn=++comparisonId,ver=version(),origin=device;
 comparison={running:true};
 try{
 const j=await drafts.request('check',ver?{version_id:ver.version_id,device_id:origin}:{draft:content(draft),device_id:origin});
 if(turn!==comparisonId||device!==origin)return;
 if(!Array.isArray(j.matches))throw Error('未收到查重结果');
 comparison=j
 }catch(e){if(turn===comparisonId)comparison={error:e.message}}
 if(active()&&turn===comparisonId)update()
}
function reviewBox(){
 if(!draft.platform||(!draft.body.trim()&&!draft.material_ids.length))return '';
 const c=comparison;
 const msg=!c?'核对中控内的真实发布记录':c.running?'正在查重…':c.error?'未完成查重 · '+c.error:c.blocked?'同平台、同设备已有相同图文，禁止重复提交':c.matches.length?'发现 '+(c.total||c.matches.length)+' 条相似记录':'未发现相同素材或正文';
 return '<div class="lf-duplicate '+(c?.blocked||c?.error?'lf-stop':c?.matches?.length?'lf-notice':'')+'"><div class="lf-row"><b>发布查重 · '+esc(msg)+'</b>'+btn('重新查重','inspect','lf-link',!!c?.running)+'</div>'+
 (c?.matches||[]).slice(0,3).map(x=>'<p>'+esc(drafts.explanation(x))+'</p>').join('')+
 '<small>按图片、标题和正文比对，不含试运行和仅准备。'+(!device?'选择设备后再判断是否拦截。':'')+'</small></div>'
}
async function ensureDraft(){
 if(!draft.platform)throw Error('请先选择发布平台');
 if(!manual)throw Error('请先生成文案，或在第 03 步选择手动创作');
 const value={...content(draft),style:draft.style,client_token:drafts.key};
 const result=await drafts.request('manual',value);
 const created=(await api(pack+'/'+path(result.package_id))).package;
 if(!created||created.confirmed||created.platform!==draft.platform||created.title!==draft.title.trim()||created.body!==draft.body.trim())throw Error('稿件已有变更，请重新核对');
 draft={...fresh(),...created};dirty=false;
 packages=[structuredClone(draft),...packages.filter(x=>x.package_id!==created.package_id)];
 await clearSaved()
}

function load(x){
 sourceView='saved';drafts.detach();forgetComparison();manual=!x.package_id||x.model==="manual";
 mediaIndex=0;findMedia='';
 draft={...fresh(),...structuredClone(x)};if(draft.platform==='douyin')draft.comment='';dirty=false;runId='';author='';mode='';device=0;detail=null;asked=false;warning='';pending='';taskKey='';generationKey='';
 const list=history(),r=list.find(a=>['unknown','review','queued','submitted'].includes(a.state))||list[0];
 if(r){device=r.device_id;mode=runmode(r);runId=r.run_id}
 step=r?10:next();
}
function checks(){
 const v=version(),r=current(),ids=draft.material_ids,passed=mode==='live'&&!!r&&r.state==='verified'&&!r.prepare_only&&runmode(r)==='live';
 const media=ids.length>0&&ids.every(id=>pic(id)),text=!!(draft.title.trim()&&draft.body.trim());
 return [media,!!plat[draft.platform],manual?!!(draft.topic.trim()||draft.title.trim()||draft.body.trim()):!!draft.package_id&&!loading()&&(text||!['failed','unknown'].includes(draft.generation_status))&&!!draft.topic.trim(),text,draft.platform==='douyin'||(draft.image_tags.length>0&&draft.image_tags.every(t=>t.text.trim()))||asked||!!v,!!v,!!device,!!mode,!!r&&mode===runmode(r),passed]
}
function next(){const n=checks().findIndex(v=>!v);return n<0?10:n+1}
function blockers(){
 const n=checks(),fail={},r=current(),live=mode==='live'||mode==='prep',tags=draft.image_tags;
 if(fault)fail[1]=fault;
 else if(!items.length&&!catalog?.items.some(x=>x.select))fail[1]='请先选入或导入原素材';
 else if(draft.material_ids.length&&!n[0])fail[1]='稿件引用的素材缺失或已移出抖红分组';
 if(draft.image_tags.some(t=>!t.text.trim()))fail[5]='有空白标记，请填写或移除';
 if(!manual&&!n[2]&&overview?.aiReady===false)fail[3]='文案模型未配置，请检查 AI 接口';
 if(!manual&&!n[2]&&overview?.ops?.manual)fail[3]=['全局转人工中，AI 生成已暂停',fail[3]].filter(Boolean).join('。');
 if(!manual&&['unknown','failed'].includes(draft.generation_status)&&!n[3])fail[3]=draft.generation_error||'生成异常，请检查记录';
 if(device&&!overview?.devices?.some(d=>d.id===device&&d.enabled))fail[7]='请选择已启用的手机';
 if(live){
 if(pic(draft.material_ids[0])?.source_gate)fail[1]=pic(draft.material_ids[0]).source_gate+'，请打开素材台账核对';
 const dev=overview?.devices?.find(d=>d.id===device);
 const online=k=>liveOnline(dev,k);
 if(!fail[1]&&(draft.material_ids.length!==1||!['image',...(draft.platform==='douyin'?['video']:[])].includes(pic(draft.material_ids[0])?.kind)))fail[1]='真机限单图或一条抖音竖版 MP4';
 const chars=clean(draft.title);
 if(draft.comment.trim()||chars.length<6||new Set(chars).size<4)fail[4]=[draft.comment.trim()?'真机需清空首评':'',chars.length<6||new Set(chars).size<4?'标题至少六个有效字符，且至少四个不同字符':''].filter(Boolean).join('。');
 if(tags.length>2||new Set(tags.map(t=>clean(t.text))).size!==tags.length||tags.some(t=>t.kind!=='text'||t.material_id!==draft.material_ids[0]||clean(t.text).length<3||clean(t.text).length>16))fail[5]='真机支持两个互不重复的 3 至 16 字普通文字标记';
 if(n[5]&&!version().snapshot.media_sha256)fail[6]='版本缺少素材校验值，请重新确认';
 if(![1,2].includes(device)||!dev?.enabled||dev.control_mode!=='manual'||!online('phone_last_seen')||!online('esp_last_seen'))fail[7]='需选 1 或 2 号机，单机人工接管，手机和控制板均在线';
 if(dev?.input_mode&&dev.input_mode!=='hid')fail[7]='请将设备输入方式切换为 HID 板子';
 if(runs.some(a=>a.mode==='live'&&['queued','submitted'].includes(a.state)))fail[9]='已有真机任务在途，请等待回执';
 if(overview?.platform_gate!==draft.platform)fail[9]=['平台闸尚未切到'+(plat[draft.platform]||'目标平台'),fail[9]].filter(Boolean).join('。');
 }
 if(overview?.ops?.manual!==false)fail[9]=overview?['全局转人工中，任务执行已暂停',fail[9]].filter(Boolean).join('。'):'运行状态未知，请刷新';
 if(mode==='live'&&(comparison?.error||comparison?.blocked))fail[9]=comparison.blocked?'同平台、同设备已有相同图文，请先核对回执':'查重未完成，请重试';
 if(pending)fail[9]=pending;
 if(history().some(x=>['queued','submitted'].includes(x.state)))fail[9]='本稿有在途任务，请查看回执';
 if(live&&history().some(x=>x.mode==='live'&&['unknown','review','verified'].includes(x.state)))fail[9]='该设备已有发布或待核结果，禁止重复提交';
 if(r&&['unknown','review','failed','skipped','cancelled'].includes(r.state))fail[10]=r.error||states[r.state];
 return fail
}
const number=i=>String(i).padStart(2,'0');
const glyph=(path,size=20)=>'<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+path+'"/></svg>';
const symbols={
 close:'M6 6l12 12M18 6 6 18',ok:'M5 12l4 4L19 6',alert:'M12 8v5m0 3v.1 M12 2a10 10 0 1 1-.1 0Z',
 line:'M3 4h6v6H3z M15 14h6v6h-6z M9 7h7a2 2 0 0 1 2 2v5 M6 10v5a2 2 0 0 0 2 2h3',
 next:'M4 12h16m-6-6 6 6-6 6',refresh:'M20 11a8 8 0 1 0-1 5M20 4v7h-7',plus:'M12 5v14M5 12h14',
 bin:'M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3M10 10v7m4-7v7',
 list:'M9 5h12M9 12h12M9 19h12M2 5l1 1 2-2m-3 8 1 1 2-2m-3 8 1 1 2-2',
 idle:'M12 3a9 9 0 1 1-.1 0Z M12 8v5l3 2',
 dry:'M4 4h16v12H4zM12 16v4M8 20h8M10 8l4 2-4 2z',
 prep:icons[6], live:'M5 10h14v11H5z M8 10V7a4 4 0 1 1 8 0v3M12 14v3'
};
icons[1]=icons[7]=symbols.line;
let popup='',focusOp='',mediaIndex=0,findMedia='',layoutFrame,restoreFocus=null;
const hints=['选择图片或视频','选择发布平台','手动创作或 AI 生成','填写标题与正文','确认是否添加','保存确认版本','选择一台手机','选择执行方式','核对后提交','等待执行回执'];
const statusName={done:'已通过',now:'当前',blocked:'受阻',wait:'待处理',skip:'已跳过',paused:'未发布',running:'处理中'};
function model(){
 const n=checks(),raw=blockers(),r=current(),cursor=next(),finished=n[9],recorded=n[8],terminal=recorded&&['simulated','prepared'].includes(r.state);
 const facts=[draft.material_ids.length?'已选 '+draft.material_ids.length+' 项':(catalog?'抖红 '+items.length+' · 本地 '+catalog.items.length:items.length+' 项可选'),plat[draft.platform],loading()?'正在生成…':manual?draft.topic||'手动创作':draft.topic,draft.title,draft.platform==='douyin'?'抖音跳过':draft.image_tags.length?draft.image_tags.length+' 个标记':n[4]?'不添加':'小红书可选',version()?'第 '+version().version_no+' 版':'待核对',device?device+' 号机':'未选设备',modes[mode],recorded?'已登记':null,r?states[r.state]||r.state:null];
 let progress=0;
 const rows=labels.map((title,j)=>{
  const i=j+1,reason=finished||recorded&&i<10?'':raw[i]||'';
  const passed=finished||recorded&&i<10||progress===j&&n[j]&&!reason;
  if(passed)progress++;
  const state=reason?'blocked':i===5&&draft.platform==='douyin'?'skip':passed?'done':i===10&&terminal?'paused':i===3&&loading()||i===10&&recorded?'running':cursor===i?'now':'wait';
  const fact=facts[j]||hints[j];
  return {i,title,state,reason,fact,passed,description:reason||fact,status:statusName[state]}
 });
 const errors=rows.filter(v=>v.reason);
 return {rows,errors,progress,finished,target:recorded?10:Math.min(cursor,errors[0]?.i||10),r}
}
function fork(v){
 const selected=v.i===2?draft.platform:mode;
 const set=v.i===2?plat:modes;
 return '<div class="lf-node lf-fork '+v.state+'" data-n="'+v.i+'"><button class="lf-fork-name" data-op="step:'+v.i+'"><em>'+number(v.i)+'</em>'+v.title+'</button><div class="lf-legs">'+
 Object.entries(set).map(([k,t])=>'<button data-op="branch:'+k+'" class="lf-leg '+(selected===k?'chosen':'')+'" aria-pressed="'+(selected===k)+'" title="打开'+t+'设置">'+(v.i===2?'<i class="lf-brand '+k+'">'+(k==='xhs'?'红':'♪')+'</i>':glyph(symbols[k],16))+'<b>'+t+'</b><i class="lf-radio"></i></button>').join('')+'</div></div>'
}
function node(v){
 if([2,8].includes(v.i))return fork(v);
 const {i,title,state,status,description,fact}=v;
 return '<button class="lf-node lf-box '+state+'" data-n="'+i+'" data-op="step:'+i+'" title="'+esc(description)+'" aria-label="'+esc(number(i)+' '+title+' · '+status+' · '+description)+'">'+
 '<span class="lf-rank"><em>'+number(i)+'</em><span>'+(state==='done'?glyph(symbols.ok,14):state==='blocked'?glyph(symbols.alert,13):'')+status+'</span></span>'+
 '<span class="lf-node-name">'+glyph(icons[i-1],21)+title+'</span><small>'+esc(v.reason?shortReason(v):fact)+'</small></button>'
}
function shortReason(v){
 if(v.i===3&&overview?.ops?.manual&&!loading())return 'AI 生成暂停';
 if(v.i===9&&v.reason.includes('全局转人工'))return '全局转人工';
 if(v.i===7)return '设备条件不符';
 return v.reason
}
function graph(){
 const {rows,errors,progress,finished,target,r}=model(),t=rows[target-1],track=$('#lf-track');
 const markup='<div class="lf-grid">'+rows.map(node).join('')+'</div>';
 if(track.dataset.map!==markup){
 const last=track.contains(document.activeElement)?document.activeElement.dataset.op:'';
 track.innerHTML='<svg id="lf-links" aria-hidden="true"></svg>'+markup;track.dataset.map=markup;
 if(last)track.querySelector('[data-op="'+last+'"]')?.focus({preventScroll:true});
 }
 $('#lf-count').textContent=finished?'已闭环':progress+' / 10';
 $('#lf-meter').innerHTML=rows.map(v=>'<i class="'+v.state+'"></i>').join('');
 $('#lf-summary').innerHTML='<b>'+esc(draft.title||draft.topic||'新稿件')+'</b><small>'+esc(dirty?'有未保存的输入':version()?'已确认 · 第 '+version().version_no+' 版':draft.package_id?'已载入稿件':'尚未保存')+'</small>';
 const action=finished?'查看核验':r&&target===10?'查看回执':t.reason?'处理卡点':'继续处理';
 $('#lf-state').innerHTML='<div class="lf-path-next '+t.state+'"><span>'+number(target)+'</span><div><strong>'+esc(t.title)+'</strong><small title="'+esc(t.description)+'">'+esc(t.reason||((r&&target===10)||loading()&&target===3?t.fact:hints[target-1]))+'</small></div></div>'+
 '<button class="lf-audit '+(errors.length?'has-errors':'')+'" data-op="audit">'+glyph(symbols.list,18)+'发布前检查'+(errors.length?'<b>'+errors.length+' 处受阻</b>':'')+'</button><button class="primary" data-op="step:'+target+'">'+action+glyph(symbols.next,17)+'</button>';
 const msg=$('#lf-message');msg.textContent=warning||fault;msg.hidden=!msg.textContent||!!popup;
 requestFit()
}
function requestFit(){cancelAnimationFrame(layoutFrame);layoutFrame=requestAnimationFrame(fit)}
function fit(){
 if(!active()||!$('.lf-layout'))return;
 const area=$('.lf-layout');
 const top=area.getBoundingClientRect().top+scrollY;
 area.style.height=innerWidth>=980?Math.min(980,Math.max(452,innerHeight-top-14))+'px':'';
 drawLines()
}
function drawLines(){
 const svg=$('#lf-links');if(!svg||!svg.clientWidth)return;
 const rect=svg.getBoundingClientRect();
 const box=el=>{
  const a=el.getBoundingClientRect();
  return {x:a.left-rect.left,y:a.top-rect.top+a.height/2,right:a.right-rect.left,center:a.left-rect.left+a.width/2,top:a.top-rect.top,bottom:a.bottom-rect.top}
 };
 const parts=[],cells=[...root.querySelectorAll('.lf-grid>.lf-node')];
 const tone=el=>el.classList.contains('blocked')?'red':el.matches('.done,.skip')?'on':el.matches('.running,.now')?'active':'off';
 const line=(d,c)=>{parts.push('<path class="lf-wire '+c+'" d="'+d+'"/>');if(c==='on')parts.push('<path class="lf-spark" d="'+d+'"/>')};
 const triangle=(x,y,dir,c)=>parts.push('<path class="lf-tip '+c+'" d="M'+(x-dir*6)+' '+(y-4)+'L'+x+' '+y+'L'+(x-dir*6)+' '+(y+4)+'"/>');
 if(getComputedStyle($('.lf-grid')).gridTemplateColumns.split(' ').length===1){svg.innerHTML='';svg._lines='';return}
 for(let j=0;j<9;j++){
 const a=cells[j],b=cells[j+1],p=box(a),q=box(b),dir=j<5?1:-1;
 const c=tone(b)==='red'?'red':tone(a)==='on'?'on':'off';
 if(j===4){
 const x=Math.max(p.right,q.right)+23;
 line('M'+p.right+' '+p.y+'H'+(x-12)+'q12 0 12 12V'+(q.y-12)+'q0 12 -12 12H'+(q.right+4),c);triangle(q.right+3,q.y,-1,c);continue
 }
 const start=dir===1?p.right:p.x,end=dir===1?q.x:q.right;
 const forkIn=b.classList.contains('lf-fork'),forkOut=a.classList.contains('lf-fork');
 if(!forkIn&&!forkOut){
 line('M'+start+' '+p.y+'H'+(end-dir*4),c);triangle(end-dir*3,p.y,dir,c);continue
 }
 const forkEl=forkIn?b:a,legs=[...forkEl.querySelectorAll('.lf-leg')];
 const mid=(start+end)/2,y=forkIn?p.y:q.y;
 const activeLeg=legs.find(el=>el.classList.contains('chosen'));
 const trunk=forkIn||activeLeg||c==='red'?c:'off';
 line(forkIn?'M'+start+' '+y+'H'+mid:'M'+mid+' '+y+'H'+(end-dir*4),trunk);
 if(forkOut)triangle(end-dir*3,y,dir,trunk);
 legs.sort((x,y)=>Number(x===activeLeg)-Number(y===activeLeg)).forEach(el=>{
 const l=box(el),target=forkIn?(dir===1?l.x:l.right)-dir*4:(dir===1?l.right:l.x);
 const dy=l.y-y,sign=Math.sign(dy),rad=Math.min(9,Math.abs(dy)/2,Math.abs(target-mid)*.65);
 const color=el===activeLeg?(tone(forkEl)==='on'||c==='red'?c:'active'):'off';
 const dx=dir*(forkIn?1:-1);
 const d=forkIn?'M'+mid+' '+y+'V'+(l.y-sign*rad)+'Q'+mid+' '+l.y+' '+(mid+dx*rad)+' '+l.y+'H'+target:
 'M'+target+' '+l.y+'H'+(mid+dx*rad)+'Q'+mid+' '+l.y+' '+mid+' '+(l.y-sign*rad)+'V'+y;
 line(d,color);
 if(forkIn)triangle(target+dir,l.y,dir,color);
 });
 parts.push('<circle cx="'+mid+'" cy="'+y+'" r="3.3" class="lf-junction '+trunk+'"/>')
 }
 const html=parts.join('');if(svg._lines!==html){svg.innerHTML=html;svg._lines=html}
}
function renderPreview(el){
 if(!el)return;
 const ids=draft.material_ids;
 if(!ids[mediaIndex])mediaIndex=0;
 const asset=pic(ids[mediaIndex]),count=ids.length;
 const target=el.querySelector('.lf-cover');
 const key=JSON.stringify([ids,mediaIndex,asset?.id,items.length]);
 if(!target||target.dataset.images!==key){
 el.innerHTML='<div class="lf-preview-head"><b>稿件预览</b><small></small></div><div class="lf-cover">'+(asset?(asset.kind==='video'?'<video controls preload="metadata" src="'+url(asset.id)+'"></video>':'<img alt="稿件素材" src="'+url(asset.id)+'">'):'<button data-op="step:1">'+glyph(icons[0],32)+'<b>'+(ids.length?'重新选择素材':'选择素材')+'</b><span>素材库 · '+items.length+' 项可选</span></button>')+'</div>'+
 (count>1?'<div class="lf-pager">'+btn('‹','view:prev')+'<span>'+(mediaIndex+1)+' / '+count+'</span>'+btn('›','view:next')+'</div>':'')+
 '<div class="lf-caption"><strong></strong><p></p><small></small><div class="lf-tags"></div></div><div class="lf-target"></div>';
 el.querySelector('.lf-cover').dataset.images=key
 }
 el.querySelector('.lf-preview-head small').textContent=plat[draft.platform]||'未选平台';
 el.querySelector('.lf-caption strong').textContent=draft.title||draft.topic||'尚未填写标题';
 el.querySelector('.lf-caption p').textContent=draft.body||'编辑文案后，正文将在这里显示。';
 el.querySelector('.lf-caption small').textContent=draft.hashtags.map(z=>'#'+z).join(' ');
 el.querySelector('.lf-tags').textContent=draft.image_tags.filter(t=>t.material_id===asset?.id&&t.text).map(t=>'标记 · '+t.text).join('　');
 el.querySelector('.lf-target').innerHTML='<button data-op="step:7">'+glyph(icons[6],16)+esc(device?device+' 号机':'未选设备')+'</button><button data-op="step:8">'+glyph(symbols[mode]||icons[7],16)+esc(modes[mode]||'执行方式')+'</button>'
}
function preview(){renderPreview($('#lf-mainpreview'));renderPreview($('#lf-preview'))}
let sourceView='saved',catalog=null,catPage=0,catGroup=0,catLoading=null,catError='';
async function readCatalog(refresh=false){
 if(!refresh&&catalog)return;
 if(catLoading)return catLoading;
 catLoading=api('/factory-v6/bridge/catalog').then(v=>{
  if(!Array.isArray(v.items)||!Array.isArray(v.samples)||!v.groups)throw Error('请检查 F7 统一扩展');
  catalog=v;catError=''
 }).catch(e=>{catalog=null;catError='工坊索引未连接，'+e.message}).finally(()=>{catLoading=null});
 return catLoading
}
async function bring(kind,key){
 if(loading())throw Error('请等当前稿件生成结束');
 if(kind==='asset'&&draft.material_ids.length>=9)throw Error('已选满 9 项，请先移除一项');
 if(kind==='sample'&&dirty){
  stash();if(!await drafts.flush())throw Error('暂存未完成，请先保存当前稿');
  await syncList()
 }
 const r=await api('/factory-v6/bridge/take/'+kind+'/'+path(key),{});
 const a=await api('/media-ext/materials');
 items=a.items.filter(x=>x.group==='social');
 if(!pic(r.material_id))throw Error('素材未同步，请刷新抖红分组');
 if(kind==='sample'){
  const item=(await api(pack+'/'+path(r.package_id))).package;
  if(!item)throw Error('请刷新后在待确认稿中查看');
  packages=[item,...packages.filter(x=>x.package_id!==item.package_id)];load(item);
  step=4;warning=r.duplicate?'已打开原稿，保留之前的修改':'已转入待确认稿，请核对文案和素材';
 }else{
  const mid=r.material_id;
  if(!draft.material_ids.includes(mid)){draft.material_ids.push(mid);edit()}
  mediaIndex=draft.material_ids.indexOf(mid);
  step=1;warning=(r.duplicate?'复用已有素材':'已选入素材')+' #'+mid+(pic(mid).source_gate?' · '+pic(mid).source_gate:'')
 }
 sourceView='saved';findMedia='';popup='step';await readCatalog(true);paint();schedule();return true
}
function sourceList(){
 if(!catalog)return note(catError||'正在读取本地索引…');
 const sample=sourceView==='sample',q=findMedia.trim().toLowerCase();
 const list=(sample?catalog.samples:catalog.items).filter(x=>(sample||!catGroup||x.group===catGroup)&&
 [x.name,x.scene,x.line,x.rights,x.kind,x.id].join(' ').toLowerCase().includes(q));
 const pages=Math.max(1,Math.ceil(list.length/12));catPage=Math.min(pages-1,Math.max(catPage,0));
 const nav='<div class="f7-nav">'+(sample?'':'<select data-f7-group aria-label="来源目录">'+
 [[0,'全部目录'],...catalog.groups.map((x,i)=>[i+1,x])].map(([i,t])=>'<option value="'+i+'" '+(catGroup===i?'selected':'')+'>'+esc(t)+' · '+(i?catalog.items.filter(x=>x.group===i).length:catalog.items.length)+'</option>').join('')+'</select>')+
 '<span>'+list.length+' 项 · '+(catPage+1)+' / '+pages+'</span>'+btn('‹','catpage:-1','',!catPage)+btn('›','catpage:1','',catPage+1>=pages)+'</div>';
 return nav+list.slice(catPage*12,catPage*12+12).map(x=>{
  const action=sample?'history:':'ledger:',id=path(x.id),image=sample?x.still:x.kind==='image'&&x.select;
  const thumb=image?'<img loading="lazy" alt="" src="'+ext+'/factory-v6/'+(sample?'file/'+id+'/preview':'asset/'+id)+'">':'<span class="f7-kind">'+esc(sample?'视频':({gif:'动图',hold:'待处理',image:'图片',video:'视频'})[x.kind]||'辅助')+'</span>';
  const status=sample?x.test?'验收留样 · 已隔离':x.legacy?'旧版 · 请补反应':x.line+' · '+(x.locked?'已锁定':'待审核'):x.rights+(x.copies>1?' · 同源 ×'+x.copies:'')+(x.select?'':x.kind==='hold'?' · 待处理':' · 辅助/受限');
  return '<div class="f7-item"><button type="button" data-op="'+action+id+'" title="'+esc(x.name)+'">'+thumb+'<span>'+esc(x.name)+'</span><small>'+esc(status)+'</small></button>'+
  (sample?btn(x.test?'查看留样':x.locked?'送入备稿箱':'预览与审核',(x.locked&&!x.test?'take:sample:':action)+id):
   btn(x.select?'选入稿件':'查看台账',(x.select?'take:asset:':action)+id))+'</div>'
 }).join('')+(list.length?'':note('没有匹配的素材'))
}
function mediaList(){
 if(sourceView!=='saved')return sourceList();

 const ids=draft.material_ids;
 const term=findMedia.toLowerCase().trim();
 const list=items.filter(x=>!term||('#'+x.id+' '+x.title+' '+x.kind).toLowerCase().includes(term));
 return list.map(x=>{
 const at=ids.indexOf(x.id);
 return '<button type="button" data-op="media:'+Number(x.id)+'" class="'+(at>=0?'chosen':'')+'" title="'+esc(x.title)+'">'+(x.kind==='video'?'<video muted preload="metadata" src="'+url(x.id)+'"></video>':'<img loading="lazy" alt="" src="'+url(x.id)+'">')+'<span>#'+x.id+' '+esc(x.title||x.kind)+'</span>'+(at>=0?'<i>'+ (at+1)+'</i>':'')+'</button>'
 }).join('')||note(items.length?'没有匹配的素材':'请先导入素材')
}
function mediaPanel(){
 const ids=draft.material_ids;
 const counts=catalog?[catalog.items.length,catalog.samples.length]:['…','…'];
 return '<div class="lf-row"><span>已选 '+ids.length+' / 9</span>'+btn('故事工坊 · 读取本地素材','stories','lf-link')+btn('导入与分组 ↗','tool:materials:library','lf-link')+'</div>'+
 '<div class="f7-tabs">'+[['saved','抖红素材 '+items.length],['local','本地素材 '+counts[0]],['sample','样品库 '+counts[1]]].map(([v,t])=>btn(t,'source:'+v,sourceView===v?'chosen':'')).join('')+btn('刷新','source:reload','lf-link')+'</div>'+
 (catError?note(esc(catError)):sourceView==='saved'?draft.material_ids.map(id=>pic(id)?.source_gate).filter(Boolean).slice(0,1).map(r=>note(esc(r)+'，可离线备稿。请在素材台账核对后再上机。')).join(''):
 note(sourceView==='sample'?'人工锁定后可转为待确认稿。重复送入会打开原稿。':'点卡片看台账。原素材按需复制，辅助素材仅用于制作。'))+
 '<input type="search" data-search value="'+esc(findMedia)+'" aria-label="搜索素材" placeholder="搜索素材名称或编号">'+
 (ids.length?'<div class="lf-order">'+ids.map((id,i)=>'<span>'+btn((i?'':'首图 ')+'#'+id,'see:'+i,mediaIndex===i?'chosen':'')+(i?btn('← 提前','earlier:'+i):'')+btn('×','media:'+id)+'</span>').join('')+'</div>':'')+
 '<div class="lf-media">'+mediaList()+'</div>'
}
const choiceDetails={xhs:'支持图片标记',douyin:'跳过图片标记',dry:'只模拟，不操作手机',prep:'操作手机，停在提交前',live:'实际发布一次，仅自己可见'};
function choices(obj,value){
 return '<div class="lf-options">'+Object.entries(obj).map(([k,v])=>'<button class="'+(k===value?'chosen ':'')+(focusOp===k?'suggested':'')+'" data-op="pick:'+k+'">'+(symbols[k]?glyph(symbols[k],21):'<i class="lf-brand '+k+'">'+(k==='xhs'?'红':'♪')+'</i>')+'<span><b>'+v+'</b><small>'+choiceDetails[k]+'</small></span>'+(k===value?'已选择':glyph(symbols.next,18))+'</button>').join('')+'</div>'
}
function audit(){
 const {rows,errors,finished,r}=model();
 const sorted=rows.slice().sort((a,b)=>Number(!!b.reason)-Number(!!a.reason));
 return '<div class="lf-audit-head"><b>'+(finished?'作品已核验':errors.length?errors.length+' 处受阻':r?esc(states[r.state]||r.state):'未检测到阻断项')+'</b><span>检查当前选择，不会执行任务。点击任意一项处理。</span></div>'+reviewBox()+'<div class="lf-audit-list">'+
 sorted.map(v=>'<button class="'+v.state+'" data-op="step:'+v.i+'"><em>'+number(v.i)+'</em><b>'+v.title+'</b><span>'+esc(v.state==='wait'&&!v.passed&&!checks()[v.i-1]?hints[v.i-1]:v.description)+'</span><small>'+v.status+'</small>'+glyph(symbols.next,16)+'</button>').join('')+'</div>'
}
function panel(){
 const ids=draft.material_ids, v=version(),r=current();
 switch(step){
 case 1:return mediaPanel();
 case 2:return choices(plat,draft.platform)+btn('一稿双平台 · 分别建稿','studio:duo','lf-link')+note(draft.platform==='douyin'?'抖音跳过图片标记。':'小红书可逐图添加标记，后续可选择跳过。');
 case 3:return selectMethod()+'<div class="lf-row">'+btn('提示词模板库','studio:templates','lf-link')+btn('故事结构模板','storyBoard','lf-link')+btn('一稿双平台 →','studio:duo','lf-link')+'</div>';
 case 4:return '<div class="lf-row"><span id="lf-stats"></span>'+btn('复制文案','copy','lf-link')+'</div>'+field('title','标题',draft.title)+field('body','正文',draft.body,'填写正文',true)+'<div class="lf-pair">'+field('hashtags','话题',draft.hashtags.join('，'),'用逗号分隔')+(draft.platform==='xhs'?field('comment','首评',draft.comment,'真机执行请留空'):'')+'</div>';
 case 5:return draft.platform==='xhs'?markPanel():note(draft.platform?'抖音跳过小红书图片标记。':'请先选择发布平台。');
 case 6:return note(v?'已绑定第 '+v.version_no+' 版。修改稿件后须重新确认。':'请核对本条内容，确认后保存为固定版本。')+'<h3>'+esc(draft.title)+'</h3><p>'+esc(draft.body)+'</p><p>'+esc(draft.hashtags.map(x=>'#'+x).join(' ')+(draft.platform==='xhs'?'　首评：'+(draft.comment||'无'):''))+'</p><p>素材 '+esc(ids.join('、'))+'　标记 '+esc(draft.image_tags.map(t=>t.text).join('、')||'无')+'</p>'+btn('确认并保存版本','freeze','primary',(!draft.package_id&&!manual)||!checks().slice(0,5).every(Boolean));
 case 7:return '<div class="lf-dev">'+(overview?.devices||[]).map(z=>{
 const alive=k=>liveOnline(z,k);
 return btn(z.id+' 号机 · '+(!z.enabled?'未启用':!alive('phone_last_seen')?'手机离线':!alive('esp_last_seen')?'控制板离线':'双在线')+' · '+(z.control_mode==='manual'?'人工':'自动')+(z.input_mode==='hid'?' · HID':''),'device:'+z.id,device===z.id?'chosen':'')
 }).join('')+'</div>'+note('真机仅支持 1 或 2 号机，需人工接管并使用 HID 板子。切换设备不会自动开启总闸。')+btn('设备管理','tool:devices:devices');
 case 8:return choices(modes,mode)+note('试运行只模拟流程。仅准备会操作手机，停在提交前。私密提交会真实发布一次，仅自己可见。')+btn('发布日历','studio:calendar','lf-link')+btn('定时试运行与内容组 ↗','tool:schedule:plans','lf-link');
 case 9:{
 const stop=blockers(),bad=Object.keys(stop).find(i=>+i<10),incomplete=!checks().slice(0,8).every(Boolean);
 return note([plat[draft.platform],v?'第 '+v.version_no+' 版':'未确认',device?device+' 号机':'未选手机',modes[mode]].filter(Boolean).join('　'))+
 (mode&&mode!=='dry'?'<div class="lf-pair">'+field('author','本人主页显示名',author)+field('ack','输入确认语','',mode==='prep'?'确认仅准备':'确认仅自己可见发布')+'</div>'+note('先打开目标平台本人主页，收起键盘后核对可见范围。'):'')+
 '<div class="lf-note lf-submit-note"></div>'+
 btn(mode==='live'?'提交一条私密作品':mode==='prep'?'准备到发布前':mode==='dry'?'提交试运行':'请先选择执行方式','submit',mode==='live'?'danger':'primary',!!bad||incomplete)
 }
 case 10:return !history().length?note('未查到本稿对应版本的执行记录。')+btn('全部记录 ↗','tool:records:all'):history().map(x=>'<div class="lf-receipt"><b>'+esc(states[x.state]||x.state)+'</b>　'+esc(modes[runmode(x)])+'　'+Number(x.device_id)+' 号机　'+esc(x.created_at?.slice(0,19))+' '+btn('查看回执','receipt:'+x.run_id,'lf-link')+'<p>'+esc(x.error||'')+'</p></div>').join('')+(detail?'<p>'+esc(detail)+'</p>':'')+btn('平台核验工具 ↗','tool:platforms:'+draft.platform,'lf-link');
 }
}
const utilities=[['factory:pack','发布包编辑'],['factory:create','素材创作'],['factory:jobs','制作记录'],['materials:library','素材管理'],['drafts:pending','备稿箱'],['drafts:groups','内容组'],['schedule:plans','定时计划'],['platforms:xhs','小红书操作'],['platforms:douyin','抖音操作'],['records:all','全部回执']];
function shell(){
 root.innerHTML='<div class="lf-top"><h2>'+glyph(symbols.line,25)+'内容流水线</h2><select data-choose aria-label="切换稿件"></select>'+
 btn('＋ 新建','new')+btn('恢复草稿','recovery')+'<div class="v5-shortcuts">'+btn('故事工坊','stories')+btn('故事模板','storyBoard')+btn('提示词','studio:templates')+btn('一稿双平台','studio:duo')+btn('发布日历','studio:calendar')+'</div><div class="lf-spacer"></div><button data-op="refresh" title="刷新数据" aria-label="刷新">'+glyph(symbols.refresh,17)+'</button>'+
 '<button data-clean-open="factory">'+glyph(symbols.bin,17)+'清理 / 回收站</button><select data-tools aria-label="更多工具"><option value="">更多工具</option>'+utilities.map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('')+'</select></div>'+
 '<div id="lf-message" role="status" hidden></div><div class="lf-layout"><div class="lf-board"><div class="lf-bar"><div id="lf-summary"></div><b id="lf-count"></b><div id="lf-meter"></div><div class="lf-legend"><span class="done">已通过</span><span class="now">当前</span><span class="blocked">受阻</span><span class="wait">等待</span></div></div>'+
 '<div id="lf-track"></div><div id="lf-state"></div></div><aside id="lf-mainpreview" class="lf-preview"></aside></div>'+
 '<dialog id="lf-dialog" aria-labelledby="lf-title"></dialog>';
 window.HIDFlow?.attach(root,dispatchFromBoard);
 async function dispatchFromBoard(op){return root._oldAction?.(op)}
 const dialog=$('#lf-dialog');
 dialog.addEventListener('cancel',ev=>{ev.preventDefault();if(!busy)closePopup()});
 dialog.addEventListener('keydown',ev=>{if(ev.key==='Escape'||(ev.ctrlKey&&ev.key.toLowerCase()==='k'))ev.stopPropagation()});
 dialog.addEventListener('click',ev=>{if(ev.target!==dialog||busy)return;const r=dialog.getBoundingClientRect();if(ev.clientX<r.left||ev.clientX>r.right||ev.clientY<r.top||ev.clientY>r.bottom)closePopup()});
}
function closePopup(){
 if(dirty)drafts.flush();
 const dialog=$('#lf-dialog');
 popup='';focusOp='';findMedia='';warning='';
 if(dialog?.open)dialog.close();
 if(dialog)dialog.replaceChildren();
 if(active()&&$('#lf-track')){graph();preview();if(restoreFocus?.isConnected)restoreFocus.focus({preventScroll:true});else $('.lf-node[data-n="'+step+'"]')?.focus({preventScroll:true})}
 restoreFocus=null
}
function modalContent(){
 const dialog=$('#lf-dialog');if(!popup||!dialog)return;
 const recovery=popup==='recovery',isCheck=popup==='audit'||recovery,prev=dialog.dataset.page,nextPage=isCheck?popup:String(step),oldScroll=$('.lf-edit')?.scrollTop||0;
 const pageChanged=prev!==nextPage||!dialog.open;
 if(!dialog.open&&!restoreFocus)restoreFocus=document.activeElement;
 dialog.dataset.page=nextPage;
 const title=recovery?'恢复草稿':isCheck?'发布前检查':number(step)+'　'+labels[step-1];
 const head='<div class="lf-pophead"><h3 id="lf-title">'+title+'</h3><small id="lf-save"></small><div class="lf-spacer"></div>'+(!isCheck?btn('发布前检查','audit','lf-link'):'')+'<button data-op="close" class="lf-x" aria-label="关闭弹窗" autofocus>'+glyph(symbols.close,22)+'</button></div>';
 const bottom='<div class="lf-actions">'+(isCheck?'':btn('上一步','back','',step===1))+'<span role="status"></span>'+(!isCheck?btn('放弃输入','discard'):'')+(!isCheck&&(draft.package_id||manual)&&step<=6?btn('保存草稿','save','',loading()||!dirty):'')+btn('返回流程图','close')+(!isCheck&&step!==9?btn(step===10?'刷新回执':'下一步 →','next','primary'):'')+'</div>';
 dialog.innerHTML=head+(isCheck?'<div class="lf-edit">'+(recovery?recoveryHtml():audit())+'</div>':'<div class="lf-work"><div class="lf-steps" aria-label="切换节点"></div><section class="lf-edit"><div class="lf-explain"></div>'+panel()+([6,9].includes(step)?'<div id="lf-review"></div>':'')+'</section><aside id="lf-preview" class="lf-preview"></aside></div>')+bottom;
 if(!dialog.open)dialog.showModal();else if(pageChanged)dialog.querySelector('.lf-x').focus({preventScroll:true});
 if(!pageChanged)$('.lf-edit').scrollTop=oldScroll;
 if(!isCheck){
  if(step===5)requestAnimationFrame(()=>root.querySelectorAll('[data-pin]').forEach(positionPin));
  if(loading())dialog.querySelectorAll('[data-field]').forEach(el=>el.disabled=true);
  const s=$('.lf-steps');s.scrollTop=Math.max(0,(step-4)*42);
  const chosen=$('.suggested');if(chosen)chosen.focus({preventScroll:true});
 }
}
function paint(){
 if(!active())return;
 if(!$('#lf-track'))shell();
 const select=$('[data-choose]');
 const options='<option value="">新稿件</option>'+packages.map(p=>'<option value="'+esc(p.package_id)+'">'+esc((plat[p.platform]||'稿件')+' / '+(p.title||p.topic||p.package_id))+'</option>').join('');
 if(select.dataset.html!==options){select.innerHTML=options;select.dataset.html=options}
 select.value=draft.package_id||'';$('[data-tools]').value='';
 if(popup)modalContent();
 update()
}
function update(){
 if(!active()||!$('#lf-track'))return;
 graph();preview();drawStatus();
 if(!popup)return;
 const {rows,errors}=model();

 const b=$('[data-op="save"]');if(b)b.disabled=!dirty||loading();
 const discard=$('[data-op="discard"]');if(discard)discard.hidden=!dirty;
 const msg=$('.lf-actions span');msg.textContent=warning||fault;msg.title=msg.textContent;
 if(popup==='recovery')return;
 if($('#lf-review'))$('#lf-review').innerHTML=reviewBox();
 if(popup==='audit'){const h=audit();if($('.lf-edit')._value!==h){$('.lf-edit').innerHTML=h;$('.lf-edit')._value=h}return}
 const html=rows.map(v=>'<button data-op="step:'+v.i+'" class="'+v.state+'" aria-current="'+(step===v.i?'step':'false')+'"><em>'+number(v.i)+'</em>'+v.title+'<i></i></button>').join('');
 if($('.lf-steps')._value!==html){$('.lf-steps').innerHTML=html;$('.lf-steps')._value=html}
 const alert=$('.lf-explain'),here=rows[step-1];
 const first=errors.find(v=>v.i<step);
 alert.innerHTML=here.reason?esc(here.reason):step===9&&first?btn('处理 '+number(first.i)+' · '+first.title+' →','step:'+first.i,'lf-link'):'';
 alert.hidden=!alert.innerHTML;
 if($('#lf-stats'))$('#lf-stats').textContent='标题 '+[...draft.title].length+' 字　正文 '+[...draft.body].length+' 字　话题 '+draft.hashtags.length+' 个';
 if(step===9){
  const bad=Object.keys(blockers()).find(i=>+i<10);
  const needAck=['live','prep'].includes(mode)&&(clean(author).length<2||$('[data-field="ack"]')?.value.trim()!==(mode==='prep'?'确认仅准备':'确认仅自己可见发布'));
  const send=$('[data-op="submit"]');if(send)send.disabled=!!needAck||!!bad||!checks().slice(0,8).every(Boolean)||mode==='live'&&!!comparison?.running;
  const line=$('.lf-submit-note');
  if(line){line.textContent=bad?blockers()[bad]:!checks().slice(0,8).every(Boolean)?'请先完成第 '+next()+' 步':needAck?'请填写本人主页显示名和正确确认语':'';line.hidden=!line.textContent||line.textContent===here.reason}
 }
 const nextBtn=$('[data-op="next"]');
 if(nextBtn&&step===6)nextBtn.hidden=!version();
 if(nextBtn&&step===3)nextBtn.hidden=!manual&&!checks()[2];
 if(b&&!draft.package_id)b.disabled=!dirty||!draft.platform||!(draft.topic.trim()||draft.title.trim()||draft.body.trim());
}
function active(){return root?.isConnected&&!root.classList.contains('hidden')&&!document.querySelector('#appView.hidden,#lf-utility[open]')}
function edit(){forgetComparison();dirty=true;asked=false;taskKey='';detail=null;runId='';warning='';generationKey='';stash()}
async function fetchData(){
 const [a,b,c,d,o,caps,info]=await Promise.all([api('/media-ext/materials'),api(pack+'?limit=100'),api(auto+'/versions?limit=200'),api(auto+'/runs?limit=200'),api('/ops-ext/overview'),api('/pack-ext/capabilities').catch(()=>null),fetch('/api/admin/devices',{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(6000)}).then(r=>r.ok?r.json():null).catch(()=>null)]);
 o.aiReady=caps?.ai_copy_ready;for(const dev of o.devices||[]){const ch=info?.devices?.find(x=>x.id===dev.id)?.input_mode;if(ch)dev.input_mode=ch}
 return {media:a.items.filter(t=>t.group==='social'),packs:b.items.filter(t=>!t.qa_only),vs:c.items,rs:d.items,ops:o}
}
function schedule(){
 clearTimeout(timer);if(!active())return;
 timer=setTimeout(()=>{if(!active())return;if(!busy&&!document.hidden&&!studio5?.active()&&!window.HIDStories?.active())sync(true);else schedule()},loading()||['queued','submitted'].includes(current()?.state)?3000:15000);
}
async function sync(bg=false){
 const ticket=++seq;
 try{
 const data=await fetchData();if(ticket!==seq||!active())return;
 const old=current()?.state,was=loading(),id=draft.package_id;let changed=false;
 items=data.media;packages=data.packs;versions=data.vs;runs=data.rs;overview=data.ops;fault='';
 const found=packages.find(x=>x.package_id===id);
 if(!ready){readCatalog().then(()=>{if(active()&&!busy){if(step===1&&popup==='step'&&!findMedia)paint();else if(!popup&&$('#lf-track'))graph()}});ready=true;syncList().catch(()=>{});if(packages.length&&!dirty)load(packages[0])}
 else if(found&&!dirty&&(found.updated_at!==draft.updated_at||found.generation_status!==draft.generation_status)){changed=true;load(found);if(was&&!loading())step=draft.generation_status==='done'?4:3}
 if(bg&&step===9&&$('[data-op="submit"]'))$('[data-op="submit"]').disabled=Object.keys(blockers()).some(k=>+k<10)||!checks().slice(0,8).every(Boolean);
 if(bg&&step===3&&$('[data-op="generate"]'))$('[data-op="generate"]').disabled=loading()||overview?.ops?.manual!==false||overview?.aiReady===false||!checks()[0]||!draft.platform;
 if(id&&!found&&!dirty&&!was){
 const inBin=(await api('/factory-cleanup')).items.some(x=>x.key==='pack:'+id&&x.removed);
 if(ticket!==seq||!active())return;
 if(inBin&&!dirty){load(fresh());warning='该稿件已移入回收站';changed=true}
 }
 if(!bg||changed||was!==loading()||popup==='step'&&(step===10||step===7||step===9&&old!==current()?.state)||!$('#lf-track'))paint();
 else update()
 }catch(e){if(ticket===seq&&active()){fault='数据未同步，请刷新：'+e.message;overview=null;paint()}}
 finally{if(ticket===seq)schedule()}
}
window.addEventListener('beforeunload',event=>{if(dirty&&drafts.pending&&document.querySelector('#appView:not(.hidden)')){event.preventDefault();event.returnValue=''}});
async function reset(){if(!dirty)return true;stash();if(await drafts.flush()){await syncList().catch(()=>{});return true}return confirm('暂存失败，继续会丢失当前输入。确定离开？')}
async function save(freeze){
 if(draft.image_tags.some(t=>!t.text.trim()))throw Error('请填写或删除空白标记');
 if(loading())throw Error('正在生成，请稍候');
 if(freeze&&!confirm('确认本稿素材、文案与标记并保存版本？此操作不会发布。'))return;
 if(!draft.package_id){
  const initial=content(draft);
  await ensureDraft();
  if(!freeze){warning='已保存到备稿箱';return}
  if(!equal({...initial,topic:initial.topic||initial.title||'手动创作'},draft))throw Error('保存后内容有调整，请核对后重新确认')
 }
 const endpoint=pack+'/'+path(draft.package_id),body=content(draft);
 const latest=(await api(endpoint)).package;
 if(latest.updated_at!==draft.updated_at)throw Error('稿件已被修改，请重新载入后核对');
 const result=await api(endpoint,{...body,confirmed:freeze},'PUT');
 draft={...draft,...result.package};dirty=false;asked=true;await clearSaved();packages=[structuredClone(draft),...packages.filter(p=>p.package_id!==draft.package_id)];
 if(freeze){
 if(!equal(body,draft))throw Error('保存后内容有调整，请复核后再次确认');
 const v=(await api(auto+'/versions/confirm',{package_id:draft.package_id})).version;
 if(!equal(v.snapshot,draft))throw Error('确认版有差异，请刷新核对');
 versions=[v,...versions.filter(z=>z.version_id!==v.version_id)];step=7
 }else warning='草稿已保存'
}
async function submit(){
 const v=version(),dry=mode==='dry',prep=mode==='prep',ack=$('[data-field="ack"]')?.value.trim()||'';
 if(!v||!checks().slice(0,8).every(Boolean)||fault)throw Error('请补齐前序步骤');
 if(!dry&&(clean(author).length<2||ack!==(prep?'确认仅准备':'确认仅自己可见发布')))throw Error('请核对作者和确认语');
 const data=await fetchData();runs=data.rs;overview=data.ops;items=data.media;versions=data.vs;
 const cur=data.packs.find(z=>z.package_id===draft.package_id);
 if(!cur||cur.updated_at!==draft.updated_at||version()?.version_id!==v.version_id)throw Error('稿件已变化，请刷新');
 const bad=Object.entries(blockers()).find(([k])=>Number(k)<10);if(bad)throw Error(bad[1]);
 if(!active())return;
 if(!dry&&!prep){await drafts.verify(v.version_id,device);if(!active())return}
 if(!confirm([device+' 号机　'+plat[draft.platform]+'　'+(dry?'试运行':author.trim()),draft.title,v.snapshot.final_text,'素材 #'+draft.material_ids.join('、'),dry?'仅模拟，不操作手机。':prep?'会写入相册并操作编辑框，不提交。':'真实发布一次，仅自己可见，不自动重发。','确认继续？'].join('\n')))return;
 taskKey=taskKey||uid();
 try{
 const result=await api(auto+'/runs/one-click',{version_id:v.version_id,device_ids:[device],stagger_min:0,dry_run:dry,prepare_only:prep,visibility:'private',author:author.trim(),test_ack:ack,request_key:taskKey});
 runId=result.run_ids[0];step=10;detail=null;taskKey='';await sync()
 }catch(e){pending='提交未确认，请查看全部回执，切勿重复提交';throw e}
}
async function action(op){
 const [a,b,c]=op.split(':');warning='';focusOp='';
 if(a==='source'){if(b!=='reload')sourceView=b;catPage=0;catGroup=0;findMedia='';await readCatalog(true);return}
 if(a==='catpage'){catPage+=Number(b);return}
 if(a==='take'){await bring(b,c);return}
 if(a==='step'&&b==='1'){sourceView='saved';await readCatalog(true)}
 if(a==='audit'){popup='audit';return}
 if(a==='method'){
  if(loading())return;
  manual=b==='manual';
  if(dirty)stash();
  return
 }
 if(a==='recovery'){
  if(dirty)await drafts.flush();
  popup='recovery';recovered=[];await syncList();return
 }
 if(a==='forget'){
  const row=recovered[+b];if(!row||row.key===drafts.key)return;
  if(confirm('移除这份自动暂存？备稿箱中的稿件不受影响。')){await drafts.remove(row);await syncList()}return
 }
 if(a==='restore'){
  const row=recovered[+b];if(!row||!await reset())return;
  load(row.draft);manual=row.manual;step=row.step;popup='step';edit();asked=!!row.skip;
  warning='已恢复为新稿，原稿未改动';return
 }
 if(a==='branch'){popup='step';focusOp=b;step=plat[b]?2:8;return}
 if(a==='earlier'){
  const id=+b,arr=draft.material_ids;
  if(loading()||id<1||id>=arr.length)return;
  [arr[id-1],arr[id]]=[arr[id],arr[id-1]];mediaIndex=id-1;edit();return
 }
 if(a==='copy'){
  const text=[draft.title.trim(),draft.body.trim(),draft.hashtags.map(t=>'#'+t).join(' ')].filter(Boolean).join('\n\n');
  if(!text)throw Error('还没有可复制的文案');
  if(!navigator.clipboard)throw Error('当前浏览器无法访问剪贴板');
  await navigator.clipboard.writeText(text);warning='已复制文案';return
 }
 if(a==='step'){step=Number(b);popup='step';findMedia=''}
 if(a==='back')step=step===6&&draft.platform==='douyin'?4:Math.max(1,step-1);
 if(a==='next'){
 const stop=blockers();if(stop[step]&&step<9){warning=stop[step];return}
 if(step===3&&manual){step=4;return}
 if(step===10)return sync();
 if(!checks()[step-1]){warning=blockers()[step]||['请选择素材','请选择平台','请先生成文案或打开已有稿件','请补齐标题和正文','请添加标记或选择不添加','请先确认并保存版本','请选择设备','请选择执行方式','请核对后手动提交任务'][step-1];return}
 step++;if(step===5&&draft.platform==='douyin')step=6
 }
 if(a==='refresh'){syncList().catch(()=>{});return sync()}
 if(a==='discard'){if(!dirty||confirm('放弃本页未保存的输入并移除这份自动暂存？已保存的稿件不受影响。')){await clearSaved();load(packages.find(x=>x.package_id===draft.package_id)||fresh());warning='已放弃未保存的输入'}return}
 if(a==='new'||a==='choose'){ready=true;if(await reset()){load(packages.find(x=>x.package_id===b)||fresh());if(a==='new')popup='step'}return}
 if(a==='tool'){if(popup)closePopup();go(b,c);return}

 if(loading()&&['media','pick','tag','del','skip'].includes(a))throw Error('生成期间请勿改动稿件');
 if(a==='pick'){detail=null;
 if(plat[b]){
 if(draft.platform!==b){
 if(draft.image_tags.length&&!confirm('切换平台将清空本稿的图片标记，继续？'))return;
 draft.platform=b;if(b==='douyin')draft.comment='';draft.image_tags=[];edit()
 }step=checks()[0]?3:1;
 }else if(modes[b]){mode=b;runId='';taskKey='';step=checks().slice(0,7).every(Boolean)?9:8}
 }
 if(a==='device'){forgetComparison();device=Number(b);author='';mode='';taskKey='';runId='';detail=null;step=8}
 if(a==='media'){
 const id=Number(b),ids=draft.material_ids;
 if(ids.includes(id)){if(draft.image_tags.some(t=>t.material_id===id)&&!confirm('移除图片也会移除对应标记，继续？'))return;draft.material_ids=ids.filter(i=>i!==id);draft.image_tags=draft.image_tags.filter(t=>t.material_id!==id)}
 else if(ids.length<9){ids.push(id);mediaIndex=ids.length-1}else throw Error('最多选择 9 项');
 edit()
 }
 if(a==='photo'){mediaIndex=draft.material_ids.indexOf(Number(b));markIndex=-1;return}
 if(a==='center'&&!loading()){const t=draft.image_tags[Number(b)];if(t){t.x=.5;t.y=.5;edit()}return}
 if(a==='tag'){if(draft.image_tags.filter(t=>t.material_id===Number(b)).length>=4)throw Error('每图最多四个标记');markIndex=draft.image_tags.length;const n=draft.image_tags.filter(t=>t.material_id===Number(b)).length;draft.image_tags.push({material_id:Number(b),kind:'text',text:'',target:'',x:.5,y:[.5,.3,.7,.85][n]});edit()}
 if(a==='del'){draft.image_tags.splice(Number(b),1);edit()}
 if(a==='skip'){if(draft.image_tags.length){if(!confirm('清空本稿的图片标记？'))return;draft.image_tags=[];edit()}asked=true;step=6}
 if(a==='generate'){
 if(dirty&&!await drafts.flush())throw Error('暂存失败，请先保存当前内容');
 if(overview?.ops?.manual!==false||overview?.aiReady===false||fault)throw Error('自动生成暂停，请检查全局控制状态');
 if(!checks()[0]||!draft.platform)throw Error('请先选择素材和平台');
 if(!draft.topic.trim())throw Error('请填写主题');
 if(!confirm('生成新稿可能产生模型费用，确认调用一次？'))return;
 generationKey=generationKey||uid();
 const result=await api(pack+'/generate',{topic:draft.topic,material_ids:draft.material_ids,platform:draft.platform,style:draft.style,client_token:generationKey});
 packages=[result.package,...packages.filter(x=>x.package_id!==result.package.package_id)];load(result.package);step=loading()?3:draft.generation_status==='done'?4:3
 }
 if(a==='save'||a==='freeze')await save(a==='freeze');
 if(a==='submit')await submit();
 if(a==='receipt'){
 const data=await api(auto+'/runs/'+path(b)),job=data.publish_job?.job;
 detail=[...data.events.map(x=>x.detail),...(data.publish_job?.events||[]).map(x=>x.detail),job?.verification_id?'核验编号 #'+job.verification_id:''].filter(Boolean).join('\n')||'尚无回执';
 }
}
function init(parent){
 window.addEventListener('resize',requestFit);
 root=document.createElement('section');root.id='hid-line';parent.append(root);studio5=createStudio5();pinEvents();
 root.addEventListener('input',ev=>{
 const el=ev.target,k=el.dataset.field;
 if(el.hasAttribute('data-search')){catPage=0;findMedia=el.value;$('.lf-media').innerHTML=mediaList();return}
 if(!k||busy)return;if(k==='ack'){update();return}
 if(k==='author'){author=el.value;update();return}
 if(loading())return;
 if(k.startsWith('tag:')){const idx=Number(k.slice(4));draft.image_tags[idx].text=el.value;const pin=$('[data-pin="'+idx+'"]');if(pin)positionPin(pin)}
 else if(k==='hashtags')draft.hashtags=el.value.split(/[,，\n]/).map(x=>x.trim().replace(/^#+/,'')).filter(Boolean);
 else draft[k]=el.value;
 edit();update()
 });
 root.addEventListener('change',ev=>{if(ev.target.matches('[data-f7-group]')){catGroup=Number(ev.target.value);catPage=0;$('.lf-media').innerHTML=mediaList()}});
 async function dispatch(op){
 if(!op||busy)return;
 if(op==='people'||op==='flowSamples'){
  return window.HIDStories.open(op==='people'?'xhs':draft.platform,async(...args)=>{
   const ok=await bring(...args);if(ok)root.classList.remove('wf-on');return ok
  },op==='people'?'board':'history',op==='people'?'people':undefined)
 }
 if(op==='storyBoard'){window.HIDStories.open(draft.platform,bring,'board');return}
 if(op==='stories'||op.startsWith('history:')||op.startsWith('ledger:')){if(!window.HIDStories){warning='请刷新加载故事工坊';update();return}const [which,key]=op.split(':');window.HIDStories.open(draft.platform,bring,which==='history'?'history':which==='ledger'?'library':'',key);return}
 if(op.startsWith('studio:')){studio5.open(op.slice(7));return}
 if(!popup&&(op.startsWith('step:')||op.startsWith('branch:')||op==='audit'||op==='new'))restoreFocus=document.activeElement;
 if(op==='close'){closePopup();return}
 if(op.startsWith('view:')&&popup==='step'&&step===5){const ids=draft.material_ids.filter(x=>pic(x)?.kind==='image');if(ids.length){const j=ids.indexOf(draft.material_ids[mediaIndex]);mediaIndex=draft.material_ids.indexOf(ids[(j+ids.length+(op==='view:prev'?-1:1))%ids.length]);markIndex=-1;paint()}return}
 if(op.startsWith('view:')||op.startsWith('see:')){mediaIndex=op.startsWith('see:')?+op.slice(4):(mediaIndex+(op==='view:prev'?-1:1)+draft.material_ids.length)%draft.material_ids.length;preview();root.querySelectorAll('.lf-order [data-op^="see:"]').forEach((el,i)=>el.classList.toggle('chosen',i===mediaIndex));return}
 if(op==='inspect'){inspectCopy();update();return}
 if(op==='copy'){try{await action(op)}catch(e){warning=e.message}update();return}
 ++seq;busy=true;root.inert=true;const dialog=$('#lf-dialog');if(dialog?.open)dialog.inert=true;
 try{await action(op);if(dirty&&popup==='step'&&step<=6)stash()}catch(e){warning=e.message}finally{busy=false;root.inert=false;if(dialog)dialog.inert=false;paint();schedule();if((popup==='audit'||popup==='step'&&[6,9].includes(step))&&draft.platform&&op!=='inspect'&&!op.startsWith('receipt:'))inspectCopy()}
 }
 root._oldAction=dispatch;
 root.addEventListener('click',ev=>dispatch(ev.target.closest('[data-op]')?.dataset.op));
 root.addEventListener('change',ev=>{const t=ev.target;if(t.hasAttribute('data-choose'))dispatch('choose:'+t.value);if(t.hasAttribute('data-tools')&&t.value)dispatch('tool:'+t.value)})
}
window.HIDPipeline={
 cleaningContext(){return {dirty,packageId:draft.package_id,ids:[...draft.material_ids],busy,loading:loading()}},
 async cleaned(keys){
 if(keys.includes('pack:'+draft.package_id)&&!dirty)load(fresh());
 if(active())await sync();
 else if(!dirty&&keys.includes('media:'+draft.material_ids[0]))load(fresh());
 },
 mount(parent,fn){go=fn;if(!root?.isConnected)init(parent);root.classList.remove('hidden');document.body.classList.add('line-active');requestAnimationFrame(()=>window.HIDFlow?.fit());window.stopTimer?.();if(!ready&&!$('#lf-track'))root.innerHTML=note('正在读取素材与稿件…');else paint();sync()},
 leave(){window.HIDFlow?.leave();studio5?.close();if(dirty)drafts.flush();if(popup)closePopup();document.body.classList.remove('line-active');root?.classList.add('hidden');clearTimeout(timer);++seq}
};
})();