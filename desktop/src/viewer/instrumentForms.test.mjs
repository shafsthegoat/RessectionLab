import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import * as THREE from 'three';
import {MeshBVH} from 'three-mesh-bvh';
import {INSIDE_MM,OUTSIDE_MM,instrumentPieces,pieceGeometry,placePieces} from './instrumentForms.ts';

const cwd=fileURLToPath(new URL('../../../',import.meta.url));
/** Every profile as the engine freezes it for its native solid (`tool_shape_input`): the affine law of its parts. */
const profiles=JSON.parse(execFileSync(cwd+'.venv/bin/python',['-c',`
import json
from resectionlab.physics_world import tool_shape_input
from resectionlab.surgical_tool_profiles import CUSA_FLAT_TIP_EXACT_LENGTH_MM, CUSA_FLAT_TIP_RADIUS_MM, PROFILE_IDS
shapes = [tool_shape_input(i) for i in range(1, len(PROFILE_IDS)+1)]
# The scene adds the flat tube with its bore (_instrument_input); the bore is the scene's to choose.
shapes[PROFILE_IDS.index('cusa_flat_tip')]['flatTube'] = dict(
    start=(0, 0, -CUSA_FLAT_TIP_EXACT_LENGTH_MM), end=(0, 0, 0), innerRadius=.785, outerRadius=CUSA_FLAT_TIP_RADIUS_MM, openBore=True)
print(json.dumps(shapes, default=float))
`],{cwd,encoding:'utf8',env:{...process.env,PYTHONPATH:cwd+'src'}}));

/** The solid as contact takes it (`contact.cpp`, tool_solids): capsules, and a closed cylinder in place of the working parts
 * of an instrument that declares its tube. */
function solidOf(shape,x){
  const at=(p,d)=>new THREE.Vector3(...p).addScaledVector(new THREE.Vector3(...d),x),tube=shape.flatTube??shape.suctionMouth;
  const solids=shape.parts.filter(p=>!tube||p.role!=='working').map(p=>{
    const line=new THREE.Line3(at(p.a0,p.a1),at(p.b0,p.b1)),near=new THREE.Vector3();
    const still=line.distanceSq()<1e-18;
    return {form:p.form,moves:[...p.a1,...p.b1].some(Boolean),fine:p.role==='working'||p.radius<.5,r:p.radius,line,distance:v=>(still?near.copy(line.start):line.closestPointToPoint(v,true,near)).distanceTo(v)-p.radius};
  });
  if(tube)solids.push({form:'tube',tube,distance:v=>{
    const rho=Math.hypot(v.x,v.y)-tube.outerRadius,z=Math.max(tube.start[2]-v.z,v.z-tube.end[2]);
    return Math.hypot(Math.max(rho,0),Math.max(z,0))+Math.min(Math.max(rho,z),0);
  }});
  return solids;
}
/** How far the drawn surface goes outside the solid. The distance to one convex part is convex, so over a triangle it is
 * largest at a corner: this is a bound for whole triangles, not a sample of points. */
