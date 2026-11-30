import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {SupportedFluidGeometry,withinFluidIncidence} from './supportedFluidFilm.ts';
import {SurgicalFieldResources} from './surgicalFieldOptics.ts';

const shape=[4,4,4],affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
const left=21,right=37;

function square(x,z,restZ=2.7,radius=.4){
  const vertex=(i,j)=>[x+i,1+j,z,x+i,1+j,restZ,0,0,-1];
  const [a,b,c,d]=[vertex(-radius,-radius),vertex(radius,-radius),vertex(radius,radius),vertex(-radius,radius)];
  return [[a,b,c],[a,c,d]];
}

function fixture(volume=.1,extra={}){
  const stateId='accepted',sceneId='scene';
  const fluid={[left]:volume,...extra};
  const cells=Object.keys(fluid).map(id=>[Number(id),Number(id)-1,'supported']);
  const source={triangles:[...square(1,.7),...square(2,.7)],destination:id=>id===left-1?[1,1,2]:id===right-1?[2,1,2]:null};
  return {source,view:{stateId,scene:{sceneId,shape,affine},fluid,metrics:{},
    fieldCompositionV1:{revision:1,stateId,sceneId,source:null},
    fieldFilmSupportV1:{stateId,sceneId,outwardRas:[0,0,1],cells}}};
}

test('certified triangles conserve uneven amounts inside separate wet tiles',()=>{
  const {view,source}=fixture(.1,{[right]:.24});
  const film=new SupportedFluidGeometry().update(view,source,1);
  assert.ok(film);
  assert.deepEqual([...film.attached],[left,right]);
  assert.ok(Math.abs(film.volumeMm3-.34)<1e-12);
  const xyz=film.mesh.geometry.getAttribute('position'),alpha=film.mesh.geometry.getAttribute('color');
  const heights=new Map();
  for(let index=0;index<xyz.count;index++){
    const cell=Math.round(xyz.getX(index));
    assert.ok([1,2].includes(cell)&&Math.abs(xyz.getX(index)-cell)<=.401);
    assert.ok(Math.abs(xyz.getY(index)-1)<=.401);
    assert.ok(Math.abs(xyz.getZ(index)-.7)<1e-6);
    heights.set(cell,alpha.getW(index));
  }
  assert.ok(Math.abs(heights.get(1)-.1/.64)<1e-6);
  assert.ok(Math.abs(heights.get(2)-.24/.64)<1e-6);
});

test('a sloped supported floor fills to one horizontal level with exact partial volume',()=>{
  const {view,source}=fixture(.05);
  const slope=.4,width=.8;
  source.triangles=square(1,.7).map(triangle=>triangle.map(([x,y,z,...anchor])=>
    [x,y,z+(x-.6)*slope,...anchor]));
  const film=new SupportedFluidGeometry().update(view,source,1);
  assert.ok(film);
  const xyz=film.mesh.geometry.getAttribute('position'),alpha=film.mesh.geometry.getAttribute('color');
  const expected=.7+Math.sqrt(2*slope*.05/width);
  for(let i=0;i<xyz.count;i++)assert.ok(Math.abs(xyz.getZ(i)+alpha.getW(i)-expected)<1e-6);
});

test('owner mismatch, ambiguous authority, canopy and geometry overflow keep the stock display',()=>{
  const model=new SupportedFluidGeometry();
  const {view,source}=fixture();
  assert.equal(model.update(view,{...source,destination:()=>[1,1,0]},1),null);
  assert.equal(model.update(view,{...source,destination:()=>null},1),null);
  const covered={...source,triangles:[...source.triangles,...square(1,1.0,8)]};
  assert.equal(model.update(view,covered,1),null);
  assert.equal(model.update(fixture(.6).view,source,1),null);
  view.fieldFilmSupportV1.cells=[[left,null,'ambiguous-owner']];
  assert.equal(model.update(view,source,1),null);
});

