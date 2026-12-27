import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {applyMovedVertices, containMovedVertices, updatePialTarget, updateRuns, vertexFaceAdjacency} from './incrementalVertexUpdate.ts';
import {updateIndexedVertexNormals} from './surfaceNormals.ts';

function grid(n) {
  const points = new Float32Array(3 * n * n), indices = [];
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) points.set([i, j, Math.sin(i * .7) * Math.cos(j * .4)], 3 * (j * n + i));
  for (let j = 0; j + 1 < n; j++) for (let i = 0; i + 1 < n; i++) {
    const a = j * n + i;
    indices.push(a, a + 1, a + n, a + 1, a + n + 1, a + n);
  }
  indices.push(0, 0, 1); // a degenerate face with a repeated vertex
  return {points, indices: Uint32Array.from(indices)};
}

test('moved vertices update positions and normals bit-identically to the full recompute, by sub-range', () => {
  const {points, indices} = grid(40), normals = new Float32Array(points.length);
  updateIndexedVertexNormals(points, indices, normals);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(points.slice(), 3));
  geometry.setAttribute('normal', new THREE.BufferAttribute(normals.slice(), 3));
  geometry.setIndex(new THREE.BufferAttribute(indices, 1));
  geometry.computeBoundingBox(); geometry.computeBoundingSphere();
  const adjacency = vertexFaceAdjacency(indices, points.length / 3);
  let current = points;
  for (const [seed, moved] of [[1, [0, 1, 41, 800]], [2, [5, 6, 7, 1599]], [3, []]]) {
    const next = current.slice();
    for (const v of moved) next[3 * v + 2] += seed * .37, next[3 * v] -= seed * .11;
    const result = applyMovedVertices(geometry, next, null, adjacency);
    assert.equal(result.changed, moved.length);
    const full = new Float32Array(next.length);
    updateIndexedVertexNormals(next, indices, full);
    assert.deepEqual(geometry.getAttribute('position').array, next);
    assert.deepEqual(geometry.getAttribute('normal').array, full, 'normals equal the full recompute bit for bit');
    if (moved.length) {
      const ranges = geometry.getAttribute('position').updateRanges;
      assert(ranges.length > 0 && ranges.every(r => r.count < next.length), 'positions upload by sub-range');
      containMovedVertices(geometry, next, result.changedVertices);
      for (const v of moved) assert(geometry.boundingSphere.containsPoint(new THREE.Vector3().fromArray(next, 3 * v)));
    }
    geometry.getAttribute('position').clearUpdateRanges(); geometry.getAttribute('normal').clearUpdateRanges();
    current = next;
  }
});

test('update runs merge short gaps and collapse when there are too many', () => {
  assert.deepEqual(updateRuns([1, 2, 3, 10, 100], 8), [[1, 11], [100, 101]]);
  assert.deepEqual(updateRuns([0, 100, 200, 300], 8, 2), [[0, 301]]);
});

test('the resident pia target follows packets by one merge and reports exactly the vertices it changed', () => {
  const rest = Float32Array.from({length: 30}, (_, i) => i / 4), target = rest.slice();
  const step = (previous, indices, rows) => updatePialTarget(target, rest, Uint32Array.from(previous), Uint32Array.from(indices), Float32Array.from(rows.flat()));
  assert.deepEqual([...step([], [2, 5], [[9, 9, 9], [8, 8, 8]])], [2, 5]);
  assert.deepEqual([...target.subarray(6, 9)], [9, 9, 9]);
  assert.deepEqual([...step([2, 5], [5, 7], [[8, 8, 8], [7, 7, 7]])], [2, 7], 'vertex 2 returns to rest; 5 is unchanged');
  assert.deepEqual([...target.subarray(6, 9)], [...rest.subarray(6, 9)]);
  assert.deepEqual([...step([5, 7], [], [])], [5, 7]);
  assert.deepEqual([...target], [...rest]);
});

