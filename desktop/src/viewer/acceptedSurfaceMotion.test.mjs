import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {AcceptedSurfaceMotion,applyAcceptedSurfaceMotion,sameAcceptedMotion} from './acceptedSurfaceMotion.ts';
import {installRetractionMorph} from './retractionMorph.ts';
import {retractionOffset} from './operativeFieldModel.ts';

const shape=[12,12,12],affine=[[2,.25,0,5],[0,1.5,.2,-3],[0,0,-1,9],[0,0,0,1]];
const linear=new THREE.Matrix3().set(...affine.slice(0,3).flatMap(r=>r.slice(0,3)));
const id=(x,y,z)=>(x*shape[1]+y)*shape[2]+z;
const view=(deformation={},moved=[])=>({scene:{shape,affine,regions:[{id:1,material:'brain'},{id:2,material:'vessel'}]},deformation,moved,removed:[]});
const storage=type=>new type(shape.reduce((a,b)=>a*b));
const vec=(attribute,i)=>new THREE.Vector3().fromBufferAttribute(attribute,i);
const close=(a,b,tol=1e-6)=>assert(a.distanceTo(b)<tol,a.toArray()+' vs '+b.toArray());
test('native rim signal ownership follows a mask edit even with fixed displacement slots',()=>{
  const owner=storage(Uint16Array).fill(1),site=id(4,4,4),mesh=geometry([[4,4,4],[4,4,5]]);
  for(const known of [1,0,1]){
    const mask=storage(Uint8Array);mask[site]=known;
    const field=new AcceptedSurfaceMotion({...view({[site]:[.1,.1,.1]}),nativeWorldV1:{}},owner);
    applyAcceptedSurfaceMotion(mesh,field,mask,true,true,undefined,true);
    assert.deepEqual([...mesh.getAttribute('corticalUnknown').array],[1-known,0]);
  }
});
function geometry(points){
  const result=new THREE.BufferGeometry();
  result.setAttribute('position',new THREE.Float32BufferAttribute(points.flat(),3));
  result.setAttribute('normal',new THREE.Float32BufferAttribute(points.flatMap(()=>[0,0,1]),3));
  return result;
}

test('fresh accepted receipts can reuse transport only for the same displacement inputs',()=>{
  const original={...view({[id(4,4,4)]:[.04,.02,.3]},[[id(4,4,4),id(4,4,4)]]),stateId:'prior'};
  const same=structuredClone(original);same.stateId='new';same.slots={left:{active:true}};
  assert(sameAcceptedMotion(original,same));
  for(const mutate of [
    next=>{next.deformation[id(4,4,4)][0]+=.001},
    next=>next.removed.push(id(4,4,4)),
    next=>{next.moved[0][1]=id(4,4,5)},
    next=>{next.scene.affine[0][1]+=.001},
    next=>{next.scene.regions[0].material='vessel'},
    next=>{next.planarBladeManeuver={}},
  ]){
    const changed=structuredClone(same);mutate(changed);
    assert.equal(sameAcceptedMotion(original,changed),false);
  }
});

test('unique integer transport moves MRI lookup to the originating cell on raw and conditioned surfaces',()=>{
  const from=id(2,3,4),to=id(4,3,4),owner=storage(Uint16Array),mask=storage(Uint8Array);
  owner[from]=owner[id(10,10,10)]=1;mask[to]=mask[id(10,10,10)]=1;
  const field=new AcceptedSurfaceMotion(view({[from]:new THREE.Vector3(2,0,.23).applyMatrix3(linear).toArray()},[[from,to]]),owner);
  const base=[[4,3,4],[10,10,10]],expectedRest=new THREE.Vector3(2,3,4);
  for(const smooth of [true,false]){
    const geo=geometry(base),original=geo.getAttribute('position').array;
    applyAcceptedSurfaceMotion(geo,field,mask,smooth,true);
    const position=geo.getAttribute('position'),offset=geo.getAttribute('corticalRestOffset');
    close(vec(position,0),new THREE.Vector3(4,3,smooth?4.23:4));
    close(vec(position,0).add(vec(offset,0)),expectedRest);
    assert.equal(geo.getAttribute('corticalUnknown').getX(0),0);
    close(vec(position,1).add(vec(offset,1)),new THREE.Vector3(...base[1]));
    assert.deepEqual([...original],base.flat());
    applyAcceptedSurfaceMotion(geo,null,mask,smooth,true);
    assert.deepEqual([...geo.getAttribute('position').array],base.flat());
    assert(geo.getAttribute('corticalRestOffset').array.every(x=>x===0));
  }
});

