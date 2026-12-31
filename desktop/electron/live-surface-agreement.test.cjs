'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {agreement} = require('./live-surface-agreement.cjs');

function page(drift = 0) {
  let visits = 0;
  const rays = [{origin: [0, 0, 8], direction: [0, 0, -1]}];
  const events = new EventTarget();
  events.addEventListener('operative-surface-probe', ({detail: q}) => {
    if (q.kind === 'under') q.reply(q.x === 1 ? null : [q.x, q.y, 2]);
    else if (q.kind === 'along') q.reply({distance: q.origin[2], object: '', material: 'vessel'});
  });
  return {out: {}, options: {rays}, q: JSON.stringify,
    camera: async () => ({position: [0, 0, 7 + drift * visits++]}),
    field: async () => ({w: 176, h: 176, left: 0, top: 0}), step: async () => {},
    js: async body => Function('document', 'return ' + body)(events)};
}

test('G19 reads the actual opening, including unpicked pixels and unnamed vessel objects', async () => {
  const ctx = page();
  await agreement(ctx);
  const {grid, registered} = ctx.out.agreement;
  assert.equal(grid.length, 7744);
  assert.equal(grid.filter(g => !g.hit).length, 88);
  assert.equal(grid[0].ras, null);
  assert.deepEqual(grid[1].hit, {distance: 7, object: '', material: 'vessel'});
  assert.deepEqual(registered, [{distance: 8, object: '', material: 'vessel'}]);
});

test('a change of camera invalidates the comparison', async () => {
  const ctx = page(1);
  await assert.rejects(agreement(ctx), /Camera moved/);
  assert.equal(ctx.out.agreement, undefined);
});

test('accumulated round-off in the static basis does not drop the census', async () => {
  const ctx = page(-5e-12);
  await agreement(ctx);
  assert.equal(ctx.out.agreement.grid.length, 88 * 88);
  await assert.rejects(agreement(page(1e-7)), /Camera moved/);
});
