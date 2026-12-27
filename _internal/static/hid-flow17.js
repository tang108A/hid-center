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
let selectedDialog='',lastNotice='',flowEdges=[],armed29=null;
const pending29=()=>t?.dispatch29?.active||['queued','running','retrying'].includes(t?.auto?.status);
function modeLabel29(){return armed29?(armed29.mode==='private'?'下条 · 私密发布':'下条 · 仅准备'):'模式 · 本机'}
function config29(){
 return modal('下一条任务 · 执行方式',title('1 号机 · 原测试账号')+note('本机模式只生成成品。选真机模式后，下一次点击顶部路线即开始执行，临时接管设备并切换平台。仅准备停在提交前。私密发布会实际上传一条作品，并自动核验。')+note('仅本次选择生效，结束后恢复暂停。出现结果不明，请查看 10 的回执，切勿重复发布。')+tick('仅本次小红书私密测试允许使用示例身高与兴趣','sample29')+note('未勾选时，小红书须有已核实的人物信息。'),btn('本机试运行','arm29:local')+btn('1 号机仅准备','arm29:prep')+btn('1 号机仅自己可见','arm29:private','accent'))
}
const stageNames=['任务','平台','业务与选图','文案','分镜','素材匹配','自动检查','合成与验片','预检与执行','发布回执'];
const stateNames={ready:'待创建',idle:'尚未开始',current:'等待处理',hold:'受阻',active:'进行中',done:'已通过',fault:'需处理'};
const status28=()=>t?.dispatch29?.run?t?.receipts?.find(x=>x.run_id===t.dispatch29.run):t?.receipts?.[0];
const issue28=()=>flowView.failedStep||flowView.states.indexOf('hold')+1;
function cause28(){
 let n=issue28(),a=t?.auto||{},r=status28();
 if(!n)return '';
 if(n>=9&&t?.dispatch29?.error)return t.dispatch29.error;
 if(n===10)return r?.error||r?.note||'没有可验证的作品详情，请先查证，禁止重发';
 if(n===9&&t?.preflight?.blockers?.length)return [...new Set(t.preflight.blockers.map(v=>/小红书图片使用示例资料|示例身份/.test(v)?'小红书人物资料未核实，示例只限内部使用':v))].join('、');
 return t?.result_error||a.failure?.message||a.error||t?.reason||a.retry_history?.at(-1)?.message||t?.state||'请检查本步输入'
}
function draw(){
 const receipt=status28(),status=t?.state||'等待选择路线',a=t?.auto,manual=stageIndex[status];
 const manualHold=!!t&&!a&&(/退回|暂停|异常|失败|转人工|缺底图|缺辅助|已作废/.test(status)||manual==null);
 flowView=window.HIDFlow21.view(t,t?.package?9:stepNo[stage()],manualHold);
 const layout=window.HIDFlow22.production(t);flowTopology=layout.nodes;flowEdges=layout.edges;
 const fault=issue28(),route=layout.route;
 const scope=route==='xhs'?'小红书图文':route==='bgo'?'抖音 BGO':route==='ktv'?'商务 KTV':'选择生产路线';
 const hint=t?.dispatch29?.cleanup&& !['未切换平台','已复核平台暂停、全局模式及 1 号机控制状态'].includes(t.dispatch29.cleanup)?'设备恢复需复核 · '+t.dispatch29.cleanup:fault?cause28():flowView.progress!==100&&t?.dispatch29?.active&&t.auto?.status==='completed'?t.dispatch29.message:receipt?receiptLabel(receipt):a?.status==='completed'||a?.status==='awaiting_review'?'本机成品已生成，尚未发布':a?.message||t?.state||'选择顶部路线，创建一条本机生产任务';
 const label=fault?num(fault)+'　'+stageNames[fault-1]+' · 需处理':flowView.progress===100?'10　已核验私密作品':!t?'准备开始':num(flowView.current)+'　'+stageNames[flowView.current-1];
 const ico=['M4 4h16v16H4z M8 9h8M8 13h5','M3 6h18v12H3z M9 21h6M12 18v3','M4 6h6v5H4z M14 13h6v5h-6z M10 8h7v5','M4 19l1-5L16 3l5 5-11 11-6 1Z M13 6l5 5','M3 5h18v14H3z M10 5v14M15 5v14','M3 5h18v14H3z M4 16l5-5 4 4 3-3 5 5','M12 3l8 3v6q0 6-8 9-8-3-8-9V6z M8 12l3 3 5-6','M3 5h18v14H3z M10 9l5 3-5 3Z','M7 2h10v20H7z M10 18h4','M3 4h18v16H3z M7 12l4 4 6-7'];
 const node=n=>{
  const st=n.selected?flowView.states[n.stage-1]:'idle',state=n.selected?stateNames[st]:(t?'未选路线':'可查看');
  return '<button type="button" class="wflow-node f28node '+st+(n.selected?'':' off28')+'" style="--col:'+n.stage+';--row:'+n.y+'%" data-wf="'+n.action+'" data-flow-id="'+n.id+'" data-stage="'+n.stage+'" data-state="'+st+'" '+(n.stage===flowView.current&&n.selected?'aria-current="step"':'')+' aria-label="'+esc(num(n.stage)+' '+n.name+' '+state)+'"><span>'+glyph(ico[n.stage-1])+num(n.stage)+'</span><b>'+esc(n.name)+'</b></button>'
 };
 const modules='<nav class="wmodulebar bar28" aria-label="辅助工具"><div class="wmodulerow">'+btn('任务队列','queue')+btn('素材管理','hub:asset')+btn('音效库','audio')+btn('人物资料','people')+btn('AI 设置与记录','hub:ai')+btn('发布历史','hub:history')+btn('更多工具','hub:more')+btn('刷新','refresh')+'</div></nav>';
 board.className='board28'+(lowSat?' low-sat':'');
 board.innerHTML='<header class="wbar wtop22"><div class="wbrand"><i class="wlogo">HID</i><div><b>霖哥内容工厂</b><span>F30　·　生产流水线</span></div></div><nav class="wtopchips launch25" aria-label="选择路线创建任务">'+btn('小红书','quick:xhs',route==='xhs'?'chosen28':'')+btn('抖音 BGO','quick:bgo',route==='bgo'?'chosen28':'')+btn('商务 KTV','quick:ktv',route==='ktv'?'chosen28':'')+'</nav><div class="wheadstatus"><b>'+esc(t?.copy?.title||'暂无任务')+'</b><span>'+esc(scope)+'</span></div>'+btn(modeLabel29(),'mode29',armed29?'armed29':'mode29')+btn(lowSat?'背景：低饱和':'背景：标准','background','wbgmode')+btn('返回中控','exit','wexit')+'</header>'+
 '<div class="wstage stage28"><div class="wviewport"><div class="wflow flow28" data-route="'+route+'"><div class="phases28"><b>01 – 03　路线</b><b>04 – 06　内容与素材</b><b>07 – 08　制作</b><b>09 – 10　发布与核验</b></div>'+flowTopology.map(node).join('')+'<svg id="wwires" aria-hidden="true"></svg></div></div></div>'+
 '<section class="wrunconsole '+(fault?'blocked':flowView.active?'active':'complete')+'"><div><b>'+esc(label)+'</b><small>'+esc(hint)+'</small></div><div><strong>'+flowView.progress+'%</strong>'+btn(fault?'查看原因':'查看当前步骤','focus28',fault?'alert28':'')+'</div></section>'+modules+
 '<footer class="wfoot"><div><span>绿线流动 · 运行中</span><span>绿线常亮 · 已通过</span><span>红线 · 受阻或返工</span><span>灰线 · 未开始或未选</span></div><div><small>'+(armed29?'下一条使用 1 号机 · '+esc(armed29.names.douyin||'')+' / '+esc(armed29.names.xhs||''):'本机生成与平台发布分开记录')+'</small></div></footer>';
 fit()
}
function fit(){
 if(!board?.isConnected||!board.clientWidth)return;
 board.style.height=innerHeight+'px';
 const svg=$('#wwires');if(!svg||!flowView||!flowTopology)return;
 const r=svg.getBoundingClientRect();if(!r.width)return;
 const nodes=Object.fromEntries(flowTopology.map(n=>[n.id,n]));
 const pos=(n,x,y)=>{const b=board.querySelector('[data-flow-id="'+n.id+'"]').getBoundingClientRect();return [Math.round(b.left-r.left+b.width*x),Math.round(b.top-r.top+b.height*y)]};
 const colors={done:'#41e0aa',live:'#58f7c3',idle:'#50667d',fault:'#ff6075'};
 let h='<defs>'+Object.entries(colors).map(([k,c])=>'<marker id="arr28'+k+'" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4.5" markerHeight="4.5" orient="auto"><path d="M0 0L9 5L0 10Z" style="fill:'+c+';stroke:none"/></marker>').join('')+'</defs>';
 const wire=(d,kind,desc='')=>'<path d="'+d+'" class="wire w28 '+kind+'" data-link="'+desc+'" style="stroke:'+colors[kind]+'" marker-end="url(#arr28'+kind+')"/>';
 const why=cause28();
 const branch=/标记|绿幕|人物/.test(why)?'assetReaction':/音效|声音/.test(why)?'assetAudio':/底图|原图|主图/.test(why)?'assetBase':'';
 const targetNode=flowTopology.find(n=>n.id===branch);
 for(const [a,b] of flowEdges){
  const from=nodes[a],to=nodes[b];if(!from||!to)continue;
  const s=from.selected&&to.selected?flowView.states[to.stage-1]:'idle';
  if(s==='fault'&&targetNode&&(from.stage===6&&from.id!==branch||to.stage===6&&to.id!==branch)){
   h+=wire('M'+pos(from,1,.5)+' L'+pos(to,0,.5),'idle',a+'-'+b);continue
  }
  const kind=s==='done'?'done':s==='hold'||s==='fault'?'fault':s==='active'?'live':'idle';
  const [x,y]=pos(from,1,.5),[u,v]=pos(to,0,.5),mid=(x+u)/2;
  const d='M'+x+' '+y+' C'+mid+' '+y+' '+mid+' '+v+' '+(u-1)+' '+v;
  if(kind==='live')h+='<path class="wire w28 base28" d="'+d+'"/>';
  h+=wire(d,kind,a+'-'+b)
 }
 const src=flowView.failedStep,back=window.HIDFlow22.faultTarget(t,src);
 if(src&&back&&back<=src){
  const find=i=>i===6&&targetNode?targetNode:flowTopology.filter(n=>n.selected&&n.stage===i).sort((a,b)=>b.y-a.y)[0];
  const a=find(src),b=find(back);
  if(a&&b){
   const side=b.stage===6&&b.y<60;
   const [x,y]=pos(a,.68,1),[u,v]=side?pos(b,1,.68):pos(b,.32,1);
   const floor=Math.min(r.height-23,Math.max(y,v,r.height*.79)+Math.min(55,r.height*.095));
   const lane=u+Math.max(10,Math.round(r.width*.012));
   const start=a.stage===6&&a.y<60?'M'+pos(a,0,.7)+' H'+(pos(a,0,.7)[0]-12):'M'+x+' '+y;
   h+=wire(start+' V'+floor+(side?' H'+lane+' V'+v+' H'+(u+1):' H'+u+' V'+(v+2)),'fault','return28');
   h+='<text x="'+((x+u)/2)+'" y="'+(floor+16)+'" class="label28" text-anchor="middle">'+(flowView.active?'返工 ':'检查 ')+num(back)+'</text>'
  }
 }
 svg.innerHTML=h;
}
function nodeSummary(n){
 const name=steps[n-1]?.[0]||'节点',a=t?.auto,frame=t?.result?.meta?.frame_check,audioCheck=frame?.audio_check;
 const ai=n===4?(a?.ai?.status==='ready'?'已调用 · '+(a.ai.models?.copy||a.ai.model||'真实模型')+(a.ai.cached?.copy?' · 幂等复用':''):'本地兜底 · '+(a?.ai?.message||'未调用')):n===5?(a?.ai?.degraded?.storyboard?'本地兜底 · '+a.ai.degraded.storyboard:a?.storyboard_review?(a.storyboard_review.external_model?'已调用并复核 · '+(a.ai.models?.storyboard||''):'本地规则'):a?.ai?.status==='ready'?'已调用':'本地兜底'):n===7?(a?.quality?.ai_review?'本地规则 + AI 结构化复核 · '+(a?.ai?.models?.quality||''):'本地机器规则'+(a?.ai?.degraded?.quality?' · AI 已降级':'')):'不适用';
 let summary=({1:'三选一创建任务；队列已归入此节点',2:t?ps[t.platform]:'待选择平台',3:t?(t.platform==='xhs'?'独立图文，抖音板块已切断':t.board):'待抖音业务分叉',4:t?.copy?.parts?.join(' / ')||'尚无文案',5:t?.timeline?.map(x=>x.at+'s '+x.text).join('；')||'尚无分镜',6:t?(t.layers.length+' 个画面图层 · '+(t.sound_effects?.length||0)+' 条独立音效'):'尚未匹配',7:a?.quality?.decision||t?.qc?.reason||'尚未质检',8:frame?frame.decoded_frames+'/'+frame.expected_frames+' 帧 · 音频 '+(audioCheck?.metrics?.rms_db??'—')+' dB':'尚未渲染',9:'1 号机只读预检 · 总闸 '+(state.platform_gate?.active_platform||'paused'),10:t?.dispatch29?.error||status28()?.supplement?.note||status28()?.note||t?.auto_receipt?.note||'没有平台发布成功回执'})[n]||'';
 const failure=t?.auto?.error||t?.reason||'';
 const body='<section class="wnode-summary"><dl><dt>任务名</dt><dd>'+esc(t?.copy?.title||'尚未创建')+'</dd><dt>状态</dt><dd>'+esc(t?.state||'待创建')+'</dd><dt>有没有调 AI</dt><dd>'+esc(ai)+'</dd><dt>结果摘要</dt><dd>'+esc(summary)+'</dd></dl>'+(failure?'<p class="wfailure">失败原因：'+esc(failure)+'</p>':'')+'</section>';
 modal(num(n)+'　'+name,body,(!t?btn('新建任务','new','accent'):'')+(a&&['failed','blocked'].includes(a.status)?btn('重新自动跑','auto_retry','accent'):'')+(t?btn('完整日志 / 二级页','nodefull:'+n):'')+btn('关闭','close','accent'),'drawer')
}
function openNode(n){
 if(!t)return inspect28('start');
 if(n===2)return branch('platform');if(n===3)return branch('board');
 if(n===10)return feedback();
 if(t.auto?.enabled){const node=flowTopology.find(el=>el.stage===n&&el.selected);return node?inspect28(node.id):focus28()}
 const index=stepNo.indexOf(n);return index>=0?step(index):autoDetails()
}
let soundFilter={page:0,q:'',pool:''};
const poolNames={approved:'可自动匹配',review:'暂不匹配',blocked:'已排除'};
async function audioLibrary(){
 const x=await api('audio?'+new URLSearchParams(soundFilter));
 soundFilter.page=x.page;
 const rows=x.items.map(z=>'<button type="button" class="wrow" data-wf="audio_item:'+z.sha+'"><b>'+esc(z.name)+'</b><small>'+esc(z.emotion||'情绪待定')+' · '+esc(z.event||z.sound_type||'类型待定')+' · '+esc(z.duration||0)+' 秒</small><em>'+esc(poolNames[z.pool_status]||z.pool_status)+'</em></button>').join('');
 const archives=x.archives.map(z=>'<article class="warchive"><b>'+esc(z.name)+'</b><small>'+(z.size/1024/1024).toFixed(1)+' MB · '+esc(z.note)+' · 音频条目 '+z.audio_entries+'</small></article>').join('');
 const nav=btn('上一页','soundprev','',!x.page)+btn('下一页','soundnext','',(x.page+1)*24>=x.filtered);
 modal('06　独立音效库 · '+x.files+' 条',note((x.scope?.batch?'抖音商用授权 · 本机 YAMNet 实听 · '+x.scope.batch:x.source))+
 '<div class="waudio-count"><span>可匹配 '+x.counts.approved+'</span><span>暂缓 '+x.counts.review+'</span><span>已排除 '+x.counts.blocked+'</span></div>'+
 group(field('文件名、声音事件或情绪','soundQuery',soundFilter.q),sel('匹配状态','soundPool',soundFilter.pool,[['','全部'],...Object.entries(poolNames)]))+
 btn('筛选','soundfind','accent')+note('共 '+x.filtered+' 条 · 第 '+(x.page+1)+' / '+Math.max(1,Math.ceil(x.filtered/24))+' 页')+nav+(rows||note('暂无符合条件的音效'))+
 note(x.rule)+(archives?'<details><summary>来源压缩包</summary>'+archives+'</details>':''),btn('复查本批文件','audio_scan')+btn('关闭','close'),'drawer')
}
async function audioItem(sha){
 const z=(await api('audio?sha='+encodeURIComponent(sha))).items[0];if(!z)throw Error('音效已变化，请重新扫描');
 modal('06　音效详情',title(z.name)+(z.stale?note('源文件已变化'):'<audio controls preload="none" style="width:100%" src="'+esc(base+'audio/play/'+sha)+'"></audio>')+
 '<dl class="waudio-meta"><dt>状态</dt><dd>'+esc(poolNames[z.pool_status])+'</dd><dt>情绪 / 类型</dt><dd>'+esc((z.emotion||'待定')+' / '+(z.sound_type||'待定'))+'</dd><dt>时长 / 音量</dt><dd>'+esc(z.duration)+' 秒 / '+esc(z.rms_db)+' dB</dd><dt>声音事件 / 分数</dt><dd>'+esc(z.event||'未实听')+' · '+esc(z.confidence||0)+'</dd><dt>疑似人声 / 音乐</dt><dd>'+esc([z.has_voice,z.has_music].map(i=>i==null?'未知':i?'是':'否').join(' / '))+'</dd></dl>'+
 note(z.proof||'无批次依据')+note(z.batch?'情绪由声音事件和文件名映射。分数仅代表声音事件。':'旧版文字标签')+note((z.notes||[]).join('\n'))+sel('授权状态','rights',z.rights,['待核对','仅内部','已核对']),btn('保存授权','audio_rights:'+z.sha)+(z.batch?'':btn('AI 结构化复核','audio_ai:'+z.sha,'accent'))+btn('返回音效库','audio'),'drawer')
}
async function audioAI(sha){
 const x=await api('audio?sha='+encodeURIComponent(sha)),item=x.items.find(v=>v.sha===sha);if(!item)throw Error('音效已变化');
 const status=await withTimeout(window.HIDAgentModel.status(),12000,'模型状态检查');if(status.state!=='ready')throw Error(status.message||'真实模型未就绪');
 const result=await withTimeout(window.HIDAgentModel.tagAudio(item),95000,'音效AI结构化复核');
 await api('audio/tag',{sha,report:result.value,model:result.model});return audioItem(sha)
}
function startConfig(){
 modal('开始 · 真实功能入口',title('从主画布选择平台')+'<div class="wstartchoices">'+btn('抖音：选择 BGO / 商务 KTV','douyin:routes','accent')+btn('小红书：独立图文','xhs:route')+'</div>'+title('辅助配置 · 第二页')+'<div class="wstartgrid">'+
 '<article><b>任务队列</b><p>查看当前任务、历史任务和失败队列。</p>'+btn('打开任务队列','queue')+'</article>'+
 '<article><b>状态落盘</b><p>查看真实步骤、阶段、尝试次数和排除组合。</p>'+btn('查看持久状态','checkpoint')+'</article>'+
 '<article><b>断点续跑</b><p>读取当前任务检查点；不会重复已完成步骤。</p>'+btn('查看续跑状态','checkpoint')+'</article></div>'+note('主画布只保留生产链路。三选一自动验收只到本机，不操作手机。'),btn('高级手动分步（旧稿兼容）','manual_start')+btn('返回主画布','close','accent'))
}
function douyinRoutes(){
 modal('抖音 · 第二页选择业务',note('这里只选择抖音业务板块，不再显示独立“平台选择”节点。BGO 与商务 KTV 使用各自底图目录和话术；选择会新建任务，不改写已有任务。')+'<div class="wroutes wroutes-two">'+routeCard('dy','BGO')+routeCard('dy','商务KTV')+'</div>'+note('BGO：酒吧底图＋我／姐妹情景话术。商务 KTV：包房底图＋队长／女孩独立话术。选择后自动生产，仅做本机验收。'),btn('返回主画布','close','accent'))
}
function xhsRoute(){
 modal('小红书 · 独立图文路线',note('单张照片匹配人物与背景，正文 50–70 字，另附五个话题。添加身高和兴趣两条原生标记。未核实的人物信息仅作测试示例。')+'<div class="wroutes wroutes-one">'+routeCard('xhs','')+'</div>'+note('选择后使用独立文案、独立目录图片和人物标记；发布回传不代表公开发布成功。'),btn('返回主画布','close','accent'))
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
 if(k==='help')return modal('F29 · 使用说明',title('三选一，自动生产')+note('默认仅本机。点击模式可为下一条选择 1 号机仅准备或私密发布，点击顶部路线后生效。')+note('顶部选择小红书、抖音 BGO 或商务 KTV。文案、分镜、素材、机器质检和渲染会依次运行，点击节点查看证据。')+title('声音与画面')+note('抖音按剧本分配单人或双人，拟人及旁白用本机配音。底图和绿幕静音，只用一个授权音效。小红书只生成单图。本机模型检查实际成片。')+title('本机与平台进度')+note('本机完成到 80%，09 展示只读预检，10 仅在平台回执核验成功后完成。当前不发送手机指令。'),btn('知道了','close','accent'))
}
const receiptNames={local_checked:'本机验收，未发布',queued:'排队中',submitted:'等待执行回执',simulated:'试运行完成，未发布',prepared:'已准备，未提交',verified:'作品已核验',unknown:'结果不明，请勿重发',review:'待人工核对',failed:'执行失败',cancelled:'已取消',skipped:'已跳过'};
function receiptLabel(x){return x.supplement?.note||receiptNames[x.state]||'待核实 · '+x.state}
function passInfo(){
 if(!t)return start();
 if(t.auto?.enabled){const node=flowTopology.find(el=>el.stage===n&&el.selected);return node?inspect28(node.id):focus28()}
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
function evidence(){
 const av=t.result?.meta?.frame_check?.perception,check=t.preflight,ai=t.auto?.ai||{},phone=state.phone_preflight;
 const text=Object.entries({copy:'文案',storyboard:'分镜',quality:'质检'}).map(([k,n])=>n+'　'+(ai.status==='ready'&&!ai.degraded?.[k]&&ai.models?.[k]?ai.models[k]+(ai.cached?.[k]?' · 缓存':''):'本地规则')).join('\n');
 let html=title('三项 AI 分工')+note(text);
 if(av){
  const scenes=av.vision.candidates||[...new Set(av.vision.frames.map(f=>f.matches[0].label))];
  html+=title('成片视听检查')+note('CLIP · '+av.vision.frames.length+' 帧 · 可能场景 '+scenes.join('、'))+
   note(av.audio_applicable?'YAMNet · '+av.audio.map(a=>(a.role||'前景')+' '+a.top[0].label+' / '+a.rms_db+' dB').join('　'):'小红书单图，无音轨')+
   (av.warnings.length?note(av.warnings.join('\n')):'')+note(av.scope)
 }
 if(check)html+=title('09　只读预检 · '+check.checked_at.slice(5,19).replace('T',' '))+note(check.policy)+note(check.blockers.join('\n')||'本机检查通过');
 if(phone)html+=note('当前 1 号机 '+(phone.phone?'在线':'无心跳')+' · 控制板 '+(phone.board?'在线':'无心跳')+' · '+(phone.ops==='manual'?'全局转人工':phone.ops));
 return html
}
function script26(){
 const z=t?.script;
 if(!z)return t?.platform==='xhs'?title('图片标记')+note((t.tags||[]).join('  /  '))+note(t.example?'示例资料，限本机预览':'预览图含标记，交接用干净底图。手机端逐条核对文字和圆点。'):'';
 return title(z.form+(z.uncertain?' · 待确认':'')+' · '+z.seconds+' 秒')+
 note(z.actors.join(' / ')+'　'+z.entry+'　'+z.style)+note(z.reason)+
 (t.timeline||[]).map((v,i)=>note(v.at+'s　'+v.role+'　'+v.text+'　'+z.expressions[i]+' / '+z.actions[i])).join('')+
 note((z.speech==='反应'?'纯反应，无人声':z.speech+' · 本机配音')+'　'+z.cue_at+'s 主体音效 · 无 BGM')
}
function stageBtn(){
 return t.package?btn('查看待确认稿','package','accent'):t.state==='内部已完成'&&!t.result_error&&(t.script||t.platform==='xhs')?btn('交接预检','stage26','accent'):''
}
function stageDialog(){
 modal('09　交接预检',title(t.copy.title)+note('只生成待确认稿，不下发、不上传。使用授权、人物和成品指纹会重新核对。')+
 note('本机验收时记录　'+(t.preflight?.blockers?.join('、')||'待实时核对'))+
 group(sel('目标设备','target26',0,[[0,'请选择'],...(state.devices||[]).filter(n=>[1,2].includes(n)).map(n=>[n,n+' 号机'])]),sel('允许的后续操作','mode26','prep',[['prep','仅准备'],['private','私密提交，仍需单独确认']]))+
 note('已交接版本只读，待确认稿内须再次核对版本、账号和设备。小红书坐标为预览参考，标记由手机应用放置。'),
 btn('返回','inspect:review')+btn('转为待确认稿','stage26go','accent'))
}
function autoDetails(){
 if(!t?.auto)return startConfig();
 const a=t.auto,report=a.quality||{};
 const chain=Array.from({length:9},(_,i)=>{
  const n=i+2,s=flowView.states[n-1],done=s==='done',label=n===7?'自动质检':n===9?'手机预检':steps[n-1][0];
  const detail=done?'已完成':s==='fault'?(t.result_error||a.error||'已受阻'):n===9&&t.preflight?'只读 · 未下发':n===10?'未收到平台回执':s==='active'?'执行中':'待处理';
  return '<article class="wautoevent '+(done?'done':n===flowView.current?'now':'')+'"><b>'+num(n)+'　'+esc(label)+'</b><span>'+esc(detail)+'</span></article>'
 }).join('');
 const coverage=t.result?.meta?.frame_check?.green_coverage||[];
 modal('自动整链 · '+t.copy.title,'<div class="wsplit"><section>'+(t.result_error?note(t.result_error):t.result?showMedia(true):'<div class="wautoposter"><b>'+esc(a.progress||0)+'%</b><span>'+esc(a.message||'等待调度')+'</span></div>')+script26()+note(t.result?.path||'成品尚未生成')+(coverage.length?note(coverage.map(x=>(x.label||'绿幕')+'：'+x.from+'–'+x.to+' 秒，'+(x.covers_last_frame?'覆盖末帧':'未覆盖末帧')+(x.pad_mode==='freeze'?'，末帧冻结补齐':'')).join('\n')):'')+(t.result?.meta?.frame_check?.audio_check?note('音频本地质检：'+t.result.meta.frame_check.audio_check.metrics.rms_db+' dB · '+t.result.meta.frame_check.audio_check.segments.length+' 个分时前景段'):'')+(t.sound_effects?.length?note('独立音效：'+t.sound_effects.map(x=>x.label+'／'+x.name).join('；')):note(t.platform==='xhs'?'独立图文，禁止音轨':'未使用独立音效，保留分时原声'))+evidence()+stageBtn()+(t.result?btn('查看回执','feedback','accent'):'')+'</section><section>'+title((t.platform==='xhs'?'小红书独立图文':t.board)+' · 第 '+(a.attempt||1)+' 次执行')+note(t.receipts?.length?receiptLabel(t.receipts[0]):t.preflight?a.message:'历史或进行中任务，发布状态以平台回执为准')+(a.ai?.status==='ready'?'':note(a.ai?.message||'使用本地规则'))+(a.ai?.degraded?.storyboard?note('05 分镜降级：'+a.ai.degraded.storyboard):'')+(a.ai?.degraded?.quality?note('07 复核降级：'+a.ai.degraded.quality):'')+(a.error?note('最近异常：'+a.error):'')+chain+title('机器质量门 · 不等人工')+(report.issues?issueList(report.issues):note('尚未进入机器质量门。'))+note((t.match_notes||[]).join('\n'))+'</section></div>'+title('最近任务记录')+t.log.slice(0,18).map(x=>note(x.ts.slice(5,19).replace('T',' ')+'　'+(ops[x.action]||x.action)+'　'+x.info)).join(''),((t.result_error||['blocked','failed'].includes(a.status))?btn('重新自动生成','auto_retry','accent'):'')+btn('AI 台账','ai:runs')+btn('AI 设置','ai:config')+btn('关闭','close'),true)
}
async function withTimeout(promise,ms,label){
 let timer;try{return await Promise.race([promise,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error(label+'超时，已自动降级')),ms)})])}finally{clearTimeout(timer)}
}
async function createAuto(platform,board,fromTop=false){
 if(armed29&&!fromTop)throw Error('已选择真机模式，请使用顶部路线按钮，或切回本机模式');
 const once=armed29;armed29=null;
 if(once){draw();if(Date.now()>once.deadline)throw Error('单次执行方式已过期，请重新选择')}
 token=crypto.randomUUID?.()||String(Date.now())+Math.random().toString().slice(3);
 const target=platform==='xhs'?'小红书':board;
 if(!dlg.open)modal('自动生产 · '+target,title('正在准备文案、分镜与素材')+note(once?'本次使用 1 号机 · '+(once.mode==='private'?'仅自己可见发布':'仅准备'):'运行期间自动检查成片与 1 号机状态。本次仅在本机生成，不下发手机。'),'');
 const payload={op:'create',auto:true,platform,qty:1,token};if(platform==='dy')payload.board=board;
 const err=$('.werror');if(err)err.textContent='正在自动写文案并执行 AI 复核，无需中途确认…';
 try{
  const ctx=await withTimeout(api('context?'+new URLSearchParams({platform,board:board||''})),12000,'读取场景');
  payload.base_sha=ctx.base_sha;
  const seed={context:{scene:ctx.scene,foreground:ctx.foreground,variation:ctx.variation},client_id:token,board:platform==='xhs'?'BGO':board,platform,length:5.5,split:2.3,copy:{},layers:[],tags:[]};
  const generated=await withTimeout(window.HIDAgentModel.generateAll(seed,null,async(input,external)=>agentApi(external?'model-shadow':'shadow',{base_sha:ctx.base_sha,board:seed.board,platform,length:5.5,split:2.3,...input})),240000,'AI文案与复核');
  if(!generated.result.storyboard?.approved){generated.degraded.storyboard='固定时间线重建';generated.degraded.quality='改用本地质量规则'}
  payload.candidate=generated.result.copy.copy;
  const modelIssues=(generated.result.quality?.issues||[]).filter(x=>x.source==='model');
  payload.ai_bundle={};
  if(!generated.degraded.storyboard)payload.ai_bundle.storyboard=generated.result.storyboard;
  if(!generated.degraded.quality)payload.ai_bundle.quality={issues:modelIssues};
  payload.ai={status:'ready',model:generated.model,models:generated.models,degraded:generated.degraded,
              runs:generated.runs,cached:generated.cached,
              message:'04 文案已由真实模型生成；05／07 按各自结果继续或明确降级，详情见 AI 台账'};
 }catch(error){window.HIDAgentModel?.cancel?.();payload.ai={status:'local_fallback',message:(error.message||String(error)).slice(0,240)}}
 const r=once?await api('dispatch29',{...payload,ticket:once.ticket,mode:once.mode}):await action(payload);if(dlg.open)dlg.close();await refresh(r.id);followAuto()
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
  if(!pending29()){clearInterval(autoPoll);return}
  autoBusy=true;
  try{await refresh(t.id);if(!pending29())clearInterval(autoPoll)}catch(e){clearInterval(autoPoll);fault(e)}finally{autoBusy=false}
 },1200)
}