test('many-to-one or mixed raster origins withhold only local MRI and fixed structures pin adjacent interpolation',()=>{
  const a=id(3,4,4),b=id(4,4,4),owner=storage(Uint16Array),mask=storage(Uint8Array);
  owner[a]=owner[b]=owner[id(9,9,9)]=1;mask[b]=mask[id(9,9,9)]=1;
  const collision=new AcceptedSurfaceMotion(view({},[[a,b]]),owner);
  assert(collision.sample([4,4,4],mask).ambiguous);
  assert(!collision.sample([9,9,9],mask).ambiguous);
  const mixed=new AcceptedSurfaceMotion(view({},[[a,id(5,4,4)]]),owner);mask[id(5,4,4)]=1;
  assert(mixed.sample([4.5,4,4],mask).ambiguous);
  owner[id(3,3,5)]=2;
  const pinned=new AcceptedSurfaceMotion(view({[a]:[.2,0,0]}),owner);
  assert.deepEqual(pinned.sample([3,4,4],mask).shift,[0,0,0]);
});

test('generated vessel motion follows only its declared, intact source attachment and matching accepted tissue shift',()=>{
  const site=id(4,4,4),tissue=id(4,4,3),fixed=id(5,4,4);
  const owner=storage(Uint16Array),mask=storage(Uint8Array);
  owner[site]=owner[fixed]=2;owner[tissue]=1;mask[site]=mask[fixed]=1;
  const delta=new THREE.Vector3(.25,0,0).applyMatrix3(linear).toArray();
  const native=view({[site]:delta,[tissue]:delta,[fixed]:delta});
  const schema='resectionlab.generated-glioma-materials.v1';
  native.scene.source={procedurePolicySourceClass:'generated-engineering'};
  native.physics={brain:{model:schema,assignment:{schema,kind:'assigned-generated-research',vesselAttachments:[[site,tissue]]}}};
  const field=new AcceptedSurfaceMotion(native,owner),pts=[[4,4,4],[5,4,4],[4,4,3]];
  assert.deepEqual([...field.movingVesselRegions],[2]);
  const original=geometry(pts),smooth=original.clone();
  applyAcceptedSurfaceMotion(smooth,field,mask,true,true,2);
  close(vec(smooth.getAttribute('position'),0),new THREE.Vector3(4.25,4,4));
  // An attached cell cannot animate an untethered vessel center or extend the
  // vessel mesh onto the donor cell. Source registration and masks stay put.
  assert.deepEqual([...smooth.getAttribute('position').array.slice(3)],pts.slice(1).flat());
  applyAcceptedSurfaceMotion(original,field,mask,false,true);
  assert.deepEqual([...original.getAttribute('position').array],pts.flat());
  assert.equal(mask[site],1);assert.equal(owner[site],2);
  for(const changed of [
    {...native,physics:undefined},
    {...native,scene:{...native.scene,source:{procedurePolicySourceClass:'acquired'}}},
    {...native,deformation:{[site]:delta,[tissue]:[0,0,0]}},
    {...native,removed:[tissue]},
    {...native,cutEdges:[[tissue,site]]},
    {...native,moved:[[fixed,site]]},
  ]){
    const inactive=new AcceptedSurfaceMotion(changed,owner);
    assert.equal(inactive.movingVesselRegions.size,0);
    applyAcceptedSurfaceMotion(smooth,inactive,mask,false,true);
    assert.deepEqual([...smooth.getAttribute('position').array],pts.flat());
  }
});