test('normal-incidence approximation follows rotated gravity and falls back at grazing',()=>{
  const outward=new THREE.Vector3(.6,0,.8), side=new THREE.Vector3(.8,0,-.6);
  const direction=angle=>outward.clone().multiplyScalar(-Math.cos(angle)).addScaledVector(side,Math.sin(angle));
  assert.equal(withinFluidIncidence(direction(0),outward.toArray()),true);
  assert.equal(withinFluidIncidence(direction(Math.PI/9),outward.toArray()),true);
  assert.equal(withinFluidIncidence(direction(Math.PI/3),outward.toArray()),false);
  assert.equal(withinFluidIncidence(outward,outward.toArray()),false);
});

test('accepted geometry stays cached across camera and debris updates independently of source tint',()=>{
  const {view,source}=fixture();
  const resources=new SurgicalFieldResources();
  const optical=resources.update(view,'one',false,source);
  const film=optical.group.getObjectByName('field:supported-film');
  assert.ok(film);
  const direct=new THREE.Vector3(0,0,-1),grazing=new THREE.Vector3(1,0,0);
  resources.setFilmView(direct,true);
  assert.equal(film.visible,true);
  assert.equal(film.material.color.getHexString(),'aeb9b5');
  assert.equal(optical.group.getObjectByName('field:fluid').visible,false);
  resources.update({...view,debris:{[left]:.02}},'one',false,source);
  assert.equal(optical.group.getObjectByName('field:supported-film'),film);
  resources.setFilmView(grazing,true);
  assert.equal(film.visible,false);
  assert.equal(optical.group.getObjectByName('field:fluid').visible,true);
  resources.setFilmView(direct,false);
  assert.equal(film.visible,false);
  const typed=resources.update({...view,fieldCompositionV1:{...view.fieldCompositionV1,source:'modeled-blood'}},'one',false,source);
  assert.equal(typed.group.getObjectByName('field:supported-film').material.color.getHexString(),'7e1f1a');
  resources.update({...view,fieldFilmSupportV1:{...view.fieldFilmSupportV1,stateId:'old'}},'one',false,source);
  assert.equal(optical.group.getObjectByName('field:supported-film'),undefined);
  resources.clear();
});

test('the wet coat lies on the cavity floor as a thin film, clear when the blood share is unknown and pink by the ledger share',async()=>{
  const {fluidCoat,fluidTint,CLEAR_FLUID}=await import('./surgicalFieldOptics.ts');
  const {view,source}=fixture(.4);
  const clear=fluidCoat(view,source,1,null);
  assert.deepEqual([...clear.attached],[left]);
  const xyz=clear.mesh.geometry.getAttribute('position'),rgba=clear.mesh.geometry.getAttribute('color');
  // Two floor triangles of the wet cell, lifted 0.12 cell into the cavity (the owner normal points into tissue).
  assert.equal(xyz.count,6);
  for(let i=0;i<xyz.count;i++)assert.ok(Math.abs(xyz.getZ(i)-.82)<1e-6&&Math.abs(xyz.getX(i)-1)<=.41);
  // Shared floor vertices stay shared in the film (no seams or overlaps drawing the triangle edges).
  const corners=new Set();for(let i=0;i<xyz.count;i++)corners.add([xyz.getX(i),xyz.getY(i),xyz.getZ(i)].map(v=>v.toFixed(5)).join());
  assert.equal(corners.size,4);
  const tone=new THREE.Color(CLEAR_FLUID);
  assert.ok(Math.abs(rgba.getX(0)/rgba.getY(0)-tone.r/tone.g)<1e-6&&rgba.getW(0)<.3&&rgba.getW(0)>.05);
  assert.equal(clear.mesh.material.transparent,true);assert.equal(clear.mesh.material.depthWrite,false);
  // One soft wet lobe: no clearcoat mirror over the wall's own.
  assert.equal(clear.mesh.material.clearcoat,0);assert.ok(clear.mesh.material.roughness>=.25);
  // A known 2.1 % blood share tints it pink (green and blue absorbed), never grey.
  const pink=fluidCoat(view,source,1,.0213).mesh.geometry.getAttribute('color');
  assert.ok(pink.getX(0)>pink.getY(0)*1.1&&pink.getY(0)>pink.getZ(0)*0.9);
  assert.ok(fluidTint(.0213,1).g<fluidTint(0,1).g);
});

