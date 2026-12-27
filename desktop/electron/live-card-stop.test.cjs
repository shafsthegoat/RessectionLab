'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const {cardStop, stopsAt} = require('./live-card-stop.cjs');

test('a stop the card cannot give a force for is a stop, never zero, and never a number', () => {
  const unknown = 'stopped on estimated vein against the shaft · force unknown · estimated vein loaded · tolerance UNKNOWN';
  assert.deepEqual(cardStop(unknown), {kind: 'unresolved'});
  assert.equal(stopsAt(unknown, .1), true);
  assert.equal(stopsAt(unknown, 10), true);
  assert.deepEqual(cardStop('Surface 2.0 mm ahead · Stopped on estimated bone at the tip · 0.58 N · tissue 0.01 N'), {kind: 'force', n: .58});
  assert.equal(stopsAt('stopped on estimated bone at the tip, the other instrument against the shaft · 2.1 N together', .1), true);
  assert.equal(stopsAt('stopped on estimated bone at the tip · 0.09 N', .1), false);
  for (const text of [null, '', 'tissue 0.40 N', 'touching estimated vein against the shaft · force unknown', 'touching estimated bone at the tip · 0.30 N']) {
    assert.deepEqual(cardStop(text), {kind: 'none'}, String(text));
    assert.equal(stopsAt(text, 0), false);
  }
});
