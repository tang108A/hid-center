(()=>{
'use strict';
const base=location.protocol+'//'+location.hostname+':8788/factory-v6/line/';
const agentBase=location.protocol+'//'+location.hostname+':8788/factory-v6/agents/';
const esc=x=>String(x??'').replace(/[&<>"']/g,v=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[v]));
const btn=(s,k,cl='',dis=false)=>'<button type="button" class="'+cl+'" data-wf="'+esc(k)+'" '+(dis?'disabled':'')+'>'+esc(s)+'</button>';
const opt=(list,v)=>list.map(o=>{let [k,n]=Array.isArray(o)?o:[o,o];return '<option value="'+esc(k)+'" '+(String(k)===String(v)?'selected':'')+'>'+esc(n)+'</option>'}).join('');
const field=(label,k,v='',type='text',attr='')=>'<label>'+esc(label)+(type==='area'?'<textarea rows="3" name="'+k+'" '+attr+'>'+esc(v)+'</textarea>':'<input name="'+k+'" type="'+type+'" value="'+esc(v)+'" '+attr+'>')+'</label>';
const sel=(n,k,v,list)=>'<label>'+esc(n)+'<select name="'+k+'">'+opt(list,v)+'</select></label>';
const tick=(n,k,v=false)=>'<label class="wcheck"><input name="'+k+'" type="checkbox" '+(v?'checked':'')+'>'+esc(n)+'</label>';
const group=(...x)=>'<div class="wgroup">'+x.join('')+'</div>',note=s=>'<p class="wnote">'+esc(s)+'</p>',title=s=>'<h3>'+esc(s)+'</h3>';
const glyph=(s)=>'<svg viewBox="0 0 24 24" width="23" height="23" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"><path d="'+s+'"/></svg>';
const symbols=['M5 21V3m0 1h13l-3 5 3 5H5','M5 3h10l4 4v14H5z M9 9h3m-3 4h6m-6 4h5','M3 6h18v12H3z M8 6v12m8-12v12M4 3h2m4 0h4m4 0h2','M4 4h16v16H4z M4 16l5-6 4 5 2-2 5 6M15 8h1','M12 2l8 4v6q0 6-8 10Q4 18 4 12V6z M8 12l3 3 5-6','M4 4h16v16H4z M10 8l6 4-6 4z','M3 11L21 3l-6 18-4-7z M11 14L21 3'];
const ps={dy:'抖音',xhs:'小红书'},aux=['绿幕'],emotions=['笑-憋笑-吃瓜','哭-委屈-难受','无语-呆滞-破防','手舞足蹈'];
const checks=['底图属于当前板块且原声为 0，已裁满 9:16 且无黑边','我在左、姐妹在右，双方绿幕情绪与尺寸位置正确','两条绿幕音效分时播放，无 BGM、独立配音或音轨叠加','顶部场景句有信息，我与姐妹台词不重复且不超过 7 字','已检查敏感内容、违规画面、黑屏、抠像和过度承诺','小红书标记已核对或此稿不适用'];
async function request(url,v){
 const endpoint=new URL(url).pathname;let r;
 const failure=(message,status=0)=>{const error=Error(message);error.endpoint=endpoint;error.httpStatus=status;error.isApi=true;return error};
 try{r=await fetch(url,{credentials:'include',cache:'no-store',...(v?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(v)}:{})})}
 catch(e){throw failure('接口连接失败：'+endpoint+'；'+(e.message||String(e)))}
 let x;try{x=await r.json()}catch(e){throw failure('接口返回无效：'+endpoint+' · HTTP '+r.status,r.status)}
 if(!r.ok){const detail=typeof x.detail==='string'?x.detail:typeof x.error==='string'?x.error:'请求未完成';throw failure('接口失败：'+endpoint+' · HTTP '+r.status+'；'+detail,r.status)}return x
}
const api=(k,v)=>request(base+k,v),agentApi=(k,v)=>request(agentBase+k,v);
let root,host,board,dlg,faultDlg,old,state,t,lock=false,token,pick,filter='',page=0,results,selected,poll,autoPoll,autoBusy=false,unsaved=false,agentResult=null,modelStatus=null,modelInfo=null,flowView=null,flowTopology=null,lowSat=false;
try{lowSat=localStorage.getItem('hid.flow.saturation')==='low'}catch{}
const $=q=>host.querySelector(q), val=k=>dlg.querySelector('[name="'+k+'"]')?.value||'',yes=k=>!!dlg.querySelector('[name="'+k+'"]')?.checked;
const action=async v=>api('apply',{id:t?.id,rev:t?.rev,...v});
const play=(x,final=false)=>{const src=base+'preview/'+(final?t.id+'?final=true':x.id);return ['图片','动图'].includes(x.kind)?'<img src="'+src+'" alt="素材预览">':['视频','音频'].includes(x.kind)?'<video controls preload="metadata" crossorigin="use-credentials" playsinline src="'+src+'"></video>':note('保留原件，未作为可用画面')};
function showMedia(final=false){
 if(!t?.layers.length||final&&!t.result)return note('此环节还没有可预览的文件。');
 const pic=t.platform==='xhs',media=play({id:t.layers[0].id,kind:pic?'图片':'视频'},final);
 return '<div class="wmedia">'+(pic?'<div class="wpic">'+media+t.tags.map((v,i)=>'<span style="left:'+100*t.coords[i][0]+'%;top:'+100*t.coords[i][1]+'%">'+esc(v)+'</span>').join('')+'</div>':media)+'</div>'+note(pic?(t.example?'示例身份，仅供内部排版，禁止上机':'已关联人物资料，需逐图核对'):'预览'+(final?'成片':'原始底图'));
}
function switchView(on){
 root.classList.toggle('wf-on',on);
 if(!on&&dlg.open)dlg.close();
 if(on)refresh(t?.id).then(()=>{if(['queued','running','retrying'].includes(t?.auto?.status))followAuto()}).catch(fault);window.dispatchEvent(new Event('resize'))
}
// Public chart numbers are independent of the editor indexes used by commit().
const stepNo=[1,4,5,6,7,8,9];
const num=n=>String(n).padStart(2,'0');
const boardIcon='M3 7l9-5 9 5-9 5z M3 12l9 5 9-5 M3 17l9 5 9-5';
const networkIcon='M10 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M21 5a3 3 0 1 1-6 0 3 3 0 0 1 6 0M21 19a3 3 0 1 1-6 0 3 3 0 0 1 6 0M9 10l6-4m-6 8 6 4';
const tuneIcon='M3 6h4m4 0h10M3 12h11m4 0h3M3 18h4m4 0h10M7 4h4v4H7zM14 10h4v4h-4zM7 16h4v4H7z';
const steps=[
 ['开始任务','step:0',symbols[0]],['发布平台','branch:platform',networkIcon],['业务板块','branch:board',boardIcon],
 ['文案生成','step:1','M13 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-6M18 2l4 4-11 11-5 1 1-5zM15 5l4 4'],
 ['分镜时间线','step:2',symbols[2]],['素材匹配','step:3','M3 4h16v13H3z M3 15l5-6 4 5 2-2 5 5M14 8h1M7 21h15V9'],
 ['逐项质检','step:4',symbols[4]],['剪辑渲染','step:5','M3 7h18v14H3zM3 7l-1-3 17-3 1 3zM10 11l5 3-5 3z'],
 ['执行方式','step:6',tuneIcon],['发布回传','feedback',symbols[6]]
];
const modes={dry:'试运行',prep:'仅准备',private:'私密提交'};
const stageIndex={'退回文案':1,'退回素材':3,'退回渲染':4,'转人工':4,'待匹配':3,'缺底图':3,'待质检':4,'内部待审':4,'待渲染':5,'渲染异常':5,'待验片':5,'待交接':6,'待确认稿':6,'已作废':0,'已暂停':0};
function stage(){return stageIndex[t?.state]??0}
let railOpen=false;
const brief={inventory:'素材仓',warehouse:'管理',people:'人物',records:'历史',stories:'旧稿',help:'说明'};
const iconButton=(path,label,op,cl='',tail='')=>'<button type="button" class="'+cl+'" data-wf="'+op+'" aria-label="'+esc(label)+'" title="'+esc(label)+'">'+glyph(path)+'<span>'+esc(label)+'</span>'+(brief[op]?'<small aria-hidden="true">'+brief[op]+'</small>':'')+tail+'</button>';
const fold='M4 4h16v16H4zM14 4v16M8 9l3 3-3 3';
const folderIcon='M3 4h7l2 2h9v14H3z M3 10h18';
const personIcon='M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21v-2q0-6 8-6t8 6v2';
const clockIcon='M3 11a9 9 0 1 1 2 7M3 4v7h6M12 7v6l4 2';
const queueIcon='M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5';
function rail(){
 const total=state.scan?.total??state.counts.reduce((a,b)=>a+b.n,0);
 return '<aside class="wrail" aria-label="辅助工具">'+
 '<button type="button" class="wfold" aria-expanded="'+railOpen+'" data-wf="toggle" title="'+(railOpen?'收起工具栏':'展开工具栏')+'">'+glyph(fold)+'<span>'+(railOpen?'收起工具栏':'工具')+'</span></button>'+
 iconButton(folderIcon,'D 盘素材仓','inventory','wstock','<b>'+esc(total.toLocaleString())+'</b>')+
 iconButton(symbols[3],'管理素材','warehouse')+iconButton(personIcon,'人物档案','people')+
 iconButton(clockIcon,'历史发布','records')+iconButton(symbols[1],'旧稿样品库','stories')+
 iconButton('M12 17v-6M12 7v.2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0','使用说明','help')+'</aside>'
}
function autoStrip(){
 const a=t?.auto;
 if(!a)return '<section class="wauto wauto-empty"><b>三选一自动生产</b><span>开始 → 抖音 BGO／商务 KTV／小红书 → 02–10 自动推进</span><small>真实对外提交仍需人工确认</small>'+btn('开始选择','new','accent')+'</section>';
 const active=['queued','running','retrying'].includes(a.status),blocked=['blocked','failed'].includes(a.status),done=['awaiting_review','completed'].includes(a.status);
 const label=({queued:'等待调度',running:'自动运行中',retrying:'自动重试中',blocked:'受阻待处理',failed:'失败队列',paused:'已暂停',awaiting_review:'旧版内部完成',completed:'内部链已完成',manual:'已转人工',cancelled:'已作废'})[a.status]||a.status;
 return '<section class="wauto '+(blocked?'blocked':done?'complete':'')+'"><div class="wautotitle"><b>全自动生产链</b><em>'+esc(label)+'</em><strong>'+esc(a.progress||0)+'%</strong></div><div class="wautobar"><i style="width:'+Math.max(0,Math.min(100,a.progress||0))+'%"></i></div><p>'+esc(a.error||a.message||'准备执行')+'</p><div class="wautosteps">'+Array.from({length:9},(_,i)=>{const n=i+2;return '<span class="'+((a.step||1)>n||done?'done':(a.step||1)===n?'now':'')+'">'+num(n)+'</span>'}).join('')+'</div><div class="wautoactions">'+btn('整链画面','auto:detail')+(blocked?btn('失败队列重新自动跑','auto_retry','accent'):'')+(done?btn('查看内部成片','auto:detail','accent'):'')+'</div></section>'
}
const nodeTools={
 1:[['新建','new'],['队列','queue'],['说明','help']],
 4:[['文案 AI','advice:copy'],['AI 设置','ai:config'],['旧稿','stories']],
 5:[['分镜 AI','advice:storyboard']],
 6:[['素材仓','inventory'],['管理','warehouse'],['音效库','audio']],
 7:[['内容复核','wb'],['AI 台账','ai:runs'],['质量分级','quality'],['刷新','refresh']],
 9:[['执行与草稿','nodefull:9'],['原发布台','old']],
 10:[['历史回传','records']]
};
function draw(){
 const automatic=!!t?.auto?.enabled,no=automatic?Math.max(1,Math.min(10,t.auto.step||1)):t?.state==='待确认稿'?10:stepNo[stage()],status=t?.state||'待创建';
 const receipt=t?.receipts?.[0];
 const receiptStatus=receipt&&({unknown:'结果不明',review:'待核对',failed:'执行失败',verified:'已核验',simulated:'试运行',prepared:'仅准备',cancelled:'已取消',skipped:'已跳过',queued:'排队中',submitted:'等回执'})[receipt.state];
 const autoBlocked=['blocked','failed'].includes(t?.auto?.status);
 const hold=!!t&&(autoBlocked||['unknown','failed','review','cancelled','skipped'].includes(receipt?.state)||['缺底图','缺辅助素材','渲染异常','失败队列','转人工','已暂停','已作废','自动受阻'].includes(status)||status.startsWith('退回')||(!automatic&&!(status in stageIndex)));
 const hints={'内部待审':'请核对样片和素材授权','待匹配':'文案和分镜已保存，请选择底图','待质检':'请逐项核对画面与文案','待渲染':'质检已通过，可以渲染成片','待验片':'请检查画面与声音','待交接':'请先试运行，再交接待确认稿','待确认稿':'已交接，发布结果以回执为准','退回渲染':'渲染已退回，请先重新质检','已暂停':'恢复后可继续处理','已作废':'可另存文案或新建任务'};
 const hint=t?.auto?.message||(t?.receipts?.[0]&&receiptLabel(t.receipts[0]))||(status==='退回渲染'?hints[status]:t?.reason||hints[status])||(t?'点击功能模块查看真实状态与证据':'点击开始，或直接进入抖音／小红书路线');
 flowView=window.HIDFlow21.view(t,no,hold);flowTopology=window.HIDFlow22.topology(t);
 const stateClass={done:'done',active:'here',current:'here',ready:'later',fault:'stop',hold:'stop',idle:'later'};
 const stateLabel={done:'已通过',active:'运行中',current:'当前环节',ready:'待启动',fault:'故障 / 返工',hold:'已暂停',idle:'待处理'};
 const tones={start:'#b093f5',douyin:'#65b9ef',ktv:'#c59af4',xhs:'#ff88a4',copy:'#c09af7',ai:'#76a9ff',story:'#6acbe5',material:'#f0bd61',quality:'#ff6c82',render:'#58d2b4',review:'#ee94b8',publish:'#8ed18a'};
 const selected=n=>!n.route||(n.route==='dy'?['bgo','ktv'].includes(flowView.route):flowView.route==='xhs');
 const nodeState=n=>selected(n)?flowView.states[n.stage-1]||'idle':'idle';
 const aiModel=t?.auto?.ai?.models?.copy||t?.auto?.ai?.model;
 const node=n=>{
  const s=nodeState(n),cls=stateClass[s]||'later',tag=selected(n)?stateLabel[s]||s:'路线待命',detail=n.id==='ai'&&aiModel?'任务模型 '+aiModel+' · 主备调度':n.detail;
  return '<div class="wflow-wrap f-'+n.id+'"><button type="button" class="wflow-node '+n.kind+' '+cls+(selected(n)?'':' unselected')+'" style="--module:'+tones[n.tone]+';height:calc('+n.height+'px * var(--node-scale,1))" data-wf="'+esc(n.action)+'" data-flow-id="'+n.id+'" data-stage="'+n.stage+'" data-state="'+s+'" '+(n.stage===flowView.current&&n.id!=='ai'&&selected(n)?'aria-current="step"':'')+' aria-label="'+esc(n.name+' · '+tag)+'" title="'+esc(n.name+' · '+tag)+'"><span class="wf-head"><b>'+esc(n.name)+'</b><em>'+esc(tag)+'</em></span><small>'+esc(detail)+'</small></button>'+(n.id==='start'?btn('辅助配置 3 项 ↗','start:config','waux'):'')+'</div>'
 };
 const moduleRows=[
  [btn('任务队列','queue'),btn('D 盘素材仓','inventory'),btn('素材管理','warehouse'),btn('独立音效库','audio'),btn('AI 设置','ai:config'),btn('AI 台账','ai:runs'),btn('质量分级','quality'),btn('旧稿样品库','stories'),btn('人物资料','people')],
  [btn('历史回传','records'),btn('文案 AI','advice:copy'),btn('分镜 AI','advice:storyboard'),btn('内容复核','wb'),btn('执行与草稿','nodefull:9'),btn('原发布台','old'),btn('新建任务','new'),btn('刷新状态','refresh'),btn('使用说明','help')]
 ];
 const modules='<nav class="wmodulebar" aria-label="真实辅助模块">'+moduleRows.map(row=>'<div class="wmodulerow">'+row.join('')+'</div>').join('')+'</nav>';
 board.className=lowSat?'low-sat':'';
 board.innerHTML=
 '<header class="wbar wtop22"><div class="wbrand"><i class="wlogo">HID</i><div><b>霖哥内容工厂</b><span>真实功能 · 分支汇流 · F22.2</span></div></div><div class="wtopchips" aria-hidden="true"><span>子项独立出线</span><span class="blue">AI 模型独立主节点</span><span>曲线展开与汇流</span></div><div class="wheadstatus '+(hold?'danger':'')+'"><b>'+esc(t?.copy.title||'尚未创建任务')+'</b><span>'+esc(receiptStatus||status)+'</span><small>总闸 '+esc(state.platform_gate?.active_platform||'paused')+'</small></div>'+btn(lowSat?'背景：低饱和':'背景：标准','background','wbgmode')+btn('返回中控','exit','wexit')+'</header>'+
 '<div class="wstage"><div class="wviewport"><div class="wflow branch22 '+(flowView.active?'is-active':'')+(flowView.failedStep?' is-fault':'')+'" data-route="'+flowView.route+'" aria-label="真实功能分支汇流流水线">'+
 '<div class="wcanvasnote"><b>真实分支逻辑</b><span>开始直达抖音 / 小红书 · 子项独立连接并汇流</span></div><div class="wphases" aria-hidden="true"><span>平台与业务子项</span><span>文案与 AI</span><span>素材与质量</span><span>人工后段</span></div>'+flowTopology.map(node).join('')+'<svg id="wwires" aria-hidden="true"></svg></div></div></div>'+
 '<section class="wrunconsole '+(hold?'blocked':flowView.active?'active':t?'complete':'')+'"><div><b>'+esc(hold?'流程暂停 / 故障返工':flowView.active?'自动生产链运行中':t?'真实任务状态':'流水线待启动')+'</b><small>'+esc(hint)+'</small></div><div><strong>'+flowView.progress+'%</strong><span>'+esc(receiptStatus||status)+(flowView.attempt?' · 尝试 '+esc(flowView.attempt)+' / '+esc(flowView.maxAttempts):'')+'</span></div></section>'+modules+
 '<footer class="wfoot"><div><span>已通过 · 青绿常亮</span><span>运行中 · 蓝白电流</span><span>故障 · 红色返工</span><span>待处理 · 灰蓝实线</span></div><div><b>平台总闸：'+esc(state.platform_gate?.active_platform||'paused')+'</b><small>不自动公开发布 · 手机人工终审与发布确认</small></div></footer>';
 fit()
}
function fitLegacy(){
 if(!board?.isConnected||!board.clientWidth)return;
 const top=board.getBoundingClientRect().top+scrollY;
 board.style.height=Math.max(392,innerHeight-top-12)+'px';
 const svg=$('#wwires');if(!svg)return;
 const r=svg.getBoundingClientRect(),nodes=[null,...board.querySelectorAll('.wnode')];
 if(!r.width||nodes.length!==11)return;
 const pos=(el,sx=.5,sy=.5)=>{
  const a=el.getBoundingClientRect();return [a.x-r.x+a.width*sx,a.y-r.y+a.height*sy]
 };
 const center=n=>pos(nodes[n])[0],y=pos(nodes[1])[1];
 const put=(el,x,yy)=>{el.style.left=x+'px';el.style.top=yy+'px'};
 const upper=y-Math.min(r.height*.248,235),lower=y+Math.min(r.height*.244,202);
 const group=$('.woptions'),produce=$('.wproduce'),intents=$('.wmodes'),qc=$('.wqc'),loop=$('.wloop'),miss=$('.wmissing');
 put(group,(center(2)+center(3))*.5,upper);
 put(produce,(center(4)+center(6))*.5,upper);
 put(intents,Math.min(center(9),center(10)-intents.offsetWidth/2-14),upper);
 put(qc,center(7),lower);
 if(loop)put(loop,(center(4)+center(6))*.5,Math.min(r.height-24,lower+Math.min(r.height*.165,105)));
 if(miss)put(miss,Math.min(center(+$('.wnode.stop').dataset.n),pos(intents,0)[0]-16-miss.offsetWidth/2),upper);
 let html='';
 function wire(points,c,arrow=true){
  const path=(d,k)=>{html+='<path class="'+k+'" d="'+d+'"/>'};
  const near=(a,b,amount)=>a.map((v,i)=>v+Math.sign(b[i]-v)*amount);
  const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
  let d='M'+points[0];
  for(let j=1;j<points.length-1;j++){
   const a=points[j-1],b=points[j],z=points[j+1],rad=Math.min(13,dist(a,b)*.47,dist(z,b)*.47);
   d+=' L'+near(b,a,rad)+' Q'+b+' '+near(b,z,rad)
  }
  const b=points.at(-1),a=points.at(-2);
  d+=' L'+b;path(d,c);
  if(c==='on')path(d,'pulse');
  if(arrow){
   const dx=Math.sign(b[0]-a[0]),dy=Math.sign(b[1]-a[1]),[x,z]=near(b,a,6);
   path('M'+[x+dy*3.5,z-dx*3.5]+' L'+b+' L'+[x-dy*3.5,z+dx*3.5],c+' tip')
  }
 }
 const current=+$('.wnode[aria-current]').dataset.n;
 for(let n=1;n<10;n++){
  const [x]=pos(nodes[n],1),[u]=pos(nodes[n+1],0);
  wire([[x,y],[u-3,y]],n<current?'on':'next')
 }
 function detour(a,b,el,c){
  const [x,start]=pos(nodes[a],.5,0),[end,finish]=pos(nodes[b],.5,0);
  const [l,h]=pos(el,0),[u]=pos(el,1);
  wire([[x,start],[x,h],[l-3,h]],c);
  wire([[u,h],[end,h],[end,finish-4]],c)
 }
 detour(1,4,group,'fork');
 detour(4,6,produce,'fork');
 // The execution options are mutually exclusive and converge at 10.
 const [ix,iy]=pos(nodes[9],.5,0),[ox,oy]=pos(nodes[10],.5,0);
 const joinY=pos(intents,.5,0)[1]-Math.min(20,r.height*.041),bottom=pos(intents,.5,1)[1];
 for(const el of intents.children){
  const [u,v]=pos(el,.5,1),middle=(iy+bottom)/2;
  wire([[ix,iy],[ix,middle],[u,middle],[u,v+3]],'via');
  wire([pos(el,.5,0),[u,joinY],[ox,joinY],[ox,oy-4]],'via')
 }
 const [f,g]=group.children;wire([pos(f,1),[pos(g,0)[0]-3,pos(f,1)[1]]],'fork');
 for(const [n,el] of [[2,f],[3,g]]){
  const [,h]=pos(el,.5,1),[u,v]=pos(nodes[n],.5,0);
  wire([[u,h],[u,v]],'fork',false)
 }
 if(qc.children.length===3&&loop){
  const [x,h]=pos(nodes[7],.5,1),[back,human,pass]=qc.children;
  for(const [el,c] of [[back,'warn'],[human,'human'],[pass,'pass']]){
   const [u,v]=pos(el,.5,0);const mid=(h+v)*.5;
   wire([[x,h],[x,mid],[u,mid],[u,v-3]],c)
  }
  const [pa,pb]=pos(pass,1),[u,v]=pos(nodes[8],.62,1);
  wire([[pa,pb],[u,pb],[u,v+3]],'pass');
  const [bx,by]=pos(back,.5,1),[lx,ly]=pos(loop,0),[ex]=pos(loop,1);
  const [xx,yy]=pos(nodes[4],.5,1),[px,bot]=pos(nodes[8],.86,1);
  wire([[bx,by],[bx,ly],[ex+2,ly]],'warn',false);wire([[lx,ly],[xx,ly],[xx,yy+3]],'warn');
  const [mx,my]=pos(nodes[6],.22,1);wire([[mx,ly],[mx,my+3]],'warn');wire([[bx,ly],[px,ly],[px,bot+3]],'warn')
 }
 if(miss){const [u,v]=pos(miss,.5,1),[cx,cy]=pos(nodes[current],.5,0);wire([[u,v],[u,(v+cy)/2],[cx,(v+cy)/2],[cx,cy]],'human',false)}
 svg.innerHTML=html
}
function fit(){
 if(!board?.isConnected||!board.clientWidth)return;
 board.style.height=innerHeight+'px';
 const flow=$('.branch22');if(flow)flow.style.setProperty('--node-scale',Math.max(.62,Math.min(1,flow.clientHeight/560)).toFixed(3));
 const svg=$('#wwires');if(!svg||!flowView||!flowTopology)return;
 const r=svg.getBoundingClientRect(),nodes=Object.fromEntries([...board.querySelectorAll('[data-flow-id]')].map(el=>[el.dataset.flowId,el])),meta=Object.fromEntries(flowTopology.map(n=>[n.id,n]));
 if(!r.width||Object.keys(nodes).length!==flowTopology.length)return;
 const pos=(el,sx=.5,sy=.5)=>{const box=el.getBoundingClientRect();return [box.x-r.x+box.width*sx,box.y-r.y+box.height*sy]};
 const defs='<defs><marker id="warrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M 0 1 L 8 5 L 0 9 z" fill="context-stroke"/></marker></defs>';
 let html='';
 function emit(d,state,rework=false){
  if(state==='live')html+='<path class="wire live-base" d="'+d+'"/><path class="wire live" marker-end="url(#warrow)" d="'+d+'"/>';
  else html+='<path class="wire '+state+'" marker-end="url(#warrow)" d="'+d+'"/>';
  if(rework&&flowView.active)html+='<path class="wire rework-live" marker-end="url(#warrow)" d="'+d+'"/>'
 }
 function link(a,b,state,vertical=false){
  const start=pos(a,vertical?.5:1,vertical?1:.5),end=pos(b,vertical?.5:0,vertical?0:.5);
  let d;if(vertical){const mid=(start[1]+end[1])/2;d='M'+start+' C'+start[0]+' '+mid+' '+end[0]+' '+mid+' '+end}
  else{const mid=(start[0]+end[0])/2;d='M'+start+' C'+mid+' '+start[1]+' '+mid+' '+end[1]+' '+end}
  emit(d,state)
 }
 const edgeState=n=>{const s=flowView.states[n-1];return s==='done'?'done':s==='fault'?(flowView.active?'live':'fault'):flowView.active&&s==='active'?'live':'idle'};
 const selected=n=>!n.route||(n.route==='dy'?['bgo','ktv'].includes(flowView.route):flowView.route==='xhs');
 for(const [from,to] of window.HIDFlow22.EDGES){
  const state=selected(meta[from])&&selected(meta[to])?edgeState(meta[to].stage):'idle';
  link(nodes[from],nodes[to],state,['quality','render','review'].includes(from)&&['render','review','publish'].includes(to))
 }
 if(flowView.failedStep){
  const fromId=window.HIDFlow22.stageNodeId(flowView.failedStep,flowView.route),toId=window.HIDFlow22.stageNodeId(flowView.target,flowView.route),from=nodes[fromId],to=nodes[toId],same=from===to;
  if(same){
   const a=pos(from,1,.5),x=a[0]+72,d='M'+a+' C'+x+' '+(a[1]-70)+' '+x+' '+(a[1]+70)+' '+a;emit(d,'rework',true);
   html+='<text class="rework-label" x="'+(a[0]+48)+'" y="'+(a[1]-54)+'" text-anchor="middle">返工至 '+esc(meta[toId].name)+'</text>'
  }else{
   const a=pos(from,.5,0),b=pos(to,.5,0),above=Math.max(38,Math.min(a[1],b[1])-170),d='M'+a+' C'+a[0]+' '+above+' '+b[0]+' '+above+' '+b;emit(d,'rework',true);
   html+='<text class="rework-label" x="'+((a[0]+b[0])/2)+'" y="'+(above-9)+'" text-anchor="middle">返工至 '+esc(meta[toId].name)+'</text>'
  }
 }
 svg.innerHTML=defs+html
}
function nodeSummary(n){
 const name=steps[n-1]?.[0]||'节点',a=t?.auto,frame=t?.result?.meta?.frame_check,audioCheck=frame?.audio_check;
 const ai=n===4?(a?.ai?.status==='ready'?'已调用 · '+(a.ai.models?.copy||a.ai.model||'真实模型')+(a.ai.cached?.copy?' · 幂等复用':''):'本地兜底 · '+(a?.ai?.message||'未调用')):n===5?(a?.ai?.degraded?.storyboard?'本地兜底 · '+a.ai.degraded.storyboard:a?.storyboard_review?(a.storyboard_review.external_model?'已调用并复核 · '+(a.ai.models?.storyboard||''):'本地规则'):a?.ai?.status==='ready'?'已调用':'本地兜底'):n===7?(a?.quality?.ai_review?'本地规则 + AI 结构化复核 · '+(a?.ai?.models?.quality||''):'本地机器规则'+(a?.ai?.degraded?.quality?' · AI 已降级':'')):'不适用';
 let summary=({1:'三选一创建任务；队列已归入此节点',2:t?ps[t.platform]:'待选择平台',3:t?(t.platform==='xhs'?'独立图文，抖音板块已切断':t.board):'待抖音业务分叉',4:t?.copy?.parts?.join(' / ')||'尚无文案',5:t?.timeline?.map(x=>x.at+'s '+x.text).join('；')||'尚无分镜',6:t?(t.layers.length+' 个画面图层 · '+(t.sound_effects?.length||0)+' 条独立音效'):'尚未匹配',7:a?.quality?.decision||t?.qc?.reason||'尚未质检',8:frame?frame.decoded_frames+'/'+frame.expected_frames+' 帧 · 音频 '+(audioCheck?.metrics?.rms_db??'—')+' dB':'尚未渲染',9:'人工终审、暂停、草稿与发布确认在手机后段；总闸 '+(state.platform_gate?.active_platform||'paused'),10:t?.auto_receipt?.note||t?.receipts?.[0]?.note||'没有平台发布成功回执'})[n]||'';
 const failure=t?.auto?.error||t?.reason||'';
 const body='<section class="wnode-summary"><dl><dt>任务名</dt><dd>'+esc(t?.copy?.title||'尚未创建')+'</dd><dt>状态</dt><dd>'+esc(t?.state||'待创建')+'</dd><dt>有没有调 AI</dt><dd>'+esc(ai)+'</dd><dt>结果摘要</dt><dd>'+esc(summary)+'</dd></dl>'+(failure?'<p class="wfailure">失败原因：'+esc(failure)+'</p>':'')+'</section>';
 modal(num(n)+'　'+name,body,(!t?btn('新建任务','new','accent'):'')+(a&&['failed','blocked'].includes(a.status)?btn('重新自动跑','auto_retry','accent'):'')+(t?btn('完整日志 / 二级页','nodefull:'+n):'')+btn('关闭','close','accent'),'drawer')
}
function openNode(n){
 if(!t)return startConfig();
 if(n===2)return branch('platform');if(n===3)return branch('board');
 if(n===10)return feedback();
 if(t.auto?.enabled)return autoDetails();
 const index=stepNo.indexOf(n);return index>=0?step(index):autoDetails()
}
async function audioLibrary(){
 const x=await api('audio');
 const rows=x.items.slice(0,12).map(z=>'<button type="button" class="wrow" data-wf="audio_item:'+z.sha+'"><b>'+esc(z.name)+'</b><small>'+esc(z.emotion||'情绪待定')+' · '+esc(z.sound_type||'类型待定')+' · '+esc(z.duration||0)+' 秒</small><em>'+esc(({approved:'正式池',review:'待复核',blocked:'禁用'})[z.pool_status]||z.pool_status)+'</em></button>').join('');
 const archives=x.archives.map(z=>'<article class="warchive"><b>'+esc(z.name)+'</b><small>'+(z.size/1024/1024).toFixed(1)+' MB · '+esc(z.note)+' · 音频条目 '+z.audio_entries+'</small></article>').join('');
 modal('06　独立音效库',note('目录：'+x.source)+'<div class="waudio-count"><span>正式池 '+x.counts.approved+'</span><span>待复核 '+x.counts.review+'</span><span>禁用 '+x.counts.blocked+'</span></div>'+note(x.rule)+'<p class="wsafety">当前已接入真实模型的“结构化语义复核”，但没有可证明的音频多模态监听接口；不会把文字模型包装成已经听过音频。正式池仍由本地完整解码、声学指标、AI标签和授权共同决定。</p>'+(rows||note('当前目录没有可直接读取的散音频文件。'))+title('压缩包登记 · 不自动解压')+(archives||note('无压缩包')),btn('重新扫描音效','audio_scan','accent')+btn('关闭','close'),'drawer')
}
async function audioItem(sha){
 const x=await api('audio'),z=x.items.find(v=>v.sha===sha);if(!z)throw Error('音效已变化，请重新扫描');
 modal('06　音效详情',title(z.name)+'<dl class="waudio-meta"><dt>状态</dt><dd>'+esc(z.pool_status)+'</dd><dt>情绪 / 类型</dt><dd>'+esc((z.emotion||'待定')+' / '+(z.sound_type||'待定'))+'</dd><dt>时长 / 音量</dt><dd>'+esc(z.duration)+' 秒 / '+esc(z.rms_db)+' dB</dd><dt>AI 置信度</dt><dd>'+esc(z.confidence||0)+'</dd><dt>人声 / 音乐</dt><dd>'+esc(String(z.has_voice)+' / '+String(z.has_music))+'</dd><dt>AI 方式</dt><dd>结构化语义复核，不伪称听过音频</dd></dl>'+note((z.notes||[]).join('\n'))+sel('授权状态','rights',z.rights,['待核对','仅内部','已核对']),btn('保存授权','audio_rights:'+z.sha)+btn('AI 结构化复核','audio_ai:'+z.sha,'accent')+btn('返回音效库','audio'),'drawer')
}
async function audioAI(sha){
 const x=await api('audio'),item=x.items.find(v=>v.sha===sha);if(!item)throw Error('音效已变化');
 const status=await withTimeout(window.HIDAgentModel.status(),12000,'模型状态检查');if(status.state!=='ready')throw Error(status.message||'真实模型未就绪');
 const result=await withTimeout(window.HIDAgentModel.tagAudio(item),95000,'音效AI结构化复核');
 await api('audio/tag',{sha,report:result.value,model:result.model});return audioItem(sha)
}
function startConfig(){
 modal('开始 · 真实功能入口',title('从主画布选择平台')+'<div class="wstartchoices">'+btn('抖音：选择 BGO / 商务 KTV','douyin:routes','accent')+btn('小红书：独立图文','xhs:route')+'</div>'+title('辅助配置 · 第二页')+'<div class="wstartgrid">'+
 '<article><b>任务队列</b><p>查看当前任务、历史任务和失败队列。</p>'+btn('打开任务队列','queue')+'</article>'+
 '<article><b>状态落盘</b><p>查看真实步骤、阶段、尝试次数和排除组合。</p>'+btn('查看持久状态','checkpoint')+'</article>'+
 '<article><b>断点续跑</b><p>读取当前任务检查点；不会重复已完成步骤。</p>'+btn('查看续跑状态','checkpoint')+'</article></div>'+note('主画布只保留生产链路。前段自动完成不代表已发布，手机人工后段仍保留终审、暂停、草稿和发布确认。'),btn('高级手动分步（旧稿兼容）','manual_start')+btn('返回主画布','close','accent'))
}
function douyinRoutes(){
 modal('抖音 · 第二页选择业务',note('这里只选择抖音业务板块，不再显示独立“平台选择”节点。BGO 与商务 KTV 使用各自底图目录和话术；选择会新建任务，不改写已有任务。')+'<div class="wroutes wroutes-two">'+routeCard('dy','BGO')+routeCard('dy','商务KTV')+'</div>'+note('BGO：酒吧底图＋我／姐妹情景话术。商务 KTV：包房底图＋队长／女孩独立话术。选择后前段自动执行，人工终审与发布确认仍在手机后段。'),btn('返回主画布','close','accent'))
}
function xhsRoute(){
 modal('小红书 · 独立图文路线',note('小红书不进入 BGO／商务 KTV 分叉，不使用双绿幕或独立音效轨。')+'<div class="wroutes wroutes-one">'+routeCard('xhs','')+'</div>'+note('选择后使用独立文案、独立目录图片和人物标记；发布回传不代表公开发布成功。'),btn('返回主画布','close','accent'))
}
function checkpoint(){if(!t)return queue();return t.auto?autoDetails():nodeSummary(1)}
function branch(k){
 if(k==='board'&&t?.platform!=='dy')return modal('03　业务板块未开放',note(t?.platform==='xhs'?'小红书进入独立图文流程，不选择 BGO 或商务 KTV，也不映射酒吧、包房话术。':'请先选择抖音；只有抖音才开放 BGO／商务 KTV 分叉。'),btn('先选发布平台','branch:platform','accent'));
 const selected=k==='board',entries=selected?state.boards.map(v=>[v,v]):Object.entries(ps);
 const list=entries.map(([id,name],i)=>{
  const boardName=selected?id:!selected&&id==='xhs'?'BGO':t?.board||state.boards[0],plat=selected?t?.platform||'dy':id;
  const active=t&&id===(selected?t.board:t.platform);
  const n=state.counts.filter(x=>x.scope===boardName+'/'+ps[plat]&&x.role==='底图').reduce((a,b)=>a+b.n,0);
  return '<button type="button" class="wrow wchoice '+(active?'chosen':'')+'" data-wf="choose:'+k+':'+i+'"><b>'+esc(name)+'</b><small>'+esc(selected?ps[plat]:id==='xhs'?'独立图文':boardName)+' · '+(n?n+' 个底图':'缺底图，可先备文案')+'</small><em>'+(active?'当前组合':'按此新建')+' →</em></button>'
 });
 modal(selected?'03　业务板块':'02　发布平台',note(selected?'仅抖音进入此分叉：BGO 映射酒吧业务与酒吧话术，商务 KTV 映射包房业务与对应话术。':'先选发布平台。抖音再开放 BGO／商务 KTV；小红书直接切断该分叉。已有任务保留原设置。')+list.join(''),btn('查看当前任务','step:0','',!t)+btn('新任务','new','accent'))
}
function utilities(k){
 if(k==='inventory'){
  const roles=new Map();
  for(const x of state.counts)roles.set(x.role,(roles.get(x.role)||0)+x.n);
  return modal('D 盘素材仓',note('只读取原文件路径。点分类查看素材，按需管理标签和分配。')+'<div class="wgroup">'+[...roles].map(([role,n])=>btn(role+'　'+n.toLocaleString(),'warehouse:'+role)).join('')+'</div>'+note(state.root),btn('质量分级','quality')+btn('管理素材','warehouse','accent'))
 }
 if(k==='help')return modal('真实功能流水线',title('F22 · 分支汇流与第二页路线选择')+note('主画布不再显示独立“平台选择”模块。开始直接连接抖音和小红书；抖音点击后在第二页选择 BGO 或商务 KTV。路线底图、话术、图文和标记独立出线并汇入文案，AI 模型单独显示。素材子项汇流到质量门，再进入渲染、手机人工后段与发布回传。所有状态和返工仍来自真实任务，未启动为灰蓝，运行中为蓝白电流，已通过为青绿，故障为红色。')+title('04–07　自动内容生产')+note('三路线仍严格分开。抖音使用双角色四情绪绿幕；有合格独立音效时按角色情绪轮换并替换对应原声，无合格音效则保留原分时音效。小红书只走独立图文且永远无音轨。')+title('08　本地机器验片')+note('逐帧和音轨完整解码，检查首末帧、绿幕覆盖、有效音量、静音、削波及前景音效冲突。接口报错会标红并写出具体接口，失败不会显示为100%完成。')+title('09–10　人工后段边界')+note('人工终审、暂停、存草稿、发布确认留在手机端后段；10 的本地回传不是平台发布。'),btn('知道了','close','accent'))
}
const receiptNames={queued:'排队中',submitted:'等待执行回执',simulated:'试运行完成，未发布',prepared:'已准备，未提交',verified:'作品已核验',unknown:'结果不明，请勿重发',review:'待人工核对',failed:'执行失败',cancelled:'已取消',skipped:'已跳过'};
function receiptLabel(x){return receiptNames[x.state]||'待核实 · '+x.state}
function passInfo(){
 if(!t)return start();
 if(t.auto?.enabled)return autoDetails();
 const n=t.package?10:stepNo[stage()],next=steps[n-1];
 const body=[[7,'内容质检','核对画面、文案、授权及标记'],[8,'渲染与验片','输出成品后填写验片意见'],[9,'试运行与交接','选择执行意向并人工确认']].map(([i,name,info])=>'<article class="wshot"><b>'+num(i)+'　'+name+'　·　'+(n>i?'已完成':n===i?esc(t.state):'待处理')+'</b>'+note(info)+'</article>').join('');
 modal('通过交接',note('当前进度　'+t.state+'。请按顺序完成检查，交接只会生成待确认稿。')+body,btn('进入 '+num(n)+' '+next[0],next[1],'accent'))
}
function issueList(items,empty='没有发现结构性问题，仍需人工实看。'){
 return items?.length?'<ul class="wissues">'+items.map(x=>'<li class="sev-'+esc(x.severity)+'"><b>'+esc(x.node)+' · '+esc(({block:'硬伤自动重试',warning:'存疑续传',manual:'存疑续传'})[x.severity]||x.severity)+'</b><span>'+esc(x.message)+'</span></li>').join('')+'</ul>':note(empty)
}
function inlineAdvice(kind){
 const names={copy:'文案建议',storyboard:'分镜建议',quality:'质检建议'},result=agentResult?.[kind];
 const summary=result?(kind==='quality'?(result.issues.length+' 条建议，不直接改任务'):result.approved?'结构校验通过，仍需人工复核':'发现需处理项，请查看详情'):'真实模型＋本地规则双通道，只读建议';
 return '<section class="wadvice-inline"><span><b>F11 '+names[kind]+'</b><small>'+esc(summary)+'</small></span>'+btn('查看建议','advice:'+kind)+'</section>'
}
function adviceCards(){
 if(!agentResult)return '';
 const c=agentResult.copy,s=agentResult.storyboard,q=agentResult.quality,copy=c.copy||{};
 return '<div class="wadvicegrid">'+
 '<section class="wadvicecard" id="wadvice-copy"><header><b>04 · 文案建议</b><em>'+(c.approved?'结构通过':'需处理')+'</em></header>'+title(copy.title||'文案未通过')+note('结构：'+(copy.dialogue||'单人兼容')+'　梗：'+(copy.meme||'—')+'\n我：'+(copy.mood||'—')+'／'+(copy.action||'—')+'　姐妹：'+(copy.partner_mood||'—')+'／'+(copy.partner_action||'—')+'\n节奏：'+(copy.pace||'—'))+issueList(c.issues)+btn('打开 04 文案','step:1')+'</section>'+
 '<section class="wadvicecard" id="wadvice-storyboard"><header><b>05 · 分镜建议</b><em>'+(s.approved?'结构通过':'需处理')+'</em></header>'+(s.shots||[]).map(x=>'<article class="wshot"><b>'+esc(x.at)+' s · '+esc(x.text)+'</b>'+note('持续 '+x.seconds+' 秒　'+(x.mood||'')+' '+(x.action||'')+'\n画面需求：'+x.visual_need+'\n声音需求：'+x.audio_need)+'</article>').join('')+issueList(s.issues)+note('具体素材由固定程序从本板块索引匹配，建议区不提供素材路径。')+btn('打开 05 分镜','step:2')+'</section>'+
 '<section class="wadvicecard" id="wadvice-quality"><header><b>07 · 质检建议</b><em>'+(q.approved?'无阻断项':'有处理项')+'</em></header>'+note('当前底图分级：'+(agentResult.material_review?.base_quality||'未提供')+'。质检只给退回建议，不能通过、发布或改任务。')+issueList(q.issues)+btn('进入 07 人工质检','step:4')+'</section></div>'
}
function modelPanel(){
 const s=modelStatus||{state:'loading',message:'正在检查真实模型登录状态…'};
 if(s.state==='generating')return '<section class="wmodel"><header><b>真实模型 Agent</b><em>生成中</em></header>'+note(s.message||'正在依次生成文案、分镜和质检建议，固定程序将逐层复核。')+btn('取消本次生成','model:cancel')+'</section>';
 if(s.state==='ready'){
  const r=s.routes||{},label=k=>esc(r[k]?.model||'未配置')+(r[k]?.fallback_model?' → '+esc(r[k].fallback_model):'');
  return '<section class="wmodel"><header><b>F20 AI 调度</b><em>已登录 · '+esc(s.user)+'</em></header>'+note('04 '+label('copy')+'\n05 '+label('storyboard')+'\n07 '+label('quality'))+note(s.message||'按节点使用持久化主备模型；成功结果支持幂等复用，失败原因进入 AI 台账。')+btn('AI 调度设置','ai:config')+btn('生成真实模型建议','model:generate','accent')+'</section>'
 }
 if(s.state==='login_required')return '<section class="wmodel"><header><b>真实模型 Agent</b><em>需要登录</em></header>'+note(s.message)+field('邮箱','email',s.email||'','email','autocomplete="email"')+(s.emailSent?field('邮箱验证码','otp','','text','inputmode="numeric" autocomplete="one-time-code"')+btn('验证并登录','model:verify','accent'):btn('发送邮箱验证码','model:send','accent'))+'</section>';
 return '<section class="wmodel"><header><b>真实模型 Agent</b><em>'+(s.state==='no_models'?'无可用模型':'连接状态')+'</em></header>'+note(s.message||'正在检查模型状态…')+btn('重新检查','model:status')+'</section>';
}
function renderAdvice(focus='copy'){
 const external=!!agentResult?.model?.enabled;
 const source=external?'真实模型：'+esc(Object.values(modelInfo?.models||{copy:modelInfo?.model||'已选择'}).join(' / '))+'；结果已由本地固定程序再次校验。'+(modelInfo?.degraded?.storyboard?'\n05 已降级：'+esc(modelInfo.degraded.storyboard):'')+(modelInfo?.degraded?.quality?'\n07 已降级：'+esc(modelInfo.degraded.quality):''):'当前显示本地规则建议，尚未调用真实模型。';
 modal('F11 受控建议 · 只读影子',note(source+' 本次写入：任务 0、事件 0、素材 0；不会自动采用或发布。')+modelPanel()+adviceCards(),btn('查看本地规则建议','advice:'+focus)+btn('关闭','close','accent'),true);
 const card=$('#wadvice-'+focus);if(card)card.scrollIntoView({block:'start'})
}
async function showAdvice(focus='copy'){
 if(!t)return modal('F11 受控建议',note('请先选择一条现有任务。建议功能不会替你创建或修改任务。'),btn('关闭','close','accent'));
 agentResult=await agentApi('shadow',{board:t.board,platform:t.platform,candidate:t.copy,length:t.length,split:t.split,base_sha:t.layers?.[0]?.sha||'',tags:t.tags||[],legacy_compat:true});
 modelInfo=null;modelStatus={state:'loading',message:'正在检查真实模型登录状态…'};renderAdvice(focus);
 try{modelStatus=await window.HIDAgentModel.status()}catch(e){modelStatus={state:'error',message:e.message||String(e)}}
 if(dlg.open)renderAdvice(focus)
}
async function modelCommand(v){
 if(v==='cancel')return window.HIDAgentModel.cancel();
 if(v==='status'){modelStatus=await window.HIDAgentModel.status();return renderAdvice()}
 if(v==='send'){
  const email=val('email');modelStatus=await window.HIDAgentModel.sendEmail(email);modelStatus.email=email;return renderAdvice()
 }
 if(v==='verify'){
  const email=val('email');modelStatus=await window.HIDAgentModel.verifyEmail(email,val('otp'));modelStatus.email=email;return renderAdvice()
 }
 if(v==='generate'){
  modelStatus={state:'generating',message:'正在按 04／05／07 的主备配置生成；请勿重复点击。'};renderAdvice();
  try{
   const common={board:t.board,platform:t.platform,length:t.length,split:t.split,base_sha:t.layers?.[0]?.sha||'',tags:t.tags||[]};
   const generated=await window.HIDAgentModel.generateAll(t,agentResult,async(payload,external)=>agentApi(external?'model-shadow':'shadow',{...common,...payload}));
   agentResult=generated.result;modelInfo=generated;modelStatus=await window.HIDAgentModel.status();modelStatus.message='生成完成；实际模型、降级和幂等复用情况已写入 AI 台账。';
  }catch(e){
   modelStatus=await window.HIDAgentModel.status();modelStatus.message=e.message||String(e);
  }
  return renderAdvice()
 }
}
const aiRouteNames={copy:'04 文案生成',storyboard:'05 分镜时间线',quality:'07 结构化复核',audio_tag:'06 音效标签'};
function aiModelOptions(current,empty=false){
 const list=modelStatus?.models||[],values=[...new Set([current,...list.map(x=>x.id)].filter(Boolean))];
 const entries=values.map(id=>{const item=list.find(x=>x.id===id);return [id,item?.name?item.name+'（'+id+'）':id]});
 return opt(empty?[['','不使用备用模型'],...entries]:entries,current)
}
const aiSel=(name,key,current,empty=false)=>'<label>'+esc(name)+'<select name="'+key+'">'+aiModelOptions(current,empty)+'</select></label>';
async function aiConfig(){
 modelStatus=await window.HIDAgentModel.status();
 const saved=await api('ai/config'),routes=saved.routes;
 const sections=Object.entries(aiRouteNames).map(([route,name],i)=>{
  const x=routes[route];
  return '<details class="wai-route" '+(i===0?'open':'')+'><summary><b>'+esc(name)+'</b><small>'+esc(x.prompt_version)+'</small></summary>'+
   group(aiSel('主模型',route+'_model',x.model),aiSel('备用模型',route+'_fallback',x.fallback_model,true))+
   group(field('单次超时（秒）',route+'_timeout',x.timeout_ms/1000,'number','min="5" max="90" step="1"'),field('失败重试（0–2）',route+'_retries',x.max_retries,'number','min="0" max="2" step="1"'),field('温度（0–0.7）',route+'_temperature',x.temperature,'number','min="0" max="0.7" step="0.1"'))+'</details>'
 }).join('');
 modal('04　AI 调度设置',note('配置保存在本机内容工厂数据库，刷新不会丢失。主模型失败时按配置重试，再切换备用模型；本地契约不通过时不会靠重复生成绕过。')+sections+'<p class="wsafety">生产主模型会固定保存，Auto 可留作备用。更换主模型前请先跑三路线内部样本。WorkBuddy Cloud 凭据仍由现有登录会话管理，本设置不保存密钥，也不改变微信模型或发布总闸。</p>',btn('保存四类配置','ai:save','accent')+btn('查看 AI 台账','ai:runs_all')+btn('关闭','close'),'drawer')
}
async function aiSave(){
 const routes={};
 for(const route of Object.keys(aiRouteNames))routes[route]={
  model:val(route+'_model'),fallback_model:val(route+'_fallback'),
  timeout_ms:Math.round(Number(val(route+'_timeout'))*1000),max_retries:Number(val(route+'_retries')),
  temperature:Number(val(route+'_temperature'))
 };
 await window.HIDAgentModel.saveRoutes(routes);modelStatus=await window.HIDAgentModel.status();return aiConfig()
}
async function aiRuns(all=false){
 const taskId=all?'':t?.id||'',x=await window.HIDAgentModel.runLedger(taskId);
 const rows=x.items.map(z=>'<details class="wai-run"><summary><b>'+esc(aiRouteNames[z.route]||z.route)+' · '+esc(z.status)+'</b><small>'+esc(z.started_at||'')+'</small></summary><dl><dt>请求 / 实际</dt><dd>'+esc(z.requested_model)+' → '+esc(z.actual_model||'—')+'</dd><dt>任务</dt><dd>'+esc(z.task_id)+'</dd><dt>耗时 / 尝试</dt><dd>'+esc(z.duration_ms||0)+' ms / 第 '+esc(z.attempt||1)+' 次登记'+(z.cache_hits?' · 复用 '+z.cache_hits+' 次':'')+'</dd><dt>提示词</dt><dd>'+esc(z.prompt_version)+'</dd></dl>'+(z.error?'<p class="wfailure">'+esc(z.error)+'</p>':'')+(z.trace?.length?note(z.trace.map(y=>(y.model||'模型')+' · '+(y.status||'')+(y.error?'：'+y.error:'')).join('\n')):'' )+'</details>').join('');
 const shown={succeeded:0,failed:0,running:0};for(const item of x.items)shown[item.status]=(shown[item.status]||0)+1;
 modal('07　AI 运行台账',note((taskId?'当前任务 · 显示 '+x.items.length+' 条登记':'全部任务 · 共 '+x.total+' 条登记')+'。当前显示：成功 '+(shown.succeeded||0)+' · 失败 '+(shown.failed||0)+' · 执行中 '+(shown.running||0))+'<div class="wai-summary">'+note('这里记录请求模型、实际模型、提示词版本、耗时、重试与具体错误；不会授予 AI 发布权限。')+'</div>'+(rows||note('尚无 AI 运行记录。')),btn('看当前任务','ai:runs')+btn('看全部','ai:runs_all')+btn('AI 调度设置','ai:config','accent')+btn('关闭','close'),'drawer')
}
async function qualityBoard(){
 const x=await agentApi('material-reviews');
 const cards=[['approved','可用'],['review','待复核'],['blocked','禁用']].map(([k,n])=>'<section class="wgrade g-'+k+'"><b>'+n+'</b><strong>'+x.counts[k]+'</strong><small>'+esc(x.rules[k])+'</small></section>').join('');
 const list=x.items.map(z=>'<button type="button" class="wrow wgradeitem" data-wf="reviewitem:'+esc(z.sha)+'"><b>'+esc(z.name)+'</b><small>'+esc(z.role+' / '+(z.scope||'公共素材')+' · '+z.quality_source)+'</small><em>'+esc(z.quality_label)+'</em><span>'+esc(z.review)+'</span></button>').join('');
 modal('素材质量分级',note('按内容指纹去重，共 '+x.total_unique+' 项；未分级 '+x.unrated+' 项。未分级不等于可用。原始素材不移动、不删除。')+'<div class="wgrades">'+cards+'</div>'+title('已分级清单')+(list||note('尚无分级记录'))+note('点击条目可定位到素材仓；保存分级需人工确认。禁用项会被固定匹配排除，待复核项仅作内部试样并保留质检提示。'),btn('关闭','close','accent'),true)
}
function autoDetails(){
 if(!t?.auto)return startConfig();
 const a=t.auto,report=a.quality||{};
 const chain=Array.from({length:9},(_,i)=>{const n=i+2,done=(a.step||1)>n||['awaiting_review','completed'].includes(a.status);return '<article class="wautoevent '+(done?'done':(a.step||1)===n?'now':'')+'"><b>'+num(n)+'　'+esc(steps[n-1][0])+'</b><span>'+esc(done?'已完成':(a.step||1)===n?(a.error||a.message):'等待前序节点')+'</span></article>'}).join('');
 const coverage=t.result?.meta?.frame_check?.green_coverage||[];
 modal('自动整链 · '+t.copy.title,'<div class="wsplit"><section>'+(t.result?showMedia(true):'<div class="wautoposter"><b>'+esc(a.progress||0)+'%</b><span>'+esc(a.message||'等待调度')+'</span></div>')+note(t.result?.path||'成品尚未生成')+(coverage.length?note(coverage.map(x=>(x.label||'绿幕')+'：'+x.from+'–'+x.to+' 秒，'+(x.covers_last_frame?'覆盖末帧':'未覆盖末帧')+(x.pad_mode==='freeze'?'，末帧冻结补齐':'')).join('\n')):'')+(t.result?.meta?.frame_check?.audio_check?note('音频本地质检：'+t.result.meta.frame_check.audio_check.metrics.rms_db+' dB · '+t.result.meta.frame_check.audio_check.segments.length+' 个分时前景段；AI 未伪称听过音频'):'')+(t.sound_effects?.length?note('独立音效：'+t.sound_effects.map(x=>x.label+'／'+x.name).join('；')):note('独立音效：无合格匹配，保留绿幕分时自带音效'))+(t.result?btn('打开 10 本地回传','feedback','accent'):'')+'</section><section>'+title((t.platform==='xhs'?'小红书独立图文':t.board)+' · 第 '+(a.attempt||1)+' 次执行')+note(a.message||'')+note('AI：'+((a.ai?.status==='ready'?'已自动复核 · '+Object.values(a.ai.models||{copy:a.ai.model||''}).join(' / '):'本地规则兜底 · '+(a.ai?.message||'模型不可用'))))+(a.ai?.degraded?.storyboard?note('05 分镜降级：'+a.ai.degraded.storyboard):'')+(a.ai?.degraded?.quality?note('07 复核降级：'+a.ai.degraded.quality):'')+(a.error?note('最近异常：'+a.error):'')+chain+title('机器质量门 · 不等人工')+(report.issues?issueList(report.issues):note('尚未进入机器质量门。'))+note((t.match_notes||[]).join('\n'))+'</section></div>'+title('最近任务记录')+t.log.slice(0,18).map(x=>note(x.ts.slice(5,19).replace('T',' ')+'　'+(ops[x.action]||x.action)+'　'+x.info)).join(''),(['blocked','failed'].includes(a.status)?btn('失败队列重新自动跑','auto_retry','accent'):'')+btn('AI 台账','ai:runs')+btn('AI 设置','ai:config')+btn('关闭','close'),true)
}
async function withTimeout(promise,ms,label){
 let timer;try{return await Promise.race([promise,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error(label+'超时，已自动降级')),ms)})])}finally{clearTimeout(timer)}
}
async function createAuto(platform,board){
 const payload={op:'create',auto:true,platform,qty:1,token};if(platform==='dy')payload.board=board;
 const err=$('.werror');if(err)err.textContent='正在自动写文案并执行 AI 复核，无需中途确认…';
 try{
  const status=await withTimeout(window.HIDAgentModel.status(),12000,'模型状态检查');
  if(status.state!=='ready')throw Error(status.message||'真实模型未就绪，使用本地自动文案');
  const seed={client_id:token,board:platform==='xhs'?'BGO':board,platform,length:5.5,split:2.3,copy:{},layers:[],tags:[]};
  const generated=await withTimeout(window.HIDAgentModel.generateAll(seed,null,async(input,external)=>agentApi(external?'model-shadow':'shadow',{board:seed.board,platform,length:5.5,split:2.3,...input})),240000,'AI文案与复核');
  if(!generated.result.storyboard?.approved)throw Error('分镜未通过本路线台词与时间线复核，已自动使用本地合格分镜');
  payload.candidate=generated.result.copy.copy;
  const modelIssues=(generated.result.quality?.issues||[]).filter(x=>x.source==='model');
  payload.ai_bundle={};
  if(!generated.degraded.storyboard)payload.ai_bundle.storyboard=generated.result.storyboard;
  if(!generated.degraded.quality)payload.ai_bundle.quality={issues:modelIssues};
  payload.ai={status:'ready',model:generated.model,models:generated.models,degraded:generated.degraded,
              runs:generated.runs,cached:generated.cached,
              message:'04 文案已由真实模型生成；05／07 按各自结果继续或明确降级，详情见 AI 台账'};
 }catch(error){window.HIDAgentModel.cancel();payload.ai={status:'local_fallback',message:(error.message||String(error)).slice(0,240)}}
 const r=await action(payload);if(dlg.open)dlg.close();await refresh(r.id);followAuto()
}
async function retryAuto(){
 const err=$('.werror');await api('scan',{});
 for(let i=0;i<240;i++){
  await new Promise(resolve=>setTimeout(resolve,800));
  const latest=await api('desk');state=latest;
  if(err?.isConnected)err.textContent='正在自动刷新素材索引　'+(latest.progress?.done||0)+' / '+(latest.progress?.total||0);
  if(!latest.progress?.running){if(latest.progress?.error)throw Error(latest.progress.error);break}
  if(i===239)throw Error('索引刷新尚未完成，请稍后再次点击重试')
 }
 return commit({op:'auto_retry'},-1)
}
function followAuto(){
 clearInterval(autoPoll);
 autoPoll=setInterval(async()=>{
  if(lock||autoBusy||!t?.auto)return;
  if(!['queued','running','retrying'].includes(t.auto.status)){clearInterval(autoPoll);return}
  autoBusy=true;
  try{await refresh(t.id);if(!['queued','running','retrying'].includes(t?.auto?.status))clearInterval(autoPoll)}catch(e){clearInterval(autoPoll);fault(e)}finally{autoBusy=false}
 },1200)
}
function feedback(){
 if(!t)return startConfig();
 const receipts=[...(t.auto_receipt?[t.auto_receipt]:[]),...(t.receipts||[])];
 modal('10　发布回传',title(t.copy.title)+note(t.auto_receipt?'前段已自动完成本机内部回传；这不是平台发布成功。人工终审、暂停、存草稿和发布确认在手机端后段执行。':t.package?'已交接待确认稿，发布结果请核对下方回执。':'尚未交接待确认稿。完成质检、渲染和验片后，在第 09 步选择执行方式。')+
 title('本稿回执 · '+receipts.length)+(receipts.map(x=>'<article class="wshot"><b>'+esc(receiptLabel(x))+'　'+esc(({dry_run:'试运行',live:'实机',...modes})[x.mode]||x.mode)+'</b>'+note(x.run_at+'　'+(x.device_id?x.device_id+' 号机':'仅本机')+'　'+x.run_id)+(x.note?note(x.note):'')+'</article>').join('')||note('尚无手机回执'))+
 title('任务记录')+t.log.map(x=>note(x.ts.slice(5,19).replace('T',' ')+'　'+(ops[x.action]||x.action)+'　'+x.info)).join(''),
 btn('刷新回执','receipt')+(t.auto?btn('查看自动整链','auto:detail','accent'):t.package?btn('查看待确认稿','package','accent'):btn('查看执行方式','step:6','accent')))
}
function fault(err){
 const info=window.HIDFlow21.errorView(err,t),text=info.message;
 if(dlg.open){const box=$('.werror');if(box){box.classList.add('failed');box.textContent='未完成：'+text}}
 if(!state)board.innerHTML='<p class="wfailure">'+esc(text)+'</p>'+btn('重试','refresh');
 if(!faultDlg)return;
 faultDlg.innerHTML='<header><b>操作未完成 · 接口错误</b>'+btn('×','closefault')+'</header><main><dl class="wfault-meta"><dt>接口</dt><dd>'+esc(info.endpoint)+'</dd><dt>HTTP 状态</dt><dd>'+esc(info.httpStatus)+'</dd><dt>具体错误</dt><dd>'+esc(text)+'</dd><dt>是否进入返工</dt><dd>'+esc(info.rework)+'</dd></dl><p>错误不会显示为 100% 完成；任务是否实际改变，以刷新后的持久状态为准。</p></main><footer>'+btn('刷新任务','refresh')+btn('关闭','closefault','accent')+'</footer>';
 if(!faultDlg.open)faultDlg.showModal()
}
async function refresh(id){
 agentResult=null;state=await api('desk');
 let remembered;
 try{remembered=sessionStorage.getItem('hid.flow.last')}catch{}
 id=[id,remembered].find(key=>state.tasks.some(v=>v.id===key))||state.tasks.find(v=>!['已作废','已暂停'].includes(v.status))?.id||state.tasks[0]?.id;
 t=id?await api('task/'+id):null;
 if(t)try{sessionStorage.setItem('hid.flow.last',t.id)}catch{}
 draw()
}
function modal(h,body,foot='',wide=false){
 unsaved=false;const drawer=wide==='drawer',wasModal=dlg.matches(':modal');
 if(dlg.open&&wasModal===drawer)dlg.close();
 dlg.className=drawer?'drawer':wide?'big':'';
 host.classList.toggle('drawer-open',drawer);
 dlg.innerHTML='<header><b>'+esc(h)+'</b><small>'+esc(t?ps[t.platform]+' / '+(t.platform==='xhs'?'独立图文':t.board)+'　'+t.state:'')+'</small>'+btn('×','close')+'</header><main>'+body+'</main><footer><span role="status" class="werror"></span>'+foot+'</footer>';
 if(!dlg.open){if(drawer)dlg.show();else dlg.showModal()}dlg.querySelector('main').scrollTop=0
}
function routeCard(platform,board){
 const xhs=platform==='xhs',scope=(xhs?'BGO':board)+'/'+ps[platform];
 const bases=state.counts.filter(x=>x.scope===scope&&x.role==='底图').reduce((a,x)=>a+x.n,0);
 const greens=state.counts.filter(x=>x.role==='绿幕').reduce((a,x)=>a+x.n,0);
 const name=xhs?'小红书 · 独立图文':board==='BGO'?'抖音 · BGO 酒吧':'抖音 · 商务 KTV 包房';
 const chain=xhs?'独立文案 → 单图匹配 → 标记 → 内部成图 → 本机回传':'场景句 → 我／姐妹双情绪 → 左右双绿幕 → 分时自带音效';
 const stock=xhs?bases+' 张独立目录图片':bases+' 个底图 · '+greens+' 个四情绪绿幕';
 return '<button type="button" class="wroute '+(xhs?'xhs':board==='BGO'?'bgo':'ktv')+'" data-wf="auto:'+platform+':'+(xhs?'':board)+'"><span>'+(xhs?'03':board==='BGO'?'01':'02')+'</span><b>'+esc(name)+'</b><p>'+esc(chain)+'</p><small>'+esc(stock)+'</small><em>选择后立即自动执行 02–10 →</em></button>'
}
function start(){
 token=crypto.randomUUID?.()||String(Date.now())+Math.random().toString().slice(3);
 modal('01　开始 · 三选一',title('只选业务，前段一次自动跑通')+'<div class="wroutes">'+routeCard('dy','BGO')+routeCard('dy','商务KTV')+routeCard('xhs','')+'</div>'+note('同一次开始自动写文案、生成时间线、轮换素材、机器质检、补帧渲染、失败重试和本地回传；状态逐步落盘，重启续跑。存疑只标记续传，硬伤自动换素材或文案。')+'<div class="wsafety">前段不设中途人工节点。人工终审、暂停、存草稿和发布确认全部留在手机端后段；此处不会操作手机或公开发布。AI 未就绪时明确标记并用本地合格文案兜底。</div>',btn('高级手动分步（旧稿兼容）','manual_start')+btn('取消','close','accent'))
}
function manualStart(plat='',name=''){
 token=crypto.randomUUID?.()||String(Date.now())+Math.random().toString().slice(3);
 const platform=plat||t?.platform||'';
 modal('01–03　高级手动分步',title('先选发布平台，再进入对应业务')+group(sel('发布平台','platform',platform,[['','请先选择平台'],...Object.entries(ps)]),'<span id="wboardfield">'+sel('业务板块（仅抖音）','board',name||(platform==='dy'?t?.board:'')||'BGO',state.boards)+'</span>',field('文案数量','qty',1,'number','min="1" max="100"'))+'<p id="wfolder" role="status"></p>'+note('此入口保留逐步编辑。小红书使用独立内置图文模板，也可填写自备文案；抖音才读取对应业务话术。')+'<details id="wcustom"><summary id="wcustomtitle">使用自备文案</summary>'+field('抖音：场景句 | 我台词 | 姐妹台词 | 我情绪 | 姐妹情绪；小红书沿用原五段','custom','','area','placeholder="领队说再练一遍|这话我熟|第八遍了姐妹|无语-呆滞-破防|笑-憋笑-吃瓜"')+'</details>',btn('生成文案与分镜','create','accent'));path()
}
function path(){
 const platform=val('platform'),dy=platform==='dy',boardField=$('#wboardfield'),boardInput=dlg.querySelector('[name="board"]'),create=dlg.querySelector('[data-wf="create"]');
 if(boardInput){
  if(dy&&!boardInput.value)boardInput.value=boardInput.dataset.last||state.boards[0];
  if(!dy){if(boardInput.value)boardInput.dataset.last=boardInput.value;boardInput.value=''}
  boardInput.disabled=!dy;boardField.hidden=!dy;
 }
 if(create){create.disabled=!platform;create.textContent=platform==='xhs'?'生成小红书图文草稿':'生成文案与分镜'}
 const custom=$('#wcustom'),customTitle=$('#wcustomtitle');if(custom&&platform==='xhs')custom.open=true;
 if(customTitle)customTitle.textContent=platform==='xhs'?'覆盖独立内置图文文案（可选，不调用抖音话术）':'使用自备文案';
 if(!platform){$('#wfolder').textContent='请先选择发布平台；未选择前不会进入任何业务分支。';return}
 if(!dy){
  const scope='BGO/小红书',count=state.counts.filter(x=>x.scope===scope&&x.role==='底图').reduce((a,x)=>a+x.n,0);
  $('#wfolder').textContent='小红书独立图文　·　BGO／商务 KTV 已禁选　·　锁定共享目录 '+(state.folders?.[scope]||state.base)+'　'+count+' 张图片';return
 }
 const scope=val('board')+'/'+ps[platform],count=state.counts.filter(x=>x.scope===scope&&x.role==='底图').reduce((a,x)=>a+x.n,0),mapping=val('board')==='BGO'?'BGO＝酒吧业务 → 酒吧话术':'商务 KTV＝包房业务 → 包房话术';
 $('#wfolder').textContent=mapping+' → 我／姐妹双角色话术 → 对应底图＋左右双绿幕 → 分时自带音效\n锁定目录　'+(state.folders?.[scope]||state.base)+'　'+count+' 个底图'+(count?'':'，当前仅可备文案');
}
function queue(){
 modal('任务队列　'+state.tasks.length,group(field('搜索标题、板块或批次','term','','search'),sel('进度','status','',[['','全部'],...new Set(state.tasks.map(x=>x.status))]))+'<div id="wqueue"></div>',btn('新任务','new','accent'));queueList()
}
function queueList(){
 const list=state.tasks.filter(x=>(!val('status')||val('status')===x.status)&&[x.board,x.title,ps[x.platform],x.batch,x.id].join('').includes(val('term')));
 $('#wqueue').innerHTML=list.map(x=>'<button class="wrow" data-wf="load:'+x.id+'"><small>'+esc(x.platform==='xhs'?'独立图文':x.board)+' / '+ps[x.platform]+'　'+x.n+'/'+x.qty+'</small><b>'+esc(x.title)+'</b><em>'+esc(x.status)+'</em></button>').join('')||note('没有符合条件的稿件')
}
function history(){
 modal('WorkBuddy 内容复核',title('4 条 W2 已退回')+Object.entries(state.wb.reviews).map(([id,x])=>'<details><summary>'+esc(x.name)+'　'+x.score+' 分　'+esc(x.verdict)+'</summary>'+note(x.reason)+note(x.audio)+note(x.advice)+btn('查看修订稿','load:'+state.tasks.find(y=>y.batch==='workbuddy-'+x.name.slice(0,-3))?.id)+'</details>').join('')+title('24 条故事　10 保留　14 重写')+state.wb.stories.map(x=>'<details><summary>'+esc(x.id+'　'+x.vote+'　'+x.captions[0].replace('\n',' / '))+'</summary>'+note(x.reason)+note(x.edit)+x.captions.map((s,i)=>btn('用第 '+(i+1)+' 句新建','wbcopy:'+x.id+':'+i)+note(s)).join('')+'</details>').join(''),btn('回到队列','queue'))
}
function tracks(){return t.layers.slice(1).map(z=>'<details><summary>'+esc(z.role+'　'+z.name)+'</summary>'+note(z.at+' 秒出场，源文件 '+z.start+' 秒起，持续 '+z.seconds+' 秒 · '+z.tags)+'<div class="wmedia">'+play({id:z.id,kind:/\.(gif|jpe?g|png|webp)$/i.test(z.path)?'图片':'视频'})+'</div></details>').join('')}
function layerform(z,j){
 return '<details class="wlayer" data-id="'+esc(z.id)+'" open><summary>'+esc(z.role+'　'+z.name+'　'+z.rights)+'</summary>'+note(z.id+'　'+z.path)+
 group(...(j?[field('出场秒','at',z.at,'number','step=".01"'),field('画面时长秒','seconds',z.seconds,'number','step=".01"'),field('自带音效秒','audio_seconds',z.audio_seconds??z.seconds,'number','step=".01"')]:[]),field('源起点秒','start',z.start,'number','step=".01"'),field('音量 %','volume',z.volume,'number','min="0" max="100" '+(!z.audio?'disabled':'')))+
 (j?group(sel('尺寸档位','size',z.size||'中',['小','中','大']),sel('位置','side',z.side,['左','右','中央']),field('角色','label',z.label,'text','maxlength="8"'))+group(tick('绿幕','green',z.green),btn('移除图层','remove:'+j)):'')+'</details>'
}
function tags(){
 const tools=btn('关联已核实人物','profile')+field('第二标记兴趣，留空不添加','hobby',t.tags[1]?.split(' ')[1]||'')+(!t.example?tick('已确认兴趣及使用范围','hobby_ok'):'');
 return title('小红书图上标记')+note(t.tags.join('　'))+tools+sel('点图移动','pin',0,[[0,'身高与艺名'],[1,'兴趣或爱好']])+t.coords.map(([x,y],i)=>group(field('横向 %','x'+i,Math.round(x*100),'number'),field('纵向 %','y'+i,Math.round(y*100),'number'))).join('')+group(btn('随机示例 / 重读已核实资料','shuffle'),btn('保存标记','tag'))+note('真实标记从故事工坊关联的已核实人物读取。未关联时只预览示例。当前手机支持一个标记。')
}

