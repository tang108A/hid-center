import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../../static/hid-flow21-core.js',import.meta.url),'utf8');
const context={window:{}};vm.runInNewContext(source,context);const core=context.window.HIDFlow21;
const auto=(status,extra={})=>({platform:'dy',board:'BGO',state:'机器质检中',auto:{enabled:true,status,step:7,phase:'entered',progress:60,attempt:1,max_attempts:4,...extra}});

test('idle and completed views use real 01-10 node states',()=>{
 const empty=core.view(null);assert.equal(empty.states[0],'ready');assert.equal(empty.states.slice(1).every(x=>x==='idle'),true);
 const done=core.view(auto('completed',{step:10,phase:'completed',progress:100}));
 assert.equal(done.states.slice(0,8).every(x=>x==='done'),true);assert.equal(done.progress,80);
 assert.equal(done.states[9],'idle');
 for(const state of ['prepared','unknown','submitted','simulated','failed'])assert.ok(core.view({...auto('completed'),receipts:[{mode:'live',state}]}).progress<100);
 assert.equal(core.view({...auto('completed'),receipts:[{mode:'dry_run',state:'verified'}]}).progress,80);
 assert.equal(core.view({...auto('completed'),receipts:[{mode:'live',state:'verified'}]}).progress,100);
 assert.equal(core.view({...auto('completed'),result_error:'missing'}).progress,70);assert.equal(done.active,false);
});

test('running and route branches reflect the selected isolated route',()=>{
 const running=core.view(auto('running',{step:6,progress:50}));
 assert.deepEqual(Array.from(running.states),['done','done','done','done','done','active','idle','idle','idle','idle']);
 assert.equal(running.route,'bgo');assert.equal(running.active,true);
 const xhs=core.view({...auto('running'),platform:'xhs',board:'BGO'});assert.equal(xhs.route,'xhs');
 const ktv=core.view({...auto('running'),board:'商务KTV'});assert.equal(ktv.route,'ktv');
});

test('retry and exhausted failures expose a red node and the true rework target',()=>{
 const quality=auto('retrying',{step:1,attempt:2,retry_history:[{attempt:1,step:7,message:'bad asset'}]});
 const retry=core.view(quality);assert.equal(retry.failedStep,7);assert.equal(retry.target,6);assert.equal(retry.states[6],'fault');assert.equal(retry.active,true);
 const render=core.view(auto('failed',{step:8,failure:{step:8},attempt:4}));assert.equal(render.target,8);assert.equal(render.states[7],'fault');assert.equal(render.active,false);
 const copy=core.view(auto('retrying',{step:1,retry_history:[{step:5}]}));assert.equal(copy.target,4);
});

test('API error popup identifies endpoint, status and whether rework started',()=>{
 const error=Error('接口失败：/factory-v6/line/apply · HTTP 503；upstream unavailable');error.endpoint='/factory-v6/line/apply';error.httpStatus=503;
 const retry=core.errorView(error,auto('retrying',{step:1,attempt:2,retry_history:[{attempt:1,step:7}]}));assert.equal(retry.endpoint,'/factory-v6/line/apply');assert.equal(retry.httpStatus,503);assert.match(retry.rework,/^是：/);
 const failed=core.errorView(error,auto('failed',{attempt:4}));assert.match(failed.rework,/^否：自动重试已耗尽/);
 const local=core.errorView(Error('invalid input'),null);assert.equal(local.httpStatus,'—');assert.match(local.rework,/^否：/);
});
