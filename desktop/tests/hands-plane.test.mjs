import assert from 'node:assert/strict';
import test from 'node:test';
import {Quaternion,Vector3} from 'three';
import {deskMapping} from '../src/desk-mapping.mjs';
import {adjustDesk,neutralPlane,pickupPose,planeLimits,registerDesk} from '../src/hands-position.ts';

const center=[100,80,0],frame={scale:3,calibration:{center}};
const straight={camera:{position:[0,0,300],target:[0,0,0],up:[0,1,0]}};
const inclined={camera:{position:[190,20,270],target:[10,20,30],up:[0,1,0]}};
const register=(field=straight,sample=frame)=>registerDesk(sample,undefined,field,()=>null);
const edit=(area,changes)=>adjustDesk(area,{...area.offsets,...changes});
const combined={x:5,y:-7,depth:10,tilt:34,roll:-27,turn:120};
const close=(a,b)=>assert.ok(new Vector3(...a).distanceTo(new Vector3(...b))<1e-9,JSON.stringify({a,b}));
const direction=(pose,axis)=>new Vector3(...axis).applyQuaternion(new Quaternion(...pose.quaternion)).toArray();

test('patient mm stay on the initial inclined axes through rotation, orbit and scale changes',()=>{
  // Initial right is (.8,0,-.6), up is (0,1,0) and inward is (-.6,0,-.8).
  const initial=register(inclined);
  const shifted=edit(initial,{x:5,y:-7,depth:10});
  close(shifted.desk.point(center),[8,13,19]);
  const rotated=adjustDesk(shifted,combined);
  close(rotated.desk.point(center),[8,13,19]);
  const scaled=registerDesk({...frame,scale:1},rotated,straight,()=>assert.fail('must not probe again'));
  assert.deepEqual(scaled.offsets,combined);
  assert.deepEqual(scaled.anchor,rotated.anchor);
  close(scaled.desk.point([101,82,3]),rotated.desk.point([103,86,9]));
  close(edit(scaled,{x:-5,y:7,depth:-10}).desk.point(center),[12,27,41]);
  assert.equal(registerDesk(frame,rotated,straight),rotated);
});

test('positive tilt and roll raise the far and right edges, then turn spins the tilted board clockwise',()=>{
  const initial=register();
  const right=[103,80,0],far=[100,83,0],above=[100,80,3];
  close(edit(initial,{tilt:90}).desk.point(far),[0,0,1]);
  close(edit(initial,{roll:90}).desk.point(right),[0,0,1]);
  close(edit(initial,{turn:90}).desk.point(right),[0,-1,0]);
  const raised=edit(initial,{tilt:30,roll:30}),turned=edit(raised,{turn:90});
  const c=Math.sqrt(3)/2;
  close(turned.desk.point(right),[0,-c,-.5]);
  close(turned.desk.point(far),[c,-.25,c/2]);
  close(turned.desk.point(above),[-.5,-c/2,.75]);
  close(turned.desk.point(above),raised.desk.point(above));
});

test('the pivot is on the paper even with a calibration center measured above it',()=>{
  const initial=register(straight,{scale:3,calibration:{center:[100,80,.75]}});
  const rotated=adjustDesk(initial,combined);
  close(initial.desk.point(center),[0,0,-.25]);
  close(rotated.desk.point(center),[5,-7,-10.25]);
});

test('marked pickup and bare pinch use the same transformed plane and local clearance',()=>{
  const area=edit(register(),{x:7,y:4,depth:5,tilt:90,turn:90});
  const pen=pickupPose(frame,[103,86,9],[1,0,0,0],area);
  close(pen.position,[9,1,-6]);
  close(direction(pen,[0,0,1]),[0,1,0]);
  const fingers=pickupPose(frame,[103,86,1],undefined,area);
  close(fingers.position,[9,-5,-6]);
  close(direction(fingers,[1,0,0]),[0,0,-1]);
  close(direction(fingers,[0,0,1]),[-Math.sin(.82*Math.PI),-Math.cos(.82*Math.PI),0]);
});

test('a v2 take receipt reconstructs subsequent translation and tool orientation on the moved desk',()=>{
  const area=adjustDesk(register(inclined),combined);
  const take={v:2,frame:'desk',scale:3,position:[119,83,27],quaternion:[.5,.5,-.5,.5]};
  const receipt=JSON.parse(JSON.stringify({...area.desk.pose(take),view:area.view}));
  const replay=deskMapping(take,receipt,receipt.view);
  const sample={position:[95,110,39],quaternion:[0,Math.SQRT1_2,0,Math.SQRT1_2]};
  const live=area.desk.pose(sample),reconstructed=replay.pose(sample);
  close(reconstructed.position,live.position);
  for(const axis of [[1,0,0],[0,1,0],[0,0,1]]){
    close(direction(reconstructed,axis),direction(live,axis));
  }
});

