import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {cutLineOf, cutLineText, cutSiteOf, inspectionSite} from './cutInspection.ts';
import {inspectCutMicroscope, microscopeCamera, withUp} from './microscope.ts';

// A square shaft 2 mm wide and 8 mm deep cut into a flat surface at z = 0 (world mm, outward +z): four wall faces facing inward,
// a floor facing up at z = -8, and the surface plate with a 2 x 2 hole (or covered, for the overhang case).
function box(covered = false, w = 1) {
  const positions = [], normals = [], index = [];
  const quad = (a, b, c, d, n, into) => { const i = positions.length / 3; for (const p of [a, b, c, d]) { positions.push(...p); normals.push(...n); } index.push(i, i + 1, i + 2, i, i + 2, i + 3); void into; };
  const z0 = -8;
  quad([-w, -w, z0], [w, -w, z0], [w, w, z0], [-w, w, z0], [0, 0, 1]);                 // floor
  quad([-w, -w, z0], [-w, -w, 0], [w, -w, 0], [w, -w, z0], [0, 1, 0]);                  // walls, normals into the cavity
  quad([-w, w, z0], [w, w, z0], [w, w, 0], [-w, w, 0], [0, -1, 0]);
  quad([-w, -w, z0], [-w, w, z0], [-w, w, 0], [-w, -w, 0], [1, 0, 0]);
  quad([w, -w, z0], [w, -w, 0], [w, w, 0], [w, w, z0], [-1, 0, 0]);
  const plate = {positions: [], index: []};   // a plate of 0.5 mm cells with a hole over the bore (none when covered)
  for (let x = -9; x < 9; x += .5) for (let y = -9; y < 9; y += .5) {
    if (!covered && Math.abs(x + .25) < w && Math.abs(y + .25) < w) continue;
    const i = plate.positions.length / 3; plate.positions.push(x, y, 0, x + .5, y, 0, x + .5, y + .5, 0, x, y + .5, 0); plate.index.push(i, i + 1, i + 2, i, i + 2, i + 3);
  }
  return {wall: {positions, index, normals}, others: [{positions: plate.positions, index: plate.index}]};
}
const base = {target: [0, 0, 0], outward: [0, 0, 1], angleDeg: 28, azimuthDeg: 0, workingDistanceMm: 160, fieldMm: 42, focusOffsetMm: 0, light: 2.5};

test('an open 2 mm bore: the floor is seen near the axis and not from 28 degrees; the camera is near-axis', () => {
  const {wall, others} = box(false), site = cutSiteOf(wall, others, [0, 0, 1], [0, 0, 2]);
  assert.ok(site && site.floor.length >= 3);
  assert.ok(Math.abs(site.depthMm - 8) < 1e-9);
  const dir = deg => { const a = deg * Math.PI / 180; return [Math.sin(a), 0, Math.cos(a)]; };
  assert.equal(site.floor.every(p => !site.blocked(p, dir(0))), true, 'on axis the whole floor sample is clear');
  assert.equal(site.floor.some(p => !site.blocked(p, dir(28))), false, '28 degrees: the 2 mm bore hides its 8 mm floor');
  const found = inspectCutMicroscope(site, base, dir(28));
  assert.equal(found.floorVisible, found.sampled);
  assert.ok(found.settings.angleDeg <= 6, `${found.settings.angleDeg}`);
  assert.ok(found.settings.fieldMm < 42 && found.settings.fieldMm >= 12);
  const camera = microscopeCamera(found.settings);
  assert.ok(camera.position[2] > camera.target[2] + 150, 'the camera looks down the bore from outside');
});

test('a covered cut (retained surface over it) reports no floor in any near-axis view and the view stays the least obstructed', () => {
  const {wall, others} = box(true), site = cutSiteOf(wall, others, [0, 0, 1], null);
  const found = inspectCutMicroscope(site, base, [0, 0, 1]);
  assert.equal(found.floorVisible, 0);
});

