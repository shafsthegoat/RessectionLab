import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {SOFT_REGION, SoftField, poseSoftGeometry} from './softField.ts';
import {SplitCuts, cutSheets, readCutLinks} from './splitCut.ts';

const REGION = SOFT_REGION.scalp, KEY = REGION << 24, IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1], SHAPE = [24, 24, 24];
const AFFINE = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]], make = array => new THREE.BufferAttribute(array, 3);
const TOP = 12;    // the first empty cell layer; the drawn skin stands off it and bends
const skinAt = (x, y) => TOP + .3 + .5 * Math.sin(x / 5) * Math.cos(y / 6);

/** The links a blade cuts that goes along y from `from` to `to`, down to `deep`, where x = path(y, z). */
function links(path, {from = 6.1, to = 15.9, deep = 7.1, inside = () => true} = {}) {
  const rows = [], e = 1e-4, place = i => (i + .5) / 4 - .5;
  for (let axis = 0; axis < 3; axis++) for (let i = 0; i < 95; i++) for (let j = 0; j < 95; j++) for (let k = 0; k < 4 * TOP; k++) {
    const s = [i, j, k], a = s.map(place), b = [...a];
    b[axis] += .25;
    if (s[axis] + 1 >= (axis === 2 ? 4 * TOP : 96)) continue;
    const f = a[0] - path(a[1], a[2]), g = b[0] - path(b[1], b[2]);
    if (f >= 0 === g >= 0) continue;
    const at = f / (f - g), y = a[1] + at * (b[1] - a[1]), z = a[2] + at * (b[2] - a[2]);
    if (y < from || y > to || z < deep || !inside(...a) || !inside(...b)) continue;
    let n = [1, -(path(y + e, z) - path(y - e, z)) / (2 * e), -(path(y, z + e) - path(y, z - e)) / (2 * e)];
    const l = Math.hypot(...n) * (n[axis] < 0 ? -1 : 1);
    n = n.map(v => Math.round(127 * v / l) & 255);
    const c = s.map(v => v >> 2), cell = (c[0] * SHAPE[1] + c[1]) * SHAPE[2] + c[2];
    rows.push(cell, (s[0] & 3) * 16 + (s[1] & 3) * 4 + (s[2] & 3) | axis << 6 | Math.round(255 * at) << 8, n[0] | n[1] << 8 | n[2] << 16);
  }
  return {keys: Int32Array.from({length: rows.length / 3}, (_, i) => i), rows: Uint32Array.from(rows), width: 3};
}
/** The tissue in elements of two cells, parted into those of `lip` 0 and 1, all of a lip with one motion. */
function tissue(lip, moves) {
  const keys = [], rows = [], nodes = new Map(), moved = [[], []];
  for (let x = 0; x < 12; x++) for (let y = 0; y < 12; y++) for (let z = 0; z < TOP / 2; z++) for (const side of [0, 1]) {
    const row = new Uint32Array(25);
    row[0] = x + 1024 * y + 1048576 * z;
    let any = false;
    for (let i = 0; i < 8; i++) for (let j = 0; j < 8; j++) for (let k = 0; k < 8; k++) if (lip((8 * x + i + .5) / 4 - .5, (8 * y + j + .5) / 4 - .5, (8 * z + k + .5) / 4 - .5) === side) {
      const at = (i * 8 + j) * 8 + k; row[9 + (at >> 5)] |= 1 << (at & 31); any = true;
    }
    if (!any) continue;
    for (let c = 0; c < 8; c++) {
      const name = [x + (c >> 2), y + (c >> 1 & 1), z + (c & 1), side].join();
      if (!nodes.has(name)) { nodes.set(name, nodes.size); moved.push([nodes.get(name), moves[side]]); }
      row[1 + c] = KEY | nodes.get(name);
    }
    keys.push(KEY | keys.length); rows.push(...row);
  }
  const list = moved.filter(m => m.length);
  return [{keys: Int32Array.from(keys), rows: Uint32Array.from(rows), width: 25},
    {keys: Int32Array.from(list, m => KEY | m[0]), rows: new Uint32Array(Float32Array.from(list.flatMap(m => m[1])).buffer), width: 3}];
}
function skin(step = .9) {
  const n = Math.floor(22 / step), positions = [], normals = [], triangles = [];
  for (let i = 0; i <= n; i++) for (let j = 0; j <= n; j++) {
    const x = .5 + i * step + .2 * Math.sin(7 * i + 3 * j), y = .5 + j * step + .2 * Math.cos(5 * i - 2 * j), e = 1e-3;
    positions.push(x, y, skinAt(x, y));
    const m = [-(skinAt(x + e, y) - skinAt(x - e, y)) / (2 * e), -(skinAt(x, y + e) - skinAt(x, y - e)) / (2 * e), 1], l = Math.hypot(...m);
    normals.push(...m.map(v => v / l));
    if (i < n && j < n) { const a = i * (n + 1) + j, b = a + n + 1; triangles.push(a, b, b + 1, a, b + 1, a + 1); }
  }
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles: Uint32Array.from(triangles)};
}
const layer = (x, y, z) => z > TOP - .5 || z < 2 ? -1 : z > TOP - 2.5 ? 0 : z > 5 ? 1 : 2;
function build(rows, pieces, sheet, cuts = new SplitCuts()) {
  const field = new SoftField();
  field.update(pieces[0], pieces[1], IDENTITY);
  return {field, delta: cuts.update(readCutLinks(rows, SHAPE, AFFINE, () => true), {field, region: REGION, skin: sheet, mm: 1, layer})};
}
const get = (a, i) => [a[3 * i], a[3 * i + 1], a[3 * i + 2]];
/** What is drawn of the skin in place of the triangles the cut hides. */
const places = (sheet, {face, bary}) => Array.from(face, (f, v) => [0, 1, 2].map(a => [0, 1, 2].reduce((s, k) => s + bary[3 * v + k] * sheet.positions[3 * sheet.triangles[3 * f + k] + a], 0)));
const area = (at, t) => { let sum = 0; for (let i = 0; i < t.length; i += 3) { const [a, b, c] = [0, 1, 2].map(k => new THREE.Vector3(...at[t[i + k]])); sum += b.sub(a).cross(c.sub(a)).length() / 2; } return sum; };
const geometry = (positions, normals, index, bind) => {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', make(Float32Array.from(positions))); g.setAttribute('normal', make(Float32Array.from(normals))); g.setIndex(new THREE.BufferAttribute(Uint32Array.from(index), 1));
  g.userData.softBind = bind;
  return g;
};
/** Edges that only one triangle has, by place. */
function open(at, index) {
  const count = new Map(), name = i => get(at, i).map(v => v.toFixed(4)).join();
  for (let t = 0; t < index.length; t += 3) for (let k = 0; k < 3; k++) { const e = [name(index[t + k]), name(index[t + (k + 1) % 3])].sort().join('|'); count.set(e, (count.get(e) ?? 0) + 1); }
  return [...count].filter(([, n]) => n % 2).map(([e]) => e);
}

