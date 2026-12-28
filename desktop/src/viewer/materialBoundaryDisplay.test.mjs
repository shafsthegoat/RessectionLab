import assert from 'node:assert/strict';
import test from 'node:test';
import {BufferAttribute,BufferGeometry,Matrix3,Vector3} from 'three';
import {CUT_WALL_MOTION, CUT_WALL_NORMAL, CutBoundaryTransport} from './cutBoundaryTransport.ts';
import {labelWallOffset,materialWallGeometry, materialWallPose, poseMaterialWallInPlace, posePialPatch,prepareEpisodeWallPose,reuseNativeWallBuffers} from './materialBoundaryDisplay.ts';

// A generated two-element transport (as in cutBoundaryTransport.test.mjs) and a small wall whose lattice nodes lie in
// both elements' cells; one vertex is welded to nothing (no pia), the rest follow their nodes.
const shape = [2, 2, 2];
const affine = [[0, -2, 0, 125], [1, 0, 0, -30], [0, 0, 3, 12], [0, 0, 0, 1]];
const packetOf = second => ({
  schema: 'resectionlab.cut-boundary-transport.v1', sceneId: 'source', originIndex: [0, 0, 0],
  elementCounts: [2, 1, 1], cellsPerElement: 1, motionBoundMm: 4, owners: [[0, 0], [4, 1]],
  elements: [[0, Array.from({length: 8}, (_, i) => [i & 4 ? 1 : 0, 0, 0]).flat()], [1, Array.from({length: 8}, () => [second, 0, 0]).flat()]],
});
const result = {
  positions: Float32Array.of(0, 0, 0, .25, 0, 0, .5, .1, 0, 1.2, .2, .1),
  normals: Float32Array.of(1, 0, 0, 0, 1, 0, 0, 0, 1, .6, .8, 0),
  vertexNodes: Int32Array.of(0, 1, -1, -1, 1, -1, -1, -1, 1, 2, -1, -1, 2, 3, -1, -1),
  vertexWeights: Float32Array.of(.5, .5, 0, 0, 1, 0, 0, 0, .25, .75, 0, 0, .5, .5, 0, 0),
  nodes: {positions: Float32Array.of(0, 0, 0, .25, 0, 0, .5, 0, 0, 1.25, 0, 0), owners: Int32Array.of(0, 0, 4, 4)},
  pialFace: Int32Array.of(-1, -1, -1, -1), pialBary: new Float32Array(12),
  wall: Uint32Array.of(0, 1, 2, 1, 3, 2), tint: new Float32Array(12), tissue: new Float32Array(16),
};

test('an episode draws the completed label band while the newer target waits',async()=>{
  const {OperativeSourceScene}=await import('./operativeSourceScene.ts');
  const scene=Object.create(OperativeSourceScene.prototype),applied=[];
  scene.materialBand={target:{view:{episodeDisplay:{episodeId:'ep',revision:50,fieldRevisions:{materialBoundaryV1:40}}},
    material:{bandDigest:'waiting',labelBoundary:{}}},appliedSeq:0,seq:1,inFlight:1,ahead:[]};
  scene.bandSentAt=new Map([[1,{reference:true,wallRevision:20}]]);
  scene.logAsync=()=>{};
  scene.sendMaterialBand=()=>{};
  scene.drawMaterialBand=(seq,result,build,merge,held,timing)=>{
    applied.push(seq);scene.materialBand.drawn={result,wallRevision:timing.sent.wallRevision};
  };
  scene.applyMaterialBand(1,{digest:'ready',stats:{ms:{},vertices:0,wallTriangles:0}});
  assert.deepEqual(applied,[1]);
  assert.deepEqual(scene.episodeWallStatus,{episodeId:'ep',ageTicks:30,fieldRevision:50,wallRevision:20,pending:true});
});

