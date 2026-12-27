import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {foldField, pialFold, PialAppearance} from './pialAppearance.ts';

// A corrugated sheet z = A sin(2πx/L): crowns at sin = 1, fundi at sin = -1, outward +z.
function sheet(n = 120, step = .5, A = 2.5, L = 16) {
  const positions = [], normals = [], triangles = [];
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const x = i * step, y = j * step, z = 30 + A * Math.sin(2 * Math.PI * x / L);
    const dz = A * 2 * Math.PI / L * Math.cos(2 * Math.PI * x / L), l = Math.hypot(dz, 1);
    positions.push(x + 10, y + 10, z); normals.push(-dz / l, 0, 1 / l);
  }
  for (let i = 0; i + 1 < n; i++) for (let j = 0; j + 1 < n; j++) {
    const a = i * n + j, b = a + n;
    triangles.push(a, b, a + 1, a + 1, b, b + 1);
  }
  return {positions: Float32Array.from(positions), normals: Float32Array.from(normals), triangles: Uint32Array.from(triangles), n, step, A, L};
}

test('the fold is positive on gyral crowns and negative in sulcal fundi, from the mesh alone', () => {
  const s = sheet();
  const fold = pialFold(s.positions, s.normals, s.triangles);
  let crown = 0, fundus = 0, crowns = 0, fundi = 0;
  for (let i = 20; i < s.n - 20; i++) for (let j = 20; j < s.n - 20; j++) {
    const v = i * s.n + j, phase = Math.sin(2 * Math.PI * i * s.step / s.L);
    if (phase > .95) { crown += fold[v]; crowns++; }
    if (phase < -.95) { fundus += fold[v]; fundi++; }
  }
  assert.ok(crown / crowns > .2, `crown ${crown / crowns}`);
  assert.ok(fundus / fundi < -.2, `fundus ${fundus / fundi}`);
});

test('the fold field is one texture read at the rest point: the same tissue point gives the same value', () => {
  const s = sheet();
  const field = foldField(s.positions, s.normals, s.triangles);
  const appearance = new PialAppearance();
  appearance.set(field, [0, 0, 1]);
  assert.equal(appearance.uniforms.uFoldOn.value, true);
  const crown = [10 + 4, 30, 30 + 2.5], fundus = [10 + 12, 30, 30 - 2.5];
  assert.ok(appearance.foldAt(crown) > .2, `${appearance.foldAt(crown)}`);
  assert.ok(appearance.foldAt(fundus) < -.2, `${appearance.foldAt(fundus)}`);
  // Off the sheet (no pia) the field is neutral.
  assert.ok(Math.abs(appearance.foldAt([-50, -50, -50])) < .01);
  appearance.dispose();
});

test('installing the appearance changes only the program key and shader text, never geometry', () => {
  const appearance = new PialAppearance();
  const material = new THREE.MeshStandardMaterial();
  const key = material.customProgramCacheKey();
  appearance.install(material, 'sourcePialVoxel', {uCavityOn: {value: false}, uCavity: {value: null}, uCavityOrigin: {value: new THREE.Vector3()}, uCavityStep: {value: 1}});
  assert.notEqual(material.customProgramCacheKey(), key);
  const shader = {uniforms: {}, vertexShader: '#include <begin_vertex>', fragmentShader: '#include <color_fragment>\n#include <opaque_fragment>'};
  material.onBeforeCompile(shader, null);
  assert.match(shader.vertexShader, /attribute vec3 sourcePialVoxel;/);
  assert.match(shader.vertexShader, /vFoldRest=sourcePialVoxel;/);
  assert.ok(shader.uniforms.uFold && shader.uniforms.uFoldCavity);
  assert.equal(shader.uniforms.uOperativePia.value,false);
  assert.match(shader.fragmentShader,/if\(uOperativePia\)[\s\S]*vec3 key=reflectedLight.directDiffuse/);
  assert.match(shader.fragmentShader,/float oblique=max\(dot\(normal,/);
  assert.match(shader.fragmentShader,/outgoingLight\+=key\*\(.*slope/);
  assert.match(shader.fragmentShader, /#include <opaque_fragment>/);
});

test('a cortical mark is barycentric in material space and clears on another selection or episode',()=>{
  const appearance=new PialAppearance(),mesh=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial());
  mesh.geometry.setAttribute('sourcePialVoxel',new THREE.Float32BufferAttribute([1,2,3,5,2,3,1,4,3],3));
  appearance.install(mesh.material,'sourcePialVoxel');
  const shader={uniforms:{},vertexShader:'#include <begin_vertex>',fragmentShader:'#include <opaque_fragment>'};
  mesh.material.onBeforeCompile(shader,null);
  const mark=shader.uniforms.uLandmark.value;
  const hit={object:mesh,point:new THREE.Vector3(99,99,99),face:{a:0,b:1,c:2},barycoord:new THREE.Vector3(.25,.25,.5)};
  appearance.mark('A',hit);
  assert.deepEqual(mark.toArray(),[2,3,3,.46]);
  appearance.syncEpisode('A');
  assert.equal(mark.w,.46);
  appearance.syncEpisode('B');
  assert.equal(mark.w,0);
  appearance.mark('B',hit);
  appearance.mark('B',null);
  assert.equal(mark.w,0);
});

test('one landmark follows only its owned sub-sample through a free-body split and leaves with it',()=>{
  const appearance=new PialAppearance(),root=new THREE.Scene();
  const sheet=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshStandardMaterial());
  sheet.geometry.setAttribute('sourcePialVoxel',new THREE.Float32BufferAttribute([1,2,3,2,2,3,1,3,3],3));
  const hit={object:sheet,face:{a:0,b:1,c:2},barycoord:new THREE.Vector3(1,0,0)};
  const make=id=>{
    const body=new THREE.Mesh(new THREE.BufferGeometry());
    body.name='free-body:'+id;body.userData.nativeBody=id;root.add(body);
    return body;
  };
  const a=make(1048576),b=make(1048577);
  // Rest centre (1,2,3) in a 6³ grid is cell 51, sample (2,2,2), bit 42.
  const apply=(id,mask=1<<10)=>appearance.syncEpisode('A',root,[6,6,6],
    {width:3,keys:Int32Array.of(1,51,52),rows:Uint32Array.of(id,0,0,id,0,mask,id,0,0)});
  appearance.mark('A',hit);apply(a.userData.nativeBody,1<<9);
  assert.equal(a.children.length,0,'adjacent material cannot claim the point');
  appearance.mark('A',hit);apply(a.userData.nativeBody);
  const ink=a.children[0];assert.equal(ink.geometry,a.geometry);
  assert.equal(ink.material.depthFunc,THREE.EqualDepth);
  a.position.set(4,5,6);a.rotateY(.7);root.updateMatrixWorld();
  assert.deepEqual(ink.matrixWorld.elements,a.matrixWorld.elements);
  apply(b.userData.nativeBody);
  assert.equal(a.children.length,0);assert.equal(b.children.length,1);
  apply(b.userData.nativeBody,0);assert.equal(b.children.length,0);
  apply(a.userData.nativeBody);assert.equal(a.children.length,0,'no revival on a different piece');
  appearance.dispose();
});
