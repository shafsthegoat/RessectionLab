import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {applyOperativeSurface} from './operativeMaterial.ts';
import {cutFaceFinish, duraSheetFinish} from './sourceCutFace.ts';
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