test('label-wall motion uses nearest-sample tie-to-even and the nearest patch cell box',()=>{
  const offset=new Vector3(),gradient=new Matrix3();
  const original=new Map([[0,2],[4,5]]);
  assert.equal(labelWallOffset([.5,0,0],4,shape,original,undefined,offset,gradient),true);
  assert.deepEqual(offset.toArray(),[0,0,1]);
  // The exact half-sample tie resolves to fine sample 4 (source cell 4); just below it belongs to source cell 0.
  labelWallOffset([.5-1e-6,0,0],4,shape,original,undefined,offset,gradient);
  assert.deepEqual(offset.toArray(),[0,1,0]);
  const transport=CutBoundaryTransport.decode({...packetOf(2),owners:[[4,1]]},'source',shape,affine);
  assert.ok(transport);
  labelWallOffset([0,.2,0],4,shape,new Map(),transport,offset,gradient);
  assert.deepEqual(offset.toArray(),[0,-1,0]);
});

test('the opt-in wall uses one scene-fixed field through a recenter and between split pieces',()=>{
  const rows=Buffer.alloc(27*28);
  for(let i=0;i<27;i++){
    rows.writeUInt32LE(i,28*i);
    rows.writeDoubleLE(1+Math.floor(i/9)/2,28*i+4);
  }
  const backgroundShift={revision:1,phaseIndex:[0,0,0],subSamplesPerAxis:4,nodesLE:rows.toString('base64')};
  const base=64, split=Buffer.alloc(2*base);
  for(let i=0;i<base;i++)split.writeInt16LE([0,-1,-1,1][i%4],2*i);
  const corners=extra=>Array.from({length:8},(_,i)=>[1+(i&4?.5:0)+extra,0,0]).flat();
  const before={...packetOf(2),backgroundShift,pieceIndexBase:base,owners:[[0,-1]],
    elements:[[-1,corners(.5)],[-4,corners(1)]],splitBlocks:[[[-1,-4],split.toString('base64')]]};
  const after={...packetOf(2),backgroundShift,originIndex:[1,0,0],elementCounts:[1,1,1],owners:[],elements:[]};
  const near=CutBoundaryTransport.decode(before,'source',shape,affine);
  const far=CutBoundaryTransport.decode(after,'source',shape,affine);
  assert.ok(near&&far);
  const offset=new Vector3(),gradient=new Matrix3(),moved=new Map([[0,4],[4,0]]);
  for(const [point,expected] of [
    [[0,0,-.375],-.875], [[0,0,.375],-1.125], [[0,0,0],-.625], [[1,0,0],-.875],
  ]){
    assert.equal(labelWallOffset(point,4,shape,moved,near,offset,gradient),true);
    assert.deepEqual(offset.toArray(),[0,expected,0]);
  }
  labelWallOffset([0,0,0],4,shape,moved,far,offset,gradient);
  assert.deepEqual(offset.toArray(),[0,-.625,0]);
  const input={...result,labelSamplesPerAxis:4,labelRestPositions:Float64Array.from(result.positions)};
  const posed=materialWallPose(input,far,null,shape,undefined,undefined,undefined,[...moved]);
  assert.deepEqual(Array.from(posed.motion.slice(0,4)),[0,-.625,0,1]);
  const worker=prepareEpisodeWallPose({type:'band-pose',seq:1,input,packet:after,sceneId:'source',shape,affine,grid:null,moved:[...moved]});
  assert.deepEqual(worker.motion,posed.motion);
  const invalid={...before,backgroundShift:{...backgroundShift,nodesLE:rows.subarray(0,29).toString('base64')}};
  assert.equal(CutBoundaryTransport.decode(invalid,'source',shape,affine),undefined);
  assert.equal(CutBoundaryTransport.decode({...before,splitBlocks:[]},'source',shape,affine),undefined);
});

