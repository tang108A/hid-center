(()=>{
'use strict';
const host=location.protocol+'//'+location.hostname,main=host+':8788',feature='factory_stories_f6';
let api=main+'/factory-v6';
async function resolveApi(){
 const r=await fetch(main+'/api/health',{credentials:'include',cache:'no-store',signal:AbortSignal.timeout(5000)});
 if(!r.ok)throw Error('无法核对扩展状态');
 const info=await r.json();
 if(![feature,'factory_unified_f7','studio_f8','profiles_f9'].every(v=>info.features?.includes(v)))throw Error('请先启动 F9 统一扩展');
}
const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[x]);
const btn=(t,id,cl='',off=false)=>'<button type="button" class="'+cl+'" data-act="'+id+'" '+(off?'disabled':'')+'>'+esc(t)+'</button>';
const option=(id,title,v)=>'<option value="'+esc(id)+'" '+(id==v?'selected':'')+'>'+esc(title)+'</option>';
const select=(t,k,v,ls)=>'<label>'+t+'<select name="'+k+'">'+ls.map(a=>Array.isArray(a)?option(...a,v):option(a,a,v)).join('')+'</select></label>';
const field=(t,k,v='',type='text',more='')=>'<label>'+t+(type==='area'?'<textarea rows="2" name="'+k+'" '+more+'>'+esc(v)+'</textarea>':'<input type="'+type+'" name="'+k+'" value="'+esc(v??'')+'" '+more+'>')+'</label>';
const check=(t,k,v)=>'<label class="sf-check"><input type="checkbox" name="'+k+'" '+(v?'checked':'')+'>'+esc(t)+'</label>';
const row=(...a)=>'<div class="sf-row">'+a.join('')+'</div>',heading=t=>'<h3>'+esc(t)+'</h3>';
const tip=t=>'<p class="sf-note">'+esc(t)+'</p>';
const kindName={gif:'动图',image:'图片',video:'视频',audio:'音频'};
const name=x=>x.rel.split('\\').pop(),size=x=>x.w?x.w+' × '+x.h+(x.duration?'　'+x.duration+' 秒':''):'待检查';
let handoff,el,db,plan={line:'BGO',scene:'舞台灯光',count:10},batch,cut={},sample,page='plan',focus,filter='',group=2,locked=false,touched=false;
const q=s=>el.querySelector(s),file=x=>db.items.find(f=>f.id===x),src=x=>api+'/asset/'+x.id;
const still=()=>plan.line==='小红书';
async function request(path,data){
 const r=await fetch(api+path,{cache:'no-store',credentials:'include',signal:AbortSignal.timeout(path==='/render'||path==='/scan'?135000:15000),...(data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})});
 const v=await r.json();if(!r.ok)throw Error(r.status===422?'请检查必填项、字数、时长或音量范围':v.detail||'请求失败');return v
}
const has=x=>x.kind!=='hold',rights=x=>x.tags.rights||'待核对';

