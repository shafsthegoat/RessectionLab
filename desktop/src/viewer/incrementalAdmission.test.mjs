import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {CavityClip, OperativeSourceScene} from './operativeSourceScene.ts';
import {sampleCavity} from './sourceCavityField.ts';
import {CUT_WALL_MOTION, posedCutWallGeometry} from './cutBoundaryTransport.ts';

// Incremental admission must never drift: after a sequence of engine states the scene drawn by local
// updates equals a scene built once from the final state.
const grid = [36, 36, 36], gid = (x, y, z) => (x * grid[1] + y) * grid[2] + z, n = 4;
const identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];
const regs = [{id: 1, name: 'Cerebral cortex', material: 'soft_tissue'}, {id: 2, name: 'Cerebral white matter', material: 'soft_tissue'},
  {id: 3, name: 'Tumour core', material: 'tumor'}];
const owner = new Uint16Array(grid[0] * grid[1] * grid[2]);
for (let x = 0; x < 36; x++) for (let y = 0; y < 36; y++) for (let z = 0; z <= 24; z++)
  owner[gid(x, y, z)] = z >= 22 ? 1 : Math.hypot(x - 18, y - 18, z - 14) < 5 ? 3 : 2;
const legacy = [];
for (let x = 0; x < 36; x++) for (let y = 0; y < 36; y++) for (let z = 0; z <= 24; z++)
  if (((x - 18) / 5) ** 2 + ((y - 18) / 5) ** 2 + ((z - 21) / 5) ** 2 <= 1) legacy.push(gid(x, y, z));

/** A view after `k` field strokes (spheres) on top of the whole-cell cavity removed before the field. */
function view(k) {
  const strokes = [[[23.2, 18, 18], 2.1], [[24.1, 19.3, 16.4], 1.7], [[13.4, 16.1, 17.2], 2.3], [[18, 24.2, 15.1], 1.9]].slice(0, k);
  const removed = new Set(legacy), emptied = [], cells = {};
  for (let x = 6; x < 30; x++) for (let y = 6; y < 30; y++) for (let z = 6; z <= 24; z++) {
    const cell = gid(x, y, z);
    if (removed.has(cell)) continue;
    const words = [0, 0]; let taken = 0;
    for (let a = 0; a < n; a++) for (let b = 0; b < n; b++) for (let c = 0; c < n; c++) {
      const p = [x + (a + .5) / n - .5, y + (b + .5) / n - .5, z + (c + .5) / n - .5], bit = (a * n + b) * n + c;
      if (strokes.some(([q, r]) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) <= r)) taken++; else words[bit >>> 5] = (words[bit >>> 5] | (1 << (bit & 31))) >>> 0;
    }
    if (taken === 64) { removed.add(cell); emptied.push(cell); } else if (taken) cells[cell] = words;
  }
  return {stateId: 's' + k, scene: {sceneId: 'inc', shape: grid, affine: identity, regions: regs}, removed: [...removed], moved: [],
    cusaV4: {removalFieldV1: {cells, emptied: emptied.sort((a, b) => a - b), declaration: {subSamplesPerAxis: n}}}};
}
function scene() {
  const s = new OperativeSourceScene({assetName: 'inc', grid: {shape: grid, affine: identity}, surfaces: new Map(), outlines: {}, vessels: null, tracts: [], loadMs: 0},
    regs.map(r => ({name: r.name, displayKind: r.material === 'tumor' ? 'tumor' : r.id === 1 ? 'grayMatter' : 'whiteMatter'})), [0, 0, 1],
    () => new THREE.MeshStandardMaterial());
  s.setOwner(owner, regs);
  return s;
}
/** Drawn wall triangles with their per-vertex display attributes, as a sorted list (slot layout free). */
function drawn(s) {
  const [wall] = s.cavityMeshes, g = wall.geometry, index = g.index.array, out = [];
  const attrs = ['position', 'normal', 'wallTint', 'cavityKeep', 'cavityDepth', 'cavityOpen'].map(name => g.getAttribute(name));
  const end = Math.min(index.length, g.drawRange.count);
  for (let t = 0; t < end; t += 3) {
    const tri = [index[t], index[t + 1], index[t + 2]];
    if (tri[0] === tri[1] || tri[1] === tri[2] || tri[0] === tri[2]) continue;
    out.push(tri.map(v => attrs.map(a => Array.from({length: a.itemSize}, (_, i) => a.array[v * a.itemSize + i].toFixed(5)).join(',')).join('/')).join(';'));
  }
  return out.sort();
}