function step(k){
 if(!t)return start();
 if(t.auto?.enabled)return autoDetails();
 const c=t.copy,pic=t.platform==='xhs',blocked=['已作废','已暂停'].includes(t.state),locked=blocked||!!t.package;
 if(blocked)k=0;
 const view=(body,foot='',wide=false)=>modal(num(stepNo[k])+'　'+steps[stepNo[k]-1][0],body,foot,wide);
 const why=field('核对意见或问题原因','reason','','area','maxlength="200"');
 if(k===0)return view(title(c.title)+note(t.folder)+note('批次 '+t.batch+'　任务 '+t.id)+note('状态 '+t.state+'　'+t.reason)+note('本机草稿　'+state.out+'\\草稿\\'+t.id+'.json')+(t.auto?inlineAdvice('quality'):'')+why+group(btn('转人工','manual','',locked),btn('作废任务','cancel','',t.state==='已作废'||!!t.package),btn('另存文案','clone')),btn('查看队列','queue')+(t.auto?btn('自动整链画面','auto:detail','accent'):'')+btn(t.state==='已暂停'?'恢复':'暂停',t.state==='已暂停'?'resume':'pause','',!!t.package||t.state==='已作废')+btn('新任务','new','accent'));
 if(k===1)return view(field('顶部场景句','title',c.title)+field('正文','body',c.body,'area')+group(sel('对话结构','dialogue',c.dialogue||'单人兼容',['双人补刀','单人兼容']),field('梗类型','meme',c.meme||'情绪反差'),sel('素材方式','reaction_type','通用绿幕',['通用绿幕']))+group(field('我台词（7字内）','p0',c.parts[0]),field('姐妹补刀（7字内）','p1',c.parts[1]))+group(field('我情绪短签','mood',c.mood),sel('我绿幕四情绪','action',c.action,emotions),field('字幕节奏','pace',c.pace))+group(field('姐妹情绪短签','partner_mood',c.partner_mood||''),sel('姐妹绿幕四情绪','partner_action',c.partner_action||'笑-憋笑-吃瓜',emotions))+inlineAdvice('copy')+note('文案来源：'+(c.source||state.copy_dirs?.[t.board]||'独立图文模板')+'\n'+(t.repeated?'以前用过同一分段，请改写。':'')+'双角色只生成场景句、双方短台词和情绪标签；具体素材由固定程序匹配。改动文案会清空本版选材和质检。'),btn('看分镜','step:2')+btn('保存并更新分镜','copy','accent',locked));
 if(k===2)return view(title(c.title)+note('我：'+c.action+'　姐妹：'+(c.partner_action||'旧稿不适用')+'　素材：左右通用绿幕　字幕节奏：'+(c.pace||'短停再接'))+t.timeline.map((v,i)=>'<article class="wshot"><b>'+v.at+' s　'+esc(v.text)+'</b>'+note('持续 '+v.seconds+' 秒　停顿 '+v.pause+' 秒　'+v.mood+'　强调「'+v.emphasis+'」　'+v.need)+note(v.audio_need||'')+'</article>').join('')+group(field('总长（4 至 7 秒）','length',t.length,'number','step=".05"'),field('第二段入点','split',t.split,'number','step=".05"'),tick('首尾淡入淡出','fade',t.fade))+inlineAdvice('storyboard')+note('保存后按最新时间线重新匹配。小红书单图只将分段用作配文参考。'),btn('调整时间','time','',locked)+btn('匹配本板块素材','match','accent',locked));
 if(k===3)return view('<div class="wsplit"><section>'+showMedia()+tracks()+note(t.folder)+note((t.match_notes||[]).join('\n'))+note(t.reason||'固定程序按双方四情绪索引匹配两条不同绿幕；我在左、姐妹在右，底图静音，音效分时播放。')+group(btn('更换底图','basepick','',locked),!pic?btn('增加图层','add','',locked||!t.layers.length):'')+'</section><section>'+(!t.layers.length?title('尚未选入底图')+note('请先匹配本板块素材；缺底图或对应情绪绿幕时，在 D 盘既定目录补充后重新扫描。'):pic?tags():t.layers.map(layerform).join(''))+'</section></div>',btn('素材仓','warehouse')+btn('重新匹配','match','',locked)+(t.layers.length&&!pic?btn('保存图层','layers','',locked):'')+btn('进入质检','step:4','accent',!t.layers.length),true);
 if(k===4)return view('<div class="wsplit"><section>'+showMedia(!!t.result)+title(c.title)+note(c.parts.join('　'))+note(c.body)+note(t.layers.map(x=>x.role+' '+x.tags+'　'+x.rights).join('\n'))+tracks()+'</section><section>'+inlineAdvice('quality')+title('人工逐项核对')+checks.map((x,i)=>tick(x,'check'+i)).join('')+field('复核人','user')+why+note('通过后可制作内部成片。未取得授权或使用示例资料的稿件无法交接。')+'</section></div>',btn('打回修改','reject','',locked)+btn('转人工','manual','',locked)+btn('确认内部质检','qc','accent',locked||!t.layers.length),true);
 if(k===5)return view('<div class="wsplit"><section>'+showMedia(true)+'</section><section>'+title(c.title)+note(t.reason||t.state)+note(t.result?.path||'完成质检后，按最终时间线渲染到 D 盘。')+(t.result&&!pic?note(t.result.meta.duration+' 秒　'+t.result.meta.tracks+' 路混音　'+(t.result.meta.mean_db??'—')+' dB'):'')+note(t.accept&&['待交接','待确认稿'].includes(t.state)?'已验片，意见　'+t.accept:pic?'请核对成图和标记位置。':'验片时先检查静音画面，再打开声音试听至片尾。')+why+'</section></div>',btn('退回','reject','',locked)+btn('复核素材','step:4')+btn(t.state==='渲染异常'?'重试渲染':'渲染成片','render','accent',!['待渲染','渲染异常'].includes(t.state))+btn('验片通过','accept','accent',t.state!=='待验片'),true);
 const ok=t.state==='待交接';
 view('<div class="wsplit"><section>'+showMedia(true)+note(t.result?.path||'尚未输出成片')+'</section><section>'+title(t.state)+group(sel('目标设备','device',t.device||0,[[0,'未选择'],...state.devices.map(n=>[n,n+' 号机'])]),sel('执行意向','mode',t.mode||'dry',[['dry','试运行'],['prep','仅准备'],['private','正式提交（仅自己可见）']]))+note('此处仅交接到待确认稿。手机提交在原十步发布中单独核对，保留全局暂停、设备与账号校验。视频和双标记尚未开放真机。')+tick('已复核成品、范围、授权，交接待确认稿','confirm')+note(t.dry?'本机试运行通过　'+t.dry:'还未完成本机试运行')+'</section></div>',btn('查看回传','feedback')+btn('本机试运行','dry','',!ok)+(t.package?btn('查看待确认稿','package','accent'):btn('交接待确认稿','handoff','accent',!ok||!t.dry||!!t.internal_only)),true)
}
const ops={time:'调整分镜',copy:'修改文案',match:'匹配素材',layers:'编辑图层',qc:'完成质检',render:'渲染',reject:'打回',manual:'转人工',accept:'验片',dry:'本机试运行',handoff:'转入待确认稿',tag:'调整标记',pause:'暂停',resume:'恢复',cancel:'作废',auto_retry:'自动重试'};
async function warehouse(role='',picking='',query=''){
 pick=picking;filter=role;page=0;
 modal(pick?'选择'+(pick==='base'?'本板块底图':'辅助素材'):'D 盘素材仓',group(sel('分类','role',role,pick==='base'?['底图']:pick?aux:[['','全部'],...new Set(state.counts.map(x=>x.role))]),field('文件名、路径、标签或指纹','q',query,'search'),btn('查找','find'),btn('上一页','prev'),btn('下一页','next'))+'<div class="wsplit"><section id="wresults"></section><section id="winspect"></section></div>',pick?btn('回到图层','step:3'):btn('质量分级','quality')+btn('重新扫描','scan'),true);
 await search()
}
async function search(){
 filter=val('role');results=await api('list?'+new URLSearchParams({role:filter,page,q:val('q'),scope:pick==='base'?t.board+'/'+ps[t.platform]:''}));
 selected=null;
 $('#wresults').innerHTML=note(results.total+' 个文件　第 '+(page+1)+' 页')+results.items.map((x,i)=>'<button class="wfile" data-wf="inspect:'+i+'"><b>'+esc(x.name)+'</b><small>'+esc([x.role,x.scope,x.tags.slice(0,28),x.rights].filter(Boolean).join(' / '))+'</small></button>').join('');
 $('#winspect').innerHTML=note('点选文件查看原始路径与标注。压缩包只登记，不执行其中的文件。');
 if(results.items.length)inspect(0)
}
function inspect(i){
 const z=selected=results.items[i];
 $('#winspect').innerHTML='<section class="wmedia">'+play(z)+'</section>'+note(z.name+'　'+z.kind+'　'+z.duration+' 秒　'+(z.audio?'有声':'无音轨'))+note(z.id+'　'+z.path)+note('质量分级：'+(z.quality_label||'未分级')+(z.quality_source?'　来源：'+z.quality_source:''))+note(z.review||'')+
 (pick?btn('选入当前稿','use','accent'):field('标签，注明动作和情绪','tags',z.tags)+group(sel('质量分级','quality',z.quality||'',[['','未分级'],['review','待复核（灰名单）'],['approved','可用（画面）'],['blocked','禁用（黑名单）']]),field('质量复核说明','review',z.review||''))+group(sel('授权状态','rights',z.rights,['待核对','仅内部','已核对']),field('允许用途，注明平台','usage',z.usage))+field('内部依据索引','proof',z.proof)+tick('已人工核对本次标注或底图归属','confirm')+btn('保存标注','mark')+(z.role==='待分配'?group(sel('分配板块','board',t?.board,state.boards),sel('平台','platform',z.kind==='图片'?'xhs':'dy',Object.entries(ps)),btn('建立底图引用','assign')):z.ref?btn('撤回底图引用','unassign'):''))
}
const nums=('at seconds audio_seconds start volume width').split(' ');
function layers(){
 return [...dlg.querySelectorAll('.wlayer')].map((n,i)=>{
 const obj={...t.layers[i]};for(const q of n.querySelectorAll('input,select'))obj[q.name]=q.type==='checkbox'?q.checked:nums.includes(q.name)?Number(q.value):q.value;
 return obj})
}
const values=()=>Object.fromEntries([...dlg.querySelectorAll('input,select,textarea')].map(x=>[x.name,x.type==='checkbox'?x.checked:x.value]));
async function commit(v,next){
 const r=await action(v);await refresh(r.id);unsaved=false;
 if(['auto_retry','resume'].includes(v.op))followAuto();
 if(v.op==='handoff')feedback();else if(next===-1)dlg.close();else step(next??stage())
}
async function run(k,v,w){
 if(k==='close'){dlg.close();return}
 if(k==='closefault'){faultDlg?.close();return}
 if(k==='refresh'){faultDlg?.close();dlg.close();return refresh(t?.id)}
 if(k==='exit'){const target=document.querySelector('.mode-btn[data-group="monitor"]');if(target)target.click();else switchView(false);return}
 if(k==='background'){
  lowSat=!lowSat;try{localStorage.setItem('hid.flow.saturation',lowSat?'low':'standard')}catch{}
  board.classList.toggle('low-sat',lowSat);const b=board.querySelector('[data-wf="background"]');if(b)b.textContent=lowSat?'背景：低饱和':'背景：标准';return
 }
 if(k==='old'||k==='package'){if(!t)return start();switchView(false);if(k==='package'){await old('refresh');await old('choose:'+t.package.id)}return}
 if(k==='start'&&v==='config')return startConfig();
 if(k==='douyin'&&v==='routes')return douyinRoutes();
 if(k==='xhs'&&v==='route')return xhsRoute();
 if(k==='checkpoint')return checkpoint();
 if(k==='node')return nodeSummary(+v);
 if(k==='nodefull')return openNode(+v);
 if(k==='audio')return audioLibrary();
 if(k==='audio_item')return audioItem(v);
 if(k==='audio_scan'){await api('audio/scan',{});return audioLibrary()}
 if(k==='audio_ai')return audioAI(v);
 if(k==='audio_rights'){await api('audio/rights',{sha:v,rights:val('rights')});return audioItem(v)}
 if(k==='stories')return old('flowSamples');
 if(k==='new')return start();
 if(k==='manual_start')return manualStart();
 if(k==='auto'){if(v==='detail')return autoDetails();return createAuto(v,w)}
 if(k==='toggle'){
  railOpen=!railOpen;board.classList.toggle('expanded',railOpen);
  $('.wrail').outerHTML=rail();fit();$('.wfold').focus({preventScroll:true});return
 }
 if(k==='branch')return branch(v);
 if(k==='asset'){
  if(!t)return startConfig();
  if(t.platform==='xhs')return modal('抖音业务分支不适用',note('小红书独立图文不使用抖音绿幕或任何抖音声音分支。'),btn('返回图文任务','step:0','accent'));
  return warehouse(v,'aux')
 }
 if(k==='choose'){
  if(v==='board'&&t?.platform!=='dy')return branch('board');
  return v==='board'?manualStart('dy',state.boards[+w]):manualStart(Object.keys(ps)[+w])
 }
 if(k==='records')return old('tool:records:all');
 if(k==='people')return old('people');
 if(k==='intent'){
  step(6);const input=dlg.querySelector('[name="mode"]');
  if(input&&!t?.package){input.value=v;input.focus()}return
 }
 if(k==='pass')return passInfo();
 if(k==='feedback'){if(t?.package)await refresh(t.id);return feedback()}
 if(k==='inventory'||k==='help')return utilities(k);
 if(k==='advice')return showAdvice(v||'copy');
 if(k==='model')return modelCommand(v);
 if(k==='ai'){
  if(v==='config')return aiConfig();if(v==='save')return aiSave();
  if(v==='runs')return aiRuns(false);if(v==='runs_all')return aiRuns(true)
 }
 if(k==='quality')return qualityBoard();
 if(k==='reviewitem')return warehouse('','',v);
 if(k==='profile'){
 const x=t.layers[0],info=await api('profiles/'+x.id);
 modal('关联本图已核实人物',note('先在故事工坊的「人物资料」核对艺名、身高、城市和授权，允许用途需注明小红书。保存后会重置本稿样片和质检。')+sel('人物代号','person',info.current,[['','解除关联，回到内部示例'],...info.options])+'<input type="hidden" name="previous" value="'+esc(info.current)+'">'+tick('已核实本次绑定或解除的对象','confirm'),btn('返回','step:3')+btn('确认变更','bind','accent'));return
 }
 if(k==='bind'){
 const layer=t.layers[0];await action({...values(),op:'bind',id:layer.id,sha:layer.sha});
 return commit({op:'tag',shuffle:true},3)
 }
 if(k==='create'){
  const input={...values(),op:k,token};if(input.platform==='xhs')delete input.board;
  return commit(input,1)
 }
 if(k==='step')return step(+v);
 if(k==='queue')return queue();
 if(k==='wb')return history();
 if(k==='wbcopy'){
  const x=state.wb.stories.find(x=>x.id===v),parts=x.captions[Number(w)].split('\n');
  manualStart('dy',x.line==='BGO'?'BGO':'商务KTV');dlg.querySelector('details').open=true;dlg.querySelector('textarea').value=[x.topic,...parts,'待核对','无语-呆滞-破防','单人兼容'].join('|');return
 }
 if(k==='load'){await refresh(v);dlg.close();return}
 if(k==='warehouse')return warehouse(v||'');
 if(k==='add'||k==='basepick')return warehouse(k==='add'?'绿幕':'底图',k==='add'?'aux':'base');
 if(k==='inspect')return inspect(+v);
 if(['mark','assign','unassign'].includes(k)){
  const saved=await action({...values(),id:selected.id,sha:selected.sha,labelRev:selected.labelRev||0,op:k});
  await refresh(t?.id);await search();$('.werror').textContent='已保存　'+saved.name;return
 }
 if(k==='scan'){
  await api('scan',{});$('.werror').textContent='扫描中，原文件保持原位。';
  clearInterval(poll);poll=setInterval(async()=>{try{await refresh(t?.id);const x=state.progress;if(dlg.open)$('.werror').textContent=x.error||(!x.running?'扫描完成，重新查找即可查看。':x.done+' / '+x.total);if(!x.running)clearInterval(poll)}catch(e){clearInterval(poll);fault(e)}},2300);return
 }
 if(['find','prev','next'].includes(k)){page=k==='find'?0:Math.min(Math.max(0,Math.ceil(results.total/25)-1),Math.max(0,page+(k==='prev'?-1:1)));return search()}
 if(k==='use'){
  const x=selected;if(x.quality==='blocked')throw Error('该素材已列入禁用清单，请返回选择其他素材');
  const first=pick==='base',index=t.layers.length-1,dual=t.copy.dialogue==='双人补刀';
  const label=!first&&dual?(index===0?'我':'姐妹'):'',at=first||dual&&index===0?0:t.split;
  const seconds=first?t.length:Math.round(Math.min(t.length-at,x.duration||1.8)*1000)/1000;
  const side=first?'中央':dual?(index===0?'左':'右'):'中央';
  const layer={id:x.id,at,seconds,audio_seconds:!first&&dual&&index===0?Math.min(t.split,seconds):seconds,start:0,width:first?540:310,size:'中',side,volume:x.audio&&!first?100:0,green:!first,label};
  return commit({op:'layers',layers:first?[layer,...t.layers.slice(1)]:[...t.layers,layer]},3)
 }
 if(k==='remove')return commit({op:'layers',layers:layers().filter((x,i)=>i!==+v)},3);
 if(k==='layers')return commit({op:k,layers:layers()},3);
 if(k==='receipt'){await refresh(t.id);return feedback()}
 if(k==='auto_retry')return retryAuto()
 if(['reject','manual'].includes(k)){
  if(!t)return start();modal(k==='manual'?'异常转人工':'退回指定环节',sel('对应环节','node','素材',['文案','素材','渲染'])+field('具体问题','reason','','area')+note('保留现有成品记录，重新处理后需复审。退回渲染后，先在第 07 步重新质检。'),btn('确认记录','do:'+k,'accent'));return
 }
 if(k==='do')return commit({...values(),op:v},-1);
 if(k==='qc')return commit({...values(),op:k,checks:checks.map((_,i)=>i).filter(i=>yes('check'+i))},5);
 if(k==='shuffle'||k==='tag')return commit({...values(),op:'tag',shuffle:k==='shuffle',coords:[0,1].map(i=>[+val('x'+i)/100,+val('y'+i)/100])},3);
 if(ops[k]||k==='clone')return commit({...values(),op:k},({copy:2,time:3,match:3,render:5,accept:6,dry:6,handoff:6,clone:1})[k]??-1)
}
async function hit(op){
 if(op==='model:cancel'){window.HIDAgentModel?.cancel();return}
 if(!op||lock)return;
 const cmd=op.split(':')[0];
 if(unsaved&&['feedback','step','prev','next','find','inspect','close','exit','warehouse','add','basepick','match','reject','manual','new','queue','shuffle','advice','quality','reviewitem'].includes(cmd)&&!confirm('还有未保存的修改，确定离开？'))return;
 lock=true;const err=$('.werror');if(err)err.textContent='处理中…';host.setAttribute('aria-busy','true');
 try{await run(...op.split(':'));if(err?.isConnected&&err.textContent==='处理中…')err.textContent=''}
 catch(e){fault(e)}finally{lock=false;host.removeAttribute('aria-busy')}
}
window.HIDFlow={
 attach(el,dispatch){
 root=el;old=dispatch;if(!window.HIDFlow21||!window.HIDFlow22)throw Error('F22 真实状态或分支拓扑模块未加载');
 host=document.createElement('div');host.id='w17';host.innerHTML='<section id="wboard"></section><dialog id="wmodal"></dialog><dialog id="wfault"></dialog>';root.prepend(host);
 dlg=$('#wmodal');faultDlg=$('#wfault');board=$('#wboard');
 root.querySelector('.lf-top').insertAdjacentHTML('afterbegin',btn('← 新流水线','home','primary'));
 root.querySelector('[data-wf="home"]').onclick=()=>switchView(true);
 host.addEventListener('click',e=>{
  const pin=e.target.closest('.wpic');if(pin&&dlg.querySelector('[name=pin]')){
   const p=+val('pin'),r=pin.getBoundingClientRect();
   for(const [k,x] of [['x',(e.clientX-r.left)/r.width],['y',(e.clientY-r.top)/r.height]]){
    const percent=Math.max(5,Math.min(95,Math.round(x*100)));dlg.querySelector('[name='+k+p+']').value=percent;
    const mark=pin.querySelectorAll('span')[p];if(mark)mark.style[k==='x'?'left':'top']=percent+'%'
   }unsaved=true
  }
  hit(e.target.closest('[data-wf]')?.dataset.wf)
 });
 dlg.addEventListener('cancel',e=>{if(lock||unsaved&&!confirm('关闭并放弃未保存的修改？'))e.preventDefault()});
 dlg.addEventListener('input',e=>{const n=e.target.name;if(n==='term'||n==='status')queueList();else if(['board','platform'].includes(n)&&$('#wfolder'))path();else if(document.activeElement===e.target&&!['pin','role','q','board','platform','email','otp','model'].includes(n))unsaved=true});
 dlg.addEventListener('change',e=>{if(e.target.name==='role')hit('find');if(['board','platform'].includes(e.target.name)&&$('#wfolder'))path()});
 dlg.addEventListener('close',()=>{unsaved=false;host.classList.remove('drawer-open')});
 window.addEventListener('resize',fit);
 const observer=new ResizeObserver(fit);observer.observe(root);observer.observe(root.parentElement);
 document.fonts?.ready.then(fit);switchView(true)
 },leave(){if(dlg?.open)dlg.close();if(faultDlg?.open)faultDlg.close();clearInterval(poll);clearInterval(autoPoll)},fit};
})();