// The workshop and the primary pipeline share the catalog and immutable samples.
const cfg=()=>db.studio,clipOf=x=>cfg().clips[x?.sha]||{}, templates=()=>cfg().templates, rules=()=>cfg().stories;
const shape=t=>templates().find(v=>v.name===t.recipe);
const activeRule=t=>t.enabled&&shape(t)?.enabled&&cfg().decisions[t.story_id]?.status!=='淘汰';
const unique=arr=>Array.from(new Set(arr));
const sideBtn=(a,v,sub,on)=>'<button type="button" class="sf-item '+(on?'on':'')+'" data-act="'+esc(a)+'"><b>'+esc(v)+'</b><small>'+esc(sub)+'</small></button>';
const groupButtons=(...a)=>'<div class="sf-pills">'+a.join('')+'</div>';
const selectMany=(title,k,v,ls)=>'<label>'+esc(title)+'<select multiple size="4" name="'+k+'">'+ls.map(x=>'<option '+((v||[]).includes(x)?'selected':'')+'>'+esc(x)+'</option>').join('')+'</select></label>';
const stateOf=x=>cfg().reviews[x.id]?.status||(x.test?'验收留样':x.legacy?'待迁移':'待审');
let boardTab='pool',picked='',channel='',reviewFilter='',amount=10,offset=0,personId='',query='',historyFilter='',historyTerm='';
function filteredStories(){
 const s=cfg(),q=query.toLowerCase();
 const grade=t=>{
  const samples=db.samples.filter(x=>x.idea.key===t.story_id),recent=samples.some(x=>(Date.now()-Date.parse(x.created))<s.policy.days*864e5);
  return (s.decisions[t.story_id]?.status==='保留'?10:0)+(activeRule(t)?60:0)+(shape(t)?.best_scenes.includes(plan.scene)?2:0)-Number(recent)*15+Math.max(0,...samples.map(x=>s.reviews[x.id]?.score||0))
 };
 return rules().filter(t=>(!channel||channel===t.line)&&(!reviewFilter||reviewFilter===(s.decisions[t.story_id]?.status||'待审'))&&(!q||[t.title,t.setup,t.recipe,t.topic,t.story_id].join('').toLowerCase().includes(q))).sort((x,y)=>grade(y)-grade(x))
}
function pickBoard(){
 const all=filteredStories();if(offset>=all.length)offset=0;
 const list=all.slice(offset,offset+amount);
 if(!list.some(x=>x.story_id===picked))picked=list[0]?.story_id||'';
 return {all,list,t:list.find(x=>x.story_id===picked)}
}
function poolLeft(){
 const b=pickBoard();
 return heading('故事初筛')+row(select('业务线','boardLine',channel,[['','全部'],'BGO','商K']),select('进度','boardState',reviewFilter,[['','全部'],'待审','保留','淘汰']))+
 row(field('搜索事件 / 配方','boardQuery',query,'search'),select('每批','boardSize',amount,[10,20]))+row(btn('‹','prev','',!offset),tip((b.list.length?offset+1:0)+'–'+(offset+b.list.length)+' / '+b.all.length),btn('›','after','',offset+amount>=b.all.length))+
 '<div class="sf-list">'+b.list.map(t=>sideBtn('item:'+t.story_id,t.setup,t.line+' · '+t.recipe+' · '+(cfg().decisions[t.story_id]?.status||'待审'),t.story_id===picked)).join('')+'</div>'
}
function poolPanels(){
 const left=poolLeft(),t=pickBoard().t;
 if(!t)return [left,tip('此筛选条件下暂无故事'),tip('可切换业务线或清除筛选。')];
 const f=shape(t),dec=cfg().decisions[t.story_id]||{},seen=db.samples.filter(x=>x.idea.key===t.story_id);
 const center='<div class="sf-card"><small>'+esc(t.line+'  /  '+t.topic+'  ·  '+t.recipe)+'</small><h2>'+esc(t.setup)+'</h2><h3>'+esc(t.turn.replaceAll('{actor}',t.roles[0].split('（')[0]))+'</h3></div>'+
 heading('可用角色和动作')+tip(t.roles.join('、')+'　·　'+t.actions.join('、'))+(t.partners.length?tip('第二角色　'+t.partners.join('、')+'　·　'+t.partner_actions.join('、')):'')+
 heading('结构与差异要求')+tip(f?.structure||'')+tip(f?.required_difference||'')+tip('避免　'+(f?.avoid||'未设置'))+
 heading('近期样品 · '+seen.length)+tip('近 '+cfg().policy.days+' 天内用过的故事排在后面，优先展示保留和高分故事。')+
 seen.map(x=>sideBtn('showcase:'+x.id,x.edit.title,stateOf(x)+' · '+(cfg().reviews[x.id]?.score||0)+' 分 · '+x.created.slice(0,10)+(x.metrics?.updated?'　播放 '+(x.metrics.views??'—')+' · 访问 '+(x.metrics.visits??'—')+' · 加微 '+(x.metrics.contacts??'—'):''),false)).join('');
 const right=heading('记录筛选结果')+tip('当前　'+(dec.status||'待审'))+field('保留或淘汰原因','reason',dec.reason,'area','maxlength="180"')+
 groupButtons(btn('保留','vote:保留'),btn('淘汰','vote:淘汰'),btn('重置待审','vote:待审'))+
 heading('进入制作')+tip('选用后会匹配业务线、底图和有效角色。请看过反应素材再选择实际动作，核对后生成三句字幕。')+
 btn('用这个选题制作 →','useStory','major',!activeRule(t))+btn('编辑故事规则','editRule')+(!activeRule(t)?tip('故事或模板停用，或该选题已淘汰。'):'')+
 heading('筛选规则')+row(field('组合冷却天数','days',cfg().policy.days,'number','min="0" max="90"'),field('每日建议上限','limit',cfg().policy.limit,'number','min="1" max="100"'))+btn('保存规则','policy')+tip('上限只用于提示，选题不会自动合成或发布。');
 return [left,center,right]
}
function tplPanels(){
 let list=templates(),v=list.find(x=>x.id===picked)||{name:'',enabled:true};
 const matched=rules().filter(x=>x.recipe===v.name);
 return [btn('＋ 新建结构模板','newEntry','major')+'<div class="sf-list">'+list.map(t=>sideBtn('item:'+t.id,t.name,(t.enabled?'启用':'停用')+' · '+rules().filter(x=>x.recipe===t.name).length+' 个故事',picked===t.id)).join('')+'</div>',
 heading(v.name||'新模板')+tip(v.structure||'先写结构，再添加对应的故事。')+heading('关联故事 · '+matched.length)+matched.map(t=>sideBtn('editRule:'+t.story_id,t.setup,t.line+' · '+t.topic,false)).join('')+btn('＋ 为模板添加故事','addRule','',!v.id),
 heading('结构模板 · 服务端保存')+field('模板名称','name',v.name,'text',v.id?'readonly':'maxlength="20"')+field('故事节奏','structure',v.structure,'area','maxlength="160"')+
 selectMany('适合场景 · Ctrl 多选','best_scenes',v.best_scenes,db.scenes)+field('每条必须不同的部分','required_difference',v.required_difference)+field('避用做法','avoid',v.avoid)+check('启用此模板','enabled',v.enabled)+btn('保存模板','saveT','major')+tip('停用保留旧样品和历史。新配方绑定故事后即可使用。')]
}
let nextRecipe='',ruleLine='BGO';
function rulePanels(){
 const v=rules().find(x=>x.story_id===picked)||{line:ruleLine,recipe:nextRecipe,enabled:true},b=db.story_rules[v.line];
 return [btn('＋ 新建故事','newEntry','major')+'<div class="sf-list">'+rules().map(t=>sideBtn('item:'+t.story_id,t.title,t.line+' · '+t.recipe+(t.enabled?'':' · 停用'),picked===t.story_id)).join('')+'</div>',
 heading('场景、事件与转折')+tip('选题是故事方向，字幕是一条故事的不同说法。修改规则不影响已有成片。')+
 '<div class="sf-card">'+heading(v.setup||'谁遇到了什么事')+tip(v.turn||'角色怎样回应')+'</div>'+heading('配方参考')+tip(shape(v)?.structure||'请先选择模板')+
 tip('角色占位符使用 {actor}。每行不超过 16 个字。角色与动作可按 Ctrl 多选，同组内任意搭配须成立。')+tip('保存后会立即更新其他页面重新打开时可用的故事。'),
 heading('故事规则')+row(select('业务线','line',v.line,v.story_id?[v.line]:['BGO','商K']),select('配方','recipe',v.recipe,templates().map(t=>t.name)))+
 field('标题','title',v.title)+field('话题','topic',v.topic)+field('事件 · 第一行','setup',v.setup,'text','maxlength="16"')+field('反应 · 第二行','turn',v.turn)+
 row(selectMany('主要角色','roles',v.roles,b.roles),selectMany('主要动作','actions',v.actions,db.actions))+
 row(selectMany('可选第二角色','partners',v.partners,b.roles),selectMany('第二动作','partner_actions',v.partner_actions,db.actions))+
 row(field('情绪','mood',v.mood),field('节奏','rhythm',v.rhythm))+check('启用故事','enabled',v.enabled)+btn('保存故事','saveS','major')]
}
const personFor=x=>cfg().people[cfg().bindings[x?.sha]?.person],verifiedFor=x=>{
 const b=cfg().bindings[x?.sha],p=personFor(x);return p?.state==='已核实'&&b?.verified&&p.rev===b.revision
};
function personPanels(){
 const v=cfg().people[personId]||{state:'待核对'},a=file(plan.asset),b=cfg().bindings[a?.sha],linked=personFor(a);
 return [btn('＋ 建立资料','newEntry','major')+tip('使用内部代号。不要填写证件号、联系方式或密钥。')+'<div class="sf-list">'+Object.values(cfg().people).map(p=>sideBtn('person:'+p.id,p.name,p.state+' · '+Object.values(cfg().bindings).filter(b=>b.person===p.id).length+' 张',personId===p.id)).join('')+'</div>',
 heading('当前原图')+(a?.kind==='image'?'<div class="sf-stage sf-id">'+media(a)+'</div>'+tip(name(a)+'　·　'+rights(a))+heading('已关联　'+(linked?.name||'无'))+tip(verifiedFor(a)?'已核对本图和当前资料版本':'本图关联待核对。资料变更后需重新核对。')+
 check('已确认本人、本图和用途一致','verified',false)+groupButtons(btn('关联当前资料','bind','major',!v.id||v.state==='停用'),btn('解除关联','unbind','',!b?.person),btn('回到单图制作','usePerson')):tip('先进入小红书选一张原图。')),
 heading('人物资料')+field('兴趣（小红书第二标记，不带标点）','hobby',v.hobby||'','text','maxlength="8"')+field('内部代号','name',v.name)+row(field('艺名','alias',v.alias,'text','maxlength="8"'),field('身高（厘米）','height',v.height,'text','maxlength="3"'))+
 row(select('城市话题','city',v.city,[['','未核对'],'深圳','广州']),select('资料状态','state',v.state,['示例','待核对','已核实','停用']))+
 field('核实及授权凭证编号','proof',v.proof)+field('许可用途','scope',v.scope)+btn('保存资料','saveP','major')+
 tip('先保存再关联。示例和待核对资料仅供内部制作，图片权利需在素材台账另行核实。')]
}
function panels(){
 const p=({pool:poolPanels,templates:tplPanels,rules:rulePanels,people:personPanels})[boardTab]();
 return '<aside>'+p[0]+'</aside><section class="sf-desk">'+p[1]+'</section><article>'+p[2]+'</article>'
}
function openBoard(tab,key){
 page='board';boardTab=tab;picked=key??(tab==='templates'?templates()[0]?.id:tab==='rules'?rules()[0]?.story_id:'')??'';
 if(tab==='people')personId=personFor(file(plan.asset))?.id||Object.keys(cfg().people)[0]||'';
}
function multi(k){return Array.from(q('article [name="'+k+'"]').selectedOptions,x=>x.value)}
function jumpXhs(){
 const id=plan.line==='小红书'?plan.asset:null;
 plan={line:'小红书',count:10,scene:''};choose(id||pickables().find(x=>x.group===4)?.id||pickables()[0]?.id);page='plan'
}
function linkedPlan(a,yes){
 const v=personFor(a);
 Object.assign(plan,{person:yes&&v?v.id:'',person_revision:yes&&v?v.rev:0,alias:yes&&v?v.alias:'',height:yes&&v?v.height:'',city:yes&&v?v.city:'',approved:false,label:''})
}
const newPost=(route,data)=>request('/studio/'+route,data);
async function deskAction(op,id){
 const v=values();
 if(op==='board')openBoard(id);
 else if(op==='xhs')jumpXhs();
 else if(op==='item')picked=id;
 else if(op==='person')personId=id;
 else if(op==='prev'||op==='after')offset+=(op==='prev'?-1:1)*amount;
 else if(op==='newEntry'){picked='';personId='';nextRecipe=''}
 else if(op==='editRule'||op==='addRule'){
  nextRecipe=templates().find(t=>t.id===picked)?.name||'';
  openBoard('rules',op==='addRule'?'':id||picked)
 }else if(op==='showcase'){sample=db.samples.find(x=>x.id===id);page='history'}
 else if(op==='saveT'){
  const t=templates().find(t=>t.id===picked);
  const result=await newPost('template',{...v,id:t?.id||'',rev:t?.rev||0,best_scenes:multi('best_scenes')});picked=result.id;await load()
 }else if(op==='saveS'){
  const t=rules().find(t=>t.story_id===picked);
  for(const k of ['roles','actions','partners','partner_actions'])v[k]=multi(k);
  const result=await newPost('story',{...v,story_id:t?.story_id||'',rev:t?.rev||0});picked=result.story_id;await load()
 }else if(op==='saveP'){
  const p=cfg().people[personId];
  const result=await newPost('person',{...v,id:p?.id||'',rev:p?.rev||0});personId=result.id;await load();linkedPlan(file(plan.asset),false)
 }else if(op==='bind'||op==='unbind'){
  const a=file(plan.asset),previous=cfg().bindings[a.sha]?.person||'';
  if(previous&&previous!==personId&&op==='bind'&&!confirm('确认更换当前图片关联的资料？'))return;
  await newPost('bind/'+a.id,{person:op==='unbind'?'':personId,previous,verified:op==='bind'&&q('[name=verified]').checked});
  await load();linkedPlan(a,op==='bind');batch=null;cut={}
 }else if(op==='usePerson'){linkedPlan(file(plan.asset),true);page='plan'}
 else if(op==='vote'){await newPost('judge/selection/'+picked,{status:id,reason:v.reason});await load()}
 else if(op==='policy'){await newPost('policy',{days:v.days,limit:v.limit});await load()}
 else if(op==='useStory'){
  const t=rules().find(x=>x.story_id===picked);
  plan={line:t.line,count:10};const assets=pickables();
  const ranked=x=>{
   const used=db.samples.filter(z=>z.sources['主体'].sha===x.sha&&z.idea.key===t.story_id).length;
   return (shape(t).best_scenes.includes(x.tags.scene)?4:0)+(t.line==='BGO'&&/上台|台上|舞台|动作/.test(t.setup+t.title)&&x.tags.scene==='舞台灯光'?14:0)+(rights(x)==='已核对'?1:0)-used*3
  };
  const a=assets.sort((x,y)=>ranked(y)-ranked(x))[0];
  choose(a?.id);Object.assign(plan,{story_id:t.story_id,recipe:t.recipe,reaction_role:t.roles[0]});
  const rec=reactions().find(x=>t.actions.includes(clipOf(x).action));
  if(rec)Object.assign(plan,{reaction:rec.id,reaction_action:clipOf(rec).action});
  else {
   const w2=reactions().find(x=>t.actions.includes(hints(x)));
   if(w2)Object.assign(plan,{reaction:w2.id,green:!!db.samples.find(z=>z.imported&&(z.sources['反应']?.sha===w2.sha&&z.edit.green||z.sources['反应2']?.sha===w2.sha&&z.edit.green2))})
  }
  page='plan'
 }
 touched=false;paint(['saveS','saveT','saveP','bind','unbind','policy','vote'].includes(op)?'已保存到本机中控。':'')
}