test('a field state admitted step by step draws exactly the wall and clip field of a fresh full build', () => {
  const live = scene();
  for (let k = 0; k <= 4; k++) live.update(view(k));
  assert.ok(live.fieldWallStats && live.fieldWallStats.chunks > 0);
  assert.ok(live.fieldWallStats.chunks < live.fieldWallStats.liveChunks, 'the last stroke re-extracts only some chunks');
  const fresh = scene();
  fresh.update(view(4));
  const a = drawn(live), b = drawn(fresh);
  assert.equal(a.length, b.length);
  assert.deepEqual(a, b);
  // The source-surface clip field is the same wherever it is sampled.
  for (let x = 8; x < 28; x += .37) for (const y of [12.3, 18, 21.6]) for (const z of [14.2, 19, 22.4, 24.1])
    assert.equal(sampleCavity(live.cavity.field, [x, y, z]), sampleCavity(fresh.cavity.field, [x, y, z]), `${x} ${y} ${z}`);
  // A repeated state (a held tool step with no removal) sends nothing and changes nothing.
  const before = live.fieldWallStats.updates;
  live.update({...view(4), stateId: 'held'});
  assert.equal(live.fieldWallStats.updates, before);
  live.dispose(); fresh.dispose();
});

test('the whole-cell cavity removed before the field stays drawn with the whole-cell smoothing', () => {
  const s = scene();
  s.update(view(0));
  const [wall] = s.cavityMeshes, p = wall.geometry.getAttribute('position'), keep = wall.geometry.getAttribute('cavityKeep');
  // Rounded, not cell boxes: no drawn vertex sits on a cell face corner line pattern; vertices spread off the
  // half-integer planes (a cell-box wall would put most vertices within 0.05 of x.5 on some axis).
  let onFace = 0, count = 0;
  for (let v = 0; v < p.count; v++) {
    if (keep.getX(v) < 0 || !(Math.abs(p.getX(v)) + Math.abs(p.getY(v)) + Math.abs(p.getZ(v)) > 0)) continue;
    count++;
    if ([p.getX(v), p.getY(v), p.getZ(v)].some(c => Math.abs(c - Math.round(c - .5) - .5) < .03)) onFace++;
  }
  assert.ok(count > 100 && onFace / count < .35, `${onFace} of ${count} on cell faces`);
  s.dispose();
});

