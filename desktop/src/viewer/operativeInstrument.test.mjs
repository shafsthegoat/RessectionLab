import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import * as THREE from 'three';
import {OUTSIDE_MM} from './instrumentForms.ts';
import {instrumentHit,operativeInstrument} from './operativeInstrument.ts';
import {surgicalToolGeometryKey,surgicalToolMesh,updateSurgicalToolMesh} from './surgicalGeometry.ts';

const cwd=fileURLToPath(new URL('../../../',import.meta.url));
test('thin native blade stays solid through roll at both working parts',()=>{
  // The opt-in native assembly narrows the catalogue capsules after tool selection.
  // The ordinary mesh tolerance alone exceeds the entire radius of that blade.
  for(const radius of [.19,.18,.2]){
    const zero=[0,0,0],joint=[-.55,0,-22*2.4/5.8];
    const parts=[['blade-heel',[0,0,-22],joint],['blade-point',joint,zero]].map(([form,a0,b0])=>
      ({form,role:'working',a0,b0,a1:zero,b1:zero,radius}));
    const group=operativeInstrument({id:'scalpel',assembly:{parts}},{parameters:{}},false);
    const slots=new Map([['right',{group}]]);
    for(const {a0,b0,form} of parts){
      const centre=new THREE.Vector3(...a0).lerp(new THREE.Vector3(...b0),.5);
      const axis=new THREE.Vector3(...b0).sub(new THREE.Vector3(...a0)).normalize();
      for(let i=0;i<16;i++){
        const out=new THREE.Vector3(0,1,0).applyAxisAngle(axis,i*Math.PI/8);
        const origin=centre.clone().addScaledVector(out,10);
        const hit=instrumentHit(new THREE.Raycaster(origin,out.negate()),slots,[]);
        const depth=hit&&10-hit.distance;
        assert.ok(depth>=.9*radius&&depth<=radius+1e-6,
          `${form} radius ${radius}, roll ${i}, drawn radius ${depth}`);
      }
    }
  }
});
test('the ray through the tracked pole sees the front of the installed ball and only visible triangles',()=>{
  const zero=[0,0,0],centre=[0,0,-1.25];
  const tool={id:'navigation_pointer',assembly:{parts:[{form:'probe-tip',role:'working',a0:centre,b0:centre,a1:zero,b1:zero,radius:1.25}]}};
  const slots=new Map(), scene=new THREE.Group();
  const axis=.872505, direction=new THREE.Vector3(Math.sqrt(1-axis*axis),0,axis);
  const ray=new THREE.Raycaster(direction.clone().multiplyScalar(-300),direction);
  const put=(slot,distance)=>{
    const group=operativeInstrument(tool,{parameters:{}},false);
    group.position.copy(direction).multiplyScalar(-distance);
    scene.add(group);slots.set(slot,{group});scene.updateMatrixWorld(true);
    return group;
  };
  put('right',0);
  const hit=instrumentHit(ray,slots,[]);
  assert.equal(hit.slot,'right');
  assert.ok(300-hit.distance>2 && 300-hit.distance<2.19, 'front face lies well in front of tissue 0.62 mm from pole');
  const other=put('left',5);
  assert.equal(instrumentHit(ray,slots,[]).slot,'left');
  assert.equal(instrumentHit(ray,slots,[new THREE.Plane(direction,3)]).slot,'right');
  other.visible=false;
  assert.deepEqual(instrumentHit(ray,slots,[]),hit);
  scene.visible=false;
  assert.equal(instrumentHit(ray,slots,[]),null);
});
const probe=`
import json
from resectionlab.surgical_tools import catalog,operative_tool_parameters
from resectionlab.surgical_motion import envelopes
rows=[]
for tool in catalog(operative=True)+catalog(operative=2)+catalog(operative=3):
 for jaw in (0.,5.):
  params=operative_tool_parameters(tool["id"],{"jawOpeningMm":jaw},tool["physicalProfile"]["revision"])
  cover=envelopes(tool,params,[0,0,0],[0,0,0,1])
  rows.append([tool,[dict(a=a.tolist(),b=b.tolist(),radiusMm=r,part=part) for a,b,r,part in cover],jaw])
print(json.dumps(rows))
`;
/** Points of everything drawn, in the tool's own frame. */
function drawnPoints(group,keep=()=>true){
  const out=[];group.updateMatrixWorld(true);
  group.traverse(mesh=>{
    if(!mesh.isMesh||!mesh.visible||!keep(mesh))return;
    const p=mesh.geometry.getAttribute('position');
    for(let i=0;i<p.count;i++)out.push(group.worldToLocal(new THREE.Vector3().fromBufferAttribute(p,i).applyMatrix4(mesh.matrixWorld)));
  });
  return out;
}
test('the 21 physical profile meshes of revisions 1-3 and proposed tools stay in every native local contact cover',()=>{
  const rows=JSON.parse(execFileSync(cwd+'.venv/bin/python',['-c',probe],{cwd,encoding:'utf8'}));
  assert.equal(rows.length,126);
  // Revision 3 draws the anatomy-scale blade and router from their own covers.
  const long=rows.find(([tool])=>tool.id==='scalpel'&&tool.physicalProfile.revision===3);
  const edge=long[1].filter(c=>c.part==='working').map(c=>Math.min(c.a[2],c.b[2]));
  assert(Math.min(...edge)<=-22+1e-9,'revision 3 scalpel edge must reach 22 mm');
  const router=rows.find(([tool])=>tool.id==='craniotome'&&tool.physicalProfile.revision===3);
  assert.equal(router[0].physicalProfile.profileId,'craniotome_router');
  for(const [tool,cover,jaw] of rows){
    for(const ghost of [false,true]){
      const slot={position:[0,0,0],quaternion:[0,0,0,1],parameters:{jawOpeningMm:jaw,rpm:15000},
        contactGeometry:cover,instrument:tool.id,active:false};
      const group=surgicalToolMesh(tool,slot,ghost),meshes=()=>group.children.filter(m=>m.visible).map(m=>m.name.slice(11)).sort();
      const segments=cover.map(({a,b,radiusMm})=>[new THREE.Line3(new THREE.Vector3(...a),new THREE.Vector3(...b)),radiusMm]),near=new THREE.Vector3();
      const over=point=>Math.min(...segments.map(([line,r])=>(line.distanceSq()?line.closestPointToPoint(point,true,near):near.copy(line.start)).distanceTo(point)-r));
      for(const point of drawnPoints(group))assert(over(point)<=OUTSIDE_MM,`${tool.id} is drawn ${over(point)} mm outside its cover`);
      for(const mesh of group.children)assert.equal(mesh.material.transparent,ghost);
      const head=tool.physicalProfile.parts.some(form=>form==='fluted-burr'||form==='side-cutter'),handle=tool.physicalProfile.revision>1;
      // The requested-pose ghost draws the working part only.
      assert.deepEqual(meshes(),['body',...(handle&&!ghost?['handle']:[]),...(head?['head']:[])].sort(),tool.id);
      // Driven, the head is drawn as the surface its edges sweep and the lamp lights. The ghost never is.
      updateSurgicalToolMesh(group,{...slot,driven:true},ghost);
      assert.deepEqual(meshes(),['body',...(handle&&!ghost?['handle']:[]),...(head?[ghost?'head':'driven-head']:[])].sort(),tool.id);
      if(!ghost)assert(group.children[0].material.emissive.r>.5);
      // The engine's word on this tick outranks the latched switch, both ways.
      updateSurgicalToolMesh(group,{...slot,active:true,driven:false},ghost);
      assert.equal(group.children[0].material.emissive.r,0);
      if(head)assert(meshes().includes('head'));
    }
  }
});