test('a remote change of the ledger blood share does not retint an unchanged local pool',()=>{
  const {view,source}=fixture(.4);
  const resources=new SurgicalFieldResources();
  const first={...view,fieldBloodFractionV1:{schema:'resectionlab.field-blood-fraction.v1',stateId:view.stateId,fraction:0,depositedBloodMm3:0,fluidAddedMm3:10,provenance:'p'}};
  const optical=resources.update(first,'one',false,undefined,source);
  const coat=optical.group.getObjectByName('field:wet-coat');
  assert.ok(coat);
  const colours=Array.from(coat.geometry.getAttribute('color').array);
  resources.update({...first,stateId:'later',fieldBloodFractionV1:{...first.fieldBloodFractionV1,stateId:'later',fraction:.5}},'one',false,undefined,source);
  assert.equal(optical.group.getObjectByName('field:wet-coat'),coat);
  assert.deepEqual(Array.from(coat.geometry.getAttribute('color').array),colours);
  // The covered cell is not drawn again as a free-field volume.
  assert.equal(optical.group.getObjectByName('field:fluid'),undefined);
  resources.clear();
});

// Closed surface: every edge is shared by exactly two triangles, wound opposite ways.
function assertClosed(geometry) {
  const index = geometry.getIndex().array, edges = new Map();
  for (let t = 0; t < index.length; t += 3) for (let e = 0; e < 3; e++) {
    const a = index[t + e], b = index[t + (e + 1) % 3], key = a < b ? `${a},${b}` : `${b},${a}`;
    edges.set(key, (edges.get(key) ?? 0) + (a < b ? 1 : -1) * 10 + 1);
  }
  for (const [key, v] of edges) assert.equal(v, 2, `edge ${key} is not shared by two opposite triangles`);
}

