import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../../static/hid-flow22-core.js',import.meta.url),'utf8');
const context={window:{}};vm.runInNewContext(source,context);const core=context.window.HIDFlow22;
const front=fs.readFileSync(new URL('../../static/hid-flow17.js',import.meta.url),'utf8');
const task=(platform='dy',board='BGO')=>({platform,board,auto:{enabled:true,status:'running',step:6}});
const routes=[null,task(),task('dy','商务KTV'),task('xhs','BGO')];

test('every visible module is reachable from start and can reach the real receipt',()=>{
 for(const current of routes){
  const nodes=core.topology(current);assert.equal(nodes.length,18);
  assert.equal(new Set(nodes.map(n=>n.id)).size,nodes.length);
  assert.deepEqual([...core.validate(nodes)],[]);
  assert.equal(nodes.some(n=>n.id==='platform'||n.name==='平台选择'),false);
 }
});

test('Douyin opens only the BGO or KTV second page and renders the selected business',()=>{
 const bgo=core.topology(task()),ktv=core.topology(task('dy','商务KTV'));
 assert.equal(bgo.find(n=>n.id==='douyin').action,'douyin:routes');
 assert.equal(bgo.find(n=>n.id==='routeBase').name,'酒吧底图');
 assert.equal(bgo.find(n=>n.id==='routeScript').name,'排练场景剧本');
 assert.equal(ktv.find(n=>n.id==='routeBase').name,'包房底图');
 assert.equal(ktv.find(n=>n.id==='routeScript').name,'包房场景剧本');
 assert.equal(ktv.find(n=>n.id==='xhsPost').action,'xhs:route');
 assert.equal(ktv.find(n=>n.id==='xhsMark').action,'xhs:route');
 const planned=core.topology({...task(),script:{form:'双人情感剧',actors:['新人','搭档'],entry:'同时同框'}});
 assert.equal(planned.find(n=>n.id==='routeScript').name,'双人情感剧');
 assert.equal(planned.find(n=>n.id==='assetReaction').name,'同时同框');
 const picker=front.match(/function douyinRoutes\(\)\{([\s\S]*?)\n\}/)?.[1]||'';
 assert.match(picker,/routeCard\('dy','BGO'\)/);assert.match(picker,/routeCard\('dy','商务KTV'\)/);assert.doesNotMatch(picker,/routeCard\('xhs'/);
});

test('XHS converges through its own image and marker modules without Douyin audio',()=>{
 const nodes=core.topology(task('xhs','BGO'));
 assert.equal(nodes.find(n=>n.id==='xhs').action,'xhs:route');
 assert.equal(nodes.find(n=>n.id==='assetBase').name,'独立图片');
 assert.equal(nodes.find(n=>n.id==='assetReaction').name,'人物与标记');
 assert.equal(nodes.find(n=>n.id==='assetAudio').name,'禁止音效轨');
 assert.equal(nodes.some(n=>n.action==='asset:绿幕'||n.action==='audio'),false);
 assert.equal(nodes.find(n=>n.id==='material').detail.includes('无音轨'),true);
 assert.equal(nodes.find(n=>n.id==='routeBase').action,'douyin:routes');
 assert.equal(nodes.find(n=>n.id==='routeScript').action,'douyin:routes');
});

test('every visible node action has a concrete frontend dispatcher',()=>{
 const handlers={start:"if(k==='start'&&v==='config')",douyin:"if(k==='douyin'&&v==='routes')",xhs:"if(k==='xhs'&&v==='route')",nodefull:"if(k==='nodefull')",ai:"if(k==='ai')",asset:"if(k==='asset')",audio:"if(k==='audio')",feedback:"if(k==='feedback')"};
 for(const current of routes)for(const n of core.topology(current)){
  const command=n.action.split(':')[0];assert.ok(handlers[command],n.id+' missing handler registry');assert.ok(front.includes(handlers[command]),n.id+' missing concrete dispatcher '+n.action);
 }
 assert.ok(front.includes("if(k==='inspect')"));
 for(const t of routes){
   const {nodes,edges}=core.production(t);
   assert.deepEqual([...core.validate(nodes,edges)],[]);
   assert.equal(new Set(nodes.map(n=>n.action)).size,nodes.length);
   assert.deepEqual([...new Set(nodes.map(n=>n.stage))],[1,2,3,4,5,6,7,8,9,10]);
   for(const [a,b] of edges)assert.equal(nodes.find(n=>n.id===a).stage+1,nodes.find(n=>n.id===b).stage);
   assert.equal(nodes.some(n=>n.id==='ai'),false);
   if(t?.platform==='xhs'){assert.equal(nodes.some(n=>n.id==='assetAudio'),false);assert.ok(nodes.some(n=>n.name==='双标记'))}
 }
 assert.ok(front.includes("if(k==='checkpoint')return checkpoint()"));
});

test('failure and rework still target the actual functional modules',()=>{
 assert.equal(core.stageNodeId(7,'bgo'),'quality');assert.equal(core.stageNodeId(6,'bgo'),'material');
 assert.equal(core.stageNodeId(4,'xhs'),'copy');assert.equal(core.stageNodeId(8,'xhs'),'render');
 assert.equal(core.stageNodeId(9,'ktv'),'review');assert.equal(core.stageNodeId(10,'ktv'),'publish');
 assert.ok(front.includes('window.HIDFlow22.faultTarget(t,src)'));
 assert.equal(core.faultTarget({auto:{error:'正文过长'}},7),4);
 assert.equal(core.faultTarget({auto:{error:'标记错误'}},7),6);
 assert.equal(core.faultTarget({},10),0);
});

test('adaptive shell removes the duplicate rail and provides the complete console dock',()=>{
 const draw=front.match(/function draw\(\)\{([\s\S]*?)\nfunction fit/)[1];
 assert.doesNotMatch(draw,/\+rail\(\)/);
 assert.ok(draw.includes('wrunconsole'));assert.ok(draw.includes('wmodulerow'));
 assert.ok(draw.includes("btn('返回中控','exit'"));
 assert.ok(front.includes("if(k==='exit')"));
 assert.ok(draw.includes("btn('更多工具','hub:more')"));assert.ok(front.includes("['使用说明','help']"));
 assert.ok(draw.includes('</svg></div></div></div>'));assert.ok(!draw.includes('wf-head'));
 const css=fs.readFileSync(new URL('../../static/hid-flow17.css',import.meta.url),'utf8');
 assert.ok(css.includes('#hid-line.wf-on #w17{position:fixed;inset:0'));
 assert.ok(css.includes('#wboard .wflow.branch22{width:100%;min-width:0;min-height:0'));
 assert.ok(!front.includes('Math.max(740,innerHeight-top-12)'));
});

test('F22.2 keeps module colors, separates the right rail and persists calm background mode',()=>{
 const css=fs.readFileSync(new URL('../../static/hid-flow17.css',import.meta.url),'utf8');
 assert.ok(css.includes('.branch22 .wflow-node.done{border-color:color-mix(in srgb,var(--module) 68%,#48d7b4)'));
 assert.ok(css.includes('.branch22 .wflow-node.done:before{background:var(--module)}'));
 assert.ok(css.includes('.f-assetBase,#wboard .branch22 .f-assetReaction,#wboard .branch22 .f-assetAudio{left:81.8%;width:7.4%}'));
 assert.ok(css.includes('.f-quality{top:24%}'));
 assert.ok(css.includes('.f-review{top:68%}'));
 assert.ok(css.includes('#hid-line.wf-on #wboard.low-sat{'));
 assert.ok(front.includes("localStorage.setItem('hid.flow.saturation'"));
 assert.ok(front.includes("if(k==='background')"));
 assert.ok(front.includes("btn(lowSat?'背景：低饱和':'背景：标准'"));
});
