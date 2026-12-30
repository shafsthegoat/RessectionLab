import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {TiledHeadCuts} from './headCutTiles.ts';
import {NativeHeadCuts} from './nativeHeadBand.ts';

// All coordinates in this fixture are voxel millimetres. The lattice changes layer at
// half-integers. A registered sheet can be a fraction of a voxel above or below it.
const shape=[13,13,15], cell=(x,y,z)=>(x*shape[1]+y)*shape[2]+z;
const regions=[{id:1,name:'Scalp skin',material:'soft_tissue'},
  {id:4,name:'Skull cortical bone',material:'bone'},{id:5,name:'Diploe',material:'bone'},{id:6,name:'Dura (assumed)',material:'membrane'}];
function sheet(z) {
  const p=[], t=[], n=[];
  for(let i=0;i<=24;i++) for(let j=0;j<=24;j++){
    const a=i*25+j;
    p.push(i/2,j/2,z+.035*(i-12)); n.push(-.07,0,1);
    if(i&&j)t.push(a-26,a-1,a,a-26,a,a-25);
  }
  return {positions:new Float32Array(p),normals:new Float32Array(n),triangles:new Uint32Array(t)};
}

function fixture(Cuts,scalp,ledge=false,exactBoneFaces=false,relabel=null){
  const labels=new Uint16Array(shape[0]*shape[1]*shape[2]), rows=[], retained=new Map();
  const base={labels,shape,n:4,spacingMm:1,outward:[0,0,1],pialRegions:new Set()};
  const sheets={skullOuter:sheet(8.2),skullInner:sheet(3.91),dura:sheet(3.79)};
  if(scalp)sheets.skin=sheet(11.4);
  const source={sheets,exactBoneFaces,duraThicknessMm:.6,baseline:[]};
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
      let sd=Math.max(Math.abs(x-6)-2.5,Math.abs(y-6)-2.5,scalp?-1:4.5+.5*(x-6)-z);
      // A retained quarter-mm bar across the lower face. Small positive
      // clearance at its centre must still cover all rays inside its faces.
      if(ledge && x===4.875 && z===4.625 && sd<0)sd=1/254;
      if(sd>0)mask[bit>>>5]|=1<<(bit&31);
      distance[bit]=Math.max(-127,Math.min(127,Math.round(sd*254)))||(sd>0?1:-1);
    }
    // The cutter entered from above. Publish the measured entry in the
    // exterior row too, including where the sloping skin rises above k=11.
    if(scalp&&k===11)rows.push([-1-cell(i,j,12)-labels.length,label,null,null,Buffer.from(distance).toString('base64')]);
    retained.set(id,mask);
    rows.push([id,label,mask.every(v=>v===-1)?null:mask.map(v=>v>>>0),null,Buffer.from(distance).toString('base64')]);
  }
  if(relabel){
    for(const id of retained.keys())labels[id]=relabel(id);
    for(const row of rows)if(row[0]>=0)row[1]=labels[row[0]];
  }
  const band=new Cuts(base,source,regions,.5/127,true,true);
  band.stage({set:rows,drop:[]});
  const cuts=[...band.build().values()].filter(Boolean);
  return {cuts,retained,sheets,base,source,rows};
}