test('the jaws follow the opening the engine publishes, without a new mesh',()=>{
  const assemblies=JSON.parse(execFileSync(cwd+'.venv/bin/python',['-c',`
import json
from resectionlab.physics_world import tool_shape_input
from resectionlab.surgical_tool_profiles import PROFILE_INDEX
print(json.dumps([dict(tool_shape_input(PROFILE_INDEX[n]), instrument=n) for n in ('tumor_forceps', 'dural_scissors')], default=float))
`],{cwd,encoding:'utf8',env:{...process.env,PYTHONPATH:cwd+'src'}}));
  for(const assembly of assemblies){
    const tool={id:assembly.instrument,assembly,parameters:{}},slot={instrument:tool.id,position:[0,0,0],quaternion:[0,0,0,1],parameters:{},
      active:false,inserted:true,jawOpeningMm:8};
    const group=surgicalToolMesh(tool,slot),jaws=group.getObjectByName('instrument:jaws'),key=surgicalToolGeometryKey(tool,slot);
    // The outermost point of the left jaw's end: half the opening and the jaw's own radius from the axis.
    const left=()=>-Math.min(...drawnPoints(group,mesh=>mesh===jaws).filter(p=>p.z>-.1).map(p=>p.x)),r=left()-4;
    assert(r>.1&&r<.381,'the jaws are drawn at the engine\'s opening');
    for(const opening of [3,0]){
      const now={...slot,jawOpeningMm:opening},before=jaws.geometry;
      assert.equal(surgicalToolGeometryKey(tool,now),key);
      updateSurgicalToolMesh(group,now);
      assert.equal(jaws.geometry,before);
      assert(Math.abs(left()-opening/2-r)<.03,`${tool.id} at ${opening} mm is drawn ${left()} mm to the left`);
      const fresh=surgicalToolMesh(tool,now).getObjectByName('instrument:jaws').geometry;
      assert.deepEqual(jaws.geometry.getAttribute('position').array,fresh.getAttribute('position').array);
    }
    // The ghost shows the opening that is asked for, not the one the hand has.
    const asked={...slot,parameters:{jawOpeningMm:3}};
    assert.notEqual(surgicalToolGeometryKey(tool,asked,true),surgicalToolGeometryKey(tool,slot,true));
    assert.equal(surgicalToolGeometryKey(tool,asked),key);
  }
});

