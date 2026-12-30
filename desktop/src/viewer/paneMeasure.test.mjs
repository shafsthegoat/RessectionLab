import test from 'node:test';
import assert from 'node:assert/strict';
import {inverseAffine,volumeBounds} from './coordinates.ts';
import {MEASURE_SPAN_MM,mprPixel,mprPoint,mprView} from './mprFraming.ts';
import {measureClick,measuredMm,measuredPoints,measureHelp,measureText,planeSpacingMm} from './paneMeasure.ts';

const affine=[[1,0,0,-100],[0,1.2,0,-120],[0,0,.8,-60],[0,0,0,1]],shape=[200,200,200],full=volumeBounds(shape,affine),cursor=[12.3,9.7,40.1];

test('known points give the known length in all three planes, through the pixels of the magnified pane',()=>{
  for(const [plane,to] of [['axial',[4,3,0]],['coronal',[3,0,-4]],['sagittal',[0,-3,4]]]){
    const magnified={plane,centre:cursor},view=mprView(full,full,plane,183,170,{fit:'anatomy',zoom:1.5,magnified}),ends=[cursor,cursor.map((n,i)=>n+to[i])];
    const clicked=ends.map(p=>mprPoint(view,plane,cursor,...mprPixel(view,plane,p),inverseAffine(affine),shape));
    assert.ok(Math.abs(measuredMm(plane,clicked)-5)<1e-9,plane);
    const scale=view.rect.width/(full[1][plane==='sagittal'?1:0]-full[0][plane==='sagittal'?1:0]);
    assert.ok(Math.abs(scale*MEASURE_SPAN_MM-(170-26))<1e-9,'the shorter side shows the span');
    const [x,y]=mprPixel(view,plane,cursor);assert.ok(Math.abs(x-183/2)<1e-9&&Math.abs(y-(8+(170-26)/2))<1e-9,'the crosshair is in the middle');
  }
});
test('only the measured pane is magnified, and without a measurement every pane is what it was',()=>{
  const stored={fit:'anatomy',zoom:1.5},before=['axial','coronal','sagittal'].map(plane=>mprView(full,full,plane,183,170,stored));
  const during=['axial','coronal','sagittal'].map(plane=>mprView(full,full,plane,183,170,{...stored,magnified:{plane:'axial',centre:cursor}}));
  assert.notDeepEqual(during[0].rect,before[0].rect);assert.deepEqual(during.slice(1),before.slice(1));
  assert.deepEqual([during[0].fit,during[0].zoom],['anatomy',1.5]);
});
test('a line belongs to the crosshair it was set at',()=>{
  let m=measureClick({plane:'axial',at:cursor,points:[]},[1,2,40.1],cursor);assert.equal(measuredPoints(m,cursor).length,1);
  m=measureClick(m,[4,6,40.1],cursor);assert.equal(measuredMm('axial',measuredPoints(m,cursor)),5);
  assert.deepEqual(measuredPoints(m,[12.3,9.7,41.1]),[],'a slice step');assert.deepEqual(measuredPoints(m,[13,9.7,40.1]),[],'a pointer reading in the same slice');
  assert.deepEqual(measureClick(m,[7,7,41.1],[12.3,9.7,41.1]).points,[[7,7,41.1]],'and the next click begins a new one');
  assert.deepEqual(measureClick(m,[9,9,40.1],cursor).points,[[9,9,40.1]],'as a third does');
});
test('the value is printed with its plane and the spacing of the volume',()=>{
  const points=[[0,0,40],[6.8,0,40]],text=(a,plane='axial')=>measureText(plane,points,a,'help');
  assert.equal(text([[1,0,0,0],[0,1,0,0],[0,0,1,0]]),'6.8 mm in this plane, scan sampled at 1.0 mm');
  assert.equal(text(affine),'6.8 mm in this plane, scan sampled at 1.0 × 1.2 mm');
  assert.deepEqual(planeSpacingMm(affine,'coronal'),[1,.8]);assert.deepEqual(planeSpacingMm(affine,'sagittal'),[1.2,.8]);
  const c=Math.cos(.3),s=Math.sin(.3);   // turned in the plane, with its first two axes exchanged
  const oblique=[[-2*s,.5*c,0,0],[2*c,.5*s,0,0],[0,0,1,0]];
  const [u,v]=planeSpacingMm(oblique,'axial');
  assert.ok(Math.abs(Math.hypot(u*s/2,u*c/.5)-1)<1e-9 && Math.abs(Math.hypot(v*c/2,v*s/.5)-1)<1e-9,
    'one sample in each screen direction travels one voxel in the oblique source grid');
  assert.equal(measureText('axial',[],affine,'help'),'help');assert.equal(measureText('axial',points.slice(1),affine,'help'),'Click the other edge.');
  assert.match(measureHelp('T1CE',false),/T1CE: compact bone and the fluid under it are both dark, the inner edge is your judgement\. A slanted cut shows the skull thicker \(about 15 % at 30°\)\.$/);
  assert.match(measureHelp('T2 FLAIR',false),/both dark/);for(const [name,ct] of [['CT',true],['T2',false]])assert.doesNotMatch(measureHelp(name,ct),/dark/);
});
