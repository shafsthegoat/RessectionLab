import assert from 'node:assert/strict';
import test from 'node:test';
import {FieldClipVolume, FieldWallGeometry, halfClipValues} from './fieldWallGeometry.ts';
import {RemovalFieldWall} from './removalFieldWall.ts';

const shape = [32, 32, 32], n = 4, id = (x, y, z) => (x * 32 + y) * 32 + z;
function carve(spheres) {
  const cavity = new Set(), partial = new Map();
  for (let x = 2; x < 30; x++) for (let y = 2; y < 30; y++) for (let z = 2; z < 30; z++) {
    const words = new Uint32Array(2); let taken = 0;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const p = [x + (a + .5) / n - .5, y + (b + .5) / n - .5, z + (c + .5) / n - .5], k = (a * n + b) * n + c;
      if (spheres.some(([q, r]) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) <= r)) taken++; else words[k >>> 5] |= 1 << (k & 31);
    }
    if (taken === 64) cavity.add(id(x, y, z)); else if (taken) partial.set(id(x, y, z), Array.from(words, w => w >>> 0));
  }
  return {n, cavity, partial, emptied: new Set(cavity)};
}
const vertices = chunk => ({key: chunk.key, positions: chunk.positions, normals: chunk.normals, indices: chunk.indices,
  extra: {shade: new Float32Array(chunk.positions.length / 3).fill(chunk.key)}});
/** The drawn triangles as a sorted list of position triples (slot layout does not matter, content does). */
function soup(geometry) {
  const p = geometry.getAttribute('position').array, s = geometry.getAttribute('shade').array, index = geometry.index.array, out = [];
  let longest = 0;
  for (let t = 0; t < geometry.drawRange.count; t += 3) {
    const [a, b, c] = [index[t], index[t + 1], index[t + 2]];
    if (a === b || b === c || a === c) continue;
    for (const [u, v] of [[a, b], [b, c], [c, a]]) longest = Math.max(longest, Math.hypot(p[3 * u] - p[3 * v], p[3 * u + 1] - p[3 * v + 1], p[3 * u + 2] - p[3 * v + 2]));
    out.push([a, b, c].map(i => [p[3 * i], p[3 * i + 1], p[3 * i + 2], s[i]].join(',')).join(';'));
  }
  return {triangles: out.sort(), longest};
}

test('localised slot updates draw exactly what a full rebuild draws, after a sequence of strokes', () => {
  const strokes = [[[10, 10, 10], 3.2], [[14, 11, 10], 2.1], [[20, 20, 16], 2.6], [[21, 20, 17], 1.6], [[12, 10, 11], 4.5], [[26, 25, 24], 1.4]];
  const wall = new RemovalFieldWall(shape, n, 8), gpu = new FieldWallGeometry({shade: 1});
  let grown = 0, partialUploads = 0;
  for (let k = 1; k <= strokes.length; k++) {
    const u = wall.update(carve(strokes.slice(0, k)));
    if (gpu.apply(u.changed.map(vertices), u.removed)) grown++; else partialUploads++;
    const fresh = new FieldWallGeometry({shade: 1});
    fresh.apply([...wall.chunks.values()].map(vertices), []);
    const a = soup(gpu.geometry), b = soup(fresh.geometry);
    assert.equal(a.triangles.length, b.triangles.length, 'step ' + k);
    assert.deepEqual(a.triangles, b.triangles, 'step ' + k);
    // A slot is aligned to whole triangles: no triangle spans two chunks.
    assert.ok(a.longest < 1, 'longest edge ' + a.longest);
  }
  assert.ok(partialUploads > 0 && grown > 0);
});

test('clip updates keep exact texels through local writes, deletion, growth, and context loss', () => {
  let lost = false, texels, patches = 0;
  const renderer = {
    getContext: () => ({isContextLost: () => lost}),
    copyTextureToTexture(source, texture, region, offset) {
      assert.equal(region, null);
      const dst = texture.image, {data, width, height, depth} = source.image;
      for (let z = 0; z < depth; z++) for (let y = 0; y < height; y++) {
        const src = (z * height + y) * width;
        const start = ((z + offset.z) * dst.height + y + offset.y) * dst.width + offset.x;
        texels.set(data.subarray(src, src + width), start);
      }
      patches++;
    },
  };
  const clip = new FieldClipVolume(n, 4, renderer), reference = new FieldClipVolume(n, 4);
  const block = (key, low, value, withHalf = true) => {
    const size = [2, 3, 4], values = new Float32Array(24).fill(value);
    return {key, low, size, values, ...(withHalf && {half: halfClipValues(values, 3)})};
  };
  const apply = (changed, removed) => {
    const grown = clip.apply(changed, removed, 3);
    assert.equal(grown, reference.apply(changed, removed, 3));
    assert.deepEqual(clip.field, reference.field);
    return grown;
  };
  const renderFull = () => {
    texels = clip.texture.image.data.slice();
    clip.texture.onUpdate(clip.texture);
  };
  const a = block(0, [0, 0, 0], 2), b = block(1, [2, -1, 1], -.5), far = block(2, [10, 3, 6], 1);
  assert.ok(apply([a], []));
  assert.equal(apply([b], []), false);
  assert.equal(patches, 0);
  renderFull();
  const first = clip.texture, version = first.version;
  assert.equal(apply([block(1, b.low, 2.75, false)], [a.key]), false);
  assert.deepEqual(texels, reference.half);
  assert.equal(patches, 2);
  assert.equal(first.version, version);
  apply([], []);
  assert.equal(first.version, version);
  assert.ok(apply([far], []));
  assert.notEqual(clip.texture, first);
  renderFull();
  assert.deepEqual(texels, reference.half);
  lost = true;
  const grownTexture = clip.texture, beforeLossUpdate = grownTexture.version;
  apply([block(1, b.low, -.25)], [far.key]);
  assert.equal(patches, 2);
  assert.ok(grownTexture.version > beforeLossUpdate);
  lost = false;
  renderFull();
  assert.deepEqual(texels, reference.half);
  apply([block(1, b.low, 2)], []);
  assert.equal(patches, 3);
  assert.deepEqual(texels, reference.half);
});
