import assert from 'node:assert/strict';
import {test} from 'node:test';
import * as THREE from 'three';
import {operativeJoinedBore,operativeVesselWall} from './operativeVesselLumen.ts';

function installedWall(cut=null) {
  const result=operativeVesselWall({id:'source-vessel',sourcePathIndex:0,pointsRasMm:[[1,3,3],[4,3,3],[7,3,3]],
    lumenRadiiMm:[1,1,1],wallThicknessMm:.3,sourceCells:[10,11,12],cut});
  const mesh=new THREE.Mesh(result.geometry,new THREE.MeshBasicMaterial());
  mesh.updateMatrixWorld(true);
  const ray=(origin,direction)=>new THREE.Raycaster(new THREE.Vector3(...origin),new THREE.Vector3(...direction))
    .intersectObject(mesh);
  return {...result,mesh,ray};
}

const close=(a,b)=>assert(Math.abs(a-b)<1e-6,`${a} and ${b} differ`);

test('explicit vessel has distinct depth-tested inner and outer faces and an unobstructed lumen',()=>{
  const {mesh,ray,cells,innerTriangles,rimTriangles}=installedWall();
  assert.equal(innerTriangles,64);
  assert.equal(rimTriangles,0);
  assert.equal(ray([0,3,3],[1,0,0]).length,0,'axial ray passes through the lumen');
  const [inner]=ray([5,3,3],[0,1,0]);
  const [outer]=ray([5,6,3],[0,-1,0]);
  close(inner.point.y,4);
  close(outer.point.y,4.3);
  assert(inner.face.normal.y<-.95);
  assert(outer.face.normal.y>.95);
  assert([11,12].includes(cells[inner.face.a]));
  assert.equal(mesh.material.depthTest,true);
});

test('accepted severed gap leaves a pickable cut annulus and an open center on each side',()=>{
  const {ray,cells,innerTriangles,rimTriangles}=installedWall({
    before:{segmentIndex:0,fraction:5/6},after:{segmentIndex:1,fraction:1/6},
  });
  assert.equal(innerTriangles,64);
  assert.equal(rimTriangles,64);
  for(const direction of [-1,1]){
    assert.equal(ray([4,3,3],[direction,0,0]).length,0,'lumen stays open on each cut end');
    const [rim]=ray([4,4.15,3],[direction,0,0]);
    close(rim.point.x,4+direction*.5);
    close(rim.face.normal.x,-direction);
    assert.equal(cells[rim.face.a],11);
  }
  assert.equal(ray([4,6,3],[0,-1,0]).length,0,'neither wall bridges the gap');
});

test('out-of-order cuts fail instead of reconnecting or drawing a new endpoint',()=>{
  assert.throws(()=>installedWall({before:{segmentIndex:1,fraction:.5},after:{segmentIndex:0,fraction:.5}}),
    /Invalid operative vessel severed gap/);
});

test('a shared source bifurcation clears the tiny branch bore and stops clearing at an accepted gap',()=>{
  const station=[1,1,1];
  const branch=(end,radius)=>({id:String(end),sourcePathIndex:0,pointsRasMm:[station,end],
    lumenRadiiMm:[radius,radius],wallThicknessMm:.14,sourceCells:[10,11],cut:null});
  const main=branch([3,1,1],.33),offshoot=branch([1,2.8,1],.19);
  const cutOffshoot={...offshoot,cut:{before:{segmentIndex:0,fraction:.05},after:{segmentIndex:0,fraction:.25}}};
  const alongBore=bore=>{
    const result=operativeVesselWall(main,bore?[bore]:[]);
    const mesh=new THREE.Mesh(result.geometry,new THREE.MeshBasicMaterial());
    return new THREE.Raycaster(new THREE.Vector3(1.08,1,1),new THREE.Vector3(0,1,0)).intersectObject(mesh);
  };
  const bore=operativeJoinedBore(offshoot),cutBore=operativeJoinedBore(cutOffshoot);
  assert(bore(new THREE.Vector3(1.08,1.33,1))<0);
  assert(cutBore(new THREE.Vector3(1.08,1.33,1))>0);
  assert(alongBore(null).length>0);
  assert.equal(alongBore(bore).length,0,'the source junction opens laterally into the other modeled bore');
  assert(alongBore(cutBore).length>0,'the neighboring cut cannot clear the accepted gap');
});