test('cut-boundary pose moves the displayed wall and picker without rebuilding the recorded field', () => {
  const s = scene(), accepted = view(1);
  const {removed} = accepted, erased = new Set(removed);
  const originIndex = [16, 16, 15], elementCounts = [5, 5, 5], owners = [];
  for (let x = 0; x < 10; x++) for (let y = 0; y < 10; y++) for (let z = 0; z < 10; z++) {
    const cell = gid(x + originIndex[0], y + originIndex[1], z + originIndex[2]);
    const element = (Math.floor(x / 2) * 5 + Math.floor(y / 2)) * 5 + Math.floor(z / 2);
    if (owner[cell] && !erased.has(cell)) owners.push([cell, element]);
  }
  const pose = (stateId, offset) => ({
    ...accepted, stateId,
    cutBoundaryTransportV1: {
      schema: 'resectionlab.cut-boundary-transport.v1', sceneId: 'inc', originIndex, elementCounts,
      cellsPerElement: 2, motionBoundMm: Math.abs(offset), owners,
      elements: Array.from({length: 125}, (_, i) => [i, Array.from({length: 8}, () => [offset, 0, 0]).flat()]),
    },
  });
  // Uniform scenario .5 voxel, so adding it again at a bound vertex would
  // unambiguously differ from the packet's complete .25-voxel displacement.
  const shift = {grid: {data: new Uint8Array(32).fill(255), size: [2, 2, 2], origin: [0, 0, 0], step: 36, scale: .5},
    installMesh() { throw new Error('The opt-in wall cannot use a second scenario shader'); }};
  const loaded = pose('loaded', .25);
  s.update(loaded);
  s.syncCavityShift(shift);
  assert.equal(s.admittedCutWall(loaded), true);
  assert.equal(s.admittedCutWall({...loaded, stateId:'other-state'}), false);
  assert.equal(s.admittedCutWall({...loaded, cutBoundaryTransportV1:structuredClone(loaded.cutBoundaryTransportV1)}), false);
  const [wall] = s.cavityMeshes, geometry = wall.geometry;
  const rest = geometry.getAttribute('position'), motion = geometry.getAttribute(CUT_WALL_MOTION);
  const restCopy = rest.array.slice(), clip = s.cavity.field, workerUpdates = s.fieldWallStats.updates;
  const bound = Array.from({length: motion.count}, (_, i) => i).filter(i => motion.getW(i) === 1);
  assert.ok(bound.length > 0);
  for (const i of bound) assert.equal(motion.getX(i), .25);
  const fallback = Array.from({length: motion.count}, (_, i) => i).find(i => !motion.getW(i) && rest.getX(i) > 1);
  assert.equal(motion.getX(fallback), .5);
  const looked = posedCutWallGeometry(geometry), index = geometry.getIndex();
  const tri = Array.from({length: geometry.drawRange.count / 3}, (_, i) => i).map(i =>
    [index.getX(3 * i), index.getX(3 * i + 1), index.getX(3 * i + 2)]).find(ids =>
    new Set(ids).size === 3 && ids.every(i => motion.getW(i) && geometry.getAttribute('cavityKeep').getX(i) >= 0));
  assert.ok(tri);
  const vertices = tri.map(i => new THREE.Vector3().fromBufferAttribute(looked.getAttribute('position'), i));
  const face = new THREE.Triangle(...vertices);
  const point = face.getMidpoint(new THREE.Vector3()), outward = face.getNormal(new THREE.Vector3());
  s.group.updateMatrixWorld(true);
  wall.material.side = THREE.DoubleSide;
  const caster = new THREE.Raycaster(point.clone().addScaledVector(outward, .02), outward.clone().negate(), 0, .025);
  const hit = caster.intersectObject(wall).find(h => h.point.distanceTo(point) < 1e-5);
  assert.ok(hit);
  assert.ok(s.resolve(hit, () => assert.fail('Bound picking must return the transported support')));
  assert.equal(wall.geometry, geometry, 'readback must leave the source mesh bound to its own buffers');

  const released = pose('released', -.125);
  s.update(released);
  s.syncCavityShift(shift);
  assert.equal(s.admittedCutWall(released), true);
  assert.equal(s.admittedCutWall(loaded), false);
  assert.equal(s.cavityMeshes[0], wall);
  assert.equal(s.fieldWallStats.updates, workerUpdates);
  assert.equal(s.cavity.field, clip);
  assert.deepEqual(rest.array, restCopy);
  for (const i of bound) assert.equal(motion.getX(i), -.125);
  const after = posedCutWallGeometry(geometry).getAttribute('position');
  for (const i of tri) assert.ok(Math.abs(after.getX(i) - (rest.getX(i) - .125)) < 2e-6);
  const original = drawn(s);

  const folded = pose('folded', -2);
  folded.cutBoundaryTransportV1.elements =
    folded.cutBoundaryTransportV1.elements.map(([e]) => [e, Array.from({length:8}, (_, i) => [i & 4 ? -2 : 0,0,0]).flat()]);
  s.update(folded);
  s.syncCavityShift(shift);
  for (const i of bound) assert.equal(motion.getW(i), 0);
  const coarsePose = posedCutWallGeometry(geometry).getAttribute('position');
  const coarseFace = new THREE.Triangle(...tri.map(i => new THREE.Vector3().fromBufferAttribute(coarsePose, i)));
  const coarsePoint = coarseFace.getMidpoint(new THREE.Vector3()), coarseNormal = coarseFace.getNormal(new THREE.Vector3());
  const coarseRay = new THREE.Raycaster(coarsePoint.clone().addScaledVector(coarseNormal, .02), coarseNormal.clone().negate(), 0, .025);
  const unresolved = coarseRay.intersectObject(wall).find(h => h.point.distanceTo(coarsePoint) < 1e-5);
  assert.ok(unresolved);
  assert.equal(s.resolve(unresolved, () => assert.fail('Invalid retained support must remain unresolved')), null);

  const recut = view(2);
  const cutOwners = new Set(recut.removed);
  const recutPacket = pose('recut', -.125).cutBoundaryTransportV1;
  recutPacket.owners = recutPacket.owners.filter(([cell]) => !cutOwners.has(cell));
  s.update({...recut, cutBoundaryTransportV1: recutPacket});
  s.syncCavityShift(shift);
  assert.ok(s.fieldWallStats.updates > workerUpdates);
  assert.notEqual(s.cavityMeshes[0], wall);
  s.update(pose('rewind', -.125));
  s.syncCavityShift(shift);
  assert.deepEqual(drawn(s), original);
  assert.ok(s.cavityMeshes[0].geometry.getAttribute(CUT_WALL_MOTION).array.some((v,i) => i % 4 === 3 && v === 1));

  s.update(accepted);
  s.syncCavityShift(undefined);
  assert.equal(s.cavityMeshes[0].geometry.hasAttribute(CUT_WALL_MOTION), false);
  assert.deepEqual(drawn(s), original);
  s.dispose();
});