// Reconstruct triangles actually submitted by the viewer. Include clipped
// source triangles reconstructed from barycentrics, not just the new wall.
function surfaces({cuts,sheets},audit) {
  const meshes=[],hidden=new Map();
  function add(label,vertices,index,isWall=false){
    if(label===4)audit?.(vertices,index,isWall);
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.BufferAttribute(vertices,3));
    g.setIndex(new THREE.BufferAttribute(index,1));
    const mesh=new THREE.Mesh(g,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
    mesh.userData.label=label;
    meshes.push(mesh);
  }
  function layer(sheet){return sheet==='dura'?6:sheet==='skin'?1:4;}
  for(const c of cuts){
    add(c.kind==='bone'?4:1,c.wall.positions,c.wall.wall,true);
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
  return (x,y,slope,detailed=false)=>{
    caster.set(new THREE.Vector3(x+6*slope,y,13),new THREE.Vector3(-slope,0,-1).normalize());
    const hit=caster.intersectObjects(meshes,false)[0];
    return detailed ? {label:hit?.object.userData.label,mm:hit?.distance} : hit?.object.userData.label;
  };
}

for(const Cuts of [NativeHeadCuts,TiledHeadCuts])for(const [scalp,exact] of [[false,false],[false,true],[true,false]])test(Cuts.name+(exact?' (exact)':'')+' / '+(scalp?'a complete scalp clearance leaves no wall over the skull':
  'first hits on an oblique floor distinguish retained bone and exposed dura'),t=>{
  const data=fixture(Cuts,scalp,false,exact),first=surfaces(data),slope=.12;
  function reference(x,y){
    // Independent intersection against the retained quarter-mm boxes. The
    // ray walks both faces of every z interval and any intervening x face.
    for(let iz=scalp?47:35;iz>=(scalp?36:20);--iz){
      const z=iz/4-.5;
      const left=Math.floor((x+(z-7)*slope+.5)*4),right=Math.floor((x+(z+.25-7)*slope+.5)*4);
      for(let ix=right;ix>=left;ix--){
        const iy=Math.floor((y+.5)*4),id=cell(ix>>2,iy>>2,iz>>2);
        const bit=(ix%4)*16+(iy%4)*4+iz%4;
        const mask=data.retained.get(id);
        if(!mask||mask[bit>>>5]&(1<<(bit&31))){
          const hitZ=Math.min(z+.25,7+((ix+1)/4-.5-x)/slope);
          return {label:scalp?1:4,mm:(13-hitZ)*Math.hypot(1,slope),cut:hitZ<8.5};
        }
      }
    }
    return {label:scalp?4:6};
  }
  const pixel=.10;
  let maxCutErrorMm=0,cutRays=0,maxUncutErrorMm=0;
  let misses=0,edges=0,compared=0,through=0,covered=0;
  for(let a=0;a<52;a++)for(let b=0;b<52;b++){
    const x=3.4531+a*pixel,y=3.4531+b*pixel,ref=reference(x,y),want=ref.label;
    if(scalp&&[-1,0,1].some(i=>[-1,0,1].some(j=>reference(x+i*pixel,y+j*pixel).label!==want))){edges++;continue;}
    compared++;
    if(want===6)through++;
    if(want===4)covered++;
    const got=first(x,y,slope,true);
    if(got.label!==want){if(misses<2)t.diagnostic(JSON.stringify({x,y,want,got}));misses++;}
    if(!scalp&&want===4){
      const error=Math.abs(got.mm-ref.mm);
      if(ref.cut){cutRays++;maxCutErrorMm=Math.max(maxCutErrorMm,error);}
      else maxUncutErrorMm=Math.max(maxUncutErrorMm,error);
    }
  }
  t.diagnostic(JSON.stringify({misses,compared,edges,through,covered,cutRays,maxCutErrorMm,maxUncutErrorMm}));
  assert.ok(covered>300 && (scalp||through>300));
  assert.equal(misses,0);
  if(!scalp){
    assert.equal(compared,52*52); // Include the entire label boundary, even inside the half-sample band.
    assert.ok(cutRays>300);
    assert.ok(maxCutErrorMm<=.125);
  }
  if(!scalp)assert.deepEqual(new Set(data.cuts.flatMap(c=>c.patches.map(p=>p.sheet))),new Set(['skullInner','skullOuter']));
});

for(const Cuts of [NativeHeadCuts,TiledHeadCuts])test(Cuts.name+' / a retained inner lip covers the bed under grazing rays',t=>{
  const first=surfaces(fixture(Cuts,false,true));
  let missed=0, rays=0;
  // The ray slopes in +X with increasing height. At z=4.625 the
  // bar spans [4.75,5.00]. Leave 0.025 mm to either lateral boundary.
  for(let i=0;i<8;i++)for(let j=0;j<12;j++){
    const x=4.775+.025*i, slope=.12;
    rays++;
    if(first(x+(7-4.625)*slope,4.5+.25*j,slope)!==4)missed++;
  }
  t.diagnostic(JSON.stringify({rays,missed}));
  assert.equal(missed,0);
});

for(const Cuts of [NativeHeadCuts,TiledHeadCuts])test(Cuts.name+' / looking out under a sloping lip after clearing its last physical face',t=>{
  const first=surfaces(fixture(Cuts,false));
  // Through the last clear strip of the lower table, x=[6,6.25).
  // At its physical face (z=4.50) this ray has already left the bone.
  // Its continuation onto the lower registered table must not hit bone.
  let missed=0, rays=0;
  for(let i=0;i<8;i++)for(let j=0;j<12;j++){
    const x=6.025+.025*i, slope=-.32;
    rays++;
    if(first(x+(7-4.5)*slope,4.5+.25*j,slope)!==6)missed++;
  }
  t.diagnostic(JSON.stringify({rays,missed}));
  assert.equal(missed,0);
});

for(const Cuts of [NativeHeadCuts,TiledHeadCuts])test(Cuts.name+' / entering and leaving the interrupted inner cut agrees with rebuilding it',()=>{
  const {base,source,rows}=fixture(Cuts,false,true);
  const fresh=()=>new Cuts(base,source,regions,.5/127,true,true);
  const live=fresh(), state=new Map();
  // A blind advance has no lost bits in the cell against the lower table.
  // Only those cells and the companion distance row change at breakthrough.
  const lower=rows.filter(([c])=>c<0 || c%shape[2]===5), upper=rows.filter(([c])=>c>=0&&c%shape[2]>5);
  for(const [set,drop,all] of [[upper,[],upper],[lower,[],rows],[[],lower.map(r=>r[0]),upper]]){
    live.stage({set,drop});
    for(const [key,c] of live.build())if(c)state.set(key,c);else state.delete(key);
    const oracle=fresh();
    oracle.stage({set:all,drop:[]});
    const expect=oracle.build();
    assert.deepEqual([...state.keys()].sort(),[...expect.keys()].sort());
    for(const [key,c] of state){
      const other=expect.get(key);
      assert.deepEqual(c.wall,other.wall);
      assert.deepEqual(c.patches,other.patches);
      assert.deepEqual(c.depth,other.depth);
      assert.deepEqual(c.total,other.total);
    }
  }
});

for(const Cuts of [NativeHeadCuts,TiledHeadCuts])test(Cuts.name+' / sheets crossing either table join without folded or zero-area faces',()=>{
  const {base,source,rows}=fixture(Cuts,false,true);
  for(const shift of [0,.125,-.125]){
    const sheets={...source.sheets,skullOuter:sheet(8.5+shift),skullInner:sheet(4.5+shift)};
    const live=new Cuts(base,{...source,sheets},regions,.5/127,true,true);
    live.stage({set:rows,drop:[]});
    const cuts=[...live.build().values()].filter(Boolean);
    assert.ok(cuts.length);
    for(const {wall:w,rims,welded} of cuts){
      assert.equal(welded,rims);
      const v=new THREE.Vector3(),b=new THREE.Vector3(),c=new THREE.Vector3();
      for(let a=0;a<w.wall.length;a+=3){
        v.fromArray(w.positions,3*w.wall[a]);
        b.fromArray(w.positions,3*w.wall[a+1]).sub(v);
        c.fromArray(w.positions,3*w.wall[a+2]).sub(v);
        assert.ok(b.cross(c).lengthSq()>0);
      }
    }
  }
});

test('the interrupted lower table sends identical wall and sheet triangles through both builders',()=>{
  for(const ledge of [false,true]){
    const whole=fixture(NativeHeadCuts,false,ledge).cuts;
    const tiled=fixture(TiledHeadCuts,false,ledge).cuts;
    assert.equal(tiled.length,whole.length);
    for(let i=0;i<tiled.length;i++){
      for(const key of ['wall','patches','depth','total'])assert.deepEqual(tiled[i][key],whole[i][key]);
    }
  }
});

// Count uncovered wall edges independently of the builder's directed-loop
// tally. Compare submitted coordinates and allow different subdivisions
// of one line on opposite sides. No tolerance for a hole one sample wide.
function border(vertices,index){
  const edges=new Map();
  const v=i=>new THREE.Vector3().fromArray(vertices,index[i]*3);
  const key=a=>a.toArray().map(x=>Math.round(x*1e5)).join(',');
  for(let i=0;i<index.length;i+=3)for(let k=0;k<3;k++){
    const a=v(i+k),b=v(i+(k+1)%3);
    if(a.distanceTo(b)<1e-6)continue;
    const id=[key(a),key(b)].sort().join('|');
    edges.set(id,edges.has(id)?null:[a,b]);
  }
  return [...edges.values()].filter(Boolean);
}
function uncovered([a,b],other){
  const axis=b.clone().sub(a),length=axis.length(),eps=3e-5;
  axis.normalize();
  const runs=[];
  for(const [p,q] of other){
    const u=p.clone().sub(a),v=q.clone().sub(a),s=u.dot(axis),e=v.dot(axis);
    if(Math.max(s,e)<0||Math.min(s,e)>length)continue;
    if(u.addScaledVector(axis,-s).length()>eps||v.addScaledVector(axis,-e).length()>eps)continue;
    runs.push([Math.min(s,e),Math.max(s,e)]);
  }
  let end=0;
  for(const [lo,hi] of runs.sort((a,b)=>a[0]-b[0])){
    if(lo>end+eps)break;
    end=Math.max(end,hi);
  }
  return Math.max(0,length-end);
}
for(const Cuts of [NativeHeadCuts,TiledHeadCuts])test(Cuts.name+' / no uncovered wall edges at either registered sheet',t=>{
  for(const ledge of [false,true]){
    const data=fixture(Cuts,false,ledge),wall=[],sheet=[];
    surfaces(data,(vertices,index,isWall)=>(isWall?wall:sheet).push(...border(vertices,index)));
    const all=wall.concat(sheet);
    const gaps=wall.map(e=>uncovered(e,all.filter(other=>other!==e)));
    const open=gaps.filter(x=>x>3e-5).length;
    t.diagnostic(JSON.stringify({ledge,edges:wall.length,open,maxGapMm:Math.max(...gaps)}));
    assert.ok(wall.length>0);
    assert.equal(open,0);
    assert.equal(uncovered(wall[0],[]),wall[0][0].distanceTo(wall[0][1]));
  }
});

test('bone transmission receives exact retained bits including a lip, independently of the drawn distance',()=>{
  const {cuts,retained,base}=fixture(NativeHeadCuts,false,true);
  const [{boneSamples:s}]=cuts;
  const [,,nz]=base.shape;
  let solid=0,air=0;
  for (const [cell,mask] of retained) {
    const i=Math.floor(cell/(base.shape[1]*nz)),j=Math.floor(cell/nz)%base.shape[1],k=cell%nz;
    for (let bit=0;bit<64;bit++) {
      const x=4*i+(bit>>4)-s.origin[0],y=4*j+(bit>>2&3)-s.origin[1],z=4*k+(bit&3)-s.origin[2];
      const present=!!(mask[bit>>>5]&(1<<(bit&31)));
      assert.equal(s.values[(x*s.size[1]+y)*s.size[2]+z],present?2:1);
      if(present)solid++;else air++;
    }
  }
  assert.ok(solid>0&&air>0);
  assert.equal(s.spacingMm,1);assert.equal(s.n,4);
  assert.equal(fixture(NativeHeadCuts,true).cuts[0].boneSamples,undefined);
});

test('a bone wall shows diploe where the model has it and nowhere else',()=>{
  // Cancellous cells in one layer of one half of the vault, whatever the depth of the cut.
  const layered=id=>{const k=id%shape[2],j=Math.floor(id/shape[2])%shape[1];return k===6&&j>=6?5:4;};
  for(const exact of [false,true]){
    const solid=fixture(NativeHeadCuts,false,false,exact).cuts[0];
    assert.equal(solid.marrow.length,solid.wall.owners.length);
    assert.ok(solid.marrow.every(v=>v===0));
    const {cuts:[cut],base}=fixture(NativeHeadCuts,false,false,exact,layered),p=cut.wall.positions;
    assert.equal(base.labels[cell(3,8,6)],5);
    let marrow=0,bone=0;
    for(let v=0;v<cut.marrow.length;v++){
      const y=p[3*v+1],z=p[3*v+2];
      // More than one sample inside a cell layer the label is not in doubt.
      if(z>5.8&&z<6.2&&y>5.8){assert.equal(cut.marrow[v],1,`${p.slice(3*v,3*v+3)}`);marrow++;}
      if(z>6.8||z<5.2||y<5.2){assert.equal(cut.marrow[v],0,`${p.slice(3*v,3*v+3)}`);bone++;}
    }
    assert.ok(marrow>10&&bone>10,`${marrow} ${bone}`);
  }
});
