import assert from 'node:assert/strict';
import test from 'node:test';
import {BoreDepths, boreReading} from '../src/bore-depth.ts';

// A flat bone surface at z = 0, the drill coming down along -z with its face 2 mm ahead of its pose.
const down = [0, 0, -1], at = (z, x = 0) => boreReading([x, 0, z], down, 2, 40, 40 + z);

test('the depth is that of the cutting face against the surface before any cut', () => {
  assert.ok(Math.abs(at(2).depthMm) < 1e-9, 'the face on the surface');
  assert.ok(Math.abs(at(-3).depthMm - 5) < 1e-9);
  assert.ok(Math.abs(at(6).depthMm + 4) < 1e-9, 'still 4 mm above');
  assert.deepEqual(at(-3).entry.map(v => v + 0), [0, 0, 0]);
  assert.equal(boreReading([0, 0, 0], down, 2, 40, null), null, 'no bone under the shaft');
});

test('a bore is said while the burr is in it, kept after it, and replaced by the next one', () => {
  const bores = new BoreDepths();
  assert.equal(bores.take('right', 'cranial_drill', at(6)), null, 'nothing was entered');
  assert.equal(bores.take('right', 'cranial_drill', at(1.95)), null, 'resting on it is no bore');
  assert.equal(bores.take('right', 'cranial_drill', at(-1.2)), 'Burr 3.2 mm below the bone surface it entered');
  assert.equal(bores.take('right', 'cranial_drill', at(0)), 'Burr 2.0 mm below the bone surface it entered · deepest 3.2 mm');
  assert.equal(bores.take('right', 'cranial_drill', at(8)), 'Last bore 3.2 mm below the bone surface', 'backed off');
  assert.equal(bores.take('right', 'cranial_drill', null), 'Last bore 3.2 mm below the bone surface', 'withdrawn');
  assert.equal(bores.take('right', 'cranial_drill', at(-2, 1)), 'Burr 4.0 mm below the bone surface it entered', 'the same bore, deeper');
  assert.equal(bores.take('right', 'cranial_drill', at(.5, 16)), 'Burr 1.5 mm below the bone surface it entered', 'another place');
  assert.equal(bores.take('left', 'cranial_drill', null), null, 'the other hand bored nothing');
  assert.equal(bores.take('right', 'bone_punch', null), null, 'another tool');
});