test('opted-in Frazier meshes consume the native mouth footprint at the actual tip pose',()=>{
  const query=`
import json
from resectionlab.surgical_suction_traction import mouth_descriptor
from resectionlab.surgical_tools import catalog,operative_tool_parameters
from resectionlab.surgical_motion import envelopes
tool=next(row for row in catalog(operative=3) if row['id']=='frazier_suction')
params=operative_tool_parameters(tool['id'],{},3)
cover=[dict(a=a.tolist(),b=b.tolist(),radiusMm=r,part=part) for a,b,r,part in envelopes(tool,params,[0,0,0],[0,0,0,1])]
print(json.dumps([tool,cover,mouth_descriptor()]))
`;
  const [tool,contactGeometry,mouth]=JSON.parse(execFileSync(cwd+'.venv/bin/python',['-c',query],{cwd,encoding:'utf8'}));
  const pose={position:[4,3,2],quaternion:[0,Math.SQRT1_2,0,Math.SQRT1_2],parameters:{},instrument:tool.id,active:true};
  const declared={...pose,contactGeometry,suctionMouthGeometry:mouth};
  const ordinary={...tool,physicalProfile:undefined};
  const morph={...declared,suctionMouthGeometry:{...mouth,innerRadiusMm:.82}};
  assert.notEqual(surgicalToolGeometryKey(tool,declared),surgicalToolGeometryKey(tool,morph));
  for(const [instrument,slot] of [[tool,declared],[ordinary,{...pose,suctionMouthGeometry:mouth}],[tool,morph]]){
    const group=surgicalToolMesh(instrument,slot);
    const tube=drawnPoints(group,mesh=>!/handle/.test(mesh.name)).filter(p=>p.z>=mouth.startMm[2]-1e-6),radius=tube.map(p=>Math.hypot(p.x,p.y));
    assert(tube.length>0);
    assert(Math.abs(Math.max(...tube.map(p=>p.z))-mouth.endMm[2])<1e-6);
    assert(Math.abs(Math.min(...radius)-slot.suctionMouthGeometry.innerRadiusMm)<1e-6);
    assert(Math.abs(Math.max(...radius)-mouth.outerRadiusMm)<1e-6);
    const axis=new THREE.Vector3(0,0,1).applyQuaternion(group.quaternion);
    const front=new THREE.Vector3(...slot.position).addScaledVector(axis,.1);
    const bore=new THREE.Raycaster(front,axis.negate(),0,4.1);
    assert.equal(bore.intersectObject(group,true).length,0,'the declared four-millimetre bore is open');
  }
});