test('a wall re-posed in place equals the wall built for the new pose, and only its pose attributes are written', () => {
  const before = CutBoundaryTransport.decode(packetOf(2), 'source', shape, affine);
  const after = CutBoundaryTransport.decode(packetOf(3), 'source', shape, affine);
  assert.ok(before && after);
  const drawn = materialWallGeometry(result, before, null, [0, 0, 1], 1, shape).wall;
  const fresh = materialWallGeometry(result, after, null, [0, 0, 1], 1, shape);
  const held = Object.fromEntries(Object.entries(drawn.attributes).map(([k, a]) => [k, a.array]));
  const heldCopies = Object.fromEntries(Object.entries(held).map(([k, a]) => [k, a.slice()]));
  const posed = poseMaterialWallInPlace(drawn, result, after, null, shape);
  assert.ok(posed.changed > 0);
  assert.equal(posed.bound, fresh.bound);
  assert.equal(posed.boundNodes, fresh.boundNodes);
  assert.deepEqual(Array.from(posed.current), Array.from(fresh.current));
  for (const [name, attribute] of Object.entries(drawn.attributes)) {
    assert.equal(attribute.array, held[name], `${name} stays resident`);
    assert.deepEqual(Array.from(attribute.array), Array.from(fresh.wall.getAttribute(name).array), name);
    if (name !== CUT_WALL_MOTION && name !== CUT_WALL_NORMAL) assert.deepEqual(Array.from(attribute.array), Array.from(heldCopies[name]), `${name} unwritten`);
  }
  assert.ok(drawn.getAttribute(CUT_WALL_MOTION).updateRanges.length > 0);
  assert.notDeepEqual(Array.from(heldCopies[CUT_WALL_MOTION]), Array.from(drawn.getAttribute(CUT_WALL_MOTION).array));
  // The same pose again writes nothing.
  drawn.getAttribute(CUT_WALL_MOTION).clearUpdateRanges(); drawn.getAttribute(CUT_WALL_NORMAL).clearUpdateRanges();
  assert.equal(poseMaterialWallInPlace(drawn, result, after, null, shape).changed, 0);
  assert.equal(drawn.getAttribute(CUT_WALL_MOTION).updateRanges.length, 0);
});

test('the fluid floor of a band wall read from its arrays equals the floor read through attribute accessors', async () => {
  const THREE = await import('three');
  const {OperativeSourceScene} = await import('./operativeSourceScene.ts');
  const transport = CutBoundaryTransport.decode(packetOf(2), 'source', shape, affine);
  const {wall} = materialWallGeometry(result, transport, null, [0, 0, 1], 1, shape);
  wall.setAttribute('cavityKeep', new THREE.BufferAttribute(Float32Array.of(4, -1, -1, -1), 1));
  const floorOf = geometry => {
    const mesh = new THREE.Mesh(geometry);
    mesh.userData.cavityOwnerNormals = geometry.getAttribute('ownerNormal');
    const scene = {cavityWalls: [{mesh}], cavitySourceAt: () => 0, cavityInput: {moved: []}, fluidFloorVisible: () => true,
      cavityPickShifts: new Map(), shape};
    return OperativeSourceScene.prototype.fluidFloorGeometry.call(scene, 4096).triangles;
  };
  // The same wall with every attribute interleaved: the accessor path.
  const interleaved = new THREE.BufferGeometry();
  for (const [name, attribute] of Object.entries(wall.attributes)) {
    const buffer = new THREE.InterleavedBuffer(Float32Array.from(attribute.array), attribute.itemSize);
    interleaved.setAttribute(name, new THREE.InterleavedBufferAttribute(buffer, attribute.itemSize, 0));
  }
  interleaved.setIndex(wall.index);
  const fast = floorOf(wall), slow = floorOf(interleaved);
  assert.equal(fast.length, 1);
  assert.deepEqual(fast, slow);
});