const shapes = {
  straight: () => 9.37,
  oblique: (y, z) => 9.37 + .5 * (z - TOP) + .04 * (y - 11),
  curved: y => 9.2 + 1.5 * Math.sin((y - 6) / 4),
  along: y => 9.2 + .9 * (y - 11),
};
for (const [name, path] of Object.entries(shapes)) test(`a ${name} cut splits the skin and gives each lip its own face`, () => {
  const sheet = skin(), lip = (x, y, z) => x >= path(y, z) ? 1 : 0, pieces = tissue(lip, [[-1, 0, .25], [1.5, 0, 0]]);
  const {field, delta} = build(links(path), pieces, sheet);
  assert.equal(delta.size, 1);
  const cut = [...delta.values()][0], {patch, hidden} = cut.patches[0], at = places(sheet, patch);
  // The skin is all there, and where the cut ends it is whole.
  const whole = area(Array.from({length: sheet.positions.length / 3}, (_, v) => get(sheet.positions, v)), Array.from(hidden).flatMap(f => [...sheet.triangles.slice(3 * f, 3 * f + 3)]));
  assert.ok(Math.abs(area(at, patch.triangles) / whole - 1) < 1e-4);
  // Each point of the skin knows how far the cut is, for the raw edge.
  at.forEach(([x, y, z], v) => { if (y > 6.5 && y < 15.5) { const e = 1e-4, far = Math.abs(x - path(y, z)) / Math.hypot(1, (path(y + e, z) - path(y, z)) / e); assert.ok(Math.abs(patch.edge[v] - far) < .1 + .15 * far, `${patch.edge[v]} mm, not ${far}`); } });
  // The wall lies on the path the blade took, to a tenth of a sample, and both lips have the same places.
  const {positions, normals, wall} = cut.wall, n = positions.length / 3;
  let worst = 0;
  for (let v = 0; v < n; v++) {
    const [x, y, z] = get(positions, v), e = 1e-4, slope = Math.hypot(1, (path(y + e, z) - path(y, z)) / e, (path(y, z + e) - path(y, z)) / e);
    worst = Math.max(worst, Math.abs(x - path(y, z)) / slope);
    assert.deepEqual(get(positions, cut.facing.vertex[v]), get(positions, v));
  }
  assert.ok(worst < .05, `off the path by ${worst}`);
  const top = Array.from({length: n}, (_, v) => get(positions, v)).filter(p => Math.abs(p[2] - skinAt(p[0], p[1])) < .1), ys = top.map(p => p[1]);
  assert.ok(Math.min(...ys) < 6.6 && Math.max(...ys) > 15.4, `reaches the skin from ${Math.min(...ys)} to ${Math.max(...ys)}`);
  // Each lip goes with its own side, skin and face alike.
  const motion = s => s ? [1.5, 0, 0] : [-1, 0, .25];
  const face = geometry(positions, normals, wall, cut.bind.wall);
  poseSoftGeometry(face, field, REGION, make);
  for (let v = 0; v < n; v++) {
    const own = normals[3 * v] < 0 ? 1 : 0;
    get(face.attributes.position.array, v).forEach((p, a) => assert.ok(Math.abs(p - positions[3 * v + a] - motion(own)[a]) < 1e-4, `wall vertex ${v} at ${get(positions, v)}`));
  }
  const rest = Float32Array.from(at.flat()), flat = geometry(rest, at.flatMap(() => [0, 0, 1]), patch.triangles, cut.bind.patch);
  poseSoftGeometry(flat, field, REGION, make, {skin: true});
  const moved = flat.attributes.position.array, side = v => Math.round((moved[3 * v] - rest[3 * v] + 1) / 2.5);
  for (let t = 0; t < patch.triangles.length; t += 3) {
    const three = [0, 1, 2].map(k => patch.triangles[t + k]), c = [0, 1, 2].map(a => three.reduce((s, v) => s + rest[3 * v + a], 0) / 3);
    if (c[1] < 6.5 || c[1] > 15.5) continue;
    for (const v of three) assert.equal(side(v), lip(...c), `a corner of the skin at ${get(rest, v)} goes with the other lip`);
  }
  // Skin and face meet all along: what is open of both together is the border of the patch and the bottom and ends of the cut.
  const posed = [...moved, ...face.attributes.position.array], joined = open(posed, [...patch.triangles, ...Array.from(wall, i => i + at.length)]);
  const lips = joined.filter(e => e.split('|').every(p => { const [x, y, z] = p.split(',').map(Number);
    return [0, 1].some(s => { const [dx, dy, dz] = motion(s), q = [x - dx, y - dy, z - dz]; return Math.abs(q[0] - path(q[1], q[2])) < .06 && Math.abs(q[2] - skinAt(q[0], q[1])) < .12 && q[1] > 6.5 && q[1] < 15.5; }); }));
  assert.deepEqual(lips, []);
  for (let t = 0; t < wall.length; t += 3) {
    const [a, b, c] = [0, 1, 2].map(k => new THREE.Vector3(...get(positions, wall[t + k])));
    assert.ok(b.sub(a).cross(c.sub(a)).dot(new THREE.Vector3(...get(normals, wall[t]))) > -1e-6, 'a face looks into its own tissue');
  }
  assert.ok(cut.depth.every((d, v) => d >= 0 && d <= cut.total[v] + 1e-3));
});

