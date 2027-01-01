import test from 'node:test';
import assert from 'node:assert/strict';
import {MembraneFit, MembraneWorker, detachedPart} from './membraneFit.ts';
import {SheetPieces, stationaryDura} from './retainedLeaf.ts';
import {guideSheet} from './retainedNormals.ts';

const size = [48, 48, 20], I = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]];
const at = (x, y, z) => (48 * x + y) * 20 + z, height = (x, y) => Math.round(6 + .004 * ((x - 24) ** 2 + (y - 24) ** 2));
const keys = [];
for (let x = 1; x < 47; x++) for (let y = 1; y < 47; y++) keys.push(at(x, y, height(x, y)));
keys.sort((a, b) => a - b);
const guide = {positions: new Float32Array(3 * 2116), normals: new Float32Array(3 * 2116)};
for (let x = 1, i = 0; x < 47; x++) for (let y = 1; y < 47; y++, i++) { guide.positions.set([x, y, height(x, y)], 3 * i); guide.normals.set([-.008 * (x - 24), -.008 * (y - 24), 1], 3 * i); }
const without = lost => Uint8Array.from(keys, k => lost.includes(k) ? 0 : 1);
const same = (a, b) => { for (const name of ['positions', 'normals', 'indices', 'cells', 'faceCells']) assert.deepEqual(a[name], b[name], name); };
const losses = [[28, 24], [28, 25], [29, 24], [19, 21]].map(([x, y]) => at(x, y, height(x, y)));

test('the worker fits the very surface the page fits, edit by edit', () => {
  const made = new MembraneFit({keys: Int32Array.from(keys), shape: size, affine: I, guide});
  const held = new SheetPieces(), live = new Uint8Array(48 * 48 * 20).fill(0), finish = part => guideSheet(part, guide);
  for (let n = 0; n <= losses.length; n++) {
    const now = without(losses.slice(0, n));
    keys.forEach((k, i) => { live[k] = now[i]; });
    const {part, transfer} = detachedPart(made.fit(now));
    same(part, stationaryDura(keys, live, size, I, held, finish));
    assert.equal(new Set(transfer).size, 5);
  }
});

/** A worker that answers when told to. */
function controlled() {
  let fit;
  const inbox = [], worker = {postMessage: data => { if ('keys' in data) fit = new MembraneFit(data); else inbox.push(data); }, terminate() {},
    answer() { const {seq, live} = inbox.shift(); worker.onmessage({data: {seq, part: seq > 1 ? detachedPart(fit.fit(live)).part : void fit.fit(live), ms: 1}}); }, inbox};
  return worker;
}
test('only the surface of the newest edit arrives, and only edits are waited for', () => {
  const worker = controlled(), parts = [];
  const end = new MembraneWorker({keys: Int32Array.from(keys), shape: size, affine: I, guide}, without([]), part => parts.push(part), () => worker);
  assert.equal(end.pending, false, 'what is drawn already is not waited for');
  assert.equal(end.ready, false);
  worker.answer();
  assert.ok(end.ready && !end.pending && !parts.length);
  end.request(without(losses.slice(0, 1)));
  end.request(without(losses.slice(0, 2)));
  end.request(without(losses.slice(0, 3)));
  assert.ok(end.pending);
  worker.answer();
  assert.ok(end.pending && !parts.length, 'a surface between two edits is not drawn');
  worker.answer();
  assert.ok(!end.pending && !worker.inbox.length);
  assert.equal(parts.length, 1);
  // The fits the worker made: what was drawn, the first edit, the newest.
  const page = new MembraneFit({keys: Int32Array.from(keys), shape: size, affine: I, guide});
  for (const n of [0, 1, 3]) page.fit(without(losses.slice(0, n)));
  same(parts[0], page.fit(without(losses.slice(0, 3))));
});
test('a fit the page took over, or a worker that fails, is never drawn or waited for', () => {
  const worker = controlled(), parts = [];
  const end = new MembraneWorker({keys: Int32Array.from(keys), shape: size, affine: I, guide}, without([]), part => parts.push(part), () => worker);
  worker.answer();
  end.request(without(losses.slice(0, 1)));
  end.forget();
  assert.equal(end.pending, false);
  worker.answer();
  assert.equal(parts.length, 0);
  end.request(without(losses.slice(0, 2)));
  worker.onerror();
  assert.ok(end.failed && !end.pending);
  assert.deepEqual(parts, [undefined], 'the page is told to fit the surface it still owes');
});

test('a silent worker hands the fit to the page without another edit', async () => {
  const worker = controlled(), parts = [];
  const end = new MembraneWorker({keys: Int32Array.from(keys), shape: size, affine: I, guide}, without([]), part => parts.push(part), () => worker);
  worker.answer();
  end.request(without(losses.slice(0, 1)));
  await new Promise(done => setTimeout(done, 300));
  assert.deepEqual(parts, [undefined]);
  assert.equal(end.pending, false);
  worker.answer();
  assert.equal(parts.length, 1, 'its late answer is not drawn');
  end.request(without(losses.slice(0, 2)));
  worker.answer();
  await new Promise(done => setTimeout(done, 300));
  assert.equal(parts.length, 2, 'an answer in time ends the wait');
});
