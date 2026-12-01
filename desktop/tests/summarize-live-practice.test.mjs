import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';

const script = fileURLToPath(new URL('../scripts/summarize-live-practice.mjs', import.meta.url));
const position = z => [0, 0, z];
const tool = z => ({position: position(z), quaternion: [0, 0, 0, 1]});

function summarize(input, revisions, states, simulatedPerWallSecond) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rslab-summary-'));
  try {
    const shown = states.map(({z, fenceAt}, quantum) => ({loopId: 'gesture', quantum, stateId: `state-${quantum}`, fenceAt, tool: tool(z)}));
    const quanta = states.map(({seq, start, status = 'accepted', operation = input.operation}, quantum) => ({
      quantum, inputSeq: seq, startEpochMs: start + 1000, operation, status,
    }));
    const receipt = {continuous: true, passed: true, clock: {offset: 1000}, loops: [{requestId: 'gesture', quanta}],
      manipulation: [{kind: 'cusa', slot: 'right', initial: {tools: {right: tool(0)}}, shown, loopIds: ['gesture'],
        revisions: revisions.map(({seq, at, target}) => ({loopId: 'gesture', seq, at,
          intent: {target: {position: position(target)}, apply: input.operation === 'apply'}})),
        commanded: [input], inputs: [input], focus: {focused: true}, finalStateShown: true,
        rendering: {gpuMs: [], frameIntervalsMs: []}, physics: {simulatedPerWallSecond},
        delivery: {sent: shown.length, fenced: shown.length}}]};
    fs.writeFileSync(path.join(dir, 'live.json'), JSON.stringify(receipt));
    return JSON.parse(execFileSync(process.execPath, [script, dir], {encoding: 'utf8'}))[0].manipulation.strokes[0];
  } finally {
    fs.rmSync(dir, {recursive: true, force: true});
  }
}

test('a reversal can be visible before the tool crosses its pre-input pose', () => {
  const result = summarize({name: 'reverse', operation: 'move', eventAt: 100, inputToVisibleMs: 50, fenceAt: 150}, [
    {seq: 1, at: 80, target: 2}, {seq: 2, at: 105, target: 1}, {seq: 3, at: 120, target: 0},
  ], [
    {seq: 1, start: 82, z: 1, fenceAt: 95},
    {seq: 1, start: 96, z: 1.45, fenceAt: 110},
    {seq: 2, start: 115, z: 1.25, fenceAt: 126},
    {seq: 3, start: 135, z: .85, fenceAt: 150},
  ]);
  assert.equal(result.inputToVisibleMs.p95, 50);
  assert.equal(result.firstDirectionalInputToVisibleMs.p95, 26);
  assert.equal(result.preInputPoseCrossingMs.p95, 50);
  assert.equal(result.inputToDispatchMs.p95, 5);
  assert.equal(result.inputToFirstSampleMs.p95, 15);
  assert.equal(result.pairedInputs[0].firstDirectionalStateId, 'state-2');
  assert.equal(result.pairedInputs[0].preInputPoseCrossingStateId, 'state-3');
  assert.equal(result.gates.atLeastRealtimeSimulation, false);
});

test('the first accepted stationary apply is visible without a pose crossing', () => {
  const result = summarize({name: 'act', operation: 'apply', eventAt: 100, inputToVisibleMs: 45, fenceAt: 145}, [
    {seq: 1, at: 105, target: 0},
  ], [
    {seq: 1, start: 108, z: 0, fenceAt: 120, status: 'rejected'},
    {seq: 1, start: 130, z: 0, fenceAt: 145},
  ], 1);
  assert.equal(result.inputToFirstSampleMs.p95, 8);
  assert.equal(result.firstDirectionalInputToVisibleMs.p95, 45);
  assert.equal(result.preInputPoseCrossingMs.n, 0);
  assert.equal(result.pairedInputs[0].firstDirectionalStateId, 'state-1');
  assert.equal(result.gates.atLeastRealtimeSimulation, true);
});

test('a numbered wheel withdrawal resolves the first accepted retreat from a stationary grip', () => {
  const result = summarize({name: 'grip-withdraw-2', operation: 'move', eventAt: 100}, [
    {seq: 1, at: 80, target: -.25}, {seq: 2, at: 106, target: -.5},
  ], [
    {seq: 1, start: 90, z: -.25, fenceAt: 95},
    {seq: 2, start: 110, z: -.25, fenceAt: 119},
    {seq: 2, start: 125, z: -.5, fenceAt: 136},
  ]);
  assert.equal(result.pairedInputs[0].name, 'grip-withdraw-2');
  assert.equal(result.pairedInputs[0].firstDirectionalStateId, 'state-2');
  assert.equal(result.firstDirectionalInputToVisibleMs.p95, 36);
});
