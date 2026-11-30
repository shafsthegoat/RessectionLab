import assert from 'node:assert/strict';
import test from 'node:test';
import {TissueClassField, wallTissueAttributes, wallTissueOf, TISSUE_CLASSES} from './cavityTissue.ts';

const regions = [
  {id: 1, name: 'Scalp skin', material: 'soft_tissue'}, {id: 7, name: 'Cerebral cortex', material: 'soft_tissue'},
  {id: 8, name: 'Cerebral white matter', material: 'soft_tissue'}, {id: 12, name: 'Arcuates (tract)', material: 'soft_tissue'},
  {id: 19, name: 'Tumour rim', material: 'tumor'}, {id: 20, name: 'Tumour core', material: 'tumor'}, {id: 21, name: 'Vein', material: 'vessel'},
  {id: 6, name: 'Dura (assumed)', material: 'membrane'},
];

test('labels map to the wall tissues; non-tissue labels carry none', () => {
  const of = id => { const r = regions.find(q => q.id === id); return wallTissueOf(r.name, r.material); };
  assert.deepEqual([7, 8, 12, 19, 20, 21, 1, 6].map(of), ['grey', 'white', 'white', 'rim', 'core', 'vessel', null, null]);
});

test('a 1 mm staircase label boundary is drawn as a smooth curve at the boundary, about 0.4 mm wide', () => {
  // Grey matter where x + y < 20 (a 45-degree staircase in cells), white matter elsewhere; z is uniform.
  const shape = [24, 24, 8], owner = new Uint16Array(shape[0] * shape[1] * shape[2]);
  for (let x = 0; x < 24; x++) for (let y = 0; y < 24; y++) for (let z = 0; z < 8; z++) owner[(x * 24 + y) * 8 + z] = x + y < 20 ? 7 : 8;
  const field = new TissueClassField(owner, shape, regions), w = new Float32Array(TISSUE_CLASSES.length), grey = TISSUE_CLASSES.indexOf('grey');
  // Along lines across the boundary (direction (1,1)/√2) at many offsets along it: the 0.5 crossing.
  const crossings = [];
  for (let s = 6; s <= 14; s += .125) {
    let prev = null;
    for (let t = -3; t <= 3; t += .01) {
      const x = s + t / Math.SQRT2, y = 19 - s + t / Math.SQRT2;
      field.weights(x, y, 4, 0, 0, 0, w);
      if (prev !== null && prev >= .5 && w[grey] < .5) { crossings.push(t); break; }
      prev = w[grey];
    }
  }
  // The label boundary (cell faces) lies on x + y = 19.5 on average: t = 0.5/√2 from the line x + y = 19.
  const mean = crossings.reduce((a, b) => a + b, 0) / crossings.length, ripple = Math.max(...crossings) - Math.min(...crossings);
  assert.ok(Math.abs(mean - .5 / Math.SQRT2) < .05, 'boundary position ' + mean);
  assert.ok(ripple < .05, 'staircase ripple ' + ripple + ' cells');
  // Transition width (10 % to 90 % grey) across the boundary.
  const at = t => { field.weights(10 + t / Math.SQRT2, 9 + t / Math.SQRT2 + .5 / Math.SQRT2 * 0, 4, 0, 0, 0, w); return w[grey]; };
  let t10 = null, t90 = null;
  for (let t = -2; t <= 2; t += .005) { const g = at(t); if (t90 === null && g < .9) t90 = t; if (t10 === null && g < .1) t10 = t; }
  assert.ok(t10 - t90 < .6 && t10 - t90 > .15, 'width ' + (t10 - t90));
});

test('per-vertex attributes: ivory white matter is lighter than the cortical ribbon; weights sum to one', () => {
  const shape = [10, 10, 10], owner = new Uint16Array(1000);
  for (let i = 0; i < 1000; i++) owner[i] = Math.floor(i / 100) < 5 ? 7 : 8;
  const field = new TissueClassField(owner, shape, regions);
  const {tint, tissue} = wallTissueAttributes(field, Float32Array.of(2, 5, 5, 8, 5, 5), Float32Array.of(0, 1, 0, 0, 1, 0));
  const lum = v => .2126 * tint[3 * v] + .7152 * tint[3 * v + 1] + .0722 * tint[3 * v + 2];
  assert.ok(lum(1) > 1.6 * lum(0), 'white matter clearly lighter');
  for (let v = 0; v < 2; v++) assert.ok(Math.abs(tissue[4 * v] + tissue[4 * v + 1] + tissue[4 * v + 2] + tissue[4 * v + 3] - 1) < 1e-3);
});
