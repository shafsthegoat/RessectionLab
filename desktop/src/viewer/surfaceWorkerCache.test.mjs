import test from 'node:test';
import assert from 'node:assert/strict';
import {CachedSequentialWorker, requestDigest} from './surfaceWorkerCache.ts';

const mapStore = () => { const map = new Map(); return {map, get: async k => map.get(k), put: async (k, v) => { map.set(k, v); }}; };

/** A stateful fake worker: it answers each request with the running sum of every value it has received. */
function fakeWorker() {
  const received = [];
  let total = 0;
  const worker = {onmessage: null, onerror: null, terminate() {},
    postMessage(data) { received.push(data); total += data.value ?? 0; queueMicrotask(() => worker.onmessage?.({data: {jobId: data.jobId, total}})); }};
  return {worker, received};
}

test('a request digest covers array bytes and every field', async () => {
  const a = await requestDigest({mask: new Uint8Array([1, 2]), k: 1}, 'w-abcdefgh.js');
  assert.equal(a, await requestDigest({k: 1, mask: new Uint8Array([1, 2])}, 'w-abcdefgh.js'));
  assert.notEqual(a, await requestDigest({mask: new Uint8Array([1, 3]), k: 1}, 'w-abcdefgh.js'));
  assert.notEqual(a, await requestDigest({mask: new Uint8Array([1, 2]), k: 2}, 'w-abcdefgh.js'));
  assert.notEqual(a, await requestDigest({mask: new Uint8Array([1, 2]), k: 1}, 'w-zzzzzzzz.js'));
});

test('a stateful worker answers repeats from the cache and is caught up before its first miss', async () => {
  const store = mapStore();
  const run = async values => {
    const {worker, received} = fakeWorker(), cached = new CachedSequentialWorker(worker, 'model-abcdefgh.js', store), replies = [];
    cached.onmessage = event => replies.push(event.data.total);
    for (const [i, value] of values.entries()) { cached.postMessage({jobId: i + 1, value}); await cached.settled(); }
    return {replies, received, cached};
  };
  const first = await run([1, 2, 3]);
  assert.deepEqual(first.replies, [1, 3, 6]);
  assert.equal(first.cached.misses, 3);
  // Same history: every reply from the cache, nothing sent to the real worker.
  const again = await run([1, 2, 3]);
  assert.deepEqual(again.replies, [1, 3, 6]);
  assert.equal(again.cached.hits, 3); assert.equal(again.received.length, 0);
  // A new request after cached ones: the real worker first receives the skipped history (replies discarded).
  const extended = await run([1, 2, 3, 10]);
  assert.deepEqual(extended.replies, [1, 3, 6, 16]);
  assert.deepEqual(extended.received.map(r => r.value), [1, 2, 3, 10]);
  // A different history does not reuse a later state.
  const changed = await run([5, 2]);
  assert.deepEqual(changed.replies, [5, 7]);
});