function validLine(x){
 const t=clipOf(x);return t.usage!=='停用'&&(still()||!['BGO','商K'].includes(t.usage)||t.usage===plan.line)
}
function hist(){
 return db.samples.filter(x=>(!historyFilter||[x.plan.line,stateOf(x),x.imported?'W2':'',x.metrics?.updated?'有复盘':''].includes(historyFilter))&&[x.edit.title,x.idea.key,x.imported,x.metrics?.note].join(' ').toLowerCase().includes(historyTerm.toLowerCase()))
}
function hints(x){
 const seen=db.samples.find(v=>v.imported&&['反应','反应2'].some(k=>v.sources[k]?.sha===x.sha));
 if(!seen)return '';
 return seen.edit[seen.sources['反应']?.sha===x.sha?'reaction_action':'reaction2_action']||''
}
function reactions(){
 const score=x=>(clipOf(x).action?30:hints(x)?12:0)+(x.audio?4:0)+(x.tags.scene===plan.scene?2:0)+(rights(x)==='已核对'?5:0);
 return db.items.filter(x=>[1,3].includes(x.group)&&['video','gif'].includes(x.kind)&&validLine(x)).sort((a,b)=>score(b)-score(a))
}
function flow(){
 let src=rules().filter(t=>activeRule(t)&&t.line===plan.line&&(!plan.story_id||plan.story_id===t.story_id));
 const combos=k=>unique(src.flatMap(t=>t[k]));
 const clamp=(k,allowed)=>{if(!allowed.includes(plan[k]))plan[k]='';return allowed};
 const recipes=clamp('recipe',combos('recipe'));
 if(plan.recipe)src=src.filter(t=>t.recipe===plan.recipe);
 const roles=clamp('reaction_role',combos('roles'));
 if(plan.reaction_role)src=src.filter(t=>t.roles.includes(plan.reaction_role));
 const rx=reactions();
 const list=(key,field,other)=>{
  const allowed=combos(field);
  return rx.filter(x=>(!other||file(other)?.sha!==x.sha)&&(!clipOf(x).action||allowed.includes(clipOf(x).action)))
 };
 const pool=list('reaction','actions');clamp('reaction',pool.map(x=>x.id));
 function filterBy(k,f){
  const act=clipOf(file(k)).action;
  const opts=clamp(k+'_action',combos(f).filter(x=>!act||x===act));
  if(act&&opts.length===1)plan[k+'_action']=act;
  if(plan[k+'_action'])src=src.filter(t=>t[f].includes(plan[k+'_action']));
  return opts
 }
 const actions=filterBy('reaction','actions');
 const pool2=combos('partners').length?list('reaction2','partner_actions',plan.reaction):[];
 clamp('reaction2',pool2.map(x=>x.id));
 let partners=[],secondary=[];
 if(plan.reaction2){
  const act=clipOf(file(plan.reaction2)).action;
  src=src.filter(t=>t.partners.length&&(!act||t.partner_actions.includes(act)));
  partners=clamp('reaction2_role',combos('partners'));
  if(plan.reaction2_role)src=src.filter(t=>t.partners.includes(plan.reaction2_role));
  secondary=filterBy('reaction2','partner_actions')
 }else{plan.reaction2_role=plan.reaction2_action='';plan.green2=false}
 const opts=(blank,p)=>[['',blank],...p.map(x=>{
  const tag=clipOf(x);return [x.id,[tag.action|| (hints(x)?'W2 示例 · '+hints(x):''),tag.actor,x.tags.mood,x.audio?'有声':'',name(x)].filter(Boolean).join(' / ')]
 })];
 const form=(key,caption,p,roles,acts)=>select(caption,key,plan[key],opts(key==='reaction'?'先选素材':'不添加',p))+
 row(select('扮演角色',key+'_role',plan[key+'_role'],[['','请选择'],...roles]),select('实际动作',key+'_action',plan[key+'_action'],[['','请选择'],...acts]))+
 (file(plan[key])?'<div class="sf-rx">'+media(file(plan[key]))+tip((clipOf(file(plan[key])).action?'已用台账动作':'请对照画面选择动作')+' · '+rights(file(plan[key])))+'</div>':'');
 return (plan.story_id?row(tip('指定选题　'+(rules().find(t=>t.story_id===plan.story_id)?.setup||'')),btn('解除指定','unpick')):'')+
 row(select('画面场景','scene',plan.scene,[['','请核对场景'],...db.story_rules[plan.line].scenes]),select('故事配方','recipe',plan.recipe,[['','全部可用配方'],...recipes]))+
 tip(db.story_rules[plan.line].identity+'　·　'+src.length+' 个匹配故事，每个提供 3 句字幕。')+
 heading('02 反应素材与动作')+form('reaction','第一反应 · 必选',pool,roles,actions)+
 (pool2.length?'<details '+(plan.reaction2?'open':'')+'><summary>添加第二个角色</summary>'+form('reaction2','第二反应素材',pool2,partners,secondary)+check('第二个启用绿幕','green2',plan.green2)+'</details>':tip('当前组合仅支持一个反应角色'))+
 row(check('第一反应启用绿幕','green',plan.green),select('转场','transition',plan.transition,['无','淡入','淡出']))+
 row(field('随机种子 · 可选','seed',plan.seed),field('禁用词','banned',plan.banned))+
 tip('按台账动作、声音与场景排序。W2 示例只作参考。候选数量按实际匹配展示，批量初筛请进「选题」。')
}
function layoutPlan(){
 const a=file(plan.asset);
 if(!a)return heading('没有符合条件的底图')+tip('请检查素材来源和标签，或在素材台账重新扫描。');
 const b=clipOf(a);
 if(!still())return heading('01 '+plan.line+' 底图与情景')+(plan.parent_sample?tip('旧样品已保留。补齐角色与动作后将生成新版本。'):'')+
 tip((a.tags.scene||'待标注')+'　·　'+(b.start||0)+' – '+(b.end||a.duration)+' 秒　·　'+rights(a))+flow();
 const p=personFor(a),withData=!!plan.person;
 return heading('小红书 · 单图制作')+
 '<div class="sf-card">'+heading(p?.name||'当前图片未关联资料')+tip((p?verifiedFor(a)?'本人及图片已核实':p.state+' · 仅限内部':'可直接制作普通标记')+'　·　图片授权 '+rights(a))+
 (p?tip([p.alias,p.height?p.height+' cm':'',p.city].filter(Boolean).join('　')):'')+btn('管理与关联资料','board:people')+'</div>'+
 (p&&p.state!=='停用'?select('本稿标记','markMode',withData?'card':'plain',[['plain','普通文字或无标记'],['card','使用该图关联资料']]):'')+
 (withData?tip('标记按身高、艺名排列，不加标点。需要兴趣标记请使用新流水线。'):field('普通文字标记 · 可留空','label',plan.label,'text','maxlength="24" placeholder="3 至 16 个有效字符"'))+
 field('画面事实 · 请写可见环境','fact',plan.fact,'area','maxlength="90"')+check('已核对事实及本次资料用途','approved',plan.approved)+
 row(select('方向数量','count',plan.count,[10,20]),field('随机种子','seed',plan.seed))+field('禁用词','banned',plan.banned)+tip('正文和城市话题可在转入备稿后核对。切换图片会清除本稿资料。')
}
function listen(x,k){
 const t=clipOf(x),main=k==='original',start=main?cut.start:t.start||0,end=main?cut.start+cut.length:t.end||x.duration;
 return src(x)+(end?'#t='+Number(start)+','+Number(end):'')
}
function trackForm(a,opts){
 const rows=[['原声',a, 'original'],['反应一',file(cut.reaction),'react_level'],['反应二',file(cut.reaction2),'react2_level'],['背景音乐',file(cut.music),'music_level'],['音效',file(cut.sound),'sound_level']];
 return '<details><summary>分轨试听与混音</summary>'+select('音乐来源','music',cut.music,opts)+select('音效来源','sound',cut.sound,opts)+
 rows.filter(([,x])=>x).map(([label,x,k])=>'<div class="sf-track">'+field(label+(x.audio?'（%）':' · 无声'),k,x.audio?cut[k]??cut.sound_level:0,'number','min="0" max="100" '+(!x.audio?'disabled':''))+(x.audio?'<audio controls preload="none" crossorigin="use-credentials" data-volume="'+k+'" src="'+listen(x,k)+'"></audio>':'')+'</div>').join('')+
 tip('来源按情绪、授权与场景排序。分轨试听使用来源片段。设了可用时段的辅助素材只播放该段一次。合成后请听完整混音，再登记审片结论。')+'</details>'
}
function reviewArea(z){
 const r=cfg().reviews[z.id]||{},m=z.meta,tracks=z.live_tracks??z.sound.length;
 return '<div class="sf-card">'+heading([z.imported||'',stateOf(z),r.score?r.score+' 分':''].filter(Boolean).join(' · '))+
 (z.still?tip('预览标记记录在稿件中，原图未改动。'):tip([tracks+' 路声音',m.mean_db!=null?'平均 '+m.mean_db+' dB':'',!tracks||m.mean_db!=null&&m.mean_db< -48?'缺音或音量偏低，请试听':'请核对字幕和角色入点'].filter(Boolean).join('　')))+
 (z.test?tip('A级验收记录已隔离。可预览和另存改版，原测试稿不能发布。'):z.legacy?tip('旧版样品缺少角色配置，选择「继续改版」补齐后另存。'):tip((z.imported?'W2 内部样品，锁定前请先登记审片通过。':'')+(r.reason||'待记录审片意见')))+
 '</div><details '+(z.imported&&!r.status?'open':'')+'><summary>审片与评分</summary>'+row(select('结论','verdict',r.status||'待审',['待审','通过','重做','淘汰']),select('分数','score',r.score||0,[0,1,2,3,4,5]))+
 field('审片人','reviewer',r.reviewer)+field('人物、情景、字幕、听感与授权意见','opinion',r.reason,'area','maxlength="180"')+btn('保存审片','judge')+'</details>'
}
function boardPaint(message){
 const tabs=[['pool','选题初筛'],['templates','结构模板'],['rules','故事规则'],['people','人物资料']];
 el.innerHTML='<header><h2>故事工坊</h2>'+tabs.map(([x,y])=>btn(y,'board:'+x,x===boardTab?'on':'')).join('')+'<i></i>'+btn('返回制作','plan')+btn('×','exit','close')+'</header><div class="sf-grid">'+panels()+'</div><footer><span id="sf-info" role="status"></span>'+btn('样品库','history')+btn('回到选材','plan')+'</footer>';
 status(message||'本机保存　·　'+templates().length+' 个结构模板　·　'+rules().length+' 个故事　·　每日建议上限 '+cfg().policy.limit+' 条');
 q('.sf-list .on')?.scrollIntoView({block:'nearest'})
}
function repaintForm(){
 const y=q('article').scrollTop;
 q('article').innerHTML=page==='plan'?layoutPlan():form();
 q('article').scrollTop=y
}
function change9(ev){
 const t=ev.target,k=t.name,v=t.value;
 if(page==='board'){
  if(k==='boardLine'||k==='boardState'||k==='boardSize'||k==='boardQuery'){
   if(k==='boardLine')channel=v;if(k==='boardState')reviewFilter=v;if(k==='boardSize')amount=+v;if(k==='boardQuery')query=v;offset=0;paint();return true
  }
  if(k==='line'){ruleLine=v;for(const n of ['roles','partners'])q('[name='+n+']').innerHTML=db.story_rules[v].roles.map(x=>option(x,x,'')).join('')}
  return true
 }
 if(k==='historyFilter'){historyFilter=v;q('.sf-list').innerHTML=list();return true}
 if(page==='plan'&&['recipe','scene','reaction','reaction2','reaction_role','reaction_action','reaction2_role','reaction2_action','markMode'].includes(k)){
  remember();if(k==='markMode'){delete plan.markMode;linkedPlan(file(plan.asset),v==='card')}
  if(k==='recipe')Object.assign(plan,{reaction_role:'',reaction_action:'',reaction2:'',reaction2_role:'',reaction2_action:''})
  if(k==='reaction'||k==='reaction2')plan[k+'_action']='';
  if(k==='reaction_role')plan.reaction_action='';
  if(k==='reaction2_role')plan.reaction2_action='';
  batch=null;cut={};repaintForm();return true
 }
 if(page==='cut'&&['music','sound'].includes(k)){remember();repaintForm();const a=q('audio');if(a)a.closest('details').open=true;return true}
}