test('absolute edits never accumulate and reset restores the original mapping exactly',()=>{
  const initial=registerDesk(frame,undefined,inclined,()=>({distance:200}));
  const sample={position:[121,45,28],quaternion:[.5,.5,.5,.5]};
  const before=initial.desk.pose(sample);
  assert.equal(adjustDesk(initial,neutralPlane),initial);
  let area=adjustDesk(initial,combined);
  const expected=area.desk.pose(sample);
  for(let i=0;i<100;i++)area=adjustDesk(edit(area,{x:i,roll:-70}),combined);
  assert.deepEqual(area.desk.pose(sample),expected);
  const reset=adjustDesk(area,neutralPlane);
  assert.deepEqual(reset.offsets,neutralPlane);
  assert.deepEqual(reset.anchor,initial.anchor);
  assert.deepEqual(reset.view,inclined.camera);
  assert.deepEqual(reset.desk.pose(sample),before);
});

test('reject incomplete, non-finite or excessive edits as a unit and allow the limits',()=>{
  const area=adjustDesk(register(),combined);
  assert.deepEqual(planeLimits,{x:150,y:150,depth:150,tilt:90,roll:90,turn:180});
  assert.equal(adjustDesk(area,{x:1}),area);
  for(const [key,max] of Object.entries(planeLimits)){
    for(const invalid of [NaN,Infinity,-Infinity,max+.01,-max-.01,'5',null]){
      assert.equal(adjustDesk(area,{...neutralPlane,[key]:invalid}),area);
    }
    for(const value of [max,-max])assert.equal(edit(area,{[key]:value}).offsets[key],value);
  }
});

test('a different count of idle orbit updates leaves identical registered poses',()=>{
  const capture=dz=>registerDesk(frame,undefined,{camera:{
    position:[4.736338804725338,318.32800177560625,618.280981889636+dz],
    target:[4.7363388047253,9.890194060130993,38.19383400573911],
    up:[0,.882947592858927,-.46947156278589086]
  }},()=>({distance:583.712}));
  const mapped=dz=>edit(capture(dz),{depth:11}).desk.pose({position:[123,101,35],quaternion:[0,1,0,0]});
  assert.deepEqual(mapped(0),mapped(8e-13));
  assert.notDeepEqual(mapped(0),mapped(.001));
});

test('explicit selection places paper just outside the displayed slope and stays fixed through camera motion',async()=>{
  const {selectSurface,paperClearanceMm}=await import('../src/hands-position.ts');
  const sample={...frame,calibration:{center:[100,80,6]}};
  for(const normal of [[0,0,1],[.6,0,.8],[0,-.8,.6]]){
    const site={point:[-9,23,65],normal,object:'scalp'};
    const add=d=>new Vector3(...site.point).addScaledVector(new Vector3(...normal),d).toArray();
    const area=selectSurface(sample,98,67,straight,(x,y)=>{
      assert.deepEqual([x,y],[98,67]);return site;
    },(origin,direction)=>{
      close(origin,add(10));close(direction,normal.map(n=>-n));
      return {distance:10,object:'scalp'};
    });
    assert.deepEqual(area.offsets,neutralPlane);
    close(area.desk.point(center),add(paperClearanceMm));
    close(area.desk.point([100,80,6]),add(paperClearanceMm+2));
    close(direction(area.anchor,[0,0,1]),normal);
    assert.equal(registerDesk(sample,area,inclined,()=>assert.fail('must not pick again')),area);
    const moved=edit(area,{depth:1});
    close(moved.desk.point(center),add(paperClearanceMm-1));
    close(adjustDesk(moved,neutralPlane).desk.point(center),area.desk.point(center));
    assert.deepEqual(moved.original.site,site);
  }
});

test('selected surface rejects a missing or inconsistent second ray, or a degenerate view',async()=>{
  const {selectSurface}=await import('../src/hands-position.ts');
  const point=[0,0,22],pick=()=>({point,normal:[0,0,1]});
  for(const result of [null,{distance:NaN},{distance:9.95},{distance:11}])
    assert.equal(selectSurface(frame,4,5,straight,pick,()=>result),undefined);
  for(const site of [null,{point,normal:[0,0,0]},{point,normal:[0,1,0]},{point,normal:[0,0,NaN]}])
    assert.equal(selectSurface(frame,4,5,straight,()=>site,()=>assert.fail('invalid site')),undefined);
});