test('inspection snapshot preserves tile order, displacement, posed normals and world transforms', () => {
  const {wall, others} = box(false);
  const attr = (array, itemSize = 3) => ({array: Float32Array.from(array), itemSize, normalized: false});
  const matrix = [1,0,0,0, 0,1,0,0, 0,0,1,0, 1,0,0,1];
  const surface = ({positions, index}) => ({position: attr(positions), matrix, index: Uint32Array.from(index)});
  const tile = (start, end) => ({
    ...surface({positions: wall.positions.slice(start*3,end*3).map((x,i) => i%3 === 0 ? x-1 : x),
      index: wall.index.slice(start/4*6,end/4*6).map(x => x-start)}),
    normal: attr(new Array((end-start)*3).fill(0)),
    posedNormal: attr(wall.normals.slice(start*3,end*3)),
    motion: attr(Array(end-start).fill([1,0,0,1]).flat(),4),
  });
  const request = {walls: [tile(0,4),tile(4,20)], others: others.map(surface), outward: [0,0,1]};
  const copy = structuredClone(request);
  request.walls[0].position.array.fill(100);
  const actual = inspectionSite(copy, [1,0,2]);
  const translate = s => ({...s, positions: s.positions.map((x,i) => i%3 === 0 ? x+1 : x)});
  const expected = cutSiteOf(translate(wall), others.map(translate), [0,0,1], [1,0,2]);
  assert.deepEqual(actual.floor, expected.floor);
  assert.deepEqual(actual.mouth, expected.mouth);
  assert.equal(actual.depthMm, expected.depthMm);
  assert.equal(inspectCutMicroscope(actual,base,[0,0,1]).floorVisible,expected.floor.length);
});

test('bounded bone inspection agrees with exhaustive rays and stops once the best possible angle wins',()=>{
  for(const covered of [false,true]){
    const {wall,others}=box(covered);
    const sites=[false,true].map(fast=>cutSiteOf(wall,others,[0,0,1],[0,0,2],fast));
    const probes=[0,0],results=sites.map((site,i)=>inspectCutMicroscope({...site,
      blocked:(...args)=>{probes[i]++;return site.blocked(...args);}},base,[0,0,1]));
    assert.deepEqual(results[0],results[1]);
    if(!covered)assert.ok(probes[1]<probes[0]/10);
    for(const point of sites[0].floor)for(let i=-12;i<=12;i++){
      const dir=[Math.sin(i/20),0,Math.cos(i/20)];
      assert.equal(sites[0].blocked(point,dir),sites[1].blocked(point,dir));
    }
  }
});

test('the bone inspection card reports the first visible surface within the bore only', async()=>{
  const {visibleBoneBed}=await import('./cutInspection.ts');
  const camera={position:[0,0,160],target:[0,0,0],up:[0,1,0]};
  const pick=object=>()=>({object,distance:160});
  assert.equal(visibleBoneBed(camera,pick('source-native-wall:bone')),'Cut bone visible');
  assert.equal(visibleBoneBed(camera,pick('source-surface:dura')),'Assumed dura visible');
  assert.equal(visibleBoneBed(camera,pick('source-native-patch:skin')),'Floor unclear');
  assert.equal(visibleBoneBed(camera,()=>null),'Floor unclear');
  assert.equal(visibleBoneBed(camera,()=>({object:'source-surface:dura',distance:190})),'Floor unclear');
  assert.equal(visibleBoneBed(camera,(_,dir)=>({object:dir[0]>.003?'source-native-patch:dura':'source-native-wall:bone',distance:160})),
    'Assumed dura visible');
});

// A slit .5 mm wide in a layer 6 mm thick over z = -6, along a line that bends by `turn` rad every millimetre; `deep(s)` is its depth at s mm. The
// blade leaned `lean` rad to one side.
function slit(lengthMm, deep, {turn = 0, lean = 0} = {}) {
  const positions = [], index = [], depth = [], total = [];
  let x = 0, y = 0, heading = 0, last;
  for (let s = 0; s <= lengthMm; s++) {
    const n = [-Math.sin(heading), Math.cos(heading)], d = deep(s), row = [];
    for (const side of [-1, 1]) for (let k = 0; k <= 6; k++) {
      const z = -d * k / 6, off = .25 * side - z * Math.tan(lean);
      row.push(positions.length / 3); positions.push(x + n[0] * off, y + n[1] * off, z); depth.push(-z); total.push(6);
    }
    if (last) for (const [from, to] of [[0, 6], [7, 13]]) for (let k = from; k < to; k++) index.push(last[k], row[k], row[k + 1], last[k], row[k + 1], last[k + 1]);
    if (last && d < 6) index.push(last[6], row[6], row[13], last[6], row[13], last[13]);   // tissue left under it
    last = row; x += Math.cos(heading); y += Math.sin(heading); heading += turn;
  }
  return {positions, index, depth, total, normals: positions.map((_, i) => i % 3 === 2 ? 1 : 0)};
}
const ramp = s => s <= 28 ? 6 : 6 - (s - 28) * .75;

