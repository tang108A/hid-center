import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../_internal/static/hid-flow21-core.js',import.meta.url),'utf8');
const context={window:{}};vm.runInNewContext(source,context);const core=context.window.HIDFlow21;
const auto=(status,extra={})=>({platform:'dy',board:'BGO',state:'机器质检中',auto:{enabled:true,status,step:7,phase:'entered',progress:60,attempt:1,max_attempts:4,...extra}});
const trace29=(state,extra={})=>({...auto('completed',{step:10,progress:80}),dispatch29:state,...extra});
test('F29 dispatch separates preparation, verification and evidence',()=>{
 const p=trace29({active:true,phase:'preparing'});
 assert.equal(core.view(p).current,9);
 assert.equal(core.view(p).progress,80);
 assert.ok(core.view(p).active);
 const v=trace29({active:true,phase:'verifying',attempted:true});
 assert.equal(core.view(v).current,10);
 assert.equal(core.view(v).progress,90);
 const stopped=trace29({active:false,phase:'stopped',error:'未进入主页'});
 assert.equal(core.view(stopped).failedStep,9);
 const unknown=trace29({active:false,attempted:true,error:'待核验'},{receipts:[{state:'unknown',mode:'live'}]});
 assert.equal(core.view(unknown).failedStep,10);
 const proof={mode:'live',state:'verified',prepare_only:false,verification_id:77};
 assert.equal(core.view({...v,receipts:[proof]}).progress,100);
 assert.ok(core.view({...v,receipts:[{...proof,prepare_only:true}]}).progress<100);
 assert.ok(core.view(trace29({phase:'verified',proof:77})).progress<100)
});