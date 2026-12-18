(()=>{
'use strict';
const ROUTES={bgo:{label:'抖音 BGO',detail:'夜场情境 · 我／姐妹双角色'},ktv:{label:'商务 KTV',detail:'商务包房 · 独立话术目录'},xhs:{label:'小红书',detail:'独立图文 · 禁止音效轨'}};
const clamp=n=>Math.max(1,Math.min(10,Number(n)||1));
const routeOf=task=>task?.platform==='xhs'?'xhs':task?.platform==='dy'&&task?.board==='商务KTV'?'ktv':task?.platform==='dy'?'bgo':'';
const retryTarget=step=>step<=5?4:step<=7?6:step===8?8:9;
function failureStep(task){
 const a=task?.auto||{},history=a.retry_history||[];
 return clamp(a.failure?.step||history.at(-1)?.step||a.step||1);
}
function view(task,manualCurrent=1,manualHold=false){
 const states=Array(10).fill('idle'),route=routeOf(task),a=task?.auto;
 let failedStep=0,target=0,current=1,active=false,progress=0;
 if(!task){states[0]='ready';return{states,route,failedStep,target,current,active,progress,attempt:0,maxAttempts:0,status:'empty'}}
 if(a?.enabled){
  const status=a.status||'queued',step=clamp(a.step);active=['queued','running','retrying'].includes(status);progress=Math.max(0,Math.min(100,Number(a.progress)||0));
  if(['completed','awaiting_review'].includes(status)){states.fill('done');current=10;progress=100}
  else if(['failed','blocked','retrying'].includes(status)){
   failedStep=failureStep(task);target=retryTarget(failedStep);current=failedStep;
   for(let n=1;n<failedStep;n++)states[n-1]='done';states[failedStep-1]='fault'
  }else if(['paused','manual','cancelled'].includes(status)){
   current=step;for(let n=1;n<step;n++)states[n-1]='done';states[step-1]='hold'
  }else{
   current=a.phase==='completed'&&step<10?step+1:step;
   for(let n=1;n<current;n++)states[n-1]='done';states[current-1]='active'
  }
  return{states,route,failedStep,target,current,active,progress,attempt:Number(a.attempt)||1,maxAttempts:Number(a.max_attempts)||4,status}
 }
 current=clamp(manualCurrent);progress=Math.max(0,Math.min(100,(current-1)*10));
 for(let n=1;n<current;n++)states[n-1]='done';states[current-1]=manualHold?'fault':'current';
 if(manualHold){failedStep=current;target=retryTarget(current)}
 return{states,route,failedStep,target,current,active:false,progress,attempt:0,maxAttempts:0,status:task.state||'manual'}
}
function errorView(error,task){
 const a=task?.auto||{},status=a.status||'';
 let rework='否：本次页面或接口错误没有自动创建返工。';
 if(status==='retrying')rework='是：自动返工已启动，第 '+(a.attempt||1)+' / '+(a.max_attempts||4)+' 次尝试；路径以红色返工线为准。';
 else if(['failed','blocked'].includes(status))rework='否：自动重试已耗尽或任务受阻，已进入失败队列；需人工核实后点击“重新自动跑”。';
 else if(['queued','running'].includes(status))rework='待确认：自动任务仍在运行，刷新后按持久化状态判断是否返工。';
 return{endpoint:error?.endpoint||'页面逻辑 / 非 HTTP 接口',httpStatus:error?.httpStatus||'—',message:String(error?.message||error||'未知错误'),rework}
}
window.HIDFlow21={ROUTES,routeOf,retryTarget,failureStep,view,errorView};
})();