test('a cut is measured from end to end: its length, its depths and how much of it is through, on a straight line, a bent one and a leaned blade', () => {
  for (const shape of [{}, {turn: .04}, {lean: .3}, {turn: -.06, lean: .2}]) {
    const {line} = cutLineOf(slit(35, ramp, shape), [], [0, 0, 1], [30, 0, 0]);
    const slant = 1 / Math.cos(shape.lean ?? 0);
    assert.ok(Math.abs(line.lengthMm - 35) < 1.6, `${JSON.stringify(shape)} length ${line.lengthMm}`);
    assert.ok(Math.abs(line.depthMm[1] - 6 * slant) < .4 && line.depthMm[0] < 2, `depths ${line.depthMm}`);
    assert.ok(Math.abs(line.throughMm - 28.5) < 1.6, `through ${line.throughMm}`);
    const depths = line.probes.map(p => p.depthMm), ends = [depths[0], depths.at(-1)].sort((a, b) => a - b);
    assert.equal(depths.length, 6);
    assert.ok(ends[0] < 1.6 && Math.abs(ends[1] - 6 * slant) < .4, `the shallow end shows: ${depths}`);
  }
  assert.equal(cutLineOf({positions: [], index: [], normals: []}, [], [0, 0, 1], null), null);
});

test('the view of a long narrow cut shows all of it down to its floor, with the way up it had', () => {
  const wall = slit(35, ramp, {lean: .3}), site = cutLineOf(wall, [], [0, 0, 1], null), found = inspectCutMicroscope(site, base, [0, 0, 1]);
  assert.equal(found.floorVisible, found.sampled, 'every sampled part of the floor is seen');
  assert.ok(found.settings.fieldMm >= 35 && found.settings.fieldMm < 50);
  assert.equal(found.line, site.line);
  const up = [Math.SQRT1_2, Math.SQRT1_2, 0], camera = withUp(microscopeCamera(found.settings), up);
  assert.ok(camera.up.reduce((sum, v, i) => sum + v * up[i], 0) > .95);
  assert.ok(Math.abs(camera.up.reduce((sum, v, i) => sum + v * (camera.position[i] - camera.target[i]), 0)) < 1e-6);
});

test('the whole of a long cut is in a pane of any shape, whichever way it runs', () => {
  for (const aspect of [.6, .8, 1, 1.7]) for (const long of [20, 44, 50]) {
    const site = cutLineOf(slit(long, ramp, {lean: 0}), [], [0, 0, 1], null), {settings, line} = inspectCutMicroscope(site, base, [0, 0, 1], aspect);
    assert.ok(Math.min(settings.fieldMm, aspect * settings.fieldMm) > line.lengthMm + 5, `${long} mm in a field ${settings.fieldMm} mm high, aspect ${aspect}`);
    assert.ok(Math.abs(line.seenMm - line.lengthMm) < 1e-9);
  }
  const {line} = cutLineOf(slit(70, ramp, {lean: 0}), [], [0, 0, 1], [0, 0, 0]);
  assert.ok(line.seenMm < 54 && line.lengthMm > 65);
  assert.match(cutLineText(line, false), /mm long, 5\d mm of it in the picture, /);
});

test('only the labelled display says how much of a cut reaches the bone', () => {
  const line = {lengthMm: 35.2, depthMm: [.75, 6.21], seenMm: 35.2, throughMm: 28.7, along: [1, 0, 0], probes: []};
  assert.equal(cutLineText(line, false), 'Cut in view: 35 mm long, 0.8 to 6.2 mm deep.');
  assert.match(cutLineText(line, true), /reaches the bone along 29 mm/);
  // The depths beside the cut are written for the assisted display only.
  const css = readFileSync(new URL('./viewer.css', import.meta.url), 'utf8');
  assert.match(css, /\.rl-viewer\[data-field-display="unassisted"\] \.inspect-depth \{ display:none; \}/);
});
