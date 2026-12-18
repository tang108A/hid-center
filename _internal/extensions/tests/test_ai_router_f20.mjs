import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {webcrypto} from 'node:crypto';
import {performance} from 'node:perf_hooks';

const source = fs.readFileSync(new URL('../../static/hid-agent-model.js', import.meta.url), 'utf8');
const report = {emotion: '笑-憋笑-吃瓜', sound_type: '反应音效', confidence: .9,
  has_voice: false, has_music: false, trim_start: 0, trim_seconds: .3, note: '测试'};
const item = {sha: 'abc123', name: '笑声.wav', duration: .4, local_pass: true,
  full_decode: true, rms_db: -20, peak_db: -2, active_ratio: .8, silence_ratio: .1,
  clipping: false, emotion: '笑-憋笑-吃瓜', sound_type: '反应音效'};
const defaults = {
  copy: {model: 'auto', fallback_model: '', timeout_ms: 35000, max_retries: 1, temperature: .2, prompt_version: 'copy.f20.v1'},
  storyboard: {model: 'auto', fallback_model: '', timeout_ms: 35000, max_retries: 1, temperature: .2, prompt_version: 'storyboard.f20.v1'},
  quality: {model: 'auto', fallback_model: '', timeout_ms: 25000, max_retries: 1, temperature: .1, prompt_version: 'quality.f20.v1'},
  audio_tag: {model: 'bad-model', fallback_model: 'good-model', timeout_ms: 5000, max_retries: 0, temperature: .1, prompt_version: 'audio_tag.f20.v1'}
};

function harness(retries = 0, failConfig = false) {
  const calls = [], runs = new Map(), configs = structuredClone(defaults);
  configs.audio_tag.max_retries = retries;
  const response = (value, status = 200) => ({ok: status < 400, status, json: async () => value});
  const fetch = async (path, options = {}) => {
    path = String(path).replace('http://127.0.0.1:8788/factory-v6/line/ai/', '');
    const body = options.body ? JSON.parse(options.body) : null;
    if (path === 'config' && !body) return response({routes: configs});
    if (path === 'config' && body && failConfig) return response({detail: 'bad config'}, 409);
    if (path === 'run/begin') {
      const old = runs.get(body.idempotency_key);
      if (old?.status === 'succeeded') {
        old.cache_hits++;return response({...old, cached: true, result: old.result, trace: old.trace});
      }
      const run = {run_id: 'run-' + (runs.size + 1), route: body.route, task_id: body.task_id,
        requested_model: body.requested_model, actual_model: body.requested_model,
        prompt_version: body.prompt_version, attempt: 1, status: 'running', cache_hits: 0, trace: []};
      runs.set(body.idempotency_key, run);return response(run);
    }
    if (path === 'run/finish') {
      const run = [...runs.values()].find(x => x.run_id === body.run_id);
      Object.assign(run, body, {actual_model: body.actual_model});return response({...run, cached: false});
    }
    throw Error('unexpected API ' + path);
  };
  const cloud = {
    llm: {chat: {completions: {
      create({model}) {
        return {async *[Symbol.asyncIterator]() {
          calls.push(model);
          if (model === 'bad-model') {const error = Error('模拟上游故障');error.code = 'gateway_upstream_error';throw error;}
          yield {model: 'actual-good', choices: [{delta: {content: JSON.stringify(report)}}]};
          yield {usage: {total_tokens: 12}};
        }};
      }
    }}}
  };
  const context = {window: {HID_CLOUD_PUBLIC_CONFIG: {endpoint: 'local', publishableKey: 'public'},
    WorkBuddyCloud: {createWorkBuddyCloud: () => cloud}}, location: {protocol: 'http:', hostname: '127.0.0.1'},
    fetch, crypto: webcrypto, TextEncoder, performance, AbortController, setTimeout, clearTimeout, console, URL};
  vm.runInNewContext(source, context);
  return {api: context.window.HIDAgentModel, calls, runs, configs};
}

test('failed primary switches to fallback and records both attempts', async () => {
  const h = harness(0), result = await h.api.tagAudio(item);
  assert.deepEqual(h.calls, ['bad-model', 'good-model']);
  assert.equal(result.model, 'actual-good');
  assert.equal(result.audio_listening, false);
  const run = [...h.runs.values()][0];
  assert.equal(run.status, 'succeeded');
  assert.deepEqual(run.trace.map(x => x.status), ['failed', 'succeeded']);
});

test('changing model config creates a fresh idempotency fingerprint', async () => {
  const h = harness(0);
  h.configs.audio_tag.model = 'good-model';h.configs.audio_tag.fallback_model = '';
  await h.api.tagAudio(item);
  h.configs.audio_tag.model = 'other-model';
  await h.api.tagAudio(item);
  assert.deepEqual(h.calls, ['good-model', 'other-model']);
  assert.equal(h.runs.size, 2, 'new model configuration must not reuse the old model result');
});

test('local AI API errors expose exact endpoint and HTTP status to the F21 popup', async () => {
  const h = harness(0, true);
  await assert.rejects(h.api.saveRoutes(h.configs), error => {
    assert.equal(error.endpoint, '/factory-v6/line/ai/config');
    assert.equal(error.httpStatus, 409);
    assert.equal(error.code, 'duplicate_or_conflict');
    return true;
  });
});

test('retry policy runs once before fallback and identical input is cached', async () => {
  const h = harness(1), first = await h.api.tagAudio(item);
  assert.deepEqual(h.calls, ['bad-model', 'bad-model', 'good-model']);
  assert.equal(first.cached, false);
  const second = await h.api.tagAudio(item);
  assert.equal(second.cached, true);
  assert.equal(h.calls.length, 3, 'cached request must not call the external model again');
  assert.equal([...h.runs.values()][0].cache_hits, 1);
});