function pickables(){
 return db.items.filter(x=>validLine(x)&&clipOf(x).usage!=='辅助'&&(still()?x.kind==='image'&&[2,4].includes(x.group):x.kind==='video'&&x.group===2&&x.duration>=4&&(!x.tags.scene||db.story_rules[plan.line].scenes.includes(x.tags.scene))))
}
function choose(id){
 const a=file(id);plan.asset=id;plan.scene=still()?'':a?.tags.scene||'';plan.recipe='';plan.fact='';plan.approved=false;plan.seed='';batch=null;cut={};sample=null;
 for(const k of ['person','person_revision','markMode','parent_sample','city','alias','height','label','reaction','reaction_role','reaction_action','reaction2','reaction2_role','reaction2_action'])delete plan[k]
}
function media(a,output){
 if(!a||!has(a))return '<div class="sf-empty">暂无可预览素材</div>';
 const url=output?.id?api+'/file/'+output.id+'/preview':src(a);
 if(['video','audio'].includes(a.kind))return '<video controls preload="auto" playsinline crossorigin="use-credentials" src="'+url+'"></video>';
 const tag=output?.tag||'';
 return '<div class="sf-photo" style="aspect-ratio:'+a.w+'/'+a.h+'"><img crossorigin="use-credentials" src="'+url+'" alt="图片预览">'+(tag?'<span style="left:'+output.edit.x*100+'%;top:'+output.edit.y*100+'%"><b>'+esc(tag)+'</b></span>':'')+'</div>'
}
function list(){
 const data=page==='history'?hist():page==='library'?db.items.filter(x=>x.group===group&&(!filter||[x.rel,x.tags.scene,x.tags.mood,x.tags.note,x.sha].join(' ').toLowerCase().includes(filter.toLowerCase()))):pickables();
 if(!data.length)return tip('没有匹配的记录');
 return data.map((x,i)=>{
 const h=page==='history',selected=x.id===(h?sample?.id:page==='library'?focus:plan.asset);
 return '<button data-act="'+(h?'sample':page==='library'?'focus':'asset')+':'+x.id+'" class="sf-item '+(selected?'on':'')+'"><b>'+esc(h?x.edit.title:(i+1)+'　'+name(x))+'</b><small>'+esc(h?x.plan.line+' · '+(x.imported||'')+' '+stateOf(x)+'　'+(x.frozen?'已锁定':'待审核')+'　'+x.created.slice(5,16).replace('T',' '):(x.kind==='hold'?'暂不使用':(kindName[x.kind]||x.kind)+'　'+(x.duration?x.duration+' 秒　':'')+rights(x))+(x.copies>1?'　同源 ×'+x.copies:''))+'</small></button>'
 }).join('')
}
function rail(){
 let lead=page==='history'?heading('样品库 · '+db.samples.length)+select('筛选','historyFilter',historyFilter,[['','全部'],'W2','商K','BGO','小红书','通过','重做','淘汰','待审','待迁移','有复盘','验收留样'])+field('搜索样品或复盘','historyTerm',historyTerm,'search'):page==='library'?
 select('来源目录','group',group,db.groups.map((g,i)=>[i+1,g+'（'+db.items.filter(x=>x.group===i+1).length+'）']))+field('搜索名称、标签或指纹','filter',filter):
 select('业务线','track',plan.line,['BGO','商K','小红书'])+groupButtons(btn('选题','board:pool'),btn('模板','board:templates'),btn(still()?'人物资料':'小红书',still()?'board:people':'xhs'))+tip(still()?'原图单选，保留原文件':'微信视频 · 至少 4 秒');
 return '<aside>'+lead+'<div class="sf-list">'+list()+'</div></aside>'
}
function center(){
 const out=page==='history'?sample:null;
 const a=out?out.sources['主体']:file(page==='library'?focus:plan.asset);
 if(!a)return '<section class="sf-view">'+tip('请在左侧选择素材，或重新扫描目录。')+'</section>';
 const base=out?api+'/file/'+out.id+'/':'';
 return '<section class="sf-view"><div class="sf-flex"><strong>'+(out?'样品预览':a.kind==='video'?'视频预览':'原素材')+'</strong><small>'+esc(out&&!out.still?out.meta.duration+' 秒　540 × 960':size(a))+'</small></div><div class="sf-stage">'+media(a,out||(page==='cut'&&still()&&batch?.tag?{tag:batch.tag,edit:cut}:null))+'</div>'+
 (out&&!out.still?'<div class="sf-frames">'+[0,1,2].map(i=>'<img crossorigin="use-credentials" src="'+base+'k'+i+'" alt="关键帧">').join('')+'</div>':'')+
 '<small class="sf-path">'+esc(a.rel)+'</small>'+tip(out?'内部试样 · '+(out.frozen?'已锁定版本':'尚未锁定')+' · 未发布':rights(a)+'　'+(a.tags.note||'请人工核对画面与授权'))+'</section>'
}
function setup(){return layoutPlan()}
function ideas(){
 return heading('本次匹配 '+batch.choices.length+' 个方向')+tip(still()?'选定后可调整标记位置':'每个故事有三句备选字幕。方向不足时请换动作或配方。')+tip('种子 '+batch.plan.seed+'　橙色提示表示上轮用过类似组合。')+
 batch.choices.map((x,i)=>'<button class="sf-item sf-idea" data-act="choice:'+i+'"><small>'+esc(x.variables.配方+'　'+x.variables.情绪)+(x.recent?'　<em>上轮出现</em>':'')+'</small><b>'+esc(x.title)+'</b><small>'+esc(x.body)+'</small></button>').join('')
}
function form(){
 const idea=batch.choices[cut.choice],a=file(plan.asset),xs=still();
 const opt=(arr)=>[['','不添加'],...arr.map(x=>[x.id,(x.tags.mood?'['+x.tags.mood+'] ':'')+name(x)])];
 const match=x=>(x.tags.mood&&x.tags.mood===idea.variables.情绪?8:0)+(rights(x)==='已核对'?5:0)+(x.tags.scene===plan.scene?3:0);
 const audio=opt(db.items.filter(x=>x.audio&&has(x)&&validLine(x)).sort((x,y)=>match(y)-match(x)));
 return heading('候选与文案')+tip(Object.values(idea.variables).join(' / '))+
 select(xs?'标题候选':'字幕候选','line',cut.line,idea.captions.map((v,i)=>[i,v.replace('\n',' / ')]))+
 field('标题','title',cut.title,'text','maxlength="60"')+field('正文','body',cut.body,'area','maxlength="600"')+tip(idea.hashtags.map(t=>'#'+t).join(' '))+
 (xs?(batch.tag?heading('标记　'+batch.tag)+row(field('横向比例（%）','xx',Math.round(cut.x*100),'number','min="3" max="97"'),field('纵向比例（%）','yy',Math.round(cut.y*100),'number','min="3" max="97"'))+tip('点击中间图片移动标记。比例仅用于预览，原图不变。'):tip('本稿未设置标记。')):
 field('双行字幕 · 每行不超过 16 字','caption',cut.caption,'area','maxlength="34"')+
 heading('截取片段')+row(...batch.clips.map((v,i)=>btn(v.start+' 秒起','clip:'+i,cut.start===v.start?'on':'')))+
 row(field('入点（秒）','start',cut.start,'number','step=".01" min="0"'),field('时长（秒）','length',cut.length,'number','step=".01" min="4" max="7"'))+
 '<details open><summary>已锁定反应角色（返回上一步才能更换）</summary>'+tip(cut.reaction_role+'：'+cut.reaction_action+(cut.reaction2?'；'+cut.reaction2_role+'：'+cut.reaction2_action:''))+
 row(select('第一反应位置','side',cut.side,['右','左']),select('第二反应位置','side2',cut.side2,['左','右']))+
 row(check('第一个绿幕','green',cut.green),check('第二个绿幕','green2',cut.green2))+
 row(select('字幕区域','position',cut.position,['下','上']),field('反应一入点（秒）','reaction_at',cut.reaction_at,'number','step=".1" min="0" max="7"'))+
 row(field('角色宽度','scale',cut.scale??200,'number','min="128" max="228"')+(cut.reaction2?field('反应二入点（秒）','at2',cut.at2??cut.reaction_at,'number','step=".1" min="0" max="7"'):''))+tip('双角色需分居左右。字幕上移时会避开角色标签。')+'</details>'+trackForm(a,audio))+
 field('选用或改写原因','why',cut.why,'text','maxlength="120"')
}