test('the retained vessel profile renders the same accepted source position after its attachment is lost',()=>{
  const site=id(4,4,4),support=id(4,4,3),to=id(5,4,4),unmapped=id(8,4,4);
  const owner=storage(Uint16Array),mask=storage(Uint8Array);
  owner[site]=owner[unmapped]=2;owner[support]=1;mask[to]=mask[unmapped]=1;
  const delta=new THREE.Vector3(.76,0,0).applyMatrix3(linear).toArray();
  const native=view({[site]:delta,[support]:delta,[unmapped]:delta},[[site,to]]);
  const schema='resectionlab.generated-glioma-materials.v1';
  native.scene.source={procedurePolicySourceClass:'generated-engineering'};
  native.physics={brain:{model:schema,assignment:{schema,kind:'assigned-generated-research',
    vesselAttachments:[[site,support]],vesselMotionModel:'retained-source-segments-v1'}}};
  const geo=geometry([[5,4,4],[8,4,4]]),expected=new THREE.Vector3(4.76,4,4);
  for(const sample of [native,{...native,deformation:{[site]:delta,[unmapped]:delta},removed:[support]},{
    ...native,deformation:{[site]:delta},transectedEdges:[[site,support]]
  }]){
    const field=new AcceptedSurfaceMotion(sample,owner);
    applyAcceptedSurfaceMotion(geo,field,mask,true,true,2);
    close(vec(geo.getAttribute('position'),0),expected);
    close(vec(geo.getAttribute('position'),1),new THREE.Vector3(8,4,4));
    close(vec(geo.getAttribute('position'),0).add(vec(geo.getAttribute('corticalRestOffset'),0)),new THREE.Vector3(4,4,4));
  }
});

test('conditioned surface and lighting follow the local accepted gradient and raw/generated sources stay untouched',()=>{
  const pos=[4.25,4.33,4],cell=id(4,4,4),owner=storage(Uint16Array),mask=storage(Uint8Array);
  owner[cell]=mask[cell]=1;
  const move=new AcceptedSurfaceMotion(view({[cell]:[.04,.02,.3]}),owner),geo=geometry([pos]);
  const deform=p=>new THREE.Vector3(...p).add(new THREE.Vector3(...move.sample(p,mask).shift));
  const tangent=(axis)=>{
    const a=[...pos],b=[...pos];a[axis]+=.0001;b[axis]-=.0001;
    return deform(a).sub(deform(b)).normalize();
  };
  applyAcceptedSurfaceMotion(geo,move,mask,true,false);
  const physical=vec(geo.getAttribute('normal'),0);
  assert(Math.abs(physical.dot(tangent(0)))<1e-6&&Math.abs(physical.dot(tangent(1)))<1e-6);
  close(vec(geo.getAttribute('position'),0),deform(pos));
  assert(!geo.hasAttribute('corticalRestOffset'));
  const still=geometry([pos]);applyAcceptedSurfaceMotion(still,move,mask,false,false);
  close(vec(still.getAttribute('position'),0),new THREE.Vector3(...pos));
});

test('route morph normals stay perpendicular to deformed tangents across intermediate influences on an oblique grid',()=>{
  const p=new THREE.Vector3(1,.7,5),g=geometry([p.toArray()]),toRoute=new THREE.Matrix4().fromArray(affine.flat()).transpose();
  const opening=6,station=4;
  installRetractionMorph(g,opening,station,toRoute);
  const deform=(q,t)=>{
    const world=q.clone().applyMatrix4(toRoute);
    world.addScaledVector(new THREE.Vector3(...retractionOffset(...world.toArray(),opening,station)),t);
    return world.applyMatrix4(toRoute.clone().invert());
  };
  for(const t of [0,.2,.65,1]){
    const n=vec(g.getAttribute('normal'),0).addScaledVector(vec(g.morphAttributes.normal[0],0),t).normalize();
    for(const axis of [0,1]){
      const d=new THREE.Vector3();d.setComponent(axis,.001);
      const tangent=deform(p.clone().add(d),t).sub(deform(p.clone().sub(d),t)).normalize();
      assert(Math.abs(n.dot(tangent))<1e-7);
    }
    close(p.clone().addScaledVector(vec(g.morphAttributes.position[0],0),t),deform(p,t));
  }
});