test('a cut reaches the skin all along a stepped top and a shallow end, in whatever order its links come', () => {
  // The tissue's top runs in steps of a cell, and the blade came in and out at a slant.
  const sheet = skin(), top = y => TOP - .5 - (y > 11 ? 1 : 0) - (y > 13 ? .75 : 0), inside = (x, y, z) => z < top(y) && z > top(y) - 1.1 * Math.min(y - 5.9, 16.1 - y);
  const lip = (x, y, z) => z > top(y) ? -1 : x >= 9.37 ? 1 : 0, pieces = tissue(lip, [[-1, 0, 0], [1, 0, 0]]), rows = links(() => 9.37, {inside});
  const order = Array.from({length: rows.rows.length / 3}, (_, i) => i), faces = list => {
    const given = {...rows, rows: Uint32Array.from(list.flatMap(i => [...rows.rows.subarray(3 * i, 3 * i + 3)]))};
    const cut = [...build(given, pieces, sheet).delta.values()].reduce((a, b) => b.patches[0].hidden.length > a.patches[0].hidden.length ? b : a);
    const {positions} = cut.wall, ys = Array.from({length: positions.length / 3}, (_, v) => get(positions, v)).filter(q => Math.abs(q[2] - skinAt(q[0], q[1])) < .1).map(q => q[1]);
    assert.ok(Math.min(...ys) < 6.8 && Math.max(...ys) > 15.2, `reaches the skin from ${Math.min(...ys)} to ${Math.max(...ys)}`);
    return [...cut.patches[0].hidden];
  };
  const one = faces(order);
  for (const list of [[...order].reverse(), [...order].sort((a, b) => (a * 7919) % 1009 - (b * 7919) % 1009), [...order].sort((a, b) => rows.rows[3 * b] - rows.rows[3 * a])]) assert.deepEqual(faces(list), one);
});

