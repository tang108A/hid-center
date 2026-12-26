// F31: the browser side must not accept a BGO script that lacks its story facts.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {webcrypto} from 'node:crypto';
import {performance} from 'node:perf_hooks';
const source = fs.readFileSync(new URL('../../static/hid-agent-model.js', import.meta.url), 'utf8');
const route = v => ({model: 'm', fallback_model: '', timeout_ms: 5000, max_retries: 0, temperature: .1, prompt_version: v});
const story30 = {genre: '反讽隐忍', tone: '反讽', source: '真实动物', emotion: '认真转放空', fx_actor: 0, topics: ['一', '二', '三']};
function load(replies) {
  let n = 0;const prompts = [];
  const configs = {copy: route('copy.f31.v1'), storyboard: route('s'), quality: route('q'), audio_tag: route('a')};
  const ok = value => ({ok: true, status: 200, json: async () => value});
  const fetch = async (path, options = {}) => {
    if (String(path).endsWith('config')) return ok({routes: configs});
    const body = JSON.parse(options.body);
    return ok(String(path).endsWith('run/begin') ? {run_id: 'r' + (++n), status: 'running', trace: []} : {...body, cached: false});
  };
  const cloud = {
    auth: {getSession: async () => ({data: {session: {user: {id: 'u'}}}, error: null}), getUser: async () => ({data: {user: {id: 'u'}}, error: null})},
    llm: {models: {list: async () => [{id: 'm'}]}, chat: {completions: {create(input) {
      prompts.push(input.messages);const value = replies.shift();
      return {async *[Symbol.asyncIterator]() {
        if (value instanceof Error) throw value;
        yield {model: 'm', choices: [{delta: {content: typeof value === 'string' ? value : JSON.stringify(value)}}]};yield {usage: {}};
      }};
    }}}}
  };
  const context = {window: {HID_CLOUD_PUBLIC_CONFIG: {endpoint: 'local', publishableKey: 'public'}, WorkBuddyCloud: {createWorkBuddyCloud: () => cloud}},
    location: {protocol: 'http:', hostname: '127.0.0.1'}, fetch, crypto: webcrypto, TextEncoder, performance, AbortController, setTimeout, clearTimeout, console, URL};
  vm.runInNewContext(source, context);return {api: context.window.HIDAgentModel, prompts};
}
const validate = async input => ({copy: {approved: true, issues: [], copy: input.candidate}, storyboard: {approved: true, issues: [], shots: []}, quality: {issues: []}, fixed_preview: []});
const task = board => ({platform: 'dy', board, copy: {}, length: 5.5, split: 2.3});

test('BGO model copy without story facts is refused before a task is created', async () => {
  const h = load([{title: '缺信息'}]);
  await assert.rejects(h.api.generateAll(task('BGO'), null, validate), /BGO 剧本信息/);
});
test('BGO story facts survive and a failed quality role stays degraded', async () => {
  const h = load([{title: '完整', story30}, {shots: []}, Error('质检超时')]);
  const r = await h.api.generateAll(task('BGO'), null, validate);
  assert.equal(JSON.stringify(r.result.copy.copy.story30), JSON.stringify(story30));
  assert.equal(r.degraded.storyboard, '');assert.match(r.degraded.quality, /质检超时/);assert.equal(r.models.quality, undefined);
  assert.match(JSON.stringify(h.prompts[0]), /story30/);
});
test('KTV copy does not need BGO story facts', async () => {
  const h = load([{title: '商务'}, {shots: []}, {issues: []}]);
  assert.equal((await h.api.generateAll(task('商务KTV'), null, validate)).result.copy.copy.title, '商务');
});
test('empty or broken model output never becomes a success', async () => {
  for (const bad of ['', '不是 JSON', Error('登录失效')]) await assert.rejects(load([bad]).api.generateAll(task('BGO'), null, validate), /有效长度|不是JSON|登录失效/);
});