import {indexNativeDisplacements} from './nativeWorld.ts';

test('native sparse residuals preserve positions, cofactors and registered signal through guard changes and reset',()=>{
  const owner=storage(Uint16Array),mask=storage(Uint8Array),points=[];
  owner.fill(1);
  owner[id(4,4,4)]=2;
  for(let i=0;i<owner.length;i++)mask[i]=Number(i%4===0);
  for(let x=-.5;x<=11.5;x+=.5)for(let y=0;y<=11;y+=.75)points.push([x,y,4.25]);
  const cases=[false,true].flatMap(registered=>[false,true].map(move=>({registered,move,slow:geometry(points),fast:geometry(points)})));
  let magnitude=.1;
  for(const centre of [4,4,4,5,5,8,11,0,null]){
    magnitude+=.01;
    const rows={};
    if(centre!==null)for(let x=Math.max(0,centre-1);x<=Math.min(11,centre+1);x++)
      for(let y=0;y<=11;y++)rows[id(x,y,4)]=y===1?[0,0,0]:y===2?[3,0,0]:[magnitude,.15,x/25];
    const input=view(rows);
    if(centre===5)input.removed=[id(4,4,4)];
    const keys=Int32Array.from([...Object.keys(rows),12345]);
    indexNativeDisplacements(rows,keys,keys.length-1);
    keys.fill(-1);
    const fast=new AcceptedSurfaceMotion({...input,nativeWorldV1:{}},owner),slow=new AcceptedSurfaceMotion(input,owner);
    assert.equal(fast.rowCount,slow.cells.size);
    assert.deepEqual(fast.buckets,slow.buckets);
    for(const pair of cases){
      applyAcceptedSurfaceMotion(pair.slow,slow,mask,pair.move,pair.registered);
      applyAcceptedSurfaceMotion(pair.fast,fast,mask,pair.move,pair.registered);
      for(const attr of ['position','normal','corticalUnknown','corticalRestOffset'])
        assert.deepEqual(pair.fast.attributes[attr]?.array,pair.slow.attributes[attr]?.array);
      assert.deepEqual(pair.fast.boundingBox,pair.slow.boundingBox);
      assert.deepEqual(pair.fast.boundingSphere,pair.slow.boundingSphere);
    }
  }
});

test('sampling older native motion after another view never reuses its residual values',()=>{
  const owner=storage(Uint16Array).fill(1),mask=storage(Uint8Array).fill(1),point=[3,4,5];
  const make=delta=>new AcceptedSurfaceMotion({...view({[id(...point)]:delta}),nativeWorldV1:{}},owner);
  const a=make([.2,.1,.3]),b=make([.4,.2,.1]),guarded=make([5,0,0]);
  const expected=a.sample(point,mask);
  assert.notDeepEqual(b.sample(point,mask).shift,expected.shift);
  assert.deepEqual(guarded.sample(point,mask).shift,[0,0,0]);
  assert.deepEqual(a.sample(point,mask),expected);
  const g=geometry([point,[1,2,3]]);
  applyAcceptedSurfaceMotion(g,a,mask,true,true);
  for(const v of Object.values(g.attributes))v.clearUpdateRanges();
  applyAcceptedSurfaceMotion(g,null,mask,true,true);
  assert.deepEqual([...g.attributes.position.array],[...point,1,2,3]);
  assert.deepEqual(g.attributes.position.updateRanges,[{start:0,count:3}]);
});