test('the deferred worker admits one exact geometry and film update, including later film-only changes', async () => {
  const keys = ['Worker', 'window', 'self', 'localStorage'];
  const previous = keys.map(key => Object.getOwnPropertyDescriptor(globalThis, key));
  const scope = {}, jobs = [], timings = [];
  const worker = {
    postMessage(message) { jobs.push(structuredClone(message)); },
    terminate() { this.terminations = (this.terminations ?? 0) + 1; },
  };
  scope.postMessage = (message, transfer) => worker.onmessage({data: structuredClone(message, {transfer})});
  const drain = () => { while (jobs.length) scope.onmessage({data: jobs.shift()}); };
  const changedSite = (state, stop) => ({...state, vesselBleedingV1: {
    oozeCells: {[gid(18, 18, 16)]: [0, stop ? 0 : 4, gid(18, 18, 15), stop]},
    oozeRateMm3PerSecond: stop ? 0 : 2,
  }});
  const initial = changedSite(view(0), 2);
  const cut = changedSite(view(1), 0);
  const filmOnly = {...changedSite(cut, 1), stateId: 'film-only'};
  const newest = {...changedSite(cut, 2), stateId: 'newest-film'};
  let live;
  try {
    globalThis.self = scope;
    globalThis.window = new EventTarget();
    globalThis.window.addEventListener('anatomy-wall-timing', event => timings.push(event.detail));
    globalThis.localStorage = {getItem: key => key === 'rl.fieldWallTiming' ? '1' : null};
    globalThis.Worker = function () { return worker; };
    await import('./removalFieldWall.worker.ts');
    live = scene();
    live.update(initial);
    assert.equal(jobs.length, 2, 'init and one combined first build');
    assert.equal(jobs[1].change.films.sites[0].stop, 2);
    drain();
    assert.equal(live.fieldWallPending, false);

    live.update(cut);
    assert.equal(jobs.length, 1);
    assert.ok(jobs[0].change.partial.length && jobs[0].change.films.sites[0].active);
    assert.equal(live.fieldWallPending, true);
    scope.onmessage({data: jobs.shift()});
    assert.equal(jobs.length, 0, 'no second film-only job for the same accepted cut');

    live.update(filmOnly);
    assert.equal(jobs.length, 1);
    assert.equal(jobs[0].change.partial.length, 0);
    assert.equal(jobs[0].change.films.sites[0].stop, 1);
    live.update(newest);
    assert.equal(jobs.length, 1, 'leave exactly one update in flight');
    scope.onmessage({data: jobs.shift()});
    assert.equal(jobs.length, 1);
    assert.equal(jobs[0].change.films.sites[0].stop, 2);
    drain();
    assert.equal(live.fieldWallPending, false);
    assert.deepEqual(timings.map(row => row.stateId), ['s0', 's1', 'film-only', 'newest-film']);
    for (const row of timings.slice(1)) {
      assert.ok(row.sentAt <= row.workerStartedAt);
      assert.ok(row.workerStartedAt <= row.workerFinishedAt);
      assert.ok(row.receivedAt <= row.appliedAt && row.appliedAt <= row.finishedAt);
    }
  } finally {
    for (const [i, key] of keys.entries()) {
      if (previous[i]) Object.defineProperty(globalThis, key, previous[i]);
      else delete globalThis[key];
    }
  }
  const reference = scene();
  reference.update(newest);
  try {
    const a = live.fieldWall.gpu.liveChunks, b = reference.fieldWall.gpu.liveChunks;
    assert.ok([...b.values()].some(c => c.extra.clotFilm.some(value => value > 0)));
    assert.deepEqual(a, b);
    assert.deepEqual(live.fieldWall.clip.blocks, reference.fieldWall.clip.blocks);
    const {clip, gpu} = live.fieldWall;
    live.vacancy.set(clip.field, clip.field);
    const textures = live.vacancy.uniforms;
    const disposed = [];
    for (const resource of [gpu.geometry, clip.texture, textures.uVacancy.value, textures.uVacancyGate.value])
      resource.addEventListener('dispose', () => disposed.push(resource));
    live.group.removeFromParent();
    assert.equal(worker.terminations, undefined);
    assert.equal(disposed.length, 0, 'detaching a warm scene preserves its resources');
    live.dispose();
    assert.equal(worker.terminations, 1);
    assert.equal(live.fieldWall, undefined);
    assert.equal(live.vacancy.field, null);
    assert.equal(live.cavity.uniforms.uCavity.value, null);
    assert.equal(disposed.length, 4);
    assert.equal(new Set(disposed).size, 4, 'each owned geometry and texture is released once');
  } finally {
    if (live.fieldWall) live.dispose();
    reference.dispose();
  }
});