function hub28(k){
 const options={
  asset:['素材管理',['按分类查看','inventory'],['文件与标签','warehouse'],['质量分级','quality']],
  ai:['AI 设置与记录',['模型与分工','ai:config'],['任务调用记录','ai:runs'],['文案建议','advice:copy'],['分镜建议','advice:storyboard']],
  history:['发布历史',['真机回执','qa27'],['全部稿件记录','records']],
  more:['更多工具',['旧稿样品库','stories'],['内容复核','wb'],['手动任务','manual_start'],['旧版工作台','old'],['使用说明','help']]
 }[k];
 const [heading,...items]=options;
 return modal(heading,'<div class="opts28">'+items.map(([name,key])=>btn(name+'　↗',key)).join('')+'</div>'+note(k==='history'?'本稿记录请点图中的 10。真机验收单列私密发布和补核验。':k==='more'?'仅在处理历史任务时使用旧版工作台。':'请选择需要查看的项目。'),btn('关闭','close'))
}
function focus28(){
 const step=issue28()||flowView.current;
 const list=flowTopology.filter(n=>n.stage===step&&n.selected);
 const sub=/标记/.test(cause28())?'assetReaction':/音效/.test(cause28())?'assetAudio':'';
 return inspect28((list.find(n=>n.id===sub)||list[0]||flowTopology[0]).id)
}
function inspect28(id){
 const n=flowTopology.find(v=>v.id===id);if(!n)return;
 const i=n.stage,route=flowView.route,x=route==='xhs',current=t&&n.selected;
 const head=num(i)+'　'+n.name;
 const lane={douyin:'抖音支持 BGO 和商务 KTV，输出视频。',xhs:'小红书使用单张照片、双标记和图文配文。',bgo:'抖音 BGO 使用酒吧、排练等场景素材。',ktv:'商务 KTV 使用包房场景和独立话术。',photo:'先确定参考照片，再按人物和背景生成配文。'};
 if(!current&&id!=='start')return modal(head,note(lane[id]||'创建任务后，这里会显示本步骤的真实输入和结果。')+note(t?'当前任务未选这条路线。切换路线请从顶部新建任务，原稿会保留。':'请在顶部选择小红书、抖音 BGO 或商务 KTV。'),btn('返回流水线','close'));
 const a=t?.auto||{},r=status28(),s=flowView.states[i-1],isFault=issue28()===i,pre=t?.preflight||{},frame=t?.result?.meta?.frame_check||{},body=t?.copy||{},layers=t?.layers||[],q=a.quality||{},tags=t?.tags||[],ai=a.ai||{},timeline=t?.timeline||[],dev=pre.device||{},blockers=pre.blockers||[];
 const row=(k,val)=>'<div><dt>'+esc(k)+'</dt><dd>'+esc(val==null||val===''?'暂无数据':val)+'</dd></div>';
 const aiInfo=k=>a.roles?.[k]?.used==='本地备用'?'本地备用 · '+a.roles[k].reason:ai.degraded?.[k]?'本地处理 · '+ai.degraded[k]:ai.status==='ready'&&ai.models?.[k]?ai.models[k]+(ai.cached?.[k]?' · 复用':''):ai.status==='ready'&&k==='copy'?ai.model||'模型已返回':'本地规则'+(ai.message?' · '+ai.message:'');
 const name=route==='xhs'?'小红书图文':route==='ktv'?'抖音 · 商务 KTV':'抖音 · BGO';
 const history=r?.supplement?.note||r?.error||r?.note||t?.auto_receipt?.note;
 const lines=list=>list.filter(Boolean).join('\n');
 let info='',bottom='',extra='',stageState=stateNames[s];
 if(i===1){
   info=row('输入',t?name:'从顶部选择一个生产路线')+row('当前稿件',body.title)+row('任务编号',t?.id)+row('创建时间',t?.created?.replace('T',' ').slice(0,19))+row('任务进度',t?.state||'等待创建')+row('生产尝试',a.attempt?a.attempt+' / '+a.max_attempts:'未进入自动制作');
   bottom=btn('任务队列','queue')+(t?.auto?btn('任务详情','auto:detail'):'')
 }else if(i===2){
   info=row('输入',name)+row('平台',x?'小红书':'抖音')+row('输出类型',x?'静态图文 · JPG':'竖屏视频 · MP4')+row('目标设备',t.device? t.device+' 号机':'未交接')+row('说明',lane[id]);
 }else if(i===3){
   info=row('输入',name)+row('匹配规则',lane[id])+row(x?'参考图指纹':'业务目录',x?a.context_sha?.slice(0,16):t.folder||t.board)+row('最终底图',layers[0]?.name||'等待 06 匹配')+(x?row('配文依据',t.caption_basis||'尚未确定')+row('原图一致性',!layers.length?'未选图':a.scene_aligned?'与参考图一致':t.caption_sha===layers[0]?.sha?'已按实际选图重新配文':'需核对场景'):'');
   if(x&&layers.length)extra='<div class="wmedia">'+play(layers[0])+'</div>'
 }else if(i===4){
   info=row('输入',name)+row('生成方式',x&&t.caption_basis?t.caption_basis:t.copy_origin?lines([t.copy_origin.kind+' · 第 '+t.copy_origin.rev+' 稿',t.copy_origin.reason]):aiInfo('copy'))+row('标题',body.title)+row('正文',body.body||body.parts?.join('\n'))+(x?row('正文长度',Array.from((body.body||'').trim()).length+' 字，话题另计'):row('剧本形式',t.script?.form||body.dialogue));
   if(!x&&body.story30){
     const z=body.story30;
     info+=row('剧本',z.id+' · '+z.genre+' · '+z.tone)+row('情绪变化',z.emotion)+row('建议话题',(z.topics||[]).map(k=>'#'+k).join(' '));
   }
   bottom=btn('文案建议','advice:copy')
 }else if(i===5){
   if(x)info=row('图片',layers[0]?.name||'等待素材匹配')+row('标题',body.title)+row('配文',body.body)+row('话题',(t.hashtags||[]).map(z=>'#'+z).join(' '))+row('输出','单图配文。双标记由 06 准备，手机端添加。');
   else info=row('输入',body.title)+row('分镜方式',aiInfo('storyboard'))+row('成片时长',t.length?t.length+' 秒'+(t.script?.voice?' · 按配音实测 '+t.script.voice.join(' / ')+' 秒':''):'待规划')+(t.shots?.length>1?t.shots.map((v,j)=>row('画面 '+(j+1)+' · '+v.at+' s',v.view+' · '+v.cast.join(' / ')+' · '+v.seconds+' 秒')).join(''):'')+timeline.map((v,j)=>row((t.shots?.length>1?'台词 ':'镜头 ')+(j+1)+' · '+v.at+' s',lines([[v.role,v.text].filter(Boolean).join('　'),v.visual_need||v.need,v.audio_need,v.seconds+' 秒']))).join('');
   if(!x&&body.story30&&t.script)info+=row('角色',body.story30.source+' · '+t.script.actors.join(' / ')+' · '+t.script.entry)+row('声音',t.script.speech==='反应'?'无角色配音 · 独立反应音':'按台词逐句配音 · 绿幕静音')+row('音效跟随',t.script.actors[body.story30.fx_actor]);
   if(!x)bottom=btn('分镜建议','advice:storyboard')
 }else if(i===6){
   const group=id==='assetBase'?layers.slice(0,1):id==='assetAudio'?(t.sound_effects||[]):layers.slice(1);
   if(x&&id==='assetReaction'){
    info=row('输入',layers[0]?.name)+row('人物依据',t.example?'示例属性，仅用于内部预览':t.person?'已关联资料，发布前重新校验':'无关联记录')+row('标记一',tags[0])+row('标记二',tags[1])+row('规则','身高 165–175，兴趣无标点。使用小红书原生标记。');
    bottom=btn('人物资料','people');
   }else{
    info=row('输入',x?'小红书照片库':id==='assetAudio'?'剧情与节奏':id==='assetReaction'?t.script?.form||body.action:t.board);
    info+=group.length?group.map((g,j)=>row('文件 '+(j+1),lines([g.name,[g.scope,g.cast_source,g.label,g.rights].filter(Boolean).join(' · '),g.seconds?g.at+' 秒起，使用 '+g.seconds+' 秒':'',g.sha?.slice(0,16)]))).join(''):row('匹配结果','无对应素材');
    if(id==='assetAudio')bottom=btn('查看音效库','audio');
    else bottom=btn('素材管理','hub:asset');
    if(group[0]&&id==='assetBase')extra='<div class="wmedia">'+play(group[0])+'</div>'
   }
 }else if(i===7){
   info=row('输入',layers.length+' 个画面素材'+(x?'，'+tags.length+' 条标记':'，'+(t.sound_effects||[]).length+' 个音效'))+row('检查方式',aiInfo('quality'))+row('检查结果',t.qc?.approved?(q.issues?.length?'允许继续，有提示项':'检查通过'):q.decision||'尚未通过')+row('检查依据',t.qc?.reason);
   info+=(q.issues||[]).map(v=>row(v.severity==='block'?'阻断':'提示',v.message||v.code)).join('');
   bottom=btn('质量分级','quality')
 }else if(i===8){
   info=row('输入',x?'图片与标记位置':timeline.length+' 镜头，'+layers.length+' 层画面')+row('输出文件',t.result?.path)+row('校验指纹',t.result?.sha?.slice(0,16))+row('画面检查',!t.result?'尚未输出':frame.hard_faults?.length?frame.hard_faults.join('、'):frame.perception?'已执行本机视觉检查':'历史稿无检查记录');
   if(!x)info+=row('视频',frame.decoded_frames?frame.decoded_frames+' 帧 · 黑帧 '+frame.black_frames:'无逐帧数据')+row('音轨检查',frame.audio_check?.metrics?.decoded_seconds?frame.audio_check.metrics.decoded_seconds+' 秒 · 峰值 '+frame.audio_check.metrics.peak_db+' dB':'无音轨报告');
   if(t.result&&!t.result_error)extra=x?'<div class="wmedia">'+play({kind:'图片'},true)+'</div>':showMedia(true);
   if(x)info+=row('标记方式',t.result?.meta?.native_clean?'交接原图，手机添加标记':'本机预览，正式交接将输出干净底图')
 }else if(i===9){
   info=row('输入',body.title)+row('记录时间',pre.checked_at?.replace('T',' ').slice(0,19)||'无预检记录')+row('设备快照',dev.id?dev.id+' 号机 '+(dev.phone?'在线':'离线')+'，控制板'+(dev.board?'在线':'离线')+'，平台 '+({wechat:'微信',xhs:'小红书',douyin:'抖音',paused:'暂停'}[dev.platform]||'未知'):'未执行预检')+row('执行方式',t.package?(modes[t.mode]||t.mode):'本机试运行，未提交')+row('输出',t.package?'已交接待确认稿':r?receiptLabel(r):'尚未交接');
   if(t.dispatch29){
     const d=t.dispatch29;
     info=row('输入',body.title)+row('本次执行','1 号机 · '+d.author+' · '+modes[d.mode])+row('本稿状态',d.error||d.message)+row('冻结版本',d.version)+row('手机任务',d.job)+row('收尾',d.cleanup||'尚未结束')+(d.example?row('人物资料','示例标记，仅本次私密测试'):'')
   }else if(blockers.length&&!isFault)info+=row('预检时发现',blockers.join('\n'));
   bottom=t.dispatch29?btn('本稿回执','inspect:publish'):(!t.package&&t.result&&!t.result_error&&['completed','awaiting_review'].includes(a.status)?btn('重新只读预检','reinspect'):'')+stageBtn()+btn('发布回执','inspect:publish')
   if(t.dispatch29?.phase==='stopped'&&!t.dispatch29.active&&!t.dispatch29.attempted&&t.dispatch29.mode==='private'&&t.package){
     if(t.dispatch29.example)extra+=tick('仅本次继续使用示例标记','retrySample29');
     bottom+=btn('继续本稿私密发布','retry29','accent')
   }
 }else if(i===10){
   const confirmed35=flowView.progress===100&&Number.isInteger(r?.supplement?.verification_id||r?.verification_id);
   stageState=confirmed35?(r?.supplement?'私密发布已补核验':'私密发布已核验'):t.dispatch29?.error?'未核实，禁止重发':r?'已有执行记录，未核实':'未收到平台回执';
   info=row('输入',body.title)+row('交接编号',t.package?.id||'未交接')+row('本机结果',t.auto_receipt?'已验收，仅本机':'无本机回执')+row('平台结果',confirmed35?stageState:t.dispatch29?.error||r?.note||'尚无已核实的私密发布回执')+(r?.supplement?'':row('最近说明',history||'本稿没有实际提交记录'))+row('回执编号',confirmed35?(r?.supplement?.verification_id||r?.verification_id):'—');
   const proofId=r?.supplement?.verification_id||r?.verification_id;
   if(Number.isInteger(proofId)&&flowView.progress===100){
     const href=new URL('/api/admin/u2/verify/'+proofId+'/proof',base).href;
     extra='<a class="proof28" target="_blank" rel="noopener" href="'+href+'"><img src="'+href+'" style="max-height:320px;width:auto" alt="本稿私密作品核验凭证"></a>'
   }
   if(t.dispatch29)info+=row('执行编号',t.dispatch29.run)+row('设备恢复',t.dispatch29.cleanup||'尚未结束');
   if(t.receipts?.length>1)extra+='<details><summary>本稿其他回执</summary>'+t.receipts.filter(v=>v.run_id!==r?.run_id).map(v=>note((v.run_at||'')+'　'+receiptLabel(v))).join('')+'</details>';
   bottom=btn('刷新本稿','receipt')+btn('真机回执','qa27')+btn('全部发布记录','records')
   if(t.dispatch29?.attempted&&!t.dispatch29.active&&!t.dispatch29.proof&&r?.state==='unknown'&&!r?.supplement)bottom+=btn('仅回读本稿，禁止重发','recheck29','accent')
 }
 if(!a.enabled&&t&&!t.package&&i>=4&&i<=9)bottom=btn('进入分步编辑','step:'+stepNo.indexOf(i))+bottom;
 const target=window.HIDFlow22.faultTarget(t,i);
 let warning='';
 if(isFault){
  const next=i===10?'仅查看当前作品和回执，禁止重复提交。':i===9?'请先处理预检条件，不会自动提交。':(target?'建议检查 '+num(target)+' '+stageNames[target-1]+'。':'')+(a.status==='retrying'?'后台已从 02 重新校验。':a.status==='failed'?'已停止。重试会从 02 重新校验。':'');
  warning='<aside class="failure28" role="alert"><b>'+esc(cause28())+'</b><p>'+esc(next)+'</p></aside>';
  if(a.status==='failed'&&i<9)bottom+=btn('重新本机生产','auto_retry','accent')
 }
 const html=warning+'<dl class="facts28">'+row('本步状态',stageState)+info+'</dl>'+extra;
 modal(head,html,bottom+btn('关闭','close'));selectedDialog=id
}
function feedback(){return inspect28('publish')}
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
 if(pending29()&&!autoBusy)followAuto();
 if(t)try{sessionStorage.setItem('hid.flow.last',t.id)}catch{}
 draw();
 if(autoBusy&&dlg.open&&selectedDialog&&!unsaved&&flowTopology.some(n=>n.id===selectedDialog))inspect28(selectedDialog);
 const issue=issue28(),stamp=[t?.id,issue,t?.auto?.attempt].join('/');
 if(issue&&t&&autoBusy&&!dlg.open&&!faultDlg.open&&lastNotice!==stamp&&['failed','blocked','completed'].includes(t.auto?.status)){
   lastNotice=stamp;focus28()
 }
}
function modal(h,body,foot='',wide=false){
 selectedDialog='';
 unsaved=false;const drawer=wide==='drawer',wasModal=dlg.matches(':modal');
 if(dlg.open&&wasModal===drawer)dlg.close();
 dlg.className=drawer?'drawer':wide?'big':'';
 host.classList.toggle('drawer-open',drawer);
 dlg.innerHTML='<header><b>'+esc(h)+'</b><small>'+esc(t?ps[t.platform]+' / '+(t.platform==='xhs'?'独立图文':t.board)+'　'+(t.dispatch29?(flowView.progress===100?'私密已核验':t.dispatch29.active?t.dispatch29.message:t.dispatch29.error?'执行停止':receiptLabel(status28()||{})):t.state):'')+'</small>'+btn('×','close')+'</header><main>'+body+'</main><footer><span role="status" class="werror"></span>'+foot+'</footer>';
 if(!dlg.open){if(drawer)dlg.show();else dlg.showModal()}dlg.querySelector('main').scrollTop=0
}
function routeCard(platform,board){
 const xhs=platform==='xhs',scope=(xhs?'BGO':board)+'/'+ps[platform];
 const bases=state.counts.filter(x=>x.scope===scope&&x.role==='底图').reduce((a,x)=>a+x.n,0);
 const greens=state.counts.filter(x=>x.role==='绿幕').reduce((a,x)=>a+x.n,0);
 const name=xhs?'小红书 · 独立图文':board==='BGO'?'抖音 · BGO 酒吧':'抖音 · 商务 KTV 包房';
 const chain=xhs?'独立文案 → 单图匹配 → 标记 → 内部成图 → 本机回传':'内容判型 → 角色与入场 → 分镜配音 → 成片预检';
 const stock=xhs?bases+' 张独立目录图片':bases+' 个底图 · '+greens+' 个四情绪绿幕';
 return '<button type="button" class="wroute '+(xhs?'xhs':board==='BGO'?'bgo':'ktv')+'" data-wf="auto:'+platform+':'+(xhs?'':board)+'"><span>'+(xhs?'03':board==='BGO'?'01':'02')+'</span><b>'+esc(name)+'</b><p>'+esc(chain)+'</p><small>'+esc(stock)+'</small><em>自动生产到本机验收 →</em></button>'
}
function start(){
 token=crypto.randomUUID?.()||String(Date.now())+Math.random().toString().slice(3);
 modal('01　开始 · 三选一',title('只选业务，前段一次自动跑通')+'<div class="wroutes">'+routeCard('dy','BGO')+routeCard('dy','商务KTV')+routeCard('xhs','')+'</div>'+note('同一次开始自动写文案、生成时间线、轮换素材、机器质检、补帧渲染、失败重试和本地回传；状态逐步落盘，重启续跑。存疑只标记续传，硬伤自动换素材或文案。')+'<div class="wsafety">前段不设中途人工节点。仅做本机验收和手机只读预检。AI 未就绪时明确标记并用本地合格文案兜底。</div>',btn('高级手动分步（旧稿兼容）','manual_start')+btn('取消','close','accent'))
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
 $('#wfolder').textContent=mapping+' → 我／姐妹双角色话术 → 对应底图＋左右双绿幕 → 按情绪分时配音效\n锁定目录　'+(state.folders?.[scope]||state.base)+'　'+count+' 个底图'+(count?'':'，当前仅可备文案');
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
 const tools=btn('关联已核实人物','profile')+field('第二标记兴趣，必填无标点','hobby',t.tags[1]?.split(' ')[1]||'')+(!t.example?tick('已确认兴趣及使用范围','hobby_ok'):'');
 return title('小红书图上标记')+note(t.tags.join('　')+'　'+(t.example?'测试示例':'已核对')+' · 正文 '+t.copy.body.length+' 字')+note((t.hashtags||[]).map(x=>'#'+x).join(' '))+tools+sel('点图移动','pin',0,[[0,'身高 165–175'],[1,'兴趣']])+t.coords.map(([x,y],i)=>group(field('横向 %','x'+i,Math.round(x*100),'number'),field('纵向 %','y'+i,Math.round(y*100),'number'))).join('')+group(btn('随机示例 / 重读已核实资料','shuffle'),btn('保存标记','tag'))+note('真实标记从故事工坊关联的已核实人物读取。未关联时只预览示例。当前手机支持一个标记。')
}