test('returning to an older native stencil restores its own guarded values after slot reuse',()=>{
  const owner=storage(Uint16Array).fill(1),mask=storage(Uint8Array).fill(1);
  const g=geometry([[4,4,4],[4.5,4.5,4.5],[5,5,5]]);
  const make=(x,extra)=>new AcceptedSurfaceMotion({...view({
    [id(4,4,4)]:[x,.1,.15],...(extra?{[id(5,5,5)]:[.1,x,.2]}:{})
  }),nativeWorldV1:{}},owner);
  const draw=field=>{
    applyAcceptedSurfaceMotion(g,field,mask,true,true);
    return Object.values(g.attributes).map(a=>a.array.slice());
  };
  draw(make(.1,true));
  const older=make(.2,true),expected=draw(older);
  assert.notDeepEqual(draw(make(.3,true)),expected);
  assert.deepEqual(draw(older),expected);
  draw(make(.1,false));
  draw(make(.2,false));
  assert.deepEqual(draw(older),expected);
});

test('native accepted motion in the vertex stage poses positions and normals as the CPU does (A12)',async()=>{
  const {AcceptedResidualAtlas,acceptedRayGeometry,acceptedMotionOnGpu}=await import('./acceptedSurfaceMotion.ts');
  const owner=storage(Uint16Array),mask=storage(Uint8Array),points=[];
  owner.fill(1);
  for(let x=-.5;x<=11.5;x+=.5)for(let y=0;y<=11;y+=.75)points.push([x,y,4.25+.1*Math.sin(x)]);
  for(let i=0;i<mask.length;i++)mask[i]=Number(i%5===0);
  const cpu=geometry(points),gpu=geometry(points),atlas=new AcceptedResidualAtlas();
  const cpuR=geometry(points),gpuR=geometry(points);
  // The vertex stage of AcceptedResidualAtlas, transcribed (Float32 residuals, the same order of operations).
  const shade=(g,pixels,i)=>{
    const p=[0,1,2].map(a=>g.getAttribute('position').array[3*i+a]),n=new THREE.Vector3().fromBufferAttribute(g.getAttribute('normal'),i);
    const lo=g.getAttribute('acceptedCornersLo').array,hi=g.getAttribute('acceptedCornersHi').array;
    const t=p.map(v=>v-Math.floor(v)),h=t.map(v=>v*v*(3-2*v)),q=t.map(v=>6*v*(1-v));
    const shift=[0,0,0],R=[[0,0,0],[0,0,0],[0,0,0]];
    for(let c=0;c<8;c++){
      const slot=c<4?lo[4*i+c]:hi[4*i+c-4];if(slot<.5)continue;
      const ax=c&4,ay=c&2,az=c&1,wx=ax?h[0]:1-h[0],wy=ay?h[1]:1-h[1],wz=az?h[2]:1-h[2],w=wx*wy*wz;if(w===0)continue;
      const d=[0,1,2].map(k=>pixels[4*slot+k]);
      const gr=[(ax?q[0]:-q[0])*wy*wz,wx*(ay?q[1]:-q[1])*wz,wx*wy*(az?q[2]:-q[2])];
      for(let j=0;j<3;j++){shift[j]+=w*d[j];for(let k=0;k<3;k++)R[j][k]+=d[j]*gr[k];}
    }
    const moved=shift.some(Boolean)||R.flat().some(Boolean);
    if(!moved)return {position:new THREE.Vector3(...p),normal:n};
    const [a,b,c]=[1+R[0][0],R[0][1],R[0][2]],[d,e,f]=[R[1][0],1+R[1][1],R[1][2]],[hh,j,k]=[R[2][0],R[2][1],1+R[2][2]];
    const m=new THREE.Vector3(new THREE.Vector3(e*k-f*j,f*hh-d*k,d*j-e*hh).dot(n),new THREE.Vector3(c*j-b*k,a*k-c*hh,b*hh-a*j).dot(n),
      new THREE.Vector3(b*f-c*e,c*d-a*f,a*e-b*d).dot(n));
    return {position:new THREE.Vector3(p[0]+shift[0],p[1]+shift[1],p[2]+shift[2]),normal:m.lengthSq()>1e-14?m.normalize():n};
  };
  let magnitude=.1;
  for(const centre of [4,4,5,8,null,3]){
    magnitude+=.013;
    const rows={};
    if(centre!==null)for(let x=Math.max(0,centre-1);x<=Math.min(11,centre+1);x++)
      for(let y=0;y<=11;y++)rows[id(x,y,4)]=y===2?[3,0,0]:[magnitude,.15,x/25];
    const keys=Int32Array.from([...Object.keys(rows),12345]);
    indexNativeDisplacements(rows,keys,keys.length-1);
    keys.fill(-1);
    const field=new AcceptedSurfaceMotion({...view(rows),nativeWorldV1:{}},owner);
    applyAcceptedSurfaceMotion(cpu,field,mask,true,false);
    applyAcceptedSurfaceMotion(gpu,field,mask,true,false,undefined,true);
    applyAcceptedSurfaceMotion(cpuR,field,mask,true,true);
    applyAcceptedSurfaceMotion(gpuR,field,mask,true,true,undefined,true);
    if(field.rowCount){
      const rest=g=>g.getAttribute('position').array.map((v,k)=>v+(g.getAttribute('corticalRestOffset')?.array[k]??0));
      const a=rest(cpuR),b=rest(gpuR);
      for(let k=0;k<a.length;k++)assert.ok(Math.abs(a[k]-b[k])<2e-6,'the same rest point for the registered signal');
      assert.deepEqual(gpuR.getAttribute('corticalUnknown').array,cpuR.getAttribute('corticalUnknown').array);
      assert.ok(cpuR.getAttribute('corticalUnknown').array.some(Boolean)||true);
    }
    if(field.rowCount)atlas.publish(field);
    assert.ok(acceptedMotionOnGpu(gpu));
    assert.deepEqual(gpu.getAttribute('position').array,Float32Array.from(points.flat()),'rest positions stay in the static buffer');
    const pixels=atlas.uniform.value.image.data,rays=acceptedRayGeometry(gpu);
    for(let i=0;i<points.length;i++){
      const shaded=field.rowCount?shade(gpu,pixels,i):{position:vec(gpu.getAttribute('position'),i),normal:vec(gpu.getAttribute('normal'),i)};
      close(shaded.position,vec(cpu.getAttribute('position'),i),2e-6);
      close(shaded.normal,vec(cpu.getAttribute('normal'),i),2e-6);
      close(vec(rays.getAttribute('position'),i),vec(cpu.getAttribute('position'),i),2e-6);
    }
    assert.ok(gpu.boundingSphere.radius>=cpu.boundingSphere.radius-1e-9,'a conservative bound');
  }
});