test('the recorded liquid is drawn as one smooth closed body per pool holding its recorded volume', async () => {
  const {poolSurface, poolTransmittance} = await import('./surgicalFieldOptics.ts');
  // A 6 x 6 x 4 block of wet cells on an identity grid, gravity -z, with two columns standing 2 cells higher
  // (the engine's liquid is not level) and an overfilled cell against the floor.
  const shape = [14, 14, 10], fluid = {}, id = (x, y, z) => String((x * 14 + y) * 10 + z);
  for (let x = 3; x < 9; x++) for (let y = 3; y < 9; y++) for (let z = 1; z < 5; z++) fluid[id(x, y, z)] = 1;
  fluid[id(3, 3, 5)] = fluid[id(3, 3, 6)] = fluid[id(3, 4, 5)] = fluid[id(3, 4, 6)] = 1;
  fluid[id(6, 6, 1)] = 4;
  const recorded = Object.values(fluid).reduce((s, v) => s + v, 0);
  const view = {stateId: 's', scene: {shape, affine: [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}, fluid,
    displayFieldPoolsV1: {gravityRasUnit: [0, 0, -1], pools: [{cells: 148, volumeMm3: recorded, topCellRasMm: [3, 3, 6], freeSurfaceHeightMm: 6.5}]}};
  const pool = poolSurface(view, .15), mesh = pool.getObjectByName('field:pool-surface'), absorption = pool.getObjectByName('field:pool-absorption');
  assert.equal(mesh.geometry, absorption.geometry);
  assert.equal(pool.userData.covered.size, 148, 'every wet cell is drawn by the body');
  const [body] = pool.userData.bodies;
  assert.ok(Math.abs(body.drawnMm3 - recorded) <= .005 * recorded, `${body.drawnMm3} vs ${recorded}`);
  // Every full cell's centre is inside the body but the raised columns' top two (the low-pass rounds a 1 x 2
  // cell column's tip just under its top cell's centre).
  assert.ok(body.fullCellsInside >= body.fullCells - 2, `${body.fullCellsInside}/${body.fullCells}`);
  assertClosed(mesh.geometry);
  // Smooth: no cell faces. Neighbouring vertex normals (0.5 mm apart) turn by under 65 degrees even where the
  // block's corner is rounded over about a millimetre, and the top of the level part lies within half a cell of
  // the recorded cells' top faces (z 4.5), the raised columns' near z 6.5.
  const p = mesh.geometry.getAttribute('position'), n = mesh.geometry.getAttribute('normal'), index = mesh.geometry.getIndex().array;
  let worst = 0;
  for (let t = 0; t < index.length; t += 3) for (let e = 0; e < 3; e++) {
    const a = index[t + e], b = index[t + (e + 1) % 3];
    worst = Math.max(worst, Math.acos(Math.min(1, n.getX(a) * n.getX(b) + n.getY(a) * n.getY(b) + n.getZ(a) * n.getZ(b))));
  }
  assert.ok(worst < THREE.MathUtils.degToRad(65), String(THREE.MathUtils.radToDeg(worst)));
  let centreTop = -Infinity, raisedTop = -Infinity;
  for (let i = 0; i < p.count; i++) {
    if (Math.hypot(p.getX(i) - 6.5, p.getY(i) - 6.5) < .8) centreTop = Math.max(centreTop, p.getZ(i));
    if (Math.hypot(p.getX(i) - 3, p.getY(i) - 3.5) < .5) raisedTop = Math.max(raisedTop, p.getZ(i));
  }
  assert.ok(Math.abs(centreTop - 4.5) < .5, String(centreTop));
  assert.ok(raisedTop > 5.6 && raisedTop < 7, String(raisedTop));
  // Only faces seen from the air are drawn (the faces against the wall face into tissue).
  assert.equal(mesh.material.side, THREE.FrontSide);
  // The transmission is the Beer-Lambert transmittance over the liquid's extent along the view ray: the deep
  // centre of a 15 % blood pool (4 mm) is opaque in green and blue and dark red.
  const [r, g, b] = poolTransmittance(.15, 4);
  assert.ok(g < .01 && b < .01 && r > 20 * g && r < .6, String([r, g, b]));
  assert.deepEqual(poolTransmittance(.15, 0), [1, 1, 1]);
  assert.equal(absorption.material.blending, THREE.MultiplyBlending);
  assert.ok(pool.userData.texture.image.data.some(v => v > 128), 'the optical field holds the body');
  // Unknown composition is drawn clear: no attenuation, only the surface.
  assert.equal(poolSurface(view, null).getObjectByName('field:pool-absorption').visible, false);
});

test('a small pool and a single deposit are smooth bodies holding their recorded volume', async () => {
  const {poolSurface} = await import('./surgicalFieldOptics.ts');
  // A 2 x 2 x 1 pocket of 0.8 mm3 cells (3.2 mm3), a 0.3 mm3 deposit and a trace beside a large pool.
  const shape = [16, 16, 8], fluid = {}, id = (x, y, z) => String((x * 16 + y) * 8 + z);
  for (const [x, y] of [[3, 3], [3, 4], [4, 3], [4, 4]]) fluid[id(x, y, 2)] = .8;
  for (let x = 9; x < 15; x++) for (let y = 9; y < 15; y++) for (let z = 1; z < 3; z++) fluid[id(x, y, z)] = 1;
  fluid[id(4, 12, 3)] = .3; fluid[id(6, 12, 3)] = 1e-300;
  const view = {stateId: 's', scene: {shape, affine: [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}, fluid,
    displayFieldPoolsV1: {gravityRasUnit: [0, 0, -1], pools: [
      {cells: 72, volumeMm3: 72, topCellRasMm: [12, 12, 2], freeSurfaceHeightMm: 2.4},
      {cells: 4, volumeMm3: 3.2, topCellRasMm: [3, 3, 2], freeSurfaceHeightMm: 2.3}]}};
  const pool = poolSurface(view, .15), bodies = pool.userData.bodies;
  const of = cell => bodies.find(b => b.cells === cell.cells && Math.abs(b.recordedMm3 - cell.mm3) < 1e-9);
  for (const cell of [{cells: 4, mm3: 3.2}, {cells: 1, mm3: .3}, {cells: 72, mm3: 72}]) {
    const body = of(cell);
    assert.ok(body && Math.abs(body.drawnMm3 - cell.mm3) <= .005 * cell.mm3, JSON.stringify(body));
  }
  // A trace of the ledger is covered but not drawn.
  assert.ok(pool.userData.covered.has(Number(id(6, 12, 3))));
  assert.equal(bodies.find(b => b.recordedMm3 < 1e-3).drawnMm3, 0);
  assertClosed(pool.getObjectByName('field:pool-surface').geometry);
});

test('the pool reflects a lamp a few degrees off the view axis with a bounded peak, screen-blended', async () => {
  const {poolSurface, poolLampHighlight, poolLampDirection, POOL_HIGHLIGHT_PEAK, POOL_LAMP_OFF_AXIS_DEG} = await import('./surgicalFieldOptics.ts');
  const eye = new THREE.Vector3(0, 0, 160), target = new THREE.Vector3(), lamp = poolLampDirection(eye, target, new THREE.Vector3(0, 1, 0));
  assert.ok(Math.abs(THREE.MathUtils.radToDeg(lamp.angleTo(new THREE.Vector3(0, 0, 1))) - POOL_LAMP_OFF_AXIS_DEG) < 1e-6);
  assert.ok(lamp.x > 0, 'toward the camera right, the side the scene lamp is offset to');
  // At the mirror direction, at the default lamp, the reflection is the bounded peak; it is a small spot: at
  // 0.6 degrees off the mirror (about 1.7 mm across the focus plane at 160 mm) it is under a tenth of it.
  const peak = poolLampHighlight(1, 1, 2.1, 160);
  assert.ok(Math.abs(peak - POOL_HIGHLIGHT_PEAK) < 1e-9, String(peak));
  assert.ok(poolLampHighlight(Math.cos(THREE.MathUtils.degToRad(.6)), 1, 2.1, 160) < .1 * peak);
  const shape = [12, 12, 12], fluid = {};
  for (let x = 3; x < 9; x++) for (let y = 3; y < 9; y++) for (let z = 1; z < 4; z++) fluid[String((x * 12 + y) * 12 + z)] = 1;
  const material = poolSurface({stateId: 's', scene: {shape, affine: [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}, fluid,
    displayFieldPoolsV1: {gravityRasUnit: [0, 0, -1], pools: [{cells: 144, volumeMm3: 144, topCellRasMm: [5, 5, 3], freeSurfaceHeightMm: 3.4}]}}, .15)
    .getObjectByName('field:pool-surface').material;
  assert.equal(material.blending, THREE.CustomBlending);
  assert.equal(material.blendDst, THREE.OneMinusSrcColorFactor);
});

test('free liquid is tinted by the ledger share, never near-white, and every wet cell is left to the liquid bodies', async () => {
  const {depositColor, poolSurface} = await import('./surgicalFieldOptics.ts');
  // A 13.5 % blood deposit one 1 mm cell deep: red, not the old near-white clear-fluid tone (the stock display
  // of free liquid where no pools are recorded).
  const c = depositColor(.135, 1);
  assert.ok(c.r > 3 * c.g && c.r > 3 * c.b && Math.max(c.r, c.g, c.b) < .7, String(c.toArray()));
  // Clear liquid shows the tissue under it (no white liquid surface).
  const clear = depositColor(0, 1);
  assert.ok(Math.min(clear.r, clear.g, clear.b) < .6);
  // The resources draw no free-field volume: the pool and the isolated deposit are both liquid bodies.
  const shape = [12, 12, 12], fluid = {};
  for (let x = 3; x < 9; x++) for (let y = 3; y < 9; y++) for (let z = 1; z < 5; z++) fluid[String((x * 12 + y) * 12 + z)] = 1;
  fluid[String((10 * 12 + 10) * 12 + 1)] = .5; // an isolated deposit away from the pool
  const stateId = 's', sceneId = 'scene';
  const view = {stateId, scene: {sceneId, shape, affine: [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}, fluid, metrics: {},
    fieldBloodFractionV1: {stateId, fraction: .135},
    displayFieldPoolsV1: {gravityRasUnit: [0, 0, -1], pools: [{cells: 144, volumeMm3: 144, topCellRasMm: [5, 5, 4], freeSurfaceHeightMm: 4.4}]}};
  assert.equal(poolSurface(view, .135).userData.covered.size, 145);
  const floor = {triangles: [], destination: () => null};
  const resources = new SurgicalFieldResources();
  const field = resources.update(view, 'h', false, undefined, floor);
  assert.equal(field.group.getObjectByName('field:fluid'), undefined);
  assert.equal(field.group.getObjectByName('field:pool').userData.bodies.length, 2);
  resources.clear();
});