function step(k){
 if(!t)return start();
 if(t.auto?.enabled){const node=flowTopology.find(el=>el.stage===n&&el.selected);return node?inspect28(node.id):focus28()}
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
 if(['handoff','stage26'].includes(v.op))feedback();else if(next===-1)dlg.close();else step(next??stage())
}
async function run(k,v,w){
 if(k==='reinspect'){
  const id=t.id,pre=await api('inspect-device/'+id);
  if(t.id!==id||pre.result_sha!==t.result?.sha)throw Error('本稿已变动，请刷新后再预检');
  t.preflight=pre;draw();return inspect28('review')
 }
 if(k==='hub')return hub28(v);
 if(k==='focus28')return focus28();
 if(k==='inspect'){if(v==='publish'&&t?.package)await refresh(t.id);return inspect28(v)}
 if(k==='qa27'){
  const data=await api('qa27'),rows=Object.entries(data.results||{}),url=new URL('/api/admin/u2/verify/',base);
  const items=rows.map(([key,r])=>{
   const f=data.files[key],ok=r.rid&&r.actual==='private'&&(r.check==='verified'||r.state==='verified');
   const summary=ok?(r.check?'补核验通过 · 原核验 #'+r.previous+' 超时':'首次核验通过'):'待核对，禁止重复提交';
   return '<article class="proof28">'+title((key==='xhs'?'小红书':'抖音')+' · '+f.title)+note(summary)+(ok?'<a href="'+url.href+r.rid+'/proof" rel="noopener" target="_blank"><img loading="lazy" src="'+url.href+r.rid+'/proof" alt="核验图 '+r.rid+'"><span>仅自己可见 · 回执 #'+r.rid+' ↗</span></a>':'')+note(f.tags.join('　')||'6 秒有声测试视频')+'</article>'
  }).join('');
  return modal('真机回执 · 独立验收',note('单独核对 1 号机的私密测试作品。下方记录不计入其他稿件进度。')+(items?'<div class="proofgrid28">'+items+'</div>':note('暂无真机验收记录')),btn('关闭','close'))
 }
 if(k==='close'){dlg.close();return}
 if(k==='closefault'){faultDlg?.close();return}
 if(k==='refresh'){faultDlg?.close();dlg.close();return refresh(t?.id)}
 if(k==='exit'){const target=document.querySelector('.mode-btn[data-group="monitor"]');if(target)target.click();else switchView(false);return}
 if(k==='background'){
  lowSat=!lowSat;try{localStorage.setItem('hid.flow.saturation',lowSat?'low':'standard')}catch{}
  board.classList.toggle('low-sat',lowSat);const b=board.querySelector('[data-wf="background"]');if(b)b.textContent=lowSat?'背景：低饱和':'背景：标准';return
 }
 if(k==='old'||k==='package'){if(k==='package'&&!t?.package)return start();switchView(false);if(k==='package'){await old('refresh');await old('choose:'+t.package.id)}return}
 if(k==='start'&&v==='config')return startConfig();
 if(k==='douyin'&&v==='routes')return douyinRoutes();
 if(k==='xhs'&&v==='route')return xhsRoute();
 if(k==='checkpoint')return checkpoint();
 if(k==='node')return nodeSummary(+v);
 if(k==='nodefull')return openNode(+v);
 if(k==='soundfind'){soundFilter={page:0,pool:val('soundPool'),q:val('soundQuery')};return audioLibrary()}
 if(k==='soundprev'||k==='soundnext'){soundFilter.page+=k==='soundnext'?1:-1;return audioLibrary()}
 if(k==='audio')return audioLibrary();
 if(k==='audio_item')return audioItem(v);
 if(k==='audio_scan'){await api('audio/scan',{});return audioLibrary()}
 if(k==='audio_ai')return audioAI(v);
 if(k==='audio_rights'){await api('audio/rights',{sha:v,rights:val('rights')});return audioItem(v)}
 if(k==='stories'){if(dlg.open)dlg.close();return old('flowSamples')}
 if(k==='new')return start();
 if(k==='manual_start')return manualStart();
 if(k==='recheck29'){
   const data=await api('recheck29',{id:t.id});dlg.close();await refresh(data.id);followAuto();return
 }
 if(k==='retry29'){
   const data=await api('retry29',{id:t.id,ack:'本稿未点击，继续仅自己可见',sample:!!dlg.querySelector('[name=retrySample29]')?.checked});
   dlg.close();await refresh(data.id);followAuto();return
 }
 if(k==='mode29')return config29();
 if(k==='arm29'){
   armed29=null;
   if(v!=='local'){
     const sample=dlg.querySelector('[name=sample29]').checked;
     const r=await api('arm29',{mode:v,device:1,sample,ack:'临时接管1号机并恢复暂停'});
     armed29={...r,mode:v,deadline:Date.now()+r.ttl*1000}
   }
   dlg.close();draw();return
 }
 if(k==='quick')return createAuto(v==='xhs'?'xhs':'dy',v==='bgo'?'BGO':v==='ktv'?'商务KTV':'',true);
 if(k==='auto'){if(v==='detail')return autoDetails();return createAuto(v,w)}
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
 if(k==='records'){if(dlg.open)dlg.close();return old('tool:records:all')}
 if(k==='people'){if(dlg.open)dlg.close();return old('people')}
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
 modal('关联本图已核实人物',note('先在故事工坊的「人物资料」核对身高、兴趣、艺名、城市和授权，允许用途需注明小红书。保存后会重置本稿样片和质检。')+sel('人物代号','person',info.current,[['','解除关联，回到内部示例'],...info.options])+'<input type="hidden" name="previous" value="'+esc(info.current)+'">'+tick('已核实本次绑定或解除的对象','confirm'),btn('返回','step:3')+btn('确认变更','bind','accent'));return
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
 if(k==='stage26')return stageDialog()
 if(k==='stage26go'){
  const data=values();if(!Number(data.target26))throw Error('请选择目标手机');
  return commit({op:'stage26',device:Number(data.target26),mode:data.mode26,confirm:true})
 }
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
 if(unsaved&&['hub','focus28','inspect','quick','feedback','step','prev','next','find','inspect','close','exit','warehouse','add','basepick','match','reject','manual','new','queue','shuffle','advice','quality','reviewitem'].includes(cmd)&&!confirm('还有未保存的修改，确定离开？'))return;
 lock=true;const err=$('.werror');if(err)err.textContent='处理中…';host.setAttribute('aria-busy','true');
 try{await run(...op.split(':'));if(err?.isConnected&&err.textContent==='处理中…')err.textContent=''}
 catch(e){fault(e)}finally{lock=false;host.removeAttribute('aria-busy')}
}
window.HIDFlow={
 attach(el,dispatch){
 root=el;old=dispatch;if(!window.HIDFlow21||!window.HIDFlow22?.production)throw Error('F22 真实状态或分支拓扑模块未加载');
 host=document.createElement('div');host.id='w17';host.innerHTML='<section id="wboard"></section><dialog id="wmodal"></dialog><dialog id="wfault"></dialog>';root.prepend(host);
 dlg=$('#wmodal');faultDlg=$('#wfault');board=$('#wboard');
 root.querySelector('.lf-top').insertAdjacentHTML('afterbegin',btn('← 返回生产流程','home','primary'));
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
 dlg.addEventListener('input',e=>{const n=e.target.name;if(n==='term'||n==='status')queueList();else if(['board','platform'].includes(n)&&$('#wfolder'))path();else if(document.activeElement===e.target&&!['pin','role','q','board','platform','email','otp','model','soundPool','soundQuery'].includes(n))unsaved=true});
 dlg.addEventListener('change',e=>{if(e.target.name==='role')hit('find');if(['board','platform'].includes(e.target.name)&&$('#wfolder'))path()});
 dlg.addEventListener('close',()=>{unsaved=false;host.classList.remove('drawer-open')});
 window.addEventListener('resize',fit);
 const observer=new ResizeObserver(fit);observer.observe(root);observer.observe(root.parentElement);
 document.fonts?.ready.then(fit);switchView(true)
 },leave(){if(dlg?.open)dlg.close();if(faultDlg?.open)faultDlg.close();clearInterval(poll);clearInterval(autoPoll)},fit};
})();