test('a long curved bore retains the same field as its individual spans',()=>{
  const points=Array.from({length:32},(_,i)=>[.4*i,2*Math.sin(i*.2),Math.cos(i*.3)]);
  const segment={id:'long-source-vessel',sourcePathIndex:0,pointsRasMm:points,
    lumenRadiiMm:points.map((_,i)=>.3+.03*(i%7)),wallThicknessMm:.16,sourceCells:points.map((_,i)=>i),cut:null};
  const joined=operativeJoinedBore(segment);
  const spans=points.slice(1).map((_,i)=>operativeJoinedBore({...segment,pointsRasMm:points.slice(i,i+2),
    lumenRadiiMm:segment.lumenRadiiMm.slice(i,i+2),sourceCells:segment.sourceCells.slice(i,i+2)}));
  for(let i=0;i<points.length;i++)for(const offset of [-1,-.09,0,.27,1,6]){
    const [x,y,z]=points[i],probe=new THREE.Vector3(x+.1,y+offset,z+.04);
    assert.equal(joined(probe),Math.min(...spans.map(span=>span(probe))));
  }
});

test('a cut around a curved fitted path uses the same physical plane on each modeled rim',()=>{
  const segment={id:'curve',sourcePathIndex:3,pointsRasMm:[[1,1,1],[2,1,1],[2,2,1]],
    lumenRadiiMm:[.25,.25,.25],wallThicknessMm:.10,sourceCells:[9,10,11],
    cut:{before:{segmentIndex:0,fraction:.8},after:{segmentIndex:1,fraction:.2}}};
  const result=operativeVesselWall(segment);
  const mesh=new THREE.Mesh(result.geometry,new THREE.MeshBasicMaterial());
  const n=new THREE.Vector3(1,1,0).normalize();
  const origin=new THREE.Vector3(1.9,1.1,1.3);
  for(const side of [-1,1]){
    const [hit]=new THREE.Raycaster(origin,n.clone().multiplyScalar(side)).intersectObject(mesh);
    close(hit.point.distanceTo(origin),.2/Math.sqrt(2));
    close(hit.face.normal.dot(n),-side);
  }
});

test('an unresolved modeled end has separate rounded inner and outer boundaries, with no wound rim',()=>{
  const segment={id:'unresolved',sourcePathIndex:3,pointsRasMm:[[1,1,1],[4,1,1]],
    lumenRadiiMm:[.25,.25],wallThicknessMm:.10,sourceCells:[9,10],cut:null};
  const result=operativeVesselWall(segment,[],[true,true]);
  const mesh=new THREE.Mesh(result.geometry,new THREE.MeshBasicMaterial());
  const ray=(x,dx)=>new THREE.Raycaster(new THREE.Vector3(x,1,1),new THREE.Vector3(dx,0,0)).intersectObject(mesh)[0];
  close(ray(5,-1).point.x,4.35);
  close(ray(3,1).point.x,4.25);
  close(ray(0,1).point.x,.65);
  close(ray(2,-1).point.x,.75);
  assert.equal(result.rimTriangles,0);
});

test('an accepted lateral breach opens one wall, leaves axial continuity and picks its own exposed channel',()=>{
  const intact={id:'sidewall',sourcePathIndex:3,pointsRasMm:[[1,3,3],[4,3,3],[7,3,3]],
    lumenRadiiMm:[.7,.7,.7],wallThicknessMm:.18,sourceCells:[9,10,11],cut:null};
  const lateralBreach={id:'side-entry',station:{segmentIndex:0,fraction:.79},innerRasMm:[3.37,3.7,3],
    outerRasMm:[3.37,3.88,3],openingRadiusMm:.09,sourceCell:91,flowStatus:'unknown',sealFraction:null};
  const a=operativeVesselWall(intact),b=operativeVesselWall({...intact,lateralBreach});
  const ray=(result,origin,direction,far=Infinity)=>{
    const mesh=new THREE.Mesh(result.geometry,new THREE.MeshBasicMaterial());
    return new THREE.Raycaster(new THREE.Vector3(...origin),new THREE.Vector3(...direction),0,far).intersectObject(mesh);
  };
  const field=[3.37,5,3],toward=[0,-1,0];
  close(ray(a,field,toward,2)[0].point.y,3.88);
  assert.equal(ray(b,field,toward,2).length,0,'centre ray enters the connected lumen through the local wall');
  close(ray(b,field,toward)[0].point.y,2.3);
  close(ray(b,[3.52,5,3],toward,2)[0].point.y,3.88);
  assert.equal(ray(b,[1.3,3,3],[1,0,0]).length,0,'main bore remains continuous');
  const [lining]=ray(b,[3.37,3.79,3],[0,0,1],.18);
  assert(lining&&Math.abs(lining.point.z-3.09)<.003);
  assert(lining.face.normal.z<-.9);
  assert.deepEqual([lining.face.a,lining.face.b,lining.face.c].map(i=>b.cells[i]),[91,91,91]);
  assert.equal(b.rimTriangles,0,'a lateral breach does not create transection rings');
  assert(b.breachLiningTriangles>0);
  const sealed=operativeVesselWall({...intact,lateralBreach:{...lateralBreach,flowStatus:'assumed-research',sealFraction:1}});
  assert.deepEqual(sealed.geometry.index.array,b.geometry.index.array);
  assert.deepEqual(sealed.geometry.getAttribute('position').array,b.geometry.getAttribute('position').array);
});