test('identity alone never skips work: only a view that lists its changed fields does', async () => {
  const {unchangedFields} = await import('./incrementalAdmission.ts');
  assert.equal(unchangedFields({removed: []}, ['removed']), false);
  assert.equal(unchangedFields({changedFields: ['slots'], removed: []}, ['removed', 'moved']), true);
  assert.equal(unchangedFields({changedFields: ['slots', 'moved']}, ['removed', 'moved']), false);
});

test('a grown borrowed clip texture is disposed once and parked scenes stay intact', () => {
  const s = scene();
  const base = {scene: {sceneId: 'inc', shape: grid, affine: identity, regions: regs}, moved: [],
    cusaV4: {removalFieldV1: {cells: {}, emptied: [], declaration: {subSamplesPerAxis: n}}}};
  s.update({...base, stateId: 'grow-0', removed: [gid(3, 3, 18)]});
  const firstTex = s.fieldWall.clip.texture;
  assert.ok(firstTex);
  assert.equal(s.cavity.uniforms.uCavity.value, firstTex);
  let firstDisposed = 0;
  firstTex.addEventListener('dispose', () => firstDisposed++);

  s.update({...base, stateId: 'grow-1', removed: [gid(3, 3, 18), gid(32, 32, 18)]});
  const secondTex = s.fieldWall.clip.texture;
  assert.ok(secondTex && secondTex !== firstTex);
  assert.equal(s.cavity.uniforms.uCavity.value, secondTex);
  assert.equal(firstDisposed, 1, 'grown borrowed texture is disposed once by its owner');
  let secondDisposed = 0;
  secondTex.addEventListener('dispose', () => secondDisposed++);

  s.group.removeFromParent();
  assert.equal(secondDisposed, 0, 'detaching a parked scene preserves its resident clip');
  s.dispose();
  assert.equal(firstDisposed, 1);
  assert.equal(secondDisposed, 1);
  assert.equal(s.cavity.uniforms.uCavity.value, null);
});

test('CavityClip disposes only textures it owns across owned and borrowed transitions', () => {
  const makeField = (val, size = [2, 2, 2]) => ({values: new Float32Array(size[0] * size[1] * size[2]).fill(val), size, origin: [0, 0, 0], step: .5});
  const makeTex = (size = [2, 2, 2]) => new THREE.Data3DTexture(new Uint16Array(size[0] * size[1] * size[2]), size[2], size[1], size[0]);
  const counts = new Map();
  const track = tex => { counts.set(tex, 0); tex.addEventListener('dispose', () => counts.set(tex, counts.get(tex) + 1)); return tex; };

  const clip = new CavityClip();
  clip.set(makeField(1));
  const owned1 = track(clip.uniforms.uCavity.value);
  const borrowed1 = track(makeTex()), borrowed2 = track(makeTex());

  // Owned -> borrowed disposes the prior owned texture.
  clip.setResident(makeField(0), borrowed1, .5);
  assert.equal(counts.get(owned1), 1);
  assert.equal(counts.get(borrowed1), 0);
  assert.equal(clip.uniforms.uCavity.value, borrowed1);

  // Borrowed -> borrowed never disposes the prior borrowed texture.
  const snapshot = borrowed2.image.data.slice();
  clip.setResident(makeField(0), borrowed2, .5);
  assert.equal(counts.get(borrowed1), 0);
  assert.equal(counts.get(borrowed2), 0);
  assert.equal(clip.uniforms.uCavity.value, borrowed2);

  // Borrowed -> owned (even with reuse=true) allocates a new owned texture without mutating or disposing borrowed2.
  clip.set(makeField(1), .5, true);
  const owned2 = track(clip.uniforms.uCavity.value);
  assert.notEqual(owned2, borrowed2);
  assert.equal(counts.get(borrowed2), 0);
  assert.deepEqual(borrowed2.image.data, snapshot);

  // Owned -> owned with reuse=true updates in place, then dispose() releases owned2 once.
  clip.set(makeField(.25), .5, true);
  assert.equal(clip.uniforms.uCavity.value, owned2);
  assert.equal(counts.get(owned2), 0);
  clip.dispose();
  assert.equal(counts.get(owned2), 1);
  assert.equal(clip.uniforms.uCavity.value, null);

  // Borrowed -> dispose() clears uniforms without disposing the borrowed texture.
  clip.setResident(makeField(0), borrowed1, .5);
  clip.dispose();
  assert.equal(counts.get(borrowed1), 0);
  assert.equal(counts.get(borrowed2), 0);
  assert.equal(clip.uniforms.uCavity.value, null);
  borrowed1.dispose(); borrowed2.dispose();
});