function outside(geometry,solids){
  const p=geometry.getAttribute('position'),corner=i=>new THREE.Vector3().fromBufferAttribute(p,i);let worst=0;
  for(let i=0;i<p.count;i+=3){
    const left=[[corner(i),corner(i+1),corner(i+2)]];
    while(left.length){
      const [a,b,c]=left.pop(),over=Math.min(...solids.map(s=>Math.max(s.distance(a),s.distance(b),s.distance(c))));
      const ab=a.distanceTo(b),bc=b.distanceTo(c),ca=c.distanceTo(a),longest=Math.max(ab,bc,ca);
      if(over<=Math.max(worst,.95*OUTSIDE_MM)||longest<.004){worst=Math.max(worst,over);continue;}
      const [p1,p2,p3]=longest===ab?[a,b,c]:longest===bc?[b,c,a]:[c,a,b],middle=p1.clone().lerp(p2,.5);
      left.push([p1,middle,p3],[middle,p2,p3]);
    }
  }
  return worst;
}
/** How deep the drawn surface lies under the solid's: over points of the solid's own surface, the distance to drawn metal. */
function inside(geometry,solids,moving){
  const bvh=new MeshBVH(geometry),worst={},hit={};
  const measure=(point,own)=>{
    if(solids.some(s=>s!==own&&s.distance(point)<-1e-6))return;
    const d=bvh.closestPointToPoint(point,hit).distance;
    if(!(d<=worst[own.form]))worst[own.form]=d;
  };
  for(const own of solids)if(!moving||own.moves){
    const point=new THREE.Vector3();
    if(own.tube){
      const {start,end,innerRadius:ri,outerRadius:ro}=own.tube;
      for(let k=0;k<48;k++){
        const c=Math.cos(k*Math.PI/24),s=Math.sin(k*Math.PI/24);
        for(let z=start[2];z<=end[2]+1e-9;z+=.1)measure(point.set(ro*c,ro*s,z),own);
        // The mouth is open in the drawing and in the fluid law, and closed for contact: a declared difference.
        for(let rho=ri;rho<=ro;rho+=.05)measure(point.set(rho*c,rho*s,end[2]),own);
      }
      continue;
    }
    const {line,r}=own,axis=line.delta(new THREE.Vector3()),length=axis.length();
    if(length>1e-9)axis.normalize();else axis.set(0,0,1);
    const e1=new THREE.Vector3(0,1,0).cross(axis).normalize(),e2=axis.clone().cross(e1),around=own.fine?48:36,step=own.fine?Math.max(.06,r/12):.5;
    const ring=(centre,tilt)=>{for(let k=0;k<around;k++){
      const a=2*Math.PI*k/around,c=Math.cos(tilt)*r;
      measure(point.copy(centre).addScaledVector(e1,c*Math.cos(a)).addScaledVector(e2,c*Math.sin(a)).addScaledVector(axis,Math.sin(tilt)*r),own);
    }};
    for(let s=0;s<=length;s+=step)ring(line.start.clone().addScaledVector(axis,s),0);
    for(let k=0;k<=12;k++){ring(line.end,k*Math.PI/24);ring(line.start,-k*Math.PI/24);}
  }
  return worst;
}

test('the drawn form of every instrument agrees with the solid the engine collides and cuts with',t=>{
  assert.equal(profiles.length,26);
  assert.equal(profiles.at(-1).profileId,'craniotome_dura_guard');
  for(const shape of profiles){
    const pieces=instrumentPieces(shape.parts,shape.profileId,shape.flatTube??shape.suctionMouth);
    const heads=pieces.head.length?['head','driven-head']:['head'];
    for(const head of heads){
      const drawn=[...pieces.body,...pieces.handle,...pieces.jaws,...pieces[head]],geometry=pieceGeometry(drawn,2);
      for(const x of shape.maxAperture?[0,.7,2,6,12]:[0]){
        placePieces(geometry,drawn,x);
        const solids=solidOf(shape,x),out=outside(geometry,solids),deep=inside(geometry.clone(),solids,x>0);
        const [form,most]=Object.entries(deep).sort((a,b)=>b[1]-a[1])[0];
        t.diagnostic(`${shape.profileId}${head==='driven-head'?' driven':''} opening ${x}: ${geometry.getAttribute('position').count/3} triangles, `
          +`outside ${out.toFixed(3)} mm, inside ${most.toFixed(3)} mm (${form})`);
        assert(out<=OUTSIDE_MM,`${shape.profileId} is drawn ${out} mm outside its solid at ${x} mm`);
        assert(most<=INSIDE_MM,`${shape.profileId} leaves ${most} mm of its ${form} undrawn at ${x} mm`);
      }
    }
  }
});

