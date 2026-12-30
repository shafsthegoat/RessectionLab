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

test('a bone floor modulates colour only in operative view and owns its local texture',async()=>{
  const {installBoneTransmission,THIN_BONE_MM,boneTransmission}=await import('./thinBone.ts');
  const m=new THREE.MeshStandardMaterial(),mesh=new THREE.Mesh(new THREE.BufferGeometry(),m);
  const samples={size:[3,4,5],values:new Uint8Array(60),origin:[3,2,1],n:4,spacingMm:1,outward:[0,0,1]};
  mesh.renderOrder=7;
  cutFaceFinish(m,'bone');
  installBoneTransmission(mesh,samples);
  assert.equal(mesh.renderOrder,7);
  const s={...THREE.ShaderLib.standard,uniforms:{}};
  m.onBeforeCompile(s,{});
  const {uBoneSamples,uBoneTransmission,uBoneScale}=s.uniforms;
  assert.equal(uBoneScale.value,THIN_BONE_MM);
  // The bed shows before the floor is one quarter-mm sample thin, a little more with every sample taken.
  const shares=[2,1.75,1.5,1.25,1,.75,.5,.25].map(boneTransmission);
  assert.equal(shares[0],0);
  for(let i=1;i<shares.length;i++)assert.ok(shares[i]>shares[i-1]);
  assert.ok(shares[4]>.1&&shares.at(-1)<.65);
  assert.equal(uBoneSamples.value.image.width,5);
  assert.equal(uBoneSamples.value.image.depth,3);
  assert.equal(uBoneSamples.value.image.data,samples.values);
  assert.equal(m.depthTest,true);assert.equal(m.depthWrite,true);assert.equal(m.transparent,false);
  assert.match(s.fragmentShader,/texelFetch\(uBoneSamples/);
  for(const [style,on] of [['operative',true],['labels',false]]) {
    applyOperativeSurface(m,'diploe',{operativeView:'surgeon',microscope:{tissueStyle:style}});
    assert.equal(uBoneTransmission.value,on);
    const now={...THREE.ShaderLib.standard,uniforms:{}};
    m.onBeforeCompile(now,{});
    assert.equal(now.fragmentShader.includes('boneTransmission()'),on);
    if(!on)assert.equal(m.blending,THREE.NormalBlending);
  }
  for (const mode of ['inspectionTransparency','inspectionCutaway']) {
    applyOperativeSurface(m,'diploe',{operativeView:'surgeon',microscope:{[mode]:true}});
    assert.equal(uBoneTransmission.value,false);
  }
  let disposed=0;
  uBoneSamples.value.addEventListener('dispose',()=>disposed++);
  m.dispose();
  assert.equal(disposed,1);
});

test('at one wheel notch a look, the bone floor changes colour visibly at least twice before it breaks',async()=>{
  const {boneTransmission}=await import('./thinBone.ts');
  // CIE 1976 difference of two linear-light colours (D65). About 2.3 is a just noticeable difference.
  const lab=c=>{
    const xyz=[[.4124,.3576,.1805,.9505],[.2126,.7152,.0722,1],[.0193,.1192,.9505,1.089]].map(([r,g,b,w])=>{
      const t=(r*c.r+g*c.g+b*c.b)/w;return t>216/24389?Math.cbrt(t):(24389/27*t+16)/116;});
    return [116*xyz[1]-16,500*(xyz[0]-xyz[1]),200*(xyz[1]-xyz[2])];
  };
  const settings={operativeView:'surgeon',microscope:{tissueStyle:'operative'}},was=unassistedUniform.value;
  try{
    unassistedUniform.value=true;
    const [bone,dura]=['skull','dura'].map(kind=>{const m=new THREE.MeshStandardMaterial();applyOperativeSurface(m,kind,settings);return m.color;});
    // A notch is a quarter of a millimetre, one sample of the grid. The last sample is the one that breaks.
    const seen=[1.5,1.25,1,.75,.5,.25].filter(left=>
      Math.hypot(...lab(bone.clone().lerp(dura,boneTransmission(left))).map((v,i)=>v-lab(bone)[i]))>=2.3);
    assert.ok(seen.length>=2,`visible at ${seen} mm`);
  }finally{unassistedUniform.value=was;}
});

test('the wall of a native bone cut takes its diploe from the label and not from the depth',()=>{
  const programs=[false,true].map(marrow=>{
    const m=new THREE.MeshStandardMaterial(),s={...THREE.ShaderLib.standard,uniforms:{}};
    cutFaceFinish(m,'bone',false,'closed',marrow);
    m.onBeforeCompile(s,{});
    return {key:m.customProgramCacheKey(),s};
  });
  const [band,label]=programs;
  assert.notEqual(band.key,label.key);
  assert.match(label.s.vertexShader,/attribute float cutMarrow/);
  assert.match(label.s.fragmentShader,/float diploe=smoothstep\([^;]*vCutMarrow\);/);
  assert.doesNotMatch(label.s.fragmentShader,/inner=clamp/);
  assert.match(band.s.fragmentShader,/inner=clamp/);
  assert.doesNotMatch(band.s.fragmentShader,/cutMarrow|vCutMarrow/);
});