test('native wall and pial patch bounds equal the Three bounds at every pose', () => {
  const reference = new BufferGeometry();
  const compare = geometry => {
    reference.setAttribute('position', geometry.getAttribute('position'));
    reference.computeBoundingBox();
    reference.computeBoundingSphere();
    assert.deepEqual(geometry.boundingBox, reference.boundingBox);
    assert.deepEqual(geometry.boundingSphere, reference.boundingSphere);
  };
  const {wall} = materialWallGeometry({...result,positions:result.positions.slice(),nativeFront:true}, undefined, null, [0,0,1], 1, shape);
  compare(wall);
  const pial = {geometry:wall,triangles:result.wall};
  const patch = {face:Int32Array.of(0,1),bary:Float32Array.of(.5,.25,.25,.1,.3,.6),triangles:new Uint32Array()};
  const clipped = posePialPatch({nativeFront:true,patch}, pial);
  compare(clipped);
  wall.getAttribute('position').setXYZ(3, -1.2, 3.5, -.1);
  posePialPatch({nativeFront:true,patch}, pial, clipped);
  compare(clipped);
  compare(posePialPatch({nativeFront:true,patch:{face:new Int32Array(),bary:new Float32Array(),triangles:new Uint32Array()}},pial));
});

test('same-buffer native adoption preserves already queued position and index uploads', () => {
  const position = result.positions, index = result.wall;
  const previous = new BufferGeometry().setAttribute('position', new BufferAttribute(position,3)).setIndex(new BufferAttribute(index,1));
  const next = new BufferGeometry().setAttribute('position', new BufferAttribute(position,3)).setIndex(new BufferAttribute(index,1));
  const oldPosition = previous.getAttribute('position'), oldIndex = previous.getIndex();
  oldPosition.addUpdateRange(0,3); oldPosition.needsUpdate = true;
  oldIndex.addUpdateRange(3,3); oldIndex.needsUpdate = true;
  reuseNativeWallBuffers(previous,next);
  assert.equal(next.getAttribute('position'),oldPosition);
  assert.equal(next.getIndex(),oldIndex);
  assert.deepEqual(oldPosition.updateRanges,[{start:0,count:3}]);
  assert.deepEqual(oldIndex.updateRanges,[{start:3,count:3}]);
  assert.equal(oldPosition.version,1);
  assert.equal(oldIndex.version,1);
});

test('the cavity clip compares only the reported region and uploads the box of the texels that changed', async () => {
  const {CavityClip, setTextureBoxUpload, releaseTextureBoxUpload} = await import('./operativeSourceScene.ts');
  const size = [6, 7, 8], count = 6 * 7 * 8, field = values => ({values, size, origin: [0, 0, 0], step: .5});
  const a = new Float32Array(count), b = new Float32Array(count);
  const at = (x, y, z) => (x * 7 + y) * 8 + z;
  a[at(1, 1, 1)] = 1;
  b.set(a); b[at(2, 3, 4)] = 1; b[at(3, 3, 5)] = .999;
  const boxes = [], upload = (texture, min, max) => { boxes.push([min, max]); return true; };
  setTextureBoxUpload(upload);
  try {
    const clip = new CavityClip(), fresh = new CavityClip();
    clip.set(field(a), .5);
    const done = clip.set(field(b), .5, true, {lo: [2, 3, 4], hi: [4, 4, 6]});
    fresh.set(field(b), .5);
    assert.deepEqual(done, {compared: 4, changed: 2, upload: 'box', texels: 4});
    // Texture axes: width = field z, height = y, depth = x.
    assert.deepEqual(boxes, [[[4, 3, 2], [6, 4, 4]]]);
    assert.deepEqual(Array.from(clip.uniforms.uCavity.value.image.data), Array.from(fresh.uniforms.uCavity.value.image.data));
    assert.equal(clip.uniforms.uCavity.value.version, 1);         // no whole upload asked
    // An empty region changes nothing; a renderer that cannot upload the box falls back to the whole texture.
    assert.deepEqual(clip.set(field(b.slice()), .5, true, {lo: [0, 0, 0], hi: [0, 0, 0]}).upload, 'none');
    releaseTextureBoxUpload(upload);
    const c = b.slice(); c[at(5, 6, 7)] = 1;
    assert.equal(clip.set(field(c), .5, true).upload, 'whole');
    assert.equal(clip.uniforms.uCavity.value.version, 2);
  } finally { releaseTextureBoxUpload(upload); }
});
