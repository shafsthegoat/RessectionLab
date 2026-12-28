import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {NativeHeadCuts} from './nativeHeadBand.ts';
import {TiledHeadCuts} from './headCutTiles.ts';

// All coordinates in this fixture are voxel millimetres. The lattice changes layer at
// half-integers. A registered sheet can be a fraction of a voxel above or below it.
const shape=[13,13,15], cell=(x,y,z)=>(x*shape[1]+y)*shape[2]+z;
const regions=[{id:1,name:'Scalp skin',material:'soft_tissue'},
  {id:4,name:'Skull cortical bone',material:'bone'},{id:6,name:'Dura (assumed)',material:'membrane'}];
function sheet(z) {
  const p=[], t=[], n=[];
  for(let i=0;i<=24;i++) for(let j=0;j<=24;j++){
    const a=i*25+j;
    p.push(i/2,j/2,z+.035*(i-12)); n.push(-.07,0,1);
    if(i&&j)t.push(a-26,a-1,a,a-26,a,a-25);
  }
  return {positions:new Float32Array(p),normals:new Float32Array(n),triangles:new Uint32Array(t)};
}

function fixture(Cuts,scalp){
  const labels=new Uint16Array(shape[0]*shape[1]*shape[2]), rows=[], retained=new Map();
  const base={labels,shape,n:4,spacingMm:1,outward:[0,0,1],pialRegions:new Set()};
  const sheets={skullOuter:sheet(8.2),skullInner:sheet(3.91),dura:sheet(3.79)};
  if(scalp)sheets.skin=sheet(11.4);
  const source={sheets,duraThicknessMm:.6,baseline:[]};
  for(let i=0;i<13;i++)for(let j=0;j<13;j++)for(let k=4;k<=(scalp?11:8);k++){
    const id=cell(i,j,k), label=labels[id]=k===4?6:k<=8?4:1;
    if(i<2||i>10||j<2||j>10)continue;
    if(k===(scalp?8:4)){
      // A positive tool distance across the layer boundary. The neighbouring
      // material is there, but cannot supply missing scalp or bone.
      const donor=scalp?1:4;
      rows.push([-1-id-labels.length*donor,donor,null,null,Buffer.alloc(64,32).toString('base64')]);
    }
    if(label!==(scalp?1:4))continue;
    const mask=[0,0], distance=new Int8Array(64);
    for(let bit=0;bit<64;bit++){
      const x=i+(bit>>4)/4-.375,y=j+(bit>>2&3)/4-.375,z=k+(bit&3)/4-.375;
      // Sloping cut floor intersects the lower face on one side only.
      const sd=Math.max(Math.abs(x-6)-2.5,Math.abs(y-6)-2.5,scalp?-1:4.5+.5*(x-6)-z);
      if(sd>0)mask[bit>>>5]|=1<<(bit&31);
      distance[bit]=Math.max(-127,Math.min(127,Math.round(sd*254)))||(sd>0?1:-1);
    }
    // The cutter entered from above. Publish the measured entry in the
    // exterior row too, including where the sloping skin rises above k=11.
    if(scalp&&k===11)rows.push([-1-cell(i,j,12)-labels.length,label,null,null,Buffer.from(distance).toString('base64')]);
    retained.set(id,mask);
    rows.push([id,label,mask.every(v=>v===-1)?null:mask.map(v=>v>>>0),null,Buffer.from(distance).toString('base64')]);
  }
  const band=new Cuts(base,source,regions,.5/127,true,true);
  band.stage({set:rows,drop:[]});
  const cuts=[...band.build().values()].filter(Boolean);
  return {cuts,retained,sheets};
}

// Reconstruct triangles actually submitted by the viewer. Include clipped
// source triangles reconstructed from barycentrics, not just the new wall.
function surfaces({cuts,sheets}) {
  const meshes=[],hidden=new Map();
  function add(label,vertices,index){
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.BufferAttribute(vertices,3));
    g.setIndex(new THREE.BufferAttribute(index,1));
    const mesh=new THREE.Mesh(g,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
    mesh.userData.label=label;
    meshes.push(mesh);
  }
  function layer(sheet){return sheet==='dura'?6:sheet==='skin'?1:4;}
  for(const c of cuts){
    add(c.kind==='bone'?4:1,c.wall.positions,c.wall.wall);
    for(const {sheet,hidden:indices,patch:q}of c.patches){
      if(!hidden.has(sheet))hidden.set(sheet,new Set());
      for(const i of indices)hidden.get(sheet).add(i);
      const {positions,triangles}=sheets[sheet],v=new Float32Array(q.face.length*3);
      for(let i=0;i<q.face.length;i++)for(let k=0;k<3;k++)for(let j=0;j<3;j++)
        v[3*i+j]+=q.bary[3*i+k]*positions[3*triangles[3*q.face[i]+k]+j];
      add(layer(sheet),v,q.triangles);
    }
  }
  for(const [name,s] of Object.entries(sheets))
    add(layer(name),s.positions,s.triangles.filter((_,k)=>!hidden.get(name)?.has(Math.floor(k/3))));
  const caster=new THREE.Raycaster();
  return (x,y,slope)=>{
    caster.set(new THREE.Vector3(x+6*slope,y,13),new THREE.Vector3(-slope,0,-1).normalize());
    return caster.intersectObjects(meshes,false)[0]?.object.userData.label;
  };
}

for(const Cuts of [NativeHeadCuts,TiledHeadCuts])for(const scalp of [false,true])test(Cuts.name+' / '+(scalp?'a complete scalp clearance leaves no wall over the skull':
  'first hits on an oblique floor distinguish retained bone and exposed dura'),t=>{
  const data=fixture(Cuts,scalp),first=surfaces(data),slope=.12;
  function reference(x,y){
    // Independent intersection against the retained quarter-mm boxes. The
    // ray walks both faces of every z interval and any intervening x face.
    for(let iz=scalp?47:35;iz>=(scalp?36:20);--iz){
      const z=iz/4-.5;
      const left=Math.floor((x+(z-7)*slope+.5)*4),right=Math.floor((x+(z+.25-7)*slope+.5)*4);
      for(let ix=left;ix<=right;ix++){
        const iy=Math.floor((y+.5)*4),id=cell(ix>>2,iy>>2,iz>>2);
        const bit=(ix%4)*16+(iy%4)*4+iz%4;
        const mask=data.retained.get(id);
        if(!mask||mask[bit>>>5]&(1<<(bit&31)))return scalp?1:4;
      }
    }
    return scalp?4:6;
  }
  const pixel=.10;
  let misses=0,edges=0,compared=0,through=0,covered=0;
  for(let a=0;a<52;a++)for(let b=0;b<52;b++){
    const x=3.45+a*pixel,y=3.45+b*pixel,want=reference(x,y);
    if([-1,0,1].some(i=>[-1,0,1].some(j=>reference(x+i*pixel,y+j*pixel)!==want))){edges++;continue;}
    compared++;
    if(want===6)through++;
    if(want===4)covered++;
    if(first(x,y,slope)!==want)misses++;
  }
  t.diagnostic(JSON.stringify({misses,compared,edges,through,covered}));
  assert.ok(covered>300 && (scalp||through>300));
  assert.equal(misses,0);
  if(!scalp)assert.deepEqual(new Set(data.cuts.flatMap(c=>c.patches.map(p=>p.sheet))),new Set(['skullInner','skullOuter']));
});