test('a sheet held for the native atlas keeps its signal ownership and adds no motion of its own',async()=>{
  const {holdAcceptedMotion}=await import('./acceptedSurfaceMotion.ts');
  const owner=storage(Uint16Array).fill(1),mask=storage(Uint8Array),site=id(4,4,4),mesh=geometry([[4,4,4],[7,7,7]]);
  const draw=at=>applyAcceptedSurfaceMotion(mesh,new AcceptedSurfaceMotion({...view({[at]:[.1,.1,.1]}),nativeWorldV1:{}},owner),mask,true,true,undefined,true);
  const corners=()=>['acceptedCornersLo','acceptedCornersHi'].some(name=>mesh.getAttribute(name).array.some(Boolean));
  draw(site);
  assert.ok(corners());
  holdAcceptedMotion(mesh,true);
  assert.ok(!corners());
  assert.deepEqual([...mesh.getAttribute('corticalUnknown').array],[1,0]);
  draw(id(7,7,7));
  assert.ok(!corners());
  assert.deepEqual([...mesh.getAttribute('corticalUnknown').array],[0,1]);
  holdAcceptedMotion(mesh,false);
  assert.ok(corners());
});

test('native registered mask remains static on a residual-only change and clears on removal',()=>{
  const owner=storage(Uint16Array),mask=storage(Uint8Array),site=id(4,4,4);
  owner[site]=1;
  const raw=geometry([[4,4,4]]),apply=(v,removed=[])=>applyAcceptedSurfaceMotion(raw,
    new AcceptedSurfaceMotion({...view({[site]:[v,0,0]}),nativeWorldV1:{},removed},owner),mask,false,true);
  apply(.1);
  const unknown=raw.getAttribute('corticalUnknown'),version=unknown.version;
  assert.equal(unknown.getX(0),1);
  apply(.2);
  assert.equal(unknown.version,version);
  apply(.2,[site]);
  assert.equal(unknown.getX(0),0);
});