test('a side cutter with a closed flat end stays inside its cylinder at rest and under power',()=>{
  const shape=JSON.parse(execFileSync(cwd+'.venv/bin/python',['-c',`
import json
from types import SimpleNamespace
from resectionlab.physics_world import _instrument_input
from resectionlab.surgical_tools import OPERATIVE_TOOLS, operative_tool_parameters
params = operative_tool_parameters('craniotome', {'jawOpeningMm':2.}, 3)
engine = SimpleNamespace(_operative=True, parameters=lambda slot:params)
print(json.dumps(_instrument_input(engine,'craniotome',OPERATIVE_TOOLS['craniotome'])['toolShape'],default=float))
`],{cwd,encoding:'utf8',env:{...process.env,PYTHONPATH:cwd+'src',RESECTIONLAB_NATIVE_ROUTER_SHOE:'2'}}));
  assert.equal(shape.flatTube.openBore,false);
  const pieces=instrumentPieces(shape.parts,shape.profileId,shape.flatTube),solids=solidOf(shape,0);
  const post=pieces.body.find(p=>p.part.form==='guard-post');
  // The shoe and its supporting post stop on the entire capsule. Test the
  // exposed surface of each alone so the flute cannot hide missing metal.
  for(const form of ['guard-foot','guard-post']){
    const part=pieces.body.find(p=>p.part.form===form),solid=solids.find(s=>s.form===form);
    const gap=inside(pieceGeometry([part],0),[solid],false)[form];
    assert(gap<.01,form+' is drawn '+gap+' mm inside its contact surface');
  }
  const marks=new Set();
  const z=pieceGeometry([post],0).getAttribute('position');
  for(let i=0;i<z.count;i+=3)if(post.ink[i*8]<80){
    const mm=Math.round(-z.getZ(i));
    assert(Math.abs(z.getZ(i)+mm)<.16);
    marks.add(mm);
  }
  assert.deepEqual([...marks].sort((a,b)=>a-b),Array.from({length:13},(_,i)=>i+1));
  for(const head of ['head','driven-head']){
    const drawn=[...pieces.body,...pieces.handle,...pieces[head]],geometry=pieceGeometry(drawn,0);
    const points=pieceGeometry(pieces[head],0).getAttribute('position');
    assert(points.count>0);
    for(let i=0;i<points.count;i++)assert(points.getZ(i)<=0&&points.getZ(i)>=shape.flatTube.start[2]);
    assert(outside(geometry,solids)<=OUTSIDE_MM);
    assert(Math.max(...Object.values(inside(geometry.clone(),solids,false)))<=INSIDE_MM);
  }
});

test('the flat burr keeps the declared planar face at the ball nose under both motor states',()=>{
  const shape=JSON.parse(execFileSync(cwd+'.venv/bin/python',['-c',`
import json
from types import SimpleNamespace
from resectionlab.physics_world import _instrument_input
from resectionlab.surgical_tools import OPERATIVE_TOOLS, operative_tool_parameters
params = operative_tool_parameters('cranial_drill', {'jawOpeningMm':2.}, 3)
engine = SimpleNamespace(_operative=True, parameters=lambda slot:params)
print(json.dumps(_instrument_input(engine,'cranial_drill',OPERATIVE_TOOLS['cranial_drill'])['toolShape'],default=float))
`],{cwd,encoding:'utf8',env:{...process.env,PYTHONPATH:cwd+'src',RESECTIONLAB_NATIVE_BURR_FACE:'2'}}));
  const tube=shape.flatTube;
  assert.equal(tube.openBore,false);
  assert.equal(tube.end[2],2);
  const pieces=instrumentPieces(shape.parts,shape.profileId,tube),solids=solidOf(shape,0);
  for(const head of ['head','driven-head']){
    const points=pieceGeometry(pieces[head],0).getAttribute('position');
    let faceRadius=0;
    for(let i=0;i<points.count;i++){
      assert(points.getZ(i)<=tube.end[2]&&points.getZ(i)>=tube.start[2]);
      if(points.getZ(i)===tube.end[2])faceRadius=Math.max(faceRadius,Math.hypot(points.getX(i),points.getY(i)));
    }
    assert(faceRadius>=tube.outerRadius-.01);
    const geometry=pieceGeometry([...pieces.body,...pieces.handle,...pieces[head]],0);
    assert(outside(geometry,solids)<=OUTSIDE_MM);
    assert(Math.max(...Object.values(inside(geometry.clone(),solids,false)))<=INSIDE_MM);
  }
});

test('the native punch ram follows its jaw opening against the fixed shoe',()=>{
  const shape=JSON.parse(execFileSync(cwd+'.venv/bin/python',['-c',`
import json
from resectionlab.surgical_tool_profiles import bone_punch_assembly
print(json.dumps(bone_punch_assembly()))
`],{cwd,encoding:'utf8',env:{...process.env,PYTHONPATH:cwd+'src'}}));
  const pieces=instrumentPieces(shape.parts,shape.profileId);
  assert.equal(pieces.jaws.length,1);
  const drawn=[...pieces.body,...pieces.handle,...pieces.jaws],geometry=pieceGeometry(drawn,0);
  for(const x of [0,1.5,8]){
    placePieces(geometry,drawn,x);
    const solids=solidOf(shape,x);
    assert(outside(geometry,solids)<=OUTSIDE_MM);
    assert(Math.max(...Object.values(inside(geometry.clone(),solids,x>0)))<=INSIDE_MM);
  }
});