test('native clip patches never mutate borrowed values or dispose borrowed textures', () => {
  const clip = new CavityClip();
  const values = new Float32Array(12 ** 3).fill(.25);
  const field = {values, size: [12, 12, 12], origin: [.625, .625, .625], step: .25};
  const texels = new Uint16Array(values.length).fill(THREE.DataUtils.toHalfFloat(.25));
  const borrowed = new THREE.Data3DTexture(texels, 12, 12, 12);
  let released = 0;
  borrowed.addEventListener('dispose', () => released++);
  try {
    clip.setResident(field, borrowed, .5);
    const row = new Int8Array(64).fill(-64);
    assert.equal(clip.patchNative(new Map([[gid(2, 2, 2), row]]), grid, false).upload, 'new');
    assert.ok(values.every(value => value === .25));
    assert.ok(texels.every(value => value === THREE.DataUtils.toHalfFloat(.25)));
    assert.equal(released, 0);
    const owned = clip.uniforms.uCavity.value;
    assert.notEqual(owned, borrowed);
    assert.deepEqual(clip.field.origin, field.origin);
    assert.ok(clip.removed([2, 2, 2]));
    let ownedReleased = 0;
    owned.addEventListener('dispose', () => ownedReleased++);
    row.fill(64);
    clip.patchNative(new Map([[gid(2, 2, 2), row]]), grid, false);
    assert.equal(clip.uniforms.uCavity.value, owned);
    assert.equal(clip.removed([2, 2, 2]), false);
    assert.equal(ownedReleased, 0);
    clip.patchNative(new Map([[gid(20, 20, 20), row]]), grid, false);
    assert.notEqual(clip.uniforms.uCavity.value, owned);
    assert.equal(ownedReleased, 1);
    const grown = clip.uniforms.uCavity.value;
    let grownReleased = 0;
    grown.addEventListener('dispose', () => grownReleased++);
    clip.patchNative(new Map(), grid, true);
    assert.equal(grownReleased, 1);
    assert.equal(clip.uniforms.uCavity.value, null);
    assert.equal(released, 0);
  } finally {
    clip.dispose();
    borrowed.dispose();
  }
});

test('R2: the drawn native band is attested only for the exact view drawn, never past a pial worker', () => {
  const scene = Object.create(OperativeSourceScene.prototype);
  const deformation = {}, removed = [], packet = {};
  const material = {schema: 'resectionlab.material-boundary-view.v2', materialBoundary: 'pia-clipped-v2', wordBits: 32, rows: [], nativeCutFront: 1, bandDigest: 'd1'};
  const view = {materialBoundaryV1: material, deformation, removed, cutBoundaryTransportV1: packet};
  scene.materialBand = {drawn: {result: {digest: 'd1'}, deformation, removed, packet}};
  assert.equal(scene.drawnBandIs(view), true);
  // A successor with any other band, displacement, removal or transport is not what is drawn.
  assert.equal(scene.drawnBandIs({...view, materialBoundaryV1: {...material, bandDigest: 'd2'}}), false);
  assert.equal(scene.drawnBandIs({...view, deformation: {}}), false);
  assert.equal(scene.drawnBandIs({...view, removed: []}), false);
  assert.equal(scene.drawnBandIs({...view, cutBoundaryTransportV1: {}}), false);
  scene.pialWorker = {requested: {}};
  assert.equal(scene.drawnBandIs(view), false);
});