test('the face of a cut ends at the drawn skin where the tissue stands out of it', () => {
  const sheet = skin(), pieces = tissue(x => x >= 9.37 ? 1 : 0, [[0, 0, 0], [0, 0, 0]]);
  for (let i = 2; i < sheet.positions.length; i += 3) sheet.positions[i] -= 1.1;
  const cut = [...build(links(() => 9.37), pieces, sheet).delta.values()][0], {positions} = cut.wall, off = Array.from({length: positions.length / 3}, (_, v) => get(positions, v)).map(p => p[2] - skinAt(p[0], p[1]) + 1.1);
  assert.ok(Math.max(...off) < .06 && Math.min(...off) < -3, `from ${Math.min(...off)} to ${Math.max(...off)}`);
});

test('only the cut that grew is drawn again, and each as if it had been drawn at once', () => {
  const sheet = skin(), lip = () => 0, pieces = tissue(lip, [[0, 0, 0], [0, 0, 0]]), cuts = new SplitCuts();
  const join = (...all) => ({keys: new Int32Array(0), width: 3, rows: Uint32Array.from(all.flatMap(r => [...r.rows]))});
  const left = links(() => 4.3), right = links(() => 16.3, {to: 12}), longer = links(() => 16.3);
  assert.equal(build(join(left, right), pieces, sheet, cuts).delta.size, 2);
  assert.equal(build(join(left, right), pieces, sheet, cuts).delta.size, 0);
  const grown = build(join(left, longer), pieces, sheet, cuts).delta;
  assert.ok(grown.size === 1 && [...grown.values()][0]);
  // Grown step by step it is what it would have been at once.
  const once = [...build(join(left, longer), pieces, sheet).delta.values()].map(c => [...c.wall.positions].join());
  assert.ok(once.includes([...[...grown.values()][0].wall.positions].join()));
  assert.ok([...build(join(left), pieces, sheet, cuts).delta.values()].every(c => c === null));
  const sheets = cutSheets(readCutLinks(join(links(y => 9.2 + .9 * (y - 11)), links(y => 9.2 - .9 * (y - 11))), SHAPE, AFFINE, () => true));
  assert.ok(sheets.filter(s => s.quads.length > 100).length <= 4);
});