test('accepted support erasure leaves a local gap and preserves a distinct retained cut rim',()=>{
  const base={id:'support-test',sourcePathIndex:3,pointsRasMm:[[1,2,2],[3,2,2],[5,2,2],[7,2,2],[9,2,2]],
    lumenRadiiMm:[.5,.5,.5,.5,.5],wallThicknessMm:.15,sourceCells:[9,10,null,12,13],
    cut:{before:{segmentIndex:2,fraction:.5},after:{segmentIndex:2,fraction:.75}}};
  const segment={...base,continuity:'source-wall-support-incomplete',unsupportedSpans:[1]};
  const meshOf=row=>new THREE.Mesh(operativeVesselWall(row).geometry,new THREE.MeshBasicMaterial());
  const mesh=meshOf(segment);
  const ray=(origin,direction,far=10)=>new THREE.Raycaster(new THREE.Vector3(...origin),new THREE.Vector3(...direction),0,far);
  assert(ray([4,4,2],[0,-1,0]).intersectObject(meshOf(base)).length>0);
  assert.equal(ray([4,4,2],[0,-1,0]).intersectObject(mesh).length,0,'erased wall has no triangles or legacy bore');
  for(const x of [2,5.5,8])close(ray([x,4,2],[0,-1,0]).intersectObject(mesh)[0].point.y,2.65);
  const [remainingRim]=ray([6.25,2.58,2],[-1,0,0],.4).intersectObject(mesh);
  close(remainingRim.point.x,6);
  assert.equal(ray([4,2.58,2],[-1,0,0],1.5).intersectObject(mesh).length,0,'support loss creates no inferred injury rim');
  const field=operativeJoinedBore(segment);
  assert(field(new THREE.Vector3(2.9,2,2))<0);
  assert(field(new THREE.Vector3(3.2,2,2))>0);
  const unrepresentedCut=operativeVesselWall({...segment,unsupportedSpans:[1,2]});
  assert.equal(unrepresentedCut.rimTriangles,0,'historical wound has no rim when adjacent accepted support is absent');
  const erased=operativeVesselWall({...segment,continuity:'source-wall-support-removed',unsupportedSpans:[0,1,2,3]});
  assert.equal(erased.geometry.index.count,0);
});

function curvedVessel(id,angle){
  const pointsRasMm=Array.from({length:20},(_,i)=>[75+i*.53*Math.cos(angle),-42+i*.53*Math.sin(angle),19+.33*Math.sin(i*.57)]);
  return {id,sourcePathIndex:0,pointsRasMm,lumenRadiiMm:pointsRasMm.map((_,i)=>.18+.055*(i%9)),
    wallThicknessMm:.14,sourceCells:pointsRasMm.map((_,i)=>i),cut:null,localizedEndClippingRevision:1};
}

test('sign queries leave no stale range nodes in a split accepted bore',()=>{
  const bore=operativeJoinedBore({...curvedVessel('split',-.4),unresolvedSourceSpans:[3,4,7]});
  const probes=curvedVessel('probes',-.4).pointsRasMm.flatMap(([x,y,z])=>[-2,-.2,0,.2,2].map(offset=>new THREE.Vector3(x+.1,y+offset,z-.05)));
  const exact=probes.map(point=>bore(point));
  assert(exact.some(value=>value<0)&&exact.some(value=>value>0));
  for(let i=0;i<probes.length;i++){
    assert.equal(bore.outside(probes[i]),exact[i]>=0);
    const next=(i+1)%probes.length;
    assert.equal(bore(probes[next]),exact[next]);
  }
});

test('localized junction clipping keeps the same buffers and owners as full field traversal',()=>{
  const vessel=curvedVessel('main',.1);
  const joins=[operativeJoinedBore(curvedVessel('junction',.5)),operativeJoinedBore({...curvedVessel('covered',-.6),
    cut:{before:{segmentIndex:4,fraction:.2},after:{segmentIndex:4,fraction:.8}}})];
  const fullTraversal=joins.map(bore=>point=>bore(point));
  const reference=operativeVesselWall(vessel,fullTraversal,[true,false]);
  const local=operativeVesselWall(vessel,joins,[true,false]);
  for(const attribute of ['position','normal'])
    assert.deepEqual(local.geometry.getAttribute(attribute).array,reference.geometry.getAttribute(attribute).array);
  assert.deepEqual(local.geometry.index.array,reference.geometry.index.array);
  assert.deepEqual(local.cells,reference.cells);
});