test('the checked V4 CUSA shaft uses the open research tube at the accepted tip',()=>{
  const tool={id:'cusa',radiusMm:1.5,shaftRadiusMm:.5,physicalProfile:{profileId:'cusa',parts:['shaft','aspiration-lumen']}};
  const shaft={a:[0,0,-40],b:[0,0,0],radiusMm:.5,part:'shaft'};
  const working={a:[0,0,0],b:[0,0,0],radiusMm:1.5,part:'working'};
  const rotation=new THREE.Quaternion().setFromEuler(new THREE.Euler(.33,-.81,.27));
  const slot={instrument:'cusa',position:[43.82,39.17,34.68],quaternion:rotation.toArray(),parameters:{},
    active:true,contactGeometry:[shaft,working]};
  assert.notEqual(surgicalToolGeometryKey(tool,slot,false,true),surgicalToolGeometryKey(tool,slot));
  const reach=group=>Math.max(...drawnPoints(group).map(p=>p.z));
  assert(reach(surgicalToolMesh(tool,slot))>1.49,'the stock profile draws the sphere it collides with');
  for(const unmatched of [
    {...slot,contactGeometry:[{...shaft,radiusMm:.725},working]},
    {...slot,contactGeometry:[shaft,{...working,b:[0,0,.5]}]},
  ]){
    assert.equal(surgicalToolGeometryKey(tool,unmatched,false,true),surgicalToolGeometryKey(tool,unmatched));
    assert(reach(surgicalToolMesh(tool,unmatched,false,true))>1.49);
  }
  for(const ghost of [false,true]){
    const group=surgicalToolMesh(tool,slot,ghost,true);group.updateMatrixWorld(true);
    const tube=group.getObjectByName('instrument:body');
    assert.equal(tube.material.transparent,ghost);
    assert(reach(group)<1e-6);
    const axis=new THREE.Vector3(0,0,1).applyQuaternion(rotation);
    const radial=new THREE.Vector3(1,0,0).applyQuaternion(rotation);
    const tip=new THREE.Vector3(...slot.position);
    const front=tip.clone().addScaledVector(axis,.5);
    const ray=new THREE.Raycaster(front.clone(),axis.clone().negate(),0,10);
    for(const [radius,steel] of [[0,false],[.35,false],[.445,true],[.525,false]]){
      ray.ray.origin.copy(front).addScaledVector(radial,radius);
      const [hit]=ray.intersectObject(tube);
      assert.equal(!!hit,steel);
      if(hit)assert(Math.abs(hit.point.clone().sub(tip).dot(axis))<1e-6);
    }
  }
});

test('accepted open CUSA draws one rim at the face plane, a satin end on its wall and an open bore',()=>{
  const tool={id:'cusa',physicalProfile:{profileId:'cusa_flat_tip',parts:['shaft','flat-annular-tip']}};
  const rotation=new THREE.Quaternion().setFromEuler(new THREE.Euler(.41,-.27,.83));
  const cusaTip={revision:3,outerRadiusMm:1,innerRadiusMm:.785,exactLengthMm:12,faceLocal:[0,0,0],axisLocal:[0,0,1]};
  const slot={instrument:'cusa',position:[3.2,-4.1,7.7],quaternion:rotation.toArray(),parameters:{},active:false,
    contactGeometry:[{a:[0,0,-40],b:[0,0,-12],radiusMm:1,part:'shaft'},
      {a:[0,0,-1],b:[0,0,-1],radiusMm:1,part:'working'}],cusaTip};
  const group=surgicalToolMesh(tool,slot);group.updateMatrixWorld(true);
  const [mesh]=group.children;
  assert.equal(group.children.length,1);
  assert.equal(mesh.material.transparent,false);assert.equal(mesh.material.depthWrite,true);assert.equal(mesh.material.polygonOffset,false);

  // The annulus is the sole face hit; the open axis reaches the shaft closure.
  const axis=new THREE.Vector3(0,0,1).applyQuaternion(rotation);
  const fromFront=(x,y)=>new THREE.Raycaster(group.localToWorld(new THREE.Vector3(x,y,1)),axis.clone().negate()).intersectObject(group,true);
  assert.equal(fromFront(.89,.04).filter(hit=>Math.abs(hit.distance-1)<1e-6).length,1);
  const [centreHit]=fromFront(0,0);
  assert(Math.abs(centreHit.distance-12)<1e-6);

  // A camera behind the face sees the distal finish on the same outer surface.
  const seen=z=>{
    const from=new THREE.Vector3(.46,0,-.89).normalize(),point=new THREE.Vector3(1,0,z);
    const [hit]=new THREE.Raycaster(group.localToWorld(point.clone().addScaledVector(from,5)),from.clone().negate().applyQuaternion(rotation)).intersectObject(group,true);
    assert(hit.point.distanceTo(group.localToWorld(point))<1e-6);
    const surface=mesh.geometry.getAttribute('instrumentSurface');
    return {metalness:surface.getX(hit.face.a),roughness:surface.getY(hit.face.a)};
  };
  assert(seen(-.3).roughness>seen(-3).roughness,'the distal wall has a satin finish');
  assert(seen(-.3).metalness<seen(-3).metalness,'the satin finish has a stronger diffuse response');
});