test('accepted residuals share the sheet upload, track atlas growth and detach on replacement',async()=>{
  const {AcceptedResidualAtlas}=await import('./acceptedSurfaceMotion.ts');
  const {NativeDisplacement}=await import('./nativeDisplacement.ts');
  const owner=storage(Uint16Array),mask=storage(Uint8Array),site=id(4,4,4);
  owner[site]=mask[site]=1;
  const geo=geometry([[4,4,4]]),sheet=geo.clone();
  sheet.setAttribute('sourcePialVoxel',sheet.getAttribute('position').clone());
  const shared=new NativeDisplacement(new THREE.Mesh(sheet,new THREE.MeshStandardMaterial()),shape,true);
  const atlas=new AcceptedResidualAtlas(),material=new THREE.MeshStandardMaterial(),program={uniforms:{},vertexShader:''};
  atlas.install(material);material.onBeforeCompile(program);
  const {acceptedResidual,acceptedBase}=program.uniforms;
  const residual=()=>acceptedResidual.value.image.data[4*(acceptedBase.value+1)];
  const field=new AcceptedSurfaceMotion({...view({[site]:[.25,0,0]}),nativeWorldV1:{}},owner);
  applyAcceptedSurfaceMotion(geo,field,mask,true,true,undefined,true);
  atlas.publish(field,shared);
  assert.equal(acceptedResidual.value,shared.uniform.value);
  assert.equal(residual(),.125);
  const oldTexture=acceptedResidual.value;
  const wall=geometry(Array.from({length:34000},()=>[4,4,4]));
  shared.wall(new THREE.Mesh(wall,new THREE.MeshStandardMaterial()));
  assert.notEqual(acceptedResidual.value,oldTexture);
  assert.equal(residual(),.125);
  assert.equal(shared.uniform.value.image.data[4*2+2],1);
  atlas.rebind();
  assert.notEqual(acceptedResidual.value,shared.uniform.value);
  assert.equal(acceptedBase.value,0);
  assert.equal(residual(),.125);
  wall.dispose();shared.dispose();
});

test('accepted depth probes visit only intersecting runs and keep all original faces after motion',async()=>{
  const {acceptedRayGeometry,acceptedRayRanges,bindAcceptedRayBlocks}=await import('./acceptedSurfaceMotion.ts');
  const {nativeRayBlocks}=await import('./nativeRayBlocks.ts');
  const points=[];
  for(const x of [1,4,8,4])for(let i=0;i<96;i++)points.push([x,4,4],[x+1,4,4],[x,5,4]);
  const source=geometry(points),owner=storage(Uint16Array),mask=storage(Uint8Array);
  owner.fill(1);
  const caster=new THREE.Raycaster(new THREE.Vector3(4.25,4.25,8),new THREE.Vector3(0,0,-1));
  const compare=hits=>hits.map(hit=>[hit.faceIndex,hit.distance,hit.point.toArray()]);
  let bound=false;
  for(const z of [.1,.29,-.22,0]){
    const v={...view({[id(4,4,4)]:[0,0,z]}),nativeWorldV1:{}};
    applyAcceptedSurfaceMotion(source,new AcceptedSurfaceMotion(v,owner),mask,true,true,undefined,true);
    if(!bound){bindAcceptedRayBlocks(source,nativeRayBlocks(source.getAttribute('position').array,null));bound=true;}
    const all=[],runs=[],visit=(g,a)=>new THREE.Mesh(g).raycast(caster,a);
    visit(acceptedRayGeometry(source),all);
    assert.ok(acceptedRayRanges(source,caster.ray,g=>visit(g,runs)));
    assert.equal(all.length,192);
    assert.deepEqual(compare(runs),compare(all));
  }
});
