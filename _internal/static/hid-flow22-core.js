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
  {id:'douyin',name:'抖音',action:'douyin:routes',stage:2,route:'dy',tone:'douyin',kind:'medium',height:72,detail:'BGO / 商务 KTV',tag:'二选一'},
  {id:'xhs',name:'小红书',action:'xhs:route',stage:2,route:'xhs',tone:'xhs',kind:'medium',height:72,detail:'独立图文',tag:'独立路线'},
  {id:'routeBase',name:ktv?'包房底图':'酒吧底图',action:dySelected?'nodefull:6':'douyin:routes',stage:3,route:'dy',tone:ktv?'ktv':'douyin',kind:'compact',height:66,detail:ktv?'商务 KTV · 原目录直读':'BGO · 原目录直读',tag:ktv?'商务 KTV':'BGO'},
  {id:'routeScript',name:task?.script?.form||(ktv?'包房场景剧本':'排练场景剧本'),action:dySelected?'nodefull:4':'douyin:routes',stage:3,route:'dy',tone:ktv?'ktv':'douyin',kind:'compact',height:66,detail:task?.script?.actors?.join(' / ')||'按文案判断角色',tag:ktv?'商务 KTV':'BGO'},
  {id:'xhsPost',name:'独立图文',action:xhsSelected?'nodefull:6':'xhs:route',stage:3,route:'xhs',tone:'xhs',kind:'compact',height:66,detail:'不与抖音素材和话术混用',tag:'小红书'},
  {id:'xhsMark',name:'身高与兴趣',action:xhsSelected?'nodefull:6':'xhs:route',stage:3,route:'xhs',tone:'xhs',kind:'compact',height:66,detail:'人物资料核对 · 独立标记',tag:'小红书'},
  {id:'copy',name:'文案生成',action:'nodefull:4',stage:4,tone:'copy',kind:'large',height:108,detail:'路线隔离 · 本地合格契约',tag:'真实文案'},
  {id:'ai',name:'AI 模型',action:task?.auto?.enabled?'nodefull:7':'ai:config',stage:4,tone:'ai',kind:'large',height:160,detail:'主备调度 · 分类重试 · 超时降级',tag:'重点模块'},
  {id:'story',name:'分镜时间线',action:'nodefull:5',stage:5,tone:'story',kind:'medium',height:86,detail:'角色 · 时段 · 画面 · 声音',tag:'真实分镜'},
  {id:'material',name:'素材匹配',action:'nodefull:6',stage:6,tone:'material',kind:'large',height:150,detail:xhs?'独立图文 · 人物标记 · 无音轨':'持久轮换 · 失败组合排除',tag:xhs?'小红书规则':'自动轮换'},
  {id:'assetBase',name:xhs?'独立图片':'D 盘底图',action:hasTask?'nodefull:6':'start:config',stage:6,tone:'material',kind:'compact',height:64,detail:xhs?'小红书独立目录':'原声静音',tag:'素材'},
  {id:'assetReaction',name:xhs?'人物与标记':(task?.script?.entry||'角色绿幕'),action:!hasTask?'start:config':xhs?'nodefull:6':'asset:绿幕',stage:6,tone:'material',kind:'compact',height:64,detail:xhs?'人物绑定 · 标记位置':'按剧本 · 覆盖片尾',tag:xhs?'图文':'绿幕'},
  {id:'assetAudio',name:xhs?'禁止音效轨':'独立音效匹配',action:xhs?'nodefull:6':'audio',stage:6,tone:'material',kind:'compact',height:64,detail:xhs?'本路线不生成音频':'静音与卡点',tag:xhs?'硬规则':'音效'},
  {id:'quality',name:'自动质检',action:'nodefull:7',stage:7,tone:'quality',kind:'large',height:126,detail:'本地机器规则 + AI 结构化复核',tag:'自动质检'},
  {id:'render',name:'剪辑渲染',action:'nodefull:8',stage:8,tone:'render',kind:'medium',height:76,detail:xhs?'成图检查 · 标记检查':'抽帧识别 · 分段实听',tag:'本地验片'},
  {id:'review',name:'手机预检',action:'nodefull:9',stage:9,tone:'review',kind:'large',height:104,detail:'1 号机 · 只读检查',tag:'不下发'},
  {id:'publish',name:'发布回传',action:'feedback',stage:10,tone:'publish',kind:'compact',height:54,detail:'等待平台回执',tag:'未发布'}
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

(()=>{
const routeOf=window.HIDFlow22.routeOf;
// The production diagram uses only applicable lanes. Old topology remains for legacy clients.
function production(task){
 const route=routeOf(task),photo=route==='xhs',nodes=[],edges=[];
 function node(id,name,stage,y=50,scope=[],icon=''){
  nodes.push({id,name,stage,y,action:'inspect:'+id,selected:!!route&&(!scope.length||scope.includes(route)),icon})
 }
 node('start','任务',1);
 node('douyin','抖音',2,34,['bgo','ktv']);node('xhs','小红书',2,73,['xhs']);
 node('bgo','BGO',3,20,['bgo']);node('ktv','商务 KTV',3,47,['ktv']);node('photo','选图',3,73,['xhs']);
 node('copy',photo?'配文':'文案',4);node('story',photo?'图文编排':'分镜',5);
 const groups=photo?[['assetBase','原图'],['assetReaction','双标记']]:[['assetBase','底图'],['assetReaction','绿幕'],['assetAudio','音效']];
 if(!route)node('material','素材匹配',6);
 else groups.forEach(([id,label],i)=>node(id,label,6,photo?[34,66][i]:[22,50,78][i]));
 node('quality','自动检查',7);node('render',photo?'成图验收':'合成验片',8);
 node('review','预检执行',9);node('publish','发布回执',10);
 const link=(a,...list)=>list.forEach(b=>edges.push([a,b]));
 link('start','douyin','xhs');link('douyin','bgo','ktv');link('xhs','photo');
 for(const id of ['bgo','ktv','photo'])link(id,'copy');
 link('copy','story');
 for(const g of nodes.filter(n=>n.stage===6)){link('story',g.id);link(g.id,'quality')}
 link('quality','render');link('render','review');link('review','publish');
 return {nodes,edges,route}
}
function faultTarget(task,step){
 const a=task?.auto||{},reason=[a.failure?.message,a.error,a.retry_history?.at(-1)?.message,task?.reason].filter(Boolean).join(' ');
 if(!step||step>=9)return 0;
 if(step<=3)return step;
 if(step===4)return 4;
 if(step===5)return /文案|台词|标题/.test(reason)?4:5;
 if(step===6)return 6;
 if(/标记|素材|授权|绿幕|音效|底图/.test(reason))return 6;
 if(/文案|台词|标题|正文/.test(reason))return 4;
 if(/分镜|时间线/.test(reason))return 5;
 return step===7?6:8
}
window.HIDFlow22.production=production;
window.HIDFlow22.faultTarget=faultTarget;

})();