test('a cut is drawn the same whether or not the world sends the tissue round it', () => {
  const sheet = skin(), path = () => 9.37, all = tissue((x, y, z) => x >= path() ? 1 : 0, [[0, 0, 0], [0, 0, 0]]);
  // It sends the elements it solves: here those beyond y = 10.
  const some = Array.from(all[0].keys, (_, i) => i).filter(i => (all[0].rows[25 * i] >>> 10 & 1023) > 5), part = {...all[0], keys: Int32Array.from(some, i => all[0].keys[i]), rows: Uint32Array.from(some.flatMap(i => [...all[0].rows.subarray(25 * i, 25 * i + 25)]))};
  const shapes = [all[0], part].map(pieces => [...build(links(path, {deep: 9}), [pieces, all[1]], sheet).delta.values()].map(c => [[...c.wall.positions], [...c.wall.wall], [...c.patches[0].hidden]]));
  assert.deepEqual(shapes[1], shapes[0]);
});

test('a cut goes on where the blade ran along a step of the tissue, and stops where it went under whole tissue', () => {
  const sheet = skin(), at = 9.37, span = blocked => {
    // Between y = 9 and 12.5 the tissue beyond the blade lies 1.5 cells lower; or there is as much on both sides, and only what is deeper was cut.
    const low = (x, y) => y > 9 && y < 12.5 && (blocked || x >= at), top = (x, y) => TOP - .5 - (low(x, y) ? 1.5 : 0);
    const rows = links(() => at, {inside: (x, y, z) => z < (low(at, y) ? TOP - 2 : TOP - .5)}), lip = (x, y, z) => !blocked && z > top(x, y) ? -1 : x >= at ? 1 : 0;
    const cut = [...build(rows, tissue(lip, [[0, 0, 0], [0, 0, 0]]), sheet).delta.values()].reduce((a, b) => b.wall.wall.length > a.wall.wall.length ? b : a), {positions} = cut.wall;
    const ys = Array.from({length: positions.length / 3}, (_, v) => get(positions, v)).filter(q => Math.abs(q[2] - skinAt(q[0], q[1])) < .1).map(q => q[1]);
    return Math.max(...ys) - Math.min(...ys);
  };
  assert.ok(span(false) > 8.5, `along a step it is ${span(false)} long`);
  assert.ok(span(true) < 4, `over whole tissue it is ${span(true)} long`);
});

test('two sheets in line are one cut when nothing joins the tissue between them', () => {
  const sheet = skin(), at = 9.37, drawn = blocked => {
    // For a millimetre there was nothing to cut: tissue on one side of the blade only, down to the bottom; or the blade left a bridge.
    const gap = y => y > 10.5 && y < 11.6, rows = links(() => at, {inside: (x, y) => !gap(y)}), lip = (x, y) => !blocked && gap(y) && x >= at ? -1 : x >= at ? 1 : 0;
    return [...build(rows, tissue(lip, [[0, 0, 0], [0, 0, 0]]), sheet).delta.values()].filter(c => c.wall.wall.length > 100);
  };
  const [one, ...none] = drawn(false), n = one.wall.positions.length / 3;
  assert.equal(none.length, 0);
  for (let v = 0; v < n; v++) assert.deepEqual(get(one.wall.positions, one.facing.vertex[v]), get(one.wall.positions, v));
  assert.equal(drawn(true).length, 2);
});
