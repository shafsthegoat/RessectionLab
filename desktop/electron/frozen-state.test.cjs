'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {requestKey, writeBundle, readManifest, mutates, SCHEMA, LABEL} = require('./frozen-state.cjs');
const {createFrozenBridge} = require('./frozen-bridge.cjs');
const {BridgeTrace, freezeTrace, checkLook, compareBitmaps, sideBySide} = require('./frozen-studio-lib.cjs');

const temp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'frozen-state-'));
const descriptor = (file, bytes) => ({path: file, dtype: 'uint8', shape: [bytes.length], byteLength: bytes.length, byteOrder: 'little', order: 'C', sha256: 'x'});

test('a request key ignores file paths, request ids and key order', () => {
  assert.equal(requestKey('loadCase', {path: '/a/b.ressectionlab'}), requestKey('loadCase', {path: '/c/d.ressectionlab'}));
  assert.equal(requestKey('surgicalRehearsal', {command: 'seek', position: 3, caseHash: 'h'}), requestKey('surgicalRehearsal', {caseHash: 'h', position: 3, command: 'seek'}));
  assert.notEqual(requestKey('surgicalRehearsal', {command: 'seek', position: 3}), requestKey('surgicalRehearsal', {command: 'seek', position: 4}));
  assert.ok(mutates('surgicalRehearsal', {command: 'step'}) && mutates('saveCase', {}) && !mutates('surgicalRehearsal', {command: 'seek'}) && !mutates('surgicalRehearsal', {}));
});

test('a bundle round-trips: the stand-in bridge answers recorded requests verbatim with the same array bytes', () => {
  const live = temp(), bundle = temp(), transfer = temp();
  const bytes = Buffer.from([1, 2, 3, 250]), file = path.join(live, 'a.bin');
  fs.writeFileSync(file, bytes);
  const result = {caseHash: 'h', view: {stateId: 's', mesh: descriptor(file, bytes)}, list: [1, {k: 2}]};
  writeBundle(bundle, {caseHash: 'h', stateId: 's', position: 7, sceneId: 'scene', implementation: null, provenance: 'test'},
    [{op: 'loadCase', args: {path: file}, events: [{id: 'x', event: 'started'}, {id: 'x', event: 'progress', progress: {fraction: .5}}, {id: 'x', event: 'result', result}]}]);
  const manifest = readManifest(bundle);
  assert.equal(manifest.schema, SCHEMA); assert.equal(manifest.label, LABEL); assert.equal(manifest.position, 7);
  assert.ok(fs.existsSync(path.join(bundle, 'case.ressectionlab')));
  const out = [];
  const bridge = createFrozenBridge({bundle, transferDir: transfer, write: e => out.push(e)});
  bridge.answer({id: 'r1', op: 'loadCase', args: {path: '/elsewhere/case.ressectionlab'}});
  assert.deepEqual(out.map(e => e.event), ['started', 'result']); // replay progress is not part of a state
  const reply = out.at(-1);
  assert.equal(reply.id, 'r1');
  assert.ok(reply.result.view.mesh.path.startsWith(transfer + path.sep));
  assert.deepEqual(fs.readFileSync(reply.result.view.mesh.path), bytes);
  assert.deepEqual({...reply.result, view: {...reply.result.view, mesh: {...reply.result.view.mesh, path: file}}}, result);
  out.length = 0;
  bridge.answer({id: 'r2', op: 'surgicalRehearsal', args: {command: 'step', caseHash: 'h'}});
  assert.equal(out.at(-1).error.code, 'FROZEN_STATE_READ_ONLY');
  bridge.answer({id: 'r3', op: 'surgicalRehearsal', args: {command: 'seek', position: 2, caseHash: 'h'}});
  assert.equal(out.at(-1).error.code, 'FROZEN_STATE_NOT_RECORDED');
  assert.equal(bridge.misses.length, 1);
  assert.equal(bridge.answer({id: 'r4', op: 'shutdown', args: {}}), 'shutdown');
});

test('a recorded trace keeps only completed results, the latest per request, and carries its arrays', () => {
  const live = temp(), store = temp(), bundle = temp();
  const file = path.join(live, 'v.bin'); fs.writeFileSync(file, Buffer.from([9, 9]));
  const trace = new BridgeTrace(store);
  trace.request({id: 'a', op: 'surgicalRehearsal', args: {command: 'inspect', caseHash: 'h'}});
  trace.event({id: 'a', event: 'started'});
  trace.event({id: 'a', event: 'result', result: {position: 9, view: {stateId: 'end', data: descriptor(file, [9, 9])}}});
  fs.rmSync(file); // the bridge prunes its transfers; the trace already holds the bytes
  trace.request({id: 'b', op: 'surgicalRehearsal', args: {command: 'seek', position: 3, caseHash: 'h'}});
  trace.event({id: 'b', event: 'error', error: {code: 'TIMEOUT'}});
  trace.request({id: 'c', op: 'surgicalRehearsal', args: {caseHash: 'h', command: 'inspect'}});
  trace.event({id: 'c', event: 'result', result: {position: 9, view: {stateId: 'end2'}}});
  assert.equal(trace.latest('surgicalRehearsal', 'inspect').view.stateId, 'end2');
  const manifest = freezeTrace(trace, bundle, {caseHash: 'h', stateId: 'end2', position: 9, provenance: 'test'});
  assert.equal(manifest.replies.length, 1);
  assert.equal(manifest.replies[0].events.at(-1).result.view.stateId, 'end2');
  const out = [];
  createFrozenBridge({bundle, transferDir: temp(), write: e => out.push(e)}).answer({id: 'q', op: 'surgicalRehearsal', args: {command: 'inspect', caseHash: 'h'}});
  assert.equal(out.at(-1).result.view.stateId, 'end2');
});

test('looks are checked and matched images compare pixel by pixel', () => {
  assert.throws(() => checkLook({name: 'x', action: 1, focus: [0, 0], angleDeg: 0, azimuthDeg: 0, fieldMm: 1}), /focus/);
  assert.throws(() => checkLook({name: 'x', action: 1, focus: [0, 0, 0], angleDeg: 0, azimuthDeg: 0, fieldMm: 1, colour: 1}), /Unknown/);
  const a = Buffer.alloc(2 * 2 * 4, 100), b = Buffer.from(a);
  b[4] = 160; // one pixel's blue channel
  b[8] = 101; // within the threshold
  const result = compareBitmaps(a, b, 2, 2);
  assert.equal(result.changed, 1); assert.equal(result.fraction, .25); assert.equal(result.maxDelta, 60);
  assert.equal(result.diff[4 + 2] > 96, true);
  const side = sideBySide([a, b, result.diff], 2, 2);
  assert.equal(side.width, 3 * 2 + 2 * 6); assert.equal(side.bitmap.length, side.width * 2 * 4);
});