function ledger(){
 const a=file(focus);if(!a)return tip('本目录暂无素材。');
 const t=a.tags,meta=clipOf(a);
 return heading('标签与使用依据')+row(select('适用范围','usage',meta.usage||'不限',['不限','BGO','商K','辅助','停用']),select('实际动作','action',meta.action,[['','未标注'],...db.actions]))+field('人物 / 动物','actor',meta.actor)+(a.duration?row(field('可用起点（秒）','start',meta.start||0,'number','min="0" step=".01"'),field('终点 · 0 为片尾','end',meta.end||0,'number','min="0" step=".01"'))+tip('主体至少 4 秒。辅助素材设定时段后只截取该段，播完停止。'):tip('图片和无时长的动图按整份使用。'))+tip('基础信息　'+size(a)+' · '+(a.audio?'有音轨':'无音轨'))+tip([2,4].includes(a.group)?'选入只复制当前素材。授权未核对时，可离线备稿，不能操作手机。':'该目录用于辅助制作，不能直接选作发布主体。')+tip(a.sha+'　同指纹共 '+a.copies+' 份。标签按指纹共享。')+select('画面场景','scene',t.scene,[['','未标注'],...db.scenes])+field('情绪（用于反应排序）','mood',t.mood,'text','maxlength="20"')+field('人物、环境和可用片段说明','note',t.note,'area','maxlength="170"')+
 select('授权状态','rights',rights(a),['待核对','仅内部','已核对'])+field('授权凭证或来源说明','proof',t.proof,'text','maxlength="200"')+field('允许用途','scope',t.scope,'text','maxlength="100"')+tip('购买记录不等同于肖像、音乐或商用授权。此处不会开通发布。')
}
function review(){
 const z=sample;if(!z)return tip('尚无样品，请先选择素材生成。');const e=z.edit;
 return reviewArea(z)+'<div class="sf-flex"><strong>'+esc(z.plan.line)+'　'+esc(z.idea.variables.配方)+'</strong><small>'+esc(z.id.slice(0,7))+'　'+esc(z.created.slice(5,16).replace('T',' '))+'</small></div>'+heading(z.edit.title)+'<p>'+esc(z.edit.body)+'</p>'+tip(z.idea.hashtags.map(t=>'#'+t).join(' '))+row(btn('复制文案','copy'),btn(z.still?'导出原图':'导出视频','download'))+
 tip(z.still?(z.tag?'标记 '+z.tag+' · '+Math.round(e.x*100)+'% / '+Math.round(e.y*100)+'%':'未添加标记'):e.caption.replace('\n',' / ')+'　'+e.start+' 秒起 · '+e.length+' 秒'+(z.live_tracks?' · 有声':' · 静音'))+
 '<details><summary>配方、种子和素材授权</summary>'+tip(z.version+'　'+z.plan.seed)+tip(Object.values(z.idea.variables).join(' / '))+tip(e.why||'未填写选用原因')+Object.entries(z.sources).map(([k,v])=>tip(k+' · '+rights(v)+(v.window?' · '+v.window.join('–')+' 秒':'')+'　'+v.rel+'　'+v.sha.slice(0,12))).join('')+'</details>'+
 heading('重复检查')+Object.entries(z.check||z.report).map(([k,v])=>'<div class="sf-hit"><b>'+k+'</b><span class="'+(v.length?'warn':'')+'">'+esc(v.join('，')||'未见命中')+'</span></div>').join('')+tip('最多比对最近 100 份其他样品。未命中不代表平台原创。')+
 tip(z.frozen?'送入备稿箱后仍需核对，重复送入会打开已有稿件。':'先核对素材和文案，填写意见并锁定后可转为待确认稿。')+(z.frozen?tip('锁定于 '+z.frozen.slice(0,16)+'　'+z.decision):field('人工确认意见','decision','','text','maxlength="150" placeholder="核对画面、授权和重复项后填写"'))+
 '<details><summary>手工复盘记录</summary>'+row(...[['views','播放'],['visits','主页访问'],['contacts','加微']].map(([n,s])=>field(s,n,z.metrics?.[n],'number','min="0"')))+field('来源和备注','note',z.metrics?.note,'text','maxlength="160"')+btn('保存复盘','metrics')+'</details>'
}
function paint(message=''){
 if(page==='board')return boardPaint(message);
 const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Taipei'}).format(new Date());
 let actions=page==='plan'?btn('生成方向','ideas','major',!file(plan.asset)):page==='library'?btn('重新扫描','scan')+btn('保存标注','save','major',!file(focus)||!has(file(focus))):page==='ideas'?btn('修改条件','back')+btn('换一轮','more','major'):page==='cut'?btn('重选故事','back')+btn('生成离线样品','render','major'):sample?btn('导出记录','export')+btn('继续改版','revise')+btn('锁定样品','freeze','major',!!sample.frozen||sample.legacy||sample.imported&&stateOf(sample)!=='通过'||['淘汰','重做'].includes(stateOf(sample))):'';
 if(handoff&&page==='history'&&sample)actions+=btn(sample.test?'测试留样':'送入备稿箱','to-pack','major',!sample.frozen||sample.test||['淘汰','重做'].includes(stateOf(sample)));
 if(handoff&&page==='library'&&file(focus)){
  const a=file(focus);
  actions+=btn('选入当前稿件','to-line','major',![2,4].includes(a.group)||!['video','image'].includes(a.kind));
 }
 let right=({plan:setup,library:ledger,ideas,cut:form,history:review})[page]();
 el.innerHTML='<header><h2>故事工坊</h2><small>F9 · W2</small>'+btn('01 底图与反应','plan',page==='plan'?'on':'')+'<span>→</span>'+btn('02 选情景句','toideas',page==='ideas'?'on':'',!batch)+'<span>→</span>'+btn('03 编辑合成','tocut',page==='cut'?'on':'',!cut.batch)+'<span>→</span>'+btn('04 样品库','history',page==='history'?'on':'')+'<i></i>'+btn('选题与模板','board:pool')+btn('素材台账','library',page==='library'?'on':'')+btn('×','exit','close')+'</header><div class="sf-grid">'+rail()+center()+'<article>'+right+'</article></div>'+
 '<footer><span role="status" id="sf-info"></span>'+actions+'</footer>';
 status(message||((page==='library'||page==='plan')?db.root+'　'+db.items.length+' 个文件，重复副本 '+db.duplicates+' 份':'今日内部制作 '+db.samples.filter(x=>x.created.startsWith(today)&&!x.test).length+' / 建议 '+cfg().policy.limit+' 条　·　不自动发布'));
 q('.sf-list .on')?.scrollIntoView({block:'nearest'});
 const box=q('.sf-stage .sf-photo span');
 if(box&&page==='cut'&&batch.tag){
  const holder=box.parentElement;holder.classList.add('sf-pin');
  const move=(x,y)=>{const f=q('[name=xx]'),g=q('[name=yy]');if(!f||!g)return;
   f.value=Math.round(Math.max(3,Math.min(97,x)));g.value=Math.round(Math.max(3,Math.min(97,y)));
   box.style.left=f.value+'%';box.style.top=g.value+'%';touched=true;window.requestAnimationFrame(()=>holder.querySelector('img').dispatchEvent(new Event('load')))
  };
  holder.onclick=ev=>{const r=holder.getBoundingClientRect();move((ev.clientX-r.left)*100/r.width,(ev.clientY-r.top)*100/r.height)};
  for(const k of ['xx','yy'])q('[name='+k+']').onchange=()=>move(+q('[name=xx]').value,+q('[name=yy]').value)
 }
 if(box){const label=box.firstChild;const position=()=>{const img=box.parentElement.getBoundingClientRect(),r=box.getBoundingClientRect();const mid=r.left+r.width/2;label.style.maxWidth=Math.max(70,img.width-8)+'px';label.style.whiteSpace='normal';label.style.width='max-content';const pad=label.offsetWidth/2+4;label.style.left=4+Math.min(0,img.right-mid-pad)+Math.max(0,img.left+pad-mid)+'px';label.style.top=(img.bottom-r.bottom<label.offsetHeight+10?-label.offsetHeight-8:16)+'px'};box.parentElement.querySelector('img').addEventListener('load',position);requestAnimationFrame(position)}
}
function status(v,err=false){const n=q('#sf-info');if(n){n.textContent=v;n.classList.toggle('warn',err)}}
function values(){
 return Object.fromEntries([...el.querySelectorAll('article [name]')].map(n=>[n.name,n.type==='checkbox'?n.checked:n.type==='number'?n.value===''?null:Number(n.value):n.value.trim()]))
}
function remember(){
 const v=values();
 if(page==='plan'){delete v.markMode;Object.assign(plan,v,{count:Number(v.count||plan.count||10)})}
 if(page==='cut'&&v.title!==undefined){
  if('xx' in v){cut.x=v.xx/100;cut.y=v.yy/100;delete v.xx;delete v.yy}
  Object.assign(cut,v,{line:Number(v.line)})
 }
}
function leaveOK(){return !touched||confirm('离开将放弃尚未保存的表单修改，继续？')}
async function load(){
 db=await request('/library');
 sample=db.samples.find(x=>x.id===sample?.id)||db.samples[0];
 if(!pickables().some(x=>x.id===plan.asset))choose(pickables()[0]?.id);
 if(!sample)sample=db.samples[0];
 if(!file(focus))focus=db.items.find(x=>x.group===group)?.id
}
function close(){if(!locked&&leaveOK()){el.close();el.replaceChildren();touched=false}}
async function command(op,id){
 if(op==='exit'){close();return}
 if(op==='judge'){
  const f=values();cfg().reviews[sample.id]=await newPost('judge/review/'+sample.id,{status:f.verdict,reason:f.opinion,reviewer:f.reviewer,score:+f.score});
  touched=false;paint('审片结果已保存。');return
 }
 if(op==='unpick'){remember();delete plan.story_id;plan.recipe='';paint();return}
 if(op==='board'||op==='xhs'||page==='board'&&!['plan','history'].includes(op)){
  if(!['vote','policy','saveP','saveT','saveS'].includes(op)&&!leaveOK())return;
  return deskAction(op,id)
 }
 if(op==='to-pack'||op==='to-line'){
  if(!handoff||!leaveOK())return;
  if(await handoff(op==='to-pack'?'sample':'asset',op==='to-pack'?sample.id:focus)){
   touched=false;el.close();el.replaceChildren()
  }
  return
 }
 if(op==='copy'){await navigator.clipboard.writeText([sample.edit.title,sample.edit.body,sample.idea.hashtags.map(t=>'#'+t).join(' ')].join('\n\n'));status('标题、正文和话题已复制。');return}
 if(op==='download'||op==='export'){const r=await fetch(api+'/file/'+sample.id+(op==='download'?'/preview':'/record'),{credentials:'include'});if(!r.ok)throw Error('无法读取样品记录');const link=document.createElement('a');link.href=URL.createObjectURL(await r.blob());link.download='故事样品_'+sample.id.slice(0,7)+(op==='download'?'.'+sample.output.split('.').pop():'.json');link.click();setTimeout(()=>URL.revokeObjectURL(link.href),20000);return}
 if(['plan','history','library','asset','sample','focus','toideas','tocut','back','scan','revise'].includes(op)&&!leaveOK())return;
 if(['ideas','more','clip','render'].includes(op))remember();
 let msg='';
 if(op==='plan'||op==='history'||op==='library'){page=op;if(page==='history'&&!sample)sample=db.samples[0]}
 if(op==='asset'){choose(id);page='plan'}
 if(op==='sample')sample=db.samples.find(x=>x.id===id);
 if(op==='focus')focus=id;
 if(op==='back')page=page==='ideas'?'plan':'ideas';
 if(op==='toideas'){plan={...batch.plan};page='ideas'}
 if(op==='tocut'){plan={...batch.plan};page='cut'}
 if(op==='save'){await request('/studio/clip/'+focus,values());await load();msg='标注已保存，同指纹素材共享。'}
 if(op==='scan'){status('正在读取四个目录并计算文件指纹…');const v=await request('/scan',{});await load();msg='已索引 '+v.total+' 个文件，读取异常 '+v.errors.length+' 个。原文件未改动。'}
 if(op==='ideas'||op==='more'){
  if(!still()&&!plan.scene)throw Error('先核对原片，选择画面场景');
  if(!still()&&(!plan.reaction||!plan.reaction_role||!plan.reaction_action))throw Error('先选择反应素材，并补齐扮演角色和实际动作');
  if(!still()&&plan.reaction2&&(!plan.reaction2_role||!plan.reaction2_action))throw Error('请补齐第二个反应素材的角色和动作');
  if(op==='more')plan.seed='';
  if(still()&&!plan.person&&/艺名|身高/.test(plan.label||''))throw Error('请用已关联的人物资料制作资料标记');
  batch=await request('/ideas',plan);page='ideas';cut={}
 }
 if(op==='choice'){
  const item=batch.choices[id];
  cut={batch:batch.id,choice:Number(id),title:item.title,body:item.body,line:0,caption:item.captions[0],start:0,length:batch.clips[0]?.length||5,transition:batch.plan.transition||'无',position:'下',side:'右',side2:'左',reaction:batch.plan.reaction||'',reaction_role:batch.plan.reaction_role||'',reaction_action:batch.plan.reaction_action||'',reaction2:batch.plan.reaction2||'',reaction2_role:batch.plan.reaction2_role||'',reaction2_action:batch.plan.reaction2_action||'',green:!!batch.plan.green,green2:!!batch.plan.green2,reaction_at:1,original:file(plan.asset)?.audio?58:0,music_level:20,sound_level:26,x:.68,y:.30};
  const use=clipOf(file(plan.asset));
  if(!still()){cut.start=use.start||0;cut.length=Math.min(cut.length,(use.end||file(plan.asset).duration)-cut.start);cut.react_level=26;cut.react2_level=26;cut.at2=1.5;cut.scale=200}
  page='cut'
 }
 if(op==='clip'){
  Object.assign(cut,batch.clips[id]);q('[name=start]').value=cut.start;q('[name=length]').value=cut.length;
  const video=q('video');video.currentTime=cut.start;video.play().catch(()=>{});touched=true;
  el.querySelectorAll('[data-act^="clip:"]').forEach((b,i)=>b.classList.toggle('on',i===+id));return
 }
 if(op==='render'){
  if(!cut.title||!cut.body||!cut.caption)throw Error('请先补齐标题、正文和字幕');
  const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Taipei'}).format(new Date());
  if(db.samples.filter(x=>x.created.startsWith(today)&&!x.test).length>=cfg().policy.limit&&!confirm('已达今日内部样品建议上限，仍继续制作？'))return;
  status('正在生成内部样品并校验成片…');
  sample=await request('/render',cut);db.samples.unshift(sample);cut.parent=sample.id;page='history';msg='样品已保存，核对后可锁定。'
 }
 if(op==='freeze'){
  const reason=values().decision;if(reason.length<2)throw Error('请先填写人工确认意见');
  if(!confirm('锁定当前离线样品？原片、文案和报告会保留，修改需另存为新样品。不会发布。'))return;
  const result=await request('/freeze/'+sample.id,{reason});Object.assign(sample,result);msg='样品已锁定，未发布。'
 }
 if(op==='metrics'){
  const {views,visits,contacts,note}=values();sample.metrics=await request('/metrics/'+sample.id,{views,visits,contacts,note});status('已保存人工登记的数据');touched=!!values().decision;return
 }
 if(op==='revise'){
  const a=file(sample.plan.asset);if(!a||a.sha!==sample.sources['主体'].sha)throw Error('原素材已变化，请先核对台账');
  if(sample.legacy){
   const old=sample;plan={line:old.plan.line,count:10};const ok=pickables().some(x=>x.id===a.id);choose(ok?a.id:pickables()[0]?.id);
   plan.parent_sample=old.id;page='plan';touched=false;paint((ok?'原底图已保留':'原底图与当前业务不匹配，请另选')+'。请补选反应与角色，旧版仍保留。');return
  }
  const b=await request('/batch/'+sample.edit.batch);batch=b;plan={...b.plan};cut={...sample.edit,parent:sample.id};page='cut';
 }
 touched=false;paint(msg)
}
function init(){
 el=document.createElement('dialog');el.id='sf6';el.setAttribute('aria-label','故事工坊');document.body.append(el);
 el.addEventListener('cancel',ev=>{ev.preventDefault();close()});
 el.addEventListener('keydown',ev=>ev.stopPropagation());
 el.addEventListener('input',ev=>{if(ev.target.name==='historyTerm'){historyTerm=ev.target.value;q('.sf-list').innerHTML=list()}else if(ev.target.name==='filter'){filter=ev.target.value;q('.sf-list').innerHTML=list()}else if(ev.target.closest('article'))touched=true});
 el.addEventListener('change',ev=>{
  if(change9(ev))return;
  const v=ev.target.value,k=ev.target.name;
  if(k==='track'||k==='group'){
   if(!leaveOK()){ev.target.value=k==='track'?plan.line:group;return}
   if(k==='track'){plan={line:v,count:10,scene:''};if(still())jumpXhs();else{choose(pickables()[0]?.id);page='plan'}}else{group=+v;filter='';focus=db.items.find(x=>x.group===group)?.id}
   touched=false;paint()
  }
  if(k==='line'&&page==='cut'){
   const v2=batch.choices[cut.choice].captions[+v];cut.line=+v;
   if(still())q('[name=title]').value=v2;else q('[name=caption]').value=v2;cut.caption=v2;touched=true
  }
 });
 el.addEventListener('play',ev=>{const t=ev.target;if(t.tagName==='AUDIO'){el.querySelectorAll('audio,video').forEach(x=>{if(x!==t)x.pause()});t.volume=Number(q('[name="'+t.dataset.volume+'"]')?.value||0)/100}},true);
 el.addEventListener('error',ev=>{if(['VIDEO','IMG'].includes(ev.target.tagName)&&ev.target.isConnected)status('素材预览失败，请核对原文件和格式，必要时重新扫描。',true)},true);
 el.addEventListener('timeupdate',ev=>{if(page==='cut'&&ev.target.tagName==='VIDEO'&&ev.target.isConnected&&q('[name=start]')&&ev.target.currentTime>=Number(q('[name=start]').value)+Number(q('[name=length]').value))ev.target.pause()},true);
 el.addEventListener('click',async ev=>{
  const key=ev.target.closest('[data-act]')?.dataset.act;if(!key||locked)return;
  if(key==='exit'){close();return}
  locked=true;el.setAttribute('aria-busy','true');
  try{await command(...key.split(':'))}catch(err){status(err.message,true)}
  finally{locked=false;el.removeAttribute('aria-busy')}
 })
}
window.HIDStories={async open(initial,callback,where,key){
 if(!el)init();if(el.open)return;handoff=callback;page=where||(initial==='history'?'history':'plan');touched=false;batch=null;cut={};plan={line:initial==='xhs'?'小红书':'BGO',count:10,scene:''};
 el.innerHTML='<header><h2>故事工坊</h2><i></i>'+btn('关闭','exit')+'</header><p role="status" id="sf-info">正在读取本机索引…</p>';el.showModal();
 try{await resolveApi();await load();if(!el.open)return;if(page==='board')openBoard(key==='people'?'people':'templates');if(page==='plan'&&still())jumpXhs();if(key&&page==='history')sample=db.samples.find(x=>x.id===key)||sample;
 if(key&&page==='library'&&file(key)){filter='';focus=key;group=file(key).group}
 if(!db.items.length&&page!=='history')page='library';paint()}catch(err){status('读取失败，请检查扩展服务。'+err.message,true)}
},active:()=>!!el?.open};
})();
