(()=>{
'use strict';
const routeOf=task=>task?.platform==='xhs'?'xhs':task?.platform==='dy'&&task?.board==='商务KTV'?'ktv':task?.platform==='dy'?'bgo':'';
const EDGES=[
 ['start','douyin'],['start','xhs'],
 ['douyin','routeBase'],['douyin','routeScript'],
 ['xhs','xhsPost'],['xhs','xhsMark'],
 ['routeBase','copy'],['routeScript','copy'],['xhsPost','copy'],['xhsMark','copy'],
 ['copy','ai'],['ai','story'],['story','material'],
 ['material','assetBase'],['material','assetReaction'],['material','assetAudio'],
 ['assetBase','quality'],['assetReaction','quality'],['assetAudio','quality'],
 ['quality','render'],['render','review'],['review','publish']
];
function topology(task){
 const route=routeOf(task),ktv=route==='ktv',xhs=route==='xhs',dySelected=route==='bgo'||ktv,xhsSelected=xhs,hasTask=!!task;
 return [
  {id:'start',name:'开始',action:'start:config',stage:1,tone:'start',kind:'large',height:112,detail:'新建任务 · 前段一次自动跑通',tag:'入口'},
  {id:'douyin',name:'抖音',action:'douyin:routes',stage:2,route:'dy',tone:'douyin',kind:'medium',height:72,detail:'第二页选择 BGO / 商务 KTV',tag:'二选一'},
  {id:'xhs',name:'小红书',action:'xhs:route',stage:2,route:'xhs',tone:'xhs',kind:'medium',height:72,detail:'进入独立图文路线',tag:'独立路线'},
  {id:'routeBase',name:ktv?'包房底图':'酒吧底图',action:dySelected?'nodefull:6':'douyin:routes',stage:3,route:'dy',tone:ktv?'ktv':'douyin',kind:'compact',height:66,detail:ktv?'商务 KTV · D 盘原位置直读':'BGO · D 盘原位置直读',tag:ktv?'商务 KTV':'BGO'},
  {id:'routeScript',name:ktv?'队长 / 女孩话术':'姐妹情景话术',action:dySelected?'nodefull:4':'douyin:routes',stage:3,route:'dy',tone:ktv?'ktv':'douyin',kind:'compact',height:66,detail:ktv?'包房关系 · 独立话术目录':'我 / 姐妹 · 双角色',tag:ktv?'商务 KTV':'BGO'},
  {id:'xhsPost',name:'独立图文',action:xhsSelected?'nodefull:6':'xhs:route',stage:3,route:'xhs',tone:'xhs',kind:'compact',height:66,detail:'不与抖音素材和话术混用',tag:'小红书'},
  {id:'xhsMark',name:'艺名 + 身高标记',action:xhsSelected?'nodefull:6':'xhs:route',stage:3,route:'xhs',tone:'xhs',kind:'compact',height:66,detail:'人物资料核对 · 独立标记',tag:'小红书'},
  {id:'copy',name:'文案生成',action:'nodefull:4',stage:4,tone:'copy',kind:'large',height:108,detail:'路线隔离 · 本地合格契约',tag:'真实文案'},
  {id:'ai',name:'AI 模型',action:'ai:config',stage:4,tone:'ai',kind:'large',height:160,detail:'主备调度 · 分类重试 · 超时降级',tag:'重点模块'},
  {id:'story',name:'分镜时间线',action:'nodefull:5',stage:5,tone:'story',kind:'medium',height:86,detail:'角色 · 时段 · 画面 · 声音',tag:'真实分镜'},
  {id:'material',name:'素材匹配',action:'nodefull:6',stage:6,tone:'material',kind:'large',height:150,detail:xhs?'独立图文 · 人物标记 · 无音轨':'持久轮换 · 失败组合排除',tag:xhs?'小红书规则':'自动轮换'},
  {id:'assetBase',name:xhs?'独立图片':'D 盘底图',action:hasTask?'nodefull:6':'start:config',stage:6,tone:'material',kind:'compact',height:64,detail:xhs?'小红书独立目录':'原文件直读 · 底图静音',tag:'素材'},
  {id:'assetReaction',name:xhs?'人物与标记':'双绿幕轮换',action:!hasTask?'start:config':xhs?'nodefull:6':'asset:绿幕',stage:6,tone:'material',kind:'compact',height:64,detail:xhs?'已核实人物 · 标记位置':'双角色 · 覆盖片尾',tag:xhs?'图文':'绿幕'},
  {id:'assetAudio',name:xhs?'禁止音效轨':'独立音效匹配',action:xhs?'nodefull:6':'audio',stage:6,tone:'material',kind:'compact',height:64,detail:xhs?'本路线不生成音频':'授权门禁 · 替换不叠音',tag:xhs?'硬规则':'音效'},
  {id:'quality',name:'质量门',action:'nodefull:7',stage:7,tone:'quality',kind:'large',height:126,detail:'本地机器规则 + AI 结构化复核',tag:'自动质量门'},
  {id:'render',name:'剪辑渲染',action:'nodefull:8',stage:8,tone:'render',kind:'medium',height:76,detail:xhs?'成图检查 · 标记检查':'逐帧 · 末帧 · 音频检查',tag:'本地验片'},
  {id:'review',name:'手机人工后段',action:'nodefull:9',stage:9,tone:'review',kind:'large',height:104,detail:'内部草稿 · 人工终审 · 发布确认',tag:'人工边界'},
  {id:'publish',name:'发布回传',action:'feedback',stage:10,tone:'publish',kind:'compact',height:54,detail:'回传追溯 · 不代表已发布',tag:'未发布'}
 ];
}
function stageNodeId(step,route){
 if(step===1)return'start';
 if(step===2||step===3)return route==='xhs'?'xhs':'douyin';
 return({4:'copy',5:'story',6:'material',7:'quality',8:'render',9:'review',10:'publish'})[step]||'start';
}
function validate(nodes,edges=EDGES){
 const errors=[],ids=new Set(nodes.map(n=>n.id));
 if(ids.size!==nodes.length)errors.push('duplicate node id');
 for(const n of nodes){if(!n.action)errors.push(n.id+': missing action');if(!Number.isInteger(n.stage)||n.stage<1||n.stage>10)errors.push(n.id+': invalid stage')}
 for(const [a,b] of edges){if(!ids.has(a)||!ids.has(b))errors.push(a+' -> '+b+': missing endpoint')}
 const incoming=new Map(nodes.map(n=>[n.id,0])),outgoing=new Map(nodes.map(n=>[n.id,0]));
 for(const [a,b] of edges){if(ids.has(a)&&ids.has(b)){outgoing.set(a,outgoing.get(a)+1);incoming.set(b,incoming.get(b)+1)}}
 for(const n of nodes){
  if(n.id!=='start'&&!incoming.get(n.id))errors.push(n.id+': unreachable incoming link');
  if(n.id!=='publish'&&!outgoing.get(n.id))errors.push(n.id+': dead-end outgoing link');
 }
 const reached=new Set(['start']),queue=['start'];
 while(queue.length){const a=queue.shift();for(const [from,to] of edges)if(from===a&&!reached.has(to)){reached.add(to);queue.push(to)}}
 for(const n of nodes)if(!reached.has(n.id))errors.push(n.id+': not reachable from start');
 const toPublish=new Set(['publish']),back=['publish'];
 while(back.length){const b=back.shift();for(const [from,to] of edges)if(to===b&&!toPublish.has(from)){toPublish.add(from);back.push(from)}}
 for(const n of nodes)if(!toPublish.has(n.id))errors.push(n.id+': cannot reach publish receipt');
 return errors;
}
window.HIDFlow22={topology,stageNodeId,validate,EDGES,routeOf};
})();
