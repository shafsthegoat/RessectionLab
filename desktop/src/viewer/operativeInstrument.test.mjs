import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import * as THREE from 'three';
import {surgicalToolGeometryKey,surgicalToolMesh,updateSurgicalToolAnimation} from './surgicalGeometry.ts';
import {GHOST_HIDDEN_FORMS} from './operativeInstrument.ts';

const cwd=fileURLToPath(new URL('../../../',import.meta.url));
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
test('the 21 physical profile meshes of revisions 1-3 and proposed tools fit every native local contact cover',()=>{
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
        contactGeometry:cover,instrument:tool.id,active:true};
      const group=surgicalToolMesh(tool,slot,ghost);
      updateSurgicalToolAnimation(group,.017,.25);
      group.updateMatrixWorld(true);
      assert.equal(group.children.length,cover.length);
      for(const [i,frame] of group.children.entries()){
        const {a,b,radiusMm}=cover[i],segment=new THREE.Line3(new THREE.Vector3(...a),new THREE.Vector3(...b));
        assert.equal(frame.name,'instrument:'+tool.physicalProfile.parts[i]);
        let vertices=0;
        frame.traverse(mesh=>{
          if(!mesh.isMesh)return;
          assert.equal(mesh.material.transparent,ghost);
          const positions=mesh.geometry.getAttribute('position'),vertex=new THREE.Vector3(),nearest=new THREE.Vector3();
          for(let j=0;j<positions.count;j++){
            vertex.fromBufferAttribute(positions,j).applyMatrix4(mesh.matrixWorld);
            if(segment.distanceSq()===0)nearest.copy(segment.start);
            else segment.closestPointToPoint(vertex,true,nearest);
            const distance=vertex.distanceTo(nearest);
            if(tool.id!=='frazier_suction'&&['shaft','blade-heel','blade-point','scissor-edge','paddle-strip','fluted-burr','side-cutter','forceps-arm','serrated-jaw','fine-jaw'].includes(tool.physicalProfile.parts[i]))
              assert(Math.abs(distance-radiusMm)<2e-5,tool.id+' '+frame.name+' follows the full contact surface');
            assert(distance<=radiusMm+2e-5,tool.id+' '+frame.name+' must fit the checked profile');
          }
          if(['blade-heel','blade-point','scissor-edge'].includes(tool.physicalProfile.parts[i])){
            const indices=mesh.geometry.index, p=new THREE.Vector3(),q=new THREE.Vector3(),r=new THREE.Vector3();
            let windingVolume=0;
            for(let k=0;k<indices.count;k+=3){
              p.fromBufferAttribute(positions,indices.getX(k));q.fromBufferAttribute(positions,indices.getX(k+1));
              r.fromBufferAttribute(positions,indices.getX(k+2));windingVolume+=p.dot(q.cross(r))/6;
            }
            assert(windingVolume>0,'beveled cutting steel must render its outward face');
          }
          vertices+=positions.count;
        });
        // These forms share the cover's shape, so they are drawn as wide as what tissue meets, in both directions.
        const form=tool.physicalProfile.parts[i];
        if(!ghost&&['flat-handle','motor-handpiece','ultrasonic-handpiece','driver-grip'].includes(form)){
          const inFrame=frame.matrixWorld.clone().invert(),box=new THREE.Box3(),vertex=new THREE.Vector3();
          frame.traverse(mesh=>{
            if(!mesh.isMesh)return;
            const positions=mesh.geometry.getAttribute('position');
            for(let j=0;j<positions.count;j++)box.expandByPoint(vertex.fromBufferAttribute(positions,j).applyMatrix4(mesh.matrixWorld).applyMatrix4(inFrame));
          });
          const size=box.getSize(new THREE.Vector3());
          for(const across of [size.x,size.z])assert(Math.abs(across-2*radiusMm)<=.5,`${tool.id} ${form} is drawn ${across} mm across a ${2*radiusMm} mm cover`);
        }
        // The requested-pose ghost draws the working part only; the proximal assembly keeps an empty named frame.
        if(ghost&&GHOST_HIDDEN_FORMS.has(tool.physicalProfile.parts[i]))assert.equal(vertices,0);
        else assert(vertices>0);
      }
      // The paddle's rounded strips have the solid's outer size.
      const strips=cover.map((c,i)=>[c,group.children[i]]).filter(([,frame])=>frame.name==='instrument:paddle-strip');
      if(strips.length){
        const drawn=new THREE.Box3(),solid=new THREE.Box3();
        for(const [{a,b,radiusMm},frame] of strips){
          drawn.expandByObject(frame,true);
          for(const end of [a,b])solid.union(new THREE.Box3().setFromCenterAndSize(new THREE.Vector3(...end),new THREE.Vector3().setScalar(2*radiusMm)));
        }
        assert(drawn.min.distanceTo(solid.min)<1e-6&&drawn.max.distanceTo(solid.max)<1e-6,tool.id+' blade must have the solid\'s outer size');
      }
    }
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
    const group=surgicalToolMesh(instrument,slot);group.updateMatrixWorld(true);
    let shell;
    group.getObjectByName('instrument:suction-lumen').traverse(object=>{
      if(object.isMesh&&object.geometry.type==='LatheGeometry')shell=object;
    });
    assert(shell);
    const positions=shell.geometry.getAttribute('position'),point=new THREE.Vector3(),z=[],radius=[];
    for(let i=0;i<positions.count;i++){
      group.worldToLocal(point.fromBufferAttribute(positions,i).applyMatrix4(shell.matrixWorld));
      z.push(point.z);radius.push(Math.hypot(point.x,point.y));
    }
    assert(Math.abs(Math.min(...z)-mouth.startMm[2])<1e-6);
    assert(Math.abs(Math.max(...z)-mouth.endMm[2])<1e-6);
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
  assert.equal(surgicalToolMesh(tool,slot).getObjectByName('instrument:cusa-shaft-bore'),undefined);
  for(const unmatched of [
    {...slot,contactGeometry:[{...shaft,radiusMm:.725},working]},
    {...slot,contactGeometry:[shaft,{...working,b:[0,0,.5]}]},
  ]){
    assert.equal(surgicalToolGeometryKey(tool,unmatched,false,true),surgicalToolGeometryKey(tool,unmatched));
    assert.equal(surgicalToolMesh(tool,unmatched,false,true).getObjectByName('instrument:cusa-shaft-bore'),undefined);
  }
  for(const ghost of [false,true]){
    const group=surgicalToolMesh(tool,slot,ghost,true);group.updateMatrixWorld(true);
    const tube=group.getObjectByName('instrument:cusa-shaft-bore');
    assert.equal(tube.material.transparent,ghost);
    assert.equal(group.getObjectByName('instrument:aspiration-lumen').children.length,0);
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

test('accepted open CUSA puts the finish on the visible wall and draws one rim at the face plane',()=>{
  const tool={id:'cusa',physicalProfile:{profileId:'cusa_flat_tip',parts:['shaft','flat-annular-tip']}};
  const rotation=new THREE.Quaternion().setFromEuler(new THREE.Euler(.41,-.27,.83));
  const cusaTip={revision:3,outerRadiusMm:1,innerRadiusMm:.785,exactLengthMm:12,faceLocal:[0,0,0],axisLocal:[0,0,1],
    shaft:{aLocal:[0,0,-40],bLocal:[0,0,-12],radiusMm:1}};
  const slot={instrument:'cusa',position:[3.2,-4.1,7.7],quaternion:rotation.toArray(),parameters:{},active:false,
    contactGeometry:[{a:[0,0,-40],b:[0,0,-12],radiusMm:1,part:'shaft'},
      {a:[0,0,-1],b:[0,0,-1],radiusMm:1,part:'working'}],cusaTip};
  const group=surgicalToolMesh(tool,slot);group.updateMatrixWorld(true);
  const wall=group.getObjectByName('instrument:cusa-flat-wall');
  const rim=group.getObjectByName('instrument:cusa-flat-rim');
  const shaft=group.getObjectByName('instrument:cusa-flat-shaft');
  const bore=group.getObjectByName('instrument:cusa-flat-bore');
  for(const mesh of [wall,rim,shaft,bore]){
    assert.equal(mesh.material.transparent,false);
    assert.equal(mesh.material.depthWrite,true);
    assert.equal(mesh.material.polygonOffset,false);
  }

  // The actual annulus is the sole face hit; the open axis reaches the shaft closure.
  const axis=new THREE.Vector3(0,0,1).applyQuaternion(rotation);
  const fromFront=(x,y)=>new THREE.Raycaster(group.localToWorld(new THREE.Vector3(x,y,1)),axis.clone().negate())
    .intersectObject(group,true);
  const faceHits=fromFront(.89,.04).filter(hit=>Math.abs(hit.distance-1)<1e-6);
  assert.deepEqual(faceHits.map(hit=>hit.object.name),[rim.name]);
  const [centreHit]=fromFront(0,0);
  assert.equal(centreHit.object,shaft);
  assert(Math.abs(centreHit.distance-12)<1e-6);

  // A camera behind the face sees the distal finish on the same outer surface.
  const viewFromRear=new THREE.Vector3(.46,0,-.89).normalize();
  const wallPoint=new THREE.Vector3(1,0,-.3);
  const rayOrigin=group.localToWorld(wallPoint.clone().addScaledVector(viewFromRear,5));
  const [sideHit]=new THREE.Raycaster(rayOrigin,viewFromRear.negate().applyQuaternion(rotation)).intersectObject(group,true);
  assert.equal(sideHit.object,wall);
  assert(sideHit.point.distanceTo(group.localToWorld(wallPoint))<1e-6);
  const finish=wall.material.roughnessMap;
  assert.equal(wall.material.metalnessMap,finish);
  const {data,height}=finish.image;
  const distalRow=Math.floor(sideHit.uv.y*height)*4, shaftwardRow=Math.floor(.75*height)*4;
  assert(data[distalRow+1]>data[shaftwardRow+1],'the distal wall has a satin finish');
  assert(data[distalRow+2]<data[shaftwardRow+2],'the satin finish has a stronger diffuse response');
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
  const local=(group,mesh)=>{
    const positions=mesh.geometry.getAttribute('position'),point=new THREE.Vector3(),out=[];
    for(let i=0;i<positions.count;i++)out.push(group.worldToLocal(point.fromBufferAttribute(positions,i).applyMatrix4(mesh.matrixWorld)).clone());
    return out;
  };
  const close=(a,b,label)=>assert(Math.abs(a-b)<1e-6,`${label}: ${a} vs ${b}`);
  for(const [descriptor,cover,forms] of rows){
    for(const face of [[0,0,0],[0,0,.5]]){
      const tip={...descriptor,faceLocal:face};
      const tool={id:'cusa',radiusMm:1.5,shaftRadiusMm:.5,physicalProfile:{profileId:'cusa_flat_tip',parts:forms}};
      const slot={instrument:'cusa',position:[3.2,-4.1,7.7],quaternion:rotation.toArray(),parameters:{},active:true,
        contactGeometry:cover,cusaTip:tip};
      // The geometry key follows every drawn descriptor field of revision 3; revision 2 keeps its radii-only key.
      const key=surgicalToolGeometryKey(tool,slot);
      const moved=surgicalToolGeometryKey(tool,{...slot,cusaTip:{...tip,faceLocal:[0,0,face[2]+.25]}});
      const shaftless=surgicalToolGeometryKey(tool,{...slot,cusaTip:{...tip,shaft:{...(tip.shaft??{}),radiusMm:.7}}});
      if(tip.revision===3){assert.notEqual(moved,key);assert.notEqual(shaftless,key);}
      else{
        assert.equal(moved,key);assert.equal(shaftless,key);
        assert(key.endsWith(JSON.stringify(['cusaTip',2,tip.outerRadiusMm,tip.innerRadiusMm])+']'));
      }
      const group=surgicalToolMesh(tool,slot);group.updateMatrixWorld(true);
      assert.deepEqual(group.userData.cusaFlatTip,{revision:tip.revision,outerRadiusMm:tip.outerRadiusMm,
        innerRadiusMm:tip.innerRadiusMm,exactLengthMm:tip.exactLengthMm});
      const ro=tip.outerRadiusMm,ri=tip.innerRadiusMm,length=tip.exactLengthMm,z0=face[2];
      const metal=group.getObjectByName(tip.revision===3?'instrument:cusa-flat-wall':'instrument:cusa-flat-tube');
      const points=local(group,metal),r=points.map(p=>Math.hypot(p.x,p.y)),z=points.map(p=>p.z);
      close(Math.max(...r),ro,'outer radius');close(Math.max(...z),z0,'face plane');close(Math.min(...z),z0-length,'exact length');
      if(tip.revision===3){
        close(Math.min(...r),ri,'bore radius');
        close(ro-ri,tip.wallThicknessMm,'wall thickness');
        // Every vertex at the face plane lies on the annular rim Ri <= r <= Ro.
        for(const [i,p] of points.entries())if(Math.abs(p.z-z0)<1e-9)assert(r[i]>=ri-1e-6&&r[i]<=ro+1e-6);
      }
      const shaft=local(group,group.getObjectByName('instrument:cusa-flat-shaft'));
      const shaftZ=shaft.map(p=>p.z),shaftR=shaft.map(p=>Math.hypot(p.x,p.y));
      const declared=tip.revision===3?tip.shaft:cover.find(c=>c.part==='shaft');
      const front=tip.revision===3?declared.bLocal[2]:declared.b[2],rear=tip.revision===3?declared.aLocal[2]:declared.a[2];
      close(Math.max(...shaftR),declared.radiusMm,'shaft radius');
      close(Math.max(...shaftZ),z0+front+declared.radiusMm,'bore closure');close(Math.min(...shaftZ),z0+rear-declared.radiusMm,'shaft rear');
      if(tip.revision===3)close(-front-declared.radiusMm,tip.bore.openDepthOnAxisMm,'open bore depth');
      // Rays along the axis from in front of the face: the open bore receives the axial ray until its closure,
      // the rim stops a ray between Ri and Ro; the revision 2 face is closed metal.
      const world=group.getWorldQuaternion(new THREE.Quaternion()),axis=new THREE.Vector3(0,0,1).applyQuaternion(world);
      for(const [offset,depth] of [[0,tip.revision===3?tip.bore.openDepthOnAxisMm:0],[(ri+ro)/2,0]]){
        const ray=new THREE.Raycaster(group.localToWorld(new THREE.Vector3(offset,0,z0+.5)),axis.clone().negate(),0,60);
        const [hit]=ray.intersectObject(group,true);
        close(hit.distance-.5,depth,`axial ray at r=${offset}`);
      }
    }
  }
});
