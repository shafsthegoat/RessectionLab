import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {applyOperativeSurface} from './operativeMaterial.ts';
import {boneSurfaceFinish, cutFaceFinish, duraSheetFinish} from './sourceCutFace.ts';
import {unassistedUniform} from '../field-display.ts';

test('under the same operative lamp the dural surface has cooler reflectance and less roughness than bone',()=>{
  const settings={operativeView:'surgeon',microscope:{tissueStyle:'operative'}};
  const original=unassistedUniform.value;
  try {
    unassistedUniform.value=true;
    const bone=new THREE.MeshStandardMaterial(), dura=new THREE.MeshStandardMaterial();
    duraSheetFinish(dura);
    applyOperativeSurface(dura,'dura',settings);
    applyOperativeSurface(bone,'skull',settings);
    assert.ok(bone.color.r>bone.color.b && dura.color.b>dura.color.r);
    assert.ok(bone.roughness>dura.roughness);
    assert.equal(dura.metalness,0);
    for(const material of [bone,dura])assert.equal(material.emissive.getHex(),0);
  } finally { unassistedUniform.value=original; }
});

test('the shadow at the inner edge uses the remaining measured wall depth',()=>{
  const material=new THREE.MeshStandardMaterial();
  cutFaceFinish(material,'bone');
  const shader={...THREE.ShaderLib.standard,uniforms:{}};
  material.onBeforeCompile(shader,{});
  assert.match(shader.fragmentShader,/smoothstep\([^()]+,\s*vCutTotal\s*-\s*vCutDepth\s*\)/);
});

test('the membrane scatters incident light in shadow and rolls off its highlight without emitting light',()=>{
  const dura=new THREE.MeshStandardMaterial();
  duraSheetFinish(dura);
  const shader={...THREE.ShaderLib.standard,uniforms:{}};
  dura.onBeforeCompile(shader,{});
  assert.match(shader.fragmentShader,/reflectedLight.indirectDiffuse/);
  assert.match(shader.fragmentShader,/outgoingLight\s*\/\s*\(1\./);
  assert.equal(dura.emissive.getHex(),0);
});

test('the uncut shoulder keeps the source bone finish at zero depth',()=>{
  const settings={operativeView:'surgeon',microscope:{tissueStyle:'operative'}};
  const source=new THREE.MeshStandardMaterial(), wall=new THREE.MeshStandardMaterial();
  applyOperativeSurface(source,'skull',settings);
  cutFaceFinish(wall,'bone');
  const shader={...THREE.ShaderLib.standard,uniforms:{}};
  wall.onBeforeCompile(shader,{});
  assert.ok(source.color.equals(shader.uniforms.uOuterBone.value));
  assert.match(shader.fragmentShader,/roughnessFactor=mix\(\.86,roughnessFactor,smoothstep\(0\.,\.25,vCutDepth\)\)/);
  assert.match(shader.fragmentShader,/mix\(outgoingLight,cutLight,smoothstep\(0\.,\.25,vCutDepth\)\)/);
});

test('a short depth bias on the bone wall receives tool shadows without changing any other surface',()=>{
  for(const kind of ['bone','dura','scalp','outer']){
    const m=new THREE.MeshStandardMaterial();
    if(kind==='outer')boneSurfaceFinish(m);
    else cutFaceFinish(m,kind);
    const s={...THREE.ShaderLib.standard,uniforms:{}};
    m.onBeforeCompile(s,{});
    const bone=kind==='bone';
    assert.equal(m.customProgramCacheKey().includes('/lamp-depth'),bone);
    assert.equal(s.vertexShader.includes('const float CUT_BONE_LAMP_BIAS_MM = .09;'),bone);
    assert.equal(s.vertexShader.includes('float stepBias = CUT_BONE_LAMP_BIAS_MM * length('),bone);
    assert.equal(s.vertexShader.includes('vDirectionalShadowCoord[0].z -= stepBias;'),bone);
    assert.equal(s.vertexShader.includes('vDirectionalShadowCoord[0].z += stepBias;'),bone);
    assert.ok(s.vertexShader.includes('#include <shadowmap_vertex>'));
    assert.doesNotMatch(s.vertexShader,/gl_Position\s*[.+-]*=/);
    assert.ok(s.fragmentShader.includes('#include <lights_fragment_begin>'));
  }
});
