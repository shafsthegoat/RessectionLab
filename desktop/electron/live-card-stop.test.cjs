'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const {cardStop, stopsAt, cardNamesContact} = require('./live-card-stop.cjs');

test('a stop the card cannot give a force for is a stop, never zero, and never a number', () => {
  const unknown = 'stopped on estimated vein against the shaft · force unknown · estimated vein loaded · tolerance UNKNOWN';
  assert.deepEqual(cardStop(unknown), {kind: 'unresolved'});
  assert.equal(stopsAt(unknown, .1), true);
  assert.equal(stopsAt(unknown, 10), true);
  assert.deepEqual(cardStop('Surface 2.0 mm ahead · Stopped on estimated bone at the tip · 0.58 N · tissue 0.01 N'), {kind: 'force', n: .58});
  assert.equal(stopsAt('stopped on estimated bone at the tip, the other instrument against the shaft · 2.1 N together', .1), true);
  assert.equal(stopsAt('stopped on estimated bone at the tip · 0.10 N', .1), true);
  assert.equal(stopsAt('stopped on estimated bone at the tip · 0.09 N', .1), false);
  for (const text of [null, '', 'tissue 0.40 N', 'touching estimated vein against the shaft · force unknown', 'touching estimated bone at the tip · 0.30 N']) {
    assert.deepEqual(cardStop(text), {kind: 'none'}, String(text));
    assert.equal(stopsAt(text, 0), false);
  }
});

test('a contact counts as named only by the contact line, at its own end and by its own kind', () => {
  const vein = {what: 'Vein', kind: 'stiff', part: 'shaft'}, bone = {what: 'Skull cortical bone', kind: 'stiff', part: 'shaft'};
  assert.equal(cardNamesContact('Removed about 1.0 mm³: 1.0 estimated vein.', [vein]), false, 'an earlier removal is not a contact');
  assert.equal(cardNamesContact('stopped on estimated bone at the tip · 0.58 N', [bone]), false, 'the tip is not the shaft');
  assert.equal(cardNamesContact('Surface 6.0 mm ahead · touching estimated bone against the shaft · no load', [bone]), true);
  assert.equal(cardNamesContact('stopped on estimated vein at the tip and against the shaft · 0.50 N', [vein]), true);
  assert.equal(cardNamesContact('touching the other instrument against the shaft · no load', [{what: 'Dural scissors', kind: 'tool', part: 'shaft'}]), true, 'a tool by the query\u2019s kind');
  assert.equal(cardNamesContact('touching assumed folded dura against the shaft · no load', [{what: 'Dural scissors', kind: 'tool', part: 'shaft'}]), false);
  assert.equal(cardNamesContact('touching estimated vessel against the shaft · no load', [vein]), true);
  assert.equal(cardNamesContact('tissue 0.01 N', [{what: 'Cortex', kind: 'soft', part: 'tip'}]), null, 'soft tissue is not named by the card');
  assert.equal(cardNamesContact(null, [vein]), false);
});