test('native atlas normals retain face order and reuse the visited set across moving and restored rows',()=>{
  const {points,indices}=grid(46),g=new THREE.BufferGeometry();
  const normals=new Float32Array(points.length);
  updateIndexedVertexNormals(points,indices,normals);
  g.setAttribute('position',new THREE.BufferAttribute(points.slice(),3));
  g.setAttribute('normal',new THREE.BufferAttribute(normals.slice(),3));
  g.setAttribute('nativeLookup',new THREE.BufferAttribute(new Float32Array(points.length),3));
  g.setIndex(new THREE.BufferAttribute(indices,1));
  const adjacency=vertexFaceAdjacency(indices,points.length/3);
  for(const movement of [.01,-.3,.4,0]){
    const next=points.slice(),changed=[300,1,45,46,47,0];
    for(const v of changed)next[3*v+2]+=movement;
    const result=applyMovedVertices(g,next,changed,adjacency);
    updateIndexedVertexNormals(next,indices,normals);
    assert.deepEqual(g.attributes.normal.array,normals);
    assert.equal(result.normalVertices.length,new Set(result.normalVertices).size);
    assert.equal(g.attributes.normal.version,0);
  }
  assert.equal(g.userData.nativePoseVersion,4);
});

test('native face cross scratch handles collisions and a collapsed display index in successive poses',()=>{
  const {points,indices}=grid(135),g=new THREE.BufferGeometry(),next=points.slice();
  const expected=new Float32Array(points.length);
  updateIndexedVertexNormals(points,indices,expected);
  g.setAttribute('position',new THREE.BufferAttribute(points.slice(),3));
  g.setAttribute('normal',new THREE.BufferAttribute(expected.slice(),3));
  g.setAttribute('nativeLookup',new THREE.BufferAttribute(new Float32Array(points.length),3));
  g.setIndex(new THREE.BufferAttribute(new Uint32Array(indices.length),1));
  const adjacency=vertexFaceAdjacency(indices,points.length/3);
  for(const scale of [.2,-.007,0]){
    for(let i=2;i<points.length;i+=3)next[i]=points[i]+Math.sin(i)*scale;
    applyMovedVertices(g,next,null,adjacency,indices);
    updateIndexedVertexNormals(next,indices,expected);
    assert.deepEqual(g.attributes.normal.array,expected);
  }
});

test('R1: the native sheet returns the same moved and renormalised vertices from reused scratch as from arrays', () => {
  const {points, indices} = grid(30), normals = new Float32Array(points.length);
  updateIndexedVertexNormals(points, indices, normals);
  const make = () => {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(points.slice(), 3));
    g.setAttribute('normal', new THREE.BufferAttribute(normals.slice(), 3));
    g.setAttribute('nativeLookup', new THREE.BufferAttribute(new Float32Array(points.length), 3));
    g.setIndex(new THREE.BufferAttribute(indices, 1));
    return g;
  };
  const adjacency = vertexFaceAdjacency(indices, points.length / 3), scratch = make(), arrays = make();
  let current = points;
  for (const [seed, moved] of [[1, [0, 1, 31, 600, 899]], [2, [5, 6, 7, 450]], [3, []], [4, [899, 0, 31]]]) {
    const next = current.slice();
    for (const v of moved) next[3 * v + 2] += seed * .37, next[3 * v] -= seed * .11;
    const candidates = [...moved].reverse();
    const prior = process.env.RESECTIONLAB_REFERENCE_PATHS;
    process.env.RESECTIONLAB_REFERENCE_PATHS = 'native-temporary-buffers';
    let b;
    try { b = applyMovedVertices(arrays, next, candidates, adjacency); } finally { process.env.RESECTIONLAB_REFERENCE_PATHS = prior ?? ''; }
    const a = applyMovedVertices(scratch, next, candidates, adjacency);
    assert.deepEqual([a.changed, a.renormalised], [b.changed, b.renormalised]);
    assert.deepEqual([...a.changedVertices], [...b.changedVertices]);
    assert.deepEqual([...(a.normalVertices ?? [])], [...(b.normalVertices ?? [])]);
    for (const name of ['position', 'normal']) assert.deepEqual(scratch.getAttribute(name).array, arrays.getAttribute(name).array);
    current = next;
  }
});