const flatTipQuery=`
import json, numpy as np
from resectionlab import surgical_cusa_flat_tip as flat, surgical_cusa_v4 as v4, surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_tool_profiles import PROFILE_INDEX, profile_segments
rows = []
for tip in (2, 3):
    labels = np.zeros((8, 8, 8), np.uint16); labels[:, :, 6:] = 1
    scene = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'Tumour core', 'material': 'tumor', 'target': True}],
                          {'kind': 'generated'}, {v4.PROPERTY: {'schema': v4.SCHEMA},
                          rf.PROPERTY: {**rf.default_declaration(rf.REVISION_2), 'cusaTipRevision': tip,
                                        'tipInnerDiameterMm': 1.14}})
    engine = SurgicalEngine(scene)
    cover = [dict(a=list(map(float, a)), b=list(map(float, b)), radiusMm=r, part=role)
             for a, b, r, role, _ in profile_segments(PROFILE_INDEX['cusa_flat_tip'], 0.)]
    forms = [form for *_, form in profile_segments(PROFILE_INDEX['cusa_flat_tip'], 0.)]
    rows.append([flat.descriptor(engine, {'amplitude': .8, 'aspiration': .4}), cover, forms])
print(json.dumps(rows))
`;
test('the flat CUSA tube is drawn from the engine descriptor: radii, length, face plane and bore (cusaTip)',()=>{
  const rows=JSON.parse(execFileSync(cwd+'.venv/bin/python',['-c',flatTipQuery],{cwd,encoding:'utf8'}));
  const rotation=new THREE.Quaternion().setFromEuler(new THREE.Euler(.41,-.27,.83));
  const close=(a,b,label)=>assert(Math.abs(a-b)<1e-6,`${label}: ${a} vs ${b}`);
  for(const [descriptor,cover,forms] of rows){
    for(const tilt of [[0,0,1],[0,0,2]]){
      // The descriptor's own axis need not be a unit vector.
      const tip={...descriptor,axisLocal:tilt};
      const tool={id:'cusa',radiusMm:1.5,shaftRadiusMm:.5,physicalProfile:{profileId:'cusa_flat_tip',parts:forms}};
      const slot={instrument:'cusa',position:[3.2,-4.1,7.7],quaternion:rotation.toArray(),parameters:{},active:true,
        contactGeometry:cover,cusaTip:tip};
      // The geometry key follows every drawn descriptor field of revision 3; revision 2 keeps its radii-only key.
      const key=surgicalToolGeometryKey(tool,slot);
      const moved=surgicalToolGeometryKey(tool,{...slot,cusaTip:{...tip,faceLocal:[0,0,.25]}});
      if(tip.revision===3)assert.notEqual(moved,key);
      else{
        assert.equal(moved,key);
        assert(key.endsWith(JSON.stringify(['cusaTip',2,tip.outerRadiusMm,tip.innerRadiusMm])+']'));
      }
      const group=surgicalToolMesh(tool,slot),ro=tip.outerRadiusMm,ri=tip.innerRadiusMm,length=tip.exactLengthMm,declared=cover.find(c=>c.part==='shaft');
      const closure=declared.b[2]+declared.radiusMm;
      // In front of the shaft's round end only the tube is drawn; its rear edge ring stands at the exact length.
      const points=drawnPoints(group),tube=points.filter(p=>p.z>closure+1e-6),r=tube.map(p=>Math.hypot(p.x,p.y));
      close(Math.max(...r),ro,'outer radius');close(Math.max(...points.map(p=>p.z)),0,'face plane');
      assert(points.some(p=>Math.abs(p.z+length)<1e-6&&Math.abs(Math.hypot(p.x,p.y)-ri)<1e-6),'exact length');
      if(tip.revision===3){
        close(Math.min(...r),ri,'bore radius');
        close(ro-ri,tip.wallThicknessMm,'wall thickness');
        close(-closure,tip.bore.openDepthOnAxisMm,'open bore depth');
        assert.deepEqual(declared,{...declared,a:tip.shaft.aLocal,b:tip.shaft.bLocal,radiusMm:tip.shaft.radiusMm},'the descriptor names the cover\'s shaft');
      }
      close(Math.min(...points.map(p=>p.z)),declared.a[2]-declared.radiusMm,'shaft rear');
      // Rays along the axis from in front of the face: the open bore receives the axial ray until its closure,
      // the rim stops a ray between Ri and Ro; the revision 2 face is closed metal.
      const world=group.getWorldQuaternion(new THREE.Quaternion()),axis=new THREE.Vector3(0,0,1).applyQuaternion(world);
      for(const [offset,depth] of [[0,tip.revision===3?tip.bore.openDepthOnAxisMm:0],[(ri+ro)/2,0]]){
        const ray=new THREE.Raycaster(group.localToWorld(new THREE.Vector3(offset,0,.5)),axis.clone().negate(),0,60);
        const [hit]=ray.intersectObject(group,true);
        close(hit.distance-.5,depth,`axial ray at r=${offset}`);
      }
    }
  }
});
