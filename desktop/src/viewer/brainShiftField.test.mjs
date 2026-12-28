import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {BrainShiftDisplay,analyticShift,analyticAmplitude,sampleRatios,TaperInterpolator,shiftAt,brainShiftGrid,brainShiftSummary} from './brainShiftField.ts';

// Engine output on the generated convexity case after the shift settles
// (written by the engine's own brain_shift.view() and the bridge display fields).
const fixture=JSON.parse(readFileSync(new URL('./fixtures/brain-shift-generated.json',import.meta.url),'utf8'));
const {view,probes,affine}=fixture;
const shift=analyticShift(view);
const norm=v=>Math.hypot(...v);

test('the ported analytic amplitude matches the engine at its cells',()=>{
  assert.ok(shift&&shift.peak===5);
  for(const probe of probes)
    assert.ok(Math.abs(analyticAmplitude(shift,probe.positionRasMm)-probe.analyticUnitAmplitude)<1e-9);
});

test('analytic amplitude times the engine taper reproduces the engine displacement exactly',()=>{
  for(const probe of probes){
    const magnitude=shift.peak*analyticAmplitude(shift,probe.positionRasMm)*probe.taperTimesPullBack;
    const expected=shift.direction.map(c=>c*magnitude);
    probe.displacementMm.forEach((v,i)=>assert.ok(Math.abs(v-expected[i])<1e-6,`${v} vs ${expected[i]}`));
  }
});

test('sample ratios recover the taper and the interpolated field stays close to the engine',()=>{
  const ratios=sampleRatios(shift,view.latticeSamples);
  assert.ok(ratios.every(r=>r>=0&&r<=1));
  const taper=new TaperInterpolator(view.latticeSamples,ratios);
  // At the engine's own samples the field reproduces their displacement within a small fraction of the peak.
  for(const sample of view.latticeSamples.slice(0,80)){
    const d=shiftAt(shift,taper,sample.positionRasMm);
    assert.ok(norm(d.map((v,i)=>v-sample.displacementMm[i]))<.35*shift.peak);
  }
  // At independent engine cells away from rigid support (taper ~1) the error is small.
  const interior=probes.filter(p=>p.taperTimesPullBack>.98);
  assert.ok(interior.length>5);
  const errors=interior.map(p=>norm(shiftAt(shift,taper,p.positionRasMm).map((v,i)=>v-p.displacementMm[i])));
  assert.ok(errors.reduce((a,b)=>a+b,0)/errors.length<.12*shift.peak,`mean error ${errors}`);
  // Far outside the sampled domain nothing moves.
  assert.deepEqual(shiftAt(shift,taper,[1e4,1e4,1e4]).map(Math.abs),[0,0,0]);
});

test('the voxel lattice encodes the field in source voxel units',()=>{
  const grid=brainShiftGrid(view,affine);
  assert.ok(grid&&grid.size.every(n=>n>2&&n<=160));
  assert.ok(grid.maxMm<=shift.peak+1e-9&&grid.maxMm>.5*shift.peak);
  assert.equal(grid.data.length,grid.size[0]*grid.size[1]*grid.size[2]*4);
});

test('no field before onset or without display geometry, and a labelled summary',()=>{
  assert.equal(analyticShift({...view,started:false}),null);
  assert.equal(analyticShift({...view,display:undefined}),null);
  assert.equal(brainShiftGrid({...view,currentPeakMm:0},affine),null);
  const summary=brainShiftSummary(view);
  assert.equal(summary.peakMm,5);
  assert.ok(summary.targetMovedMm>0&&summary.targetMovedMm<=5);
});

test('under the opening the display draws the engine lattice, blending into the coarse field at its box',async()=>{
  const THREE=await import('three');
  const {sampleBrainShiftGrid}=await import('./brainShiftField.ts');
  const coarse=brainShiftGrid(view,affine);
  assert.ok(coarse&&!coarse.dense);
  // A lattice whose magnitude is 0.5 voxel everywhere along +x, over a 9-cell box at the grid centre.
  const centre=coarse.origin.map((o,a)=>Math.round(o+coarse.step*(coarse.size[a]-1)/2));
  const low=centre.map(c=>c-4),shape=[9,9,9];
  const magnitudeU8=btoa(String.fromCharCode(...new Array(729).fill(100)));
  const dense=brainShiftGrid({...view,display:{...view.display,lattice:{schema:'resectionlab.brain-shift-lattice.v1',low,shape,directionVox:[1,0,0],quantumVox:.005,magnitudeU8,provenance:'p'}}},affine);
  assert.ok(dense.dense&&dense.dense.size[0]===9);
  const at=(grid,p)=>sampleBrainShiftGrid(grid,new THREE.Vector3(...p),new THREE.Vector3());
  // Inside: the engine's 0.5 voxel along +x; outside: unchanged; at the edge: a blend.
  const inside=at(dense,centre);
  assert.ok(Math.abs(inside.x-.5)<1e-3&&Math.abs(inside.y)<1e-6&&Math.abs(inside.z)<1e-6);
  const far=low.map(v=>v-6);
  assert.ok(at(dense,far).distanceTo(at(coarse,far))<1e-9);
  const edge=[low[0],centre[1],centre[2]],blend=at(dense,edge),plain=at(coarse,edge);
  assert.ok(blend.distanceTo(plain)<1e-9);
});

const cacheInput=()=>{
  const input=structuredClone(view), here=input.resolved.openingCenterRasMm;
  const direction=input.state.gravityRasUnit;
  input.latticeSamples=[0,1,2].map(x=>({positionRasMm:[here[0]+x,here[1],here[2]],displacementMm:direction.map(v=>v*.4)}));
  return input;
};

test('reuses equal physical inputs and sees a changed interior sample on the same object',()=>{
  const input=cacheInput(), display=new BrainShiftDisplay();
  assert.equal(display.update(input,affine),true);
  const before=display.grid;
  display.update(structuredClone(input),affine);
  assert.equal(display.grid,before);
  input.latticeSamples[1].displacementMm=[0,0,0];
  display.update(input,affine);
  assert.notEqual(display.grid,before);
  assert.notDeepEqual(display.grid.data,before.data);
  const changed=display.grid;
  input.state.level++;
  input.currentPeakMm+=.5;
  input.latticeSamples[0].displacementMm=input.state.gravityRasUnit.map(v=>v*1.2);
  display.update(input,affine);
  assert.notEqual(display.grid,changed);
  assert.equal(display.update({...input,currentPeakMm:0},affine),false);
  assert.equal(display.grid,null);
});

test('detects an edited dense interior whose encoded prefix and suffix are identical',()=>{
  const input=cacheInput(), display=new BrainShiftDisplay(), n=225, m=112;
  const array=new Uint8Array(n).fill(100), encode=()=>btoa(String.fromCharCode(...array));
  input.display.lattice={schema:'resectionlab.brain-shift-lattice.v1',low:[0,0,0],shape:[5,5,9],
    directionVox:[1,0,0],quantumVox:.005,magnitudeU8:encode(),provenance:'fixture'};
  display.update(input,affine);
  const before=display.grid;
  const template=input.display.lattice.magnitudeU8;
  array[m]=85;
  input.display.lattice.magnitudeU8=encode();
  assert.equal(input.display.lattice.magnitudeU8.slice(0,64),template.slice(0,64));
  assert.equal(input.display.lattice.magnitudeU8.slice(-64),template.slice(-64));
  display.update(input,affine);
  assert.notEqual(display.grid,before);
  assert.equal(display.grid.dense.data[m],85);
  assert.deepEqual(display.grid.data,before.data);
});
