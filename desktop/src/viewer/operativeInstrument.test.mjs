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
            assert(vertex.distanceTo(nearest)<=radiusMm+2e-5,tool.id+' '+frame.name+' must fit the checked profile');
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
        // The requested-pose ghost draws the working part only; the proximal assembly keeps an empty named frame.
        if(ghost&&GHOST_HIDDEN_FORMS.has(tool.physicalProfile.parts[i]))assert.equal(vertices,0);
        else assert(vertices>0);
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
