'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {warmedUp, resetMemory} = require('./live-sandbox-memory.cjs');

const row = (all, renderer = all) => ({lowest: all === null ? {all: null} : {renderer, all}});
const level = n => Array.from({length: n}, () => row(840));

test('ten counted Resets are judged over the step from the warm-up to the tenth', () => {
  const flat = resetMemory(row(840), level(10));
  assert.deepEqual([flat.verdict, flat.growth.all.worstTen, flat.growth.all.perTen], ['PASS', 0, 0]);
  const rising = resetMemory(row(800), Array.from({length: 10}, (_, i) => row(800 + 20 * (i + 1))));
  assert.deepEqual([rising.verdict, rising.growth.all.worstTen], ['FAIL', 200]);
});

test('a warm-up or a Reset whose memory was not read leaves the measure NOT MEASURED, never zero', () => {
  for (const [warm, rows] of [[row(null), level(20).map(() => row(null))], [row(null), level(20)], [row(840), [...level(19), row(null)]], [row(840), [...level(9), {}]],
    [row(840), []], [row(840), [...level(9), row(NaN)]]]) {
    const result = resetMemory(warm, rows);
    assert.deepEqual([result.verdict, result.growth], ['NOT MEASURED', null]);
  }
  assert.equal(warmedUp(level(9), 20), false);
  assert.equal(warmedUp(level(10), 20), true);
  assert.equal(warmedUp(Array.from({length: 10}, (_, i) => row(800 + 10 * i)), 20), false);
  assert.equal(warmedUp([row(null)], 20), true);   // unread memory does not buy more Resets
});
